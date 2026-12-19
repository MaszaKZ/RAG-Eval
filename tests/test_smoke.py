"""End-to-end run with fake embeddings and a fake LLM, so every code path in
ingest, bench and evaluate executes without an API key. It checks plumbing,
not quality."""
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_eval import config, llm  # noqa: E402

DIM = 256


def fake_embed(texts, model=None, batch_size=128):
    out = []
    for t in texts:
        v = np.zeros(DIM)
        for w in re.findall(r"[a-z0-9]+", t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1
        n = np.linalg.norm(v)
        out.append((v / n if n else v).tolist())
    return out


def fake_chat(system, user, model=None, temperature=0.0):
    if "write evaluation questions" in system:
        passage = user.split("\n", 1)[1]
        words = passage.split()
        quote = " ".join(words[10:30])
        return {"question": f"What does the filing say about {' '.join(words[10:16])}?",
                "answer": quote, "evidence": quote, "type": "fact"}
    if "Rate a generated" in system:
        return {"grounded": 5, "standalone": 4, "realistic": 4, "reason": ""}
    if "cannot answer" in system:
        return {"questions": ["What was AMD revenue in 2019?", "How many cafeterias does NVIDIA run?"]}
    if "contain enough information" in system:
        return {"answerable": False, "reason": ""}
    if "answer questions about a company filing" in system:
        ids = re.findall(r"\[(c\d{4})\]", user)
        return {"found": True, "answer": "Revenue was 30,040 million.", "citations": ids[:1]}
    if "Rewrite a search question" in system:
        q = user.split("\n")[0].removeprefix("Question: ")
        ev = user.split("Evidence: ", 1)[1].split()
        return {"paraphrase": "Could you tell me " + q, "casual": "q2 fy25 ??",
                "chinese": "第二季度的数据是多少？", "keywords": " ".join(ev[:4])}
    if "Two search queries are compared" in system:
        return {"same": "q2 fy25" not in user, "reason": ""}
    if "Grade a system answer" in system:
        return {"score": 4, "reason": ""}
    if "atomic factual claims" in system:
        return {"claims": [{"claim": "x", "supported": True}, {"claim": "y", "supported": False}]}
    if "Does the context contain" in system:
        return {"sufficient": True, "reason": ""}
    if "Break a question" in system:
        return {"company": "NVIDIA", "metric": "x", "scope": None,
                "period": "three months ended Jul 28, 2024", "unit": None, "parts": 1}
    if "Check a passage" in system:
        on_topic = "revenue" in user.split("Passage:", 1)[1].lower()
        return {"same_topic": on_topic, "gives_value": on_topic, "parts_given": 1,
                "slots": {"company": "match", "metric": "match", "scope": "n/a", "period": "match"},
                "evidence": "", "reason": ""}
    raise AssertionError(system[:60])


def test_full_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "data" / "chroma")
    monkeypatch.setattr(config, "BENCH_DIR", tmp_path / "benchmark")
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(config, "MAX_WORKERS", 1)
    monkeypatch.setattr(llm, "embed", fake_embed)
    monkeypatch.setattr(llm, "chat_json", fake_chat)
    (tmp_path / "data").mkdir()

    from rag_eval import ingest
    from rag_eval.earlier import bench
    from rag_eval.earlier.evaluate import calibrate, eval_generation, eval_retrieval

    chunks = ingest.run()
    assert len(chunks) > 20

    bench.run(n_answerable=12, n_unanswerable=2)
    rows = bench.load()
    assert sum(r["answerable"] for r in rows) >= 8
    assert any(not r["answerable"] for r in rows)

    report = eval_retrieval()
    for name in ("bm25", "dense", "hybrid"):
        assert 0.0 <= report[name]["hit@5"][0] <= 1.0
    assert report["threshold_sweep"]
    # Questions are copied from their source passage, so BM25 should find most.
    assert report["bm25"]["hit@5"][0] >= 0.7

    summary = eval_generation(retriever="hybrid")
    assert summary["faithfulness"][0] == 0.5
    assert summary["unanswerable_refused"][0] == 0.0  # the fake LLM never refuses

    review = config.RESULTS_DIR / "judge_review_hybrid_k5_300_500.csv"
    lines = review.read_text(encoding="utf-8-sig").splitlines()
    lines = [lines[0]] + [ln + "1" for ln in lines[1:]]
    review.write_text("\n".join(lines), encoding="utf-8-sig")
    calibrate("hybrid_k5_300_500")

    from rag_eval.earlier.semantic import build_variants, eval_semantic
    variants = build_variants()
    assert {v["variant"] for v in variants} == {"paraphrase", "casual", "chinese", "keywords"}
    assert not any(v["equivalent"] for v in variants if v["variant"] == "casual")
    sem = eval_semantic(k=5)
    bv = sem["bm25"]["by_variant"]
    assert "casual" not in bv  # dropped by the equivalence judge
    assert bv["chinese"]["mean_overlap"] == 0.0
    # Keyword search cannot match Chinese text against an English document.
    assert bv["chinese"]["hit@5"][0] < bv["original"]["hit@5"][0]
    assert (config.RESULTS_DIR / "brittle_bm25_300_500.md").exists()

    from rag_eval.earlier.judged import evaluate
    jr, labels, _, _ = evaluate("unstructured", primary=None, second=None)
    assert jr["judged_pairs"] == len(labels) > 0
    for name in ("bm25", "dense", "hybrid"):
        e = jr["retrievers"][name]["original"]
        lo, hi = e["hit@5_range"]
        assert lo <= e["hit@5"][0] <= hi
    assert (config.RESULTS_DIR / "judged_unstructured_300_500.json").exists()

    # Mark one question bad and confirm it drops out.
    csv_path = config.BENCH_DIR / "review.csv"
    text = csv_path.read_text(encoding="utf-8-sig").splitlines()
    first = text[1].rsplit(",", 2)
    text[1] = first[0] + ",0,"
    csv_path.write_text("\n".join(text), encoding="utf-8-sig")
    bench.import_review()
    assert len(bench.load()) == len(rows) - 1
    assert json.loads((config.BENCH_DIR / "benchmark.jsonl").read_text(
        encoding="utf-8").splitlines()[0])["verified"] is False
