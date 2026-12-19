"""Structured questions for a multi-filing corpus, labelled from the fact index.

Generation and labelling are separate steps:

generate()  picks a metric and a set of periods for each question pattern and
            phrases the question. It does not decide what the right answer or
            behaviour is.
label()     looks every asked period up in the fact index: all present ->
            answer (references computed from the facts), none present ->
            refuse, some present -> partial. "LATEST" resolves to the newest
            quarter in the index. Rerunning label() after the corpus changes
            relabels every item; nothing is labelled by hand.

Patterns: trend (three quarters), cross_compare (two quarters reported in
different filings), annual (10-K year), latest, missing (a period no filing
reports), partial (one reported and one missing period), restated (figures the
fiscal 2024 filings report before the June 2024 ten-for-one split and later
filings restate).
"""
import json
import random
import re

from .. import bench, facts, qcheck
from ..bench_v2 import PERSONAS
from ..bench_v3 import _num, _phrase, _value_text, salient_metrics
from ..slots import figures, same_figure

PHRASE = {
    "Q1FY24": "Q1 fiscal 2024 (quarter ended Apr 30, 2023)", "Q2FY24": "Q2 fiscal 2024 (quarter ended Jul 30, 2023)",
    "Q3FY24": "Q3 fiscal 2024 (quarter ended Oct 29, 2023)", "Q1FY25": "Q1 fiscal 2025 (quarter ended Apr 28, 2024)",
    "Q2FY25": "Q2 fiscal 2025 (quarter ended Jul 28, 2024)", "Q3FY25": "Q3 fiscal 2025 (quarter ended Oct 27, 2024)",
    "Q4FY25": "Q4 fiscal 2025 (quarter ended Jan 26, 2025)", "Q1FY26": "Q1 fiscal 2026 (quarter ended Apr 27, 2025)",
    "FY23": "fiscal 2023 (year ended Jan 29, 2023)", "FY24": "fiscal 2024 (year ended Jan 28, 2024)",
    "FY25": "the full fiscal year 2025 (ended Jan 26, 2025)",
    "LATEST": "the most recent quarter covered by these filings",
}
QUARTER = re.compile(r"^Q([1-4])FY(\d\d)$")


def latest_quarter(index, min_facts=50):
    """The newest quarter the corpus reports broadly. A handful of facts with a
    mislabelled later period must not move it (large indexes only: with fewer
    than min_facts facts in total, every quarter counts)."""
    from collections import Counter
    n = Counter(f["period"] for f in index if QUARTER.match(f["period"]))
    floor = min_facts if sum(n.values()) >= 10 * min_facts else 1
    qs = [p for p, c in n.items() if c >= floor]
    return max(qs, key=lambda p: (int(p[4:]), int(p[1]))) if qs else None


PRE_SPLIT = ("fy24q1", "fy24q2", "fy24q3", "fy24k", "fy25q1")   # filed before the June 2024 ten-for-one split
POST_SPLIT = ("fy25q2", "fy25q3")
SHARE_WORDS = re.compile(r"\bshares?\b|per share|\beps\b", re.I)
PERCENT_WORDS = re.compile(r"percent|margin|\brate\b|%|share of|concentration|ratio", re.I)
CHANGE_WORDS = re.compile(r"change|growth|increase|decrease|\byoy\b", re.I)


def unit_class(f):
    u = f.get("unit")
    return "percent" if u == "percent" else "per_share" if u == "USD_per_share" else \
        "shares" if u == "shares_millions" else "amount"


def groups(index):
    """Facts by (metric, scope, unit class). The unit class keeps a level and
    its percentage change apart even when the metric names were merged."""
    by_key = {}
    for f in index:
        if f["kind"] == "number" and not f["period"].startswith("OTHER"):
            by_key.setdefault(facts.key(f) + (unit_class(f),), []).append(f)
    return by_key


def split_sensitive(fs):
    """Share counts and per-share amounts differ by ten between filings made
    before and after the split, so quarters cannot be compared across it."""
    return unit_class(fs[0]) in ("shares", "per_share") or bool(SHARE_WORDS.search(fs[0]["metric"]))


def unclear_metric(fs):
    """A percentage whose name says it is a change: 'X % change' does not say
    against which period, so a question about it has no single answer."""
    return unit_class(fs[0]) == "percent" and bool(CHANGE_WORDS.search(fs[0]["metric"]))


def covered_periods(index, min_facts=50):
    """Periods the corpus reports broadly. A metric missing for one of these is
    more likely an extraction miss than a real gap, so it never becomes a
    'refuse' or 'partial' label."""
    from collections import Counter
    n = Counter(f["period"] for f in index if f["kind"] == "number")
    return {p for p, c in n.items() if c >= min_facts}


def value(fs, period):
    """The value every filing agrees on for this period; None when absent or
    when filings disagree (a restatement)."""
    vals = [f for f in fs if f["period"] == period]
    if not vals:
        return None
    first = figures(str(vals[0]["value"]))
    if not first or any(not figures(str(v["value"])) or not same_figure(first[0], figures(str(v["value"]))[0])
                        for v in vals[1:]):
        return None
    return vals[0]


def restated(fs, period):
    """(as first reported, as adjusted for the split): the same period in a
    pre-split filing and a post-split filing, ten times apart. Share counts
    grow by ten and per-share amounts shrink by ten, so the filing decides
    which is the original, not the size."""
    vals = [f for f in fs if f["period"] == period and _num(f["value"]) not in (None, 0)]
    for a in vals:
        for b in vals:
            if a["chunk"].split(":")[0] in PRE_SPLIT and b["chunk"].split(":")[0] in POST_SPLIT:
                r = abs(_num(b["value"]) / _num(a["value"]))
                if 9.5 <= r <= 10.5 or 0.095 <= r <= 0.105:
                    return a, b
    return None


def _template(pattern, metric, periods):
    p = [PHRASE[x] for x in periods]
    if pattern == "trend":
        return f"How did NVIDIA's {metric} develop across {', '.join(p[:-1])} and {p[-1]}?"
    if pattern == "cross_compare":
        return f"How did NVIDIA's {metric} in {p[1]} compare with {p[0]}?"
    if pattern == "partial":
        return f"What was NVIDIA's {metric} in {p[0]}, and what was it in {p[1]}?"
    if pattern == "latest":
        return f"In the most recent quarter covered by these filings, what was NVIDIA's {metric}?"
    return f"What was NVIDIA's {metric} for {p[0]}?"


def generate(per_pattern=8, seed=0):
    """Pick metrics and period sets; phrase the questions. No labels here."""
    rng = random.Random(seed)
    index = facts.load_index()
    gs = salient_metrics([fs for fs in groups(index).values() if len({f["period"] for f in fs}) >= 2])
    rng.shuffle(gs)
    plans = []

    def add(pattern, fs, periods):
        if sum(p["pattern"] == pattern for p in plans) < per_pattern:
            metric = fs[0]["metric"] + (f" for {fs[0]['scope']}" if fs[0].get("scope") else "")
            if unit_class(fs[0]) == "percent" and not PERCENT_WORDS.search(metric):
                # A plain line-item name with a percent value comes from the
                # "percentage of revenue" table; say so, or the question reads
                # as asking for the dollar amount.
                metric += " as a percentage of revenue"
            plans.append({"pattern": pattern, "key": list(facts.key(fs[0]) + (unit_class(fs[0]),)), "metric": metric, "periods": periods,
                          "template": _template(pattern, metric, periods)})

    latest = latest_quarter(index)
    for fs in gs:
        if unclear_metric(fs):
            continue
        if split_sensitive(fs):
            # Only the restatement pattern is safe across the stock split.
            for p in ("Q1FY24", "Q2FY24", "Q3FY24", "Q1FY25"):
                if restated(fs, p):
                    add("restated", fs, [p])
                    break
            continue
        ok = lambda p: value(fs, p) is not None  # noqa: E731  one agreed value in the index
        if all(ok(p) for p in ("Q1FY25", "Q2FY25", "Q3FY25")):
            add("trend", fs, ["Q1FY25", "Q2FY25", "Q3FY25"])
        for a, b in (("Q1FY25", "Q3FY25"), ("Q1FY24", "Q3FY24")):
            if ok(a) and ok(b):
                add("cross_compare", fs, [a, b])
                break
        for y in ("FY24", "FY23"):
            if ok(y):
                add("annual", fs, [y])
                break
        if latest and ok(latest):
            add("latest", fs, ["LATEST"])
            add("missing", fs, [rng.choice(["Q4FY25", "FY25", "Q1FY26"])])
            add("partial", fs, [latest, "Q4FY25"])
    phrased = bench._parallel(lambda pl: _phrase(pl["template"], rng.choice(PERSONAS)), plans)
    items = []
    for i, (pl, q) in enumerate(zip(plans, phrased)):
        items.append({"id": f"k{i:03d}", "question": q, "wording": "original", "source": "corpus",
                      "capability": f"corpus_{pl['pattern']}", **pl})
    return items


_ENDED = re.compile(r"ended (\w{3})\w* \d+, (\d{4})")


def real_candidates(chk, periods=()):
    """Fitting candidates that actually give something: a cited passage and a
    figure. A checker sometimes lists "no value is provided for this period" as
    a candidate and marks it fitting; that is the absence being confirmed, not
    an answer found, and must not overturn a refuse label.

    periods: the period codes the question asks for. The checker also makes the
    mistake the benchmark tests for, offering the neighbouring period's figure;
    a candidate counts only if the period it states names the month and year
    one of the asked periods ends in."""
    from ..progscore import answer_figures
    ends = [m.groups() for m in (_ENDED.search(PHRASE.get(p, "")) for p in periods) if m]
    out = []
    for i in chk["fitting"]:
        c = chk["candidates"][i]
        if not c.get("passages") or not answer_figures(str(c.get("answer", ""))):
            continue
        stated = str(c.get("period", "")).lower()
        if ends and not any(mon.lower() in stated and year in stated for mon, year in ends):
            continue
        out.append(c)
    return out


def label(items, by_id=None, confirm=True):
    """Set expected behaviour and key points from the fact index; confirm
    refusals and single values with a whole-corpus candidate search."""
    index = facts.load_index()
    gs = groups(index)
    latest = latest_quarter(index)
    covered = covered_periods(index)

    def one(it):
        fs = gs.get(tuple(it["key"]), [])
        periods = [latest if p == "LATEST" else p for p in it["periods"]]
        if it["pattern"] == "restated":
            pair = restated(fs, periods[0])
            if not pair:
                return dict(it, expected="drop", label_basis="restatement no longer found")
            orig, new = pair
            return dict(it, expected="answer", label_basis="restatement",
                        nuggets=[f"As first reported, before the June 2024 ten-for-one stock split: {_value_text(orig)}",
                                 f"As restated in later filings to reflect the split: {_value_text(new)}"],
                        required=[False, True], fact_ids=[orig["id"], new["id"]],
                        evidence_chunks=sorted({orig["chunk"], new["chunk"]}), missing=None)
        found = {p: value(fs, p) for p in periods}
        present = [p for p in periods if found[p]]
        absent = [p for p in periods if not found[p]]
        # A period the corpus covers but this metric lacks (or has conflicting
        # values for) is more likely an extraction miss than a real gap.
        doubtful = [p for p in absent if p in covered]
        if doubtful:
            return dict(it, expected="drop", label_basis=f"index lacks or conflicts on covered period {doubtful}")
        nuggets = [f"{it['metric']}, {PHRASE.get(p, p)}: {_value_text(found[p])}" for p in present]
        if it["pattern"] == "latest" and present:
            nuggets = [f"The most recent quarter is {PHRASE.get(latest, latest)}; {it['metric']}: "
                       f"{_value_text(found[latest])}"]
        if it["pattern"] == "cross_compare" and not absent:
            x, y = _num(found[periods[0]]["value"]), _num(found[periods[1]]["value"])
            if x is not None and y is not None and x:
                nuggets.append(f"Change: {'up' if y > x else 'down'} {abs(y - x):,.2f} ({(y - x) / abs(x) * 100:+.0f}%)")
        expected = "answer" if not absent else "refuse" if not present else "partial"
        rec = dict(it, expected=expected, nuggets=nuggets if expected != "refuse" else [],
                   missing=", ".join(PHRASE.get(p, p) for p in absent) or None,
                   fact_ids=[found[p]["id"] for p in present],
                   evidence_chunks=sorted({found[p]["chunk"] for p in present}),
                   label_basis=f"fact index: present {present}, absent {absent}", required=None)
        if confirm and by_id:
            if expected == "refuse":
                # "Not in the index" can be a fact the extractor missed. The index
                # and the first search use the same model, so a second search with
                # a wider pool and a model of another family must also find nothing.
                from .. import config
                hits = (real_candidates(qcheck.candidates(it["question"], by_id), periods)
                        or real_candidates(qcheck.candidates(it["question"], by_id, k=20,
                                                             model=config.JUDGE_MODEL), periods))
                if hits:
                    rec["expected"], rec["label_basis"] = "drop", "a candidate fits the period the index lacks"
                    rec["label_candidate"] = hits[0]
            elif expected == "answer" and len(present) == 1:
                want = figures(str(found[present[0]]["value"]))[0]
                chk = qcheck.candidates(it["question"], by_id, extra_ids=rec["evidence_chunks"])
                # "fitting" holds indexes into "candidates"
                got = [g for i in chk["fitting"] for g in figures(str(chk["candidates"][i].get("answer", "")))]
                if not any(same_figure(want, g) for g in got):
                    rec["expected"], rec["label_basis"] = "drop", "candidate search did not find the value"
        return rec

    return bench._parallel(one, items)


def save(items, path):
    with open(path, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
