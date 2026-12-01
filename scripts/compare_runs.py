import json, sys
from collections import defaultdict
from rag_eval import metrics
L = lambda p: [json.loads(l) for l in open(p, encoding="utf-8")]
ra_path, rb_path = sys.argv[1], sys.argv[2]
ret_a = sys.argv[3] if len(sys.argv) > 3 else None
a = {r["id"]: r for r in L(ra_path) if ret_a is None or r["retriever"] == ret_a}
b = {r["id"]: r for r in L(rb_path)}
full = lambda r: (r["answer_recall"] == 1.0 and not r["contradicted"] and r["behaviour_ok"]) if r["answer_recall"] is not None else r["behaviour_ok"]
caps = defaultdict(list)
for i, rb in b.items():
    if i not in a: continue
    ra = a[i]; c = ra["capability"] if ra["wording"] == "original" else "robust_wording"
    caps[c].append((ra, rb)); caps["ALL"].append((ra, rb))
m = lambda xs: sum(xs)/len(xs) if xs else float("nan")
print("| ability | n | fully correct | P(not better) | answer recall | context recall | behaviour ok | invented |")
print("|---|---|---|---|---|---|---|---|")
for c, ps in sorted(caps.items()):
    fa = [float(full(x)) for x, _ in ps]; fb = [float(full(y)) for _, y in ps]
    ar = [(x["answer_recall"], y["answer_recall"]) for x, y in ps if x["answer_recall"] is not None and y["answer_recall"] is not None]
    cr = [(x["context_recall"], y["context_recall"]) for x, y in ps if x["context_recall"] is not None and y["context_recall"] is not None]
    f2 = lambda k: f"{m([x[k] for x,_ in ps]):.2f} -> {m([y[k] for _,y in ps]):.2f}"
    print(f"| {c} | {len(ps)} | {m(fa):.2f} -> {m(fb):.2f} | {metrics.paired_bootstrap(fa, fb):.2f} | "
          + (f"{m([x for x,_ in ar]):.2f} -> {m([y for _,y in ar]):.2f}" if ar else "-") + " | "
          + (f"{m([x for x,_ in cr]):.2f} -> {m([y for _,y in cr]):.2f}" if cr else "-")
          + f" | {f2('behaviour_ok')} | {f2('invented')} |")
