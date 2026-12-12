# Answers (not only retrieval) on the wide questions and the verified table-cell probes of a split.
#   bash scripts/located_answers.sh dev
#   bash scripts/located_answers.sh test    # once, at the end; also runs the whole-document reference
# Cell probes are graded by program where the answer is a figure (RAG_GRADER=cascade).
set -e
SPLIT=${1:-dev}
export RAG_RECALL_MODEL=0 RAG_RUN_DIR=results/located PYTHONIOENCODING=utf-8
PY=.venv/Scripts/python
HAIKU=anthropic/claude-haiku-5.5
mkdir -p results/located/logs
WIDE="[it['id'] for it in __import__('rag_eval.located', fromlist=['x']).load('$SPLIT', probes=False) if it['wide']]"
CELL="[i for i in __import__('json').load(open('benchmarks/located/probe_verified.json'))['verified'] if i in {it['id'] for it in __import__('rag_eval.probes', fromlist=['x']).load('$SPLIT')}]"
run() { for try in 1 2 3; do $PY -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/located/logs/$2.log" 2>&1 && { echo "done: $2"; return 0; }; echo "attempt $try failed: $2 ($(tail -1 results/located/logs/$2.log | cut -c1-150))"; done; echo "FAILED: $2"; exit 1; }
systems() {  # ids, tag part, items file
  export RAG_ITEMS=$3
  RAG_PARSER=unstructured run "retrievers=('dense',), ids=$1, tag='_${SPLIT}_$2_baseline'" ${SPLIT}_$2_baseline
  RAG_PARSER=tables RAG_EMBED_MODEL=text-embedding-3-large RAG_THRESHOLD=0.5 RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU \
    run "retrievers=('routed',), k=8, system='slotcheck', ids=$1, tag='_${SPLIT}_$2_oldfinal'" ${SPLIT}_$2_oldfinal
  RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU \
    run "retrievers=('expanded',), system='general', ids=$1, tag='_${SPLIT}_$2_chains'" ${SPLIT}_$2_chains
}
systems "$WIDE" wide benchmarks/located/items.jsonl
RAG_GRADER=cascade systems "$CELL" cell benchmarks/located/probe_items.jsonl
if [ "$SPLIT" = test ]; then
  RAG_ITEMS=benchmarks/located/items.jsonl RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general RAG_CHAT_MODEL=$HAIKU \
    run "retrievers=('fulldoc',), system='general', ids=$WIDE, tag='_test_wide_fulldoc'" test_wide_fulldoc
fi
