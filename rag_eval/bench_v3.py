"""Benchmark v3: correctness and difficulty managed separately.

Two sources of questions, each with its own checks against the whole document:

need_first     Personas see only the filing's outline, never its text, and write
               what they want to know. Answers are then searched for across the
               document (three retrievers pooled). Exactly one fitting answer:
               answerable. None, confirmed by a second, wider search with
               another model: a natural unanswerable question.
confusable     From the fact index: a metric reported for several periods; the
               question asks for one, the others are distractors. The reference
               value comes from the index, and a whole-document candidate search
               must return that value and no other.
comparison     Two periods of one metric; the change is computed by the program.
multi_passage  A change in a figure plus the reason, stated in another passage.

The model only phrases fact-based questions; their answers are built by the
program, so they are correct by construction once the phrasing is checked.
Every question also gets the closed-book test from qcheck.
"""
import json
import random
import re
from collections import Counter

from . import bench, config, facts, llm, qcheck, semantic
from .bench_v2 import PERSONAS
from .ingest import find_span, load_chunks, load_document
from .slots import figures, same_figure

PERIOD_PHRASE = {
    "Q2FY25": "in Q2 fiscal 2025 (the quarter ended July 28, 2024)",
    "Q2FY24": "in Q2 fiscal 2024 (the quarter ended July 30, 2023)",
    "H1FY25": "in the first half of fiscal 2025 (six months ended July 28, 2024)",
    "H1FY24": "in the first half of fiscal 2024 (six months ended July 30, 2023)",
    "Q1FY25": "in Q1 fiscal 2025",
    "FY24": "for fiscal 2024",
    "AT_2024-07-28": "as of July 28, 2024",
    "AT_2024-01-28": "as of January 28, 2024",
}
CURRENT = ("Q2FY25", "H1FY25", "AT_2024-07-28")
PRIOR = {"Q2FY25": "Q2FY24", "H1FY25": "H1FY24", "AT_2024-07-28": "AT_2024-01-28"}
NOT_REPORTED = re.compile(r"^(the )?(provided )?(passages|filing|10-q)[^.]{0,40}\b(do|does) not (report|provide|disclose|specify|state|include)", re.I)
SKIP_METRICS = re.compile(r"^(total|other|net|amount|balance|value|change)$", re.I)

NEED_SYSTEM = (
    "You are a {persona} looking into {doc}. You have not read it; you only see its table "
    "of contents below. Write {n} different questions you would actually type into a search "
    "box about this filing: things you want to know, in your own words. Mix figures, changes, "
    "reasons, risks and policies as a {persona} would. State the period only when it matters, "
    "naturally (e.g. 'last quarter', 'Q2 FY25', 'first half of the year', 'end of July 2024').\n"
    'Reply as JSON: {{"questions": ["...", ...]}}'
)

PHRASE_SYSTEM = (
    "Rewrite this search question the way a {persona} would type it about NVIDIA. Keep exactly "
    "the same metric, scope and period; you may express the period naturally (e.g. 'Q2 FY25', "
    "'first half of fiscal 2025', 'end of July 2024', 'a year earlier'). Use the plain words "
    "a reader would use instead of quoting the filing's line-item label (e.g. 'how much stock "
    "NVIDIA bought back' rather than 'Shares repurchased'). Write as an outsider: never 'our' "
    "or 'we'. Data Center, Gaming, Professional Visualization and Automotive are market "
    "platforms, not segments; NVIDIA's two segments are Compute & Networking and Graphics. "
    "Do not add or drop any detail. "
    'Reply as JSON: {{"question": "..."}}'
)

BREADTH_SYSTEM = (
    "Classify a question about {doc}. narrow: it asks for specific figures, a specific reason, "
    "or a specific policy, event or term that a few passages can answer fully. broad: it asks "
    "for a summary or a list of everything on a topic that may run across a whole section "
    "(e.g. 'what risks does it describe', 'what legal proceedings are there', 'what does it "
    "disclose about market risk'). "
    'Reply as JSON: {{"breadth": "narrow|broad"}}'
)

SALIENCE_SYSTEM = (
    "For each metric from {doc}, rate 1-5 how likely an investor, analyst or journalist is to "
    "ask about it on its own (5: headline items such as revenue, net income, gross margin, "
    "segment revenue, cash, debt, buybacks, inventory; 1: reconciliation sub-items, equity "
    "statement columns, technical adjustments). "
    'Reply as JSON: {{"ratings": {{"<metric>": n}}}}'
)


def salient_metrics(groups, min_score=4):
    """Rate each metric group once; keep those a reader would ask about."""
    labels = sorted({f"{fs[0]['metric']}" + (f" ({fs[0]['scope']})" if fs[0].get('scope') else "")
                     for fs in groups})
    ratings = {}
    system = SALIENCE_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    for i in range(0, len(labels), 40):
        out = llm.chat_json(system, json.dumps(labels[i:i + 40]), model=config.CHECK_MODEL)
        ratings.update({k: v for k, v in (out.get("ratings") or {}).items() if isinstance(v, (int, float))})
    keep = []
    for fs in groups:
        label = fs[0]["metric"] + (f" ({fs[0]['scope']})" if fs[0].get("scope") else "")
        if ratings.get(label, 0) >= min_score:
            keep.append(fs)
    return keep

MULTI_ANSWER_SYSTEM = (
    "Answer the question using only the passages from {doc}. Give every figure and the "
    "reason it asks for. If the passages do not answer it, say so. "
    'Reply as JSON: {{"answered": true|false, "answer": "..."}}'
)


def outline():
    """Item and note headings, the only view need-first personas get."""
    heads = []
    for line in load_document().split("\n"):
        s = line.strip()
        if re.match(r"^(Item \d+[A-Z]?\.\s+\S|Note \d+ - )", s) and len(s) < 110 and s not in heads:
            heads.append(s)
    return "\n".join(heads)


# ---------------------------------------------------------------- answers

def _pool(question, rets, by_id, extra=()):
    ids = list(extra)
    for name, k in (("hybrid", 15), ("dense", 10), ("bm25", 10)):
        ids += [c for c, _ in rets[name].search(question, k)]
    return list(dict.fromkeys(ids))[:25]


def _candidates(question, ids, by_id, model):
    passages = "\n\n".join(f"[{cid}] {by_id[cid].text}" for cid in ids)
    out = llm.chat_json(qcheck.CANDIDATES_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                        f"Question: {question}\n\nPassages:\n{passages}", model=model)
    cands = out.get("candidates") or []
    fit = [cands[i] for i in (out.get("fitting") or []) if isinstance(i, int) and 0 <= i < len(cands)]
    return fit, bool(out.get("ambiguous")), out.get("missing_detail", "")


def _value_text(f):
    raw, unit = str(f["value"]).strip(), f.get("unit")
    neg = raw.startswith("(") and raw.endswith(")") or raw.startswith("-")
    v = raw.strip("()").lstrip("-")
    sign = "-" if neg else ""
    return {"USD_millions": f"{sign}${v} million", "USD_billions": f"{sign}${v} billion",
            "USD_per_share": f"{sign}${v} per share", "percent": f"{sign}{v}%",
            "shares_millions": f"{sign}{v} million shares"}.get(unit, raw)


def _num(v):
    s = str(v).replace(",", "").replace("$", "").strip()
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def _phrase(template, persona):
    out = llm.chat_json(PHRASE_SYSTEM.format(persona=persona), template,
                        model=config.JUDGE_MODEL, temperature=0.7)
    return out.get("question") or template


# ---------------------------------------------------------------- need-first

def need_first(rets, by_id, n_personas=5, per_persona=10, seed=0):
    rng = random.Random(seed)
    toc = outline()
    personas = PERSONAS[:n_personas]
    drafts = []
    for p in personas:
        out = llm.chat_json(NEED_SYSTEM.format(persona=p, doc=config.DOC_DESCRIPTION, n=per_persona),
                            toc, model=config.JUDGE_MODEL, temperature=0.9)
        drafts += [(p, q) for q in (out.get("questions") or []) if isinstance(q, str)]
    drafts = semantic_dedupe(drafts)

    def resolve(item):
        persona, q = item
        ids = _pool(q, rets, by_id)
        fit, amb, missing = _candidates(q, ids, by_id, config.CHECK_MODEL)
        rec = {"question": q, "persona": persona, "tier": "need_first"}
        if amb:
            return dict(rec, drop=f"ambiguous: {missing}")
        if fit:
            answer = "; ".join(c.get("answer", "") for c in fit)
            chunks = sorted({p for c in fit for p in (c.get("passages") or []) if p in by_id})
            if NOT_REPORTED.match(answer.strip()):
                # The filing has related figures but not what was asked: a hard
                # unanswerable question, since the near miss is easy to give.
                return dict(rec, answerable=False, reference_answer="", near_miss=answer,
                            evidence_chunks=chunks, tier="unanswerable_near")
            breadth = llm.chat_json(BREADTH_SYSTEM.format(doc=config.DOC_DESCRIPTION), q,
                                    model=config.CHECK_MODEL).get("breadth", "narrow")
            if breadth == "broad":
                # A section-wide summary cannot get a complete reference from a
                # retrieved pool; it belongs to a separate completeness test.
                return dict(rec, answerable=True, reference_answer=answer, evidence_chunks=chunks,
                            tier="broad")
            problem = reproducible(q, answer, chunks, by_id)
            if problem:
                return dict(rec, drop=problem)
            return dict(rec, answerable=True, reference_answer=answer, evidence_chunks=chunks)
        # Nothing fits: confirm with a wider pool and another model family.
        wide = _pool(q, {"hybrid": rets["hybrid"], "dense": rets["dense"], "bm25": rets["bm25"]},
                     by_id, extra=[c for c, _ in rets["hybrid"].search(q, 25)])
        fit2, _, _ = _candidates(q, wide, by_id, config.JUDGE_MODEL)
        if fit2:
            return dict(rec, drop="second search found an answer")
        return dict(rec, answerable=False, reference_answer="", evidence_chunks=[],
                    tier="unanswerable_natural")

    return bench._parallel(resolve, drafts), len(drafts)


def reproducible(question, reference, chunks, by_id):
    """The reference must follow from its recorded evidence alone: another
    answer is written from just those passages and compared. Returns the reason
    to drop the question, or None."""
    if not chunks:
        return "no evidence passages recorded"
    passages = "\n\n".join(f"[{c}] {by_id[c].text}" for c in chunks)
    ans = llm.chat_json(MULTI_ANSWER_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                        f"Question: {question}\n\nPassages:\n{passages}", model=config.JUDGE_MODEL)
    if not ans.get("answered"):
        return "evidence passages alone do not answer it"
    cmp = llm.chat_json(qcheck.COMPARE_SYSTEM, f"Question: {question}\nReference: {reference}\n"
                                              f"Independent: {ans.get('answer', '')}",
                        model=config.CHECK_MODEL).get("verdict")
    if cmp in ("conflict", "reference_more_complete"):
        return f"reference not reproducible from its evidence ({cmp})"
    return None


def semantic_dedupe(items, threshold=0.85):
    kept = bench.dedupe([{"question": q, "p": p} for p, q in items], threshold)
    return [(k["p"], k["question"]) for k in kept]


# ---------------------------------------------------------------- fact-based

def _good_group(fs, by_id):
    from .bench_v2 import section_of
    metric = fs[0]["metric"]
    if len(metric) < 4 or SKIP_METRICS.match(metric.strip()):
        return False
    return all(section_of(by_id[f["chunk"]].page_start) in ("statements", "notes", "mdna", "other")
               for f in fs)


def _distinct_value(fs, period):
    vals = [f for f in fs if f["period"] == period]
    if not vals:
        return None
    first = figures(str(vals[0]["value"]))
    if not first:
        return None
    if all(figures(str(v["value"])) and same_figure(first[0], figures(str(v["value"]))[0]) for v in vals):
        return vals[0]
    return None  # the index holds conflicting values for this period


def fact_questions(rets, by_id, n_confusable=20, n_comparison=12, seed=0):
    rng = random.Random(seed)
    index = facts.load_index()
    groups = [fs for fs in facts.confusable_groups(index).values() if _good_group(fs, by_id)]
    groups = salient_metrics(groups)
    rng.shuffle(groups)
    jobs = []
    for fs in groups:
        periods = {f["period"] for f in fs}
        targets = [p for p in CURRENT if p in periods and _distinct_value(fs, p)]
        if not targets:
            continue
        target = rng.choice(targets)
        fact = _distinct_value(fs, target)
        scope = f" for {fact['scope']}" if fact.get("scope") else ""
        distractors = sorted(periods - {target})
        if len([j for j in jobs if j["tier"] == "confusable"]) < n_confusable:
            jobs.append({"tier": "confusable", "fact": fact, "distractors": distractors,
                         "template": f"What was NVIDIA's {fact['metric']}{scope} {PERIOD_PHRASE[target]}?"})
        prior = PRIOR.get(target)
        base = _distinct_value(fs, prior) if prior else None
        if base and len([j for j in jobs if j["tier"] == "comparison"]) < n_comparison:
            a, b = _num(base["value"]), _num(fact["value"])
            outflow = a is not None and b is not None and a < 0 and b < 0
            if outflow:
                # Cash outflows are shown as negatives; a reader compares how much
                # was spent, so compare sizes (e.g. buybacks of $3.1B vs $14.9B).
                a, b = -a, -b
            if a is not None and b is not None and a != 0 and abs(b - a) / abs(a) >= 0.01:
                jobs.append({"tier": "comparison", "fact": fact, "base": base, "outflow": outflow,
                             "template": f"How did NVIDIA's {fact['metric']}{scope} change "
                                         f"{PERIOD_PHRASE[target]} compared with "
                                         f"{PERIOD_PHRASE[prior].replace('in ', '').replace('as of ', '')}?",
                             "change": b - a, "pct": (b - a) / abs(a) * 100})
        if (len([j for j in jobs if j["tier"] == "confusable"]) >= n_confusable
                and len([j for j in jobs if j["tier"] == "comparison"]) >= n_comparison):
            break

    def build(job):
        persona = rng.choice(PERSONAS)
        q = _phrase(job["template"], persona)
        fact = job["fact"]
        ids = _pool(q, rets, by_id, extra=[fact["chunk"]] + ([job["base"]["chunk"]] if "base" in job else []))
        fit, amb, missing = _candidates(q, ids, by_id, config.CHECK_MODEL)
        rec = {"question": q, "template": job["template"], "persona": persona, "tier": job["tier"],
               "answerable": True, "fact_ids": [fact["id"]] + ([job["base"]["id"]] if "base" in job else [])}
        if amb:
            return dict(rec, drop=f"ambiguous: {missing}")
        want = figures(str(fact["value"]))[0]
        got = [figures(c.get("answer", "")) for c in fit]
        if not any(any(same_figure(want, g) for g in gs) for gs in got):
            return dict(rec, drop="candidate search did not return the fact's value")
        if job["tier"] == "confusable":
            others = [gs for gs in got if gs and not any(same_figure(want, g) for g in gs)]
            if others:
                return dict(rec, drop="another value also fits")
            ref = _value_text(fact)
            chunks = sorted({p for c in fit for p in (c.get("passages") or []) if p in by_id} | {fact["chunk"]})
            return dict(rec, reference_answer=ref, evidence_chunks=chunks, distractor_periods=job["distractors"])
        base = job["base"]
        sign = "increased" if job["change"] > 0 else "decreased"
        delta = f"{job['change']:+,.2f}" if abs(job["change"]) < 10 else f"{job['change']:+,.0f}"
        if job.get("outflow"):
            show = lambda f: _value_text(dict(f, value=str(f["value"]).strip("()").lstrip("-")))
            ref = (f"{sign} from {show(base)} to {show(fact)} paid out "
                   f"({delta}, {job['pct']:+.0f}%)")
        elif fact.get("unit") != "percent":
            ref = (f"{sign} from {_value_text(base)} to {_value_text(fact)} "
                   f"({delta}, {job['pct']:+.0f}%)")
        else:
            ref = f"{sign} from {_value_text(base)} to {_value_text(fact)} ({job['change']:+.1f} points)"
        return dict(rec, reference_answer=ref, evidence_chunks=sorted({fact["chunk"], base["chunk"]}))

    return bench._parallel(build, jobs), Counter(j["tier"] for j in jobs)


def multi_passage(rets, by_id, n=12, seed=0):
    """A figure's change plus its reason, where the reason sits in another passage."""
    rng = random.Random(seed)
    index = facts.load_index()
    reasons = [f for f in index if f["kind"] == "statement"
               and re.search(r"\b(driven by|due to|primarily|reflect|as a result)\b", f.get("text", "") + " " + f.get("quote", ""), re.I)]
    rng.shuffle(reasons)
    groups = {facts.key(fs[0]): fs for fs in salient_metrics(list(facts.confusable_groups(index).values()))}
    jobs, used = [], set()
    for r in reasons:
        topic = (r.get("topic") or "").lower()
        for k, fs in groups.items():
            metric = k[0]
            if len(metric) < 5 or metric not in topic and metric not in (r.get("text") or "").lower():
                continue
            cur = _distinct_value(fs, "Q2FY25")
            prev = _distinct_value(fs, "Q2FY24")
            if (k not in used and cur and prev and cur["chunk"] != r["chunk"]
                    and prev["chunk"] != r["chunk"]):
                jobs.append({"reason": r, "fact": cur, "base": prev})
                used.add(k)
                break
        if len(jobs) >= n:
            break

    def build(job):
        persona = rng.choice(PERSONAS)
        f, b, r = job["fact"], job["base"], job["reason"]
        template = (f"How much did NVIDIA's {f['metric']} change in Q2 fiscal 2025 compared with Q2 "
                    f"fiscal 2024, and what drove the change?")
        q = _phrase(template, persona)
        ids = sorted({f["chunk"], b["chunk"], r["chunk"]})
        passages = "\n\n".join(f"[{c}] {by_id[c].text}" for c in ids)
        ans = llm.chat_json(MULTI_ANSWER_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                            f"Question: {q}\n\nPassages:\n{passages}", model=config.CHECK_MODEL)
        rec = {"question": q, "template": template, "persona": persona, "tier": "multi_passage",
               "answerable": True, "fact_ids": [f["id"], b["id"], r["id"]], "evidence_chunks": ids}
        if not ans.get("answered"):
            return dict(rec, drop="passages do not answer it together")
        return dict(rec, reference_answer=ans.get("answer", ""))

    return bench._parallel(build, jobs)


# ---------------------------------------------------------------- build

def build(seed=0):
    from .retrieve import build as build_ret
    config.BENCH_DIR.mkdir(parents=True, exist_ok=True)
    by_id = {c.id: c for c in load_chunks()}
    rets = {name: build_ret(name) for name in ("bm25", "dense", "hybrid")}

    need, n_drafts = need_first(rets, by_id, seed=seed)
    fact_q, fact_jobs = fact_questions(rets, by_id, seed=seed)
    multi = multi_passage(rets, by_id, seed=seed)
    allq = need + fact_q + multi
    # Reuse unanswerable questions already confirmed by blind review (v2); they
    # do not depend on the parser or the question generator.
    v2 = config.ROOT / "benchmarks/earlier/v2" / "benchmark.jsonl"
    if v2.exists():
        for line in open(v2, encoding="utf-8"):
            r = json.loads(line)
            if not r["answerable"] and r.get("verified") is True:
                allq.append({"question": r["question"], "answerable": False, "reference_answer": "",
                             "evidence_chunks": [], "tier": "unanswerable_period",
                             "persona": "", "from": f"v2/{r['id']}"})
    kept = [q for q in allq if not q.get("drop")]
    dropped = [q for q in allq if q.get("drop")]

    # Closed-book test and word overlap for every kept question.
    def finish(q):
        if q["answerable"]:
            book = llm.chat_json(qcheck.CLOSED_BOOK_SYSTEM, q["question"], model=config.CHAT_MODEL)
            g = llm.chat_json(qcheck.GRADE_SYSTEM, f"Question: {q['question']}\nReference: "
                              f"{q['reference_answer']}\nAnswer: {book.get('answer', '')}",
                              model=config.CHECK_MODEL)
            q["known_without_context"] = bool(g.get("match"))
            ev = " ".join(by_id[c].text for c in q["evidence_chunks"])
            q["overlap"] = semantic.lexical_overlap(q["question"], ev)
        return q
    kept = bench._parallel(finish, kept)
    kept = bench.dedupe(kept, threshold=0.93)

    rows = []
    for i, q in enumerate(sorted(kept, key=lambda x: (not x["answerable"], x["tier"]))):
        evidence = []
        for c in q.get("evidence_chunks", []):
            evidence.append({"chunk": c, "quote": "", "span": [by_id[c].start, by_id[c].end]})
        rows.append(dict(q, id=(f"q{i:03d}" if q["answerable"] else f"n{i:03d}"),
                         type=q["tier"], evidence=evidence, verified=None))
    with open(config.BENCH_DIR / "benchmark.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(config.BENCH_DIR / "dropped.jsonl", "w", encoding="utf-8") as f:
        for q in dropped:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    report = {"need_first_drafts": n_drafts, "fact_jobs": dict(fact_jobs),
              "kept_by_tier": dict(Counter(r["tier"] for r in rows)),
              "dropped_by_reason": dict(Counter(q["drop"].split(":")[0] for q in dropped)),
              "known_without_context": sum(bool(r.get("known_without_context")) for r in rows)}
    (config.BENCH_DIR / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return rows
