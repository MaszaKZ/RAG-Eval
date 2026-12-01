"""Dense (Chroma), sparse (BM25) and hybrid (reciprocal rank fusion) retrieval.

Every retriever returns [(chunk_id, score)] sorted best first. Only dense
scores are cosine similarities, so the similarity threshold applies to dense.
"""
import re

from . import config, llm
from .ingest import get_collection, load_chunks


def _tokens(text):
    return re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", text.lower())


class Dense:
    name = "dense"

    def __init__(self, min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS):
        self.col = get_collection(min_tokens, max_tokens)

    def search(self, query, k):
        vec = llm.embed([query])[0]
        res = self.col.query(query_embeddings=[vec], n_results=k)
        # Chroma's cosine distance is 1 - cosine similarity.
        return [(i, 1.0 - d) for i, d in zip(res["ids"][0], res["distances"][0])]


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
    if name == "routed":
        from .sections import Routed
        return Routed(Dense(min_tokens, max_tokens))
    if name == "decomposed":
        from .sections import Decomposed
        return Decomposed(Dense(min_tokens, max_tokens))
    raise ValueError(name)


def filter_by_threshold(hits, threshold):
    return [(cid, s) for cid, s in hits if s >= threshold]
