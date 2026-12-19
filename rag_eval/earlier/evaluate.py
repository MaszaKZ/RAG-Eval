"""Run the benchmark against retrieval and generation, and write reports."""
import csv
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from .. import config, llm, metrics
from . import bench
from ..answer import answer
from ..ingest import load_chunks, relevant_chunk_ids
from ..retrieve import build


def _gold_sets(row, chunks):
    return [set(relevant_chunk_ids(chunks, tuple(ev["span"]))) for ev in row["evidence"]]


def _fmt(ci):
    mean, lo, hi = ci
    return f"{mean:.3f} [{lo:.3f}, {hi:.3f}]"


# ---------------------------------------------------------------- retrieval

def eval_retrieval(retrievers=("bm25", "dense", "hybrid"), ks=(1, 3, 5, 10),
                   min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS,
                   verified_only=False):
    rows = bench.load(verified_only)
    chunks = load_chunks(min_tokens, max_tokens)
    by_id = {c.id: c for c in chunks}
    pos = [r for r in rows if r["answerable"]]
    neg = [r for r in rows if not r["answerable"]]
    depth = max(ks)
    tag = f"{min_tokens}_{max_tokens}"
    config.RESULTS_DIR.mkdir(exist_ok=True)

    report, per_question = {}, {}
    for name in retrievers:
        ret = build(name, min_tokens, max_tokens)
        with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
            hits = list(pool.map(lambda r: ret.search(r["question"], depth), pos))
        vals = defaultdict(list)
        by_type = defaultdict(lambda: defaultdict(list))
        detail = []
        for r, h in zip(pos, hits):
            ids = [cid for cid, _ in h]
            gold = _gold_sets(r, chunks)
            relevant = set().union(*gold) if gold else set()
            rank = metrics.first_relevant_rank(ids, relevant)
            for k in ks:
                vals[f"hit@{k}"].append(metrics.hit_at_k(ids, relevant, k))
                vals[f"recall@{k}"].append(metrics.recall_at_k(ids, gold, k))
                vals[f"ndcg@{k}"].append(metrics.ndcg_at_k(ids, relevant, k))
            vals["mrr"].append(metrics.mrr(ids, relevant))
            by_type[r["type"]]["hit@5"].append(metrics.hit_at_k(ids, relevant, 5))
            gold_score = max((s for cid, s in h if cid in relevant), default=None)
            detail.append({"id": r["id"], "rank": rank, "gold_score": gold_score,
                           "retrieved": ids, "scores": [s for _, s in h]})
        per_question[name] = detail
        report[name] = {m: metrics.bootstrap_ci(v) for m, v in vals.items()}
        report[name]["by_type_hit@5"] = {t: (sum(v["hit@5"]) / len(v["hit@5"]), len(v["hit@5"]))
                                         for t, v in by_type.items()}
        _write_failures(name, tag, pos, detail, by_id)

        if name == "dense" and neg:
            neg_hits = [ret.search(r["question"], config.DEFAULT_K) for r in neg]
            neg_best = [max(s for _, s in h) for h in neg_hits]
            pos_best = [d["gold_score"] if d["rank"] and d["rank"] <= config.DEFAULT_K else None
                        for d in detail]
            sweep = metrics.threshold_sweep(pos_best, neg_best,
                                            [x / 100 for x in range(20, 86, 5)])
            report["threshold_sweep"] = sweep
            report["score_distribution"] = {
                "gold_chunk_scores": sorted(s for s in pos_best if s is not None),
                "unanswerable_best_scores": sorted(neg_best),
            }

    # Paired comparison against the BM25 baseline on the same questions.
    if "bm25" in per_question:
        base = [1.0 if d["rank"] and d["rank"] <= 5 else 0.0 for d in per_question["bm25"]]
        report["paired_vs_bm25_hit@5"] = {
            name: metrics.paired_bootstrap(
                base, [1.0 if d["rank"] and d["rank"] <= 5 else 0.0 for d in det])
            for name, det in per_question.items() if name != "bm25"}

    out = config.RESULTS_DIR / f"retrieval_{tag}.json"
    out.write_text(json.dumps({"report": report, "per_question": per_question}, indent=2),
                   encoding="utf-8")
    _print_retrieval(report, retrievers, ks, len(pos), len(neg), tag)
    print(f"\nfull results: {out}")
    return report


def _print_retrieval(report, retrievers, ks, n_pos, n_neg, tag):
    print(f"\nRetrieval, chunks {tag}: {n_pos} answerable, {n_neg} unanswerable "
          "(mean [95% bootstrap CI])\n")
    cols = [f"hit@{k}" for k in ks] + ["recall@5", "mrr", "ndcg@5"]
    print("| retriever | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 1) + "|")
    for name in retrievers:
        print(f"| {name} | " + " | ".join(_fmt(report[name][c]) for c in cols) + " |")
    for name in retrievers:
        print(f"{name} hit@5 by question type: {report[name]['by_type_hit@5']}")
    if "paired_vs_bm25_hit@5" in report:
        print("paired bootstrap, P(not better than bm25 on hit@5):",
              report["paired_vs_bm25_hit@5"])
    if "threshold_sweep" in report:
        print("\nDense similarity threshold sweep (top 5):")
        print("| threshold | gold kept | unanswerable rejected | balanced |")
        print("|---|---|---|---|")
        for r in report["threshold_sweep"]:
            print(f"| {r['threshold']} | {r['keep_rate']:.2f} | {r['reject_rate']:.2f} "
                  f"| {r['balanced']:.2f} |")


def _write_failures(name, tag, pos, detail, by_id):
    """Questions whose evidence never reached the top 10, with what came back
    instead. Reading these is the fastest way to see why retrieval misses."""
    lines = [f"# Retrieval misses: {name}, chunks {tag}\n"]
    for r, d in zip(pos, detail):
        if d["rank"] and d["rank"] <= 5:
            continue
        lines.append(f"## {r['id']} ({r['type']}), first relevant rank: {d['rank']}\n")
        lines.append(f"Question: {r['question']}\n")
        lines.append(f"Evidence: {r['evidence'][0]['quote']}\n")
        for cid, s in zip(d["retrieved"][:3], d["scores"][:3]):
            snippet = by_id[cid].text[:300].replace("\n", " ")
            lines.append(f"- {cid} ({s:.3f}): {snippet}...")
        lines.append("")
    path = config.RESULTS_DIR / f"failures_{name}_{tag}.md"
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- generation

CORRECT_SYSTEM = (
    "Grade a system answer against a reference answer for a question about a company "
    "filing. 5: same facts, figures match. 4: correct with minor omissions. 3: partly "
    "correct. 2: mostly wrong. 1: wrong or no answer. Figures must match in value; "
    "different units or rounding of the same value are fine. "
    'Reply as JSON: {"score": n, "reason": "..."}'
)

FAITHFUL_SYSTEM = (
    "Split the answer into atomic factual claims. For each claim decide whether the "
    "context supports it. Reply as JSON: "
    '{"claims": [{"claim": "...", "supported": true|false}]}'
)

SUFFICIENT_SYSTEM = (
    "Does the context contain the information needed to produce the reference answer "
    'to the question? Reply as JSON: {"sufficient": true|false, "reason": "..."}'
)


def _numbers(text):
    found = re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")
    nums = {n.replace(",", "").rstrip(".") for n in found}
    return {n for n in nums if not re.fullmatch(r"(19|20)\d\d", n)}


def number_match(reference, answer_text):
    """Share of the reference's figures that also appear in the answer, or None
    when the reference has no figures. Cheap and exact, no LLM involved."""
    ref = _numbers(reference)
    if not ref:
        return None
    return len(ref & _numbers(answer_text)) / len(ref)


def _context_text(ids, by_id):
    return "\n\n".join(f"[{cid}] {by_id[cid].text}" for cid in ids)


def grade_one(row, result, chunks, by_id):
    g = {"id": row["id"], "type": row["type"], "answerable": row["answerable"],
         "question": row["question"], "reference": row["reference_answer"],
         "answer": result.get("answer", ""), "found": bool(result.get("found")),
         "citations": result.get("citations", []), "retrieved": result.get("retrieved", [])}
    if not row["answerable"]:
        g["refusal_correct"] = not g["found"]
        return g
    relevant = set().union(*_gold_sets(row, chunks))
    g["gold_retrieved"] = bool(relevant & set(g["retrieved"]))
    g["citation_hit"] = bool(relevant & set(g["citations"]))
    g["number_match"] = number_match(row["reference_answer"], g["answer"])
    ctx = _context_text(g["retrieved"], by_id)
    g["context_sufficient"] = bool(llm.chat_json(
        SUFFICIENT_SYSTEM,
        f"Question: {row['question']}\nReference answer: {row['reference_answer']}\n\nContext:\n{ctx}",
        model=config.JUDGE_MODEL).get("sufficient")) if ctx else False
    if not g["found"]:
        g["correct_score"], g["faithfulness"] = 1, None
        return g
    g["correct_score"] = int(llm.chat_json(
        CORRECT_SYSTEM,
        f"Question: {row['question']}\nReference: {row['reference_answer']}\nSystem answer: {g['answer']}",
        model=config.JUDGE_MODEL).get("score", 1))
    claims = llm.chat_json(FAITHFUL_SYSTEM, f"Context:\n{ctx}\n\nAnswer: {g['answer']}",
                           model=config.JUDGE_MODEL).get("claims", [])
    g["faithfulness"] = (sum(1 for c in claims if c.get("supported")) / len(claims)) if claims else None
    return g


def eval_generation(retriever="hybrid", k=config.DEFAULT_K, threshold=config.DEFAULT_THRESHOLD,
                    min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS,
                    verified_only=False):
    rows = bench.load(verified_only)
    chunks = load_chunks(min_tokens, max_tokens)
    by_id = {c.id: c for c in chunks}
    ret = build(retriever, min_tokens, max_tokens)

    def run_one(row):
        result = answer(row["question"], ret, by_id, k, threshold)
        return grade_one(row, result, chunks, by_id)

    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        graded = list(pool.map(run_one, rows))

    tag = f"{retriever}_k{k}_{min_tokens}_{max_tokens}"
    config.RESULTS_DIR.mkdir(exist_ok=True)
    with open(config.RESULTS_DIR / f"generation_{tag}.jsonl", "w", encoding="utf-8") as f:
        for g in graded:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")
    _export_judge_review(graded, tag)
    summary = summarize_generation(graded)
    summary["config"] = tag
    (config.RESULTS_DIR / f"generation_{tag}_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    _print_generation(summary)
    return summary


def summarize_generation(graded):
    pos = [g for g in graded if g["answerable"]]
    neg = [g for g in graded if not g["answerable"]]
    s = {
        "n_answerable": len(pos), "n_unanswerable": len(neg),
        "answer_correct (judge>=4)": metrics.bootstrap_ci(
            [1.0 if g["correct_score"] >= 4 else 0.0 for g in pos]),
        "mean_judge_score": metrics.bootstrap_ci([float(g["correct_score"]) for g in pos]),
        "number_match": metrics.bootstrap_ci(
            [g["number_match"] for g in pos if g["number_match"] is not None]),
        "faithfulness": metrics.bootstrap_ci(
            [g["faithfulness"] for g in pos if g.get("faithfulness") is not None]),
        "gold_in_context": metrics.bootstrap_ci([1.0 if g["gold_retrieved"] else 0.0 for g in pos]),
        "citation_hit": metrics.bootstrap_ci([1.0 if g["citation_hit"] else 0.0 for g in pos]),
        "false_refusal": metrics.bootstrap_ci([0.0 if g["found"] else 1.0 for g in pos]),
        "unanswerable_refused": metrics.bootstrap_ci(
            [1.0 if g["refusal_correct"] else 0.0 for g in neg]),
    }
    # Where do failures come from? Split by whether the context had the answer.
    matrix = defaultdict(int)
    for g in pos:
        ctx = "context has answer" if g["context_sufficient"] else "context lacks answer"
        ans = "correct" if g["correct_score"] >= 4 else "wrong/refused"
        matrix[f"{ctx} / {ans}"] += 1
    s["failure_matrix"] = dict(matrix)
    return s


def _print_generation(s):
    print(f"\nGeneration, {s['config']}: {s['n_answerable']} answerable, "
          f"{s['n_unanswerable']} unanswerable (mean [95% CI])\n")
    for key, val in s.items():
        if isinstance(val, tuple):
            print(f"- {key}: {_fmt(val)}")
    print("\nFailure source (answerable questions):")
    for key, n in sorted(s["failure_matrix"].items()):
        print(f"- {key}: {n}")
    print("\n'context has answer / wrong' points at the generator or prompt;"
          " 'context lacks answer' points at retrieval or chunking.")


def _export_judge_review(graded, tag):
    """CSV for checking the LLM judge: fill human_correct with 1 or 0, then run
    `python -m rag_eval calibrate --tag ...`."""
    path = config.RESULTS_DIR / f"judge_review_{tag}.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "reference", "answer", "judge_score", "human_correct"])
        for g in graded:
            if g["answerable"]:
                w.writerow([g["id"], g["question"], g["reference"], g["answer"],
                            g["correct_score"], ""])


def calibrate(tag):
    """Agreement between the LLM judge (score >= 4) and human marks."""
    path = config.RESULTS_DIR / f"judge_review_{tag}.csv"
    pairs = []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            h = row["human_correct"].strip()
            if h in ("0", "1"):
                pairs.append((int(row["judge_score"]) >= 4, h == "1"))
    if not pairs:
        print(f"no human marks in {path}")
        return
    n = len(pairs)
    agree = sum(1 for j, h in pairs if j == h) / n
    pj = sum(j for j, _ in pairs) / n
    ph = sum(h for _, h in pairs) / n
    pe = pj * ph + (1 - pj) * (1 - ph)
    kappa = (agree - pe) / (1 - pe) if pe < 1 else 1.0
    fp = sum(1 for j, h in pairs if j and not h)
    fn = sum(1 for j, h in pairs if h and not j)
    print(f"{n} marked: agreement {agree:.2f}, Cohen's kappa {kappa:.2f}, "
          f"judge too lenient {fp}, judge too strict {fn}")
