"""Offline tests: chunking, evidence mapping, metrics, BM25 on the real PDF."""
import sys
from pathlib import Path

import pytest
import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_eval import config, metrics  # noqa: E402
from rag_eval.evaluate import number_match  # noqa: E402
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
    from rag_eval.semantic import lexical_overlap, overlap_bucket
    ev = "Data Center revenue for the second quarter was $26.3 billion"
    assert lexical_overlap("What was Data Center revenue in the second quarter?", ev) == 1.0
    assert lexical_overlap("How much did the server chip business bring in?", ev) == 0.0
    assert lexical_overlap("数据中心收入是多少？", ev) == 0.0
    assert 0 < lexical_overlap("How much revenue did servers make?", ev) < 0.6
    assert overlap_bucket(0.1).startswith("low") and overlap_bucket(0.9).startswith("high")


def test_slot_verdicts_and_figure_check():
    from rag_eval.slots import figure_check, passage_verdict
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
    from rag_eval.sampled_review import wilson_upper
    assert wilson_upper(0, 20) < 0.17      # no errors in 20: accepted at 0.17
    assert wilson_upper(0, 4) > 0.4        # 4 clean items prove little
    assert wilson_upper(5, 20) > 0.45


def test_latest_quarter_moves_with_the_corpus():
    from rag_eval.corpus_items import latest_quarter
    idx = [{"period": p} for p in ("Q1FY24", "Q3FY24", "Q1FY25", "FY24", "AT_2024-07-28")]
    assert latest_quarter(idx) == "Q1FY25"
    assert latest_quarter(idx + [{"period": "Q3FY25"}]) == "Q3FY25"
