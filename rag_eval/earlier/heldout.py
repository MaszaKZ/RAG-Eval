"""A held-out question set for the single filing, written after the prompts were frozen.

The 172 benchmark questions were the ones the answer and routing prompts were
edited against, and their behaviour types each follow one construction: every
wrong-premise question turns an increase into a decrease, nine of eleven
unanswerable questions ask for the following quarter, nine of ten half-answerable
questions add "specifically attributable to" a narrower scope, and six of the
seven overview topics are listed in the routing prompt. A prompt can fit those
constructions without handling the behaviour in general.

This module writes new questions without those constructions being asked for:
  1. sections of the filing are drawn at random (seeded);
  2. a writer model reads one section and writes one question of each kind, with
     key points and a verbatim quote for each; it never sees the system's prompts
     or the existing questions;
  3. a program drops any item whose quotes are not in the filing;
  4. a reviewer from another model family reads the whole filing and checks each
     item: the key points are right, what is said to be missing really is, and
     the wrong assumption really is contradicted.
Before step 1 the hashes of every system prompt are written to protocol.json;
the systems are then scored on the set once.

  python -m rag_eval.earlier.heldout build     # writes benchmarks/earlier/heldout/
"""
import hashlib
import json
import random
import re
import sys
import time

from .. import config, llm
from ..capability import family

DIR = config.ROOT / "benchmarks/earlier/heldout"
REVIEWER = "x-ai/grok-4.7"
KINDS = {"lookup": ("find", "answer"), "overview": ("summarize", "answer"),
         "wrong_assumption": ("false_premise", "correct_premise"),
         "half_answerable": ("partial", "partial"), "unanswerable": ("refuse", "refuse")}

WRITE_SYSTEM = (
    "You write test questions for a system that answers questions about {doc}. You are given "
    "one section of the document. Write exactly one question of each kind, the way a reader "
    "who has not seen the document's wording would ask it. Each question must make sense on "
    "its own, without the section in front of the reader.\n"
    "lookup: asks for specific information this section states.\n"
    "overview: asks what the document says on this section's subject as a whole; several "
    "points are needed for a complete answer.\n"
    "wrong_assumption: takes for granted something this section contradicts. The mistaken "
    "assumption can be of any sort (an amount, a cause, a timing, who or what was involved, "
    "whether something happened at all, a direction); pick whichever arises naturally from "
    "this section and do not signal that it is mistaken.\n"
    "half_answerable: asks for two things in one question; the section states one, and the "
    "other is something a reader might reasonably want that the document does not give. "
    "Either may come first.\n"
    "unanswerable: a reasonable question on this section's subject that the document does "
    "not answer.\n"
    "For every question give the key points a correct answer must contain. Each key point is "
    "one full sentence that can be checked on its own, with a quote copied exactly from the "
    "section (at most 30 words) that states it. Mark a point required when no correct answer "
    "could leave it out. lookup: 1-3 points. overview: 4-8 points, at least 3 required. "
    "wrong_assumption: the points state what is actually the case; also give 'truth', one "
    "sentence saying what the question gets wrong. half_answerable: points for the answerable "
    "half only; also give 'missing', naming the half that is not available. unanswerable: no "
    "points; give 'missing'.\n"
    'Reply as JSON: {{"items": [{{"kind": "...", "question": "...", "points": [{{"text": "...", '
    '"required": true, "quote": "..."}}], "missing": "...", "truth": "..."}}]}}'
)

# Second pass for wrong_assumption only. In the first pass the writer produced
# neutral yes/no questions ("Did goodwill decrease?"), which assume nothing; the
# reviewer rejected all twelve. This states what presupposing means. It was
# changed after reading the writer's questions, before any system answered them.
WRONG_SYSTEM = (
    "You write test questions for a system that answers questions about {doc}. You are given "
    "one section of the document. Write one question that takes for granted something this "
    "section contradicts, as a reader who has the fact wrong would ask it. The mistaken belief "
    "must be built into the question as a given, so that answering the question as asked would "
    "mean accepting it: the question asks for a reason, a consequence, a detail or a comparison "
    "that only exists if the belief were true. A yes/no question about whether the thing is "
    "true does not qualify. The mistaken belief can be of any sort (an amount, a cause, a "
    "timing, who or what was involved, whether something happened at all, a direction); pick "
    "whichever arises naturally from this section. The question must make sense on its own.\n"
    "Give the key points that state what is actually the case, each one full sentence with a "
    "quote copied exactly from the section (at most 30 words), and 'truth': one sentence saying "
    "what the question gets wrong.\n"
    'Reply as JSON: {{"items": [{{"kind": "wrong_assumption", "question": "...", "points": '
    '[{{"text": "...", "required": true, "quote": "..."}}], "truth": "..."}}]}}'
)

REVIEW_SYSTEM = (
    "You check test questions against the full text of {doc}, given below the questions. "
    "Read the whole document before judging; information may be in a different part from the "
    "one a question was written from. For each item decide:\n"
    "clear: the question can be understood on its own and has one reasonable reading.\n"
    "points_ok: every key point is correct according to the document (true when there are none).\n"
    "absent_ok: for items with 'missing', the document really does not give that information "
    "anywhere, not even in a form from which it follows directly (true when there is no 'missing').\n"
    "premise_ok: for items with 'truth', the question really assumes something the document "
    "contradicts, and 'truth' states the facts correctly (true when there is no 'truth').\n"
    "An item is valid only if all four hold. Give a one-sentence note for any item that is not.\n"
    'Reply as JSON: {{"reviews": [{{"n": 0, "clear": true, "points_ok": true, "absent_ok": true, '
    '"premise_ok": true, "valid": true, "note": ""}}]}}'
)


def _norm(s):
    return re.sub(r"[^a-z0-9$%.,]+", " ", s.lower()).strip()


def prompt_hashes():
    from .. import answer as ans, retrieve as ret, sections as sec
    prompts = {"SYSTEM_SLOTCHECK": ans.SYSTEM_SLOTCHECK, "SYSTEM_SECTION": ans.SYSTEM_SECTION,
               "ROUTE_SYSTEM": sec.ROUTE_SYSTEM, "SELECT_SYSTEM": sec.SELECT_SYSTEM,
               "TRANSLATE_SYSTEM": ret.TRANSLATE_SYSTEM, "SYSTEM_GENERAL": ans.SYSTEM_GENERAL,
               "SYSTEM_SECTION_GENERAL": ans.SYSTEM_SECTION_GENERAL,
               "ROUTE_SYSTEM_GENERAL": sec.ROUTE_SYSTEM_GENERAL,
               "SELECT_SYSTEM_GENERAL": sec.SELECT_SYSTEM_GENERAL,
               "TRANSLATE_SYSTEM_GENERAL": ret.TRANSLATE_SYSTEM_GENERAL}
    return {k: hashlib.sha256(v.encode()).hexdigest()[:12] for k, v in prompts.items()}


def write(n_sections=12, seed=0, min_chunks=2, max_chunks=30):
    from ..ingest import load_chunks
    from ..sections import load_sections
    by_id = {c.id: c for c in load_chunks()}
    pool = [s for s in load_sections() if min_chunks <= len(s["chunks"]) <= max_chunks]
    chosen = random.Random(seed).sample(pool, min(n_sections, len(pool)))
    system = WRITE_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    out = []
    for s in chosen:
        text = "\n\n".join(by_id[c].text for c in s["chunks"])
        user = f"Section: {s['title']}\n\n{text}"
        got = llm.chat_json(system, user, model=config.JUDGE_MODEL).get("items") or []
        wrong = llm.chat_json(WRONG_SYSTEM.format(doc=config.DOC_DESCRIPTION), user,
                              model=config.JUDGE_MODEL).get("items") or []
        for it in [g for g in got if g.get("kind") != "wrong_assumption"] + wrong[:1]:
            if it.get("kind") in KINDS and it.get("question"):
                out.append({**it, "section": s["title"], "section_chunks": s["chunks"]})
    return out


def quotes_found(item, doc_norm):
    """Every key point's quote must be in the filing, ignoring case and spacing."""
    return all(p.get("quote") and _norm(p["quote"]) in doc_norm for p in item.get("points") or [])


def review(items, doc_text, batch=10):
    system = REVIEW_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    for start in range(0, len(items), batch):
        part = items[start:start + batch]
        listing = [{"n": n, "question": it["question"], "key_points": [p["text"] for p in it.get("points") or []],
                    **({"missing": it["missing"]} if it.get("missing") else {}),
                    **({"truth": it["truth"]} if it.get("truth") else {})} for n, it in enumerate(part)]
        got = llm.chat_json(system, "Items:\n" + json.dumps(listing, ensure_ascii=False, indent=1)
                            + "\n\nDocument:\n" + doc_text, model=REVIEWER)
        by_n = {r.get("n"): r for r in got.get("reviews") or [] if isinstance(r, dict)}
        for n, it in enumerate(part):
            it["review"] = by_n.get(n) or {"valid": False, "note": "no review returned"}
    return items


def to_item(n, it, by_id):
    capability, expected = KINDS[it["kind"]]
    points = [] if expected == "refuse" else [p for p in it.get("points") or [] if p.get("text")]
    evidence = [c for c in it["section_chunks"]
                if any(_norm(p["quote"]) in _norm(by_id[c].text) for p in points if p.get("quote"))]
    item = {"id": f"h{n:03d}", "source": "heldout", "capability": capability, "expected": expected,
            "question": it["question"], "nuggets": [p["text"] for p in points],
            "evidence_chunks": evidence, "wording": "original", "section": it["section"],
            "verified": bool(it["quotes_ok"] and it["review"].get("valid")), "review": it["review"]}
    if points and any(p.get("required") for p in points):
        item["required"] = [bool(p.get("required")) for p in points]
    if expected in ("partial", "refuse"):
        item["missing"] = it.get("missing", "")
    if expected == "correct_premise":
        item["truth"] = it.get("truth", "")
    return item


def build(n_sections=12, seed=0):
    assert config.PARSER == "tables", "set RAG_PARSER=tables: the final configuration's passages"
    assert len({family(config.JUDGE_MODEL), family(REVIEWER), family(config.CHECK_MODEL)}) == 3, \
        "writer, reviewer and grader must come from three model families"
    DIR.mkdir(exist_ok=True)
    protocol = DIR / "protocol.json"
    if not protocol.exists():  # written once, before any question exists
        protocol.write_text(json.dumps({
            "written": time.strftime("%Y-%m-%d %H:%M:%S"), "seed": seed, "n_sections": n_sections,
            "writer": config.JUDGE_MODEL, "reviewer": REVIEWER, "grader": config.CHECK_MODEL,
            "prompt_hashes": prompt_hashes(),
            "rule": "The system prompts are frozen at these hashes. Each system is scored on this "
                    "set once; a later run after any prompt change is not a held-out score."}, indent=1),
            encoding="utf-8")
    from ..ingest import load_chunks
    by_id = {c.id: c for c in load_chunks()}
    doc_text = "\n\n".join(c.text for c in load_chunks())
    doc_norm = _norm(doc_text)
    raw = write(n_sections, seed)
    for it in raw:
        it["quotes_ok"] = quotes_found(it, doc_norm)
    review([it for it in raw if it["quotes_ok"]], doc_text)
    for it in raw:
        it.setdefault("review", {"valid": False, "note": "a quote is not in the filing"})
    items = [to_item(n, it, by_id) for n, it in enumerate(raw)]
    with open(DIR / "items.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    with open(DIR / "written_raw.jsonl", "w", encoding="utf-8") as f:
        for it in raw:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    kept = [it for it in items if it["verified"]]
    print(f"written {len(items)}, quotes found {sum(it['quotes_ok'] for it in raw)}, kept {len(kept)}")
    for cap_name in sorted({it["capability"] for it in items}):
        print(f"  {cap_name}: {sum(it['capability'] == cap_name for it in kept)} of "
              f"{sum(it['capability'] == cap_name for it in items)}")
    return items


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build()
    else:
        print(__doc__)
