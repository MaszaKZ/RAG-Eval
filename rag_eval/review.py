"""Compare the automated slot judge with blind reviewer verdicts.

The reviewer saw each question, its slots, the reference answer and the full
passage, but not the judge's verdicts. Agreement is reported for the judge's
raw verdict, the verdict after the program's figure check, and the second
model family, so each layer's contribution is visible.
"""
import json
from collections import Counter

from . import bench, config
from .ingest import load_chunks
from .retrieve import build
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


def compare(second_model="google/gemini-3.8-flash", k=5):
    reviewer = {}
    for part in ("a", "b"):
        for line in open(DIR / f"reviewer_{part}.jsonl", encoding="utf-8"):
            v = json.loads(line)
            reviewer[v["pair"]] = v
    by_id = {c.id: c for c in load_chunks()}
    rows = {r["id"]: r for r in bench.load()}
    pairs = sorted(reviewer)

    raw, checked, second = {}, {}, {}
    for p in pairs:
        qid, cid = p.split("/")
        q = rows[qid]["question"]
        fr = frame(q)
        j = judge_passage(q, fr, by_id[cid].text)
        raw[p] = j["verdict"]
        c = figure_check(j, rows[qid]["reference_answer"], by_id[cid].text)
        checked[p] = c
        second[p] = judge_passage(q, fr, by_id[cid].text, model=second_model)["verdict"]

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
    qids = sorted({p.split("/")[0] for p in pairs})
    for name in ("bm25", "dense", "hybrid"):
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
    (DIR / "comparison.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(DIR / "disagreements.jsonl", "w", encoding="utf-8") as f:
        for d in disagreements:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report
