"""Does indexing questions beside each passage (RAG_QUESTIONS) move the answering passage up?

Similarity only, before any picking: for each question, are all its anchors in the 5 and in the
20 most similar passages, without and with the indexed questions. Costs embeddings only.

    python scripts/question_index.py
"""
import json
import os

# The improved system's settings, unless others are given.
for _name, _value in (("RAG_PARSER", "layout"), ("RAG_CONTEXT", "1"), ("RAG_UNITS", "paragraph"),
                      ("RAG_TRANSLATE", "1"), ("RAG_PROMPT_SET", "general")):
    os.environ.setdefault(_name, _value)

from rag_eval import config, located, probes, targeted  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402
from rag_eval.retrieve import Dense  # noqa: E402


def sets():
    tg = [it for it in targeted.load() if it.get("anchors")]
    out = {f"targeted: {b}": [it for it in tg if it["bottleneck"] == b] for b in ("short", "keywords", "reworded", "typos", "multi", "context", "many")}
    out["short questions (all)"] = probes.load(None, "short_items.jsonl")
    out["misspelled (all)"] = probes.load(None, "typo_items.jsonl")
    out["table cells and blanked figures (all)"] = probes.load(None, "auto_items.jsonl")
    newest = located.load("test2", probes=False)
    out["written, one place (newest round)"] = [it for it in newest if not it["wide"]]
    return out


def main():
    by_id = {c.id: c for c in load_chunks()}
    systems = {}
    for name, on in (("without", False), ("with", True)):
        config.QUESTIONS = on
        systems[name] = Dense()
    rows = []
    print("| Questions | n | top 5 without | top 5 with | top 20 without | top 20 with |\n|---|---|---|---|---|---|")
    for label, items in sets().items():
        got = {(name, k): 0 for name in systems for k in (5, 20)}
        for it in items:
            for name, dense in systems.items():
                hits = dense.search(it["question"], 20)
                for k in (5, 20):
                    text = "\n".join(located._body(by_id[c].text) for c, _ in hits[:k])
                    found = located.anchors_found(it, text)
                    got[name, k] += found
                    rows.append({"set": label, "id": it["id"], "index": name, "k": k, "found": found})
        print(f"| {label} | {len(items)} | {got['without', 5]} | {got['with', 5]} | {got['without', 20]} | {got['with', 20]} |")
    targeted.OUT.mkdir(parents=True, exist_ok=True)
    with open(targeted.OUT / "question_index_ranks.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
