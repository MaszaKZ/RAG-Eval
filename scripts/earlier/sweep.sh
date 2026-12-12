# One-at-a-time configuration experiments (Anyscale style) on the capability set.
# Base: tables parser, dense, k=5, chunks 300-500, text-embedding-3-small,
# gpt-4.1-mini, period-check prompt (results/earlier/v3/capability_rows_slotcheck.jsonl).
set -e
export RAG_PARSER=tables RAG_BENCH_DIR=benchmarks/earlier/v3
PY=.venv/Scripts/python
mkdir -p results/earlier/v3/logs
run() { $PY -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/earlier/v3/logs/$2.log" 2>&1 && echo "done: $2" || { echo "FAILED: $2 (see results/earlier/v3/logs/$2.log)"; exit 1; }; }
# The final configuration is the 'combo_routed' line below.
# ingest the base index, the new chunk sizes and the large embedding
$PY -m rag_eval ingest | tail -1
RAG_CHUNK_MIN=200 RAG_CHUNK_MAX=300 $PY -m rag_eval ingest --min-tokens 200 --max-tokens 300 | tail -1
RAG_CHUNK_MIN=600 RAG_CHUNK_MAX=800 $PY -m rag_eval ingest --min-tokens 600 --max-tokens 800 | tail -1
RAG_EMBED_MODEL=text-embedding-3-large $PY -m rag_eval ingest | tail -1
run "retrievers=('dense',), k=3, system='slotcheck', tag='_k3'" k3
run "retrievers=('dense',), k=8, system='slotcheck', tag='_k8'" k8
run "retrievers=('dense',), k=12, system='slotcheck', tag='_k12'" k12
RAG_CHUNK_MIN=200 RAG_CHUNK_MAX=300 run "retrievers=('dense',), system='slotcheck', tag='_c200'" chunks200
RAG_CHUNK_MIN=600 RAG_CHUNK_MAX=800 run "retrievers=('dense',), system='slotcheck', tag='_c600'" chunks600
RAG_EMBED_MODEL=text-embedding-3-large run "retrievers=('dense',), system='slotcheck', tag='_emb_large'" emb_large
RAG_TRANSLATE=1 run "retrievers=('dense',), system='slotcheck', tag='_translate'" translate
run "retrievers=('rerank',), system='slotcheck', tag='_rerank'" rerank
RAG_CHAT_MODEL=gpt-4.1 run "retrievers=('dense',), system='slotcheck', tag='_ans_gpt41'" ans_gpt41
RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('dense',), system='slotcheck', tag='_ans_haiku'" ans_haiku

# Combination of the cost-effective single changes
RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('dense',), k=8, system='slotcheck', tag='_combo'" combo

# Combination plus section routing for overview questions
RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('routed',), k=8, system='slotcheck', tag='_combo_routed'" combo_routed

# No retrieval: the whole filing in the context (haiku, period-check prompt)
RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('fulldoc',), system='slotcheck', tag='_fulldoc_haiku'" fulldoc

# Claim-level citations with exact quotes, for three versions
run "retrievers=('dense',), system='slotcheck', tag='_cite_C', cite=True" cite_C
RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('routed',), k=8, system='slotcheck', tag='_cite_final', cite=True" cite_final
RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('fulldoc',), system='slotcheck', tag='_cite_fulldoc', cite=True" cite_fulldoc
