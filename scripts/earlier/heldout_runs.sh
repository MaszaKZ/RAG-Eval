# Held-out questions (benchmarks/earlier/heldout/, built by `python -m rag_eval.earlier.heldout build`)
# and the unstructured text-layer table parser. Each system is scored on the
# held-out set once. Run from the project root in Git Bash.
set -e
export RAG_RECALL_MODEL=0
PY=.venv/Scripts/python
mkdir -p results/earlier/v3/logs
run() { $PY -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/earlier/v3/logs/$2.log" 2>&1 && echo "done: $2" || { echo "FAILED: $2 (see results/earlier/v3/logs/$2.log)"; exit 1; }; }
FINAL="retrievers=('routed',), k=8, system='slotcheck'"
HAIKU=anthropic/claude-haiku-5.5
# The assignment's baseline, the final configuration with each prompt set, and the whole filing in context.
RAG_ITEMS=benchmarks/earlier/heldout/items.jsonl RAG_PARSER=unstructured run "retrievers=('dense',), tag='_heldout_baseline'" heldout_baseline
RAG_ITEMS=benchmarks/earlier/heldout/items.jsonl RAG_PARSER=tables RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU run "$FINAL, tag='_heldout_final'" heldout_final
RAG_ITEMS=benchmarks/earlier/heldout/items.jsonl RAG_PARSER=tables RAG_PROMPT_SET=general RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU run "$FINAL, tag='_heldout_general'" heldout_general
RAG_ITEMS=benchmarks/earlier/heldout/items.jsonl RAG_PARSER=tables RAG_CHAT_MODEL=$HAIKU run "retrievers=('fulldoc',), system='slotcheck', tag='_heldout_fulldoc'" heldout_fulldoc
# unstructured with table cells read from the PDF text layer, in the same setting as step C
# (dense, 5 passages, gpt-4.1-mini, period-check prompt) on the 172 questions.
RAG_PARSER=unstructured_tables $PY -m rag_eval ingest | tail -1
RAG_BENCH_DIR=benchmarks/earlier/v3 RAG_PARSER=unstructured_tables run "retrievers=('dense',), system='slotcheck', tag='_ut_slotcheck'" ut_slotcheck
