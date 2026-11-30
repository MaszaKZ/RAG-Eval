"""Answer a question from the top-K retrieved chunks, citing chunk ids."""
from . import config, llm
from .retrieve import filter_by_threshold

SYSTEM = (
    "You answer questions about a company filing using only the provided context. "
    "Cite the chunk ids you used. If the context does not contain the answer, "
    "set found to false and do not guess. Reply as JSON: "
    '{"found": true|false, "answer": "...", "citations": ["c0001", ...]}'
)


def build_prompt(question, chunks):
    parts = [f"The user asks: {question}", "Here are the relevant texts:"]
    for c in chunks:
        parts.append(f"[{c.id}] (pages {c.page_start}-{c.page_end})\n{c.text}")
    parts.append("Please generate an answer.")
    return "\n\n".join(parts)


def answer(question, retriever, chunk_by_id, k=config.DEFAULT_K,
           threshold=config.DEFAULT_THRESHOLD):
    hits = retriever.search(question, k)
    if retriever.name == "dense":
        hits = filter_by_threshold(hits, threshold)
    context = [chunk_by_id[cid] for cid, _ in hits]
    if not context:
        return {"found": False, "answer": "", "citations": [], "retrieved": []}
    out = llm.chat_json(SYSTEM, build_prompt(question, context))
    out["retrieved"] = [cid for cid, _ in hits]
    return out
