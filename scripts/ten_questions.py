"""The assignment's "try 10 questions": ten questions with both systems' answers.

Reads saved results only; no model calls. Run from the project root:
  python scripts/ten_questions.py

The ten were drawn at random (seed 10) from the fresh test questions: six on the
filing's body, two on its exhibits, and two that need several places.
benchmark_located/ten_questions.json holds their ids. Writes
results_located/ten_questions.md and prints a summary table.
"""
import json
import os
import sys

sys.path.insert(0, ".")
os.environ["RAG_RUN_DIR"] = "results_located"

from rag_eval import capability as cap, located  # noqa: E402

KIND = {"body": "正文", "exhibits": "附件", "body_wide": "正文，多处汇总", "exhibits_wide": "附件，多处汇总"}


def rows(tag):
    path = f"results_located/capability_rows{tag}.jsonl"
    return {r["id"]: r for r in map(json.loads, open(path, encoding="utf-8"))}


def main():
    ids = json.load(open("benchmark_located/ten_questions.json"))
    items = {it["id"]: it for it in located.load("test2")}
    base, new = rows("_test2_ten_baseline"), rows("_test2_picked")
    mark = lambda r: "对" if cap._full(r, items) else "错"  # noqa: E731
    out = ["# 十个问题：按作业规定的基线和改进后的系统", "",
           "由 `scripts/ten_questions.py` 从保存的结果生成。十道题从 93 道测试题里随机抽取（种子 10）：",
           "正文 6 道，附件 2 道，需要从多处汇总的 2 道。回答是否正确由评分模型对照参考要点判定。", ""]
    table = ["| # | 问题 | 范围 | 基线 | 改进后的系统 |", "|---|---|---|---|---|"]
    n_base = n_new = 0
    for n, i in enumerate(ids, 1):
        it, a, b = items[i], base[i], new[i]
        n_base += mark(a) == "对"
        n_new += mark(b) == "对"
        table.append(f"| {n} | {it['question']} | {KIND[it['capability']]} | {mark(a)} | {mark(b)} |")
        out += [f"## {n}. {it['question']}", "", f"范围：{KIND[it['capability']]}，第 {it['page']} 页（{i}）", "",
                f"参考答案：{it.get('answer', '')}", "", f"**基线（{mark(a)}）：**", "", a["answer"].strip(), "",
                f"**改进后的系统（{mark(b)}）：**", "", b["answer"].strip(), ""]
    out += [f"合计：基线答对 {n_base} 道，改进后的系统答对 {n_new} 道。", ""]
    with open("results_located/ten_questions.md", "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("\n".join(table))
    print(f"\n基线 {n_base}/10，改进后的系统 {n_new}/10")


if __name__ == "__main__":
    main()
