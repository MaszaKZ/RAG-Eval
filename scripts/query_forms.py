"""Does searching with a made-up answer (HyDE) or a reworded question move the answering passage up?

Similarity only, before any picking: for each question, are all its anchors in the 5 and in the
20 most similar passages. Each new question costs two small model calls and their embeddings.

    python scripts/query_forms.py --max-usd 0.05

Without --max-usd only saved calls are used, and a call to the API is an error.
"""
import argparse
import json
import os

# The improved system's settings, unless others are given.
for _name, _value in (("RAG_PARSER", "layout"), ("RAG_CONTEXT", "1"), ("RAG_UNITS", "paragraph"),
                      ("RAG_TRANSLATE", "1"), ("RAG_PROMPT_SET", "general")):
    os.environ.setdefault(_name, _value)
os.environ.setdefault("RAG_RUN_TAG", "query_forms")
from question_index import sets  # noqa: E402
from rag_eval import config, llm, located, targeted  # noqa: E402
from rag_eval.helpers import parallel  # noqa: E402
from rag_eval.ingest import load_chunks  # noqa: E402
from rag_eval.retrieve import Dense  # noqa: E402

FORMS = {"as asked": "", "HyDE": "hyde", "reworded": "rewrite"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--max-usd", type=float, default=0.0)
    cap = p.parse_args().max_usd
    tag, client = os.environ["RAG_RUN_TAG"], llm.client

    def spent():
        return sum(r["cost"] for r in llm.usage(tag).values())
    before = spent()

    def capped():
        if spent() - before >= cap:
            raise RuntimeError(f"stopped at the cap of ${cap:.2f}" if cap else "a call is not saved; --max-usd allows new ones")
        return client()
    llm.client = capped
    by_id, dense = {c.id: c for c in load_chunks()}, Dense()
    found, groups = {}, sets()
    # The question as asked already finds all 109 of these, so they cannot show a gain.
    del groups["table cells and blanked figures (all)"]
    groups["written, several places (newest round)"] = [it for it in located.load("test2", probes=False) if it["wide"]]
    for name, form in FORMS.items():
        config.QUERY_FORM = form
        for label, items in groups.items():
            def one(it):
                hits = dense.search(it["question"], 20)
                return [located.anchors_found(it, "\n".join(located._body(by_id[c].text) for c, _ in hits[:k]))
                        for k in (5, 20)]
            found[name, label] = parallel(one, items)
    print("| Questions | n | " + " | ".join(f"top {k}, {n}" for k in (5, 20) for n in FORMS) + " |\n|---|---|" + "---|" * 6)
    for label, items in groups.items():
        print(f"| {label} | {len(items)} | "
              + " | ".join(str(sum(r[j] for r in found[n, label])) for j in (0, 1) for n in FORMS) + " |")
    targeted.OUT.mkdir(parents=True, exist_ok=True)
    with open(targeted.OUT / "query_forms.jsonl", "w", encoding="utf-8") as f:
        for (name, label), rows in found.items():
            for it, (five, twenty) in zip(groups[label], rows):
                f.write(json.dumps({"form": name, "set": label, "id": it["id"], "top5": five, "top20": twenty}) + "\n")
    print(f"\nspent ${spent() - before:.4f}")


if __name__ == "__main__":
    main()
