"""How much model grading a cascade saves, and agreement with blind grades.
Reads cached rows only. Run from the project root."""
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
        g = grade(it, r["answer"]); m = bool(cap.strict_full(r, it))
        refused = r["answer"].lstrip().upper().startswith("NOT FOUND")
        kind = "undecided" if not g["decided"] else "yes" if g["full"] else "no_refused" if refused and it["expected"] == "answer" else "no_other"
        c[kind] += 1; c[kind + "_model_yes"] += m
n = sum(c[k] for k in ("yes", "no_refused", "no_other", "undecided"))
print(f"answers: {n}")
for k, label in (("yes", "program: fully correct"), ("no_refused", "program: wrong, an answerable item was refused"),
                 ("no_other", "program: wrong, a required figure is absent"), ("undecided", "left to the model")):
    print(f"  {label}: {c[k]} ({c[k]/n:.0%}); model grader says fully correct for {c[k+'_model_yes']} ({c[k+'_model_yes']/max(c[k],1):.1%})")
to_model = c["no_other"] + c["undecided"]
err = (c["yes"] - c["yes_model_yes"]) + c["no_refused_model_yes"]
print(f"cascade (trust 'yes' and 'refused', send the rest to the model): model calls for {to_model/n:.0%} of answers; "
      f"disagreement with all-model grading {err}/{n} = {err/n:.2%}")

print("\nagainst blind grades:")
for stem in ("score_review", "combo_review", "fulldoc_review"):
    L = lambda p: {json.loads(l)["rid"]: json.loads(l) for l in open(p, encoding="utf-8")}
    key, grd, its = L(f"results/earlier/v3/{stem}_key.jsonl"), L(f"results/earlier/v3/{stem}_grades.jsonl"), L(f"results/earlier/v3/{stem}_items.jsonl")
    s = Counter()
    for rid, k in key.items():
        it = items.get(k["id"])
        if not it or len(grd[rid]["points"]) != len(it["nuggets"]):
            s["skipped (key points changed since)"] += 1; continue
        rev = bool(cap.strict_full({"points": grd[rid]["points"], "behaviour_ok": grd[rid]["behaviour_ok"]}, it))
        g = grade(it, its[rid]["system_answer"])
        s["n"] += 1
        if "points" in k and k["points"] is not None:
            mod = bool(cap.strict_full({"points": k["points"], "behaviour_ok": k["behaviour_ok"]}, it))
            s["model_agree"] += mod == rev; s["model_n"] += 1
        if g["decided"]:
            s["decided"] += 1; s["prog_agree"] += g["full"] == rev
    print(f"  {stem}: {dict(s)}")
