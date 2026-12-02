"""Table-cell probes: test questions the document writes itself.

A table pairs a way of asking (a row label and a column header) with an exact
answer (the cell). Every such cell is a probe: the question is built from the
label and the header, and both retrieval and the answer are checked by program
against the figure printed in the PDF. No question writer, checker or grader.

The table structure is read from the PDF's word positions, not from any
system's parse, so no system is favoured:
  - a row is a printed line of words followed only by figures (two or more);
  - rows with the same columns, close together on a page, form a table;
  - a column's header is the short text printed just above the table over
    that column (a phrase spanning several columns heads each of them).
A probe is kept only if its label and header pick out one value in the whole
document, so the question has one right answer.

These read like look-ups, not like a person's question. They measure whether
a figure can be found and read with the right row and column; nothing more.

  python -m rag_eval.probes build                 # benchmark_located/probe_items.jsonl
  python -m rag_eval.probes retrieve SPLIT RETRIEVER [K] [TAG]
"""
import collections
import json
import random
import re
import sys

from . import config

DIR = config.ROOT / "benchmark_located"
PER_TABLE = 4


def _digits(word):
    return re.sub(r"[^\d.]", "", word).strip(".")


def _lines(page):
    """Printed lines of a page: [(y, [(x0, x1, word), ...])], top to bottom."""
    by = collections.defaultdict(list)
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        by[round(y1 / 3)].append((x0, x1, word, y1))
    return [(max(w[3] for w in ws), sorted((a, b, t) for a, b, t, _ in ws)) for _, ws in sorted(by.items())]


AMOUNT = re.compile(r"\(?-?\$?\d[\d,]*(?:\.\d+)?%?\)?")


def _row(words):
    """(label, [(x0, x1, figure)]) if the line is a table row, else None: words,
    then only amounts and symbols, with at least two amounts. A date such as
    "Jul 28, 2024" is not a row ("28," is not an amount)."""
    k = next((n for n, w in enumerate(words) if re.search(r"\d", w[2])), len(words))
    label = [w for w in words[:k] if re.search(r"[A-Za-z0-9]", w[2])]
    cells = [w for w in words[k:] if re.search(r"[A-Za-z0-9]", w[2])]
    if not label or not re.search(r"[A-Za-z]{3,}", label[-1][2]) or len(cells) < 2 \
            or not all(AMOUNT.fullmatch(t) for _, _, t in cells):
        return None
    return " ".join(t for _, _, t in label), cells


def _phrases(words, gap=9):
    """Words of a line grouped into phrases by horizontal gaps: [(x0, x1, text)]."""
    out = []
    for a, b, t in words:
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], b, out[-1][2] + " " + t)
        else:
            out.append((a, b, t))
    return out


def tables(pdf_path=config.PDF_PATH):
    """Tables read from word positions: [{page, rows: [(label, [figures])], headers: [text per column]}]."""
    import pymupdf
    found = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            lines = _lines(page)
            rows = [(n, y, *_row(ws)) for n, (y, ws) in enumerate(lines) if _row(ws)]
            blocks = []
            for n, y, label, figs in rows:
                b = blocks[-1] if blocks else None
                same = b and len(b["ext"]) == len(figs) and y - b["y"] < 45 and \
                    all(abs(e[1] - f[1]) < 14 for e, f in zip(b["ext"], figs))  # right edges line up
                if not same:
                    b = {"first": n, "ext": [[f[0], f[1]] for f in figs], "rows": []}
                    blocks.append(b)
                b["y"] = y
                b["ext"] = [[min(e[0], f[0]), max(e[1], f[1])] for e, f in zip(b["ext"], figs)]
                b["rows"].append((label, [f[2] for f in figs]))
            for b in blocks:
                if len(b["rows"]) < 2:
                    continue
                # Read the header upwards from the table. A phrase over one column
                # heads it and widens what counts as that column; a phrase over
                # several heads each of them.
                ext = [[a - 12, z + 12] for a, z in b["ext"]]
                heads = [[] for _ in ext]
                top = lines[b["first"]][0]
                for n in range(b["first"] - 1, max(-1, b["first"] - 7), -1):
                    y, ws = lines[n]
                    if top - y > 70 or len(ws) > 14 or _row(ws):
                        break
                    for a, z, text in _phrases(ws):
                        if text.startswith("(") or not re.search(r"[A-Za-z]|\b(19|20)\d\d\b", text):
                            continue
                        over = [k for k, (lo, hi) in enumerate(ext) if a < hi and z > lo]
                        for k in over:
                            heads[k].insert(0, text)
                        if len(over) == 1:
                            ext[over[0]] = [min(ext[over[0]][0], a), max(ext[over[0]][1], z)]
                names = [" ".join(dict.fromkeys(h)) for h in heads]
                # Usable only if every column has a header and no two columns share one.
                if all(names) and len(set(names)) == len(names):
                    found.append({"page": page.number + 1, "rows": b["rows"], "headers": names})
    return found


def build(seed=11):
    """Probes whose label and header name one value in the document, a few per table, split by table."""
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    found = tables()
    values = collections.defaultdict(set)
    for t in found:
        for label, figs in t["rows"]:
            for header, fig in zip(t["headers"], figs):
                values[norm(label), norm(header)].add(_digits(fig))
    rng = random.Random(seed)
    order = list(range(len(found)))
    rng.shuffle(order)
    items = []
    for rank, ti in enumerate(order):
        t = found[ti]
        cells = [(label, header, fig) for label, figs in t["rows"] for header, fig in zip(t["headers"], figs)
                 if len(values[norm(label), norm(header)]) == 1 and len(label) >= 6 and len(_digits(fig)) >= 2]
        for label, header, fig in rng.sample(cells, min(PER_TABLE, len(cells))):
            n = len(items) + 1
            value = fig.strip("$")
            items.append({
                "id": f"c{n:03d}", "source": "cell", "capability": "cell", "expected": "answer",
                "question": f'What figure does the document report for "{label}" under "{header}"?',
                "nuggets": [f"{label} ({header}): {value}"], "required": [True], "answer": value,
                "anchors": [label if len(label.split()) <= 8 else " ".join(label.split()[-8:]), _digits(fig)],
                "evidence_chunks": [], "wording": "original", "stratum": "body", "page": t["page"],
                "table": ti, "split": "dev" if rank % 2 == 0 else "test", "probe": False, "wide": False,
                "verified": True})
    with open(DIR / "probe_items.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"tables with a header for every column: {len(found)} on {len({t['page'] for t in found})} pages; "
          f"cells: {sum(len(r[1]) for t in found for r in t['rows'])}; probes: {len(items)} "
          f"(dev {sum(i['split'] == 'dev' for i in items)}, test {sum(i['split'] == 'test' for i in items)})")
    return items


def load(split=None):
    items = [json.loads(line) for line in open(DIR / "probe_items.jsonl", encoding="utf-8")]
    return [it for it in items if split is None or it["split"] == split]


def retrieve(split, retriever, k=config.DEFAULT_K, tag=""):
    """Retrieval only: are the row label and the figure in what the system read?"""
    from . import located
    from .bench import _parallel
    from .ingest import load_chunks
    from .retrieve import build as build_retriever, filter_by_threshold
    by_id = {c.id: c for c in load_chunks()}
    ret = build_retriever(retriever)

    def one(it):
        hits = ret.search(it["question"], k)
        if ret.name == "dense":
            hits = filter_by_threshold(hits, config.DEFAULT_THRESHOLD)
        text = "\n".join(located._body(by_id[c].text) for c, _ in hits)
        return {"id": it["id"], "found": located.anchors_found(it, text), "passages": len(hits)}

    items = load(split)
    if not items:
        print(f"{tag or retriever:12s} cell probes, {split}: none (every usable table was used in dev and test)")
        return []
    rows = _parallel(one, items)
    out = config.ROOT / "results_located"
    out.mkdir(exist_ok=True)
    with open(out / f"probes_{split}{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{tag or retriever:12s} cell probes, {split}: label and figure retrieved "
          f"{sum(r['found'] for r in rows)}/{len(rows)}, median passages "
          f"{sorted(r['passages'] for r in rows)[len(rows) // 2]}")
    return rows


if __name__ == "__main__":
    cmd, args = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if cmd == "build":
        build()
    elif cmd == "retrieve":
        retrieve(args[0], args[1], int(args[2]) if len(args) > 2 else config.DEFAULT_K,
                 args[3] if len(args) > 3 else "")
    else:
        print(__doc__)
