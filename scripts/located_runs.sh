# Runs on the located questions (benchmarks/located/, built by `python -m rag_eval.located`).
#   bash scripts/located_runs.sh dev     # may be repeated and looked at
#   bash scripts/located_runs.sh test    # once, at the end
# Results go to results/located/. Run from the project root in Git Bash.
set -e
SPLIT=${1:-dev}
export RAG_RECALL_MODEL=0 RAG_ITEMS=benchmarks/located/items.jsonl RAG_RUN_DIR=results/located
PY=.venv/Scripts/python
HAIKU=anthropic/claude-haiku-5.5
mkdir -p results/located/logs
# First-round items only (single-place questions and the behaviour probes). The second round is
# scored on retrieval (located_retrieval.sh); its wide questions get answers in located_answers.sh.
IDS="[it['id'] for it in __import__('rag_eval.located', fromlist=['x']).load('$SPLIT') if it.get('round', 1) == 1]"
MAIN="[it['id'] for it in __import__('rag_eval.located', fromlist=['x']).load('$SPLIT', probes=False) if it.get('round', 1) == 1]"
run() { for try in 1 2 3; do $PY -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/located/logs/$2.log" 2>&1 && { echo "done: $2"; return 0; }; echo "attempt $try failed: $2 ($(tail -1 results/located/logs/$2.log | cut -c1-150))"; done; echo "FAILED: $2"; exit 1; }

# 1. The assignment's system: unstructured, text-embedding-3-small, top 5, cutoff 0.5.
RAG_PARSER=unstructured run "retrievers=('dense',), ids=$IDS, tag='_${SPLIT}_baseline'" ${SPLIT}_baseline
# 2. The configuration the report called final: table parser, 3-large, translation, routing, tuned prompts.
RAG_PARSER=tables RAG_EMBED_MODEL=text-embedding-3-large RAG_THRESHOLD=0.5 RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU \
  run "retrievers=('routed',), k=8, system='slotcheck', ids=$IDS, tag='_${SPLIT}_oldfinal'" ${SPLIT}_oldfinal
# 3. The candidate fixed at the protocol's commit: unstructured's elements, sections read with their hits.
RAG_PARSER=layout RAG_PROMPT_SET=general RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU \
  run "retrievers=('expanded',), system='general', ids=$IDS, tag='_${SPLIT}_candidate'" ${SPLIT}_candidate
# 3b. The candidate with each passage's heading chain in front of it (added after the dev diagnosis).
RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU   run "retrievers=('expanded',), system='general', ids=$IDS, tag='_${SPLIT}_chains'" ${SPLIT}_chains
# 4. The whole document in context, same parse and prompt as the candidate (located questions only).
RAG_PARSER=layout RAG_PROMPT_SET=general RAG_CHAT_MODEL=$HAIKU \
  run "retrievers=('fulldoc',), system='general', ids=$MAIN, tag='_${SPLIT}_fulldoc'" ${SPLIT}_fulldoc
# 5. No document at all.
RAG_CHAT_MODEL=$HAIKU $PY -m rag_eval.located closedbook $SPLIT | tail -1
