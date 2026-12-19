# Extra experiments: out-of-scope and injection items, chunk_by_title,
# shortened embeddings, multi-turn follow-ups. Run from the project root.
set -e
export RAG_BENCH_DIR=benchmarks/earlier/v3
PY=.venv/Scripts/python
mkdir -p results/earlier/v3/logs
run() { $PY -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/earlier/v3/logs/$2.log" 2>&1 && echo "done: $2" || echo "FAILED: $2 (see results/earlier/v3/logs/$2.log)"; }
COMBO="RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5"
RAG_PARSER=tables $PY -c "from rag_eval.earlier.extra_items import add_items; print(len(add_items()), 'items')"
# out-of-scope and injection items on four versions (earlier items come from the cache)
RAG_PARSER=unstructured run "tag='_unstructured'" A
RAG_PARSER=tables run "system='slotcheck', tag='_slotcheck'" C
env RAG_PARSER=tables $COMBO bash -c "$(declare -f run); PY=$PY; run \"retrievers=('routed',), k=8, system='slotcheck', tag='_combo_routed'\" final"
RAG_PARSER=tables RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 run "retrievers=('fulldoc',), system='slotcheck', tag='_fulldoc_haiku'" fulldoc
# unstructured's own section-aware chunking, with the assignment's settings
RAG_PARSER=title $PY -m rag_eval ingest | tail -1
RAG_PARSER=title run "retrievers=('dense',), tag='_title'" title
# shortened 3-large embeddings in the combination
for d in 256 1024; do
  env RAG_PARSER=tables RAG_EMBED_DIMS=$d $COMBO bash -c "$(declare -f run); PY=$PY; run \"retrievers=('dense',), k=8, system='slotcheck', tag='_combo_d$d'\" dims$d"
done
# multi-turn follow-ups with the combination's settings
env RAG_PARSER=tables $COMBO $PY -c "from rag_eval.earlier.multiturn import run; run()"

# Seven-filing corpus: same combination, questions with an explicit period.
# The filings are in data/corpus (checksums in data/corpus/SHA256SUMS).
# benchmarks/earlier/v3/corpus_item_ids.json is a fixed list: the answerable items whose
# question states its period, picked once when the corpus was added.
(cd data/corpus && sha256sum -c SHA256SUMS > /dev/null) || { echo "FAILED: data/corpus does not match SHA256SUMS"; exit 1; }
RAG_PARSER=corpus RAG_EMBED_MODEL=text-embedding-3-large $PY -m rag_eval ingest | tail -1
RAG_PARSER=corpus RAG_EMBED_MODEL=text-embedding-3-large RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5 RAG_DOC_DESCRIPTION="NVIDIA Form 10-Q and 10-K filings for fiscal 2024 and fiscal 2025 (seven filings, quarters ended April 2023 to October 2024)" $PY -c "import json; from rag_eval import capability as cap; cap.run(retrievers=('dense',), k=8, system='slotcheck', tag='_corpus_combo', ids=json.load(open('benchmarks/earlier/v3/corpus_item_ids.json')))"
