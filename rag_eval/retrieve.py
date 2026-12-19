"""Dense (Chroma), sparse (BM25) and hybrid (reciprocal rank fusion) retrieval.

Every retriever returns [(chunk_id, score)] sorted best first. Only dense
scores are cosine similarities, so the similarity threshold applies to dense.
"""
import functools
import dataclasses
import os
import re
import unicodedata
import warnings

import numpy as np

from . import config, llm
from .ingest import get_collection, load_chunks, missing_index


def _tokens(text):
    return re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", text.lower())


class Dense:
    name = "dense"

    def __init__(self, min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
        if config.QUESTIONS and not config.CONTEXT:
            raise ValueError("RAG_QUESTIONS=1 is used only together with RAG_CONTEXT=1")
        gone = missing_index(min_tokens, max_tokens)
        if gone:
            raise RuntimeError(f"the index in {config.DATA} has no {gone}; build it first")
        self.col = get_collection(min_tokens, max_tokens)
        if config.EMBED_MODEL != config.THRESHOLD_EMBED_MODEL and "RAG_THRESHOLD" not in os.environ:
            warnings.warn(f"The similarity cutoff {config.DEFAULT_THRESHOLD} was set for "
                          f"{config.THRESHOLD_EMBED_MODEL}; {config.EMBED_MODEL} scores are on another "
                          "scale, so the same number keeps a different share of passages. Set "
                          "RAG_THRESHOLD for this model.")
        self.dims = int(os.environ.get("RAG_EMBED_DIMS", "0"))
        self.two = None
        if config.CONTEXT and not self.dims:
            # Two indexes of the same chunks, with and without the context line.
            # A chunk scores the better of the two (searched exactly, in memory).
            mats = []
            for plain in (False, True):
                got = get_collection(min_tokens, max_tokens, plain=plain).get(include=["embeddings"])
                order = np.argsort(got["ids"])
                m = np.array(got["embeddings"])[order]
                mats.append(m / np.linalg.norm(m, axis=1, keepdims=True))
                self.ids = [got["ids"][i] for i in order]
            self.two = mats
        self.units = None
        if self.two and config.UNITS:
            # Smaller pieces of the same chunks (see ingest.chunk_layout). A chunk
            # scores the best of its own two vectors and its units' vectors.
            got = get_collection(min_tokens, max_tokens, units=True).get(include=["embeddings", "metadatas"])
            row = {cid: n for n, cid in enumerate(self.ids)}
            m = np.array(got["embeddings"])
            self.units = (m / np.linalg.norm(m, axis=1, keepdims=True),
                          np.array([row[d["chunk"]] for d in got["metadatas"]]))
        self.questions = None
        if self.two and config.QUESTIONS:
            # Questions each chunk answers (see ingest.index_questions). A chunk also
            # scores the best of its questions' vectors.
            got = get_collection(min_tokens, max_tokens, questions=True).get(include=["embeddings", "metadatas"])
            row = {cid: n for n, cid in enumerate(self.ids)}
            m = np.array(got["embeddings"])
            self.questions = (m / np.linalg.norm(m, axis=1, keepdims=True),
                              np.array([row[d["chunk"]] for d in got["metadatas"]]))
        if self.dims:
            # Shortened embeddings (OpenAI text-embedding-3): keep the first
            # `dims` values and renormalize; search exactly with numpy.
            got = self.col.get(include=["embeddings"])
            m = np.array(got["embeddings"])[:, : self.dims]
            self.ids = got["ids"]
            self.mat = m / np.linalg.norm(m, axis=1, keepdims=True)

    def search(self, query, k):
        vec = query_vector(query)
        if self.two:
            q = np.array(vec)
            q = q / np.linalg.norm(q)
            sims = np.maximum(self.two[0] @ q, self.two[1] @ q)
            if self.units:
                np.maximum.at(sims, self.units[1], self.units[0] @ q)
            if self.questions:
                np.maximum.at(sims, self.questions[1], self.questions[0] @ q)
            order = np.argsort(-sims)[:k]
            return [(self.ids[i], float(sims[i])) for i in order]
        if self.dims:
            q = np.array(vec[: self.dims])
            sims = self.mat @ (q / np.linalg.norm(q))
            order = np.argsort(-sims)[:k]
            return [(self.ids[i], float(sims[i])) for i in order]
        res = self.col.query(query_embeddings=[vec], n_results=k)
        # Chroma's cosine distance is 1 - cosine similarity.
        return [(i, 1.0 - d) for i, d in zip(res["ids"][0], res["distances"][0])]


TRANSLATE_SYSTEM = (
    "Translate this search query into English for searching an English company filing. Keep "
    "every figure, period and name. Reply as JSON: {\"query\": \"...\"}"
)


# General version (RAG_PROMPT_SET=general): no mention of filings or periods.
TRANSLATE_SYSTEM_GENERAL = (
    "Translate this search query into English. Keep every number, date and name as written. "
    "Reply as JSON: {\"query\": \"...\"}"
)


def scripts(text):
    """Writing systems of the letters in a text, e.g. {"LATIN"} or {"CJK", "LATIN"}."""
    return {unicodedata.name(ch, "?").split()[0] for ch in text if ch.isalpha()}


@functools.lru_cache(maxsize=4)
def document_scripts(parser=None):
    """Writing systems that make up at least 1% of the document's letters."""
    text = " ".join(c.text for c in load_chunks())
    names = [unicodedata.name(ch, "?").split()[0] for ch in text[:200000] if ch.isalpha()]
    return {s for s in set(names) if names.count(s) >= len(names) / 100}


def needs_translation(query, doc_scripts):
    """A query written in a script the document does not use. Its embedding sits
    further from every passage than a same-language query's does, so the fixed
    similarity cutoff removes passages that would otherwise be kept. This does
    not detect another language written in the document's own script."""
    return not scripts(query) <= doc_scripts


def translate(query):
    """With RAG_TRANSLATE=1, a query in a script the document does not use is
    translated before retrieval, using the system's answer model."""
    if not config.TRANSLATE_QUERIES or not needs_translation(query, document_scripts(config.PARSER)):
        return query
    system = TRANSLATE_SYSTEM_GENERAL if config.PROMPT_SET == "general" else TRANSLATE_SYSTEM
    return llm.chat_json(system, query, model=config.CHAT_MODEL).get("query") or query


HYDE_SYSTEM = (
    "Write the passage of {doc} that would answer the question: two to four sentences, in the "
    "wording and form such a document uses. It is used only to search for the real passage, so "
    "leave out any figure or name you would have to make up. Reply as JSON: {{\"passage\": \"...\"}}"
)

REWRITE_SYSTEM = (
    "Reword the question as a search query for {doc}, in the terms the document itself would use "
    "for what is asked. Keep every number, date and name as written. "
    "Reply as JSON: {{\"query\": \"...\"}}"
)


def query_vector(query):
    """The vector a question is searched with (RAG_QUERY_FORM). With "hyde" it is the mean of the
    question's and a made-up answering passage's, so a poor passage cannot replace the question."""
    query = translate(query)
    texts = [query]
    if config.QUERY_FORM:
        hyde = config.QUERY_FORM == "hyde"
        out = llm.chat_json((HYDE_SYSTEM if hyde else REWRITE_SYSTEM).format(doc=config.DOC_DESCRIPTION),
                            query, model=config.PICK_MODEL).get("passage" if hyde else "query")
        if isinstance(out, str) and out.strip():  # otherwise the question is searched as asked
            texts = [query, out] if hyde else [out]
    vecs = llm.embed(texts)
    if len(vecs) == 1:
        return vecs[0]
    m = np.array(vecs, dtype=float)
    m = (m / np.linalg.norm(m, axis=1, keepdims=True)).mean(axis=0)
    return (m / np.linalg.norm(m)).tolist()


RERANK_SYSTEM = (
    "You rank passages from a company filing by how directly they answer a question, "
    "including its exact period and scope. Return the ids of the {k} most useful passages, "
    'best first. Reply as JSON: {{"ids": ["c0001", ...]}}'
)


class Rerank:
    """Dense retrieval of `depth` passages (with the similarity threshold), then
    the system's answer model picks the k most useful: a listwise reranker that
    needs no extra model download."""
    name = "rerank"

    def __init__(self, base, chunks, depth=20, threshold=config.DEFAULT_THRESHOLD):
        self.base, self.depth, self.threshold = base, depth, threshold
        self.text = {c.id: c.text for c in chunks}

    def search(self, query, k):
        cands = filter_by_threshold(self.base.search(query, self.depth), self.threshold)
        if len(cands) <= k:
            return cands
        listing = "\n\n".join(f"[{cid}] {self.text[cid][:1500]}" for cid, _ in cands)
        out = llm.chat_json(RERANK_SYSTEM.format(k=k), f"Question: {query}\n\nPassages:\n{listing}",
                            model=config.CHAT_MODEL)
        score = dict(cands)
        picked = [c for c in (out.get("ids") or []) if c in score][:k]
        for cid, _ in cands:  # fill up if the model returned fewer than k
            if len(picked) >= k:
                break
            if cid not in picked:
                picked.append(cid)
        return [(c, score[c]) for c in picked]


class BM25:
    name = "bm25"

    def __init__(self, chunks):
        from rank_bm25 import BM25Okapi
        self.ids = [c.id for c in chunks]
        self.bm25 = BM25Okapi([_tokens(c.text) for c in chunks])

    def search(self, query, k):
        scores = self.bm25.get_scores(_tokens(query))
        order = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [(self.ids[i], float(scores[i])) for i in order]


class Hybrid:
    """Reciprocal rank fusion: score = sum over retrievers of 1 / (60 + rank)."""
    name = "hybrid"

    def __init__(self, retrievers, depth=50, c=60):
        self.retrievers, self.depth, self.c = retrievers, depth, c

    def search(self, query, k):
        fused = {}
        for r in self.retrievers:
            for rank, (cid, _) in enumerate(r.search(query, self.depth), start=1):
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (self.c + rank)
        return sorted(fused.items(), key=lambda x: -x[1])[:k]


def build(name, min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
    chunks = load_chunks(min_tokens, max_tokens)
    if name == "bm25":
        return BM25(chunks)
    if name == "dense":
        return Dense(min_tokens, max_tokens)
    if name == "hybrid":
        return Hybrid([Dense(min_tokens, max_tokens), BM25(chunks)])
    if name == "rerank":
        return Rerank(Dense(min_tokens, max_tokens), chunks)
    if name == "fulldoc":
        return FullDoc(chunks)
    if name == "perperiod":
        return PerPeriod(Dense(min_tokens, max_tokens))
    if name == "docroute":
        return DocRoute(Dense(min_tokens, max_tokens), chunks)
    if name == "routed":
        from .sections import Routed
        return Routed(Dense(min_tokens, max_tokens))
    if name == "expanded":
        from .sections import Expanded
        return Expanded(Dense(min_tokens, max_tokens))
    if name == "picked":
        from .sections import Picked
        return Picked(Dense(min_tokens, max_tokens))
    if name == "split":
        from .sections import SplitPicked
        return SplitPicked(Dense(min_tokens, max_tokens))
    if name == "decomposed":
        from .sections import Decomposed
        return Decomposed(Dense(min_tokens, max_tokens))
    raise ValueError(name)


def filter_by_threshold(hits, threshold):
    return [(cid, s) for cid, s in hits if s >= threshold]


SPLIT_SYSTEM = (
    "A question is asked over a collection of documents. If it asks about several periods "
    "(quarters, years, dates) or several entities, write one standalone search query for each, "
    "repeating what is asked and naming that one period or entity. If it asks about one thing, "
    "return the question unchanged as the only query. At most four queries. "
    'Reply as JSON: {"queries": ["...", ...]}'
)


class PerPeriod:
    """One search per period or entity the question names, merged in turn.

    A question about three quarters needs passages from three filings, but a
    single top-k search often returns k passages from one of them. Each
    sub-query gets its own top passages; results are interleaved so every
    sub-query is represented before any gets a second passage. A question with
    one part is searched as usual."""
    name = "perperiod"

    def __init__(self, base, per_part=4, max_chunks=12, threshold=config.DEFAULT_THRESHOLD):
        self.base, self.per_part, self.max_chunks, self.threshold = base, per_part, max_chunks, threshold
        self.parts = {}

    def search(self, query, k):
        out = llm.chat_json(SPLIT_SYSTEM, query, model=config.CHAT_MODEL)
        parts = [p for p in (out.get("queries") or []) if isinstance(p, str) and p.strip()][:4] or [query]
        if len(parts) == 1:
            return filter_by_threshold(self.base.search(query, k), self.threshold)
        self.parts[query] = parts
        lists = [filter_by_threshold(self.base.search(p, self.per_part), self.threshold) for p in parts]
        hits, seen = [], set()
        for rank in range(self.per_part):
            for lst in lists:
                if rank < len(lst) and lst[rank][0] not in seen:
                    seen.add(lst[rank][0])
                    hits.append(lst[rank])
        return hits[: max(k, min(self.max_chunks, self.per_part * len(parts)))]


ROUTE_DOC_SYSTEM = (
    "A question is asked over the documents listed below. Write the search queries needed to "
    "answer it: one per period (quarter, year, date) or entity it asks about, each a standalone "
    "query naming that one period or entity; a question about one thing is one query, unchanged. "
    "For each query give the number of the document that reports that period as its own "
    "reporting period, or null when no listed document does or the question is not tied to "
    "one document. At most four queries.\n"
    'Reply as JSON: {"queries": [{"query": "...", "document": 0}]}'
)


class DocRoute:
    """Choose the document first, then search inside it.

    Filings of one company for different quarters read almost the same, so a
    similarity search for "Q1 fiscal 2025 revenue" returns passages from other
    quarters too. Here the model sees the list of documents (the source line
    each chunk starts with), assigns each sub-query a document, and the search
    keeps only that document's passages. The total stays at k passages, so a
    comparison with plain top-k is like for like."""
    name = "docroute"

    def __init__(self, base, chunks, depth=80, threshold=config.DEFAULT_THRESHOLD):
        self.base, self.depth, self.threshold = base, depth, threshold
        self.docs = {}  # id prefix -> source label
        for c in chunks:
            prefix = c.id.split(":")[0] if ":" in c.id else ""
            if prefix and prefix not in self.docs and c.text.startswith("[Source:"):
                self.docs[prefix] = c.text.split("\n", 1)[0].strip("[]").replace("Source: ", "")
        self.prefixes = list(self.docs)
        self.parts, self.routes = {}, {}

    def _plan(self, query):
        if len(self.prefixes) < 2:
            return [(query, None)]
        menu = "\n".join(f"[{i}] {self.docs[p]}" for i, p in enumerate(self.prefixes))
        out = llm.chat_json(ROUTE_DOC_SYSTEM, f"Documents:\n{menu}\n\nQuestion: {query}", model=config.CHAT_MODEL)
        plan = []
        for q in (out.get("queries") or [])[:4]:
            if isinstance(q, dict) and isinstance(q.get("query"), str) and q["query"].strip():
                d = q.get("document")
                plan.append((q["query"], self.prefixes[d] if isinstance(d, int) and 0 <= d < len(self.prefixes) else None))
        return plan or [(query, None)]

    def _search(self, q, prefix, n):
        if prefix is None:
            return filter_by_threshold(self.base.search(q, n), self.threshold)
        hits = [(c, s) for c, s in self.base.search(q, self.depth) if c.startswith(prefix + ":")]
        return hits[:n]  # inside the chosen document the best passages are kept, whatever their score

    def search(self, query, k):
        plan = self._plan(query)
        self.routes[query] = [p for _, p in plan]
        if len(plan) > 1:
            self.parts[query] = [q for q, _ in plan]
        per = -(-k // len(plan))  # ceiling
        lists = [self._search(q, p, per) for q, p in plan]
        hits, seen = [], set()
        for rank in range(per):
            for lst in lists:
                if rank < len(lst) and lst[rank][0] not in seen:
                    seen.add(lst[rank][0])
                    hits.append(lst[rank])
        return hits[:k]


class FullDoc:
    """No retrieval: every passage, in document order. The baseline that tells
    whether retrieval helps at all on a document that fits in the context."""
    name = "fulldoc"

    def __init__(self, chunks):
        self.ids = [c.id for c in chunks]

    def search(self, query, k):
        return [(cid, 1.0) for cid in self.ids]


class Multi:
    """Several documents searched as one. Each has its own index, built on its own (rag-eval
    build with --data-dir); here a question is scored against every one of them and the best
    passages overall are returned, whichever document they are in. Passage ids are prefixed
    with the document's label: "10k:c0041".

    dirs: {label: data directory}. Every index must have been built with the settings now in
    force (parser, context lines, units). Passages are read document by document in the order
    the documents are given here; give them in the order a reader would take them, such as by date."""
    name = "multi"

    def __init__(self, dirs):
        from pathlib import Path
        self.parts, self.chunks = {}, {}
        keep = config.DATA, config.CHROMA_DIR
        try:
            for label, d in dirs.items():
                config.DATA, config.CHROMA_DIR = Path(d), Path(d) / "chroma"
                self.parts[label] = Dense()
                # Each passage carries its prefixed id: the answer step shows ids to the model, and
                # "c0035" of one document must not look like "c0035" of another.
                self.chunks.update({f"{label}:{c.id}": dataclasses.replace(c, id=f"{label}:{c.id}")
                                    for c in load_chunks()})
        finally:
            config.DATA, config.CHROMA_DIR = keep

    def search(self, query, k):
        hits = [(f"{label}:{cid}", s) for label, dense in self.parts.items() for cid, s in dense.search(query, k)]
        return sorted(hits, key=lambda h: -h[1])[:k]
