"""PDF -> paragraphs -> 300-500 token chunks -> embeddings -> Chroma.

Each chunk keeps its character span [start, end) in the document text. The
benchmark labels evidence by span too, so a label stays valid when the chunk
size changes.
"""
import json
import os
import re
from dataclasses import asdict, dataclass

import tiktoken

from . import config


@dataclass
class Paragraph:
    text: str
    page: int
    start: int = 0
    end: int = 0
    # Set by the "layout" parser only:
    table: int = -1        # which table this row or column header belongs to
    header: bool = False   # the table's column header line
    heading: float = 0.0   # unstructured classified the element as a Title: its type size in points


@dataclass
class Chunk:
    id: str
    text: str
    n_tokens: int
    start: int
    end: int
    page_start: int
    page_end: int


def _norm(text):
    return " ".join(text.split())


def load_paragraphs(pdf_path=config.PDF_PATH):
    """One paragraph per unstructured element; PyMuPDF text blocks as fallback."""
    paras = []
    os.environ.setdefault("UNSTRUCTURED_DISABLE_NOTICE", "1")
    try:
        from unstructured.partition.pdf import partition_pdf
        for el in partition_pdf(filename=str(pdf_path), strategy="fast", languages=["eng"]):
            text = _norm(str(el))
            if text:
                paras.append(Paragraph(text, el.metadata.page_number or 0))
    except ImportError:
        import pymupdf
        with pymupdf.open(pdf_path) as doc:
            for page in doc:
                for block in page.get_text("blocks"):
                    text = _norm(block[4])
                    if text:
                        paras.append(Paragraph(text, page.number + 1))
    return paras


def _html_rows(html):
    """Rows of cell texts from unstructured's text_as_html table output."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows, self.row, self.cell = [], None, None

        def handle_starttag(self, tag, attrs):
            if tag == "tr":
                self.row = []
            elif tag in ("td", "th"):
                self.cell = []

        def handle_endtag(self, tag):
            if tag in ("td", "th") and self.cell is not None and self.row is not None:
                self.row.append(_norm("".join(self.cell)))
                self.cell = None
            elif tag == "tr" and self.row is not None:
                self.rows.append(self.row)
                self.row = None

        def handle_data(self, data):
            if self.cell is not None:
                self.cell.append(data)

    p = P()
    p.feed(html)
    return p.rows


def load_paragraphs_hires(pdf_path=config.PDF_PATH):
    """unstructured 'hi_res' with table structure (the assignment's library):
    a layout model finds text blocks and tables, a table model splits tables
    into cells, and OCR reads the cells. Tables become the same row format as
    the PyMuPDF parser. Needs Poppler and Tesseract; paths come from
    RAG_POPPLER_BIN and RAG_TESSERACT_DIR. The parse is cached."""
    cache = config.DATA / "hires_elements.json"
    if not cache.exists():
        os.environ.setdefault("UNSTRUCTURED_DISABLE_NOTICE", "1")
        extra = [os.environ.get("RAG_POPPLER_BIN", ""), os.environ.get("RAG_TESSERACT_DIR", "")]
        os.environ["PATH"] = os.pathsep.join([p for p in extra if p] + [os.environ.get("PATH", "")])
        from unstructured.partition.pdf import partition_pdf
        els = partition_pdf(filename=str(pdf_path), strategy="hi_res", infer_table_structure=True,
                            languages=["eng"])
        cache.write_text(json.dumps([{"category": e.category, "text": str(e),
                                      "page": e.metadata.page_number or 0,
                                      "html": getattr(e.metadata, "text_as_html", None)}
                                     for e in els], ensure_ascii=False), encoding="utf-8")
    paras = []
    for e in json.loads(cache.read_text(encoding="utf-8")):
        if e["category"] == "Table" and e.get("html"):
            rows = [[c for c in r if c and c not in ("$", "%")] for r in _html_rows(e["html"])]
            rows = [r for r in rows if r]
            header_lines = []
            while rows and _header_like(rows[0]):
                header_lines.append(" ".join(rows.pop(0)))
            header = f"[Columns: {' / '.join(header_lines)}]" if header_lines else ""
            for n, cells in enumerate(rows):
                if header and n % 10 == 0:
                    paras.append(Paragraph(header, e["page"]))
                paras.append(Paragraph(" | ".join(cells), e["page"]))
        else:
            text = _norm(e["text"])
            if text:
                paras.append(Paragraph(text, e["page"]))
    return paras


_AMOUNT = re.compile(r"\(?-?\$?\d[\d,]*(?:\.\d+)?\)?%?|—|-")


def _text_layer_tokens(extracted_regions, box):
    """Table tokens for the table-structure model, taken from the text lines
    unstructured already extracted with pdfminer instead of from OCR. Boxes are
    relative to the table crop, as the model expects."""
    tokens = []
    if extracted_regions is None:
        return tokens
    for (x1, y1, x2, y2), text in zip(extracted_regions.element_coords, extracted_regions.texts):
        text = _norm(str(text or ""))
        if text and box[0] <= (x1 + x2) / 2 <= box[2] and box[1] <= (y1 + y2) / 2 <= box[3]:
            tokens.append({"bbox": [float(x1 - box[0]), float(y1 - box[1]),
                                    float(x2 - box[0]), float(y2 - box[1])],
                           "text": text, "span_num": len(tokens), "line_num": 0, "block_num": 0})
    return tokens


def _table_lines(cells, tokens):
    """Rows of cell texts, top to bottom, from the table model's cells. Tokens
    the model put in no cell (spanning headers, rows it missed) are not thrown
    away: one that sits on a recognised row joins it, the rest form rows of
    their own by vertical position. Returns (rows, number of such tokens)."""
    rows, placed = {}, set()
    for c in cells:
        spans = c.get("spans") or []
        placed.update(s["span_num"] for s in spans)
        text = _norm(c.get("cell text") or "")
        if text:
            row = rows.setdefault(min(c["row_nums"]), {"y0": 1e9, "y1": -1e9, "cells": []})
            row["y0"] = min([row["y0"]] + [s["bbox"][1] for s in spans])
            row["y1"] = max([row["y1"]] + [s["bbox"][3] for s in spans])
            row["cells"].append((min([s["bbox"][0] for s in spans] or [c["bbox"][0]]), text))
    rows = sorted(rows.values(), key=lambda r: r["y0"])
    recovered = 0
    for t in sorted((t for t in tokens if t["span_num"] not in placed), key=lambda t: t["bbox"][1]):
        x0, y0, x1, y1 = t["bbox"]
        mid = (y0 + y1) / 2
        home = next((r for r in rows if r["y0"] <= mid <= r["y1"]), None)
        if home is None:
            home = {"y0": y0, "y1": y1, "cells": []}
            rows.append(home)
        home["cells"].append((x0, _norm(t["text"])))
        recovered += 1
    rows.sort(key=lambda r: r["y0"])
    return [[text for _, text in sorted(r["cells"])] for r in rows], recovered


def _unstructured_tables_parse(pdf_path):
    """unstructured 'hi_res', with one step replaced: the tokens handed to
    unstructured's table-structure model come from the PDF text layer, not
    from Tesseract. unstructured still finds the tables (layout model), splits
    them into rows and columns (table transformer) and extracts the text layer
    (pdfminer); it already passes that text layer to
    supplement_element_with_table_extraction as `extracted_regions`, but the
    installed version ignores it and always runs OCR on the table image.
    Returns element dicts; a table also carries its rows and page box."""
    os.environ.setdefault("UNSTRUCTURED_DISABLE_NOTICE", "1")
    extra = [os.environ.get("RAG_POPPLER_BIN", ""), os.environ.get("RAG_TESSERACT_DIR", "")]
    os.environ["PATH"] = os.pathsep.join([p for p in extra if p] + [os.environ.get("PATH", "")])
    import numpy as np
    from unstructured.documents.elements import ElementType
    from unstructured.partition.pdf import partition_pdf
    from unstructured.partition.pdf_image import ocr as u_ocr
    from unstructured.partition.utils.config import env_config

    records, page_no = [], [0]

    def fill_tables(elements, image, tables_agent, ocr_agent, extracted_regions=None):
        from unstructured_inference.models.tables import cells_to_html
        page_no[0] += 1  # called once per page, in page order
        table_id = {v: k for k, v in elements.element_class_id_map.items()}.get(ElementType.TABLE)
        if table_id is None:
            return elements
        pad = env_config.TABLE_IMAGE_CROP_PAD
        for i in np.where(elements.element_class_ids == table_id)[0]:
            x1, y1, x2, y2 = (float(v) for v in elements.element_coords[i])
            box = (x1 - pad, y1 - pad, x2 + pad, y2 + pad)
            crop = image.crop(box)
            tokens, source = _text_layer_tokens(extracted_regions, box), "text_layer"
            if not tokens:  # a table with no text layer (a picture): OCR as before
                tokens = u_ocr.get_table_tokens(table_element_image=crop, ocr_agent=ocr_agent)
                source = "ocr"
                for t in tokens:
                    t["bbox"] = [float(v) for v in t["bbox"]]
            cells = tables_agent.predict(crop, ocr_tokens=tokens, result_format="cells") or []
            elements.text_as_html[i] = cells_to_html(cells) if cells else ""
            rows, recovered = _table_lines(cells, tokens)
            records.append({"page": page_no[0], "bbox": [x1, y1, x2, y2], "source": source,
                            "rows": rows, "recovered_tokens": recovered, "tokens": len(tokens)})
        return elements

    original = u_ocr.supplement_element_with_table_extraction
    u_ocr.supplement_element_with_table_extraction = fill_tables
    try:
        els = partition_pdf(filename=str(pdf_path), strategy="hi_res", infer_table_structure=True,
                            languages=["eng"])
    finally:
        u_ocr.supplement_element_with_table_extraction = original

    out = []
    for e in els:
        pts = getattr(getattr(e.metadata, "coordinates", None), "points", None)
        bbox = ([float(min(p[0] for p in pts)), float(min(p[1] for p in pts)),
                 float(max(p[0] for p in pts)), float(max(p[1] for p in pts))] if pts else None)
        d = {"category": e.category, "text": str(e), "page": e.metadata.page_number or 0,
             "html": getattr(e.metadata, "text_as_html", None), "bbox": bbox}
        if e.category == "Table" and bbox:
            near = [r for r in records if r["page"] == d["page"]
                    and sum(abs(a - b) for a, b in zip(r["bbox"], bbox)) < 8]
            if near:
                d.update({k: near[0][k] for k in ("rows", "source", "recovered_tokens", "tokens")})
        out.append(d)
    # The text lines inside a table box are now in the table's rows; unstructured
    # also leaves many of them behind as loose one-number elements. Drop those.
    boxes = [(d["page"], d["bbox"]) for d in out if d.get("rows") is not None]

    def loose(d):
        if d["category"] == "Table" or not d["bbox"]:
            return False
        cx, cy = (d["bbox"][0] + d["bbox"][2]) / 2, (d["bbox"][1] + d["bbox"][3]) / 2
        return any(p == d["page"] and b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for p, b in boxes)

    return [d for d in out if not loose(d)]


def _clean_cell(cell):
    """Drop currency signs that pdfminer glued to a number ("30,040 $") and
    attach a separate percent sign ("56.1 %" -> "56.1%")."""
    words = []
    for w in cell.split():
        if w == "%" and words:
            words[-1] += "%"
        elif w not in ("$", "%"):
            words.append(w)
    return " ".join(words)


def _table_paragraphs(rows, page, table=-1):
    """Table rows -> the same paragraphs as the other table parsers: a
    "[Columns: ...]" line, then "label | v1 | v2" rows.

    With `table` given (the "layout" parser), the column header is every row
    of two or more cells above the first row that holds an amount, whatever
    its words are; it is written once and marked, and chunk_layout puts it in
    front of the table's rows in each chunk. A table with no amounts has no
    header."""
    rows = [[c for c in (_clean_cell(c) for c in r) if c] for r in rows]
    rows = [r for r in rows if r]
    if table >= 0:
        first = next((n for n, r in enumerate(rows) if any(_AMOUNT.fullmatch(c) for c in r)), None)
        top = rows[:first] if first else []
        lines = [" ".join(r) for r in top if len(r) > 1]
        paras = [Paragraph(f"[Columns: {' / '.join(lines)}]", page, table=table, header=True)] if lines else []
        body = [r for r in top if len(r) == 1] + rows[len(top):]
        return paras + [Paragraph(" | ".join(r), page, table=table) for r in body]
    first_amounts = next((n for n, r in enumerate(rows) if any(_AMOUNT.fullmatch(c) for c in r)),
                         len(rows))
    header_lines, body = [], []
    for r in rows[:first_amounts]:  # rows above the first amounts: column headers or labels
        if not _header_like(r):
            body.append(r)
            continue
        if len(r) > 1 and not _PERIOD_WORDS.search(r[0]):
            body.append([r[0]])  # a row label the table model put in the header row
            r = r[1:]
        header_lines.append(" ".join(r))
    rows = rows[first_amounts:]
    if body and rows and _AMOUNT.fullmatch(rows[0][0]):
        rows[0] = body.pop() + rows[0]  # ...it labels the first row of amounts
    rows = body + rows
    header = f"[Columns: {' / '.join(header_lines)}]" if header_lines else ""
    paras = []
    for n, cells in enumerate(rows):
        if header and n % 10 == 0:
            paras.append(Paragraph(header, page))
        paras.append(Paragraph(" | ".join(cells), page))
    return paras


def _unstructured_tables_elements(pdf_path=config.PDF_PATH, cache=None):
    if cache is None and str(pdf_path) == str(config.PDF_PATH):
        cache = config.DATA / "unstructured_tables_elements.json"
    if cache is None:
        return _unstructured_tables_parse(pdf_path)
    if not cache.exists():
        cache.write_text(json.dumps(_unstructured_tables_parse(pdf_path), ensure_ascii=False),
                         encoding="utf-8")
    return json.loads(cache.read_text(encoding="utf-8"))


def load_paragraphs_unstructured_tables(pdf_path=config.PDF_PATH, cache=None):
    """RAG_PARSER=unstructured_tables: unstructured 'hi_res' tables with the
    cell text read from the PDF text layer (see _unstructured_tables_parse), so
    digits are exact. Needs Poppler and Tesseract like 'hires' (Tesseract still
    reads the page outside tables, where it only fills blocks that have no text
    layer). The parse of the assignment PDF is cached."""
    paras = []
    for e in _unstructured_tables_elements(pdf_path, cache):
        if e["category"] == "Table" and (e.get("rows") is not None or e.get("html")):
            rows = e["rows"] if e.get("rows") is not None else _html_rows(e["html"])
            paras.extend(_table_paragraphs(rows, e["page"]))
        else:
            text = _norm(e["text"])
            if text:
                paras.append(Paragraph(text, e["page"]))
    return paras


def load_paragraphs_layout(pdf_path=config.PDF_PATH, cache=None):
    """RAG_PARSER=layout: the same unstructured parse, relying on the element
    types unstructured assigns instead of rules written for one document:
    Title elements are the headings, Table elements are the tables (each row
    records its table), Header and Footer elements are left out."""
    paras, n_tables = [], 0
    elements = _unstructured_tables_elements(pdf_path, cache)
    # The largest type any running text is set in. unstructured sometimes leaves a
    # title unclassified; a short unclassified element set larger than all running
    # text is a heading too.
    running = max((_type_size(pdf_path, e["page"], _norm(e["text"])) for e in elements
                   if e["category"] == "NarrativeText"), default=0.0)
    for e in elements:
        if e["category"] in ("Header", "Footer", "PageBreak"):
            continue
        if e["category"] == "Table" and (e.get("rows") is not None or e.get("html")):
            n_tables += 1
            rows = e["rows"] if e.get("rows") is not None else _html_rows(e["html"])
            paras.extend(_table_paragraphs(rows, e["page"], table=n_tables))
        else:
            text = _norm(e["text"])
            if text:
                size = 0.0
                if e["category"] == "Title":
                    size = _type_size(pdf_path, e["page"], text)
                elif e["category"] == "UncategorizedText" and len(text) <= 140 and re.search(r"[A-Za-z]{3}", text):
                    size = _type_size(pdf_path, e["page"], text)
                    size = size if size > running else 0.0
                paras.append(Paragraph(text, e["page"], heading=size))
    return paras


_LINES = {}


def _type_size(pdf_path, page, text):
    """Type size of an element, read from the PDF lines that make it up (a
    line that starts it, or one of five or more characters inside it). A heading
    that cannot be matched gets the smallest size, so it still counts as a
    heading but ranks below the others."""
    import pymupdf
    key = str(pdf_path)
    if key not in _LINES:
        _LINES[key] = {}
        with pymupdf.open(pdf_path) as doc:
            for p in doc:
                lines = []
                for block in p.get_text("dict")["blocks"]:
                    for line in block.get("lines", []):
                        spans = [s for s in line["spans"] if s["text"].strip()]
                        if spans:
                            lines.append((_squash("".join(s["text"] for s in spans)),
                                          max(s["size"] for s in spans)))
                _LINES[key][p.number + 1] = lines
    want = _squash(text)
    sizes = [size for line, size in _LINES[key].get(page, [])
             if (len(line) >= 3 and (want.startswith(line) or line.startswith(want)))
             or (len(line) >= 5 and line in want)]
    return round(max(sizes), 1) if sizes else 0.1


def _squash(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def heading_chains(paras):
    """For each position in the document, the headings it falls under, from the
    broadest down: [(start, [titles])], one entry per heading, in order.

    unstructured says which elements are headings but not how they nest. Type
    size does: a heading set in larger type than the one before it closes that
    one, and a smaller one sits inside it. Headings of the same size are
    siblings. A heading repeated on three or more pages is a running header and
    is ignored, as in the outline."""
    pages = {}
    for p in paras:
        if p.heading:
            pages.setdefault(p.text, set()).add(p.page)
    stack, out = [], []
    for p in paras:
        if not p.heading or len(pages[p.text]) >= 3:
            continue
        while stack and stack[-1][0] <= p.heading:
            stack.pop()
        stack.append((p.heading, p.text))
        out.append((p.start, [t for _, t in stack]))
    return out


def load_paragraphs_tables(pdf_path=config.PDF_PATH):
    """Table-aware parse with PyMuPDF. Text blocks outside tables become
    paragraphs as usual; each table row becomes one paragraph that keeps its
    row label with its numbers ("Shares repurchased | (162) | (15,063)").
    Column headers usually sit just above the table as ordinary text, so they
    stay next to the rows in reading order."""
    import pymupdf
    paras = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            tables = page.find_tables().tables
            boxes = [pymupdf.Rect(t.bbox) for t in tables]
            items = []
            for x0, y0, x1, y1, text, *_ in page.get_text("blocks"):
                centre = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
                if any(centre in b for b in boxes):
                    continue
                text = _norm(text)
                if text:
                    items.append((y0, x0, text))
            words = page.get_text("words")
            for t, box in zip(tables, boxes):
                header_lines = [h for h in [_table_header(words, box)] if h]
                rows = [[_norm(c) for c in row if c and _norm(c) not in ("", "$", "%")]
                        for row in t.extract()]
                rows = [r for r in rows if r]
                # Leading rows that only carry period words or dates are column
                # headers the table finder took for data; fold them into the header.
                while rows and _header_like(rows[0]):
                    header_lines.append(" ".join(rows.pop(0)))
                header = ""
                if header_lines:
                    parts = [h[len("[Columns: "):-1] if h.startswith("[Columns: ") else h
                             for h in header_lines]
                    header = f"[Columns: {' / '.join(parts)}]"
                for n, cells in enumerate(rows):
                    # Repeat the column header every 10 rows so a chunk that holds
                    # any rows of the table also says which period each column is.
                    if header and n % 10 == 0:
                        items.append((box.y0 + n * 1e-3 - 1e-4, box.x0, header))
                    items.append((box.y0 + n * 1e-3, box.x0, " | ".join(cells)))
            for _, _, text in sorted(items):
                paras.append(Paragraph(text, page.number + 1))
    return paras


_PERIOD_WORDS = re.compile(r"Months|Ended|Weeks|Year|Quarter|Change|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|"
                           r"Aug|Sep|Oct|Nov|Dec)\b|\b20\d\d\b|In millions|In billions|thousands")


def _header_like(cells):
    """A table row that names columns: period words or dates, and no amounts."""
    text = " ".join(cells)
    amounts = re.findall(r"\d[\d,]*(?:\.\d+)?", re.sub(r"\b(19|20)\d\d\b|\b\d{1,2},", "", text))
    return bool(_PERIOD_WORDS.search(text)) and not amounts


def _table_header(words, box, above=45):
    """Column header lines that sit just above a table (periods, dates, units)."""
    lines = {}
    for x0, y0, x1, y1, w, *_ in words:
        if box.y0 - above <= y0 < box.y0 + 1 and x1 >= box.x0 - 5 and x0 <= box.x1 + 5:
            lines.setdefault(round(y0), []).append((x0, w))
    out = []
    for y in sorted(lines):
        text = " ".join(w for _, w in sorted(lines[y]))
        if _PERIOD_WORDS.search(text):
            out.append(text)
    return f"[Columns: {' / '.join(out)}]" if out else ""


def build_document(paras):
    """Join paragraphs with single newlines and record each one's span.

    Paragraphs contain no runs of whitespace, so replacing the newlines with
    spaces gives a normalized text with identical offsets (see find_span).
    """
    pos = 0
    for p in paras:
        p.start, p.end = pos, pos + len(p.text)
        pos = p.end + 1
    return "\n".join(p.text for p in paras)


def chunk_paragraphs(paras, doc, enc, min_tokens=config.CHUNK_MIN_TOKENS,
                     max_tokens=config.CHUNK_MAX_TOKENS):
    pieces = []  # (start, end, page, n_tokens), each at most max_tokens
    for p in paras:
        toks = enc.encode(p.text)
        if len(toks) <= max_tokens:
            pieces.append((p.start, p.end, p.page, len(toks)))
            continue
        # Split an oversized paragraph into token windows, mapped back to chars.
        offset = p.start
        for s in range(0, len(toks), max_tokens):
            part = enc.decode(toks[s:s + max_tokens])
            end = p.end if s + max_tokens >= len(toks) else min(offset + len(part), p.end)
            pieces.append((offset, end, p.page, len(toks[s:s + max_tokens])))
            offset = end

    chunks, group = [], []

    def kind(piece):
        text = doc[piece[0]:piece[1]]
        return "header" if text.startswith("[Columns:") else "row" if " | " in text else "text"

    def keep_back(g):
        """How many trailing pieces to carry into the next chunk: a table
        header (and its unit line) must stay with the rows it labels."""
        kinds = [kind(x) for x in g]
        if "header" not in kinds:
            return 0
        h = len(kinds) - 1 - kinds[::-1].index("header")
        if h == 0 or "row" in kinds[h + 1:]:
            return 0
        return len(g) - h

    def flush(carry=0):
        if not group:
            return []
        body = group[:len(group) - carry]
        rest = group[len(group) - carry:]
        start, end = body[0][0], body[-1][1]
        text = doc[start:end]
        chunks.append(Chunk(f"c{len(chunks):04d}", text, len(enc.encode(text)),
                            start, end, body[0][2], body[-1][2]))
        group[:] = rest
        return rest

    total = 0
    for piece in pieces:
        if group and total + piece[3] > max_tokens:
            rest = flush(keep_back(group))
            total = sum(x[3] for x in rest)
        group.append(piece)
        total += piece[3]
        if total >= min_tokens:
            rest = flush(keep_back(group))
            total = sum(x[3] for x in rest)
    flush()
    return chunks


def chunk_layout(paras, doc, enc, min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS,
                 context=None, units_out=None, unit="paragraph"):
    """Chunks for the "layout" parser. Two guarantees chunk_paragraphs does not give:

    - every table row has its table's column header before it in the same chunk.
      A figure without its column header cannot be told apart from the same
      row's figure for another column, so the header is a property of the table
      and goes wherever its rows go. When a chunk starts part-way through a
      table, the header is inserted into the chunk text (the chunk's span in
      the document stays the rows');
    - a chunk under min_tokens is joined to the one before it, or the two are
      re-divided, whenever that keeps both inside min_tokens..max_tokens;
    - a chunk does not end on a heading. A heading belongs to the text under
      it: left at the end of a chunk, it labels that chunk with a part none of
      whose text is there, and a search for the heading finds a chunk that
      does not hold what was asked for. It goes to the next chunk with its
      text, as a table's column header goes with its rows.

    `units_out`, a dict, is filled with each chunk's search units: the smaller
    pieces of its text that are indexed beside it (see Dense). A chunk has one
    vector for 300-500 tokens, so a sentence in a chunk that is mostly about
    something else is hardly visible in it; the chunk is found through its
    best unit and still read whole. With unit="paragraph" a unit is a
    paragraph, or the rows of one table with their column header; with
    unit="part" it is the text from one heading to the next. A heading goes
    with the text after it. A chunk that is a single unit gets none.
    """
    head = {}
    for p in paras:
        if p.header:
            head.setdefault(p.table, p.text)
    chains = heading_chains(paras) if (config.CONTEXT if context is None else context) else []
    # A heading every passage falls under tells none of them apart: leave it out.
    counts = {}
    for n, (start, chain) in enumerate(chains):
        end = chains[n + 1][0] if n + 1 < len(chains) else len(doc)
        for title in chain:
            counts[title] = counts.get(title, 0) + end - start
    common = {t for t, n in counts.items() if n >= 0.9 * len(doc)}

    pages_of = {}
    for p in paras:
        if p.heading:
            pages_of.setdefault(p.text, set()).add(p.page)
    # A title printed on three or more pages is a running header, not the start of a part.
    heads = {p.start for p in paras if p.heading and len(pages_of[p.text]) < 3}

    def where(start, end=None):
        """A first line saying where a chunk is: the document, then the chain of
        headings it falls under.

        A passage inside a long part never repeats the part's name, but a
        question about it usually does; without this line the search matches
        the name and returns the part's title page. Two things follow from
        that reason, and both were wrong in the first version:
        - the line must be true of the whole chunk. A chunk that runs on past a
          heading lists the chain of each part it covers, not only the one it
          starts in;
        - every chunk names the document. Questions name it too, and if only
          the chunks whose headings happen to contain the company's name carry
          it, those chunks are pulled up for every question."""
        end = start + 1 if end is None else end
        found, current = [], []
        for pos, titles in chains:
            if pos >= end:
                break
            if pos <= start:
                current = titles
            else:
                found.append(titles)
        lines = []
        for titles in [current] + found:
            text = " > ".join(t for t in titles if t not in common)
            if text and text not in lines:
                lines.append(text)
        return "Context: " + " | ".join([config.DOC_DESCRIPTION] + lines) + "\n"

    # Room left for text once the longest heading chain is in front of it.
    # The 300-500 tokens are counted on the document's own text. The context line
    # is a label added on top, so the chunks are cut in the same places whether
    # or not it is there, and the two variants differ in nothing else.
    room = max_tokens
    pieces = []  # (start, end, page, table, is header)
    for p in paras:
        toks = enc.encode(p.text)
        if len(toks) <= room:
            pieces.append((p.start, p.end, p.page, p.table, p.header))
            continue
        offset = p.start
        for s in range(0, len(toks), room):
            part = enc.decode(toks[s:s + room])
            end = p.end if s + room >= len(toks) else min(offset + len(part), p.end)
            pieces.append((offset, end, p.page, -1, False))
            offset = end

    def render(group, label=True):
        out, pos, seen = [where(group[0][0], group[-1][1]) if chains and label else ""], group[0][0], set()
        for start, _, _, table, is_header in group:
            if table >= 0 and table not in seen:
                seen.add(table)
                if not is_header and table in head:
                    out.append(doc[pos:start] + head[table] + "\n")
                    pos = start
        out.append(doc[pos:group[-1][1]])
        return "".join(out)

    def size(group):
        return len(enc.encode(render(group, label=False)))

    groups, g = [], []

    def flush():
        nonlocal g
        carry = []
        # a column header left at the end goes with its rows, a heading with its text
        while len(g) > 1 and (g[-1][4] or g[-1][0] in heads):
            carry.insert(0, g.pop())
        groups.append(g)
        g = carry

    for piece in pieces:
        if g and size(g + [piece]) > max_tokens:
            flush()
            if g and size(g + [piece]) > max_tokens:
                # No room for the heading beside text this long: the size limit
                # comes first, and the heading stays where it was.
                groups[-1] += g
                g = []
        g.append(piece)
        if size(g) >= min_tokens and piece[0] not in heads:  # after a heading, wait for its text
            flush()
    if g:
        groups.append(g)

    i = 1
    while i < len(groups):
        if size(groups[i]) >= min_tokens:
            i += 1
            continue
        both = groups[i - 1] + groups[i]
        if size(both) <= max_tokens:
            groups[i - 1:i + 1] = [both]
            continue
        cuts = [(abs(size(both[:j]) - size(both[j:])), j) for j in range(1, len(both))
                if not both[j - 1][4] and both[j - 1][0] not in heads and min_tokens <= size(both[:j]) <= max_tokens
                and min_tokens <= size(both[j:]) <= max_tokens]
        if cuts:
            j = min(cuts)[1]
            groups[i - 1:i + 1] = [both[:j], both[j:]]
        i += 1

    chunks = []
    for group in groups:
        text = render(group)
        chunks.append(Chunk(f"c{len(chunks):04d}", text, size(group),
                            group[0][0], group[-1][1], group[0][2], group[-1][2]))
    if units_out is not None:
        for chunk, group in zip(chunks, groups):
            blocks = []
            for piece in group:
                if not blocks:
                    blocks.append([piece])
                elif all(q[0] in heads for q in blocks[-1]):
                    blocks[-1].append(piece)  # the heading goes with what follows it
                elif unit == "part" and piece[0] not in heads:
                    blocks[-1].append(piece)
                elif piece[3] >= 0 and blocks[-1][-1][3] == piece[3]:
                    blocks[-1].append(piece)  # rows of the same table
                else:
                    blocks.append([piece])
            if len(blocks) > 1 and all(q[0] in heads for q in blocks[-1]):
                last = blocks.pop()  # a heading whose text is in the next chunk
                blocks[-1] += last
            units_out[chunk.id] = [render(b, label=False) for b in blocks] if len(blocks) > 1 else []
    return chunks


def find_span(doc, quote, max_len=1200):
    """Locate a quote in the document, ignoring whitespace differences and case.

    A quote elided with "..." (common for table rows) matches when its pieces
    appear in order within max_len characters; the span runs from the first
    piece to the end of the last."""
    flat = doc.replace("\n", " ").lower()
    pieces = [_norm(p).strip(" \"'").lower() for p in re.split(r"\.\.\.|…", quote)]
    pieces = [p for p in pieces if p]
    if not pieces:
        return None
    start = flat.find(pieces[0])
    while start >= 0:
        end = start + len(pieces[0])
        for piece in pieces[1:]:
            j = flat.find(piece, end)
            if j < 0 or j + len(piece) - start > max_len:
                break
            end = j + len(piece)
        else:
            return (start, end)
        start = flat.find(pieces[0], start + 1)
    return None


def relevant_chunk_ids(chunks, span, min_overlap=0.5):
    """Chunks holding at least half of the evidence span count as relevant."""
    s, e = span
    length = max(e - s, 1)
    return [c.id for c in chunks if (min(e, c.end) - max(s, c.start)) / length >= min_overlap]


def _sfx():
    """File and collection suffix for the parser; the default parser keeps the
    original names so earlier results stay valid."""
    return "" if config.PARSER == "unstructured" else f"_{config.PARSER}" + ("_ctx" if config.CONTEXT else "")


def collection_name(min_tokens, max_tokens):
    # Vectors from another embedding model live in their own collection.
    emb = "" if config.EMBED_MODEL == "text-embedding-3-small" else "_" + config.EMBED_MODEL.replace("/", "-")
    return f"chunks{_sfx()}{emb}_{min_tokens}_{max_tokens}"


def chunks_path(min_tokens, max_tokens):
    return config.DATA / f"chunks{_sfx()}_{min_tokens}_{max_tokens}.jsonl"


def headings_path():
    """The document's Title elements with their position in the document text."""
    return config.DATA / f"headings{_sfx()}.json"


def save_document(doc):
    (config.DATA / f"document{_sfx()}.txt").write_text(doc, encoding="utf-8")


def load_document():
    return (config.DATA / f"document{_sfx()}.txt").read_text(encoding="utf-8")


def load_chunks(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    with open(chunks_path(min_tokens, max_tokens), encoding="utf-8") as f:
        return [Chunk(**json.loads(line)) for line in f]


def get_collection(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS, plain=False,
                   units=False, questions=False):
    """plain=True: the second index kept when RAG_CONTEXT=1, of the same chunks
    without their context line (see Dense). units=True: the search units inside
    the chunks (RAG_UNITS, see chunk_layout). questions=True: questions the chunks
    answer (RAG_QUESTIONS, see index_questions)."""
    import chromadb
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    # Chroma defaults to L2 distance; the assignment asks for cosine.
    return db.get_or_create_collection(collection_name(min_tokens, max_tokens)
                                       + ("_questions" if questions else "_units_" + config.UNITS if units
                                          else "_plain" if plain else ""),
                                       metadata={"hnsw:space": "cosine"})


def missing_index(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    """What the settings now in force need and the index does not hold, or None. The passages'
    text is kept in the repository and the vectors are not, so a fresh copy has one without
    the other."""
    need = [("passages", {})]
    if config.CONTEXT:
        need.append(("passages without their context line", {"plain": True}))
        if config.UNITS:
            need.append(("search units", {"units": True}))
        if config.QUESTIONS:
            need.append(("questions for the passages (RAG_QUESTIONS=1)", {"questions": True}))
    return next((what for what, kw in need if not get_collection(min_tokens, max_tokens, **kw).count()), None)


def units_path(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    return config.DATA / f"units{_sfx()}_{config.UNITS}_{min_tokens}_{max_tokens}.jsonl"


def index_units(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    """Write and embed the search units of the chunks already built (RAG_UNITS).
    The chunks are made again from the same parse, only to learn where their
    paragraphs and headings fall; they must come out as they are stored."""
    from . import llm
    enc = tiktoken.get_encoding(config.TOKENIZER)
    paras = load_paragraphs_layout()
    units = {}
    chunks = chunk_layout(paras, build_document(paras), enc, min_tokens, max_tokens,
                          units_out=units, unit=config.UNITS)
    stored = {c.id: c.text for c in load_chunks(min_tokens, max_tokens)}
    if {c.id: c.text for c in chunks} != stored:
        raise SystemExit("The stored chunks do not match this parse; run the build again.")
    rows = [{"id": f"{cid}:{n}", "chunk": cid, "text": t} for cid, texts in units.items() for n, t in enumerate(texts)]
    with open(units_path(min_tokens, max_tokens), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    import chromadb
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    name = collection_name(min_tokens, max_tokens) + "_units_" + config.UNITS
    if name in [c.name if hasattr(c, "name") else c for c in db.list_collections()]:
        db.delete_collection(name)
    col = get_collection(min_tokens, max_tokens, units=True)
    vectors = llm.embed([r["text"] for r in rows])
    for s in range(0, len(rows), 1000):
        col.upsert(ids=[r["id"] for r in rows[s:s + 1000]], embeddings=vectors[s:s + 1000],
                   documents=[r["text"] for r in rows[s:s + 1000]],
                   metadatas=[{"chunk": r["chunk"]} for r in rows[s:s + 1000]])
    print(f"stored {col.count()} unit vectors ({config.UNITS}) for "
          f"{sum(bool(t) for t in units.values())} of {len(chunks)} chunks in {col.name}")


QUESTION_SYSTEM = (
    "You are given one passage of {doc}. Write the questions that readers would bring to this "
    "document and that this passage answers. Readers have not seen the passage: they use their "
    "own words, which are often not the passage's, and they ask in different ways, some in a full "
    "sentence, some in a few words typed into a search box. Write up to {n} questions, each about "
    "something different that the passage states, and vary how they are asked. Do not put the "
    "answer in a question. If the passage states nothing a reader would ask about, write none. "
    'Reply as JSON: {{"questions": ["...", ...]}}'
)


def questions_path(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    return config.DATA / f"questions{_sfx()}_{min_tokens}_{max_tokens}.jsonl"


def index_questions(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    """Write and embed questions that each stored chunk answers (RAG_QUESTIONS). A user's
    question is short and a chunk is long, so the two are far apart even when the chunk
    holds the answer; a question is close to another question. Each written question
    points to its chunk, and the chunk is found through it (see Dense)."""
    from . import llm
    from .helpers import parallel
    chunks = load_chunks(min_tokens, max_tokens)
    system = QUESTION_SYSTEM.format(doc=config.DOC_DESCRIPTION, n=config.QUESTIONS_PER_PASSAGE)

    def one(c):
        got = llm.chat_json(system, c.text, model=config.CHECK_MODEL).get("questions") or []
        return [q.strip() for q in got if isinstance(q, str) and q.strip()][:config.QUESTIONS_PER_PASSAGE]

    rows = [{"id": f"{c.id}:q{n}", "chunk": c.id, "text": q}
            for c, qs in zip(chunks, parallel(one, chunks)) for n, q in enumerate(qs)]
    with open(questions_path(min_tokens, max_tokens), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    import chromadb
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    name = collection_name(min_tokens, max_tokens) + "_questions"
    if name in [c.name if hasattr(c, "name") else c for c in db.list_collections()]:
        db.delete_collection(name)
    col = get_collection(min_tokens, max_tokens, questions=True)
    vectors = llm.embed([r["text"] for r in rows])
    for s in range(0, len(rows), 1000):
        col.upsert(ids=[r["id"] for r in rows[s:s + 1000]], embeddings=vectors[s:s + 1000],
                   documents=[r["text"] for r in rows[s:s + 1000]],
                   metadatas=[{"chunk": r["chunk"]} for r in rows[s:s + 1000]])
    print(f"stored {col.count()} question vectors for {len({r['chunk'] for r in rows})} of {len(chunks)} "
          f"chunks in {col.name}")


def strip_context(text):
    """A chunk's text without the context line RAG_CONTEXT=1 puts in front of it."""
    return text.split("\n", 1)[-1] if text.startswith("Context: ") else text


def chunks_by_title(enc, max_characters=2000, new_after=1600, combine_under=600):
    """unstructured's own section-aware chunking (RAG_PARSER=title): 'fast'
    partition, then chunk_by_title, which never lets a chunk cross a title.
    About 2,000 characters is close to the assignment's 300-500 tokens."""
    os.environ.setdefault("UNSTRUCTURED_DISABLE_NOTICE", "1")
    from unstructured.chunking.title import chunk_by_title
    from unstructured.partition.pdf import partition_pdf
    els = partition_pdf(filename=str(config.PDF_PATH), strategy="fast", languages=["eng"])
    parts = chunk_by_title(els, max_characters=max_characters, new_after_n_chars=new_after,
                           combine_text_under_n_chars=combine_under)
    texts, pages = [], []
    for p in parts:
        t = _norm(str(p))
        if t:
            texts.append(t)
            pages.append(getattr(p.metadata, "page_number", None) or 0)
    doc, chunks, pos = "", [], 0
    for i, (t, pg) in enumerate(zip(texts, pages)):
        start = len(doc)
        doc += t + "\n"
        chunks.append(Chunk(f"c{i:04d}", t, len(enc.encode(t)), start, start + len(t), pg, pg))
    return doc, chunks


CORPUS = {  # file in data/corpus -> (id prefix, source line)
    "nvda-10q-fy24-q1.pdf": ("fy24q1", "NVIDIA Form 10-Q, quarter ended Apr 30, 2023 (Q1 fiscal 2024)"),
    "nvda-10q-fy24-q2.pdf": ("fy24q2", "NVIDIA Form 10-Q, quarter ended Jul 30, 2023 (Q2 fiscal 2024)"),
    "nvda-10q-fy24-q3.pdf": ("fy24q3", "NVIDIA Form 10-Q, quarter ended Oct 29, 2023 (Q3 fiscal 2024)"),
    "nvda-10k-fy24.pdf": ("fy24k", "NVIDIA Form 10-K, fiscal year ended Jan 28, 2024 (fiscal 2024)"),
    "nvda-10q-fy25-q1.pdf": ("fy25q1", "NVIDIA Form 10-Q, quarter ended Apr 28, 2024 (Q1 fiscal 2025)"),
    "nvda-10q-fy25-q2.pdf": ("fy25q2", "NVIDIA Form 10-Q, quarter ended Jul 28, 2024 (Q2 fiscal 2025)"),
    "nvda-10q-fy25-q3.pdf": ("fy25q3", "NVIDIA Form 10-Q, quarter ended Oct 27, 2024 (Q3 fiscal 2025)"),
}


def corpus_chunks(enc, min_tokens, max_tokens):
    """Several filings (RAG_PARSER=corpus): each is parsed with the table
    parser and chunked on its own; chunk ids carry the filing prefix and every
    chunk starts with a source line naming the filing, since quarters of the
    same company read almost the same."""
    doc_all, chunks = "", []
    for fname, (prefix, label) in CORPUS.items():
        paras = load_paragraphs_tables(config.DATA / "corpus" / fname)
        doc = build_document(paras)
        for c in chunk_paragraphs(paras, doc, enc, min_tokens, max_tokens):
            text = f"[Source: {label}]\n{c.text}"
            start = len(doc_all)
            doc_all += text + "\n"
            chunks.append(Chunk(f"{prefix}:{c.id}", text, len(enc.encode(text)), start,
                                start + len(text), c.page_start, c.page_end))
    return doc_all, chunks


def run(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS, embed=True):
    from . import llm
    enc = tiktoken.get_encoding(config.TOKENIZER)
    if config.PARSER == "corpus":
        doc, chunks = corpus_chunks(enc, min_tokens, max_tokens)
        paras = []
    elif config.PARSER == "title":
        doc, chunks = chunks_by_title(enc)
        paras = []  # unstructured made the chunks directly
    else:
        paras = (load_paragraphs_tables() if config.PARSER == "tables" else
                 load_paragraphs_layout() if config.PARSER == "layout" else
                 load_paragraphs_hires() if config.PARSER == "hires" else
                 load_paragraphs_unstructured_tables() if config.PARSER == "unstructured_tables"
                 else load_paragraphs())
        doc = build_document(paras)
        if config.PARSER == "layout":
            chunks = chunk_layout(paras, doc, enc, min_tokens, max_tokens)
            headings_path().write_text(json.dumps(
                [{"start": p.start, "page": p.page, "size": p.heading, "text": p.text}
                 for p in paras if p.heading], ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            chunks = chunk_paragraphs(paras, doc, enc, min_tokens, max_tokens)
    save_document(doc)
    config.DESCRIPTION_PATH.write_text(config.DOC_DESCRIPTION, encoding="utf-8")
    path = chunks_path(min_tokens, max_tokens)
    if path.exists():
        # The fact index, section index and benchmark items refer to chunk ids,
        # so a parse that moves chunk boundaries silently breaks them.
        old = {c.id: c.text for c in load_chunks(min_tokens, max_tokens)}
        moved = sum(old.get(c.id) != c.text for c in chunks) + abs(len(old) - len(chunks))
        if moved:
            print(f"WARNING: {moved} chunks differ from the existing {path.name} (another parser "
                  "version?). Files keyed by chunk id (data/facts_*, data/sections_*, "
                  "benchmarks/earlier/v3 evidence) no longer match; restore the file or rebuild them.")
    with open(path, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    sizes = [c.n_tokens for c in chunks]
    print(f"{len(paras)} paragraphs, {len(chunks)} chunks, "
          f"tokens min/median/max = {min(sizes)}/{sorted(sizes)[len(sizes) // 2]}/{max(sizes)}")
    if not embed:
        return chunks
    vectors = llm.embed([c.text for c in chunks])
    import chromadb
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    name = collection_name(min_tokens, max_tokens)
    if name in [c.name if hasattr(c, "name") else c for c in db.list_collections()]:
        db.delete_collection(name)  # a re-parse must not leave stale chunk ids behind
    col = get_collection(min_tokens, max_tokens)
    col.upsert(
        ids=[c.id for c in chunks],
        embeddings=vectors,
        documents=[c.text for c in chunks],
        metadatas=[{"n_tokens": c.n_tokens, "start": c.start, "end": c.end,
                    "page_start": c.page_start, "page_end": c.page_end} for c in chunks],
    )
    print(f"stored {col.count()} vectors in collection {col.name}")
    if config.CONTEXT:
        # The same chunks again, as written. A passage is then found either by
        # what it says or by where it sits; with only the labelled form, a terse
        # look-up of a table row loses to passages whose heading has its words.
        if name + "_plain" in [c.name if hasattr(c, "name") else c for c in db.list_collections()]:
            db.delete_collection(name + "_plain")
        plain = get_collection(min_tokens, max_tokens, plain=True)
        plain.upsert(ids=[c.id for c in chunks], documents=[strip_context(c.text) for c in chunks],
                     embeddings=llm.embed([strip_context(c.text) for c in chunks]))
        print(f"stored {plain.count()} vectors in collection {plain.name}")
    stale = name + "_questions"
    if not config.QUESTIONS and stale in [c.name if hasattr(c, "name") else c for c in db.list_collections()]:
        db.delete_collection(stale)  # they point to passages by id, and the passages are new
    if config.UNITS and config.PARSER == "layout":
        index_units(min_tokens, max_tokens)
    if config.QUESTIONS and embed:
        index_questions(min_tokens, max_tokens)
    return chunks
