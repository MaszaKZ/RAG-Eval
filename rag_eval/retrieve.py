"""Dense (Chroma), sparse (BM25) and hybrid (reciprocal rank fusion) retrieval.

Every retriever returns [(chunk_id, score)] sorted best first. Only dense
scores are cosine similarities, so the similarity threshold applies to dense.
"""
import os
import re

import numpy as np

from . import config, llm
from .ingest import get_collection, load_chunks


def _tokens(text):
    return re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", text.lower())


class Dense:
    name = "dense"

    def __init__(self, min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
        self.col = get_collection(min_tokens, max_tokens)
        self.dims = int(os.environ.get("RAG_EMBED_DIMS", "0"))
        if self.dims:
            # Shortened embeddings (OpenAI text-embedding-3): keep the first
            # `dims` values and renormalize; search exactly with numpy.
            got = self.col.get(include=["embeddings"])
            m = np.array(got["embeddings"])[:, : self.dims]
            self.ids = got["ids"]
            self.mat = m / np.linalg.norm(m, axis=1, keepdims=True)

    def search(self, query, k):
        vec = llm.embed([translate(query)])[0]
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


def translate(query):
    """With RAG_TRANSLATE=1, queries containing CJK characters are translated to
    English before retrieval, using the system's answer model."""
    if not config.TRANSLATE_QUERIES or not re.search(r"[぀-ヿ㐀-鿿]", query):
        return query
    return llm.chat_json(TRANSLATE_SYSTEM, query, model=config.CHAT_MODEL).get("query") or query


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
    if name == "routed":
        from .sections import Routed
        return Routed(Dense(min_tokens, max_tokens))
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


class FullDoc:
    """No retrieval: every passage, in document order. The baseline that tells
    whether retrieval helps at all on a document that fits in the context."""
    name = "fulldoc"

    def __init__(self, chunks):
        self.ids = [c.id for c in chunks]

    def search(self, query, k):
        return [(cid, 1.0) for cid in self.ids]
