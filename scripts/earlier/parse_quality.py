"""Local parse-quality check for the PDF parsers (no API calls).

    .venv/Scripts/python.exe scripts/earlier/parse_quality.py

Compares the paragraphs each parser produces for data/source.pdf:
  fast      unstructured strategy="fast" (the assignment baseline)
  hires     unstructured hi_res + Tesseract table cells (data/hires_elements.json)
  tables    PyMuPDF find_tables
  unstructured_tables   unstructured hi_res, table cells from the text layer

'hires' and 'unstructured_tables' are read from their caches in data/; a
missing cache is parsed first (needs RAG_POPPLER_BIN and RAG_TESSERACT_DIR).
"""
import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from rag_eval import config, ingest  # noqa: E402

# (row label the row must start with, value that must be one of its cells)
FACTS = [("Revenue", "30,040"), ("Net income", "16,599"), ("Total assets", "85,227"),
         ("Inventories", "6,675"), ("Net cash provided by operating activities", "29,833"),
         ("Basic", "0.68")]
CLEAN = re.compile(r"\(?-?\$?\d[\d,]*(?:\.\d+)?\)?%?")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def cells_of(text):
    return [c.strip() for c in text.split(" | ")]


def measure(paras):
    texts = [p.text for p in paras]
    doc = "\n".join(texts)
    out = {}
    # 1. key figures on a row that starts with the right label
    hits = []
    for label, value in FACTS:
        ok = any(t.lower().startswith(label.lower()) and value in cells_of(t)[1:] for t in texts)
        hits.append(ok)
    out["facts with row label"] = f"{sum(hits)}/{len(FACTS)}"
    out["facts present anywhere"] = f"{sum(v in doc for _, v in FACTS)}/{len(FACTS)}"
    out["missing"] = ", ".join(v for (_, v), ok in zip(FACTS, hits) if not ok) or "-"
    # 2. income statement: both period headers just above the revenue row
    rev = next((i for i, t in enumerate(texts) if "30,040" in t and "13,507" in t), None)
    near = " ".join(texts[max(0, rev - 5):rev + 1]) if rev is not None else ""
    out["3M + 6M headers at income stmt"] = ("yes" if "Three Months Ended" in near
                                             and "Six Months Ended" in near else "no")
    # 3. table rows and malformed numeric cells
    rows = [cells_of(t) for t in texts if " | " in t and not t.startswith("[Columns:")]
    rows = [r for r in rows if any(CLEAN.fullmatch(c) for c in r[1:])]
    numeric = garbage = merged = 0
    examples = []
    for r in rows:
        for c in r[1:]:
            # a numeric cell: has a digit and is not a text or date cell (at most 2 letters)
            if not re.search(r"\d", c) or len(re.findall(r"[A-Za-z]", c)) > 2:
                continue
            numeric += 1
            if CLEAN.fullmatch(c):
                continue
            if all(CLEAN.fullmatch(w) for w in c.split()):
                merged += 1  # two clean numbers in one cell: columns ran together
            else:
                garbage += 1
                if len(examples) < 6:
                    examples.append(c)
    out["table rows"] = len(rows)
    out["numeric cells"] = numeric
    out["garbage cells"] = f"{garbage} ({garbage / max(numeric, 1):.1%})"
    out["merged-number cells"] = f"{merged} ({merged / max(numeric, 1):.1%})"
    out["garbage examples"] = "  ".join(examples) or "-"
    return out, doc


def text_layer_numbers(pdf_path):
    """Every number of 3+ characters in the PDF text layer (PyMuPDF words)."""
    import pymupdf
    nums = collections.Counter()
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            for w in page.get_text("words"):
                for n in NUM.findall(w[4]):
                    if len(n) >= 3:
                        nums[n] += 1
    return nums


def main():
    truth = text_layer_numbers(config.PDF_PATH)
    parsers = {"fast": ingest.load_paragraphs, "hires": ingest.load_paragraphs_hires,
               "tables": ingest.load_paragraphs_tables,
               "unstructured_tables": ingest.load_paragraphs_unstructured_tables}
    results = {}
    for name, fn in parsers.items():
        res, doc = measure(fn())
        got = collections.Counter(n for n in NUM.findall(doc) if len(n) >= 3)
        kept = sum(min(c, got[n]) for n, c in truth.items())
        res["text-layer numbers kept"] = f"{kept}/{sum(truth.values())} ({kept / sum(truth.values()):.1%})"
        results[name] = res
    keys = list(next(iter(results.values())))
    print("| measure | " + " | ".join(results) + " |")
    print("|---|" + "---|" * len(results))
    for k in keys:
        print(f"| {k} | " + " | ".join(str(results[n][k]) for n in results) + " |")


if __name__ == "__main__":
    main()
