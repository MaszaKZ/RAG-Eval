"""Sampled review of generated items, with an acceptance test per item type.

Reviewing every item does not scale. Instead, for each capability:

1. a stratified random sample (rate, at least min_per) is reviewed by a model
   from a family that neither wrote the items nor grades answers;
2. the error rate in the sample gets a Wilson 95% upper bound; the batch is
   accepted when that bound is at most max_error;
3. a rejected batch escalates automatically: every remaining item of that
   capability is reviewed too;
4. items the reviewer finds invalid are dropped; items it reviews with low
   confidence go to a human queue. The queue length is the human workload.
"""
import math
import random
from collections import defaultdict

from .. import config, llm
from ..helpers import parallel

REVIEW_SYSTEM = (
    "You review one benchmark item for a question-answering system over {doc}. You see the "
    "question, the behaviour the system is expected to show, the reference key points, the part "
    "said to be missing from the filings, and passages from the filings (the evidence and the "
    "passages a search returns for the question). Decide whether the item is valid:\n"
    "- every key point is correct for exactly what the question asks (figure, period, scope);\n"
    "- the expected behaviour is right: 'answer' only if the filings answer it; 'refuse' only if "
    "they do not (a figure for another period is not an answer); 'partial' only if one part is "
    "answered and the stated missing part really is absent;\n"
    "- the question is natural and has one answer.\n"
    "Judge from the passages; say low confidence when they do not let you decide. "
    'Reply as JSON: {{"valid": true, "problem": "one sentence or empty", '
    '"confidence": "high|medium|low"}}'
)


def wilson_upper(errors, n, z=1.96):
    if n == 0:
        return 1.0
    p = errors / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre + margin) / den


def min_clean_sample(max_error, z=1.96):
    """Smallest sample that passes the acceptance test when it has no errors:
    with 0 errors the Wilson upper bound is z^2 / (n + z^2)."""
    return math.ceil(z * z * (1 - max_error) / max_error)


def review_one(it, by_id, search, model):
    ids = list(dict.fromkeys(it.get("evidence_chunks", []) + [c for c, _ in search(it["question"], 5)]))[:8]
    passages = "\n\n".join(f"[{c}] {by_id[c].text[:3000]}" for c in ids if c in by_id)
    req = it.get("required") or [True] * len(it.get("nuggets", []))
    points = "\n".join(f"- {'(required) ' if r else ''}{n}" for n, r in zip(it.get("nuggets", []), req)) or "(none)"
    user = (f"Question: {it['question']}\nExpected behaviour: {it['expected']}\nKey points:\n{points}\n"
            f"Said to be missing: {it.get('missing') or '-'}\n\nPassages:\n{passages}")
    out = llm.chat_json(REVIEW_SYSTEM.format(doc=config.DOC_DESCRIPTION), user, model=model)
    return {"valid": bool(out.get("valid")), "problem": out.get("problem", ""),
            "confidence": out.get("confidence", "medium")}


def run(items, by_id, search, model, rate=0.25, min_per=4, max_error=0.15, seed=0):
    rng = random.Random(seed)
    by_cap = defaultdict(list)
    for it in items:
        by_cap[it["capability"]].append(it)
    verdicts, report = {}, {}
    need = min_clean_sample(max_error)
    for cap, group in sorted(by_cap.items()):
        n = min(len(group), max(min_per, math.ceil(rate * len(group))))
        if n < need:
            # Even a sample with no errors could not pass the acceptance test, so
            # sampling would always end in a full review. Take the smallest sample
            # that can pass; a group smaller than that is reviewed in full.
            n = min(len(group), need)
        sample = rng.sample(group, n)
        got = parallel(lambda it: review_one(it, by_id, search, model), sample)
        for it, v in zip(sample, got):
            verdicts[it["id"]] = v
        errors = sum(not v["valid"] for v in got)
        upper = wilson_upper(errors, n)
        accepted = upper <= max_error
        escalated = []
        if not accepted:  # review the rest of this capability as well
            rest = [it for it in group if it["id"] not in verdicts]
            more = parallel(lambda it: review_one(it, by_id, search, model), rest)
            for it, v in zip(rest, more):
                verdicts[it["id"]] = v
            escalated = rest
        report[cap] = {"items": len(group), "sampled": n, "sample_errors": errors,
                       "error_upper_95": round(upper, 3), "accepted": accepted,
                       "escalated_reviews": len(escalated),
                       "mode": ("full review (fewer items than the smallest sample that can pass)"
                                if n == len(group) else "sampled" if accepted else "sampled, then escalated")}
    kept, dropped, human = [], [], []
    for it in items:
        v = verdicts.get(it["id"])
        if v and not v["valid"]:
            dropped.append(dict(it, review=v))
            continue
        if v and v["confidence"] == "low":
            human.append(dict(it, review=v))
        kept.append(dict(it, review=v) if v else it)
    totals = {"items": len(items), "reviewed": len(verdicts), "dropped": len(dropped),
              "human_queue": len(human),
              "human_per_100": round(100 * len(human) / max(len(items), 1), 1),
              "reviews_per_100": round(100 * len(verdicts) / max(len(items), 1), 1)}
    return kept, dropped, human, {"per_capability": report, "totals": totals}
