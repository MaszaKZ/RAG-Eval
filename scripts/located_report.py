"""Table of the located-question runs. Reads saved results only.
  python scripts/located_report.py dev
Each system's retrieval is scored by program against its own parse: are the
question's anchors in the passages it read?"""
import json
import os
import subprocess
import sys

sys.path.insert(0, ".")
SPLIT = (sys.argv[1:2] or ["dev"])[0]
SYSTEMS = [("baseline", "dense", "unstructured", ""), ("oldfinal", "routed", "tables", ""),
           ("candidate", "expanded", "layout", ""), ("chains", "expanded", "layout", "1"),
           ("fulldoc", "fulldoc", "layout", "")]
SYSTEMS = [s for s in SYSTEMS if os.path.exists(f"results_located/capability_rows_{SPLIT}_{s[0]}.jsonl")]
GROUPS = ["body", "exhibits", "refuse", "false_premise"]

if len(sys.argv) > 2:  # child: one system under its own parser
    os.environ["RAG_RUN_DIR"] = "results_located"
    from rag_eval import located
    name, retriever = sys.argv[2], sys.argv[3]
    print(json.dumps(located.retrieval(f"_{SPLIT}_{name}", retriever)))
    sys.exit()

from rag_eval import capability as cap, located  # noqa: E402

items = {it["id"]: it for it in located.load(SPLIT)}
closed = {}
path = f"results_located/closedbook_{SPLIT}.jsonl"
if os.path.exists(path):
    closed = {r["id"]: r["full"] for r in map(json.loads, open(path, encoding="utf-8"))}
table, per_item = {}, {}
for name, retriever, parser, ctx in SYSTEMS:
    rows = {r["id"]: r for r in map(json.loads, open(f"results_located/capability_rows_{SPLIT}_{name}.jsonl",
                                                    encoding="utf-8"))}
    env = {**os.environ, "RAG_PARSER": parser, "RAG_CONTEXT": ctx}
    got = json.loads(subprocess.run([sys.executable, __file__, SPLIT, name, retriever], env=env,
                                    capture_output=True, text=True).stdout.strip().splitlines()[-1])
    per_item[name] = {i: (bool(cap._full(r, items)), got.get(i, {}).get("found"), len(r["retrieved"]))
                      for i, r in rows.items() if i in items}
    for g in GROUPS:
        ids = [i for i in per_item[name] if items[i]["capability"] == g]
        if not ids:
            continue
        full = sum(per_item[name][i][0] for i in ids)
        ret = [per_item[name][i][1] for i in ids if per_item[name][i][1] is not None]
        read = sorted(per_item[name][i][2] for i in ids)
        table[name, g] = (full, len(ids), sum(ret), len(ret), read[len(read) // 2])

print(f"{SPLIT}: fully correct / anchors retrieved / median passages read")
print(f"{'':12s}" + "".join(f"{g:>26s}" for g in GROUPS))
for name, *_ in SYSTEMS:
    cells = []
    for g in GROUPS:
        if (name, g) not in table:
            cells.append(f"{'-':>26s}")
            continue
        f, n, r, rn, med = table[name, g]
        cells.append(f"{f:3d}/{n:<3d} {(str(r) + '/' + str(rn)) if rn else '   -':>7s} {med:4d}p".rjust(26))
    print(f"{name:12s}" + "".join(cells))
if closed:
    for g in ("body", "exhibits"):
        ids = [i for i in closed if items.get(i, {}).get("capability") == g]
        print(f"no document  {g}: {sum(closed[i] for i in ids)}/{len(ids)} right")

print("\nWhere a wrong answer came from (located questions): anchors not retrieved / retrieved but answered wrong")
for name in [x[0] for x in SYSTEMS if x[0] != 'fulldoc']:
    wrong = [i for i, (f, r, _) in per_item[name].items() if not f and not items[i]["probe"]]
    print(f"  {name:10s} {sum(per_item[name][i][1] is False for i in wrong)} / "
          f"{sum(per_item[name][i][1] is True for i in wrong)}   ids: {sorted(wrong)}")
if "fulldoc" in per_item:
    bad = sorted(i for i, (f, _, _) in per_item["fulldoc"].items() if not f)
    print("  wrong even with the whole document (question or grade to look at):", bad)

for x, y in (("oldfinal", "candidate"), ("candidate", "chains"), ("oldfinal", "chains")):
    if x in per_item and y in per_item:
        a, b = per_item[x], per_item[y]
        print(f"{y} vs {x}: " + "; ".join(
            f"{g} won {sum(b[i][0] and not a[i][0] for i in a if i in b and items[i]['capability'] == g)}"
            f" lost {sum(a[i][0] and not b[i][0] for i in a if i in b and items[i]['capability'] == g)}"
            for g in GROUPS))
