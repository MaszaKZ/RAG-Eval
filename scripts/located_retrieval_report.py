"""Table of the retrieval-only runs (scripts/located_retrieval.sh). Reads saved results only.
  python scripts/located_retrieval_report.py dev
Single-place questions: all anchors read. Wide questions: mean share of anchors read.
Cell probes: row label and figure read (verified probes only)."""
import json
import math
import os
import re
import sys

sys.path.insert(0, ".")
SPLIT = (sys.argv[1:2] or ["dev"])[0]
SYSTEMS = ["_baseline", "_oldfinal", "_candidate", "_chains", "_picked"]
items = {}
for line in open("benchmarks/located/items.jsonl", encoding="utf-8"):
    it = json.loads(line)
    items[it["id"]] = it
verified = set(json.load(open("benchmarks/located/probe_verified.json"))["verified"])
tight = {i for i, it in items.items() if any(len(a.split()) >= 2 and re.search("[A-Za-z]{3}", a) for a in it["anchors"])}


def interval(k, n):
    """Wilson 95% interval for k of n."""
    if not n:
        return ""
    p, z = k / n, 1.96
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"[{max(0, mid - half):.2f}, {min(1, mid + half):.2f}]"


rows = {s: {r["id"]: r for r in map(json.loads, open(f"results/located/retrieval_{SPLIT}{s}.jsonl"))}
        for s in SYSTEMS if os.path.exists(f"results/located/retrieval_{SPLIT}{s}.jsonl")}
cells = {s: {r["id"]: r for r in map(json.loads, open(f"results/located/probes_{SPLIT}{s}.jsonl")) if r["id"] in verified}
         for s in SYSTEMS if os.path.exists(f"results/located/probes_{SPLIT}{s}.jsonl")}
print(f"{SPLIT}: retrieval scored by program")
for group in ("body", "exhibits"):
    print(f"\n{group}, single place: all anchors read (95% interval), median passages read")
    for s, r in rows.items():
        ids = [i for i in r if r[i]["group"] == group]
        k = sum(r[i]["found"] for i in ids)
        t = [i for i in ids if i in tight]
        med = sorted(r[i]["passages"] for i in ids)[len(ids) // 2]
        print(f"  {s[1:]:10s} {k:3d}/{len(ids):<3d} = {k / len(ids):.2f} {interval(k, len(ids))}  "
              f"with a phrase anchor: {sum(r[i]['found'] for i in t)}/{len(t)}   {med} passages")
for group in ("body_wide", "exhibits_wide"):
    print(f"\n{group}: mean share of anchors read, questions with every anchor read")
    for s, r in rows.items():
        ids = [i for i in r if r[i]["group"] == group]
        print(f"  {s[1:]:10s} {sum(r[i]['share'] for i in ids) / len(ids):.2f}   {sum(r[i]['found'] for i in ids)}/{len(ids)}   "
              f"{sorted(r[i]['passages'] for i in ids)[len(ids) // 2]} passages")
print("\ntable-cell probes: row label and figure read")
for s, r in cells.items():
    if not r:
        print(f"  {s[1:]:10s} none in this split")
        continue
    k = sum(x["found"] for x in r.values())
    print(f"  {s[1:]:10s} {k:3d}/{len(r):<3d} = {k / len(r):.2f} {interval(k, len(r))}")
if "_oldfinal" in rows and "_chains" in rows:
    for group in ("body", "exhibits"):
        a, b = rows["_oldfinal"], rows["_chains"]
        ids = [i for i in a if i in b and a[i]["group"] == group]
        won, lost = sum(b[i]["found"] and not a[i]["found"] for i in ids), sum(a[i]["found"] and not b[i]["found"] for i in ids)
        # exact two-sided sign test on the questions where the two differ
        n, k = won + lost, min(won, lost)
        p = min(1.0, 2 * sum(math.comb(n, j) for j in range(k + 1)) / 2 ** n) if n else 1.0
        print(f"\nchains vs old final, {group}: won {won}, lost {lost}, sign test P = {p:.3f}")
