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

from rag_eval import app, config, llm, retrieve  # noqa: E402


class Base:
    name = "dense"

    def search(self, query, k):
        return [(f"c{n}", 0.9 - n / 10) for n in range(5)][:k]


class Picks:
    """Shows three passages, picks the second, reads the one after it as well."""
    name, base, ratio, max_picks, picks = "picked", Base(), 0.8, None, [("c1", 0.8)]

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
    assert [c for c, _ in r["shown"]] == ["c0", "c1", "c2"] and len(r["ranking"]) == 5
    assert [c for c, _ in r["picked"]] == ["c1"] and [c for c, _ in r["read"]] == ["c1", "c2"] and not r["note"]
    for nothing in ([], RuntimeError("down")):   # the same fallback as the system's own
        p = Picks()
        p.picks = nothing
        r = app.retrieve(p, "q", 2, 5)
        assert [c for c, _ in r["read"]] == ["c0", "c1"] and r["note"]


@pytest.mark.parametrize("anchor,where,words", [
    ("beta 12", "read", "Everything"), ("alpha", "not picked", "picking"),
    ("epsilon", "ranked too low", "ranks 5"), ("zeta", "not in the index", "parsing")])
def test_a_lost_fact_is_traced_to_the_step_that_lost_it(anchor, where, words):
    needed = app.facts({"anchors": [anchor]}, app.retrieve(Picks(), "q", 2, 5), TEXTS)
    assert needed[0]["where"] == where and words in app.verdict(needed, 3)


def test_the_page_matches_the_systems_own_search(monkeypatch):
    """What the page shows as read is what Picked.search reads."""
    from rag_eval import sections
    s = object.__new__(sections.Picked)
    s.base, s.depth, s.max_picks, s.max_chunks, s.ratio = Base(), 3, None, 40, 0.8
    s.order, s.home, s.text = {f"c{n}": n for n in range(5)}, {"c1": [["c1", "c2"]]}, TEXTS
    for picks in ([2], []):
        monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"passages": picks})
        assert app.retrieve(s, "q", 2, 5)["read"] == s.search("q", 2)


@pytest.fixture
def served():
    inspector = NS(info=lambda: {"ok": 1}, ask=lambda q, item, a, b: {"question": q, "item": item})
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
