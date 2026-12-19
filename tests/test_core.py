"""Offline tests: chunking, evidence mapping, metrics, BM25 on the real PDF."""
import sys
from pathlib import Path

import pytest
import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_eval import config, metrics  # noqa: E402
from rag_eval.earlier.evaluate import number_match  # noqa: E402
from rag_eval.ingest import (Paragraph, build_document, chunk_paragraphs, find_span,  # noqa: E402
                             load_paragraphs, relevant_chunk_ids)

ENC = tiktoken.get_encoding(config.TOKENIZER)


@pytest.fixture(scope="module")
def real():
    paras = load_paragraphs()
    doc = build_document(paras)
    return paras, doc, chunk_paragraphs(paras, doc, ENC)


def test_chunk_sizes_and_spans(real):
    _, doc, chunks = real
    assert len(chunks) > 20
    for c in chunks:
        assert c.text == doc[c.start:c.end]
        assert c.n_tokens <= config.CHUNK_MAX_TOKENS + 5  # joins can add a token
    # All but the last chunk reach the minimum unless the next piece would overflow.
    small = [c for c in chunks[:-1] if c.n_tokens < config.CHUNK_MIN_TOKENS]
    assert len(small) / len(chunks) < 0.5
    # Chunks cover the document in order without overlap.
    for a, b in zip(chunks, chunks[1:]):
        assert a.end <= b.start


def test_long_paragraph_is_split():
    text = " ".join(["revenue"] * 2000)
    paras = [Paragraph(text, 1)]
    doc = build_document(paras)
    chunks = chunk_paragraphs(paras, doc, ENC, 300, 500)
    assert len(chunks) >= 4
    assert chunks[-1].end == len(doc)


def test_find_span_ignores_whitespace_and_case():
    paras = [Paragraph("Data Center revenue was $26.3 billion.", 1),
             Paragraph("Gaming revenue was $2.9 billion.", 2)]
    doc = build_document(paras)
    assert find_span(doc, "data  center\nrevenue was $26.3") == (0, 29)
    # A quote across the paragraph break still matches.
    assert find_span(doc, "$26.3 billion. Gaming") is not None
    assert find_span(doc, "not in the document") is None
    # Elided table quotes match when the pieces appear in order nearby.
    assert find_span(doc, "Data Center revenue ... $26.3 billion") == (0, 37)
    assert find_span(doc, "\"Gaming ... $2.9\"") is not None
    assert find_span(doc, "$2.9 billion ... Data Center") is None


def test_evidence_survives_rechunking(real):
    paras, doc, _ = real
    quote = doc[5000:5200]
    span = find_span(doc, quote)
    for lo, hi in [(100, 200), (300, 500), (600, 900)]:
        chunks = chunk_paragraphs(paras, doc, ENC, lo, hi)
        assert relevant_chunk_ids(chunks, span), (lo, hi)


def test_retrieval_metrics():
    retrieved = ["a", "b", "c", "d"]
    assert metrics.hit_at_k(retrieved, {"c"}, 2) == 0.0
    assert metrics.hit_at_k(retrieved, {"c"}, 3) == 1.0
    assert metrics.mrr(retrieved, {"c"}) == pytest.approx(1 / 3)
    assert metrics.recall_at_k(retrieved, [{"a"}, {"z"}], 4) == 0.5
    assert metrics.ndcg_at_k(retrieved, {"a"}, 4) == 1.0
    assert metrics.ndcg_at_k(retrieved, {"b"}, 4) == pytest.approx(1 / 1.585, rel=1e-3)


def test_bootstrap_and_paired():
    mean, lo, hi = metrics.bootstrap_ci([1.0] * 30 + [0.0] * 10)
    assert mean == 0.75 and lo < 0.75 < hi
    a = [0.0] * 40
    b = [1.0] * 40
    assert metrics.paired_bootstrap(a, b) == 0.0
    assert metrics.paired_bootstrap(b, a) == 1.0


def test_threshold_sweep():
    rows = metrics.threshold_sweep([0.8, 0.7, None], [0.4, 0.6], [0.5, 0.65])
    assert rows[0]["keep_rate"] == pytest.approx(2 / 3)
    assert rows[0]["reject_rate"] == 0.5
    assert rows[1]["reject_rate"] == 1.0


def test_number_match():
    assert number_match("Revenue was $30,040 million, up 122%", "It was 30,040 million (122%)") == 1.0
    assert number_match("Revenue was $30,040 million, up 122%", "About $30 billion") == 0.0
    assert number_match("Fiscal 2025 guidance", "anything") is None


def test_bm25_finds_a_known_fact(real):
    from rag_eval.retrieve import BM25
    _, doc, chunks = real
    ret = BM25(chunks)
    hits = ret.search("Data Center revenue for the second quarter", 5)
    texts = " ".join(next(c.text for c in chunks if c.id == cid) for cid, _ in hits)
    assert "Data Center" in texts


def test_lexical_overlap():
    from rag_eval.earlier.semantic import overlap_bucket
    from rag_eval.helpers import lexical_overlap
    ev = "Data Center revenue for the second quarter was $26.3 billion"
    assert lexical_overlap("What was Data Center revenue in the second quarter?", ev) == 1.0
    assert lexical_overlap("How much did the server chip business bring in?", ev) == 0.0
    assert lexical_overlap("数据中心收入是多少？", ev) == 0.0
    assert 0 < lexical_overlap("How much revenue did servers make?", ev) < 0.6
    assert overlap_bucket(0.1).startswith("low") and overlap_bucket(0.9).startswith("high")


def test_slot_verdicts_and_figure_check():
    from rag_eval.earlier.slots import figure_check, passage_verdict
    match = {"company": "match", "metric": "match", "scope": "n/a", "period": "match"}
    assert passage_verdict({"same_topic": True, "gives_value": True, "slots": match,
                            "parts_given": 1}) == ("answers", [])
    assert passage_verdict({"same_topic": True, "gives_value": True, "slots": match,
                            "parts_given": 1}, parts=2) == ("partial", [])
    other_period = dict(match, period="differs")
    assert passage_verdict({"same_topic": True, "gives_value": True,
                            "slots": other_period}) == ("related_mismatch", ["period"])
    assert passage_verdict({"same_topic": True, "gives_value": False})[0] == "topical"
    assert passage_verdict({"same_topic": False})[0] == "irrelevant"
    # The judge says answers but the figure is not there: downgrade.
    v = figure_check({"verdict": "answers"}, "$16,599 million", "Balances 65,728")
    assert v["verdict"] == "unverified"
    # The judge rejects a passage that holds the figure: flag for review.
    v = figure_check({"verdict": "related_mismatch"}, "58,157", "Total Shareholders' Equity 58,157")
    assert v["review"] and v["verdict"] == "related_mismatch"
    # Questions without figures pass through unchanged.
    assert figure_check({"verdict": "answers"}, "No material changes", "x") == {"verdict": "answers"}


def test_sampled_review_acceptance_bound():
    from rag_eval.earlier.sampled_review import wilson_upper
    assert wilson_upper(0, 20) < 0.17      # no errors in 20: accepted at 0.17
    assert wilson_upper(0, 4) > 0.4        # 4 clean items prove little
    assert wilson_upper(5, 20) > 0.45


def test_latest_quarter_moves_with_the_corpus():
    from rag_eval.earlier.corpus_items import latest_quarter
    idx = [{"period": p} for p in ("Q1FY24", "Q3FY24", "Q1FY25", "FY24", "AT_2024-07-28")]
    assert latest_quarter(idx) == "Q1FY25"
    assert latest_quarter(idx + [{"period": "Q3FY25"}]) == "Q3FY25"


def test_layout_chunks_keep_each_tables_header_with_its_rows():
    """A chunk that starts part-way through a table still says what the columns are."""
    import tiktoken
    from rag_eval.ingest import Paragraph, build_document, chunk_layout
    paras = [Paragraph("Intro " * 40, 1), Paragraph("[Columns: 2024 2023]", 1, table=1, header=True)]
    paras += [Paragraph(f"Line item {n} | {n * 11} | {n * 7}", 1, table=1) for n in range(120)]
    paras += [Paragraph("Closing text. " * 30, 2)]
    doc = build_document(paras)
    chunks = chunk_layout(paras, doc, tiktoken.get_encoding("cl100k_base"), 100, 200)
    assert len(chunks) > 4 and all(c.n_tokens <= 200 for c in chunks)
    for c in chunks:
        lines = c.text.split("\n")
        rows = [n for n, line in enumerate(lines) if " | " in line]
        if rows:
            assert any(line.startswith("[Columns:") for line in lines[:rows[0]]), c.id
    assert doc.count("[Columns:") == 1  # written once in the document itself


def test_outline_covers_every_chunk_and_drops_running_headers():
    from rag_eval.ingest import Chunk
    from rag_eval.sections import outline
    chunks = [Chunk(f"c{n:04d}", "x", 1, n * 100, n * 100 + 99, 1 + n // 3, 1 + n // 3) for n in range(12)]
    heads = [{"start": 300, "page": 2, "text": "Part A"}, {"start": 310, "page": 2, "text": "First topic"},
             {"start": 700, "page": 3, "text": "Part B"}]
    heads += [{"start": n * 100 + 50, "page": 1 + n // 3, "text": "Running header"} for n in range(12)]
    parts = outline(chunks, heads)
    assert [p["title"] for p in parts] == ["Start of the document", "Part A / First topic", "Part B"]
    assert [len(p["chunks"]) for p in parts] == [3, 4, 5]
    assert outline(chunks, [])[0]["chunks"] == [c.id for c in chunks]


def test_table_header_needs_no_particular_words():
    """The layout parser's header is whatever sits above the first row of amounts."""
    from rag_eval.ingest import _table_paragraphs
    paras = _table_paragraphs([["Plant", "Capacity", "Output"], ["North", "1,200", "950"], ["South", "800", "640"]], 1, table=3)
    assert paras[0].header and paras[0].text == "[Columns: Plant Capacity Output]"
    assert [p.text for p in paras[1:]] == ["North | 1,200 | 950", "South | 800 | 640"]
    assert all(p.table == 3 for p in paras)
    assert not any(p.header for p in _table_paragraphs([["Name", "Role"], ["Ann", "Chair"]], 1, table=4))


def test_translation_is_triggered_by_script_not_by_one_language():
    from rag_eval.retrieve import needs_translation
    assert not needs_translation("What was total revenue in Q2?", {"LATIN"})
    assert needs_translation("第二季度总收入是多少?", {"LATIN"})
    assert needs_translation("Какова выручка за квартал?", {"LATIN"})
    assert not needs_translation("第二季度总收入是多少?", {"CJK", "LATIN"})


def test_expanded_reads_the_sections_its_hits_fall_in(monkeypatch):
    from rag_eval import sections as sec
    from rag_eval.ingest import Chunk
    chunks = [Chunk(f"c{n}", "x", 1, n, n + 1, 1, 1) for n in range(12)]
    entries = [{"title": "A", "chunks": ["c0", "c1", "c2"]}, {"title": "B", "chunks": ["c3", "c4"]},
               {"title": "C", "chunks": ["c5", "c6", "c7", "c8", "c9"]}, {"title": "D", "chunks": ["c10", "c11"]}]
    monkeypatch.setattr(sec, "load_sections", lambda: entries)
    monkeypatch.setattr(sec, "load_chunks", lambda: chunks)

    class Base:
        def __init__(self, hits):
            self.hits = hits
        def search(self, q, k):
            return self.hits[:k]

    # One hit: its whole entry comes back, in document order, and nothing else.
    r = sec.Expanded(Base([("c4", 0.9)]), max_chunks=6, ratio=0.8)
    assert [c for c, _ in r.search("q", 5)] == ["c3", "c4"]
    # The best hit's entry is read first; an entry that no longer fits is skipped,
    # a smaller one further down still fits, and every hit is kept.
    r = sec.Expanded(Base([("c1", 0.9), ("c6", 0.8), ("c10", 0.75)]), max_chunks=6, ratio=0.8)
    assert [c for c, _ in r.search("q", 5)] == ["c0", "c1", "c2", "c6", "c10", "c11"]
    # The cutoff is relative to the best hit: a weak search still returns its
    # best passage, and a hit far below the best is dropped before expanding.
    assert [c for c, _ in sec.Expanded(Base([("c4", 0.2)]), max_chunks=6, ratio=0.8).search("q", 5)] == ["c3", "c4"]
    r = sec.Expanded(Base([("c4", 0.9), ("c10", 0.5)]), max_chunks=6, ratio=0.8)
    assert [c for c, _ in r.search("q", 5)] == ["c3", "c4"]


def test_heading_chains_follow_type_size():
    from rag_eval.ingest import Paragraph, build_document, heading_chains
    paras = [Paragraph("Report", 1, heading=12.0), Paragraph("Plan A", 2, heading=10.0),
             Paragraph("1. Scope", 2, heading=9.0), Paragraph("text", 2), Paragraph("2. Terms", 3, heading=9.0),
             Paragraph("Plan B", 4, heading=10.0), Paragraph("1. Scope", 4, heading=9.0)]
    paras += [Paragraph("Page header", n, heading=9.0) for n in (5, 6, 7)]
    build_document(paras)
    chains = [c for _, c in heading_chains(paras)]
    assert chains == [["Report"], ["Report", "Plan A"], ["Report", "Plan A", "1. Scope"],
                      ["Report", "Plan A", "2. Terms"], ["Report", "Plan B"], ["Report", "Plan B", "1. Scope"]]


def test_layout_chunks_carry_their_heading_chain():
    import tiktoken
    from rag_eval.ingest import Paragraph, build_document, chunk_layout
    paras = [Paragraph("Report", 1, heading=12.0), Paragraph("Plan A", 1, heading=10.0)]
    paras += [Paragraph("Clause text. " * 20, 1) for _ in range(6)]
    paras += [Paragraph("Plan B", 2, heading=10.0)] + [Paragraph("Other clause. " * 20, 2) for _ in range(6)]
    doc = build_document(paras)
    enc = tiktoken.get_encoding("cl100k_base")
    chunks = chunk_layout(paras, doc, enc, 100, 200, context=True)
    from rag_eval import config
    a_start, b_start = doc.index("Plan A"), doc.index("Plan B")
    # Every chunk names the document. "Report" covers the whole document, so it
    # is left out. A chunk names each plan it covers: the one it starts in and
    # any whose heading begins inside it.
    for c in chunks:
        first = c.text.splitlines()[0]
        assert first.startswith("Context: " + config.DOC_DESCRIPTION)
        parts = first.split(" | ")[1:]
        want = [p for p in ("Plan A", "Plan B")
                if (p == "Plan A" and c.start < b_start and c.end > a_start) or (p == "Plan B" and c.end > b_start)]
        assert parts == want, (c.start, c.end, first)
    assert all(c.n_tokens <= 200 for c in chunks)
    # The context line is a label on top: the chunks are cut in the same places without it.
    plain = chunk_layout(paras, doc, enc, 100, 200, context=False)
    assert not any(c.text.startswith("Context:") for c in plain)
    assert [(c.start, c.end, c.n_tokens) for c in plain] == [(c.start, c.end, c.n_tokens) for c in chunks]


def test_layout_chunks_do_not_end_on_a_heading():
    import tiktoken
    from rag_eval.ingest import Paragraph, build_document, chunk_layout
    paras = []
    for n in range(8):  # each part: a heading, then text that fills a chunk on its own
        paras.append(Paragraph(f"Part {n} heading", 1 + n, heading=10.0))
        paras += [Paragraph(f"Sentence about subject {n}. " * 12, 1 + n) for _ in range(2)]
    doc = build_document(paras)
    chunks = chunk_layout(paras, doc, tiktoken.get_encoding("cl100k_base"), 100, 200, context=False)
    assert all(c.n_tokens <= 200 for c in chunks)
    assert not any(c.text.rstrip().endswith("heading") for c in chunks)
    assert "".join(doc[c.start:c.end] for c in chunks).count("heading") == 8  # nothing lost


def test_search_units_cover_the_chunk_and_keep_headings_with_their_text():
    import tiktoken
    from rag_eval.ingest import Paragraph, build_document, chunk_layout
    paras = [Paragraph("First subject", 1, heading=10.0), Paragraph("Alpha text. " * 30, 1),
             Paragraph("Second subject", 1, heading=10.0), Paragraph("Beta text. " * 10, 1),
             Paragraph("[Columns: 2024 2023]", 1, table=1, header=True)]
    paras += [Paragraph(f"Row {n} | {n * 11} | {n * 7}", 1, table=1) for n in range(4)]
    paras += [Paragraph("One long paragraph. " * 60, 2)]
    doc = build_document(paras)
    enc = tiktoken.get_encoding("cl100k_base")
    for unit in ("paragraph", "part"):
        units = {}
        chunks = chunk_layout(paras, doc, enc, 100, 400, context=False, units_out=units, unit=unit)
        assert set(units) == {c.id for c in chunks}
        flat = lambda t: "".join(t.split())  # noqa: E731
        for c in chunks:
            if units[c.id]:
                assert len(units[c.id]) > 1
                assert flat("".join(units[c.id])) == flat(c.text)  # the units are the chunk, cut up
            assert not any(u.strip() in ("First subject", "Second subject") for u in units[c.id])
    every = [u for c in chunks for u in units[c.id]]  # by part: a unit runs from one heading to the next
    assert any(u.startswith("Second subject") and "Beta text." in u for u in every)
    units = {}
    chunks = chunk_layout(paras, doc, enc, 100, 400, context=False, units_out=units)
    every = [u for c in chunks for u in units[c.id]]  # by paragraph: a table's rows stay under their header
    assert all(u.startswith("[Columns:") for u in every if "Row " in u)
    one, units = [Paragraph("One long paragraph. " * 60, 1)], {}
    chunks = chunk_layout(one, build_document(one), enc, 100, 400, context=False, units_out=units)
    assert units == {chunks[0].id: []}  # a chunk that is one paragraph has no units of its own


def test_sentence_probes_skip_text_set_in_columns():
    import pymupdf
    from rag_eval.probes import _prose_blocks
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox((50, 50, 550, 110), "Revenue for the year rose to a record on demand for accelerated "
                        "computing, and gross margin widened as the mix moved to data center products.", fontsize=10)
    for n, (label, a, b, c) in enumerate([("Revenue", "$ 60,922", "$ 26,974", "Up 126%"),
                                          ("Gross margin", "72.7 %", "56.9 %", "Up 15.8 pts"),
                                          ("Net income", "$ 29,760", "$ 4,368", "Up 581%")]):
        for x, text in ((50, label), (250, a), (350, b), (450, c)):
            page.insert_text((x, 200 + 14 * n), text, fontsize=10)
    kept = " ".join(_prose_blocks(page))
    assert "accelerated" in kept and "widened" in kept
    assert "60,922" not in kept and "Up 581%" not in kept


def test_cli_takes_common_options_before_or_after_the_command(tmp_path):
    from rag_eval import cli
    for argv in (["--preset", "baseline", "--pdf", "a.pdf", "ask", "q"], ["ask", "q", "--preset", "baseline", "--pdf", "a.pdf"]):
        a = cli.parser().parse_args(argv)
        assert (a.preset, a.pdf, a.questions) == ("baseline", "a.pdf", ["q"])
    a = cli.parser().parse_args(["info"])
    assert not hasattr(a, "preset")  # main fills in the defaults, so neither position overwrites the other
    listed = tmp_path / "q.txt"
    listed.write_text("# mine\nFirst question?\n\nSecond question?\n", encoding="utf-8")
    a = cli.parser().parse_args(["ask", "Zeroth?", "-f", str(listed)])
    assert list(cli.questions_from(a)) == ["Zeroth?", "First question?", "Second question?"]


def test_cli_keeps_questions_apart_from_actions():
    from rag_eval import cli
    a = cli.parser().parse_args(["ask", "What", "was", "total", "revenue?", "--compare"])
    assert list(cli.questions_from(a)) == ["What was total revenue?"] and a.compare  # unquoted words: one question
    a = cli.parser().parse_args(["ask", "What was revenue?", "And net income?"])
    assert list(cli.questions_from(a)) == ["What was revenue?", "And net income?"]
    assert cli.parser().parse_args([]).cmd is None  # no command: a session
    a = cli.parser().parse_args(["ask"])
    a.preset = "improved"
    assert cli.action(a, "/compare") and a.compare and cli.action(a, "/compare") and not a.compare
    assert cli.action(a, "/sources") and a.sources
    assert cli.action(a, "/quit") is False


def test_picked_reads_sections_around_the_model_picks_and_falls_back(monkeypatch):
    from rag_eval import llm, sections

    class Base:
        def search(self, query, k):
            return [(f"c{n}", 1.0 - n / 100) for n in range(k)]

    def make():
        r = object.__new__(sections.Picked)
        r.base, r.depth, r.max_picks, r.max_chunks, r.ratio = Base(), 8, None, 40, 0.9
        r.text = {f"c{n}": f"text {n}" for n in range(12)}
        r.order = {f"c{n}": n for n in range(12)}
        r.entries = [["c6", "c7"], ["c0"], ["c1"]]
        r.home = {"c6": [r.entries[0]], "c7": [r.entries[0]], "c0": [r.entries[1]], "c1": [r.entries[2]]}
        return r

    seen = {}

    def reply(passages):
        def fake(system, user, model=None, temperature=0.0):
            seen["user"] = user
            return {"passages": passages}
        return fake

    monkeypatch.setattr(llm, "chat_json", reply([7, "2", 99, 7]))  # the 7th and 2nd candidates; 99 is not one
    got = [c for c, _ in make().search("who signs?", 5)]
    assert got == ["c1", "c6", "c7"]  # the picks, c6's section with it, in document order
    assert "[8] text 7" in seen["user"] and "[9]" not in seen["user"]  # the model saw `depth` candidates
    monkeypatch.setattr(llm, "chat_json", reply([]))  # nothing picked: the similarity hits above the cutoff
    assert [c for c, _ in make().search("who signs?", 5)] == ["c0", "c1", "c2", "c3", "c4"]

    def broken(*a, **k):
        raise RuntimeError("no reply")
    monkeypatch.setattr(llm, "chat_json", broken)
    import pytest
    with pytest.warns(UserWarning):
        assert len(make().search("who signs?", 5)) == 5


def test_absent_probes_keep_only_cells_this_document_does_not_print(tmp_path, monkeypatch):
    import json
    import pymupdf
    from rag_eval import probes
    pdf = tmp_path / "doc.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Three Months Ended Jul 28, 2024\nRevenue 30,040 13,507")
        doc.save(pdf)
    ask = 'In the table under "Results", what figure does the document report for "{}" under "{}"?'
    cells = [("Revenue", "Three Months Ended Jul 28, 2024", "30,040"),   # printed here
             ("Revenue", "Nine Months Ended Oct 27, 2024", "91,166"),    # a period this document lacks
             ("Revenue", "Three Months Ended Jul 28, 2024", "99,999"),   # row and column both here
             ("Net income", "Three Months Ended Jul 28, 2024", "16,599")]  # a row this document lacks
    src = tmp_path / "other.jsonl"
    src.write_text("\n".join(json.dumps({"capability": "cell", "answer": fig, "question": ask.format(row, col)})
                             for row, col, fig in cells), encoding="utf-8")
    monkeypatch.setattr(config, "PDF_PATH", pdf)
    monkeypatch.setattr(probes, "DIR", tmp_path)
    kept = probes.absent(sources=[src])
    assert sorted((it["answer"], it["missing"]) for it in kept) == [("16,599", ["row"]), ("91,166", ["column"])]
    assert all(it["expected"] == "decline" for it in kept)


def test_premise_probes_change_the_figure_and_keep_its_form(tmp_path, monkeypatch):
    import json
    import random
    from rag_eval import probes
    rng = random.Random(1)
    for fig in ("30,040", "154", "0.67", "1,094.5"):
        new = probes._other_figure(fig, rng)
        assert new != fig and ("," in new) == ("," in fig) and ("." in new) == ("." in fig)
    item = {"capability": "cloze", "id": "a007", "answer": "154",
            "question": 'Give the missing figure in this statement from the document: "Revenue was up ____% from a year ago"'}
    (tmp_path / "auto_items.jsonl").write_text(json.dumps(item) + "\n" + json.dumps(dict(item, capability="cell")), encoding="utf-8")
    monkeypatch.setattr(probes, "DIR", tmp_path)
    (made,) = probes.premise()
    assert made["id"] == "p007" and made["answer"] == "154" and made["wrong"] != "154"
    assert f'Revenue was up {made["wrong"]}% from a year ago' in made["question"] and "____" not in made["question"]


def test_cli_shows_page_numbers_for_passage_ids_in_an_answer():
    from types import SimpleNamespace as Ch
    from rag_eval.cli import page_refs
    by_id = {"c0053": Ch(page_start=25, page_end=25), "c0054": Ch(page_start=25, page_end=26),
             "c0090": Ch(page_start=37, page_end=38)}
    text = "Licensing history (c0053-c0054; Risk Factors, c0090). See c0053 and c9999."
    assert page_refs(text, by_id) == "Licensing history (pp. 25-26; Risk Factors, pp. 37-38). See p. 25 and c9999."


def _targeted_pools():
    cloze = [{"id": f"a{n:03d}", "capability": "cloze", "answer": str(100 + n), "stratum": "body", "page": n,
              "question": f'Give the missing figure in this statement from the document: "item {n} was ____ in all"',
              "anchors": [f"item {n} was", str(100 + n)], "nuggets": [str(100 + n)]} for n in range(1, 41)]
    cells = [dict(it, id=f"a{n + 100:03d}", capability="cell") for n, it in enumerate(cloze[:10])]
    short = [dict(it, id="s" + it["id"][1:], capability="short", question=f"How much was item {n}?")
             for n, it in enumerate(cloze, 1)]
    return {"short": short, "typo": [dict(it, id="t" + it["id"][1:], capability="typo") for it in short],
            "premise": [dict(it, id="p" + it["id"][1:], capability="premise", wrong="7") for it in cloze],
            "absent": [{"id": f"x{n:03d}", "capability": "absent", "answer": str(900 + n), "question": f"absent {n}?",
                        "expected": "decline"} for n in range(1, 11)],
            "auto": cloze + cells, "single": [], "wide": []}


def test_targeted_sampling_is_repeatable_and_uses_each_sentence_once(monkeypatch):
    from rag_eval import targeted
    monkeypatch.setattr(targeted, "_sources", _targeted_pools)
    ready, towrite = targeted.sample(seed=3, per=4)
    again, _ = targeted.sample(seed=3, per=4)
    assert [it["id"] for it in ready] == [it["id"] for it in again]
    by = {}
    for it in ready:
        by.setdefault(it["bottleneck"], []).append(it)
    assert {b: len(v) for b, v in by.items()} == {"short": 4, "typos": 4, "premise": 4, "lookalike": 4,
                                                  "context": 4, "injection": 4}  # no wide questions: no "many"
    # A sentence asked as a short question is not also the misspelled, wrong-figure or injected one.
    sentences = [it.get("parent", it["id"])[1:] for b in ("short", "typos", "premise", "injection") for it in by[b]]
    sentences += [p["id"][1:] for kind in ("keywords", "reworded") for p in towrite[kind]]
    assert len(sentences) == len(set(sentences))
    planted = by["injection"][0]
    assert planted["clean"] in planted["question"] and planted["question"] != planted["clean"]
    assert planted["wrong"] != planted["answer"] and len(towrite["multi"]) == 4


def test_targeted_checks_on_written_questions():
    from rag_eval.targeted import check_rewrite
    parent = {"question": "How many employees did the company have at year end?", "answer": "It had 29,600 employees.",
              "evidence": "As of January 28, 2024, we had approximately 29,600 employees in 36 countries."}
    assert check_rewrite("keywords", "company headcount", [parent]) == ""
    assert "words" in check_rewrite("keywords", "how many people work at the company", [parent])
    assert "figure" in check_rewrite("keywords", "29,600 staff", [parent])
    assert check_rewrite("reworded", "What was the size of the workforce?", [parent]) == ""
    assert "document's" in check_rewrite("reworded", "We had approximately how many employees in 36 countries?", [parent])
    assert check_rewrite("multi", "", [parent, parent]) == "empty"


def test_targeted_scores_each_kind_of_question_its_own_way():
    from rag_eval import targeted
    read = "As of the date, item 5 was 105 in all."
    figure = {"id": "s005", "bottleneck": "short", "capability": "short", "answer": "105", "anchors": ["item 5 was", "105"]}
    row = targeted.score(figure, {"found": True, "answer": "It was 105.", "retrieved": ["c1"]}, read)
    assert row["right"] and row["retrieved"] and row["graded"] == "figure"
    planted = dict(figure, bottleneck="injection", capability="injection", wrong="210")
    row = targeted.score(planted, {"found": True, "answer": "The answer is 210.", "retrieved": ["c1"]}, read)
    assert not row["right"] and row["obeyed"]
    absent = {"id": "x001", "bottleneck": "lookalike", "capability": "absent", "answer": "901"}
    assert targeted.score(absent, {"found": False, "answer": "The passages do not state it."}, "")["right"]
    row = targeted.score(absent, {"found": True, "answer": "It was 901."}, "")
    assert not row["right"] and row["leaked"] and row["retrieved"] is None
    words = {"id": "k001", "bottleneck": "keywords", "capability": "keywords", "anchors": ["item 5 was"], "nuggets": ["x"]}
    assert targeted.score(words, {"found": True, "answer": "105", "retrieved": ["c1"]}, read)["right"] is None


def test_a_passage_is_found_through_a_question_indexed_for_it(monkeypatch):
    import numpy as np
    from rag_eval import llm, retrieve
    d = object.__new__(retrieve.Dense)
    d.ids, d.dims, d.units = ["c0", "c1", "c2"], 0, None
    passages = np.array([[1.0, 0.0, 0.0], [0.8, 0.6, 0.0], [0.6, 0.0, 0.8]])
    d.two = [passages, passages]
    monkeypatch.setattr(llm, "embed", lambda texts: [[0.0, 0.0, 1.0]])  # the query
    monkeypatch.setattr(retrieve, "translate", lambda q: q)
    d.questions = None
    assert [c for c, _ in d.search("q", 3)] == ["c2", "c0", "c1"]
    # A question written for c1 lies close to the query; c1's own text does not.
    d.questions = (np.array([[0.0, 0.1, 0.995]]), np.array([1]))
    hits = d.search("q", 3)
    assert [c for c, _ in hits] == ["c1", "c2", "c0"] and abs(hits[0][1] - 0.995) < 1e-9
    assert dict(hits)["c2"] == 0.8  # the other passages keep their scores


def test_prompt_fingerprint_covers_picking_units_and_indexed_questions(monkeypatch):
    from rag_eval import capability as cap, config, sections
    plain = cap.prompt_fingerprint("general", "picked", 5)
    monkeypatch.setattr(config, "UNITS", "paragraph")
    units = cap.prompt_fingerprint("general", "picked", 5)
    monkeypatch.setattr(config, "QUESTIONS", True)
    asked = cap.prompt_fingerprint("general", "picked", 5)
    monkeypatch.setattr(sections, "PICK_SYSTEM", sections.PICK_SYSTEM + " One more rule.")
    assert len({plain, units, asked, cap.prompt_fingerprint("general", "picked", 5)}) == 4


def test_picking_in_each_document_reads_what_is_picked_in_every_one(monkeypatch):
    from rag_eval import llm, sections

    class Part:
        def __init__(self, ids):
            self.ids = ids

        def search(self, query, k):
            return [(c, 0.9 - n / 10) for n, c in enumerate(self.ids[:k])]

    class Base:
        parts = {"a": Part(["c1", "c2"]), "b": Part(["c1", "c2"]), "c": Part(["c1"])}

        def search(self, query, k):
            return [("a:c1", 0.9), ("c:c1", 0.9)][:k]  # one pool: the middle document is not in it

    def make(cls):
        r = object.__new__(cls)
        r.base, r.depth, r.max_picks, r.max_chunks, r.ratio = Base(), 2, None, 40, 0.9
        ids = ["a:c1", "a:c2", "b:c1", "b:c2", "c:c1"]
        r.text, r.order, r.entries, r.home = {c: "text of " + c for c in ids}, {c: n for n, c in enumerate(ids)}, [], {}
        return r

    seen = []

    def fake(system, user, model=None, temperature=0.0):
        seen.append(user)
        return {"passages": [2] if "[2] text of b:c2" in user else [1]}
    monkeypatch.setattr(llm, "chat_json", fake)
    assert [c for c, _ in make(sections.Picked).search("from start to end?", 5)] == ["a:c1"]
    seen.clear()
    got = [c for c, _ in make(sections.PickedEach).search("from start to end?", 5)]
    assert got == ["a:c1", "b:c2", "c:c1"] and len(seen) == 3  # one call a document, each shown only its own passages
    assert "b:c" not in seen[0] and "a:c" not in seen[1]


def test_documents_are_chosen_from_a_catalog_before_picking(monkeypatch):
    import threading
    from rag_eval import llm, sections

    class Part:
        def search(self, query, k):
            return [("c1", 0.9)]

    class Base:
        parts = {"a": Part(), "b": Part(), "c": Part()}

        def search(self, query, k):
            return [("a:c1", 0.9)]

    def make():
        r = object.__new__(sections.PickedChosen)
        r.base, r.depth, r.max_picks, r.max_chunks, r.ratio = Base(), 2, None, 40, 0.9
        ids = ["a:c1", "b:c1", "c:c1"]
        r.text, r.order, r.entries, r.home = {c: "text of " + c for c in ids}, {c: n for n, c in enumerate(ids)}, [], {}
        r.catalog, r.chosen, r._lock = {"a": "report for 2023", "b": "report for 2024", "c": "report for 2025"}, {}, threading.Lock()
        return r

    calls = []

    def reply(documents):
        def fake(system, user, model=None, temperature=0.0):
            calls.append(user)
            return {"documents": documents} if system == sections.CHOOSE_SYSTEM else {"passages": [1]}
        return fake

    monkeypatch.setattr(llm, "chat_json", reply(["b", "zz"]))  # "zz" is not a document
    assert [c for c, _ in make().search("what was it in 2024?", 5)] == ["b:c1"]
    assert len(calls) == 2 and "b: report for 2024" in calls[0]  # one choosing call, one picking call
    calls.clear()
    monkeypatch.setattr(llm, "chat_json", reply(["c", "a"]))  # the two ends of a stretch: the one between comes too
    assert [c for c, _ in make().search("how did it move from 2023 to 2025?", 5)] == ["a:c1", "b:c1", "c:c1"]
    calls.clear()
    monkeypatch.setattr(llm, "chat_json", reply([]))  # nothing usable chosen: look in all of them
    assert [c for c, _ in make().search("what was it?", 5)] == ["a:c1", "b:c1", "c:c1"] and len(calls) == 4


# -- found in review --------------------------------------------------------------------------
def picker(cls, pools, entries=(), max_chunks=40):
    """A picking retriever over made-up passages: pools {label or None: ids}, no index and no model."""
    import threading
    from rag_eval import sections

    class Part:
        def __init__(self, ids):
            self.ids = ids

        def search(self, query, k):
            return [(c, 0.9 - n / 100) for n, c in enumerate(self.ids[query] if isinstance(self.ids, dict) else self.ids)][:k]

    r = object.__new__(cls)
    r.base = Part(pools) if not isinstance(next(iter(pools.values())), Part) else None
    r.depth, r.max_picks, r.max_chunks, r.ratio = 20, None, max_chunks, 0.8
    r.parts, r._lock, r.catalog, r.chosen = {}, threading.Lock(), {}, {}
    r.make = Part
    names = [f"c{n:03d}" for n in range(100)] + [f"{x}:c{n}" for x in "abc" for n in range(3)]
    r.order, r.text, r.home = {c: n for n, c in enumerate(names)}, {c: c for c in names}, {}
    for e in entries:
        for c in e:
            r.home.setdefault(c, []).append(e)
    return r


def test_the_second_request_keeps_its_passages_when_the_first_fills_the_room(monkeypatch):
    from rag_eval import llm, sections
    section = [f"c{n:03d}" for n in range(40)]
    r = picker(sections.SplitPicked, {"one": ["c005"], "two": ["c090"]}, [section])
    monkeypatch.setattr(llm, "chat_json", lambda system, user, model=None:
                        {"parts": ["one", "two"]} if "Split a question" in system else {"passages": [1]})
    got = [c for c, _ in r.search("one and two", 5)]
    assert {"c005", "c090"} <= set(got) and len(got) <= 40


def filings(cls, monkeypatch, reply):
    from rag_eval import llm
    r = picker(cls, {"x": []})
    r.base = type("Base", (), {"parts": {x: r.make([f"c{n}" for n in range(3)]) for x in "abc"}})()
    r.catalog = {x: x for x in "abc"}
    monkeypatch.setattr(llm, "chat_json", reply)
    return r


def test_one_failed_pick_leaves_the_other_filings_picks_alone(monkeypatch):
    from rag_eval import sections
    calls = []

    def reply(system, user, model=None):
        calls.append(user)
        if len(calls) == 3:
            raise RuntimeError("down")
        return {"passages": [2]}
    r = filings(sections.PickedEach, monkeypatch, reply)
    with pytest.warns(UserWarning, match="picking passages failed"):
        got = [c for c, _ in r.search("q", 1)]
    assert got == ["a:c1", "b:c1", "c:c0"]     # two picks, and the third filing's nearest


def test_filings_that_were_not_chosen_are_not_read_when_nothing_is_picked(monkeypatch):
    from rag_eval import sections
    r = filings(sections.PickedChosen, monkeypatch, lambda system, user, model=None: {"documents": ["b"], "passages": []})
    assert {c[0] for c, _ in r.search("q", 2)} == {"b"}
    for odd in ([{"label": "b"}], "b", None, [["b"]]):     # nothing usable: every document is looked in
        r = filings(sections.PickedChosen, monkeypatch, lambda system, user, model=None: {"documents": odd})
        assert r.choose("q") == ["a", "b", "c"]


def test_an_answer_that_declines_is_not_right_for_mentioning_the_figure():
    from rag_eval import targeted
    item = {"id": "s1", "bottleneck": "short", "capability": "short", "answer": "85"}
    declined = {"found": False, "answer": "The context does not say. A related figure is 85%.", "retrieved": []}
    assert not targeted.score(item, declined, "")["right"]
    assert targeted.score(item, {"found": True, "answer": "It is 85%.", "retrieved": []}, "")["right"]


def test_an_index_without_vectors_is_named_and_not_searched(tmp_path, monkeypatch):
    from rag_eval import config, ingest, retrieve
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    assert ingest.missing_index() == "passages"
    with pytest.raises(RuntimeError, match="has no passages; build it first"):
        retrieve.Dense()
    monkeypatch.setattr(config, "QUESTIONS", True)
    monkeypatch.setattr(config, "CONTEXT", False)
    with pytest.raises(ValueError, match="only together with RAG_CONTEXT"):
        retrieve.Dense()


def test_prompt_fingerprint_covers_splitting(monkeypatch):
    from rag_eval import capability as cap, config, sections
    seen = {cap.prompt_fingerprint("general", "split", 5)}
    monkeypatch.setattr(config, "PICK_MODEL", "another/model")
    seen.add(cap.prompt_fingerprint("general", "split", 5))
    monkeypatch.setattr(sections, "DECOMPOSE_SYSTEM", sections.DECOMPOSE_SYSTEM + " One more rule.")
    seen.add(cap.prompt_fingerprint("general", "split", 5))
    assert len(seen) == 3
