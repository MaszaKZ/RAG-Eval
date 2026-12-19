"""Recall@k and MRR for each version of the system, and where the misses come from.

    python scripts/retrieval_metrics.py            # the test questions
    python scripts/retrieval_metrics.py dev        # the development questions

Ranking by similarity only, with no cutoff and before any picking, over what is already
indexed. Every embedding must be in the cache: a call to the API is an error, so this costs
nothing. The indexes and the cache are not in the repository, so it runs only where the systems
were built. A question's anchors are the exact figures or phrases its answer needs.

  recall@k  share of a question's anchors found in the k most similar passages, averaged
  all@k     questions with every anchor found there
  MRR       1 / rank at which the last anchor of the question has been found, averaged
            (0 when they are not all in the top 50)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "located"
DEPTH = 50
KS = (1, 5, 10, 20)
LAYOUT = {"RAG_PARSER": "layout"}
CONTEXT = {**LAYOUT, "RAG_CONTEXT": "1"}
UNITS = {**CONTEXT, "RAG_UNITS": "paragraph"}
SYSTEMS = {
    "Baseline": {"RAG_PARSER": "unstructured"},
    "+ tables kept whole": LAYOUT,
    "+ context line, two indexes": CONTEXT,
    "+ a vector for each paragraph": UNITS,
    "+ indexed questions (not adopted)": {**UNITS, "RAG_QUESTIONS": "1"},
}


def rank(split):
    """In a process of its own, as the settings are read on import: one row per question."""
    sys.path.insert(0, str(ROOT))
    from rag_eval import llm, located
    from rag_eval.ingest import load_chunks
    from rag_eval.retrieve import Dense

    def no_calls():
        raise RuntimeError("an embedding is not in the cache; this script makes no API calls")
    llm.client = no_calls
    by_id = {c.id: c for c in load_chunks()}
    dense = Dense()
    every = [located._norm(located._body(c.text)) for c in by_id.values()]
    for it in located.load(split, probes=False):
        if not it["anchors"]:
            continue
        texts = [located._norm(located._body(by_id[c].text)) for c, _ in dense.search(it["question"], DEPTH)]
        first = [next((n for n, t in enumerate(texts, 1) if located._norm(a) in t), None) for a in it["anchors"]]
        anchors = [located._norm(a) for a in it["anchors"]]
        where = ("not in the index" if not all(any(a in t for t in every) for a in anchors)
                 else "in one passage" if any(all(a in t for a in anchors) for t in every)
                 else "spread over passages")
        print(json.dumps({"id": it["id"], "where": where, "group": it["capability"], "wide": it["wide"],
                          "question": it["question"], "anchor_ranks": first}))


def complete(row):
    return None if None in row["anchor_ranks"] else max(row["anchor_ranks"])


def recall(rows, k):
    return sum(sum(r is not None and r <= k for r in row["anchor_ranks"]) / len(row["anchor_ranks"])
               for row in rows) / len(rows)


def mrr(rows):
    return sum(1 / complete(r) if complete(r) else 0 for r in rows) / len(rows)


def main(split):
    running = {}
    for name, env in SYSTEMS.items():
        clean = {k: v for k, v in os.environ.items() if not k.startswith("RAG_")}
        running[name] = subprocess.Popen([sys.executable, __file__, "--rank", split], cwd=ROOT, text=True,
                                         encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         env={**clean, **env, "PYTHONIOENCODING": "utf-8"})
    rows = {}
    for name, p in running.items():
        out, err = p.communicate()
        if p.returncode:
            print(f"{name}: not scored: {err.strip().splitlines()[-1]}", file=sys.stderr)
            continue
        rows[name] = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    if not rows:
        sys.exit("No version of the system could be scored: this needs the indexes and the saved embeddings, which "
                 "are not in the repository. The saved output is in RESULTS.md, section 35.")
    for label, wide in (("one place", False), ("several places", True)):
        n = len([r for r in next(iter(rows.values())) if r["wide"] == wide])
        print(f"\n{split}, answer in {label} ({n} questions)\n")
        print("| System | " + " | ".join(f"Recall@{k}" for k in KS) + " | All@5 | All@20 | MRR |\n|---|"
              + "---|" * (len(KS) + 3))
        for name, rs in rows.items():
            rs = [r for r in rs if r["wide"] == wide]
            print(f"| {name} | " + " | ".join(f"{recall(rs, k):.1%}" for k in KS)
                  + "".join(f" | {sum((complete(r) or 99) <= k for r in rs)}/{len(rs)}" for k in (5, 20))
                  + f" | {mrr(rs):.2f} |")

    # What is really read, after the cutoff (baseline) or after picking (improved): saved results.
    print("\nPassages really read\n")
    for name, tag in (("Baseline, top 5 with the 0.5 cutoff", "baseline"), ("Improved, picked", "picked")):
        path = OUT / f"retrieval_{split}_{tag}.jsonl"
        if path.exists():
            saved = [json.loads(line) for line in open(path, encoding="utf-8")]
            for label, wide in (("one place", False), ("several places", True)):
                rs = [r for r in saved if r["group"].endswith("_wide") == wide]
                print(f"  {name}, {label}: recall {sum(r['share'] for r in rs) / len(rs):.1%}, "
                      f"all anchors {sum(r['found'] for r in rs)}/{len(rs)}, "
                      f"mean passages {sum(r['passages'] for r in rs) / len(rs):.1f}")

    with open(OUT / f"retrieval_ranks_{split}.jsonl", "w", encoding="utf-8") as f:
        for name, rs in rows.items():
            for r in rs:
                f.write(json.dumps({"system": name, **r}) + "\n")

    print("\nAnswer in one place, not complete in the top 5: where the anchors are\n")
    for name, rs in rows.items():
        missed = [r["where"] for r in rs if not r["wide"] and (complete(r) is None or complete(r) > 5)]
        print(f"  {name}: {len(missed)} questions; " + ", ".join(
            f"{missed.count(w)} {w}" for w in ("not in the index", "spread over passages", "in one passage")))

    used = rows.get("+ a vector for each paragraph", [])
    path = OUT / f"retrieval_{split}_picked.jsonl"
    picked = {r["id"]: r for r in map(json.loads, open(path, encoding="utf-8"))} if path.exists() else {}
    print("\nImproved system, questions not complete in the top 5 (rank of each anchor; then whether picking got it)\n")
    for r in used:
        if complete(r) is None or complete(r) > 5:
            got = picked.get(r["id"])
            print(f"  {r['id']} {r['group']:14s} {r['anchor_ranks']}  "
                  f"{'' if got is None else 'read' if got['found'] else 'NOT READ'}  {r['question'][:110]}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--rank"]:
        rank(sys.argv[2])
    else:
        main((sys.argv[1:2] or ["test2"])[0])
