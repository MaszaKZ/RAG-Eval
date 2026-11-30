"""Retrieval metrics, threshold sweep and bootstrap confidence intervals."""
import math
import random


def first_relevant_rank(retrieved, relevant):
    """1-based rank of the first relevant chunk, or None."""
    for rank, cid in enumerate(retrieved, start=1):
        if cid in relevant:
            return rank
    return None


def hit_at_k(retrieved, relevant, k):
    return float(any(cid in relevant for cid in retrieved[:k]))


def recall_at_k(retrieved, evidence_sets, k):
    """Share of evidence items with at least one relevant chunk in the top k.

    evidence_sets holds one set of relevant chunk ids per evidence item, so a
    multi-part question gets partial credit."""
    if not evidence_sets:
        return 0.0
    top = set(retrieved[:k])
    return sum(1 for s in evidence_sets if s & top) / len(evidence_sets)


def mrr(retrieved, relevant):
    rank = first_relevant_rank(retrieved, relevant)
    return 1.0 / rank if rank else 0.0


def ndcg_at_k(retrieved, relevant, k):
    dcg = sum(1.0 / math.log2(i + 2) for i, cid in enumerate(retrieved[:k]) if cid in relevant)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return dcg / ideal if ideal else 0.0


def bootstrap_ci(values, n_boot=2000, alpha=0.05, seed=0):
    """Mean with a percentile bootstrap interval. The interval width shows
    whether a difference between two configurations is larger than noise."""
    if not values:
        return (0.0, 0.0, 0.0)
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(n_boot))
    lo = means[int(alpha / 2 * n_boot)]
    hi = means[int((1 - alpha / 2) * n_boot) - 1]
    return (sum(values) / n, lo, hi)


def paired_bootstrap(a, b, n_boot=2000, seed=0):
    """P(mean(b) <= mean(a)) over resamples of the same questions. A small value
    means b is better than a beyond resampling noise."""
    rng = random.Random(seed)
    n = len(a)
    worse = 0
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        if sum(b[i] - a[i] for i in idx) <= 0:
            worse += 1
    return worse / n_boot


def threshold_sweep(pos_scores, neg_scores, thresholds):
    """Pick the similarity cutoff that separates answerable from unanswerable.

    pos_scores: per answerable question, the similarity of the best relevant
    chunk in the top k (None if no relevant chunk was retrieved).
    neg_scores: per unanswerable question, the best similarity in the top k.
    keep_rate: answerable questions whose gold chunk survives the cutoff.
    reject_rate: unanswerable questions left with no context.
    """
    rows = []
    for t in thresholds:
        keep = sum(1 for s in pos_scores if s is not None and s >= t) / max(len(pos_scores), 1)
        reject = sum(1 for s in neg_scores if s < t) / max(len(neg_scores), 1)
        rows.append({"threshold": round(t, 3), "keep_rate": keep, "reject_rate": reject,
                     "balanced": (keep + reject) / 2})
    return rows
