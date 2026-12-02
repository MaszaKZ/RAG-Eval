"""Checks of the system's parts that use no test questions and no grades.

Each part is compared with something it can be held to directly: the parse with
the PDF's own text layer, the chunks with the size they were asked for, the
outline with the chunks it must cover, retrieval with the document's headings.
A change to parsing, chunking or retrieval can be judged here before any
question is asked, and without the question set deciding the answer.

Run from the project root:
  python scripts/checks.py                 # the layout parser
  python scripts/checks.py tables layout   # several, side by side
  python scripts/checks.py --no-search ... # skip the one check that calls the embedding API
"""
import collections
import json
import os
import re
import sys

sys.path.insert(0, ".")


def pdf_table_rows(path):
    """Printed lines of the PDF that are plainly table rows: words, then only
    figures and symbols, with at least two figures. Returns (page, label, figures)."""
    import pymupdf
    digits = lambda w: re.sub(r"[^\d.]", "", w).strip(".")  # noqa: E731
    rows = []
    for pno, page in enumerate(pymupdf.open(path), 1):
        lines = collections.defaultdict(list)
        for x0, _, _, y1, word, *_ in page.get_text("words"):
            lines[round(y1 / 3)].append((x0, word))
        for key in sorted(lines):
            words = [w for _, w in sorted(lines[key])]
            k = next((n for n, w in enumerate(words) if re.search(r"\d", w)), len(words))
            label, cells = words[:k], words[k:]
            figures = [digits(w) for w in cells if digits(w)]
            if label and re.search(r"[A-Za-z]{3,}", label[-1]) and len(figures) >= 2 \
                    and not any(re.search(r"[A-Za-z]", w) for w in cells):
                rows.append((pno, " ".join(label), figures))
    return rows


def norm(s):
    return re.sub(r"\s+", " ", s.replace(",", "").replace("$", " ")).lower()


def check(parser, search=True):
    os.environ["RAG_PARSER"] = parser
    for mod in [m for m in sys.modules if m.startswith("rag_eval")]:
        del sys.modules[mod]  # config reads the parser when it is imported
    from rag_eval import config, ingest
    out = {}
    chunks = ingest.load_chunks()
    text = (config.DATA / f"document{ingest._sfx()}.txt").read_text(encoding="utf-8")

    # 1. Parse: is each table row's label still followed by its figures, in order?
    rows, whole = pdf_table_rows(config.PDF_PATH), norm(text)
    kept = sum(bool(re.search(re.escape(norm(label.split()[-1]))
                              + "".join(r"[^0-9a-z]{0,14}" + re.escape(f) for f in figs), whole))
               for _, label, figs in rows)
    out["table rows of the PDF kept whole"] = f"{kept}/{len(rows)}"

    # 2. Chunks: does every row of figures have a column header before it in its chunk?
    n_rows = with_header = 0
    for c in chunks:
        seen = False
        for line in ingest.strip_context(c.text).split("\n"):  # the context line is not a table row
            if line.startswith("[Columns:"):
                seen = True
            elif line.count(" | ") >= 2 and re.search(r"\d[\d,]{2,}", line):
                n_rows += 1
                with_header += seen
    out["figure rows with their column header in the chunk"] = f"{with_header}/{n_rows}" if n_rows else "no table rows"

    # 3. Chunks: the size that was asked for.
    sizes = [c.n_tokens for c in chunks]
    lo, hi = config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS
    out[f"chunks under {lo} / over {hi} tokens"] = \
        f"{sum(t < lo for t in sizes)} (smallest {min(sizes)}) / {sum(t > hi for t in sizes)} of {len(chunks)}"

    # 4. Sections: every chunk covered, none too long to be read whole.
    from rag_eval import sections as sec
    try:
        entries = json.loads(sec._path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        entries = None
    if entries:
        covered = {c for e in entries for c in e["chunks"]}
        longest = max(len(e["chunks"]) for e in entries)
        out["sections / chunks in none / longest"] = (
            f"{len(entries)} / {sum(c.id not in covered for c in chunks)} / {longest} chunks"
            + (f" (only {sec.MAX_SECTION_CHUNKS} are read)" if longest > sec.MAX_SECTION_CHUNKS else ""))

    # 5. Retrieval: searching for a heading's own words should bring back the text under it.
    if search and entries and "vector" not in entries[0]:
        from rag_eval import retrieve
        dense = retrieve.Dense()
        r = sec.Expanded(dense)
        named = [e for e in entries if len(e["title"]) >= 12]
        found = fixed = 0
        read = []
        for e in named:
            query = e["title"].split(" / ")[0]
            got = [c for c, _ in r.search(query, config.DEFAULT_K)]
            found += bool(set(got) & set(e["chunks"]))
            read.append(len(got))
            kept = retrieve.filter_by_threshold(dense.search(query, config.DEFAULT_K), config.DEFAULT_THRESHOLD)
            fixed += bool({c for c, _ in kept} & set(e["chunks"]))
        read.sort()
        out[f"headings whose own section is retrieved, top {config.DEFAULT_K}, fixed cutoff {config.DEFAULT_THRESHOLD}"] = \
            f"{fixed}/{len(named)}"
        out[f"the same, cutoff {r.ratio} of the best hit, sections read whole"] = f"{found}/{len(named)}"
        out["passages read per search: median / largest"] = f"{read[len(read) // 2]} / {read[-1]} of {len(chunks)}"
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")] or ["layout"]
    results = {p: check(p, search="--no-search" not in sys.argv) for p in args}
    keys = list(dict.fromkeys(k for r in results.values() for k in r))
    for k in keys:
        print(k)
        for p in args:
            print(f"    {p:22s} {results[p].get(k, '-')}")
