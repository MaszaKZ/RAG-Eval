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
    # Revenue 6 is first in c, which was not looked in, and fourth in b, which was.
    assert got[2]["rank"] == 4 and got[3]["rank"] is None and "ranks 4" in app.verdict(got[2:3], 2) and "choosing the documents" in app.verdict(got[3:], 2)


def test_a_citation_without_its_document_is_placed_only_when_one_passage_fits():
    read = ["a:c1", "a:c2", "b:c1"]
    assert app.cited(["a:c1", "c2", "c1", "c9", "a:c2"], read) == (["a:c1", "a:c2"], 2)
    assert app.cited(["b:c3", "c1"], ["c1", "c2"]) == (["c1"], 1)      # one that was not read is not counted as cited
    assert app.cited(None, []) == ([], 0)


def test_the_answers_passage_ids_become_pages_of_a_named_document():
    from rag_eval.cli import page_refs
    by_id = {"k:c0001": NS(page_start=3, page_end=3), "k:c0002": NS(page_start=4, page_end=5), "q:c0001": NS(page_start=7, page_end=7)}
    names = {"k": "10-K"}
    assert page_refs("Up (k:c0001; k:c0001-k:c0002; k:c0001-c0002).", by_id, names) == "Up (10-K, p. 3; 10-K, pp. 3-5; 10-K, pp. 3-5)."
    read = ["k:c0001", "k:c0002", "q:c0001"]
    assert page_refs("(k:c0001, c0002)", by_id, names, read) == "(10-K, p. 3, 10-K, pp. 4-5)"
    for left in ("c0001", "c0009", "k:c0009"):                # in two documents, in none, not in the one it names
        assert page_refs(f"See {left}.", by_id, names, read) == f"See {left}."
    assert page_refs("Source:c0001", {"c0001": NS(page_start=9, page_end=9)}) == "Source:p. 9"


def in_sections(monkeypatch, chosen=("a", "b")):
    """The same three documents, in which the third passage of a belongs to the section of the second."""
    r = together(monkeypatch, list(chosen))
    r.entries = [["a:c1", "a:c2"]]
    r.home = {c: [r.entries[0]] for c in r.entries[0]}
    return r


def test_a_question_to_several_documents_is_answered_from_what_the_system_itself_reads(monkeypatch):
    r, given = in_sections(monkeypatch), []
    by_id = {c: NS(text=f"text {c[0]}{c[-1]}", page_start=n, page_end=n) for n, c in enumerate(r.order, 1)}
    documents = [{"label": x, "name": f"Report {x.upper()}", "dir": x, "pdf": __file__ if x == "a" else "gone.pdf"} for x in "abc"]
    questions = [{"id": "1", "question": "q", "group": "G", "needs": [{"show": "a2", "texts": ["a2"]}, {"show": "c0", "texts": ["c0"]}]},
                 {"id": "2", "question": "plain", "group": "G"}]
    monkeypatch.setattr(app, "spent", lambda: (0, 0.0))
    monkeypatch.setattr(app, "answer", lambda q, found, *a, **k: given.append(found.search(q, 5)) or {
        "found": True, "answer": "Up (a:c0001, c1).", "citations": ["c2", "c1", "c:c0"]})
    page = app.Inspector(NS(by_id=by_id, retriever=r, k=5, preset="improved"), {"system": None}, documents=documents, questions=questions)
    assert page.info()["pdfs"] == ["a"] and [q["id"] for q in page.info()["questions"]] == ["1", "2"]
    got = page.ask("q", "1")
    read = ["a:c1", "a:c2", "b:c1"]                      # c2 for its section, nothing from c
    assert [c for c, _ in given[0]] == read == [c for c, _ in r.search("q", 5)]
    assert sorted(p["id"] for p in got["passages"] if p["read"]) == read and got["looked_in"] == ["Report A", "Report B"]
    assert [p["id"] for p in got["passages"] if p["cited"]] == ["a:c2"] and got["counts"]["cited"] == 1
    assert got["note"].startswith("2 of the answer's citations could not be matched")     # in two of them; not read
    assert [f["where"] for f in got["needed"]] == ["read", "document not looked in"] and "choosing" in got["verdict"]
    plain = page.ask("plain", "2")                       # a question that came without what it needs
    assert plain["needed"] == [] and plain["verdict"] == "" and plain["answer"]


def test_the_page_says_when_no_document_could_be_chosen(monkeypatch):
    for chosen in ([], ["nothing like it"]):
        r = app.retrieve(in_sections(monkeypatch, chosen), "q", 5, 4)
        assert r["looked_in"] == ["a", "b", "c"] and "No document could be chosen" in r["note"]
    assert not app.retrieve(in_sections(monkeypatch), "q", 5, 4)["note"]


def test_with_one_document_the_page_offers_its_pdf(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PDF_PATH", Path(__file__))
    monkeypatch.setattr(app, "spent", lambda: (0, 0.0))
    monkeypatch.setattr(app, "answer", lambda *a, **k: {"found": True, "answer": "It is 12 (c0001).", "citations": ["c1", "c4"]})
    by_id = {c: NS(text=t, page_start=1, page_end=1) for c, t in TEXTS.items()}
    page = app.Inspector(NS(by_id=by_id, retriever=Picks(), k=2, preset="improved"), {"system": None}, questions=[])
    assert page.info()["pdfs"] == [""] and page.pdfs[""] == Path(__file__)
    got = page.ask("q")
    assert got["counts"] == {"all": 5, "shown": 3, "picked": 1, "read": 2, "cited": 1} and got["note"].startswith("1 of the answer's")


DOC = {"label": "a", "name": "A", "dir": "a"}


@pytest.mark.parametrize("spec,says", [
    ({"documents": [DOC]}, "description"), ({"description": "d", "documents": []}, "list of .documents"),
    ({"description": "d", "documents": [{"label": "a", "dir": "a"}]}, "document 1 needs"),
    ({"description": "d", "documents": [DOC, DOC]}, "'a' is there twice"),
    ({"description": "d", "documents": [{**DOC, "label": "10-K"}]}, "only letters"),
    ({"description": "d", "documents": [DOC], "questions": [{"question": "q"}]}, "question 1 needs"),
    ({"description": "d", "documents": [DOC], "questions": [{"id": "1", "question": "q", "needs": [{"show": "x"}]}]}, "needs.*question 1"),
    ({"description": "d", "documents": [DOC], "questions": [{"id": "1", "question": "q", "anchors": "5"}]}, "anchors")])
def test_a_documents_file_that_lacks_something_is_refused_before_anything_is_asked(tmp_path, spec, says):
    (tmp_path / "f.json").write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(app.Stop, match=says):
        app.several(tmp_path / "f.json")


def test_documents_are_searched_by_choosing_first_and_an_unbuilt_one_is_left_alone(tmp_path, monkeypatch):
    from rag_eval.ingest import chunks_path
    spec = {"description": "both", "documents": [{**DOC, "dir": str(tmp_path / x), "label": x, "pdf": f"{x}.pdf"} for x in "ab"],
            "questions": [{"id": "1", "question": "q"}]}
    (tmp_path / "f.json").write_text(json.dumps(spec), encoding="utf-8")
    (tmp_path / "a" / "chroma").mkdir(parents=True)
    (tmp_path / "a" / chunks_path(config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS).name).write_text("", encoding="utf-8")
    with pytest.raises(app.Stop, match=r'--pdf "b.pdf" --data-dir .* build'):
        app.several(tmp_path / "f.json")
    assert not (tmp_path / "b").exists()
    (tmp_path / "a").rename(tmp_path / "b")
    spec["documents"] = spec["documents"][1:]
    (tmp_path / "f.json").write_text(json.dumps(spec), encoding="utf-8")
    how = {}
    monkeypatch.setattr(config, "DOC_DESCRIPTION", config.DOC_DESCRIPTION)
    monkeypatch.setattr(retrieve, "Multi", lambda dirs: NS(chunks={}, dirs=dirs))
    monkeypatch.setattr(sections, "picked_over", lambda multi, dirs, **k: how.update(k) or "retriever")
    asker, documents, questions = app.several(tmp_path / "f.json")
    assert how == {"chosen": True} and asker.retriever == "retriever" and config.DOC_DESCRIPTION == "both"
    assert questions == [{"group": "Questions", "id": "1", "question": "q"}]


def test_a_file_that_names_no_documents_is_said_so(tmp_path):
    from rag_eval.cli import Stop
    (tmp_path / "f.json").write_text("{}", encoding="utf-8")
    for name in ("f.json", "none.json"):
        with pytest.raises(Stop, match="does not describe documents"):
            app.several(tmp_path / name)
