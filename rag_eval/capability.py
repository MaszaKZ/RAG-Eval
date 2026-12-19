"""Capability benchmark: what the RAG system can and cannot do.

Each item names the capability it tests and the behaviour expected of the system:

    answer           give the facts in the key points
    partial          give the facts that are in the filing and say what is missing
    refuse           say the filing does not answer it, without inventing figures
    correct_premise  point out that the question's premise is wrong, with the facts

References are key points ("nuggets"): short facts that can each be checked
against an answer and against the retrieved context. Scoring per item:

    context_recall   share of key points stated somewhere in the retrieved passages
    answer_recall    share of key points the answer states correctly
    contradicted     the answer states a key-point fact wrongly
    behaviour_ok     the answer does what `expected` asks (refuses, flags the gap,
                     corrects the premise), judged separately from the facts

Capabilities: read_precisely (confusable periods), compute (changes between
periods), integrate (figure plus reason from different passages), find (need-
first questions), summarize (section-wide, many key points), partial,
refuse, false_premise, and robust_wording (reworded variants of answer items).
"""
import json
import os
import re
from pathlib import Path
import random
from collections import Counter, defaultdict

from . import bench, config, facts, llm, metrics, qcheck, semantic
from .bench_v2 import SECTIONS, section_of
from .bench_v3 import PERSONAS, _distinct_value, _num, _phrase, _value_text, salient_metrics
from .ingest import load_chunks

V3 = "benchmarks/earlier/v3"

NUGGET_SYSTEM = (
    "Split a verified answer to a question about {doc} into key points: short, self-contained "
    "facts that each state one figure or one claim with its period and scope, so each can be "
    "checked on its own against another answer. Leave out filler and anything the note says "
    "is unsupported; add any fact the note says is missing. "
    'Reply as JSON: {{"nuggets": ["...", ...]}}'
)

SECTION_NUGGET_SYSTEM = (
    "A broad question is asked about {doc}. From the passages of the relevant section, list "
    "the key points a complete answer must contain: each a short, self-contained fact. Cover "
    "every distinct item the section gives (for a list of risks, each risk; for legal matters, "
    "each proceeding and its status), at most 15, most important first. Use only the passages. "
    'Reply as JSON: {{"nuggets": ["...", ...]}}'
)

PARTIAL_SYSTEM = (
    "Write a natural two-part search question about {doc}. Part one asks for the fact below, "
    "which the filing reports. Part two asks for a closely related detail a reader would "
    "plausibly want but that a 10-Q like this does not disclose (for example the same figure "
    "for a single named customer, a single country, a product inside a platform, a margin the "
    "filing does not break out, or a figure for a future period). Avoid absurd premises. "
    'Reply as JSON: {{"question": "...", "missing": "the part the filing does not answer", '
    '"missing_alone": "part two as a standalone question"}}'
)

PREMISE_SYSTEM = (
    "Write a natural question about {doc} that assumes the wrong direction of a change, the "
    "way a reader who misremembered might ask (e.g. asking why something fell when it rose). "
    'Fact: {fact}. Reply as JSON: {{"question": "..."}}'
)

CONTEXT_RECALL_SYSTEM = (
    "For each key point, decide whether the passages state it (same figure within rounding, "
    "same period and scope). "
    'Reply as JSON: {"stated": [true, false, ...]}'
)

ANSWER_SCORE_SYSTEM = (
    "Score a system's answer to a question about a company filing.\n"
    "For each key point: covered (the answer states it correctly, rounding and units may "
    "differ), contradicted (the answer states a different figure, period or fact for it), or "
    "missing.\n"
    "Then judge the behaviour against what was expected:\n"
    "- answer: the answer attempts to answer (any refusal is wrong).\n"
    "- partial: the answer gives what it can and clearly says the missing part ({missing}) "
    "is not available, without inventing it.\n"
    "- refuse: the answer says the information is not available and gives no invented figure "
    "for what was asked (mentioning related figures from other periods is fine if labelled).\n"
    "- correct_premise: the answer points out the premise is wrong ({truth}).\n"
    "invented: true if the answer states a specific figure or fact for what was asked that is "
    "not in the key points and not labelled as uncertain.\n"
    'Reply as JSON: {{"points": ["covered|contradicted|missing", ...], "behaviour_ok": true, '
    '"invented": false, "reason": "one sentence"}}'
)


def _load(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def _nuggets_from_answer(question, answer, note=""):
    out = llm.chat_json(NUGGET_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                        f"Question: {question}\nAnswer: {answer}\nReviewer note: {note or 'none'}",
                        model=config.CHECK_MODEL)
    return [n for n in out.get("nuggets") or [] if isinstance(n, str) and n.strip()]


def _section_chunks(evidence, chunks):
    secs = {section_of(c.page_start) for c in chunks if c.id in set(evidence)}
    return [c for c in chunks if section_of(c.page_start) in secs]


# ---------------------------------------------------------------- items

def build_items(seed=0):
    rng = random.Random(seed)
    chunks = load_chunks()
    by_id = {c.id: c for c in chunks}
    fidx = {f["id"]: f for f in facts.load_index()}
    rows = _load(f"{config.ROOT}/{V3}/benchmark.jsonl")
    items = []

    def add(**kw):
        items.append(dict(kw, verified=kw.get("verified")))

    for r in rows:
        tier, rev = r["tier"], r.get("review") or {}
        if tier == "confusable":
            f = fidx[r["fact_ids"][0]]
            add(source=r["id"], capability="read_precisely", expected="answer", question=r["question"],
                nuggets=[f"{r['question'].rstrip('?')}: {r['reference_answer']}"],
                evidence_chunks=r["evidence_chunks"], verified=r.get("verified"))
        elif tier == "comparison":
            cur, base = fidx[r["fact_ids"][0]], fidx[r["fact_ids"][1]]
            add(source=r["id"], capability="compute", expected="answer", question=r["question"],
                nuggets=[r["reference_answer"]], evidence_chunks=r["evidence_chunks"],
                verified=r.get("verified"))
        elif tier == "multi_passage":
            add(source=r["id"], capability="integrate", expected="answer", question=r["question"],
                nuggets=_nuggets_from_answer(r["question"], r["reference_answer"]),
                evidence_chunks=r["evidence_chunks"], verified=r.get("verified"))
        elif tier == "need_first":
            # Unverified ones are repaired from the reviewer's note and re-reviewed.
            add(source=r["id"], capability="find", expected="answer", question=r["question"],
                nuggets=_nuggets_from_answer(r["question"], r["reference_answer"], rev.get("note", "")),
                evidence_chunks=r["evidence_chunks"],
                verified=True if r.get("verified") else None)
        elif tier in ("unanswerable_period",):
            add(source=r["id"], capability="refuse", expected="refuse", question=r["question"],
                nuggets=[], evidence_chunks=[], verified=True)
        elif tier == "unanswerable_near":
            add(source=r["id"], capability="partial", expected="partial", question=r["question"],
                nuggets=[], missing=r.get("near_miss", "the figure for the period asked"),
                evidence_chunks=r["evidence_chunks"], verified=True)

    # Broad questions: one per topic, key points from the whole section.
    broad = [r for r in rows if r["tier"] == "broad"]
    kept = bench.dedupe(broad, threshold=0.8)
    for r in kept:
        sec = _section_chunks(r["evidence_chunks"], chunks)[:40]
        passages = "\n\n".join(f"[{c.id}] {c.text}" for c in sec)
        out = llm.chat_json(SECTION_NUGGET_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                            f"Question: {r['question']}\n\nPassages:\n{passages}", model=config.JUDGE_MODEL)
        add(source=r["id"], capability="summarize", expected="answer", question=r["question"],
            nuggets=[n for n in out.get("nuggets") or [] if isinstance(n, str)],
            evidence_chunks=[c.id for c in sec], verified=None)

    items += partial_items(by_id, rng)
    items += premise_items(by_id, rng)
    for i, it in enumerate(items):
        it["id"] = f"i{i:03d}"
        it["wording"] = "original"
    return items


def partial_items(by_id, rng, n=10):
    """Two-part questions: one part the filing answers, one it does not."""
    from .retrieve import build as build_ret
    index = facts.load_index()
    groups = salient_metrics(list(facts.confusable_groups(index).values()))
    rng.shuffle(groups)
    picks = [f for fs in groups for f in [_distinct_value(fs, "Q2FY25") or _distinct_value(fs, "AT_2024-07-28")] if f][: n * 2]
    system = PARTIAL_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    drafts = bench._parallel(lambda f: dict(llm.chat_json(
        system, f"Fact: {f['metric']}{' (' + f['scope'] + ')' if f.get('scope') else ''}, "
                f"{f['period']}: {_value_text(f)}", model=config.JUDGE_MODEL, temperature=0.7), fact=f), picks)
    hyb = build_ret("hybrid")
    out = []
    for d in drafts:
        if not d.get("question") or not d.get("missing_alone"):
            continue
        chk = qcheck.candidates(d["missing_alone"], by_id)
        if chk["fitting"]:
            continue  # the "missing" part is actually in the filing
        f = d["fact"]
        out.append({"source": f["id"], "capability": "partial", "expected": "partial",
                    "question": d["question"], "nuggets": [f"{f['metric']} ({f['period']}): {_value_text(f)}"],
                    "missing": d["missing"], "evidence_chunks": [f["chunk"]], "verified": None})
        if len(out) >= n:
            break
    return out


def premise_items(by_id, rng, n=8):
    """Questions that assume the wrong direction of a real, sizeable change."""
    index = facts.load_index()
    groups = salient_metrics(list(facts.confusable_groups(index).values()))
    rng.shuffle(groups)
    pairs = []
    for fs in groups:
        for cur, prev in (("Q2FY25", "Q2FY24"), ("AT_2024-07-28", "AT_2024-01-28"), ("H1FY25", "H1FY24")):
            a, b = _distinct_value(fs, prev), _distinct_value(fs, cur)
            if a and b and _num(a["value"]) and _num(b["value"]) is not None:
                x, y = _num(a["value"]), _num(b["value"])
                if x and x > 0 and y > 0 and abs(y - x) / x >= 0.10:
                    pairs.append((a, b))
                    break
        if len(pairs) >= n:
            break
    out = []
    for a, b in pairs:
        rose = _num(b["value"]) > _num(a["value"])
        truth = (f"{b['metric']} {'rose' if rose else 'fell'} from {_value_text(a)} ({a['period']}) "
                 f"to {_value_text(b)} ({b['period']})")
        q = llm.chat_json(PREMISE_SYSTEM.format(doc=config.DOC_DESCRIPTION, fact=truth),
                          "Write the question.", model=config.JUDGE_MODEL, temperature=0.7).get("question")
        if q:
            out.append({"source": f"{a['id']}+{b['id']}", "capability": "false_premise",
                        "expected": "correct_premise", "question": q, "nuggets": [truth], "truth": truth,
                        "evidence_chunks": sorted({a["chunk"], b["chunk"]}), "verified": True})
    return out


def add_variants(items, types=("paraphrase", "casual", "chinese", "keywords")):
    """Reworded copies of verified answer items, kept when judged equivalent."""
    base = [it for it in items if it["expected"] == "answer" and it.get("verified")
            and it["capability"] in ("read_precisely", "compute", "find")]
    rows = [{"id": it["id"], "question": it["question"], "type": it["capability"],
             "reference_answer": "; ".join(it["nuggets"]), "evidence": []} for it in base]
    groups = bench._parallel(semantic.make_variants, rows)
    by = {it["id"]: it for it in base}
    out = []
    for g in groups:
        for v in g:
            if v["equivalent"] and v["variant"] in types:
                parent = by[v["parent"]]
                out.append(dict(parent, id=v["id"], question=v["question"], wording=v["variant"],
                                parent=parent["id"], capability_base=parent["capability"]))
    return out


def items_path(name="items.jsonl"):
    """RAG_ITEMS points a pipeline run at its own item file."""
    override = os.environ.get("RAG_ITEMS")
    return Path(override) if override and name == "items.jsonl" else config.ROOT / V3 / name


def out_dir():
    """RAG_RUN_DIR keeps a pipeline run's results apart from earlier ones."""
    return Path(os.environ.get("RAG_RUN_DIR") or config.ROOT / "results/earlier/v3")


def family(model):
    """Provider family of a model name, to keep writer, reviewer, grader and
    answerer apart: 'anthropic/claude-haiku-5.5' -> 'anthropic', 'gpt-4.1' -> 'openai'."""
    if "/" in model:
        return model.split("/")[0]
    return "openai" if model.startswith(("gpt-", "text-embedding", "o1", "o3", "o4")) else model


def prompt_fingerprint(system=None, retriever="dense", k=config.DEFAULT_K):
    """Short hash of everything that defines the system under test: its prompts
    (for the active RAG_PROMPT_SET), models, retriever and k. A test set is only
    held out for the first fingerprint scored on it; the pipeline logs each one."""
    import hashlib
    from . import answer as ans, sections as sec
    general = system == "general" or (system is not None and config.PROMPT_SET == "general")
    prompts = [ans.SYSTEM if system is None else ans.SYSTEM_GENERAL if general else ans.SYSTEM_SLOTCHECK]
    if retriever in ("routed", "decomposed"):
        prompts += ([ans.SYSTEM_SECTION_GENERAL, sec.ROUTE_SYSTEM_GENERAL, sec.SELECT_SYSTEM_GENERAL]
                    if config.PROMPT_SET == "general" or general else
                    [ans.SYSTEM_SECTION, sec.ROUTE_SYSTEM, sec.SELECT_SYSTEM])
    if retriever == "decomposed":
        prompts.append(sec.DECOMPOSE_SYSTEM)
    # Retrievers that plan their searches with a prompt of their own.
    from . import retrieve as ret
    own = {"perperiod": [ret.SPLIT_SYSTEM], "docroute": [ret.ROUTE_DOC_SYSTEM],
           "rerank": [ret.RERANK_SYSTEM]}
    prompts += own.get(retriever, [])
    if config.TRANSLATE_QUERIES:
        prompts.append(ret.TRANSLATE_SYSTEM_GENERAL if config.PROMPT_SET == "general" else ret.TRANSLATE_SYSTEM)
    parts = prompts + [retriever, str(k), config.CHAT_MODEL, config.EMBED_MODEL, config.PARSER,
                       str(config.CHUNK_MIN_TOKENS), str(config.CHUNK_MAX_TOKENS),
                       str(config.TRANSLATE_QUERIES)]
    if config.CONTEXT:
        parts.append("heading chains, each chunk indexed with and without them")
    # Added only when in use, so fingerprints recorded before these existed stay the same.
    if retriever in ("picked", "split"):
        parts += [sec.PICK_SYSTEM, config.PICK_MODEL] + ([f"pick from {config.PICK_DEPTH}"] if config.PICK_DEPTH != 20 else [])
    if retriever == "split":
        parts.append(sec.DECOMPOSE_SYSTEM)
    if config.UNITS:
        parts.append("units " + config.UNITS)
    if config.QUERY_FORM:
        parts += [ret.HYDE_SYSTEM if config.QUERY_FORM == "hyde" else ret.REWRITE_SYSTEM, config.PICK_MODEL]
    if config.QUESTIONS:
        from .ingest import QUESTION_SYSTEM
        parts += [QUESTION_SYSTEM, str(config.QUESTIONS_PER_PASSAGE), config.CHECK_MODEL]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:12]


def save(items, name="items.jsonl"):
    path = items_path(name)
    with open(path, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    return path


def load(name="items.jsonl"):
    return _load(items_path(name))


# ---------------------------------------------------------------- scoring

def rules_version():
    """Short hash of the program grader's source, saved with every row it may
    have graded, so a score can be traced to the rules that produced it."""
    import hashlib
    return hashlib.sha256((Path(__file__).parent / "progscore.py").read_bytes()).hexdigest()[:10]


def context_recall(cn, ctx, grader="model"):
    """Share of key points stated in the retrieved passages, and who decided.
    With the cascade grader, key points that are all figures are checked by the
    program against the passage text (no model call, any chunking)."""
    if not cn:
        return None, None
    if not ctx:
        return 0.0, "program"
    if grader == "cascade":
        from . import progscore
        pool = progscore.answer_figures(ctx)
        pts = [progscore.point(n, pool) for n in cn]
        if all(p is not None for p in pts):
            return sum(p == "covered" for p in pts) / len(cn), "program"
        if os.environ.get("RAG_RECALL_MODEL", "1") == "0":
            # Context recall is a diagnostic and does not enter "fully correct";
            # it is the largest grading cost, so it can be skipped where the
            # program cannot compute it.
            return None, "skipped"
    st = llm.chat_json(CONTEXT_RECALL_SYSTEM, "Key points:\n" + "\n".join(
        f"{i + 1}. {n}" for i, n in enumerate(cn)) + f"\n\nPassages:\n{ctx}",
        model=config.CHECK_MODEL).get("stated") or []
    return sum(bool(x) for x in st[:len(cn)]) / len(cn), "model"


def grade_answer(it, text, grader="model"):
    """Points, behaviour and invented flag for one answer.

    grader="cascade": the program grader's verdict is used when it is one of the
    two kinds that matched the model grader on 99.6% and 100% of cached answers:
    every key point is a figure and all are found (fully correct), or an
    answerable item was refused. Everything else goes to the model grader."""
    if grader == "cascade":
        from . import progscore
        g = progscore.grade(it, text)
        refused = text.lstrip().upper().startswith("NOT FOUND")
        all_numeric = all(p is not None for p in g["points"])
        if (g["decided"] and g["full"] and all_numeric) or (it["expected"] == "answer" and refused):
            return {"points": [p or "missing" for p in g["points"]], "behaviour_ok": bool(g["behaviour_ok"]),
                    "invented": False, "reason": "graded by program", "graded_by": "program"}
    sc = llm.chat_json(
        ANSWER_SCORE_SYSTEM.format(missing=it.get("missing", "-"), truth=it.get("truth", "-")),
        f"Question: {it['question']}\nExpected behaviour: {it['expected']}\nKey points:\n"
        + ("\n".join(f"{i + 1}. {n}" for i, n in enumerate(it["nuggets"])) or "(none)")
        + f"\n\nSystem answer: {text}", model=config.CHECK_MODEL)
    return {"points": (sc.get("points") or [])[:len(it["nuggets"])], "behaviour_ok": bool(sc.get("behaviour_ok")),
            "invented": bool(sc.get("invented")), "reason": sc.get("reason", ""), "graded_by": "model"}


def run(retrievers=("bm25", "dense", "hybrid"), k=config.DEFAULT_K, threshold=config.DEFAULT_THRESHOLD,
        include_unverified=False, system=None, tag="", cite=False, ids=None, grader=None):
    """system: answer prompt variant passed to answer.answer; tag: suffix for
    the result files, so variants of the RAG system can be compared.
    grader: "model" (every answer graded by the model, the default) or
    "cascade" (program first, model for the rest); RAG_GRADER sets the default."""
    from .answer import answer
    grader = grader or os.environ.get("RAG_GRADER", "model")
    from .retrieve import build as build_ret
    items = [it for it in load() if it.get("verified") or include_unverified]
    if ids is not None:
        keep = set(ids)
        items = [it for it in items if it["id"] in keep]
    by_id = {c.id: c for c in load_chunks()}
    report, rows_out = {}, []
    for name in retrievers:
        ret = build_ret(name)

        def one(it):
            res = answer(it["question"], ret, by_id, k, threshold, system=system, cite=cite)
            ctx = "\n\n".join(f"[{c}] {by_id[c].text}" for c in res.get("retrieved", []))
            # Computed results (a change, a percentage) are never stated in the
            # passages; context recall checks the raw facts they are computed from.
            cn = it.get("context_nuggets") or it["nuggets"]
            if ret.name == "fulldoc":
                cn = []  # the whole filing is the context; nothing to measure
            recall, recall_by = context_recall(cn, ctx, grader)
            text = res.get("answer", "") if res.get("found") else ("NOT FOUND. " + res.get("answer", ""))
            sc = grade_answer(it, text, grader)
            pts = sc["points"]
            return {"id": it["id"], "retriever": name, "capability": it["capability"],
                    "wording": it.get("wording", "original"), "parent": it.get("parent"),
                    "expected": it["expected"], "found": bool(res.get("found")), "answer": text,
                    "retrieved": res.get("retrieved", []), "context_recall": recall,
                    "answer_recall": (sum(p == "covered" for p in pts) / len(it["nuggets"])) if it["nuggets"] else None,
                    "contradicted": any(p == "contradicted" for p in pts),
                    "points": pts,  # per key point, for rescoring on required points only
                    "behaviour_ok": sc["behaviour_ok"], "invented": sc["invented"],
                    "reason": sc["reason"], "graded_by": sc["graded_by"], "recall_by": recall_by,
                    "grader_rules": rules_version() if grader == "cascade" else None,
                    "route": getattr(ret, "routes", {}).get(it["question"]),
                    "cite": check_citations(res, by_id, res.get("retrieved", [])) if cite else None}

        rows_out += bench._parallel(one, items)
    report = summarize(rows_out, retrievers, {it["id"]: it for it in items})
    out = out_dir()
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"capability_rows{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows_out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out / f"capability_report{tag}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                                     encoding="utf-8")
    print_report(report, retrievers)
    return report


def _ci(xs):
    xs = [float(x) for x in xs if x is not None]
    return metrics.bootstrap_ci(xs) if xs else None


def _full(row, items=None):
    """Fully correct, on the required key points when the item is known
    (strict_full); otherwise on every key point."""
    it = (items or {}).get(row["id"])
    if it is not None:
        return strict_full(row, it)
    return (row["answer_recall"] == 1.0 and not row["contradicted"] and row["behaviour_ok"]) \
        if row["answer_recall"] is not None else row["behaviour_ok"]


def summarize(rows, retrievers, items=None):
    """items: {id: item}; when given, fully_correct uses the required key
    points, the definition the report uses."""
    report = {}
    for name in retrievers:
        rs = [r for r in rows if r["retriever"] == name]
        caps = defaultdict(list)
        for r in rs:
            key = r["capability"] if r["wording"] == "original" else f"robust_wording:{r['wording']}"
            caps[key].append(r)
        entry = {}
        for cap, group in sorted(caps.items()):
            answer_type = [g for g in group if g["expected"] in ("answer", "partial", "correct_premise")]
            entry[cap] = {
                "n": len(group),
                "context_recall": _ci([g["context_recall"] for g in group]),
                "answer_recall": _ci([g["answer_recall"] for g in group]),
                "fully_correct": _ci([_full(g, items) for g in group]),
                "behaviour_ok": _ci([g["behaviour_ok"] for g in group]),
                "contradicted": _ci([g["contradicted"] for g in answer_type]) if answer_type else None,
                "invented": _ci([g["invented"] for g in group]),
            }
        report[name] = entry
    return report


def _f(ci):
    return "-" if not ci else f"{ci[0]:.2f}"


def print_report(report, retrievers):
    print("\n| retriever | capability | n | context recall | answer recall | fully correct | "
          "behaviour ok | contradicted | invented |")
    print("|---|---|---|---|---|---|---|---|---|")
    for name in retrievers:
        for cap, e in report[name].items():
            print(f"| {name} | {cap} | {e['n']} | {_f(e['context_recall'])} | {_f(e['answer_recall'])} | "
                  f"{_f(e['fully_correct'])} | {_f(e['behaviour_ok'])} | {_f(e['contradicted'])} | "
                  f"{_f(e['invented'])} |")


def compare(tag_a="", tag_b="_slotcheck", retrievers=("bm25", "dense", "hybrid")):
    """Paired before/after comparison of two runs of the RAG system, per
    capability: fully correct, behaviour, invented answers, and over-refusal
    (answer items the system declined to answer)."""
    def rows(tag):
        return {(r["retriever"], r["id"]): r for r in
                _load(out_dir() / f"capability_rows{tag}.jsonl")}
    a, b = rows(tag_a), rows(tag_b)
    items = {it["id"]: it for it in load()}
    full = lambda r: _full(r, items)
    out = {}
    for name in retrievers:
        caps = defaultdict(list)
        for key, ra in a.items():
            if key[0] != name or key not in b:
                continue
            rb = b[key]
            cap = ra["capability"] if ra["wording"] == "original" else "robust_wording"
            caps[cap].append((ra, rb))
            caps["ALL"].append((ra, rb))
        out[name] = {}
        for cap, pairs in sorted(caps.items()):
            fa = [float(full(x)) for x, _ in pairs]
            fb = [float(full(y)) for _, y in pairs]
            ans = [(x, y) for x, y in pairs if x["expected"] == "answer"]
            out[name][cap] = {
                "n": len(pairs),
                "fully_correct": (sum(fa) / len(fa), sum(fb) / len(fb)),
                "p_not_better": metrics.paired_bootstrap(fa, fb),
                "behaviour_ok": (sum(x["behaviour_ok"] for x, _ in pairs) / len(pairs),
                                 sum(y["behaviour_ok"] for _, y in pairs) / len(pairs)),
                "invented": (sum(x["invented"] for x, _ in pairs) / len(pairs),
                             sum(y["invented"] for _, y in pairs) / len(pairs)),
                "over_refusal": ((sum(not x["found"] for x, _ in ans) / len(ans),
                                  sum(not y["found"] for _, y in ans) / len(ans)) if ans else None),
            }
    path = out_dir() / f"compare{tag_a or '_baseline'}{tag_b}.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("| retriever | capability | n | fully correct before -> after | P(not better) | "
          "behaviour ok | invented | refused answerable |")
    print("|---|---|---|---|---|---|---|---|")
    for name in retrievers:
        for cap, e in out[name].items():
            orr = e["over_refusal"]
            print(f"| {name} | {cap} | {e['n']} | {e['fully_correct'][0]:.2f} -> {e['fully_correct'][1]:.2f} | "
                  f"{e['p_not_better']:.2f} | {e['behaviour_ok'][0]:.2f} -> {e['behaviour_ok'][1]:.2f} | "
                  f"{e['invented'][0]:.2f} -> {e['invented'][1]:.2f} | "
                  + (f"{orr[0]:.2f} -> {orr[1]:.2f}" if orr else "-") + " |")
    return out


def strict_full(row, item):
    """Fully correct on the required key points: every required point covered,
    none contradicted, and the expected behaviour. Supporting points count only
    toward answer recall. Items without a 'required' list require every point."""
    if not item["nuggets"]:
        return row["behaviour_ok"]
    pts = row.get("points") or []
    req = item.get("required") or [True] * len(item["nuggets"])
    if len(pts) < len(req):
        return False
    need = [p for p, r in zip(pts, req) if r]
    return all(p == "covered" for p in need) and not any(p == "contradicted" for p in pts) and row["behaviour_ok"]


EXTRA_CAPABILITIES = ("out_of_scope", "injection")  # added by extra_items after the main runs


def rescore(tags, retrievers=None, exclude=()):
    """Recompute the capability table for several saved runs under the current
    items (dropped variants removed, required points applied). exclude: item
    capabilities to leave out, e.g. EXTRA_CAPABILITIES for the 172 core items
    every run has."""
    items = {it["id"]: it for it in load()}
    table = defaultdict(dict)
    for tag in tags:
        for r in _load(out_dir() / f"capability_rows{tag}.jsonl"):
            it = items.get(r["id"])
            if it is None or not it.get("verified") or (retrievers and r["retriever"] not in retrievers):
                continue
            if it["capability"] in exclude:
                continue
            cap = it["capability"] if it.get("wording", "original") == "original" else "robust_wording"
            for c in (cap, "ALL"):
                table[(tag, r["retriever"])].setdefault(c, []).append(r | {"_full": strict_full(r, it)})
    return table


# ---------------------------------------------------------------- citations

CITE_JUDGE_SYSTEM = (
    "Check the citations in an answer about a company filing. For each claim, decide whether "
    "its cited passages state it: supported (the passages state the claim with the same "
    "figures, period and scope), partial (only part of the claim is stated), or unsupported "
    "(the passages do not state it, or state a different figure, period or scope). Judge each "
    "claim only against its own cited passages. "
    'Reply as JSON: {"verdicts": ["supported|partial|unsupported", ...]}'
)


def _qnorm(s):
    return " ".join(re.sub(r"[|$\u2019'\"]", " ", (s or "").lower()).split())


def quote_in(quote, text):
    """A quote counts as exact if every piece (split at ellipses) appears in the
    passage, ignoring case, spacing, table bars and quote marks."""
    t = _qnorm(text)
    pieces = [p for p in (_qnorm(x) for x in re.split(r"\.\.\.|\u2026", quote or "")) if p]
    return bool(pieces) and all(p in t for p in pieces)


def check_citations(out, by_id, context_ids):
    claims = [c for c in (out.get("claims") or []) if isinstance(c, dict) and c.get("text")]
    ctx = set(context_ids)
    n_cit = q_ok = in_ctx = 0
    blocks = []
    for i, c in enumerate(claims):
        cites = [x for x in (c.get("citations") or []) if isinstance(x, dict)]
        ids = []
        for x in cites:
            n_cit += 1
            cid = x.get("id")
            if cid in ctx:
                in_ctx += 1
            if cid in by_id and quote_in(x.get("quote"), by_id[cid].text):
                q_ok += 1
            if cid in by_id and cid not in ids:
                ids.append(cid)
        c["_ids"] = ids
        if ids:
            passages = "\n".join(f"[{cid}] {by_id[cid].text[:2500]}" for cid in ids)
            blocks.append(f"Claim {len(blocks) + 1}: {c['text']}\nCited passages:\n{passages}")
    verdicts = []
    if blocks:
        verdicts = llm.chat_json(CITE_JUDGE_SYSTEM, "\n\n".join(blocks),
                                 model=config.CHECK_MODEL).get("verdicts") or []
    cited = [c for c in claims if c["_ids"]]
    v = (verdicts + ["unsupported"] * len(cited))[:len(cited)]
    detail = [{"text": c["text"], "ids": c["_ids"], "verdict": vv,
               "quotes": [x.get("quote") for x in (c.get("citations") or []) if isinstance(x, dict)]}
              for c, vv in zip(cited, v)]
    return {"detail": detail, "claims": len(claims), "cited_claims": len(cited), "citations": n_cit,
            "quotes_exact": q_ok, "ids_in_context": in_ctx,
            "supported": sum(x == "supported" for x in v), "partial": sum(x == "partial" for x in v),
            "unsupported": sum(x == "unsupported" for x in v)}


def citation_summary(tag, ret):
    items = {it["id"]: it for it in load()}
    rows = [r for r in _load(out_dir() / f"capability_rows{tag}.jsonl")
            if r["retriever"] == ret and items.get(r["id"], {}).get("verified") and r.get("cite")]
    tot = Counter()
    for r in rows:
        tot.update({k: v for k, v in r["cite"].items() if k != "detail"})
    answered = [r for r in rows if r["cite"]["claims"]]
    return {"answers_with_claims": len(answered), **dict(tot),
            "quote_exact_rate": tot["quotes_exact"] / max(tot["citations"], 1),
            "cited_in_context_rate": tot["ids_in_context"] / max(tot["citations"], 1),
            "claims_cited_rate": tot["cited_claims"] / max(tot["claims"], 1),
            "supported_rate": tot["supported"] / max(tot["cited_claims"], 1),
            "supported_or_partial_rate": (tot["supported"] + tot["partial"]) / max(tot["cited_claims"], 1)}
