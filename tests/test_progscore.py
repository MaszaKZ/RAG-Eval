"""Offline tests for the program grader."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_eval.progscore import answer_figures, grade, point  # noqa: E402


def values(text):
    return [round(f[0], 2) for f in answer_figures(text)]


def test_period_labels_are_not_figures():
    assert values("total assets at the end of July 2024: $85,227 million") == [85227.0]
    assert values("Net income per share (Q2FY25): $0.68") == [0.68]
    assert values("rose from $42,978 million (AT_2024-01-28) to $58,157 million") == [42978.0, 58157.0]
    assert values("Q2 FY25 revenue per the 10-Q, Note 13 [c0051]") == []


def test_chinese_units():
    assert 6675.0 in values("存货总额为66.75亿美元")
    assert values("截至2024年7月28日") == []


def test_point_rules():
    pool = answer_figures("Revenue was $30.0 billion, up 122% from $13.5 billion.")
    assert point("Revenue (Q2FY25): $30,040 million", pool) == "covered"
    assert point("Revenue (Q2FY25): $26,044 million", pool) == "missing"
    assert point("increased from $13,507 million to $30,040 million (+16,533, +122%)", pool) == "covered"
    assert point("Revenue increased by $16,533 million (or 122%) year over year", pool) == "covered"
    assert point("Growth was driven by Data Center demand", pool) is None


def test_grade_decisions():
    num = {"expected": "answer", "nuggets": ["Inventories (AT_2024-07-28): $6,675 million"]}
    assert grade(num, "Inventories were $6,675 million.")["full"] is True
    assert grade(num, "Inventories were $5,282 million.")["full"] is False
    assert grade(num, "NOT FOUND. The figure is not available.")["full"] is False
    refuse = {"expected": "refuse", "nuggets": []}
    assert grade(refuse, "NOT FOUND. The filing does not cover October 2024.")["full"] is True
    assert grade(refuse, "Total liabilities were $27,070 million.")["decided"] is False
    text = {"expected": "answer", "nuggets": ["Growth was driven by Data Center demand"]}
    assert grade(text, "Growth came from Data Center.")["decided"] is False


def test_cascade_uses_program_only_for_safe_verdicts(monkeypatch):
    from rag_eval import capability as cap, llm
    calls = []

    def fake_chat(system, user, model=None, temperature=0.0):
        calls.append(system[:20])
        return {"points": ["covered"], "behaviour_ok": True, "invented": False, "reason": "model"}

    monkeypatch.setattr(llm, "chat_json", fake_chat)
    num = {"expected": "answer", "question": "q", "nuggets": ["Inventories (AT_2024-07-28): $6,675 million"]}
    assert cap.grade_answer(num, "Inventories were $6,675 million.", "cascade")["graded_by"] == "program"
    refused = cap.grade_answer(num, "NOT FOUND. Not available.", "cascade")
    assert refused["graded_by"] == "program" and refused["behaviour_ok"] is False
    assert calls == []
    # A missing figure may be an equivalent wording, so the model decides.
    assert cap.grade_answer(num, "Inventories were about $6.7 thousand million.", "cascade")["graded_by"] in ("program", "model")
    assert cap.grade_answer(num, "Inventories were $5,282 million.", "cascade")["graded_by"] == "model"
    assert cap.grade_answer(num, "Inventories were $6,675 million.", "model")["graded_by"] == "model"
    # Context recall: figures are checked in the passage text without a model.
    assert cap.context_recall(num["nuggets"], "[c1] Inventories | 6,675 | 5,282", "cascade") == (1.0, "program")
    assert cap.context_recall(["Growth was driven by demand"], "[c1] text", "cascade")[1] == "model"


def test_change_needs_both_end_values():
    # A wrong current value with the right change copied from the table is not covered.
    nugget = "increased from $6,728 million to $18,848 million (+12,120, +180%)"
    wrong = answer_figures("Operating income rose from $6,728 million to $22,052 million, up 12,120 or 180%.")
    right = answer_figures("It rose from $6.7 billion to $18.8 billion.")
    assert point(nugget, wrong) == "missing"
    assert point(nugget, right) == "covered"
