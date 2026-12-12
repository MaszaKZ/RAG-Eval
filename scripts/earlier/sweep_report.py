"""Quality and estimated cost per configuration for the one-at-a-time sweep.

Cost is estimated from tokens, not measured: for each answered question the
answer prompt is rebuilt from the passages that run actually retrieved and
counted with tiktoken; extra calls (query translation, reranking) are counted
the same way. Prices are OpenRouter list prices checked on 2026-11-30 (USD per
token). Evaluation calls (scoring) are not part of the system's cost.
Tokens are counted with cl100k_base for every model. Claude models tokenize
differently (usually more tokens for the same text), so absolute costs for
claude-haiku are underestimates; ratios between configurations that use the
same answer model are unaffected.

Run from the project root: python scripts/earlier/sweep_report.py
"""
import json
import os
import re
import sys

sys.path.insert(0, ".")
os.environ.setdefault("RAG_PARSER", "tables")

import tiktoken  # noqa: E402

from rag_eval import capability as cap, config, metrics  # noqa: E402
from rag_eval.answer import SYSTEM_SLOTCHECK, build_prompt  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402
from rag_eval.retrieve import RERANK_SYSTEM, TRANSLATE_SYSTEM  # noqa: E402
from rag_eval.sections import ROUTE_SYSTEM, SELECT_SYSTEM  # noqa: E402

PRICE = {  # (input, output) USD per token, OpenRouter, checked 2026-11-30
    "gpt-4.1-mini": (0.4e-6, 1.6e-6), "gpt-4.1": (2e-6, 8e-6),
    "anthropic/claude-haiku-5.5": (0.1e-6, 0.5e-6),
    "text-embedding-3-small": (0.02e-6, 0), "text-embedding-3-large": (0.13e-6, 0),
}
# tag: (label, chunk size, answer model, embedding model, extras)
CONFIGS = [
    ("_slotcheck", "base (k=5, 300-500, 3-small, 4.1-mini)", (300, 500), "gpt-4.1-mini", "text-embedding-3-small", ()),
    ("_k3", "k=3", (300, 500), "gpt-4.1-mini", "text-embedding-3-small", ()),
    ("_k8", "k=8", (300, 500), "gpt-4.1-mini", "text-embedding-3-small", ()),
    ("_k12", "k=12", (300, 500), "gpt-4.1-mini", "text-embedding-3-small", ()),
    ("_c200", "chunks 200-300", (200, 300), "gpt-4.1-mini", "text-embedding-3-small", ()),
    ("_c600", "chunks 600-800", (600, 800), "gpt-4.1-mini", "text-embedding-3-small", ()),
    ("_emb_large", "embedding 3-large", (300, 500), "gpt-4.1-mini", "text-embedding-3-large", ()),
    ("_translate", "translate CJK queries", (300, 500), "gpt-4.1-mini", "text-embedding-3-small", ("translate",)),
    ("_rerank", "LLM rerank 20 -> 5", (300, 500), "gpt-4.1-mini", "text-embedding-3-small", ("rerank",)),
    ("_ans_gpt41", "answer model gpt-4.1", (300, 500), "gpt-4.1", "text-embedding-3-small", ()),
    ("_ans_haiku", "answer model claude-haiku-5.5", (300, 500), "anthropic/claude-haiku-5.5", "text-embedding-3-small", ()),
    ("_combo", "combo: 3-large + translate + k=8 + haiku", (300, 500), "anthropic/claude-haiku-5.5", "text-embedding-3-large", ("translate",)),
    ("_combo_routed", "combo + section routing", (300, 500), "anthropic/claude-haiku-5.5", "text-embedding-3-large", ("translate", "route")),
]
CAPS = ["ALL", "read_precisely", "compute", "integrate", "find", "summarize", "partial",
        "false_premise", "refuse", "robust_wording"]
ENC = tiktoken.get_encoding("cl100k_base")
CJK = re.compile(r"[぀-ヿ㐀-鿿]")


def n_tok(s):
    return len(ENC.encode(s))


def main():
    items = {it["id"]: it for it in cap.load()}
    table = cap.rescore([c[0] for c in CONFIGS], retrievers=("dense", "rerank", "routed"),
                        exclude=cap.EXTRA_CAPABILITIES)  # the 172 items every run has
    m = lambda xs: sum(xs) / len(xs) if xs else float("nan")
    base = {r["id"]: float(r["_full"]) for r in table[("_slotcheck", "dense")]["ALL"]}
    sys_prompt = SYSTEM_SLOTCHECK.format(doc=config.DOC_DESCRIPTION)
    print("| config | all | P(not better than base) | read | compute | integrate | find | summarize | "
          "partial | premise | refuse | wording | input tok/q | $ per 1k q |")
    print("|---" * 14 + "|")
    for tag, label, (lo, hi), ans_model, emb_model, extras in CONFIGS:
        ret = "rerank" if "rerank" in extras else "routed" if "route" in extras else "dense"
        groups = table.get((tag, ret))
        if not groups:
            print(f"| {label} | (not run) |")
            continue
        config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS = lo, hi
        text = {c.id: c for c in load_chunks(lo, hi)}
        rows = groups["ALL"]
        tin = tout = emb = 0
        for r in rows:
            q = items[r["id"]]["question"]
            ctx = [text[c] for c in r["retrieved"] if c in text]
            tin += n_tok(sys_prompt) + n_tok(build_prompt(q, ctx))
            tout += n_tok(r["answer"]) + 40
            emb += n_tok(q)
            if "translate" in extras and CJK.search(q):
                tin += n_tok(TRANSLATE_SYSTEM) + n_tok(q)
                tout += 30
            if "route" in extras:
                # every question is routed; overview questions also read the section menu
                tin += n_tok(ROUTE_SYSTEM.format(doc=config.DOC_DESCRIPTION)) + n_tok(q)
                tout += 10
                if r.get("route") == "section":
                    tin += n_tok(SELECT_SYSTEM.format(doc=config.DOC_DESCRIPTION)) + n_tok(q) + 24 * 90
                    tout += 15
            if "rerank" in extras:
                # the reranker reads up to 20 candidates, 1,500 characters each
                tin += n_tok(RERANK_SYSTEM.format(k=5)) + n_tok(q) + 20 * 375
                tout += 40
        n = len(rows)
        cost = (tin * PRICE[ans_model][0] + tout * PRICE[ans_model][1] + emb * PRICE[emb_model][0]) / n * 1000
        full = {r["id"]: float(r["_full"]) for r in rows}
        common = sorted(set(full) & set(base))
        p = metrics.paired_bootstrap([base[i] for i in common], [full[i] for i in common]) if tag != "_slotcheck" else float("nan")
        cells = [f"{m([float(r['_full']) for r in groups.get(c, [])]):.2f}" for c in CAPS]
        print(f"| {label} | {cells[0]} | " + ("-" if tag == "_slotcheck" else f"{p:.2f}") + " | "
              + " | ".join(cells[1:]) + f" | {tin / n:,.0f} | {cost:.2f} |")


if __name__ == "__main__":
    main()
