"""Where the evaluation's money goes, and how few questions keep each conclusion.

Reads saved results only; no model calls. Run from the project root:
  python scripts/earlier/eval_cost.py

1. Grading cost per question, split by call. Each answer is graded with two
   model calls: context recall (are the key points in the retrieved passages?)
   and the answer score. Prompts are rebuilt from the saved rows and counted
   with cl100k_base; output tokens are a fixed estimate per key point. Prices
   are OpenRouter list prices for the grader (gemini-3.8-flash) on 2026-11-30.
2. Stability of each sweep decision (better / worse / not significant against
   the base configuration, paired bootstrap at 0.05) on the 82 original
   questions alone and on random halves and quarters of the 172.
"""
import json
import os
import sys

import numpy as np
import tiktoken

sys.path.insert(0, ".")
os.environ.setdefault("RAG_PARSER", "tables")

from rag_eval import capability as cap, config  # noqa: E402
from rag_eval.answer import SYSTEM_SLOTCHECK, build_prompt  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402

GRADER = (0.825e-6, 4.125e-6)  # gemini-3.8-flash, USD per input / output token
RUNS = [("_slotcheck", "dense", "C (gpt-4.1-mini)", (0.4e-6, 1.6e-6)),
        ("_combo_routed", "routed", "final (claude-haiku-5.5)", (0.1e-6, 0.5e-6))]
SWEEP = [("_k3", "dense"), ("_k8", "dense"), ("_k12", "dense"), ("_c200", "dense"), ("_c600", "dense"),
         ("_emb_large", "dense"), ("_translate", "dense"), ("_rerank", "rerank"), ("_ans_gpt41", "dense"),
         ("_ans_haiku", "dense"), ("_combo", "dense"), ("_combo_routed", "routed")]
ENC = tiktoken.get_encoding("cl100k_base")
ITEMS = {it["id"]: it for it in cap.load()}


def n_tok(s):
    return len(ENC.encode(s))


def rows(tag, ret):
    path = config.ROOT / "results/earlier/v3" / f"capability_rows{tag}.jsonl"
    return [r for r in map(json.loads, open(path, encoding="utf-8"))
            if r["retriever"] == ret and ITEMS.get(r["id"], {}).get("verified")
            and ITEMS[r["id"]]["capability"] not in cap.EXTRA_CAPABILITIES]


def cost_split():
    chunks = {c.id: c for c in load_chunks()}
    print("| run | answer | context-recall call | answer-score call | grading / answer | "
          "context recall's share of grading |")
    print("|---|---|---|---|---|---|")
    for tag, ret, label, (p_in, p_out) in RUNS:
        rs = rows(tag, ret)
        ans = recall = score = 0.0
        for r in rs:
            it = ITEMS[r["id"]]
            ctx = [chunks[c] for c in r["retrieved"] if c in chunks]
            text = "\n\n".join(f"[{c.id}] {c.text}" for c in ctx)
            cn = it.get("context_nuggets") or it["nuggets"]
            if cn and text:
                recall += ((n_tok(cap.CONTEXT_RECALL_SYSTEM) + n_tok("\n".join(cn)) + n_tok(text)) * GRADER[0]
                           + (10 + 4 * len(cn)) * GRADER[1])
            score += ((n_tok(cap.ANSWER_SCORE_SYSTEM) + n_tok(it["question"]) + n_tok("\n".join(it["nuggets"]))
                       + n_tok(r["answer"])) * GRADER[0] + (40 + 6 * len(it["nuggets"])) * GRADER[1])
            if ctx:
                ans += ((n_tok(SYSTEM_SLOTCHECK) + n_tok(build_prompt(it["question"], ctx))) * p_in
                        + (n_tok(r["answer"]) + 40) * p_out)
        k = 1000 / len(rs)
        print(f"| {label} | ${ans * k:.2f} | ${recall * k:.2f} | ${score * k:.2f} | "
              f"{(recall + score) / ans:.1f}x | {recall / (recall + score):.0%} |")
    print("(USD per 1,000 questions)\n")


def stability(n_sub=100, n_boot=1000, seed=0):
    rng = np.random.default_rng(seed)
    full = lambda tag, ret: {r["id"]: float(cap.strict_full(r, ITEMS[r["id"]])) for r in rows(tag, ret)}  # noqa: E731

    def decide(d):
        m = d[rng.integers(0, len(d), (n_boot, len(d)))].sum(1)
        return "better" if (m <= 0).mean() < 0.05 else "worse" if (m >= 0).mean() < 0.05 else "ns"

    base = full("_slotcheck", "dense")
    ids = sorted(base)
    orig = [i for i in ids if ITEMS[i].get("wording", "original") == "original"]
    print("| configuration | change | all 172 | 82 originals | same decision on a random half | on a quarter |")
    print("|---|---|---|---|---|---|")
    for tag, ret in SWEEP:
        s = full(tag, ret)
        d = np.array([s[i] - base[i] for i in ids])
        whole = decide(d)
        same = [np.mean([decide(d[rng.choice(len(d), k, replace=False)]) == whole for _ in range(n_sub)])
                for k in (len(d) // 2, len(d) // 4)]
        print(f"| {tag} | {d.mean():+.2f} | {whole} | {decide(np.array([s[i] - base[i] for i in orig]))} | "
              f"{same[0]:.2f} | {same[1]:.2f} |")


if __name__ == "__main__":
    cost_split()
    stability()
