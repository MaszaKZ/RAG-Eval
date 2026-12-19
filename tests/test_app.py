"""Offline tests of the debugging page and of the ways a question can be searched with."""
import http.client
import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_eval import app, config, llm, retrieve, sections  # noqa: E402


class Base:
    name = "dense"

    def search(self, query, k):
        return [(f"c{n}", 0.9 - n / 10) for n in range(5)][:k]


class Picks:
    """Shows three passages, picks the second, reads the one after it as well."""
    name, base, ratio, max_picks, picks = "picked", Base(), 0.8, None, [("c1", 0.8)]
    hits, nearest = sections.Picked.hits, sections.Picked.nearest

    def candidates(self, q):
        return [self.base.search(q, 3)]

    def pick(self, q, cands):
        if isinstance(self.picks, Exception):
            raise self.picks
        return self.picks

    def around(self, hits):
        return hits + [("c2", 0.0)] if hits[0][0] == "c1" else hits


TEXTS = {"c0": "alpha", "c1": "beta 12", "c2": "gamma", "c3": "delta", "c4": "epsilon"}


def test_each_step_reports_what_it_kept():
    r = app.retrieve(Picks(), "q", 2, 5)
    assert [c for c, _ in r["shown"]] == ["c0", "c1", "c2"] and len(r["ranked"]) == 5 and r["looked_in"] is None
    assert [c for c, _ in r["picked"]] == ["c1"] and [c for c, _ in r["read"]] == ["c1", "c2"] and not r["note"]
    for nothing in ([], RuntimeError("down")):   # the same fallback as the system's own
        p = Picks()
        p.picks = nothing
        r = app.retrieve(p, "q", 2, 5)
        assert [c for c, _ in r["read"]] == ["c0", "c1"] and r["note"]


@pytest.mark.parametrize("anchor,where,words", [
    ("beta 12", "read", "Everything"), ("alpha", "not picked", "picking"),
    ("epsilon", "ranked too low", "ranks 5"), ("zeta", "not in the index", "parsing"),
    ("2", "not in the index", "parsing")])   # a figure counts whole: 2 is not in 12
def test_a_lost_fact_is_traced_to_the_step_that_lost_it(anchor, where, words):
    needed = app.facts({"anchors": [anchor]}, app.retrieve(Picks(), "q", 2, 5), TEXTS)
    assert needed[0]["where"] == where and words in app.verdict(needed, 3)


def test_the_page_matches_the_systems_own_search(monkeypatch):
    """What the page shows as read is what Picked.search reads."""
    s = object.__new__(sections.Picked)
    s.base, s.depth, s.max_picks, s.max_chunks, s.ratio = Base(), 3, None, 40, 0.8
    s.order, s.home, s.text = {f"c{n}": n for n in range(5)}, {"c1": [["c1", "c2"]]}, TEXTS
    for picks in ([2], []):
        monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"passages": picks})
        assert app.retrieve(s, "q", 2, 5)["read"] == s.search("q", 2)


def test_a_system_with_no_picking_step_is_not_said_to_have_picked():
    base = Base()
    base.search = lambda q, k: [("c0", 0.6), ("c1", 0.4)][:k]      # c1 is under the fixed cutoff of 0.5
    steps = app.retrieve(base, "q", 2, 5)
    assert steps["picked"] is None and [c for c, _ in steps["read"]] == ["c0"]
    needed = app.facts({"anchors": ["beta 12"]}, steps, TEXTS)
    assert needed[0]["where"] == "below the cutoff" and "cutoff" in app.verdict(needed, 2)


@pytest.mark.parametrize("anchor,text,found", [
    ("40", "a total of 1,400 and 40.5", False), ("40", "it was $40, and", True), ("7,466", "cost 7,466.", True),
    ("22", "22,574", False), ("Choice of Law", "12. choice of law", True)])
def test_a_figure_is_found_only_as_a_whole(anchor, text, found):
    from rag_eval import located
    assert app.holds(anchor, located._norm(text)) is found


def test_a_second_copy_cannot_share_the_port():
    from rag_eval.cli import Stop
    first = app.Server(("127.0.0.1", 0), None)
    try:
        asker = NS(by_id={}, retriever=None, k=5, preset="improved")
        with pytest.raises(Stop, match="cannot be used"):
            app.serve(asker, {"system": None}, None, first.server_address[1], browser=False)
    finally:
        first.server_close()


@pytest.fixture
def served():
    inspector = NS(info=lambda: {"ok": 1}, ask=lambda q, item, a, b: {"question": q, "item": item},
                   pdfs={"": Path(__file__), "k": Path(__file__).with_name("test_core.py"), "gone": Path("nothing.pdf")})
    server = ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = server.server_address[1]
    server.RequestHandlerClass = app.handler(inspector, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body, headers)
        r = c.getresponse()
        return r.status, r.read()
    yield call, port
    server.shutdown()
    server.server_close()


def test_the_page_answers_only_itself(served):
    call, port = served
    kind = {"Content-Type": "application/json"}
    ask = json.dumps({"question": " What  was it? ", "item": "q1"})
    assert call("GET", "/")[0] == 200 and call("GET", "/nothing")[0] == 404
    status, body = call("POST", "/api/ask", ask, **kind, Origin=f"http://127.0.0.1:{port}")
    assert status == 200 and json.loads(body) == {"question": "What was it?", "item": "q1"}
    assert call("POST", "/api/ask", ask, **kind, Origin="https://example.com")[0] == 403
    assert call("GET", "/api/info", Host="example.com")[0] == 403
    assert call("POST", "/api/ask", ask, **{"Content-Type": "text/plain"})[0] == 404
    assert call("POST", "/api/ask", json.dumps({"question": " "}), **kind)[0] == 400
    assert call("POST", "/api/ask", None, **kind, **{"Content-Length": "many"})[0] == 400
    assert call("GET", "/source.pdf")[1] == Path(__file__).read_bytes()
    assert call("GET", "/source.pdf?document=k")[1] == Path(__file__).with_name("test_core.py").read_bytes()
    for other in ("gone", "unknown", "..%2Fconfig.py"):      # nothing but the documents it was started with
        assert call("GET", f"/source.pdf?document={other}")[0] == 404


def test_a_question_can_be_searched_with_a_made_up_answer_or_reworded(monkeypatch):
    seen = []
    monkeypatch.setattr(retrieve, "translate", lambda q: q)
    monkeypatch.setattr(llm, "embed", lambda texts: seen.append(texts) or [[1.0, 0.0], [0.0, 2.0]][: len(texts)])
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"passage": "made up", "query": "reworded"})
    monkeypatch.setattr(config, "QUERY_FORM", "")
    assert retrieve.query_vector("q") == [1.0, 0.0]
    monkeypatch.setattr(config, "QUERY_FORM", "hyde")
    assert retrieve.query_vector("q") == pytest.approx([0.5 ** 0.5] * 2)   # both count alike, whatever their length
    monkeypatch.setattr(config, "QUERY_FORM", "rewrite")
    retrieve.query_vector("q")
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {})              # no usable reply: as asked
    retrieve.query_vector("q")
    assert seen == [["q"], ["q", "made up"], ["reworded"], ["q"]]


# -- several documents searched together --------------------------------------------------------------------
class Part:
    def search(self, query, k):
        return [(f"c{n}", 0.9 - n / 10) for n in range(4)][:k]


def together(monkeypatch, chosen, picks=(2,)):
    r = object.__new__(sections.PickedChosen)
    r.base = NS(parts={"a": Part(), "b": Part(), "c": Part()})
    r.depth, r.max_picks, r.max_chunks, r.ratio, r.home = 2, None, 40, 0.8, {}
    r.catalog, r.chosen, r._lock = {x: x for x in "abc"}, {}, threading.Lock()
    ids = [f"{x}:c{n}" for x in "abc" for n in range(4)]
    r.order, r.text = {c: n for n, c in enumerate(ids)}, {c: c for c in ids}
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"documents": chosen, "passages": list(picks)})
    return r


def test_the_page_follows_a_question_through_several_documents(monkeypatch):
    r = app.retrieve(together(monkeypatch, ["a", "b"]), "q", 5, 4)
    assert r["looked_in"] == ["a", "b"] and [c for c, _ in r["shown"]] == ["a:c0", "a:c1", "b:c0", "b:c1"]
    assert [c for c, _ in r["picked"]] == ["a:c1", "b:c1"] == [c for c, _ in r["read"]]
    assert r["ranked"]["c:c3"] == (4, pytest.approx(0.6))           # a place in its own document
    texts = {c: "revenue 5" if c == "a:c1" else "revenue 6" if c in ("b:c3", "c:c0") else "other" for c in r["ranked"]}
    texts["c:c1"] = "revenue 7"
    got = app.facts({"needs": [{"show": f, "texts": ["revenue", f]} for f in "5867"]}, r, texts)
    assert [f["where"] for f in got] == ["read", "not in the index", "ranked too low", "document not looked in"]
    assert "ranks 1" in app.verdict(got[2:3], 2) and "choosing the documents" in app.verdict(got[3:], 2)


def test_a_citation_without_its_document_is_placed_only_when_one_passage_fits():
    by_id = dict.fromkeys(["a:c1", "a:c2", "b:c1", "b:c3"])
    assert app.cited(["a:c1", "c2", "c1", "c9", "a:c2"], by_id, ["a:c1", "a:c2", "b:c1"]) == (["a:c1", "a:c2"], 2)
    assert app.cited(None, by_id, []) == ([], 0)


def test_the_answers_passage_ids_become_pages_of_a_named_document():
    from rag_eval.cli import page_refs
    by_id = {"k:c0001": NS(page_start=3, page_end=3), "k:c0002": NS(page_start=4, page_end=5), "c0001": NS(page_start=9, page_end=9)}
    names = {"k": "10-K"}
    assert page_refs("Up (k:c0001; k:c0001-k:c0002; k:c0001-c0002).", by_id, names) == "Up (10-K, p. 3; 10-K, pp. 3-5; 10-K, pp. 3-5)."
    assert page_refs("See c0001 and z:c0001.", by_id, names) == "See p. 9 and z:c0001."


def test_a_file_that_names_no_documents_is_said_so(tmp_path):
    from rag_eval.cli import Stop
    (tmp_path / "f.json").write_text("{}", encoding="utf-8")
    for name in ("f.json", "none.json"):
        with pytest.raises(Stop, match="does not describe documents"):
            app.several(tmp_path / name)
