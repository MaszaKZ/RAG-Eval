"""What happens to retrieval when a document is one of several.

Three filings of the same company each have an index of their own. Every probe made from one
filing (table cells, blanked figures, short questions) is searched for twice: in its own
filing's index, and in all three at once. By similarity alone, embeddings only.

A probe counts as found only when its anchors are in passages of its own filing: the same
figure printed as a comparative in another filing does not count.

Run under the improved system's settings:

    RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_TRANSLATE=1 python scripts/several_filings.py
"""
import json

from rag_eval import config, located
from rag_eval.retrieve import Multi

FILINGS = {"10q_fy25q2": config.ROOT / "data", "10k_fy24": config.ROOT / "data_other" / "10k",
           "10q_fy25q3": config.ROOT / "data_other" / "10q_fy25q3"}
PROBES = {"10q_fy25q2": config.ROOT / "benchmark_located", "10k_fy24": config.ROOT / "data_other" / "10k" / "probes",
          "10q_fy25q3": config.ROOT / "data_other" / "10q_fy25q3" / "probes"}
KINDS = {"table cells": ("auto_items.jsonl", "cell"), "blanked figures": ("auto_items.jsonl", "cloze"),
         "short questions": ("short_items.jsonl", "short")}


def main(depth=100):
    multi = Multi(FILINGS)
    print(f"{sum(len(d.ids) for d in multi.parts.values())} passages in {len(FILINGS)} filings: "
          + ", ".join(f"{k} {len(d.ids)}" for k, d in multi.parts.items()))
    rows = []
    print("| Filing | Probes | n | Own index: top 5 | All three: top 5 | Own: top 20 | All three: top 20 | All three: top 100 | "
          "Top 20 from the right filing |\n|---|---|---|---|---|---|---|---|---|")
    for label in FILINGS:
        for kind, (name, cap) in KINDS.items():
            path = PROBES[label] / name
            items = [it for it in (json.loads(line) for line in open(path, encoding="utf-8"))
                     if it["capability"] == cap] if path.exists() else []
            if not items:
                continue
            got = {"own5": 0, "all5": 0, "own20": 0, "all20": 0, "all100": 0}
            right = 0
            for it in items:
                own = [(f"{label}:{c}", s) for c, s in multi.parts[label].search(it["question"], 20)]
                merged = multi.search(it["question"], depth)

                def found(hits):
                    text = "\n".join(located._body(multi.chunks[c].text) for c, _ in hits if c.startswith(label + ":"))
                    return located.anchors_found(it, text)
                r = {"filing": label, "kind": kind, "id": it["id"], "own5": found(own[:5]), "all5": found(merged[:5]),
                     "own20": found(own), "all20": found(merged[:20]), "all100": found(merged),
                     "right20": sum(c.startswith(label + ":") for c, _ in merged[:20]) / 20}
                rows.append(r)
                for k in got:
                    got[k] += r[k]
                right += r["right20"]
            print(f"| {label} | {kind} | {len(items)} | {got['own5']} | {got['all5']} | {got['own20']} | {got['all20']} | "
                  f"{got['all100']} | {right / len(items):.0%} |")
    out = config.ROOT / "results_targeted"
    out.mkdir(exist_ok=True)
    with open(out / "several_filings_ranks.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")




DOC = ("three filings of NVIDIA: the Form 10-K for fiscal year 2024 and the Forms 10-Q for the "
       "fiscal quarters ended July 28, 2024 and October 27, 2024")


def answers(n_each=8, n_other=20, seed=6, only=None):
    """Answers with the picking step over all three filings. Two kinds of question:
    short questions of each filing, and the table cells of the other two filings that the
    assignment's filing cannot answer on its own (benchmark_located/absent_items.jsonl), which
    the three together can. Right: the figure is stated as printed."""
    import random
    from rag_eval import answer as ans, sections
    from rag_eval.probes import stated
    rng = random.Random(seed)
    multi = Multi(FILINGS)
    ret = sections.picked_over(multi, FILINGS)
    config.DOC_DESCRIPTION = DOC
    todo = []
    for label in FILINGS:
        items = [json.loads(line) for line in open(PROBES[label] / "short_items.jsonl", encoding="utf-8")]
        todo += [("short question", label, it) for it in rng.sample(items, n_each)]
    other = [json.loads(line) for line in open(config.ROOT / "benchmark_located" / "absent_items.jsonl", encoding="utf-8")]
    back = {"10k": "10k_fy24", "10q_fy25q3": "10q_fy25q3"}
    todo += [("cell of another filing", back[it["from"]], it) for it in rng.sample(other, n_other)]
    rows = []
    for kind, label, it in todo[:only]:
        res = ans.answer(it["question"], ret, multi.chunks, config.DEFAULT_K, system="general")
        read = res.get("retrieved", [])
        text = "\n".join(located._body(multi.chunks[c].text) for c in read if c.startswith(label + ":"))
        rows.append({"kind": kind, "filing": label, "id": it["id"], "question": it["question"], "answer": res.get("answer", ""),
                     "right": stated(res.get("answer", ""), it["answer"]), "declined": not res.get("found"),
                     "passages": len(read), "from_right_filing": sum(c.startswith(label + ":") for c in read),
                     "retrieved": located.anchors_found(it, text) if it.get("anchors") else None})
    if only is None:
        with open(config.ROOT / "results_targeted" / "several_filings_answers.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("| Questions | Filing | n | Passage read | Figure right | Declined | Passages read from the right filing |\n|---|---|---|---|---|---|---|")
    for kind, label in dict.fromkeys((r["kind"], r["filing"]) for r in rows):
        sub = [r for r in rows if (r["kind"], r["filing"]) == (kind, label)]
        got = [r["retrieved"] for r in sub if r["retrieved"] is not None]
        print(f"| {kind} | {label} | {len(sub)} | {f'{sum(got)}/{len(got)}' if got else '-'} | {sum(r['right'] for r in sub)} | "
              f"{sum(r['declined'] for r in sub)} | {sum(r['from_right_filing'] for r in sub)}/{sum(r['passages'] for r in sub)} |")
    return rows


CROSS_BRIEF = """# Writing questions that need two filings

You are helping to test a system that answers questions about {doc}.
Read this brief and the file `cross_towrite.json` in the same folder, and nothing else in
the repository. Other files would show you the system being tested.

Each entry names one line of a table that appears in two of the filings, with the period
each filing reports for it and the two figures. No one filing prints both figures.

For each entry, write the question a reader would ask whose answer needs both: how the item
moved from the one period to the other, or what it was in each. Use a reader's words for
the item and say both periods plainly, so that each figure asked for is the only one that
fits. Do not name the filings, and leave both figures out.

Write `written/cross.json` in the same folder, as JSON:

{{"items": [{{"id": "<id>", "question": "..."}}]}}
"""


def cross_build(n=8, seed=11):
    """Pairs of table cells with the same row label in two filings, neither figure printed in
    the other filing, for an agent to word as one question."""
    import random
    import re
    from rag_eval.probes import stated
    text = {label: (d / "document_layout_ctx.txt").read_text(encoding="utf-8") for label, d in FILINGS.items()}
    rows = {}
    for label, d in PROBES.items():
        for line in open(d / "auto_items.jsonl", encoding="utf-8"):
            it = json.loads(line)
            m = re.search(r'for "(.*)" under "(.*)"\?$', it["question"])
            if it["capability"] == "cell" and m and "Change" not in m.group(2):
                rows.setdefault(m.group(1), []).append((label, m.group(2), it["answer"]))
    pairs = []
    for row, cells in rows.items():
        for i, (fa, pa, a) in enumerate(cells):
            for fb, pb, b in cells[i + 1:]:
                if fa != fb and pa != pb and pa.split()[0] == pb.split()[0] \
                        and not stated(text[fb], a) and not stated(text[fa], b):
                    pairs.append({"row": row, "first": {"filing": fa, "period": pa, "figure": a},
                                  "second": {"filing": fb, "period": pb, "figure": b}})
    rng = random.Random(seed)
    rng.shuffle(pairs)
    seen, kept = set(), []
    for p in pairs:  # one pair a row label
        if p["row"] not in seen and len(kept) < n:
            seen.add(p["row"])
            kept.append({"id": f"z{len(kept) + 1:03d}", **p})
    out = config.ROOT / "benchmark_targeted"
    (out / "cross_towrite.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "cross_brief.md").write_text(CROSS_BRIEF.format(doc=DOC), encoding="utf-8")
    print(f"{len(pairs)} usable pairs; {len(kept)} written to {out / 'cross_towrite.json'}")
    for k in kept:
        print(" ", k["id"], k["row"], "|", k["first"]["period"], "|", k["second"]["period"])


def cross_answers():
    """Answer the two-filing questions with the picking step over all three filings.
    Read: each figure's row is in passages read from its own filing. Right: both figures stated."""
    from rag_eval import answer as ans, sections
    from rag_eval.probes import stated
    out = config.ROOT / "benchmark_targeted"
    given = {e["id"]: e for e in json.loads((out / "cross_towrite.json").read_text(encoding="utf-8"))}
    written = json.loads((out / "written" / "cross.json").read_text(encoding="utf-8"))["items"]
    multi = Multi(FILINGS)
    ret = sections.picked_over(multi, FILINGS)
    config.DOC_DESCRIPTION = DOC
    rows = []
    for w in written:
        e = given[w["id"]]
        if any(stated(w["question"], e[k]["figure"]) for k in ("first", "second")):
            print("  dropped", w["id"], "(a figure is in the question)")
            continue
        res = ans.answer(w["question"], ret, multi.chunks, config.DEFAULT_K, system="general")
        read = res.get("retrieved", [])
        halves = []
        for k in ("first", "second"):
            text = "\n".join(located._body(multi.chunks[c].text) for c in read if c.startswith(e[k]["filing"] + ":"))
            halves.append(located.anchors_found({"anchors": [e["row"], e[k]["figure"].strip("()")]}, text))
        rows.append({"id": w["id"], "question": w["question"], "answer": res.get("answer", ""), "read": halves,
                     "stated": [stated(res.get("answer", ""), e[k]["figure"].strip("()")) for k in ("first", "second")],
                     "declined": not res.get("found"), "passages": len(read)})
    with open(config.ROOT / "results_targeted" / "several_filings_cross.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"two-filing questions {len(rows)}: both rows read {sum(all(r['read']) for r in rows)}, one {sum(any(r['read']) and not all(r['read']) for r in rows)}; "
          f"both figures stated {sum(all(r['stated']) for r in rows)}, one {sum(any(r['stated']) and not all(r['stated']) for r in rows)}; "
          f"median passages {sorted(r['passages'] for r in rows)[len(rows) // 2] if rows else 0}")
    return rows


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["cross"]:
        cross_build()
    elif sys.argv[1:2] == ["cross-answers"]:
        cross_answers()
    elif sys.argv[1:2] == ["answers"]:
        answers(only=int(sys.argv[2]) if len(sys.argv) > 2 else None)
    else:
        main()
