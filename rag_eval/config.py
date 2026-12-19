"""Paths and model settings. Override models with environment variables."""
import os
from pathlib import Path

# Where data and results live: RAG_HOME if set; the repository when run from a
# checkout; otherwise (installed as a package) the current directory.
_repo = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ["RAG_HOME"]).resolve() if os.environ.get("RAG_HOME") else \
    _repo if (_repo / "data").exists() else Path.cwd()
# RAG_PDF and RAG_DATA_DIR point the whole pipeline at another document, with its
# parse, chunks and index kept apart from the assignment's (scripts/checks.py).
DATA = ROOT / os.environ.get("RAG_DATA_DIR", "data")
PDF_PATH = Path(os.environ["RAG_PDF"]) if os.environ.get("RAG_PDF") else DATA / "source.pdf"
CHROMA_DIR = DATA / "chroma"
CACHE_PATH = ROOT / "data" / "llm_cache.sqlite"
BENCH_DIR = ROOT / os.environ.get("RAG_BENCH_DIR", "benchmarks/earlier/v1")
RESULTS_DIR = ROOT / os.environ.get("RAG_RESULTS_DIR", "results/earlier/v1")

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
# Search units inside a passage (see ingest.chunk_layout): "paragraph", "part" (cut at
# headings only) or "" for none. The passages themselves are the same in every case.
UNITS = os.environ.get("RAG_UNITS", "")
# Index, beside each passage, questions a reader might ask that the passage answers
# (see ingest.index_questions). A passage is then also found through its questions.
QUESTIONS = os.environ.get("RAG_QUESTIONS", "") == "1"
# What is searched with: "" the question as asked, "hyde" the question together with a made-up
# passage that would answer it, "rewrite" the question reworded in the document's terms
# (retrieve.query_vector). Each of the last two adds a small model call to every question.
QUERY_FORM = os.environ.get("RAG_QUERY_FORM", "")
if QUERY_FORM not in ("", "hyde", "rewrite"):
    raise ValueError(f"RAG_QUERY_FORM is {QUERY_FORM!r}; use hyde, rewrite or nothing")
QUESTIONS_PER_PASSAGE = int(os.environ.get("RAG_QUESTIONS_N", "5"))
TOKENIZER = "cl100k_base"
# "unstructured" (the assignment's parser), "tables" (PyMuPDF with table rows kept whole),
# or "layout" (unstructured's Title and Table elements, with every table row's column
# header in its chunk and an outline of the titles for whole-section reading)
PARSER = os.environ.get("RAG_PARSER", "unstructured")
# What the corpus is; judges use it to know which company and period are implied.
# Model for question checks and the main passage judge (chosen on the dev blind set).
CHECK_MODEL = os.environ.get("RAG_CHECK_MODEL", "google/gemini-3.8-flash")
# Model that picks, among the passages most similar to a question, those that
# answer it (sections.Picked). A small, cheap model: it reads 20 passages a question.
# Until 2026-12-10 this was the checking model (google/gemini-3.8-flash); results recorded
# before then are reproduced by setting RAG_PICK_MODEL to it. The change is measured in
# RESULTS section 33: the same retrieval within noise at a sixth of the charge.
PICK_MODEL = os.environ.get("RAG_PICK_MODEL", "anthropic/claude-haiku-5.5")
# How many of the most similar passages the picking step is shown.
PICK_DEPTH = int(os.environ.get("RAG_PICK_DEPTH", "20"))
# What the document is, in a few words: it heads every passage's context line and
# is named in the prompts. The index is built with it, so the build writes it
# beside the index and later commands on the same data directory read it back;
# asking a question must not need the description to be given again.
DESCRIPTION_PATH = DATA / "description.txt"
DOC_DESCRIPTION = os.environ.get("RAG_DOC_DESCRIPTION") or (
    DESCRIPTION_PATH.read_text(encoding="utf-8").strip() if DESCRIPTION_PATH.exists()
    else f'the document "{PDF_PATH.stem}"' if os.environ.get("RAG_PDF")
    else "NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024")

DEFAULT_K = 5
# The assignment's cutoff on cosine similarity. A cosine score means something
# different for each embedding model, so the number belongs to one model.
DEFAULT_THRESHOLD = float(os.environ.get("RAG_THRESHOLD", "0.5"))
THRESHOLD_EMBED_MODEL = "text-embedding-3-small"
MAX_WORKERS = int(os.environ.get("RAG_MAX_WORKERS", "8"))
