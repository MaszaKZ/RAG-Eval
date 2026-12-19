"""What one question costs and how long it takes, measured: tokens, the provider's charge and
seconds, with the cache bypassed so every call is really made. Questions run one at a time, so
each timing is one user's wait. The same questions for every system (the newest written round).

Run once per system under that system's settings, then print the table:

    RAG_NO_CACHE=1 python scripts/cost_speed.py dense baseline          # the baseline
    RAG_NO_CACHE=1 RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general \
      RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 python scripts/cost_speed.py picked improved
    (the same settings)                python scripts/cost_speed.py fulldoc whole_document
    python scripts/cost_speed.py report baseline improved whole_document
"""
import json
import os
import random
import statistics as st
import sys
import time

from rag_eval import config, llm, located

N = 12
OUT = config.ROOT / "results/targeted"


def run(retriever, name):
    if os.environ.get("RAG_NO_CACHE") != "1":
        sys.exit("Set RAG_NO_CACHE=1: an answer from the cache costs nothing and takes no time, and would be measured as such.")
    from rag_eval.answer import answer
    from rag_eval.ingest import load_chunks
    from rag_eval.retrieve import build
    items = [it for it in located.load("test2", probes=False) if not it["wide"]]
    items = random.Random(4).sample(items, N)
    by_id = {c.id: c for c in load_chunks()}
    ret = build(retriever)
    os.environ["RAG_RUN_TAG"] = tag = f"cost_speed_{name}_{int(time.time())}"
    times = []
    for it in items:
        began = time.perf_counter()
        answer(it["question"], ret, by_id, config.DEFAULT_K, system=None if name == "baseline" else "general")
        times.append(time.perf_counter() - began)
    use = llm.usage(tag)
    if any(u["no_cost"] for u in use.values()):
        sys.exit("The provider did not report what some calls cost, so there is no cost to write down.")
    for m, u in use.items():
        if u["calls"] % N:  # a reply that could not be used was asked for again
            print(f"note: {u['calls']} calls to {m} for {N} questions; the averages include the repeated ones", file=sys.stderr)
    q = st.quantiles(times, n=10)
    row = {"system": name, "retriever": retriever, "n": N, "median_s": round(st.median(times), 1),
           "p10_s": round(q[0], 1), "p90_s": round(q[-1], 1),
           "tokens_in": round(sum(u["in"] for u in use.values()) / N), "tokens_out": round(sum(u["out"] for u in use.values()) / N),
           "cost_per_1000": round(1000 * sum(u["cost"] for u in use.values()) / N, 2),
           "by_model": {m: {"calls": u["calls"], "cost": round(u["cost"], 4)} for m, u in use.items()}}
    OUT.mkdir(exist_ok=True)
    (OUT / f"cost_speed_{name}.json").write_text(json.dumps(row, indent=1), encoding="utf-8")
    print(json.dumps(row))


def report(names):
    rows = [json.loads((OUT / f"cost_speed_{n}.json").read_text(encoding="utf-8")) for n in names]
    base = rows[0]["cost_per_1000"]
    print("| System | Tokens in per question | Tokens out | Cost per 1,000 questions | Times the first | Median seconds (10th-90th) |\n|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['system'].replace('_', ' ')} | {r['tokens_in']:,} | {r['tokens_out']:,} | ${r['cost_per_1000']:.2f} | "
              f"{r['cost_per_1000'] / base:.1f} | {r['median_s']} ({r['p10_s']}-{r['p90_s']}) |")


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(sys.argv[2:])
    else:
        run(sys.argv[1], sys.argv[2])
