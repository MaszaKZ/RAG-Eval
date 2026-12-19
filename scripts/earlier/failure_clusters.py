"""Cluster failed answers into failure types (cookbook clustering applied to errors).

For each version, every item that is not fully correct becomes one text:
the question plus the grader's reason. Texts are embedded, grouped with
k-means, and a model names each group from a sample of its members. The same
clusters are counted for each version, so one can see which failure types a
change removed.

Run from the project root: python scripts/earlier/failure_clusters.py
"""
import json
import sys
from collections import Counter

import numpy as np

sys.path.insert(0, ".")
from rag_eval import capability as cap, config, llm  # noqa: E402

VERSIONS = [("_unstructured", "dense", "A spec"), ("_slotcheck", "dense", "C +period check"),
            ("_combo_routed", "routed", "final RAG"), ("_fulldoc_haiku", "fulldoc", "whole document")]
K = 7
NAME_SYSTEM = (
    "These are failed answers from a question-answering system over a company filing, each with "
    "the grader's reason. Name the common failure type in a few words and describe it in one "
    'sentence. Reply as JSON: {"name": "...", "description": "..."}'
)


def kmeans(x, k, iters=50, seed=0):
    rng = np.random.default_rng(seed)
    c = x[rng.choice(len(x), k, replace=False)]
    for _ in range(iters):
        lab = np.argmax(x @ c.T, axis=1)
        new = np.array([x[lab == j].mean(0) if np.any(lab == j) else c[j] for j in range(k)])
        new /= np.linalg.norm(new, axis=1, keepdims=True)
        if np.allclose(new, c):
            break
        c = new
    return lab


def main():
    items = {it["id"]: it for it in cap.load()}
    fails = []
    for tag, ret, label in VERSIONS:
        for r in map(json.loads, open(config.ROOT / "results/earlier/v3" / f"capability_rows{tag}.jsonl", encoding="utf-8")):
            it = items.get(r["id"])
            if r["retriever"] == ret and it and it.get("verified") and not cap.strict_full(r, it):
                fails.append({"version": label, "id": r["id"], "capability": it["capability"],
                              "text": f"Question: {it['question']}\nGrader: {r.get('reason', '')}"})
    vec = np.array(llm.embed([f["text"] for f in fails]))
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    lab = kmeans(vec, K)
    names = []
    for j in range(K):
        members = [f["text"] for f, l in zip(fails, lab) if l == j][:12]
        names.append(llm.chat_json(NAME_SYSTEM, "\n\n".join(members), model=config.CHECK_MODEL))
    print(f"{len(fails)} failures across {len(VERSIONS)} versions\n")
    print("| failure type | " + " | ".join(v[2] for v in VERSIONS) + " |")
    print("|---" * (len(VERSIONS) + 1) + "|")
    for j in range(K):
        cnt = Counter(f["version"] for f, l in zip(fails, lab) if l == j)
        print(f"| {names[j].get('name')} | " + " | ".join(str(cnt.get(v[2], 0)) for v in VERSIONS) + " |")
    print()
    for j in range(K):
        print(f"- {names[j].get('name')}: {names[j].get('description')}")
    for f, l in zip(fails, lab):
        f["cluster"] = names[l].get("name")
    with open(config.ROOT / "results/earlier/v3" / "failure_clusters.jsonl", "w", encoding="utf-8") as fh:
        for f in fails:
            fh.write(json.dumps(f, ensure_ascii=False) + "\n")


if __name__ == "__main__" and "--classify" not in sys.argv:
    main()


TAXONOMY = {
    "retrieval_miss": "the needed facts were not in the retrieved context, so the answer lacks them",
    "period_substitution": "a figure for a different period or date is given as the answer",
    "metric_confusion": "a figure from a different metric, line item, segment or table row is given",
    "partial_omission": "part of what was asked is answered, other required parts are left out",
    "false_not_found": "the system says the information is not available although it is in the filing",
    "premise_accepted": "the system accepts a false premise in the question",
    "invented": "a figure or fact with no basis in the filing is stated",
    "other": "none of the above",
}
CLASSIFY_SYSTEM = (
    "Classify why a question-answering system over a company filing failed, choosing the one main "
    "cause from this list:\n" + "\n".join(f"- {k}: {v}" for k, v in TAXONOMY.items()) +
    '\nReply as JSON: {"cause": "<one key>"}'
)


def classify():
    """Assign each failure one cause from a fixed list (more useful than
    unsupervised clusters, whose groups follow wording rather than cause)."""
    fails = [json.loads(l) for l in open(config.ROOT / "results/earlier/v3" / "failure_clusters.jsonl", encoding="utf-8")]
    from rag_eval.earlier import bench
    from rag_eval.helpers import parallel
    causes = parallel(lambda f: llm.chat_json(CLASSIFY_SYSTEM, f["text"], model=config.CHECK_MODEL)
                             .get("cause", "other"), fails)
    print("| cause | " + " | ".join(v[2] for v in VERSIONS) + " |")
    print("|---" * (len(VERSIONS) + 1) + "|")
    for c in TAXONOMY:
        cnt = Counter(f["version"] for f, x in zip(fails, causes) if x == c)
        print(f"| {c} | " + " | ".join(str(cnt.get(v[2], 0)) for v in VERSIONS) + " |")
    tot = Counter(f["version"] for f in fails)
    print("| total failures | " + " | ".join(str(tot.get(v[2], 0)) for v in VERSIONS) + " |")
    for f, x in zip(fails, causes):
        f["cause"] = x
    with open(config.ROOT / "results/earlier/v3" / "failure_causes.jsonl", "w", encoding="utf-8") as fh:
        for f in fails:
            fh.write(json.dumps(f, ensure_ascii=False) + "\n")


if __name__ == "__main__" and "--classify" in sys.argv:
    classify()
