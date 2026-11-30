"""Slot-level semantic checks.

Shared concepts do not make a result correct: a passage about Data Center
revenue for the six months does not answer a question about the three months.
Each question is turned into a slot frame (company, metric, scope, period,
unit), and both retrieved passages and system answers are checked slot by
slot.

- Passage verdicts: answers, partial, related_mismatch (same topic, at least
  one slot differs, and which one), irrelevant. Passages from every retriever's
  top results are judged once and pooled, so a fact stated in two places is
  credited wherever it is found.
- Answer verdicts: correct, partial, wrong_slot (a real figure attached to the
  wrong period, scope or metric), wrong_value, unsupported, refused.
- Planted errors test the answer judge itself: correct reference answers are
  rewritten with a wrong period, a wrong scope or a wrong value, and the judge
  should catch each one.
"""
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import bench, config, llm
from .ingest import load_chunks, relevant_chunk_ids
from .retrieve import build

SLOTS = ("company", "metric", "scope", "period", "unit")

FRAME_SYSTEM = (
    "Break a question about a company filing into the slots that define what it asks for.\n"
    "company: the company.\n"
    "metric: the quantity or topic asked about (e.g. revenue, shares repurchased, "
    "accounting policy for X).\n"
    "scope: a segment, product line, region, security type or line item that narrows "
    "the metric, or null.\n"
    "period: the exact period or date, written out (e.g. 'three months ended Jul 28, "
    "2024', 'as of Jul 28, 2024', 'six months ended Jul 28, 2024'), or null.\n"
    "unit: the expected unit (USD millions, shares, percent), or null.\n"
    "parts: the number of separate pieces of information asked for.\n"
    'Reply as JSON: {"company": ..., "metric": ..., "scope": ..., "period": ..., '
    '"unit": ..., "parts": 1}'
)

PASSAGE_SYSTEM = (
    "Check a passage from a company filing against a question's information need, "
    "given as slots. Judge meaning, not shared words.\n"
    "Every passage comes from {doc}. The company and that filing period are implied: "
    "do not mark company or period unclear or differs just because the passage does not "
    "restate them. Period matters when the passage gives figures for several periods or "
    "dates, or refers explicitly to another one; for standing facts (plan terms, "
    "segments, policies, risks) a passage from this filing matches the filing period.\n"
    "same_topic: does the passage deal with the question's metric or topic at all?\n"
    "gives_value: does the passage state a value or answer for the metric asked about, "
    "or for a closely related form of it (a total in dollars when a per-share amount is "
    "asked, a change during a period when a balance is asked), for any period or scope? "
    "Numbers for other line items or other metrics do not count: a table of marketable "
    "securities gives no value for a question about shareholders' equity. A value that "
    "must be computed from other numbers does not count either.\n"
    "For each slot, compare what the passage's value refers to with the question: "
    "match, differs, unclear (the passage does not let you tell), or n/a (the question "
    "leaves the slot open, or the passage gives no value). metric differs for a related "
    "form of the metric; scope differs for another segment, security type, product or "
    "line item of the same kind (e.g. available-for-sale debt securities when "
    "non-marketable equity securities are asked).\n"
    "parts_given: how many of the parts asked for the passage answers with matching slots.\n"
    "Tables may be flattened: headers can sit far from their numbers, and columns for "
    "several periods can run together. Work out which period and line item each number "
    "belongs to; mark the slot unclear if you cannot.\n"
    'Reply as JSON: {"same_topic": true, "gives_value": true, "slots": {"company": "match", '
    '"metric": "match", "scope": "n/a", "period": "differs"}, "parts_given": 0, '
    '"evidence": "shortest quote with the value, or empty", "reason": "one sentence"}'
)


def passage_verdict(j, parts=1):
    """Derive the verdict from slot checks, so it does not depend on how a judge
    draws the line between categories.
    answers / partial: a value with no slot that differs or is unclear.
    related_mismatch: a value on the same topic for a different slot (a near miss).
    unclear: a value whose slots the passage does not settle.
    topical: on topic, no value. irrelevant: off topic."""
    slots = j.get("slots") or {}
    differs = [s for s, v in slots.items() if v == "differs"]
    unclear = [s for s, v in slots.items() if v == "unclear"]
    if not j.get("same_topic"):
        return "irrelevant", []
    if not j.get("gives_value"):
        return "topical", []
    if differs:
        return "related_mismatch", differs
    if unclear:
        return "unclear", unclear
    given = j.get("parts_given") or 0
    return ("answers" if given >= (parts or 1) else "partial" if given else "related_mismatch"), []


ANSWER_SYSTEM = (
    "Check a system's answer to a question about a company filing against the context "
    "the system was given. The question's information need is given as slots.\n"
    "1. Find what the answer asserts: each value and the period, scope and metric it "
    "attaches to that value.\n"
    "2. Using the context, find the value that truly belongs to the question's slots.\n"
    "3. Decide:\n"
    "correct: the answer's values match the context for exactly the question's slots "
    "(rounding and unit changes such as 30,040 million = 30.0 billion are fine).\n"
    "partial: some parts asked for are correct and others are missing.\n"
    "wrong_slot: the answer gives a value that the context reports for a different "
    "period, scope or metric than the question asks, even if the answer labels it with "
    "the question's slot.\n"
    "wrong_value: the value does not appear in the context for any slot.\n"
    "unsupported: the context does not contain the answer, but the answer gives one.\n"
    "refused: the answer says it cannot answer.\n"
    'Reply as JSON: {"verdict": "...", "mismatched_slots": [slot names], '
    '"answer_value": "...", "context_value": "... or null", "reason": "one sentence"}'
)

PLANT_SYSTEM = (
    "You build test cases for an answer checker. Given a question, its slots, a correct "
    "answer and the source context, write wrong answers that read naturally and keep "
    "the question's own wording for the period, scope and metric, so the error is only "
    "visible by checking the context.\n"
    "wrong_period: report the figure the context gives for a different period or date "
    "(another column), or null if the context has none.\n"
    "wrong_scope: report the figure the context gives for a different segment, line item "
    "or metric, or null if the context has none.\n"
    "wrong_value: the correct figure changed slightly (one digit, or a unit slip such as "
    "million for billion).\n"
    'Reply as JSON: {"wrong_period": "... or null", "wrong_scope": "... or null", '
    '"wrong_value": "..."}'
)


def _frame_text(fr):
    return "\n".join(f"{s}: {fr.get(s)}" for s in SLOTS + ("parts",))


def frame(question):
    return llm.chat_json(FRAME_SYSTEM, question, model=config.JUDGE_MODEL)


def judge_passage(question, fr, text, model=None):
    user = f"Question: {question}\nSlots:\n{_frame_text(fr)}\n\nPassage:\n{text}"
    system = PASSAGE_SYSTEM.replace("{doc}", config.DOC_DESCRIPTION)
    j = llm.chat_json(system, user, model=model or config.JUDGE_MODEL)
    verdict, mismatched = passage_verdict(j, fr.get("parts"))
    return dict(j, verdict=verdict, mismatched_slots=mismatched)


def judge_answer(question, fr, context, answer, model=None):
    user = (f"Question: {question}\nSlots:\n{_frame_text(fr)}\n\nContext:\n{context}"
            f"\n\nSystem answer: {answer}")
    return llm.chat_json(ANSWER_SYSTEM, user, model=model or config.JUDGE_MODEL)


def plant_errors(question, fr, reference, context):
    user = (f"Question: {question}\nSlots:\n{_frame_text(fr)}\nCorrect answer: {reference}"
            f"\n\nContext:\n{context}")
    out = llm.chat_json(PLANT_SYSTEM, user, model=config.JUDGE_MODEL, temperature=0.7)
    ref_nums = _numbers(reference)
    kept = {}
    for kind in ("wrong_period", "wrong_scope", "wrong_value"):
        text = out.get(kind)
        if not text or text == "null":
            continue
        # A numeric error must add a figure the reference does not have; otherwise
        # the "error" may be the right answer reworded.
        if ref_nums and not (_numbers(text) - ref_nums):
            continue
        if not ref_nums and kind == "wrong_value":
            continue
        kept[kind] = text
    return kept


def figure_check(v, reference, passage):
    """Check a passage verdict against the reference figures. Years are ignored.
    answers/partial without any reference figure in the passage -> unverified.
    A rejected passage that holds every reference figure -> flagged for review."""
    ref = figures(reference)
    if not ref:
        return v
    have = figures(passage)
    present = [r for r in ref if any(same_figure(r, p) for p in have)]
    v = dict(v, judge_verdict=v["verdict"], review=False)
    if v["verdict"] in ("answers", "partial") and not present:
        v["verdict"] = "unverified"
    elif v["verdict"] not in ("answers", "partial") and len(present) == len(ref):
        v["review"] = True
    return v


_FIG = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(billion|million|thousand|%)?", re.I)
_SCALE = {"billion": 1000.0, "million": 1.0, "thousand": 0.001}


def figures(text):
    """Figures as (value, half_precision, is_percent), in millions where a scale
    word is given and as written otherwise (filing tables are in millions).
    Years and one-digit numbers are skipped: they match too much by chance."""
    out = []
    for num, unit in _FIG.findall(text):
        digits = num.replace(",", "").rstrip(".")
        if re.fullmatch(r"20[12]\d", digits) or (len(digits) < 2 and "." not in digits):
            continue
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        scale = _SCALE.get(unit.lower(), 1.0)
        out.append((float(digits) * scale, 0.5 * 10 ** -decimals * scale, unit == "%"))
    return out


def same_figure(a, b):
    """Equal within the coarser of the two roundings: $15.1 billion matches
    15,063 (million) and 162.1 million matches 162. A percentage matches a
    percentage or a bare number (table cells lose the % sign)."""
    if a[2] and b[2] is False and b[1] < 0.5:
        return False
    return abs(a[0] - b[0]) <= max(a[1], b[1]) + 1e-9


def _numbers(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def _pmap(fn, items):
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        return list(pool.map(fn, items))


def _context(ids, by_id):
    return "\n\n".join(f"[{cid}] {by_id[cid].text}" for cid in ids)


def pick_pilot(rows, chunks, n=10, k=5):
    """Half the questions dense missed at k, half it found, in benchmark order."""
    dense = build("dense", config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS)
    miss, hit = [], []
    for r in rows:
        gold = set().union(*(set(relevant_chunk_ids(chunks, tuple(e["span"])))
                             for e in r["evidence"]))
        ids = {c for c, _ in dense.search(r["question"], k)}
        (hit if gold & ids else miss).append(r)
    return miss[: n // 2] + hit[: n - n // 2]


def pilot(n=10, pool_k=10, k=5, second_model=None):
    chunks = load_chunks()
    by_id = {c.id: c for c in chunks}
    rows = [r for r in bench.load() if r["answerable"]]
    picked = pick_pilot(rows, chunks, n, k)
    frames = dict(zip([r["id"] for r in picked], _pmap(lambda r: frame(r["question"]), picked)))

    # 1. Pool every retriever's top results and judge each (question, passage) once.
    rets = {name: build(name, config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS)
            for name in ("bm25", "dense", "hybrid")}
    ranked = {(name, r["id"]): [c for c, _ in ret.search(r["question"], pool_k)]
              for name, ret in rets.items() for r in picked}
    gold = {r["id"]: set().union(*(set(relevant_chunk_ids(chunks, tuple(e["span"])))
                                   for e in r["evidence"])) for r in picked}
    pairs = sorted({(qid, cid) for (_, qid), ids in ranked.items() for cid in ids}
                   | {(qid, cid) for qid, ids in gold.items() for cid in ids})
    qtext = {r["id"]: r["question"] for r in picked}
    verdicts = dict(zip(pairs, _pmap(
        lambda p: judge_passage(qtext[p[0]], frames[p[0]], by_id[p[1]].text), pairs)))
    second = {}
    if second_model:
        second = dict(zip(pairs, _pmap(
            lambda p: judge_passage(qtext[p[0]], frames[p[0]], by_id[p[1]].text,
                                    model=second_model), pairs)))

    # Program check on the judge: for numeric answers the figure must be in the
    # passage. The judge misreads flattened tables, so a verdict the figures
    # contradict is downgraded or sent for human review.
    refs = {r["id"]: r["reference_answer"] for r in picked}
    for p, v in verdicts.items():
        verdicts[p] = figure_check(v, refs[p[0]], by_id[p[1]].text)

    judged_gold = {qid: {cid for (q, cid), v in verdicts.items()
                         if q == qid and v.get("verdict") in ("answers", "partial")}
                   for qid in qtext}

    retrieval = {}
    for name in rets:
        counts, slots = Counter(), Counter()
        old_hit = new_hit = 0
        for r in picked:
            top = ranked[(name, r["id"])][:k]
            old_hit += bool(gold[r["id"]] & set(top))
            new_hit += any(verdicts[(r["id"], c)].get("verdict") == "answers" for c in top)
            for c in top:
                v = verdicts[(r["id"], c)]
                counts[v.get("verdict", "?")] += 1
                if v.get("verdict") == "related_mismatch":
                    slots.update(v.get("mismatched_slots") or ["unstated"])
        retrieval[name] = {"old_hit@k": old_hit / len(picked), "judged_hit@k": new_hit / len(picked),
                           "verdicts@k": dict(counts), "near_miss_rate@k": counts["related_mismatch"] / (k * len(picked)),
                           "mismatched_slots": dict(slots)}

    # 2. Judge the system's answers from the earlier generation run.
    gen = {}
    path = config.RESULTS_DIR / "generation_hybrid_k5_300_500.jsonl"
    for line in open(path, encoding="utf-8"):
        g = json.loads(line)
        gen[g["id"]] = g
    oct_case = [g for g in gen.values() if not g["answerable"] and "October 27" in g["question"]]
    cases = [gen[r["id"]] for r in picked if r["id"] in gen] + oct_case
    for g in cases:
        if g["id"] not in frames:
            frames[g["id"]] = frame(g["question"])
    answer_v = dict(zip([g["id"] for g in cases], _pmap(
        lambda g: judge_answer(g["question"], frames[g["id"]], _context(g["retrieved"], by_id),
                               g["answer"] if g["found"] else "I cannot answer from the filing."),
        cases)))

    # 3. Planted errors: can the answer judge catch a wrong period, scope or value?
    def gold_context(r):
        return _context(sorted(gold[r["id"]] | judged_gold[r["id"]]), by_id)
    plants = dict(zip([r["id"] for r in picked], _pmap(
        lambda r: plant_errors(r["question"], frames[r["id"]], r["reference_answer"], gold_context(r)),
        picked)))
    tests = [(r, "control", r["reference_answer"]) for r in picked]
    tests += [(r, kind, text) for r in picked for kind, text in plants[r["id"]].items()]
    planted = _pmap(lambda t: judge_answer(t[0]["question"], frames[t[0]["id"]],
                                           gold_context(t[0]), t[2]), tests)
    caught = defaultdict(list)
    for (r, kind, _), v in zip(tests, planted):
        ok = v.get("verdict") == "correct"
        caught[kind].append(ok if kind == "control" else not ok)

    report = {
        "questions": [r["id"] for r in picked],
        "pooled_pairs": len(pairs),
        "figure_check": {
            "downgraded_to_unverified": sorted(f"{q}/{c}" for (q, c), v in verdicts.items()
                                               if v["verdict"] == "unverified"),
            "flagged_for_review": sorted(f"{q}/{c}" for (q, c), v in verdicts.items() if v.get("review")),
        },
        "retrieval": retrieval,
        "label_check": {qid: {"old_gold": sorted(gold[qid]), "judged_gold": sorted(judged_gold[qid])}
                        for qid in qtext},
        "answers": {qid: {"old_score": gen[qid]["correct_score"] if gen[qid]["answerable"] else None,
                          "verdict": v.get("verdict"), "mismatched": v.get("mismatched_slots")}
                    for qid, v in answer_v.items()},
        "planted": {kind: {"n": len(x), "rate": sum(x) / len(x)} for kind, x in caught.items()},
    }
    if second:
        agree = sum(second[p].get("verdict") == verdicts[p].get("verdict") for p in pairs)
        coarse = sum((second[p].get("verdict") in ("answers", "partial"))
                     == (verdicts[p].get("verdict") in ("answers", "partial")) for p in pairs)
        period = [(second[p].get("slots") or {}).get("period") == (verdicts[p].get("slots") or {}).get("period")
                  for p in pairs]
        report["second_judge"] = {"model": second_model, "exact_agreement": agree / len(pairs),
                                  "answers_vs_not_agreement": coarse / len(pairs),
                                  "period_slot_agreement": sum(period) / len(pairs),
                                  "confusions": dict(Counter(
                                      f"{verdicts[p]['verdict']} -> {second[p]['verdict']}"
                                      for p in pairs if verdicts[p]["verdict"] != second[p]["verdict"]))}

    config.RESULTS_DIR.mkdir(exist_ok=True)
    (config.RESULTS_DIR / "pilot_slots.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_review(picked, frames, ranked, verdicts, second, gold, by_id, cases, answer_v,
                  tests, planted, k)
    print(json.dumps({key: report[key] for key in report if key != "label_check"},
                     indent=2, ensure_ascii=False))
    return report


def _write_review(picked, frames, ranked, verdicts, second, gold, by_id, cases, answer_v,
                  tests, planted, k):
    """Every judgment with its passage, for a person to check."""
    out = ["# Slot-level pilot: every judgment\n"]
    for r in picked:
        qid = r["id"]
        out.append(f"## {qid}: {r['question']}\n")
        out.append(f"Reference: {r['reference_answer']}  \nSlots: "
                   + "; ".join(f"{s}={frames[qid].get(s)}" for s in SLOTS) + "\n")
        seen = []
        for name in ("bm25", "dense", "hybrid"):
            for c in ranked[(name, qid)][:k]:
                if c not in seen:
                    seen.append(c)
        for c in seen:
            v = verdicts[(qid, c)]
            mark = " (old gold)" if c in gold[qid] else ""
            if v.get("review"):
                mark += " [REVIEW: reference figures present]"
            if v["verdict"] == "unverified":
                mark += f" [judge said {v['judge_verdict']}; figures absent]"
            sec = f" / second judge: {second[(qid, c)].get('verdict')}" if second else ""
            out.append(f"- **{c}{mark}**: {v.get('verdict')} {v.get('mismatched_slots') or ''}{sec}. "
                       f"{v.get('reason', '')}  \n  > {by_id[c].text[:300]!r}")
        out.append("")
    out.append("# System answers\n")
    for g in cases:
        v = answer_v[g["id"]]
        out.append(f"- **{g['id']}** {g['question']}  \n  Answer: {g['answer']}  \n  "
                   f"Verdict: {v.get('verdict')} {v.get('mismatched_slots') or ''}. {v.get('reason', '')}")
    out.append("\n# Planted errors\n")
    for (r, kind, text), v in zip(tests, planted):
        out.append(f"- {r['id']} {kind}: {text}  \n  Verdict: {v.get('verdict')}. {v.get('reason', '')}")
    (config.RESULTS_DIR / "pilot_slots_review.md").write_text("\n".join(out), encoding="utf-8")
