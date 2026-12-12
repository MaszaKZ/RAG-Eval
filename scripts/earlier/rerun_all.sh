set -e
export RAG_BENCH_DIR=benchmarks/earlier/v3
mkdir -p results/earlier/v3/logs
R() { .venv/Scripts/python -u -c "from rag_eval import capability as cap; cap.run($1)" > "results/earlier/v3/logs/rerun_$2.log" 2>&1 && echo "done: $2 $1" || { echo "FAILED: $2 $1 (see results/earlier/v3/logs/rerun_$2.log)"; exit 1; }; }
# Parse and embed what the runs below read. hi_res needs Poppler and Tesseract
# (RAG_POPPLER_BIN, RAG_TESSERACT_DIR) unless data/hires_elements.json is present.
RAG_PARSER=unstructured .venv/Scripts/python -m rag_eval ingest | tail -1
RAG_PARSER=tables .venv/Scripts/python -m rag_eval ingest | tail -1
RAG_PARSER=hires .venv/Scripts/python -m rag_eval ingest | tail -1
RAG_PARSER=unstructured R "tag='_unstructured'" unstructured
RAG_PARSER=tables R "" tables
RAG_PARSER=tables R "system='slotcheck', tag='_slotcheck'" tables
RAG_PARSER=tables R "retrievers=('routed',), system='slotcheck', tag='_routed'" tables
RAG_PARSER=tables R "retrievers=('decomposed',), system='slotcheck', tag='_decomposed2'" tables
RAG_PARSER=hires R "retrievers=('dense',), system='slotcheck', tag='_hires_slotcheck'" hires
