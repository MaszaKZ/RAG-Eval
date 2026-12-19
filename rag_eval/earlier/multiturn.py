"""Multi-turn follow-ups: can the system answer "and a year earlier?"

Each conversation has a first question (a metric in one period) with its
correct answer as the assistant turn, then a short follow-up that only makes
sense with that history. Two ways of handling it are compared:

    naive     retrieve with the follow-up as typed; the answer step sees the history
    condense  first rewrite the follow-up into a standalone question with the
              history (the system's answer model), then retrieve and answer

References come from the fact index, so they are correct by construction.
"""
import json
import random

from .. import config, llm
from ..helpers import parallel
from . import facts
from ..answer import SYSTEM_SLOTCHECK
from .bench_v3 import PERIOD_PHRASE, _distinct_value, _value_text, salient_metrics
from ..capability import ANSWER_SCORE_SYSTEM
from ..ingest import load_chunks
from ..retrieve import build, filter_by_threshold

FOLLOW = {  # first period -> (follow-up period, follow-up wording)
    "Q2FY25": [("Q2FY24", "And the same quarter a year earlier?"),
               ("H1FY25", "What about for the first half of the fiscal year?")],
    "AT_2024-07-28": [("AT_2024-01-28", "And at the end of January 2024?")],
    "H1FY25": [("H1FY24", "How does that compare with the first half of last year?")],
}

CONDENSE_SYSTEM = (
    "Rewrite the user's last message as a standalone search question about {doc}, using the "
    "conversation to fill in the metric, scope and period it refers to. Keep it short. "
    'Reply as JSON: {{"question": "..."}}'
)


def build_items(n=12, seed=0):
    rng = random.Random(seed)
    index = facts.load_index()
    groups = salient_metrics(list(facts.confusable_groups(index).values()))
    rng.shuffle(groups)
    items = []
    for fs in groups:
        for first, options in FOLLOW.items():
            a = _distinct_value(fs, first)
            if not a:
                continue
            for second, wording in options:
                b = _distinct_value(fs, second)
                if b:
                    scope = f" for {a['scope']}" if a.get("scope") else ""
                    q1 = f"What was NVIDIA's {a['metric']}{scope} {PERIOD_PHRASE[first]}?"
                    items.append({
                        "id": f"m{len(items):03d}", "turn1": q1, "answer1": _value_text(a),
                        "turn2": wording, "standalone": f"What was NVIDIA's {b['metric']}{scope} "
                                                        f"{PERIOD_PHRASE[second]}?",
                        "nuggets": [f"{b['metric']}{scope} {PERIOD_PHRASE[second]}: {_value_text(b)}"],
                        "fact_ids": [a["id"], b["id"]]})
                    break
            break
        if len(items) >= n:
            break
    return items


def _answer(question_for_retrieval, conversation, ret, by_id, k, threshold):
    hits = ret.search(question_for_retrieval, k)
    if ret.name == "dense":
        hits = filter_by_threshold(hits, threshold)
    ctx = "\n\n".join(f"[{c}] (pages {by_id[c].page_start}-{by_id[c].page_end})\n{by_id[c].text}"
                      for c, _ in hits)
    out = llm.chat_json(SYSTEM_SLOTCHECK.format(doc=config.DOC_DESCRIPTION),
                        f"{conversation}\n\nHere are the relevant texts:\n\n{ctx}\n\nAnswer the user's "
                        "last message.")
    return out, [c for c, _ in hits]


def run(retriever="dense", k=8, threshold=config.DEFAULT_THRESHOLD):
    items = build_items()
    by_id = {c.id: c for c in load_chunks()}
    ret = build(retriever)

    def one(it):
        conv = f"User: {it['turn1']}\nAssistant: {it['answer1']}\nUser: {it['turn2']}"
        res = {}
        for mode in ("naive", "condense"):
            q = it["turn2"]
            if mode == "condense":
                q = llm.chat_json(CONDENSE_SYSTEM.format(doc=config.DOC_DESCRIPTION), conv,
                                  model=config.CHAT_MODEL).get("question") or it["turn2"]
            out, ids = _answer(q, conv, ret, by_id, k, threshold)
            text = out.get("answer", "") if out.get("found") else "NOT FOUND. " + out.get("answer", "")
            sc = llm.chat_json(ANSWER_SCORE_SYSTEM.format(missing="-", truth="-"),
                               f"Question: {it['standalone']}\nExpected behaviour: answer\nKey points:\n1. "
                               f"{it['nuggets'][0]}\n\nSystem answer: {text}", model=config.CHECK_MODEL)
            pts = sc.get("points") or []
            res[mode] = {"retrieval_query": q, "answer": text,
                         "correct": bool(pts) and pts[0] == "covered" and bool(sc.get("behaviour_ok")),
                         "contradicted": bool(pts) and pts[0] == "contradicted"}
        return dict(it, **res)

    rows = parallel(one, items)
    out = config.ROOT / "results/earlier/v3" / "multiturn_rows.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for mode in ("naive", "condense"):
        print(f"{mode}: correct {sum(r[mode]['correct'] for r in rows)}/{len(rows)}, "
              f"contradicted {sum(r[mode]['contradicted'] for r in rows)}")
    return rows
