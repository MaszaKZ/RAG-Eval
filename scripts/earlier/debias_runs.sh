# Three follow-up runs of the final configuration on the capability set.
# Context recall is off (RAG_RECALL_MODEL=0): it is a diagnostic and takes no
# part in "fully correct". Run from the project root in Git Bash.
set -e
export RAG_PARSER=tables RAG_BENCH_DIR=benchmarks/earlier/v3 RAG_RECALL_MODEL=0
PY=.venv/Scripts/python
mkdir -p results/earlier/v3/logs
run() { $PY -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/earlier/v3/logs/$2.log" 2>&1 && echo "done: $2" || { echo "FAILED: $2 (see results/earlier/v3/logs/$2.log)"; exit 1; }; }
FINAL="retrievers=('routed',), k=8, system='slotcheck'"
# 1. The final configuration with the general prompt set (no benchmark cues).
RAG_PROMPT_SET=general RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "$FINAL, tag='_final_general'" final_general
# 2. The final configuration with the assignment's embedding model.
RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "$FINAL, tag='_final_small'" final_small
# 3. The final configuration with an answer model released before the filing
#    (gpt-4o-mini-2024-07-18; the 10-Q was filed in late August 2024).
RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=openai/gpt-4o-mini-2024-07-18 run "$FINAL, tag='_final_predoc'" final_predoc
