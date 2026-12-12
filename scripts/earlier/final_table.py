"""Final comparison of all RAG versions under the audited items."""
import sys

sys.path.insert(0, ".")
from rag_eval import capability as cap, metrics  # noqa: E402

VERSIONS = [("_unstructured", "dense", "A spec"), ("", "dense", "B tables"),
            ("_slotcheck", "dense", "C +period check"), ("_routed", "routed", "D +sections"),
            ("_decomposed2", "decomposed", "E +split"), ("_hires_slotcheck", "dense", "F hi_res +check")]
CAPS = ["ALL", "read_precisely", "compute", "integrate", "find", "summarize", "partial",
        "false_premise", "refuse", "robust_wording"]

# The 172 core items: the out-of-scope and injection items were added later
# and only some versions were rerun with them.
t = cap.rescore([v[0] for v in VERSIONS], exclude=cap.EXTRA_CAPABILITIES)
m = lambda xs: sum(xs) / len(xs) if xs else float("nan")
print("Fully correct on required points (answer recall over all points in brackets)\n")
print("| ability | n | " + " | ".join(v[2] for v in VERSIONS) + " |")
print("|---" * (len(VERSIONS) + 2) + "|")
for c in CAPS:
    cells, n = [], None
    for tag, ret, _ in VERSIONS:
        rows = t[(tag, ret)].get(c, [])
        n = n or len(rows)
        full = m([float(r["_full"]) for r in rows])
        rec = [r["answer_recall"] for r in rows if r["answer_recall"] is not None]
        cells.append(f"{full:.2f}" + (f" ({m(rec):.2f})" if rec else ""))
    print(f"| {c} | {n} | " + " | ".join(cells) + " |")

print("\nPaired bootstrap, P(next version not better) on ALL, fully correct:")
ids = lambda tag, ret: {r["id"]: float(r["_full"]) for r in t[(tag, ret)]["ALL"]}
for (ta, ra, na), (tb, rb, nb) in zip(VERSIONS, VERSIONS[1:]):
    a, b = ids(ta, ra), ids(tb, rb)
    common = sorted(set(a) & set(b))
    print(f"  {na} -> {nb}: {m([a[i] for i in common]):.2f} -> {m([b[i] for i in common]):.2f}, "
          f"P = {metrics.paired_bootstrap([a[i] for i in common], [b[i] for i in common]):.2f}")

print("\nAll three retrievers, ALL, fully correct on required points:")
for tag, name in (("_unstructured", "A spec"), ("", "B tables"), ("_slotcheck", "C +period check")):
    print(f"  {name}: " + ", ".join(f"{r} {m([float(x['_full']) for x in t[(tag, r)]['ALL']]):.2f}"
                                     for r in ("bm25", "dense", "hybrid")))
