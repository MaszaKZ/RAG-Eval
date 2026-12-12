"""Compare the program grader with the model grader on cached answers.
Costs nothing: it only reads results/earlier/v3/capability_rows*.jsonl.
Run from the project root: python scripts/earlier/progscore_check.py [--show N]"""
import glob
import json
import sys
from collections import Counter, defaultdict

sys.path.insert(0, ".")
from rag_eval import capability as cap  # noqa: E402
from rag_eval.progscore import grade  # noqa: E402

items = {it["id"]: it for it in cap.load()}
show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 0
tot = Counter(); by_cap = defaultdict(Counter); examples = []
for path in sorted(glob.glob("results/earlier/v3/capability_rows*.jsonl")):
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        it = items.get(r["id"])
        if not it or not it.get("verified") or "points" not in r:
            continue
        g = grade(it, r["answer"])
        model_full = bool(cap.strict_full(r, it))
        c = it["capability"] if it.get("wording", "original") == "original" else "robust_wording"
        for k in (tot, by_cap[c]):
            k["rows"] += 1
            if g["decided"]:
                k["decided"] += 1
                k["agree"] += g["full"] == model_full
                k["prog_yes_model_no"] += g["full"] and not model_full
                k["prog_no_model_yes"] += (not g["full"]) and model_full
        if g["decided"] and g["full"] != model_full:
            examples.append((path.split("capability_rows")[-1], c, it, r, g))
print("| capability | answers | decided by program | agree with model grader | program yes, model no | program no, model yes |")
print("|---|---|---|---|---|---|")
for c, k in [("ALL", tot)] + sorted(by_cap.items()):
    d = k["decided"]
    print(f"| {c} | {k['rows']} | {d} ({d / k['rows']:.0%}) | " + (f"{k['agree'] / d:.1%}" if d else "-")
          + f" | {k['prog_yes_model_no']} | {k['prog_no_model_yes']} |")
import random
random.Random(0).shuffle(examples)
for tag, c, it, r, g in examples[:show]:
    print(f"\n[{tag} {c}] prog={g['full']} model points={r['points']} beh={r['behaviour_ok']}\n Q: {it['question'][:110]}\n KP: {[n[:90] for n in it['nuggets'][:3]]}\n A: {r['answer'][:260]!r}\n prog points: {g['points']} | model reason: {r.get('reason','')[:160]}")
