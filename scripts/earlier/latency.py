"""Real latency per question, with the cache bypassed (RAG_NO_CACHE=1).

Questions run one at a time so each timing is one user's wait: query
translation, embedding, retrieval (and routing) plus the answer call, measured
end to end through OpenRouter from this machine. Network and provider load add
noise, so medians are reported with the spread.

Run from the project root, for example:
  RAG_PARSER=tables RAG_NO_CACHE=1 RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 \
  RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 python scripts/earlier/latency.py routed 8
"""
import json
import random
import statistics as st
import sys
import time

sys.path.insert(0, ".")
from rag_eval import capability as cap, config  # noqa: E402
from rag_eval.answer import answer  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402
from rag_eval.retrieve import build  # noqa: E402

retriever = sys.argv[1] if len(sys.argv) > 1 else "routed"
k = int(sys.argv[2]) if len(sys.argv) > 2 else 8
items = [it for it in cap.load() if it.get("verified") and it.get("wording") == "original"
         and it["expected"] == "answer"]
random.Random(1).shuffle(items)
items = items[:20]
by_id = {c.id: c for c in load_chunks()}
ret = build(retriever)
times = []
for it in items:
    t = time.perf_counter()
    answer(it["question"], ret, by_id, k, system="slotcheck")
    times.append(time.perf_counter() - t)
q = st.quantiles(times, n=10)
out = {"retriever": retriever, "k": k, "model": config.CHAT_MODEL, "n": len(times),
       "median_s": round(st.median(times), 2), "p10_s": round(q[0], 2), "p90_s": round(q[-1], 2),
       "mean_s": round(st.mean(times), 2)}
print(json.dumps(out))
# RAG_NO_CACHE=1 skips both reading and writing the cache, so timing runs leave
# the cached answers behind the saved results untouched.
with open(config.ROOT / "results/earlier/v3" / "latency.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(out) + "\n")
