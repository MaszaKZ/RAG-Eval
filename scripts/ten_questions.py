"""The assignment's "try 10 questions": ten questions with both systems' answers.

Reads saved results only; no model calls. Run from the project root:
  python scripts/ten_questions.py

Writes results_v3/ten_questions.md. The ten were picked by hand to cover the
capability types, and include one the final configuration gets wrong. They are
not a random sample: on all 172 questions the two systems score 0.34 and 0.86.
"""
import json
import os
import sys

sys.path.insert(0, ".")
os.environ.setdefault("RAG_BENCH_DIR", "benchmark_v3")

from rag_eval import capability as cap, config  # noqa: E402

IDS = ["i013", "i019", "i006", "i007", "i031", "i046", "i050", "i079", "i091", "i073"]
KIND = {"read_precisely": "读准期间", "compute": "计算变化", "integrate": "跨段落整合", "find": "一般查找",
        "refuse": "文档里没有，应拒答", "partial": "只有一半能答", "false_premise": "前提是错的",
        "summarize": "汇总一节"}
ITEMS = {it["id"]: it for it in cap.load()}


def rows(tag, retriever):
    path = config.ROOT / "results_v3" / f"capability_rows{tag}.jsonl"
    return {r["id"]: r for r in map(json.loads, open(path, encoding="utf-8")) if r["retriever"] == retriever}


def main():
    base, final = rows("_unstructured", "dense"), rows("_combo_routed", "routed")
    mark = lambda r: "对" if cap._full(r, ITEMS) else "错"  # noqa: E731
    out = ["# 十个问题：按作业规定的基线和最终配置的回答", "",
           "由 `scripts/ten_questions.py` 从保存的逐题结果生成，没有重新调用模型。",
           "十道题是手工挑的，覆盖各类题型，并包含一道最终配置答错的题；不是随机样本。",
           "全部 172 道题上，基线完全答对 0.34，最终配置 0.86。", ""]
    n_base = n_final = 0
    for n, i in enumerate(IDS, 1):
        it, a, f = ITEMS[i], base[i], final[i]
        n_base += mark(a) == "对"
        n_final += mark(f) == "对"
        expect = "；".join(it["nuggets"]) if it["nuggets"] else "应说明文档里没有这个数"
        out += [f"## {n}. {it['question']}", "", f"题型：{KIND[it['capability']]}（{i}）", "",
                f"参考要点：{expect}", "", f"**基线（{mark(a)}）：**", "", a["answer"].strip(), "",
                f"**最终配置（{mark(f)}）：**", "", f["answer"].strip(), ""]
    out += [f"合计：基线答对 {n_base} 道，最终配置答对 {n_final} 道。", ""]
    path = config.ROOT / "results_v3" / "ten_questions.md"
    path.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {path} (baseline {n_base}/10, final {n_final}/10)")


if __name__ == "__main__":
    main()
