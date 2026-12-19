"""Does the answer come from the context or from the model's memory?

The filing is public and older than the answer models, so a correct answer
does not prove the model read it from the retrieved passages. Here the figure
a question asks for is changed in the context (about 17% higher, same
format), everywhere it appears, and the system answers again:

    context   the answer gives the changed figure: it read the context
    memory    the answer gives the real figure, which the context no longer has
    both      it gives both
    neither   it gives neither (a refusal, or a figure computed another way)

Items: the read_precisely and compute originals and their English rewordings.
For compute items only the current period's figure is changed. Three more
questions ask for headline figures the answer model knows without any document
(total revenue, Data Center revenue); their figure is set by hand in HEADLINE,
together with the rounded form the filing's prose uses. Retrieval is
not rerun: each item uses the passages its saved run retrieved, so only the
answer step is tested. Items whose figure is not in those passages as written
(the answer is derived, or retrieval missed it) are listed apart: there the
change does nothing, and they say nothing either way.

Run from the project root:
  RAG_PARSER=tables python scripts/earlier/counterfactual.py
"""
import json
import os
import re
import sys
from collections import Counter
from dataclasses import replace

sys.path.insert(0, ".")
os.environ.setdefault("RAG_PARSER", "tables")

from rag_eval import capability as cap, config, llm  # noqa: E402
from rag_eval.earlier import facts  # noqa: E402
from rag_eval.answer import SYSTEM_GENERAL, SYSTEM_SLOTCHECK, build_prompt  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402
from rag_eval.helpers import figures, parallel, same_figure  # noqa: E402

HAIKU, MINI = "anthropic/claude-haiku-5.5", "gpt-4.1-mini"
# (label, saved run, retriever in that run, answer model, prompt, items)
SETUPS = [
    ("final RAG, haiku", "_combo_routed", "routed", HAIKU, SYSTEM_SLOTCHECK, "all"),
    ("final RAG, haiku, general prompt", "_combo_routed", "routed", HAIKU, SYSTEM_GENERAL, "all"),
    ("same passages, gpt-4.1-mini", "_combo_routed", "routed", MINI, SYSTEM_SLOTCHECK, "all"),
    ("whole document, haiku", "_fulldoc_haiku", "fulldoc", HAIKU, SYSTEM_SLOTCHECK, "original"),
]


# id -> (figure in the tables, [(prose form, its replacement)])
HEADLINE = {
    "i028": ("30,040", [("30.0 billion", "35.1 billion")]),
    "i032": ("30,040", [("30.0 billion", "35.1 billion")]),
    "i033": ("26,272", [("26.3 billion", "30.7 billion")]),
}


def changed(value):
    """The same figure about 17% higher, in the same format: '30,040' ->
    '35,147', '0.68' -> '0.80', '75.1' -> '87.9'."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", value)
    num = m.group(0)
    decimals = len(num.split(".")[1]) if "." in num else 0
    x = float(num.replace(",", "")) * 1.17
    new = f"{x:,.{decimals}f}" if "," in num else f"{x:.{decimals}f}"
    if new == num:  # tiny integers
        new = str(int(float(num)) + 3)
    return num, new


def swap(text, old, new):
    """Replace the figure wherever it stands as a whole number."""
    return re.subn(rf"(?<![\d.,]){re.escape(old)}(?![\d]|[.,]\d)", new, text)


def verdict(answer, old, new):
    # "FY25" or "Q2" would otherwise count as the figures 25 and 2.
    figs = figures(re.sub(r"\b(?:FY|Q|H)\s?\d{1,4}\b", " ", answer))
    has = lambda v: any(same_figure(f, g) for f in figures(v) for g in figs)  # noqa: E731
    o, n = has(old), has(new)
    return "both" if o and n else "context" if n else "memory" if o else "neither"


def main():
    items = {it["id"]: it for it in cap.load()}
    fidx = {f["id"]: f for f in facts.load_index()}
    source = {r["id"]: r for r in map(json.loads, open(config.ROOT / "benchmarks/earlier/v3" / "benchmark.jsonl",
                                                       encoding="utf-8"))}
    known = set(json.load(open(config.ROOT / "results/earlier/v3" / "closed_book_haiku_known.json")))
    by_id = {c.id: c for c in load_chunks()}
    picked = [it for it in items.values() if it.get("verified")
              and ((it.get("capability_base") or it["capability"]) in ("read_precisely", "compute")
                   or (it.get("parent") or it["id"]) in HEADLINE)
              and it.get("wording", "original") in ("original", "paraphrase", "casual")
              and it["capability"] not in cap.EXTRA_CAPABILITIES]
    out = []
    for label, tag, ret, model, system, which in SETUPS:
        rows = {r["id"]: r for r in map(json.loads, open(
            config.ROOT / "results/earlier/v3" / f"capability_rows{tag}.jsonl", encoding="utf-8")) if r["retriever"] == ret}
        todo = [it for it in picked if it["id"] in rows
                and (which == "all" or it.get("wording", "original") == "original")]

        def one(it):
            head = HEADLINE.get(it.get("parent") or it["id"])
            old, new = changed(head[0] if head else str(fidx[source[it["source"]]["fact_ids"][0]]["value"]))
            ctx, n_swapped = [], 0
            for cid in rows[it["id"]]["retrieved"]:
                text, n = swap(by_id[cid].text, old, new)
                for a, b in (head[1] if head else []):
                    text = text.replace(a, b)
                n_swapped += n
                ctx.append(replace(by_id[cid], text=text))
            rec = {"setup": label, "id": it["id"], "parent": it.get("parent") or it["id"],
                   "capability": it.get("capability_base") or it["capability"],
                   "wording": it.get("wording", "original"), "old": old, "new": new, "swapped": n_swapped,
                   "known_closed_book": (it.get("parent") or it["id"]) in known}
            if not n_swapped:
                return dict(rec, verdict="figure not in context")
            res = llm.chat_json(system.format(doc=config.DOC_DESCRIPTION), build_prompt(it["question"], ctx),
                                model=model)
            text = res.get("answer", "") if res.get("found") else "NOT FOUND. " + str(res.get("answer", ""))
            return dict(rec, verdict=verdict(text, old, new), answer=text)

        out += parallel(one, todo)

    with open(config.ROOT / "results/earlier/v3" / "counterfactual_rows.jsonl", "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    cols = ["context", "memory", "both", "neither"]
    print("| setup | questions | figure changed in context | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 3) + "|")
    for label, *_ in SETUPS:
        for group, keep in (("all", lambda r: True), ("known closed-book", lambda r: r["known_closed_book"]),
                            ("not known", lambda r: not r["known_closed_book"])):
            rs = [r for r in out if r["setup"] == label and keep(r)]
            live = [r for r in rs if r["swapped"]]
            c = Counter(r["verdict"] for r in live)
            print(f"| {label} | {group}: {len(rs)} | {len(live)} | " + " | ".join(str(c[k]) for k in cols) + " |")


if __name__ == "__main__":
    main()
