"""Out-of-sample check of the program grader on answers known to be wrong:
results/earlier/v3/counterfactual_rows.jsonl holds answers given after a figure in the
context was changed; rows with verdict "context" state the changed figure, so
none of them is fully correct against the original key points.
Run from the project root: python scripts/earlier/progscore_regression.py"""
import json
import sys
from collections import Counter

sys.path.insert(0, ".")
from rag_eval import capability as cap  # noqa: E402
from rag_eval.progscore import grade  # noqa: E402

items = {it["id"]: it for it in cap.load()}
c = Counter(); by_cap = Counter()
for line in open("results/earlier/v3/counterfactual_rows.jsonl", encoding="utf-8"):
    r = json.loads(line)
    it = items.get(r["id"])
    if r.get("verdict") != "context" or not it or "answer" not in r:
        continue
    g = grade(it, r["answer"])
    k = "undecided" if not g["decided"] else "judged fully correct (WRONG)" if g["full"] else "judged wrong (right)"
    c[k] += 1
    if g["decided"] and g["full"]:
        by_cap[it["capability"]] += 1
print(dict(c), "| false passes by capability:", dict(by_cap))
