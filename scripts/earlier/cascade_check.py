"""Regrade cached answers with the cascade grader and compare with the saved
all-model grades. Model calls the cascade still needs are served from the cache
when the saved run made the same call, so this costs nothing for those rows.
Run from the project root: python scripts/earlier/cascade_check.py"""
import glob
import json
import sys
from collections import Counter

sys.path.insert(0, ".")
from rag_eval import capability as cap  # noqa: E402
from rag_eval.progscore import grade  # noqa: E402

items = {it["id"]: it for it in cap.load()}
c = Counter()
for path in sorted(glob.glob("results/earlier/v3/capability_rows*.jsonl")):
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        it = items.get(r["id"])
        if not it or not it.get("verified") or "points" not in r:
            continue
        g = grade(it, r["answer"])
        refused = r["answer"].lstrip().upper().startswith("NOT FOUND")
        by_program = (g["decided"] and g["full"] and all(p is not None for p in g["points"])) or \
            (it["expected"] == "answer" and refused)
        model_full = bool(cap.strict_full(r, it))
        c["n"] += 1
        if by_program:
            c["program"] += 1
            prog_full = bool(g["full"])  # False for a refused answerable item, True for a correct refusal
            c["differs"] += prog_full != model_full
        cn = it.get("context_nuggets") or it["nuggets"]
        if r["context_recall"] is not None:
            c["recall_n"] += 1
            from rag_eval.progscore import answer_figures
            c["recall_program"] += all(answer_figures(n) for n in cn)
n = c["n"]
print(f"answers {n}: graded by program {c['program']} ({c['program']/n:.0%}), by model {n - c['program']} ({1 - c['program']/n:.0%}); "
      f"fully-correct verdict differs from all-model grading on {c['differs']} ({c['differs']/n:.2%})")
print(f"context recall: program for {c['recall_program']}/{c['recall_n']} ({c['recall_program']/c['recall_n']:.0%})")
calls_before = n + c["recall_n"]; calls_after = (n - c["program"]) + (c["recall_n"] - c["recall_program"])
print(f"model grading calls: {calls_before} -> {calls_after} ({calls_after/calls_before:.0%} of before)")
