# Retrieval only, scored by program, on every located question and every table-cell probe of a split.
#   bash scripts/located_retrieval.sh dev
#   bash scripts/located_retrieval.sh test    # once, at the end
# No answers are generated. Cost: query embeddings, plus one routing call per question for the old configuration.
set -e
SPLIT=${1:-dev}
PY=.venv/Scripts/python
HAIKU=anthropic/claude-haiku-5.5
export PYTHONIOENCODING=utf-8
both() {  # retriever k tag
  $PY -m rag_eval.located retrieve $SPLIT $1 $2 $3 2>&1 | grep -v Warning
  $PY -m rag_eval.probes retrieve $SPLIT $1 $2 $3 2>&1 | grep -v Warning
}
RAG_PARSER=unstructured both dense 5 _baseline
RAG_PARSER=tables RAG_EMBED_MODEL=text-embedding-3-large RAG_THRESHOLD=0.5 RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU RAG_PROMPT_SET=tuned both routed 8 _oldfinal
RAG_PARSER=layout RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU both expanded 5 _candidate
RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU both expanded 5 _chains
RAG_PICK_MODEL=google/gemini-3.8-flash RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_TRANSLATE=1 RAG_CHAT_MODEL=$HAIKU both picked 5 _picked
