"""Why were a question's anchors not retrieved? Dev questions only, candidate system.
  RAG_PARSER=layout python scripts/located_diagnose.py
For each located question: which chunks hold its anchors, where the dense
ranking puts the best of them, and what the candidate actually read."""
import json
import os
import sys

sys.path.insert(0, ".")
os.environ.setdefault("RAG_PARSER", "layout")
os.environ["RAG_RUN_DIR"] = "results_located"
from rag_eval import located, retrieve, sections as sec  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402

chunks = load_chunks()
by_id = {c.id: c for c in chunks}
norm = located._norm
flat = {c.id: norm(c.text) for c in chunks}
entries = json.loads(sec._path().read_text(encoding="utf-8"))
entry_of = {}
for n, e in enumerate(entries):
    for c in e["chunks"]:
        entry_of.setdefault(c, n)
dense = retrieve.Dense()
ratio = sec.calibrate_cutoff(dense)["ratio"]
rows = {r["id"]: r for r in map(json.loads, open("results_located/capability_rows_dev_candidate.jsonl",
                                                 encoding="utf-8"))}
out = []
for it in located.load("dev", probes=False):
    anchors = [norm(a) for a in it["anchors"]]
    holds_all = [c.id for c in chunks if all(a in flat[c.id] for a in anchors)]
    holds_any = [c.id for c in chunks if any(a in flat[c.id] for a in anchors)]
    ranking = dense.search(it["question"], len(chunks))
    rank = {c: n for n, (c, _) in enumerate(ranking)}
    score = dict(ranking)
    target = holds_all or holds_any
    best = min(target, key=rank.get) if target else None
    read = rows[it["id"]]["retrieved"]
    found = located.anchors_found(it, "\n".join(by_id[c].text for c in read))
    top5 = [c for c, _ in ranking[:5]]
    kept = [c for c, s in ranking[:5] if s >= ratio * ranking[0][1]]
    if found:
        cause = "found"
    elif not holds_any:
        cause = "anchors not in the parse"
    elif not holds_all:
        cause = "anchors split across chunks" if best is not None and rank[best] < 5 else "split, and ranked low"
    elif rank[best] >= 5:
        cause = "right chunk ranked below top 5"
    elif best not in kept:
        cause = "right chunk in top 5, cut by the ratio"
    else:
        cause = "other"
    out.append({"id": it["id"], "part": it["stratum"], "page": it["page"], "cause": cause,
                "rank": rank[best] if best else None, "score": round(score[best], 2) if best else None,
                "top": round(ranking[0][1], 2), "read": len(read),
                "top5_pages": [by_id[c].page_start for c in top5],
                "same_entry_as_top5": bool(best) and entry_of.get(best) in {entry_of.get(c) for c in kept},
                "question": it["question"]})

for part in ("body", "exhibits"):
    sub = [o for o in out if o["part"] == part]
    ranks = sorted(o["rank"] for o in sub if o["rank"] is not None)
    print(f"\n== {part}: {len(sub)} questions; rank of the chunk holding the anchors: "
          f"top1 {sum(r == 0 for r in ranks)}, top5 {sum(r < 5 for r in ranks)}, top10 {sum(r < 10 for r in ranks)}, "
          f"top20 {sum(r < 20 for r in ranks)}, worst {ranks[-1]}; median top score {sorted(o['top'] for o in sub)[len(sub) // 2]}")
    causes = {}
    for o in sub:
        causes[o["cause"]] = causes.get(o["cause"], 0) + 1
    print("  ", causes)
    for o in sub:
        if o["cause"] != "found":
            print(f"  {o['id']} p{o['page']} {o['cause']} | rank {o['rank']} score {o['score']} (best {o['top']}) | "
                  f"read {o['read']} | top-5 pages {o['top5_pages']}\n      {o['question'][:150]}")
