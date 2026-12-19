"""Benchmark v2: questions a real reader of the filing would ask, each checked
before it is used.

v1 sampled passages evenly over the document, so nearly half its questions came
from exhibit legal text, and the generator added "as disclosed for the quarter
ended ..." to almost every question. v2 changes how questions are made and adds
checks on every question.

Making questions
- Quotas by filing section, weighted toward what readers look up.
- Each candidate is written by a persona with a question type that suits the
  section, in natural phrasing, with the period only where the answer needs it.
- The critic also rates naturalness and whether the question has one answer.

Checking questions (qcheck.py)
- Re-answer: a model from another family answers from the evidence passage
  alone; the reference is kept, replaced by a more complete answer, or the
  question is dropped when the two conflict.
- Ambiguity: every candidate answer in the retrieved passages is listed with its
  period and scope; a question that does not pick out exactly one is dropped.
- Closed book: questions a model answers correctly with no context are tagged,
  since they test memory rather than retrieval.

Unanswerable questions are made by perturbing answerable ones (another period,
company or undisclosed detail) and confirmed by the ambiguity check finding no
fitting candidate.
"""
import json
import random
from collections import Counter

from .. import config, llm
from ..helpers import lexical_overlap, parallel
from . import bench, qcheck
from ..ingest import find_span, load_chunks, load_document

SECTIONS = [  # (first page, last page, name)
    (3, 8, "statements"), (9, 23, "notes"), (24, 32, "mdna"), (33, 33, "controls"),
    (34, 39, "risk_legal"), (40, 41, "other"), (42, 80, "exhibits"),
]
QUOTA = {"statements": 0.15, "notes": 0.25, "mdna": 0.30, "risk_legal": 0.15,
         "controls": 0.03, "other": 0.05, "exhibits": 0.07}
INTENTS = {
    "statements": ["a figure for the quarter or period", "a change versus the prior year or prior period"],
    "notes": ["a figure", "an accounting policy or definition", "a change versus the prior period"],
    "mdna": ["why a result changed (the driver)", "a change versus the prior year", "a figure",
             "what management expects or plans"],
    "risk_legal": ["a risk the company describes", "a legal or regulatory matter"],
    "controls": ["a fact about controls and procedures"],
    "other": ["a fact about share repurchases or other disclosures"],
    "exhibits": ["a fact from an exhibit"],
}
PERSONAS = ["equity analyst", "retail investor", "financial journalist", "credit analyst",
            "NVIDIA employee who holds company stock"]

GEN_SYSTEM = (
    "You help build a test set for a search system over {doc}. You are a {persona}. "
    "Read the passage and write one question you would actually type into a search box "
    "about this filing, asking for {intent}, that this passage answers.\n"
    "- Phrase it as you naturally would, in your own words. Do not copy phrases of more "
    "than two words from the passage apart from names and figures.\n"
    "- Make it self-contained. State the period only where the answer depends on it, in a "
    "natural form such as 'Q2 fiscal 2025', 'end of July 2024' or 'first half of FY25'. "
    "Do not add 'as disclosed in the 10-Q' or similar.\n"
    "- The question must have one answer in this filing: if the passage gives figures for "
    "several periods or segments, say which one you mean.\n"
    "- If the passage supports no question of that kind that a {persona} would really ask, "
    'reply {{"skip": true}}.\n'
    "answer: the complete answer with every figure the question needs. evidence: a verbatim "
    "quote from the passage containing the answer, at most 60 words; for table rows copy the "
    "row text exactly, including ' | ' separators.\n"
    'Reply as JSON: {{"question": "...", "answer": "...", "evidence": "...", '
    '"type": "number|change|explanation|policy|risk|fact"}}'
)

CRITIC_SYSTEM = (
    "Rate a generated evaluation question from 1 to 5 on each criterion.\n"
    "grounded: the evidence alone fully answers the question.\n"
    "standalone: the question is clear without seeing the passage.\n"
    "natural: a person would phrase it this way when searching; stilted or legalistic "
    "phrasing scores low.\n"
    "realistic: a real reader of a quarterly filing would want this information.\n"
    'Reply as JSON: {"grounded": n, "standalone": n, "natural": n, "realistic": n, "reason": "..."}'
)

PERTURB_SYSTEM = (
    "Rewrite a question about {doc} so that the filing cannot answer it, by changing one "
    "detail in a way a careful reader could miss. Use the kind of change named below.\n"
    "period: a nearby period the filing does not report, such as the three months ended "
    "October 27, 2024, or the full fiscal year 2025, while keeping the same metric.\n"
    "breakdown: a finer breakdown the filing does not disclose, such as revenue from one "
    "named customer, one country outside the regions it reports, or one product inside a "
    "segment.\n"
    "Do not swap in another company. Keep the wording natural and as close to the original "
    "as possible. If this kind of change does not fit the question, reply "
    '{{"skip": true}}. Otherwise reply as JSON: {{"question": "...", "changed": "period|breakdown", '
    '"why_unanswerable": "..."}}'
)


def section_of(page):
    for lo, hi, name in SECTIONS:
        if lo <= page <= hi:
            return name
    return "front"


def sample_by_section(chunks, n, seed=0, min_tokens=100):
    rng = random.Random(seed)
    by_sec = {}
    for c in chunks:
        if c.n_tokens >= min_tokens:
            by_sec.setdefault(section_of(c.page_start), []).append(c)
    picks = []
    for sec, share in QUOTA.items():
        pool = by_sec.get(sec, [])
        k = min(len(pool), max(1, round(n * share)))
        picks += [(sec, c) for c in rng.sample(pool, k)]
    return picks


def generate(sec, chunk, rng):
    persona = rng.choice(PERSONAS)
    intent = rng.choice(INTENTS[sec])
    system = GEN_SYSTEM.format(doc=config.DOC_DESCRIPTION, persona=persona, intent=intent)
    out = llm.chat_json(system, f"Passage (pages {chunk.page_start}-{chunk.page_end}):\n{chunk.text}",
                        model=config.JUDGE_MODEL, temperature=0.7)
    return dict(out, source_chunk=chunk.id, section=sec, persona=persona, intent=intent)


def critique(c):
    return llm.chat_json(CRITIC_SYSTEM, json.dumps(
        {k: c.get(k) for k in ("question", "answer", "evidence")}, ensure_ascii=False),
        model=config.JUDGE_MODEL)


def build(n=90, n_unanswerable=20, seed=0, min_score=4):
    """Generate, check and write benchmarks/earlier/v2. Returns the kept rows."""
    config.BENCH_DIR.mkdir(parents=True, exist_ok=True)
    chunks = load_chunks()
    by_id = {c.id: c for c in chunks}
    doc = load_document()
    rng = random.Random(seed)
    picks = sample_by_section(chunks, n, seed)
    jobs = [(sec, c, random.Random(rng.random())) for sec, c in picks]
    cands = parallel(lambda j: generate(*j), jobs)

    stats = Counter(generated=len(cands))
    located = []
    for c in cands:
        if c.get("skip") or not c.get("question"):
            stats["skipped_by_generator"] += 1
            continue
        span = find_span(doc, c.get("evidence", ""))
        if span is None:
            stats["quote_not_found"] += 1
            continue
        c["evidence_span"] = list(span)
        located.append(c)

    scores = parallel(critique, located)
    passed = []
    for c, s in zip(located, scores):
        c["critic"] = s
        if min(s.get(k, 0) for k in ("grounded", "standalone", "natural", "realistic")) < min_score:
            stats["critic_rejected"] += 1
            continue
        passed.append(c)

    checks = parallel(lambda c: qcheck.check_question(c, by_id), passed)
    kept, dropped = [], []
    for c, chk in zip(passed, checks):
        c["checks"] = chk
        if chk["drop"]:
            stats["dropped: " + chk["drop"].split(":")[0]] += 1
            dropped.append(c)
            continue
        if chk.get("reference_replaced"):
            stats["reference_replaced"] += 1
            c["answer"] = chk["reanswer"]
        kept.append(c)
    before = len(kept)
    kept = bench.dedupe(kept)
    stats["duplicates"] = before - len(kept)
    stats["kept"] = len(kept)

    rows = []
    for i, c in enumerate(kept):
        rows.append({
            "id": f"q{i:03d}", "question": c["question"], "reference_answer": c["answer"],
            "evidence": [{"quote": c["evidence"], "span": c["evidence_span"]}],
            "type": c.get("type", "fact"), "answerable": True, "section": c["section"],
            "persona": c["persona"], "intent": c["intent"],
            "overlap": lexical_overlap(c["question"], c["evidence"]),
            "source_chunk": c["source_chunk"], "critic": c["critic"], "checks": c["checks"],
            "known_without_context": c["checks"]["closed_book_correct"], "verified": None})

    neg, neg_stats = build_unanswerable(rows, by_id, n_unanswerable, seed)
    rows += neg
    with open(config.BENCH_DIR / "benchmark.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    bench.export_review_csv(rows)
    with open(config.BENCH_DIR / "dropped.jsonl", "w", encoding="utf-8") as f:
        for c in dropped:  # kept for auditing the checks
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    report = {"answerable": dict(stats), "unanswerable": neg_stats,
              "by_section": dict(Counter(r["section"] for r in rows if r["answerable"])),
              "by_type": dict(Counter(r["type"] for r in rows if r["answerable"])),
              "known_without_context": sum(r.get("known_without_context") is True for r in rows)}
    (config.BENCH_DIR / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return rows


def build_unanswerable(rows, by_id, n, seed=0):
    """Perturb answerable questions so the filing cannot answer them, alternating
    period and breakdown changes, and keep those whose retrieved passages hold no
    fitting candidate."""
    rng = random.Random(seed)
    parents = [r for r in rows if r.get("answerable") and r["type"] in ("number", "change", "fact")]
    rng.shuffle(parents)
    system = PERTURB_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    jobs = [(r, "period" if i % 2 == 0 else "breakdown") for i, r in enumerate(parents[: n * 2])]
    drafts = parallel(lambda j: dict(llm.chat_json(system, f"Kind of change: {j[1]}\nQuestion: {j[0]['question']}",
                                                         model=config.JUDGE_MODEL, temperature=0.7),
                                            parent=j[0]["id"]), jobs)
    drafts = [d for d in drafts if not d.get("skip") and d.get("question")]
    verdicts = parallel(lambda d: qcheck.candidates(d["question"], by_id), drafts)
    kept = [d for d, v in zip(drafts, verdicts) if not v.get("fitting")]
    out = [{"id": f"n{j:03d}", "question": d["question"], "reference_answer": "", "evidence": [],
            "type": "unanswerable", "answerable": False, "parent": d["parent"],
            "changed": d.get("changed"), "why_unanswerable": d.get("why_unanswerable"),
            "verified": None} for j, d in enumerate(kept[:n])]
    return out, {"drafted": len(drafts), "confirmed": len(kept), "kept": len(out),
                 "by_change": dict(Counter(d.get("changed") for d in kept[:n]))}


def rebuild_unanswerable(n=20, seed=0):
    """Replace only the unanswerable questions of an existing benchmark."""
    rows = bench.load()
    by_id = {c.id: c for c in load_chunks()}
    pos = [r for r in rows if r["answerable"]]
    neg, stats = build_unanswerable(pos, by_id, n, seed)
    with open(config.BENCH_DIR / "benchmark.jsonl", "w", encoding="utf-8") as f:
        for r in pos + neg:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(stats)
    return neg


def apply_reviews(review_dir=None, min_natural=3):
    """Copy blind-review labels into the benchmark. Answerable questions are
    verified when the reviewer found the reference correct and the question
    unique; unanswerable ones are kept only if the reviewer confirmed them and
    found them natural enough to be a fair test."""
    review_dir = review_dir or config.BENCH_DIR / "question_review"
    labels = {}
    for name in ("review_a.jsonl", "review_b.jsonl", "review_c2.jsonl"):
        for line in open(review_dir / name, encoding="utf-8"):
            v = json.loads(line)
            labels[v["id"]] = v
    rows, removed = [], []
    for r in bench.load():
        v = labels.get(r["id"])
        if v is None:
            rows.append(r)
            continue
        r["review"] = v
        if r["answerable"]:
            r["verified"] = v["reference"] == "correct" and v["unique"]
            rows.append(r)
        elif v["unanswerable"] and not v.get("partial_answer") and v["natural"] >= min_natural:
            r["verified"] = True
            rows.append(r)
        else:
            removed.append(r["id"])
    with open(config.BENCH_DIR / "benchmark.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = {"answerable": sum(r["answerable"] for r in rows),
               "answerable_verified": sum(r["answerable"] and r["verified"] is True for r in rows),
               "unanswerable_kept": sum(not r["answerable"] for r in rows),
               "unanswerable_removed": removed}
    print(summary)
    return summary
