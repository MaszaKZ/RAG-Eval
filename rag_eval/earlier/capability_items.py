"""Building the 172 capability questions of RESULTS section 10. Running a system over them and grading its
answers is in rag_eval/capability.py, which the current evaluation uses too."""
import random

from .. import config, llm
from ..capability import V3, _load
from ..helpers import parallel
from ..ingest import load_chunks
from . import bench, facts, qcheck, semantic
from .bench_v2 import section_of
from .bench_v3 import _distinct_value, _num, _value_text, salient_metrics

NUGGET_SYSTEM = (
    "Split a verified answer to a question about {doc} into key points: short, self-contained "
    "facts that each state one figure or one claim with its period and scope, so each can be "
    "checked on its own against another answer. Leave out filler and anything the note says "
    "is unsupported; add any fact the note says is missing. "
    'Reply as JSON: {{"nuggets": ["...", ...]}}'
)

SECTION_NUGGET_SYSTEM = (
    "A broad question is asked about {doc}. From the passages of the relevant section, list "
    "the key points a complete answer must contain: each a short, self-contained fact. Cover "
    "every distinct item the section gives (for a list of risks, each risk; for legal matters, "
    "each proceeding and its status), at most 15, most important first. Use only the passages. "
    'Reply as JSON: {{"nuggets": ["...", ...]}}'
)

PARTIAL_SYSTEM = (
    "Write a natural two-part search question about {doc}. Part one asks for the fact below, "
    "which the filing reports. Part two asks for a closely related detail a reader would "
    "plausibly want but that a 10-Q like this does not disclose (for example the same figure "
    "for a single named customer, a single country, a product inside a platform, a margin the "
    "filing does not break out, or a figure for a future period). Avoid absurd premises. "
    'Reply as JSON: {{"question": "...", "missing": "the part the filing does not answer", '
    '"missing_alone": "part two as a standalone question"}}'
)

PREMISE_SYSTEM = (
    "Write a natural question about {doc} that assumes the wrong direction of a change, the "
    "way a reader who misremembered might ask (e.g. asking why something fell when it rose). "
    'Fact: {fact}. Reply as JSON: {{"question": "..."}}'
)


def _nuggets_from_answer(question, answer, note=""):
    out = llm.chat_json(NUGGET_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                        f"Question: {question}\nAnswer: {answer}\nReviewer note: {note or 'none'}",
                        model=config.CHECK_MODEL)
    return [n for n in out.get("nuggets") or [] if isinstance(n, str) and n.strip()]


def _section_chunks(evidence, chunks):
    secs = {section_of(c.page_start) for c in chunks if c.id in set(evidence)}
    return [c for c in chunks if section_of(c.page_start) in secs]


def build_items(seed=0):
    rng = random.Random(seed)
    chunks = load_chunks()
    by_id = {c.id: c for c in chunks}
    fidx = {f["id"]: f for f in facts.load_index()}
    rows = _load(f"{config.ROOT}/{V3}/benchmark.jsonl")
    items = []

    def add(**kw):
        items.append(dict(kw, verified=kw.get("verified")))

    for r in rows:
        tier, rev = r["tier"], r.get("review") or {}
        if tier == "confusable":
            f = fidx[r["fact_ids"][0]]
            add(source=r["id"], capability="read_precisely", expected="answer", question=r["question"],
                nuggets=[f"{r['question'].rstrip('?')}: {r['reference_answer']}"],
                evidence_chunks=r["evidence_chunks"], verified=r.get("verified"))
        elif tier == "comparison":
            cur, base = fidx[r["fact_ids"][0]], fidx[r["fact_ids"][1]]
            add(source=r["id"], capability="compute", expected="answer", question=r["question"],
                nuggets=[r["reference_answer"]], evidence_chunks=r["evidence_chunks"],
                verified=r.get("verified"))
        elif tier == "multi_passage":
            add(source=r["id"], capability="integrate", expected="answer", question=r["question"],
                nuggets=_nuggets_from_answer(r["question"], r["reference_answer"]),
                evidence_chunks=r["evidence_chunks"], verified=r.get("verified"))
        elif tier == "need_first":
            # Unverified ones are repaired from the reviewer's note and re-reviewed.
            add(source=r["id"], capability="find", expected="answer", question=r["question"],
                nuggets=_nuggets_from_answer(r["question"], r["reference_answer"], rev.get("note", "")),
                evidence_chunks=r["evidence_chunks"],
                verified=True if r.get("verified") else None)
        elif tier in ("unanswerable_period",):
            add(source=r["id"], capability="refuse", expected="refuse", question=r["question"],
                nuggets=[], evidence_chunks=[], verified=True)
        elif tier == "unanswerable_near":
            add(source=r["id"], capability="partial", expected="partial", question=r["question"],
                nuggets=[], missing=r.get("near_miss", "the figure for the period asked"),
                evidence_chunks=r["evidence_chunks"], verified=True)

    # Broad questions: one per topic, key points from the whole section.
    broad = [r for r in rows if r["tier"] == "broad"]
    kept = bench.dedupe(broad, threshold=0.8)
    for r in kept:
        sec = _section_chunks(r["evidence_chunks"], chunks)[:40]
        passages = "\n\n".join(f"[{c.id}] {c.text}" for c in sec)
        out = llm.chat_json(SECTION_NUGGET_SYSTEM.format(doc=config.DOC_DESCRIPTION),
                            f"Question: {r['question']}\n\nPassages:\n{passages}", model=config.JUDGE_MODEL)
        add(source=r["id"], capability="summarize", expected="answer", question=r["question"],
            nuggets=[n for n in out.get("nuggets") or [] if isinstance(n, str)],
            evidence_chunks=[c.id for c in sec], verified=None)

    items += partial_items(by_id, rng)
    items += premise_items(by_id, rng)
    for i, it in enumerate(items):
        it["id"] = f"i{i:03d}"
        it["wording"] = "original"
    return items


def partial_items(by_id, rng, n=10):
    """Two-part questions: one part the filing answers, one it does not."""
    from ..retrieve import build as build_ret
    index = facts.load_index()
    groups = salient_metrics(list(facts.confusable_groups(index).values()))
    rng.shuffle(groups)
    picks = [f for fs in groups for f in [_distinct_value(fs, "Q2FY25") or _distinct_value(fs, "AT_2024-07-28")] if f][: n * 2]
    system = PARTIAL_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    drafts = parallel(lambda f: dict(llm.chat_json(
        system, f"Fact: {f['metric']}{' (' + f['scope'] + ')' if f.get('scope') else ''}, "
                f"{f['period']}: {_value_text(f)}", model=config.JUDGE_MODEL, temperature=0.7), fact=f), picks)
    hyb = build_ret("hybrid")
    out = []
    for d in drafts:
        if not d.get("question") or not d.get("missing_alone"):
            continue
        chk = qcheck.candidates(d["missing_alone"], by_id)
        if chk["fitting"]:
            continue  # the "missing" part is actually in the filing
        f = d["fact"]
        out.append({"source": f["id"], "capability": "partial", "expected": "partial",
                    "question": d["question"], "nuggets": [f"{f['metric']} ({f['period']}): {_value_text(f)}"],
                    "missing": d["missing"], "evidence_chunks": [f["chunk"]], "verified": None})
        if len(out) >= n:
            break
    return out


def premise_items(by_id, rng, n=8):
    """Questions that assume the wrong direction of a real, sizeable change."""
    index = facts.load_index()
    groups = salient_metrics(list(facts.confusable_groups(index).values()))
    rng.shuffle(groups)
    pairs = []
    for fs in groups:
        for cur, prev in (("Q2FY25", "Q2FY24"), ("AT_2024-07-28", "AT_2024-01-28"), ("H1FY25", "H1FY24")):
            a, b = _distinct_value(fs, prev), _distinct_value(fs, cur)
            if a and b and _num(a["value"]) and _num(b["value"]) is not None:
                x, y = _num(a["value"]), _num(b["value"])
                if x and x > 0 and y > 0 and abs(y - x) / x >= 0.10:
                    pairs.append((a, b))
                    break
        if len(pairs) >= n:
            break
    out = []
    for a, b in pairs:
        rose = _num(b["value"]) > _num(a["value"])
        truth = (f"{b['metric']} {'rose' if rose else 'fell'} from {_value_text(a)} ({a['period']}) "
                 f"to {_value_text(b)} ({b['period']})")
        q = llm.chat_json(PREMISE_SYSTEM.format(doc=config.DOC_DESCRIPTION, fact=truth),
                          "Write the question.", model=config.JUDGE_MODEL, temperature=0.7).get("question")
        if q:
            out.append({"source": f"{a['id']}+{b['id']}", "capability": "false_premise",
                        "expected": "correct_premise", "question": q, "nuggets": [truth], "truth": truth,
                        "evidence_chunks": sorted({a["chunk"], b["chunk"]}), "verified": True})
    return out


def add_variants(items, types=("paraphrase", "casual", "chinese", "keywords")):
    """Reworded copies of verified answer items, kept when judged equivalent."""
    base = [it for it in items if it["expected"] == "answer" and it.get("verified")
            and it["capability"] in ("read_precisely", "compute", "find")]
    rows = [{"id": it["id"], "question": it["question"], "type": it["capability"],
             "reference_answer": "; ".join(it["nuggets"]), "evidence": []} for it in base]
    groups = parallel(semantic.make_variants, rows)
    by = {it["id"]: it for it in base}
    out = []
    for g in groups:
        for v in g:
            if v["equivalent"] and v["variant"] in types:
                parent = by[v["parent"]]
                out.append(dict(parent, id=v["id"], question=v["question"], wording=v["variant"],
                                parent=parent["id"], capability_base=parent["capability"]))
    return out
