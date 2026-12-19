"""Offline tests for the logic behind the report's numbers: the fully-correct
rule, rescoring, citation quote matching, table headers and the cache switch."""
import json

from rag_eval import capability as cap, ingest, llm


def _row(points, behaviour_ok=True, **kw):
    n = len(points)
    return dict({"id": "i1", "retriever": "dense", "capability": "find", "wording": "original",
                 "points": points, "behaviour_ok": behaviour_ok, "expected": "answer",
                 "invented": False, "context_recall": None,
                 "answer_recall": (sum(p == "covered" for p in points) / n) if n else None,
                 "contradicted": "contradicted" in points}, **kw)


def test_strict_full_counts_only_required_points():
    item = {"nuggets": ["a", "b", "c"], "required": [True, False, True]}
    assert cap.strict_full(_row(["covered", "missing", "covered"]), item)
    assert not cap.strict_full(_row(["covered", "covered", "missing"]), item)
    # A contradiction on a supporting point still fails, and so does wrong behaviour.
    assert not cap.strict_full(_row(["covered", "contradicted", "covered"]), item)
    assert not cap.strict_full(_row(["covered", "covered", "covered"], behaviour_ok=False), item)
    # Without a required list every point is required; a short judge reply fails.
    assert not cap.strict_full(_row(["covered", "missing"]), {"nuggets": ["a", "b"]})
    assert not cap.strict_full(_row(["covered"]), {"nuggets": ["a", "b"]})
    # Refusal items have no key points: behaviour decides.
    assert cap.strict_full(_row([]), {"nuggets": []})
    assert not cap.strict_full(_row([], behaviour_ok=False), {"nuggets": []})


def test_summarize_uses_required_points_when_items_are_given():
    item = {"id": "i1", "nuggets": ["a", "b"], "required": [True, False]}
    rows = [_row(["covered", "missing"])]
    assert cap.summarize(rows, ("dense",), {"i1": item})["dense"]["find"]["fully_correct"][0] == 1.0
    assert cap.summarize(rows, ("dense",))["dense"]["find"]["fully_correct"][0] == 0.0


def test_rescore_drops_unverified_and_excluded_items(tmp_path, monkeypatch):
    items = [{"id": "i1", "capability": "find", "nuggets": ["a"], "verified": True},
             {"id": "i2", "capability": "find", "nuggets": ["a"], "verified": False},
             {"id": "x3", "capability": "injection", "nuggets": ["a"], "verified": True},
             {"id": "v4", "capability": "find", "wording": "casual", "nuggets": ["a"], "verified": True}]
    (tmp_path / "items.jsonl").write_text("\n".join(json.dumps(i) for i in items), encoding="utf-8")
    rows = [_row(["covered"], id=i["id"]) for i in items] + [_row(["covered"], id="gone")]
    (tmp_path / "capability_rows_t.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    monkeypatch.setenv("RAG_ITEMS", str(tmp_path / "items.jsonl"))
    monkeypatch.setenv("RAG_RUN_DIR", str(tmp_path))
    t = cap.rescore(["_t"], exclude=cap.EXTRA_CAPABILITIES)[("_t", "dense")]
    assert sorted(r["id"] for r in t["ALL"]) == ["i1", "v4"]
    assert [r["id"] for r in t["robust_wording"]] == ["v4"]
    assert len(cap.rescore(["_t"])[("_t", "dense")]["ALL"]) == 3


def test_quote_matching_for_citations():
    text = "Revenue | $ 30,040 | $ 13,507\nData Center revenue was up 154% from a year ago."
    assert cap.quote_in("Revenue | 30,040 | 13,507", text)
    assert cap.quote_in("data center revenue ... from a year ago", text)
    assert not cap.quote_in("Revenue | 30,041", text)
    assert not cap.quote_in("", text) and not cap.quote_in("...", text)


def test_citation_check_counts_without_a_judge_call(monkeypatch):
    class C:
        text = "Net income | 16,599 | 6,188"
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"verdicts": ["supported"]})
    out = {"claims": [{"text": "Net income was $16,599 million.",
                       "citations": [{"id": "c1", "quote": "Net income | 16,599"},
                                     {"id": "c9", "quote": "made up"}]},
                      {"text": "That is not available."}]}
    r = cap.check_citations(out, {"c1": C}, ["c1"])
    assert (r["claims"], r["cited_claims"], r["citations"]) == (2, 1, 2)
    assert (r["quotes_exact"], r["ids_in_context"], r["supported"]) == (1, 1, 1)


def test_header_rows_are_told_from_data_rows():
    assert ingest._header_like(["Three Months Ended", "Six Months Ended"])
    assert ingest._header_like(["Jul 28, 2024", "Jul 30, 2023"])
    assert not ingest._header_like(["Revenue", "30,040", "13,507"])
    assert not ingest._header_like(["Total"])


def test_no_cache_mode_neither_reads_nor_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(llm.config, "CACHE_PATH", tmp_path / "cache.sqlite")
    monkeypatch.setattr(llm, "_conn", None)
    llm._put("k", {"a": 1})
    assert llm._get("k") == {"a": 1}
    monkeypatch.setenv("RAG_NO_CACHE", "1")
    llm._put("k", {"a": 2})          # a timing run must not replace the stored answer
    assert llm._get("k") is None
    monkeypatch.delenv("RAG_NO_CACHE")
    assert llm._get("k") == {"a": 1}
    llm._conn.close()


def test_general_prompts_carry_no_benchmark_specifics():
    """The general prompt set must not name the benchmark's question topics,
    its slot scheme or the table parser's format."""
    import re
    from rag_eval import answer, sections
    prompts = [answer.SYSTEM_GENERAL, answer.SYSTEM_SECTION_GENERAL,
               sections.ROUTE_SYSTEM_GENERAL, sections.SELECT_SYSTEM_GENERAL]
    banned = r"risk|legal|commitment|segment|outlook|decline|increase|metric|period|\[Columns|filing|10-Q"
    for p in prompts:
        assert not re.search(banned, p, re.I), re.search(banned, p, re.I).group(0)
        p.format(doc="a document")  # braces are escaped correctly


def test_prompt_set_switch(monkeypatch):
    from rag_eval import answer, config
    seen = []
    monkeypatch.setattr(answer.llm, "chat_json", lambda system, user, **k: seen.append(system) or {"found": True})

    class Ret:
        name = "bm25"
        def search(self, q, k):
            return [("c1", 1.0)]

    class Ch:
        id, page_start, page_end, text = "c1", 1, 1, "text"

    answer.answer("q", Ret(), {"c1": Ch}, system="slotcheck")
    answer.answer("q", Ret(), {"c1": Ch}, system="general")
    monkeypatch.setattr(config, "PROMPT_SET", "general")
    answer.answer("q", Ret(), {"c1": Ch}, system="slotcheck")
    answer.answer("q", Ret(), {"c1": Ch})
    assert "metric" in seen[0] and "metric" not in seen[1]
    assert seen[2] == seen[1] and seen[3] == answer.SYSTEM


# ---------------------------------------------------------------- pipeline

def test_split_is_stable_and_stratified():
    from rag_eval.earlier.pipeline import assign_split
    items = [{"id": f"k{i:03d}", "capability": "a" if i < 10 else "b"} for i in range(17)]
    first = {it["id"]: it["split"] for it in assign_split([dict(i) for i in items])}
    assert first == {it["id"]: it["split"] for it in assign_split([dict(i) for i in reversed(items)])}
    assert sum(first[f"k{i:03d}"] == "test" for i in range(10)) == 5
    assert sum(first[f"k{i:03d}"] == "test" for i in range(10, 17)) == 4
    # New items never move old ones: an item that has a split keeps it.
    grown = assign_split([dict(i, split=first[i["id"]]) for i in items] + [{"id": "k099", "capability": "a"}])
    assert {it["id"]: it["split"] for it in grown if it["id"] != "k099"} == first


def test_external_items_go_to_test_and_are_validated(tmp_path):
    import pytest
    from rag_eval.earlier.pipeline import external_items
    p = tmp_path / "ext.jsonl"
    p.write_text(json.dumps({"_comment": "x", "question": "", "expected": "answer", "nuggets": []}) + "\n"
                 + json.dumps({"question": "q?", "expected": "refuse", "nuggets": []}) + "\n", encoding="utf-8")
    (it,) = external_items(p)
    assert (it["split"], it["capability"], it["verified"], it["id"]) == ("test", "external", True, "e000")
    p.write_text(json.dumps({"question": "q?", "expected": "maybe", "nuggets": []}), encoding="utf-8")
    with pytest.raises(SystemExit):
        external_items(p)


def test_reviewer_must_come_from_its_own_family():
    from rag_eval import config
    from rag_eval.earlier.pipeline import reviewer_conflicts
    cfg = json.loads((config.ROOT / "pipelines" / "corpus.json").read_text(encoding="utf-8"))
    assert reviewer_conflicts(cfg) == []
    cfg["review"]["model"] = "anthropic/claude-sonnet-5.5"
    assert reviewer_conflicts(cfg) == [f"answerer of '{s['name']}'" for s in cfg["systems"] if "claude" in s["env"]["RAG_CHAT_MODEL"]]
    cfg["review"]["model"] = "gpt-4.1"
    assert "item writer" in reviewer_conflicts(cfg)


def test_small_groups_are_reviewed_in_full_and_large_ones_can_pass(monkeypatch):
    from rag_eval.earlier import sampled_review as sr
    assert sr.min_clean_sample(0.15) == 22
    assert sr.wilson_upper(0, 22) <= 0.15 < sr.wilson_upper(0, 21)
    monkeypatch.setattr(sr, "review_one", lambda it, *a: {"valid": True, "problem": "", "confidence": "high"})
    items = ([{"id": f"s{i}", "capability": "small"} for i in range(8)]
             + [{"id": f"b{i}", "capability": "big"} for i in range(60)])
    kept, dropped, human, rep = sr.run(items, {}, None, "m", rate=0.25, min_per=4, max_error=0.15)
    small, big = rep["per_capability"]["small"], rep["per_capability"]["big"]
    assert (small["sampled"], small["accepted"], small["escalated_reviews"]) == (8, False, 0)
    assert small["mode"].startswith("full review")
    assert (big["sampled"], big["accepted"], big["mode"]) == (22, True, "sampled")
    assert len(kept) == 68 and rep["totals"]["reviewed"] == 30


def test_prompt_fingerprint_tracks_prompts_and_settings(monkeypatch):
    from rag_eval import answer, config
    a = cap.prompt_fingerprint("slotcheck", "dense", 8)
    assert a == cap.prompt_fingerprint("slotcheck", "dense", 8)
    assert len({a, cap.prompt_fingerprint("general", "dense", 8), cap.prompt_fingerprint("slotcheck", "dense", 5),
                cap.prompt_fingerprint("slotcheck", "routed", 8), cap.prompt_fingerprint(None, "dense", 8)}) == 5
    monkeypatch.setattr(answer, "SYSTEM_SLOTCHECK", answer.SYSTEM_SLOTCHECK + " One more rule.")
    assert cap.prompt_fingerprint("slotcheck", "dense", 8) != a
    monkeypatch.setattr(config, "PROMPT_SET", "general")
    assert cap.prompt_fingerprint("slotcheck", "dense", 8) == cap.prompt_fingerprint("general", "dense", 8)

    # A retriever's own planning prompt is part of the system too.
    from rag_eval import retrieve
    for name, attr in (("perperiod", "SPLIT_SYSTEM"), ("docroute", "ROUTE_DOC_SYSTEM"), ("rerank", "RERANK_SYSTEM")):
        before = cap.prompt_fingerprint("slotcheck", name, 8)
        assert before != cap.prompt_fingerprint("slotcheck", "dense", 8)
        with monkeypatch.context() as m:
            m.setattr(retrieve, attr, getattr(retrieve, attr) + " Changed.")
            assert cap.prompt_fingerprint("slotcheck", name, 8) != before


def test_pipeline_report_separates_dev_and_test(tmp_path, monkeypatch):
    from rag_eval.earlier import pipeline_report
    items = [{"id": f"k{i}", "capability": "corpus_annual", "expected": "answer", "nuggets": ["a", "b"],
              "required": [True, False], "verified": True, "split": "dev" if i < 4 else "test"} for i in range(8)]
    (tmp_path / "items.jsonl").write_text("\n".join(json.dumps(i) for i in items), encoding="utf-8")
    monkeypatch.setenv("RAG_ITEMS", str(tmp_path / "items.jsonl"))
    monkeypatch.setenv("RAG_RUN_DIR", str(tmp_path))

    def rows(name, ids, points):
        (tmp_path / f"capability_rows_{name}.jsonl").write_text(
            "\n".join(json.dumps(_row(points, id=i)) for i in ids), encoding="utf-8")
    dev, test = [f"k{i}" for i in range(4)], [f"k{i}" for i in range(4, 8)]
    rows("base", dev, ["missing", "missing"])
    rows("best", dev, ["covered", "missing"])
    (tmp_path / "review_report.json").write_text(json.dumps({"per_capability": {}, "totals": {
        "items": 8, "reviewed": 8, "dropped": 0, "human_queue": 0, "human_per_100": 0, "reviews_per_100": 100}}))
    (tmp_path / "items_dropped_by_label.jsonl").write_text("")
    cfg = {"name": "t", "baseline": "base", "review": {"model": "x-ai/grok-4.7"},
           "systems": [{"name": "base", "run": {}}, {"name": "best", "run": {}}]}
    text = pipeline_report.write(cfg, tmp_path).read_text(encoding="utf-8")
    assert "The test set has not been run" in text and "No independently written questions" in text
    assert "## Test results\n\nRun once" in text and "Not run." in text
    # Required points: best is fully correct; all points: it is not.
    assert "`best`, required points: 0.00 -> 1.00" in text and "`best`, all points: 0.00 -> 0.00" in text

    rows("base_test", test, ["missing", "missing"])
    rows("best_test", test, ["covered", "covered"])
    log = [{"system": "best", "fingerprint": "aaa"}, {"system": "best", "fingerprint": "bbb"},
           {"system": "base", "fingerprint": "ccc"}]
    (tmp_path / "test_runs.jsonl").write_text("\n".join(json.dumps(r) for r in log), encoding="utf-8")
    text = pipeline_report.write(cfg, tmp_path).read_text(encoding="utf-8")
    assert "`base`: one version (ccc)" in text and "`best`: 2 different versions" in text
    assert "no longer held out" in text and "Not run." not in text


def test_counterfactual_figure_swap_and_verdict(monkeypatch):
    import importlib.util
    import os
    from rag_eval import config
    # The script sets RAG_PARSER when it is unset; keep that out of later tests.
    monkeypatch.setenv("RAG_PARSER", os.environ.get("RAG_PARSER", "unstructured"))
    spec = importlib.util.spec_from_file_location("counterfactual", config.ROOT / "scripts" / "earlier" / "counterfactual.py")
    cf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cf)
    assert cf.changed("30,040") == ("30,040", "35,147")
    assert cf.changed("(0.68)") == ("0.68", "0.80") and cf.changed("75.1") == ("75.1", "87.9")
    # Only the whole figure is replaced, not a longer number that contains it.
    text, n = cf.swap("Revenue | 30,040 | 130,040 | 30,040.5", "30,040", "35,147")
    assert (text, n) == ("Revenue | 35,147 | 130,040 | 30,040.5", 1)
    assert cf.verdict("Revenue was $35.1 billion.", "30,040", "35,147") == "context"
    assert cf.verdict("Revenue was $30.0 billion.", "30,040", "35,147") == "memory"
    assert cf.verdict("The table says 35,147 but the parts sum to 30,040.", "30,040", "35,147") == "both"
    assert cf.verdict("NOT FOUND.", "30,040", "35,147") == "neither"
    assert cf.verdict("It was 29.1% of revenue in Q2 FY25.", "24.9", "29.1") == "context"


def test_a_statement_of_absence_is_not_a_found_answer():
    from rag_eval.earlier.corpus_items import real_candidates
    chk = {"candidates": [
        {"answer": "No value for gross profit for the fourth quarter of fiscal 2025 is provided", "passages": []},
        {"answer": "Net income for the fiscal year ended January 26, 2025 is not provided", "passages": ["fy25q3:c0004"]},
        {"answer": "Gross profit was $26,156 million", "passages": ["fy25q3:c0004"]}], "fitting": [0, 1]}
    assert real_candidates(chk) == []
    assert real_candidates(dict(chk, fitting=[0, 2])) == [chk["candidates"][2]]
    # The neighbouring quarter's figure is not an answer for the quarter asked.
    near = {"candidates": [{"answer": "$35,082 million", "period": "three months ended October 27, 2024",
                            "passages": ["fy25q3:c0004"]},
                           {"answer": "$39,331 million", "period": "quarter ended Jan 26, 2025",
                            "passages": ["x:c0001"]}], "fitting": [0, 1]}
    assert real_candidates(near, ["Q4FY25"]) == [near["candidates"][1]]


def test_general_prompts_carry_no_benchmark_cues():
    """The general prompt set must not name the benchmark's question types:
    its overview topics, its wrong-premise pattern, or its figure slots."""
    import re
    from rag_eval import answer as ans, retrieve as ret, sections as sec
    cues = ["risk", "legal", "litigation", "commitment", "segment", "outlook", "guidance", "accounting",
            "decline", "decrease", "increase", "fell", "rose", "metric", "period", "quarter", "fiscal",
            "revenue", "platform", "line item", "columns", "filing", "nvidia"]
    for name, prompt in [("answer", ans.SYSTEM_GENERAL), ("section", ans.SYSTEM_SECTION_GENERAL),
                         ("route", sec.ROUTE_SYSTEM_GENERAL), ("select", sec.SELECT_SYSTEM_GENERAL),
                         ("translate", ret.TRANSLATE_SYSTEM_GENERAL)]:
        found = [c for c in cues if re.search(rf"{re.escape(c)}", prompt.lower())]
        assert not found, f"{name} prompt names benchmark content: {found}"
    # The tuned set does carry them, which is why it is not the one to report.
    assert "decline that was an increase" in ans.SYSTEM_SLOTCHECK and "all the risks" in sec.ROUTE_SYSTEM
