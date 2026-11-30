"""Paths and model settings. Override models with environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PDF_PATH = DATA / "source.pdf"
CHROMA_DIR = DATA / "chroma"
CACHE_PATH = DATA / "llm_cache.sqlite"
BENCH_DIR = ROOT / "benchmark"
RESULTS_DIR = ROOT / "results"

EMBED_MODEL = os.environ.get("RAG_EMBED_MODEL", "text-embedding-3-small")
# Generator and judge are separate so the judge does not grade its own output.
CHAT_MODEL = os.environ.get("RAG_CHAT_MODEL", "gpt-4.1-mini")
JUDGE_MODEL = os.environ.get("RAG_JUDGE_MODEL", "gpt-4.1")

CHUNK_MIN_TOKENS = 300
CHUNK_MAX_TOKENS = 500
TOKENIZER = "cl100k_base"

DEFAULT_K = 5
DEFAULT_THRESHOLD = 0.5
MAX_WORKERS = int(os.environ.get("RAG_MAX_WORKERS", "8"))
