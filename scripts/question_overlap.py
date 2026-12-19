"""How many test questions repeat a question the system was tuned on, and the results without them.

    python scripts/question_overlap.py                  # saved embeddings only; a call is an error
    python scripts/question_overlap.py --allow-calls    # embeds the questions first, well under a cent

The test questions were drawn from random places in the same document as the earlier ones, so
some ask nearly the same thing. A test question counts as a repeat when at least half of its
anchors (the exact figures or phrases its answer needs) are anchors of one earlier question, or
when its embedding has a cosine of at least 0.85 with an earlier question's. This finds most
repeats and not all: a question asked again in other words can fall just below (q333 and q149 both
ask about a reserve for the same lawsuits, at 0.84). The last group uses a stricter idea of new.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rag_eval import capability, llm, located  # noqa: E402

RESULTS = ROOT / "results" / "located"
COSINE, SHARED = 0.85, 0.5


def no_calls():
    sys.exit("The questions' embeddings are not saved on this computer. Add --allow-calls to make them.")


def rows(name):
    return {r["id"]: r for r in map(json.loads, open(RESULTS / f"{name}.jsonl", encoding="utf-8"))}


def unit(items):
    m = np.array(llm.embed([it["question"] for it in items]))
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def main():
    if "--allow-calls" not in sys.argv:
        llm.client = no_calls
    items = located.load(None)
    by_id = {it["id"]: it for it in items}
    test = [it for it in items if it["split"] == "test2" and not it["wide"] and not it["probe"]]
    old = [it for it in items if it["split"] != "test2"]
    cosine = unit(test) @ unit(old).T
    anchors = [{located._norm(a) for a in it["anchors"]} for it in old]
    groups = {"Repeats an earlier question": [], "Not found to repeat one": [], "Of these, clearly new": []}
    for n, it in enumerate(test):
        own = {located._norm(a) for a in it["anchors"]}
        shared = max(len(own & a) / len(own) for a in anchors)
        repeats = shared >= SHARED or cosine[n].max() >= COSINE
        groups["Repeats an earlier question" if repeats else "Not found to repeat one"].append(it["id"])
        if shared == 0 and cosine[n].max() < 0.80:
            groups["Of these, clearly new"].append(it["id"])
    read = [rows("retrieval_test2_baseline"), rows("retrieval_test2_picked")]
    right = [rows("capability_rows_test2_baseline_all"), rows("capability_rows_test2_picked")]
    groups["All"] = [it["id"] for it in test]
    print("| Test questions, one place | n | Retrieved: baseline | improved | Right: baseline | improved |\n|---|---|---|---|---|---|")
    for name, ids in groups.items():
        got = [sum(r[i]["found"] for i in ids) for r in read] + [
            sum(bool(capability._full(r[i], by_id)) for i in ids) for r in right]
        print(f"| {name} | {len(ids)} | " + " | ".join(map(str, got)) + " |")


if __name__ == "__main__":
    main()
