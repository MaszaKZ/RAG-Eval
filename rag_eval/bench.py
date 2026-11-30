"""Build a RAG benchmark from the document.

Pipeline:
  1. Sample source chunks evenly across the document.
  2. An LLM writes a question, a reference answer and a verbatim evidence quote.
  3. Filters: the quote must exist in the document (string match, no LLM);
     an LLM critic scores groundedness, standalone wording and realism;
     near-duplicate questions are dropped by embedding similarity.
  4. Unanswerable questions: plausible questions the filing does not answer,
     kept only when a judge confirms the top retrieved chunks lack the answer.
  5. Export a CSV for human spot checks; verified rows form the gold subset.

Evidence is stored as a character span, so the labels survive re-chunking.
"""
import csv
import json
import random
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import config, llm
from .ingest import find_span, load_chunks, load_document
from . import semantic  # semantic imports bench too; resolve the name at call time

GEN_SYSTEM = (
    "You write evaluation questions for a retrieval system over NVIDIA's Form 10-Q "
    "for the quarter ended July 28, 2024. Given one passage, write a question that "
    "a financial analyst might ask and that this passage answers. Rules: the question "
    "must make sense on its own (name the metric and the period; never say 'the passage' "
    "or 'the text'); write the question in your own words, the way someone who has not "
    "read the passage would ask, and reuse no phrase of more than two words from it "
    "apart from names and figures; the evidence must be copied verbatim from the "
    "passage, at most 50 words; prefer specific facts and figures. Reply as JSON: "
    '{"question": "...", "answer": "...", "evidence": "...", '
    '"type": "number|fact|explanation"}'
)

CRITIC_SYSTEM = (
    "Rate a generated evaluation question from 1 to 5 on three criteria. "
    "grounded: the evidence alone fully answers the question. "
    "standalone: the question is clear without seeing the passage. "
    "realistic: a real user of this filing would ask it. "
    'Reply as JSON: {"grounded": n, "standalone": n, "realistic": n, "reason": "..."}'
)

NEG_SYSTEM = (
    "Write questions a user might ask about NVIDIA's Form 10-Q for the quarter ended "
    "July 28, 2024, that this filing cannot answer: other periods not reported, other "
    "companies, forward guidance numbers it does not give, internal details it does "
    "not disclose. Make them sound as natural as answerable ones. Reply as JSON: "
    '{"questions": ["...", ...]}'
)

ANSWERABLE_SYSTEM = (
    "Decide whether the passages contain enough information to answer the question. "
    'Reply as JSON: {"answerable": true|false, "reason": "..."}'
)


def _parallel(fn, items):
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        return list(pool.map(fn, items))


def sample_chunks(chunks, n, seed=0, min_tokens=100):
    """Evenly spaced over the document, with jitter, so every section is covered."""
    pool = [c for c in chunks if c.n_tokens >= min_tokens]
    rng = random.Random(seed)
    if n >= len(pool):
        return pool
    step = len(pool) / n
    return [pool[min(int(i * step + rng.random() * step), len(pool) - 1)] for i in range(n)]


def generate_candidate(chunk):
    out = llm.chat_json(GEN_SYSTEM, f"Passage (pages {chunk.page_start}-{chunk.page_end}):\n{chunk.text}",
                        model=config.JUDGE_MODEL, temperature=0.7)
    out["source_chunk"] = chunk.id
    return out


def critique(cand):
    return llm.chat_json(CRITIC_SYSTEM, json.dumps(
        {k: cand.get(k) for k in ("question", "answer", "evidence")}, ensure_ascii=False),
        model=config.JUDGE_MODEL)


def dedupe(items, threshold=0.92):
    if not items:
        return items
    vecs = np.array(llm.embed([it["question"] for it in items]))
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    kept, kept_vecs = [], []
    for it, v in zip(items, vecs):
        if kept_vecs and max(float(v @ u) for u in kept_vecs) >= threshold:
            continue
        kept.append(it)
        kept_vecs.append(v)
    return kept


def build_answerable(n, seed=0, min_score=4):
    doc = load_document()
    chunks = load_chunks()
    sources = sample_chunks(chunks, n, seed)
    cands = _parallel(generate_candidate, sources)
    stats = {"generated": len(cands), "quote_not_found": 0, "critic_rejected": 0}

    located = []
    for c in cands:
        span = find_span(doc, c.get("evidence", "")) if c.get("evidence") else None
        if span is None:
            stats["quote_not_found"] += 1
            continue
        c["evidence_span"] = list(span)
        located.append(c)

    scores = _parallel(critique, located)
    kept = []
    for c, s in zip(located, scores):
        c["critic"] = s
        if min(s.get("grounded", 0), s.get("standalone", 0), s.get("realistic", 0)) < min_score:
            stats["critic_rejected"] += 1
            continue
        kept.append(c)
    before = len(kept)
    kept = dedupe(kept)
    stats["duplicates"] = before - len(kept)
    stats["kept"] = len(kept)
    return kept, stats


def build_unanswerable(n, retriever, chunk_by_id, k=5):
    raw = llm.chat_json(NEG_SYSTEM, f"Write {n * 2} questions.", model=config.JUDGE_MODEL,
                        temperature=0.9).get("questions", [])

    def check(q):
        hits = retriever.search(q, k)
        passages = "\n\n".join(f"[{cid}] {chunk_by_id[cid].text}" for cid, _ in hits)
        verdict = llm.chat_json(ANSWERABLE_SYSTEM, f"Question: {q}\n\nPassages:\n{passages}",
                                model=config.JUDGE_MODEL)
        return q, verdict

    kept = [q for q, v in _parallel(check, raw) if v.get("answerable") is False]
    return [{"question": q} for q in kept[:n]], {"generated": len(raw), "kept": min(len(kept), n)}


def run(n_answerable=60, n_unanswerable=15, seed=0):
    from .retrieve import build
    config.BENCH_DIR.mkdir(exist_ok=True)
    chunk_by_id = {c.id: c for c in load_chunks()}
    pos, pos_stats = build_answerable(n_answerable, seed)
    neg, neg_stats = build_unanswerable(n_unanswerable, build("hybrid"), chunk_by_id)

    rows = []
    for i, c in enumerate(pos):
        rows.append({"id": f"q{i:03d}", "question": c["question"], "reference_answer": c["answer"],
                     "evidence": [{"quote": c["evidence"], "span": c["evidence_span"]}],
                     "type": c.get("type", "fact"), "answerable": True,
                     "overlap": semantic.lexical_overlap(c["question"], c["evidence"]),
                     "source_chunk": c["source_chunk"], "critic": c["critic"], "verified": None})
    for j, c in enumerate(neg):
        rows.append({"id": f"n{j:03d}", "question": c["question"], "reference_answer": "",
                     "evidence": [], "type": "unanswerable", "answerable": False,
                     "verified": None})

    path = config.BENCH_DIR / "benchmark.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    export_review_csv(rows)
    print(f"answerable: {pos_stats}")
    print(f"unanswerable: {neg_stats}")
    print(f"wrote {len(rows)} questions to {path}")


def export_review_csv(rows):
    """Open in Excel, fill 'verified' with 1 (correct) or 0 (bad question), then run
    `python -m rag_eval import-review` to copy the marks back."""
    path = config.BENCH_DIR / "review.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "reference_answer", "evidence", "verified", "note"])
        for r in rows:
            quote = r["evidence"][0]["quote"] if r["evidence"] else "(unanswerable)"
            w.writerow([r["id"], r["question"], r["reference_answer"], quote, "", ""])


def import_review():
    path = config.BENCH_DIR / "review.csv"
    marks = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["verified"].strip() in ("0", "1"):
                marks[row["id"]] = row["verified"].strip() == "1"
    rows = load()
    for r in rows:
        if r["id"] in marks:
            r["verified"] = marks[r["id"]]
    with open(config.BENCH_DIR / "benchmark.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    good = sum(1 for v in marks.values() if v)
    print(f"{len(marks)} reviewed, {good} kept, {len(marks) - good} rejected")


def load(verified_only=False):
    with open(config.BENCH_DIR / "benchmark.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    # Rows marked bad by a human are always dropped; unreviewed rows stay
    # unless the run asks for the verified subset.
    rows = [r for r in rows if r.get("verified") is not False]
    if verified_only:
        rows = [r for r in rows if r.get("verified") is True]
    return rows
