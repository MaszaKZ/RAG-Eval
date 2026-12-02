"""Checks that need no questions. See rag_eval/checks.py; `rag-eval check` runs the current system."""
import sys

sys.path.insert(0, ".")

from rag_eval.checks import main  # noqa: E402

main()
