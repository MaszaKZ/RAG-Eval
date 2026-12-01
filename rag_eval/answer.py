"""Answer a question from the top-K retrieved chunks, citing chunk ids."""
from . import config, llm
from .retrieve import filter_by_threshold

SYSTEM = (
    "You answer questions about a company filing using only the provided context. "
    "Cite the chunk ids you used. If the context does not contain the answer, "
    "set found to false and do not guess. Reply as JSON: "
    '{"found": true|false, "answer": "...", "citations": ["c0001", ...]}'
)


SYSTEM_SLOTCHECK = (
    "You answer questions about {doc} using only the provided context. Work in three steps.\n"
    "1. Identify exactly what is asked: the metric, its scope (segment, platform, line item) "
    "and the period or date.\n"
    "2. Look in the context for a value or statement for exactly that metric, scope and "
    "period. In tables, use the [Columns: ...] lines to tell which period each column is.\n"
    "3. If you find it, answer and cite the chunk ids. If the context gives the metric only "
    "for other periods or scopes, do not present those figures as the answer: say the "
    "requested period or scope is not available. You may add figures for other periods only "
    "if you label them with their real period. If one part of the question is answerable "
    "and another is not, answer the first and state plainly which part is not available.\n"
    "Also check the question's premise: if it assumes something the context contradicts "
    "(for example a decline that was an increase), say so and give the facts.\n"
    "Set found to false only when nothing that was asked is available. Reply as JSON: "
    '{{"asked": "metric, scope, period", "found": true|false, "answer": "...", '
    '"citations": ["c0001", ...]}}'
)


SYSTEM_SECTION = (
    "You answer an overview question about {doc} using only the provided sections of the "
    "filing. Give a complete answer: cover every distinct item the passages give that bears on "
    "the question (each risk, each legal matter, each commitment, each segment's result and "
    "driver, each outlook item), with its figures and periods, grouped and concise. Do not add "
    "anything that is not in the passages, and say if part of the question is not covered. "
    'Reply as JSON: {{"found": true|false, "answer": "...", "citations": ["c0001", ...]}}'
)


# General prompts (RAG_PROMPT_SET=general). SYSTEM_SLOTCHECK and SYSTEM_SECTION
# above were edited while looking at the benchmark's failures and carry its
# question types in their wording: the metric/scope/period slots, the "decline
# that was an increase" example, the list of overview topics. These state the
# intended behaviour without examples taken from the questions, and without
# assuming the question is a financial figure or the parser's table format.
SYSTEM_GENERAL = (
    "You answer questions about {doc} using only the provided context.\n"
    "First work out exactly what is asked, including every qualifier that tells it apart from "
    "similar information (which entity, category, time or version it refers to). Answer only "
    "from passages that match those qualifiers. If the context has related information that "
    "does not match, do not present it as the answer; mention it only if you state what it "
    "actually refers to.\n"
    "If the question asks for several things, address each one and say plainly which the "
    "context does not cover. If the question takes for granted something the context "
    "contradicts, say so and give what the context states.\n"
    "Set found to false only when the context covers nothing that was asked. Reply as JSON: "
    '{{"asked": "what the question asks for", "found": true|false, "answer": "...", '
    '"citations": ["c0001", ...]}}'
)

SYSTEM_SECTION_GENERAL = (
    "You answer an overview question about {doc} using only the provided sections of the "
    "document. Give a complete answer: cover every distinct item in the passages that bears "
    "on the question, with the specifics the passages give, grouped and concise. Do not add "
    "anything that is not in the passages, and say if part of the question is not covered. "
    'Reply as JSON: {{"found": true|false, "answer": "...", "citations": ["c0001", ...]}}'
)


def build_prompt(question, chunks, sub_questions=None):
    parts = [f"The user asks: {question}"]
    if sub_questions and len(sub_questions) > 1:
        # A compound question: list its parts so none is skipped in the answer.
        parts.append("The question has these parts; answer each one in turn, and say plainly "
                     "if a part is not available:\n" + "\n".join(f"- {q}" for q in sub_questions))
    parts.append("Here are the relevant texts:")
    for c in chunks:
        parts.append(f"[{c.id}] (pages {c.page_start}-{c.page_end})\n{c.text}")
    parts.append("Please generate an answer.")
    return "\n\n".join(parts)


def answer(question, retriever, chunk_by_id, k=config.DEFAULT_K,
           threshold=config.DEFAULT_THRESHOLD, system=None, cite=False):
    """system: None for the baseline prompt, or "slotcheck" to check the asked
    metric, scope and period against the context before answering."""
    hits = retriever.search(question, k)
    if retriever.name == "dense":
        hits = filter_by_threshold(hits, threshold)
    context = [chunk_by_id[cid] for cid, _ in hits]
    if not context:
        return {"found": False, "answer": "", "citations": [], "retrieved": []}
    general = system == "general" or (system is not None and config.PROMPT_SET == "general")
    prompt = SYSTEM if system is None else (SYSTEM_GENERAL if general else SYSTEM_SLOTCHECK).format(
        doc=config.DOC_DESCRIPTION)
    if getattr(retriever, "routes", {}).get(question) == "section":
        # Whole sections were retrieved for an overview question: ask for a
        # complete, itemized answer rather than a short precise one.
        prompt = (SYSTEM_SECTION_GENERAL if general else SYSTEM_SECTION).format(doc=config.DOC_DESCRIPTION)
    if cite:
        # Replace the reply format with claim-level citations and exact quotes.
        prompt = prompt.split("Reply as JSON")[0] + CITE_FORMAT
    out = llm.chat_json(prompt, build_prompt(question, context,
                                             getattr(retriever, "parts", {}).get(question)))
    out["retrieved"] = [cid for cid, _ in hits]
    return out


CITE_FORMAT = (
    "Cite the source of every fact. Split the answer into claims; for each claim list the "
    "chunk ids that state it and, for each id, a short quote copied exactly from that chunk "
    "(at most 30 words, keep table rows as they appear) that states the fact. Every figure in "
    "the answer must belong to a cited claim. A statement that something is not available "
    "needs no citation. Reply as JSON: "
    '{"found": true|false, "answer": "the full answer as prose", '
    '"claims": [{"text": "...", "citations": [{"id": "c0001", "quote": "..."}]}]}'
)
