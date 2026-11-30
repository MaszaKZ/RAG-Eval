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

    def flush():
        if not group:
            return
        start, end = group[0][0], group[-1][1]
        text = doc[start:end]
        chunks.append(Chunk(f"c{len(chunks):04d}", text, len(enc.encode(text)),
                            start, end, group[0][2], group[-1][2]))
        group.clear()

    total = 0
    for piece in pieces:
        if group and total + piece[3] > max_tokens:
            flush()
            total = 0
        group.append(piece)
        total += piece[3]
        if total >= min_tokens:
            flush()
            total = 0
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


def collection_name(min_tokens, max_tokens):
    return f"chunks_{min_tokens}_{max_tokens}"


def chunks_path(min_tokens, max_tokens):
    return config.DATA / f"chunks_{min_tokens}_{max_tokens}.jsonl"


def save_document(doc):
    (config.DATA / "document.txt").write_text(doc, encoding="utf-8")


def load_document():
    return (config.DATA / "document.txt").read_text(encoding="utf-8")


def load_chunks(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    with open(chunks_path(min_tokens, max_tokens), encoding="utf-8") as f:
        return [Chunk(**json.loads(line)) for line in f]


def get_collection(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    import chromadb
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    # Chroma defaults to L2 distance; the assignment asks for cosine.
    return db.get_or_create_collection(collection_name(min_tokens, max_tokens),
                                       metadata={"hnsw:space": "cosine"})


def run(min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS, embed=True):
    from . import llm
    enc = tiktoken.get_encoding(config.TOKENIZER)
    paras = load_paragraphs()
    doc = build_document(paras)
    save_document(doc)
    chunks = chunk_paragraphs(paras, doc, enc, min_tokens, max_tokens)
    with open(chunks_path(min_tokens, max_tokens), "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    sizes = [c.n_tokens for c in chunks]
    print(f"{len(paras)} paragraphs, {len(chunks)} chunks, "
          f"tokens min/median/max = {min(sizes)}/{sorted(sizes)[len(sizes) // 2]}/{max(sizes)}")
    if not embed:
        return chunks
    vectors = llm.embed([c.text for c in chunks])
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
