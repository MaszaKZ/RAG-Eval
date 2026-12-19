"""Checks on benchmark questions themselves.

A retrieval score is only as good as its questions. Each question gets:

- re-answer: a model from another family answers from the evidence passage
  alone, and the two answers are compared. A conflict means the reference or
  the evidence is wrong; a more complete re-answer replaces the reference.
- candidates: every value or statement in the evidence passage and the
  retriever's top passages that someone might offer as the answer, with its
  period and scope. If more than one distinct answer fits the question as
  phrased, the question is missing a detail; if none fits, it is not answerable
  as phrased.
- closed book: the answering model answers with no context. A correct answer
  means the question tests the model's memory, not retrieval; such questions
  are tagged, not dropped.
"""
import threading

from .. import config, llm


_ret = None
_ret_lock = threading.Lock()

REANSWER_SYSTEM = (
    "Answer the question using only the passage from {doc}. Give the complete answer "
    "with every figure it needs. If the passage does not answer it, reply that it does not. "
    'Reply as JSON: {{"answered": true|false, "answer": "..."}}'
)

COMPARE_SYSTEM = (
    "Compare a reference answer with an independent answer to the same question. "
    "same: they state the same facts and figures (rounding and units may differ). "
    "independent_more_complete: the independent answer contains everything in the reference "
    "and adds facts the question asks for. reference_more_complete: the reverse. "
    "conflict: they disagree on a figure, period or fact. "
    'Reply as JSON: {"verdict": "same|independent_more_complete|reference_more_complete|conflict", '
    '"reason": "one sentence"}'
)

CANDIDATES_SYSTEM = (
    "A question is asked about {doc}. Below are passages from the filing. List every "
    "distinct value or statement in them that someone might offer as the answer, with the "
    "period and scope it refers to and the passage id. Treat the same value or the same "
    "statement repeated in several passages as one candidate. Then decide which candidates "
    "fit the question exactly as it is phrased (right metric, period and scope).\n"
    "ambiguous is true only when fitting candidates give different values or facts for "
    "different periods, segments or items and the question does not say which one it means. "
    "These are not ambiguity: the same fact in different forms (dollars and percent, rounded "
    "and exact); an answer with several parts; for explanation, risk or policy questions, "
    "passages describing related aspects that together form one answer.\n"
    'Reply as JSON: {{"candidates": [{{"answer": "...", "period": "...", "scope": "...", '
    '"passages": ["c0001"]}}], "fitting": [indexes into candidates], "ambiguous": false, '
    '"missing_detail": "the detail the question leaves out, or empty"}}'
)

CLOSED_BOOK_SYSTEM = (
    "Answer the question from your own knowledge in one or two sentences, with figures if "
    "it asks for them. If you do not know, answer 'unknown'. "
    'Reply as JSON: {"answer": "..."}'
)

GRADE_SYSTEM = (
    "Does the answer state the same facts and figures as the reference, within rounding? "
    "An answer of 'unknown' or a vague answer is not a match. "
    'Reply as JSON: {"match": true|false, "reason": "one sentence"}'
)


def _retriever():
    global _ret
    with _ret_lock:
        if _ret is None:
            from ..retrieve import build
            _ret = build("hybrid")
    return _ret


def candidates(question, by_id, extra_ids=(), k=10, model=None):
    ids = list(dict.fromkeys(list(extra_ids) + [c for c, _ in _retriever().search(question, k)]))
    passages = "\n\n".join(f"[{cid}] {by_id[cid].text}" for cid in ids)
    out = llm.chat_json(CANDIDATES_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                        f"Question: {question}\n\nPassages:\n{passages}", model=model or config.CHECK_MODEL)
    cands = out.get("candidates") or []
    fitting = [i for i in (out.get("fitting") or []) if isinstance(i, int) and 0 <= i < len(cands)]
    return {"candidates": cands, "fitting": fitting, "ambiguous": bool(out.get("ambiguous")),
            "missing_detail": out.get("missing_detail", ""),
            "passages_checked": ids}


def check_question(c, by_id):
    q, ref = c["question"], c["answer"]
    source = by_id[c["source_chunk"]].text
    re_ans = llm.chat_json(REANSWER_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                           f"Question: {q}\n\nPassage:\n{source}", model=config.CHECK_MODEL)
    result = {"reanswer": re_ans.get("answer", ""), "reanswered": bool(re_ans.get("answered"))}
    if result["reanswered"]:
        cmp = llm.chat_json(COMPARE_SYSTEM, f"Question: {q}\nReference: {ref}\n"
                                            f"Independent: {result['reanswer']}", model=config.CHECK_MODEL)
        result["compare"] = cmp.get("verdict")
        result["compare_reason"] = cmp.get("reason", "")
    cand = candidates(q, by_id, extra_ids=[c["source_chunk"]])
    result["candidates"] = cand
    book = llm.chat_json(CLOSED_BOOK_SYSTEM, q, model=config.CHAT_MODEL)
    grade = llm.chat_json(GRADE_SYSTEM, f"Question: {q}\nReference: {ref}\nAnswer: {book.get('answer', '')}",
                          model=config.CHECK_MODEL)
    result["closed_book_answer"] = book.get("answer", "")
    result["closed_book_correct"] = bool(grade.get("match"))

    n_fit = len(cand["fitting"])
    if not result["reanswered"]:
        result["drop"] = "evidence passage does not answer it"
    elif result.get("compare") == "conflict":
        result["drop"] = "reference conflicts with independent answer"
    elif n_fit == 0:
        result["drop"] = "no candidate fits the question as phrased"
    elif cand["ambiguous"]:
        result["drop"] = "ambiguous: " + (cand["missing_detail"] or "several answers fit")
    else:
        result["drop"] = None
    result["reference_replaced"] = result.get("compare") == "independent_more_complete"
    return result
