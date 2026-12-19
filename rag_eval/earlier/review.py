"""Compare the automated slot judge with blind reviewer verdicts.

The reviewer saw each question, its slots, the reference answer and the full
passage, but not the judge's verdicts. Agreement is reported for the judge's
raw verdict, the verdict after the program's figure check, and the second
model family, so each layer's contribution is visible.
"""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .. import config
from . import bench
from ..ingest import load_chunks
from ..retrieve import build
from .slots import figure_check, frame, judge_passage

POSITIVE = ("answers", "partial")
DIR = config.RESULTS_DIR / "blind_review"


def _kappa(a, b):
    labels = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[l] * cb[l] for l in labels) / (n * n)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def _binary(xs):
    return [x in POSITIVE for x in xs]


def _prf(pred, gold):
    tp = sum(p and g for p, g in zip(pred, gold))
    fp = sum(p and not g for p, g in zip(pred, gold))
    fn = sum(g and not p for p, g in zip(pred, gold))
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    return {"precision": prec, "recall": rec, "tp": tp, "fp": fp, "fn": fn}


def compare(second_model="google/gemini-3.8-flash", k=5, primary=None, review_dir=None,
            out_tag="", retrieval_check=True):
    review_dir = review_dir or DIR
    reviewer = {}
    for path in sorted(review_dir.glob("reviewer_*.jsonl")):
        for line in open(path, encoding="utf-8"):
            v = json.loads(line)
            reviewer[v["pair"]] = v
    by_id = {c.id: c for c in load_chunks()}
    rows = {r["id"]: r for r in bench.load()}
    pairs = sorted(reviewer)

    def one(p):
        qid, cid = p.split("/")
        q = rows[qid]["question"]
        fr = frame(q)
        j = judge_passage(q, fr, by_id[cid].text, model=primary)
        c = figure_check(j, rows[qid]["reference_answer"], by_id[cid].text)
        s = judge_passage(q, fr, by_id[cid].text, model=second_model)["verdict"]
        return j["verdict"], c, s

    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        results = list(pool.map(one, pairs))
    raw = {p: r[0] for p, r in zip(pairs, results)}
    checked = {p: r[1] for p, r in zip(pairs, results)}
    second = {p: r[2] for p, r in zip(pairs, results)}

    gold = [reviewer[p]["verdict"] for p in pairs]
    layers = {
        "judge (raw)": [raw[p] for p in pairs],
        # unverified counts as not answering; review flags go to a person, so they
        # are scored as the reviewer's verdict to show the best case with review.
        "judge + figure check": [checked[p]["verdict"] for p in pairs],
        "judge + figure check + human on flags": [
            reviewer[p]["verdict"] if checked[p].get("review") or checked[p]["verdict"] == "unverified"
            else checked[p]["verdict"] for p in pairs],
        f"second judge ({second_model})": [second[p] for p in pairs],
    }
    report = {"pairs": len(pairs), "reviewer_counts": dict(Counter(gold)),
              "reviewer_low_confidence": sum(reviewer[p].get("confidence") == "low" for p in pairs),
              "layers": {}}
    for name, pred in layers.items():
        near_p = [x == "related_mismatch" for x in pred]
        near_g = [x == "related_mismatch" for x in gold]
        report["layers"][name] = {
            "exact_agreement": sum(a == b for a, b in zip(pred, gold)) / len(pairs),
            "kappa": _kappa(pred, gold),
            "answers_vs_not_agreement": sum(a == b for a, b in zip(_binary(pred), _binary(gold))) / len(pairs),
            "answers": _prf(_binary(pred), _binary(gold)),
            "near_miss": _prf(near_p, near_g),
        }
    flagged = [p for p in pairs if checked[p].get("review") or checked[p]["verdict"] == "unverified"]
    report["flagged_pairs"] = len(flagged)

    # Do the retrieval conclusions hold under the reviewer's labels?
    retrieval = {}
    if not retrieval_check:
        qids = []
    else:
        qids = sorted({p.split("/")[0] for p in pairs})
    for name in (("bm25", "dense", "hybrid") if qids else ()):
        ret = build(name, config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS)
        hit = {"reviewer": 0, "judge+check": 0}
        near = {"reviewer": 0, "judge+check": 0}
        for qid in qids:
            top = [f"{qid}/{c}" for c, _ in ret.search(rows[qid]["question"], k)]
            hit["reviewer"] += any(reviewer[p]["verdict"] == "answers" for p in top)
            hit["judge+check"] += any(checked[p]["verdict"] == "answers" for p in top)
            near["reviewer"] += sum(reviewer[p]["verdict"] == "related_mismatch" for p in top)
            near["judge+check"] += sum(checked[p]["verdict"] == "related_mismatch" for p in top)
        retrieval[name] = {f"hit@{k}": {s: v / len(qids) for s, v in hit.items()},
                           f"near_miss_rate@{k}": {s: v / (k * len(qids)) for s, v in near.items()}}
    report["retrieval"] = retrieval

    disagreements = [
        {"pair": p, "reviewer": reviewer[p]["verdict"], "judge": checked[p]["verdict"],
         "judge_raw": raw[p], "second": second[p], "review_flag": bool(checked[p].get("review")),
         "reviewer_note": reviewer[p].get("note", ""), "reviewer_confidence": reviewer[p].get("confidence"),
         "judge_reason": checked[p].get("reason", "")}
        for p in pairs if _binary([reviewer[p]["verdict"]]) != _binary([checked[p]["verdict"]])
        or (reviewer[p]["verdict"] == "related_mismatch") != (checked[p]["verdict"] == "related_mismatch")]
    report["disagreement_count"] = len(disagreements)
    (review_dir / f"comparison{out_tag}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(review_dir / f"disagreements{out_tag}.jsonl", "w", encoding="utf-8") as f:
        for d in disagreements:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


# ---------------------------------------------------------------- held-out sample

QUOTAS = {"answers": 22, "partial": 6, "related_mismatch": 18, "unclear": 6,
          "unverified": 6, "topical": 10, "irrelevant": 12}


def export_heldout(parser, exclude_ids, seed=1, quotas=QUOTAS):
    """Write a blind sample of judged pairs for one parser, stratified by the
    primary judge's verdict, plus the strata sizes needed to weight results."""
    import random
    config.PARSER = parser
    tag = f"{parser}_{config.CHUNK_MIN_TOKENS}_{config.CHUNK_MAX_TOKENS}"
    labels = [json.loads(l) for l in open(config.RESULTS_DIR / f"judged_labels_{tag}.jsonl",
                                          encoding="utf-8")]
    labels = [l for l in labels if l["pair"].split("/")[0] not in exclude_ids]
    by_verdict = {}
    for l in labels:
        by_verdict.setdefault(l["verdict"], []).append(l["pair"])
    rng = random.Random(seed)
    sample, strata = [], {}
    for verdict, pairs in sorted(by_verdict.items()):
        take = sorted(rng.sample(pairs, min(len(pairs), quotas.get(verdict, 5))))
        sample += take
        strata[verdict] = {"population": len(pairs), "sampled": len(take)}
    by_id = {c.id: c for c in load_chunks()}
    rows = {r["id"]: r for r in bench.load()}
    out_dir = DIR / f"heldout_{parser}"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng.shuffle(sample)  # reviewers should not see the strata order
    half = (len(sample) + 1) // 2
    for part, chunk in (("a", sample[:half]), ("b", sample[half:])):
        with open(out_dir / f"pairs_{part}.jsonl", "w", encoding="utf-8") as f:
            for p in chunk:
                qid, cid = p.split("/")
                fr = frame(rows[qid]["question"])
                f.write(json.dumps({
                    "pair": p, "question": rows[qid]["question"],
                    "slots": {s: fr.get(s) for s in ("company", "metric", "scope", "period", "unit", "parts")},
                    "reference_answer": rows[qid]["reference_answer"],
                    "passage": by_id[cid].text}, ensure_ascii=False) + "\n")
    (out_dir / "strata.json").write_text(json.dumps(strata, indent=2), encoding="utf-8")
    print(parser, len(sample), "pairs;", strata)
    return out_dir


def weighted_agreement(parser):
    """Agreement on answers-or-not and on near misses, weighted by stratum size,
    for the primary judge with figure check and for the settled-label rule."""
    config.PARSER = parser
    tag = f"{parser}_{config.CHUNK_MIN_TOKENS}_{config.CHUNK_MAX_TOKENS}"
    out_dir = DIR / f"heldout_{parser}"
    strata = json.loads((out_dir / "strata.json").read_text(encoding="utf-8"))
    labels = {json.loads(l)["pair"]: json.loads(l) for l in
              open(config.RESULTS_DIR / f"judged_labels_{tag}.jsonl", encoding="utf-8")}
    reviewer = {}
    for path in sorted(out_dir.glob("reviewer_*.jsonl")):
        for line in open(path, encoding="utf-8"):
            v = json.loads(line)
            reviewer[v["pair"]] = v
    total = sum(s["population"] for s in strata.values())
    res = {"pairs_reviewed": len(reviewer), "by_stratum": {}, "weighted": {}}
    acc = Counter()
    for verdict, s in strata.items():
        pairs = [p for p in reviewer if labels[p]["verdict"] == verdict]
        if not pairs:
            continue
        w = s["population"] / total
        rev_pos = {p: reviewer[p]["verdict"] in POSITIVE for p in pairs}
        agree_bin = sum((labels[p]["verdict"] in POSITIVE) == rev_pos[p] for p in pairs) / len(pairs)
        agree_near = sum((labels[p]["verdict"] == "related_mismatch")
                         == (reviewer[p]["verdict"] == "related_mismatch") for p in pairs) / len(pairs)
        settled = [p for p in pairs if not labels[p]["unsettled"]]
        agree_settled = (sum((labels[p]["verdict"] in POSITIVE) == rev_pos[p] for p in settled)
                         / len(settled)) if settled else None
        res["by_stratum"][verdict] = {
            "reviewed": len(pairs), "population_share": round(w, 3),
            "reviewer_says": dict(Counter(reviewer[p]["verdict"] for p in pairs)),
            "answers_or_not_agreement": agree_bin, "near_miss_agreement": agree_near,
            "settled_reviewed": len(settled), "settled_agreement": agree_settled}
        acc["bin"] += w * agree_bin
        acc["near"] += w * agree_near
    res["weighted"] = {"answers_or_not_agreement": acc["bin"], "near_miss_agreement": acc["near"]}
    (out_dir / "weighted_agreement.json").write_text(json.dumps(res, indent=2, ensure_ascii=False),
                                                     encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return res
