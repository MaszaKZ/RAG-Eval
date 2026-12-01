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
    return "" if config.PARSER == "unstructured" else f"_{config.PARSER}"


def collection_name(min_tokens, max_tokens):
    # Vectors from another embedding model live in their own collection.
    emb = "" if config.EMBED_MODEL == "text-embedding-3-small" else "_" + config.EMBED_MODEL.replace("/", "-")
    return f"chunks{_sfx()}{emb}_{min_tokens}_{max_tokens}"


def chunks_path(min_tokens, max_tokens):
    return config.DATA / f"chunks{_sfx()}_{min_tokens}_{max_tokens}.jsonl"


def save_document(doc):
    (config.DATA / f"document{_sfx()}.txt").write_text(doc, encoding="utf-8")


def load_document():
    return (config.DATA / f"document{_sfx()}.txt").read_text(encoding="utf-8")


def load_chunks(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    with open(chunks_path(min_tokens, max_tokens), encoding="utf-8") as f:
        return [Chunk(**json.loads(line)) for line in f]


def get_collection(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    import chromadb
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    # Chroma defaults to L2 distance; the assignment asks for cosine.
    return db.get_or_create_collection(collection_name(min_tokens, max_tokens),
                                       metadata={"hnsw:space": "cosine"})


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
                 load_paragraphs_hires() if config.PARSER == "hires" else load_paragraphs())
        doc = build_document(paras)
        chunks = chunk_paragraphs(paras, doc, enc, min_tokens, max_tokens)
    save_document(doc)
    path = chunks_path(min_tokens, max_tokens)
    if path.exists():
        # The fact index, section index and benchmark items refer to chunk ids,
        # so a parse that moves chunk boundaries silently breaks them.
        old = {c.id: c.text for c in load_chunks(min_tokens, max_tokens)}
        moved = sum(old.get(c.id) != c.text for c in chunks) + abs(len(old) - len(chunks))
        if moved:
            print(f"WARNING: {moved} chunks differ from the existing {path.name} (another parser "
                  "version?). Files keyed by chunk id (data/facts_*, data/sections_*, "
                  "benchmark_v3 evidence) no longer match; restore the file or rebuild them.")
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
    return chunks
