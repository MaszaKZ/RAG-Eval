"""Retrieval evaluation with judged, slot-level relevance labels.

Labels come from judging each (question, passage) pair, not from where the
benchmark quote sits, so they hold for any chunking or parser and credit a
fact wherever it is stated. Per pair:

1. The primary judge checks the passage slot by slot (slots.judge_passage).
2. The program checks numeric verdicts against the reference figures.
3. A second model family judges the same pair.

A pair is settled when the figure check raises nothing and both judges agree on
answers-or-not. The rest are listed for review, and metrics are reported with
those pairs counted both ways, so the uncertainty shows as a range instead of
being hidden.

Reworded variants (semantic.py) ask for the same information as their parent,
so they share the parent's labels; passages only a variant retrieves are
judged against the parent question.
"""
import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from .. import config, metrics
from . import bench
from ..ingest import load_chunks
from ..retrieve import build
from .slots import figure_check, frame, judge_passage

POSITIVE = ("answers", "partial")
GRADE = {"answers": 2, "partial": 1}


def _pmap(fn, items):
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        return list(pool.map(fn, items))


def label_pairs(pairs, rows, by_id, primary, second):
    """Judge (question id, chunk id) pairs. Returns {pair: label dict}."""
    pairs = sorted(pairs)
    frames = {qid: frame(rows[qid]["question"]) for qid in {q for q, _ in pairs}}

    def one(p):
        qid, cid = p
        q, text = rows[qid]["question"], by_id[cid].text
        a = figure_check(judge_passage(q, frames[qid], text, model=primary),
                         rows[qid]["reference_answer"], text)
        b = judge_passage(q, frames[qid], text, model=second)
        pos_a, pos_b = a["verdict"] in POSITIVE, b["verdict"] in POSITIVE
        reasons = []
        if a.get("review"):
            reasons.append("reference figures present but judged not answering")
        if a["verdict"] == "unverified":
            reasons.append("judged answering but reference figures absent")
        if pos_a != pos_b and a["verdict"] != "unverified":
            reasons.append(f"judges disagree ({a['verdict']} vs {b['verdict']})")
        return {"verdict": a["verdict"], "second": b["verdict"],
                "slots": a.get("mismatched_slots") or [], "unsettled": reasons,
                # Optimistic and pessimistic readings for unsettled pairs.
                "pos_hi": pos_a or pos_b or a.get("review", False) or a["verdict"] == "unverified",
                "pos_lo": pos_a and pos_b and not reasons,
                "reason": a.get("reason", "")}

    return dict(zip(pairs, _pmap(one, pairs)))


def _score(ranked, labels, qid, k, key="verdict"):
    top = ranked[:k]
    lab = [labels[(qid, c)] for c in top]
    first = next((i + 1 for i, l in enumerate(lab) if l[key] == "answers"
                  or (key != "verdict" and l[key])), None)
    if key == "verdict":
        rels = [GRADE.get(l["verdict"], 0) for l in lab]
        ideal = sorted((GRADE.get(l["verdict"], 0) for (q, _), l in labels.items() if q == qid),
                       reverse=True)[:k]
        dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rels))
        idcg = sum(r / math.log2(i + 2) for i, r in enumerate(ideal))
        return {"hit": float(first is not None), "mrr": 1 / first if first else 0.0,
                "ndcg": dcg / idcg if idcg else 0.0,
                "near_miss": sum(l["verdict"] == "related_mismatch" for l in lab) / k,
                "slots": [s for l in lab if l["verdict"] == "related_mismatch" for s in l["slots"]]}
    return {"hit": float(first is not None)}


def evaluate(parser, primary, second, k=5, pool_k=10, retrievers=("bm25", "dense", "hybrid"),
             with_variants=True):
    config.PARSER = parser
    chunks = load_chunks()
    by_id = {c.id: c for c in chunks}
    rows = {r["id"]: r for r in bench.load() if r["answerable"]}
    queries = [(qid, qid, r["question"], "original") for qid, r in rows.items()]
    if with_variants:
        from .semantic import load_variants
        queries += [(v["id"], v["parent"], v["question"], v["variant"])
                    for v in load_variants() if v["parent"] in rows]

    rets = {name: build(name) for name in retrievers}
    ranked = {}
    for name, ret in rets.items():
        out = _pmap(lambda q: [c for c, _ in ret.search(q[2], pool_k)], queries)
        for q, ids in zip(queries, out):
            ranked[(name, q[0])] = ids
    pairs = set()
    for (name, qid), ids in ranked.items():
        parent = qid.split("-")[0]
        depth = pool_k if qid == parent else k
        pairs |= {(parent, c) for c in ids[:depth]}
    labels = label_pairs(pairs, rows, by_id, primary, second)

    report = {"parser": parser, "primary": primary, "second": second, "k": k,
              "questions": len(rows), "variants": len(queries) - len(rows),
              "judged_pairs": len(labels),
              "unsettled_pairs": sum(bool(l["unsettled"]) for l in labels.values()),
              "label_counts": dict(Counter(l["verdict"] for l in labels.values())),
              "retrievers": {}}
    for name in retrievers:
        by_variant = defaultdict(lambda: defaultdict(list))
        slot_counts = Counter()
        for qid, parent, _, vtype in queries:
            s = _score(ranked[(name, qid)], labels, parent, k)
            lo = _score(ranked[(name, qid)], labels, parent, k, key="pos_lo")["hit"]
            hi = _score(ranked[(name, qid)], labels, parent, k, key="pos_hi")["hit"]
            for m in ("hit", "mrr", "ndcg", "near_miss"):
                by_variant[vtype][m].append(s[m])
            by_variant[vtype]["hit_lo"].append(lo)
            by_variant[vtype]["hit_hi"].append(hi)
            if vtype == "original":
                slot_counts.update(s["slots"])
        report["retrievers"][name] = {
            vtype: {"n": len(m["hit"]),
                    f"hit@{k}": metrics.bootstrap_ci(m["hit"]),
                    f"hit@{k}_range": [sum(m["hit_lo"]) / len(m["hit_lo"]), sum(m["hit_hi"]) / len(m["hit_hi"])],
                    "mrr": metrics.bootstrap_ci(m["mrr"]),
                    f"ndcg@{k}": metrics.bootstrap_ci(m["ndcg"]),
                    f"near_miss@{k}": metrics.bootstrap_ci(m["near_miss"])}
            for vtype, m in by_variant.items()}
        report["retrievers"][name]["near_miss_slots"] = dict(slot_counts)

    config.RESULTS_DIR.mkdir(exist_ok=True)
    tag = f"{parser}_{config.CHUNK_MIN_TOKENS}_{config.CHUNK_MAX_TOKENS}"
    (config.RESULTS_DIR / f"judged_{tag}.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(config.RESULTS_DIR / f"judged_labels_{tag}.jsonl", "w", encoding="utf-8") as f:
        for (qid, cid), l in sorted(labels.items()):
            f.write(json.dumps({"pair": f"{qid}/{cid}", **l}, ensure_ascii=False) + "\n")
    _print(report, retrievers, k)
    return report, labels, by_id, rows


def _print(report, retrievers, k):
    print(f"\nJudged retrieval, parser {report['parser']}: {report['questions']} questions, "
          f"{report['variants']} variants, {report['judged_pairs']} judged pairs, "
          f"{report['unsettled_pairs']} unsettled")
    print(f"| retriever | wording | n | hit@{k} [95% CI] | hit@{k} range | nDCG@{k} | near miss@{k} |")
    print("|---|---|---|---|---|---|---|")
    for name in retrievers:
        for vtype, e in report["retrievers"][name].items():
            if vtype == "near_miss_slots":
                continue
            h = e[f"hit@{k}"]
            print(f"| {name} | {vtype} | {e['n']} | {h[0]:.2f} [{h[1]:.2f}, {h[2]:.2f}] | "
                  f"{e[f'hit@{k}_range'][0]:.2f}-{e[f'hit@{k}_range'][1]:.2f} | "
                  f"{e[f'ndcg@{k}'][0]:.2f} | {e[f'near_miss@{k}'][0]:.2f} |")
        print(f"| {name} | near-miss slots | | {report['retrievers'][name]['near_miss_slots']} | | | |")
