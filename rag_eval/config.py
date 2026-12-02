"""Paths and model settings. Override models with environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# RAG_PDF and RAG_DATA_DIR point the whole pipeline at another document, with its
# parse, chunks and index kept apart from the assignment's (scripts/checks.py).
DATA = ROOT / os.environ.get("RAG_DATA_DIR", "data")
PDF_PATH = Path(os.environ["RAG_PDF"]) if os.environ.get("RAG_PDF") else DATA / "source.pdf"
CHROMA_DIR = DATA / "chroma"
CACHE_PATH = ROOT / "data" / "llm_cache.sqlite"
BENCH_DIR = ROOT / os.environ.get("RAG_BENCH_DIR", "benchmark")
RESULTS_DIR = ROOT / os.environ.get("RAG_RESULTS_DIR", "results")

EMBED_MODEL = os.environ.get("RAG_EMBED_MODEL", "text-embedding-3-small")
# Generator and judge are separate so the judge does not grade its own output.
CHAT_MODEL = os.environ.get("RAG_CHAT_MODEL", "gpt-4.1-mini")
JUDGE_MODEL = os.environ.get("RAG_JUDGE_MODEL", "gpt-4.1")

CHUNK_MIN_TOKENS = int(os.environ.get("RAG_CHUNK_MIN", "300"))
CHUNK_MAX_TOKENS = int(os.environ.get("RAG_CHUNK_MAX", "500"))
# Translate non-English queries to English before retrieval (the corpus is English).
TRANSLATE_QUERIES = os.environ.get("RAG_TRANSLATE", "") == "1"
# "tuned": the answer and routing prompts the reported results used, written
# while looking at the benchmark. "general": the same behaviour stated without
# examples taken from the benchmark's questions.
PROMPT_SET = os.environ.get("RAG_PROMPT_SET", "tuned")
# Put the chain of headings a passage falls under in front of it, for embedding
# and for reading (ingest.heading_chains). Layout parser only.
CONTEXT = os.environ.get("RAG_CONTEXT", "") == "1"
TOKENIZER = "cl100k_base"
# "unstructured" (the assignment's parser), "tables" (PyMuPDF with table rows kept whole),
# or "layout" (unstructured's Title and Table elements, with every table row's column
# header in its chunk and an outline of the titles for whole-section reading)
PARSER = os.environ.get("RAG_PARSER", "unstructured")
# What the corpus is; judges use it to know which company and period are implied.
# Model for question checks and the main passage judge (chosen on the dev blind set).
CHECK_MODEL = os.environ.get("RAG_CHECK_MODEL", "google/gemini-3.8-flash")
DOC_DESCRIPTION = os.environ.get(
    "RAG_DOC_DESCRIPTION", "NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024")

DEFAULT_K = 5
# The assignment's cutoff on cosine similarity. A cosine score means something
# different for each embedding model, so the number belongs to one model.
DEFAULT_THRESHOLD = float(os.environ.get("RAG_THRESHOLD", "0.5"))
THRESHOLD_EMBED_MODEL = "text-embedding-3-small"
MAX_WORKERS = int(os.environ.get("RAG_MAX_WORKERS", "8"))
