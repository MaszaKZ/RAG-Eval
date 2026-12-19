"""The test on an unseen filing: the saved rows give the reported numbers, and places are drawn fairly."""
import importlib.util
from pathlib import Path

import pytest

from rag_eval import located

ROOT = Path(__file__).resolve().parent.parent


def test_the_saved_rows_give_the_reported_numbers():
    spec = importlib.util.spec_from_file_location("unseen_report", ROOT / "scripts/unseen_report.py")
    report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(report)
    out, items = report.results()
    one = [i for i in items if not items[i]["wide"]]
    got = {s: [sum(out[s][i][k] for i in one) for k in ("found", "right", "accepted", "contradicted")] for s in out}
    assert len(one) == 81 and got == {"baseline": [43, 41, 40, 36], "improved": [80, 81, 80, 0]}
    agree = sum(out[s][i]["right"] == out[s][i]["accepted"] for s in out for i in items)
    assert (agree, 2 * len(items)) == (177, 180)


def test_a_place_is_compared_with_known_filings_by_its_runs_of_words():
    known = located._runs("We believe that our existing cash balances will be sufficient to meet our needs.")
    same = located._runs("we believe that our existing CASH balances, will be sufficient")
    assert same and same <= known
    assert not located._runs("Revenue for the quarter was up a lot from a year ago.") & known


def test_places_are_not_drawn_on_the_assignments_filing():
    with pytest.raises(SystemExit):
        located.unseen(43, [])
