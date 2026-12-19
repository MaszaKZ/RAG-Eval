"""Fact index: every passage turned once into structured facts.

Numeric facts carry a metric, a scope, a period code and a value; statements
(policies, risks, drivers) carry a topic and a short paraphrase. Periods are
normalized to fixed codes so the program can match them:

    Q2FY25  three months ended Jul 28, 2024     Q2FY24  three months ended Jul 30, 2023
    H1FY25  six months ended Jul 28, 2024       H1FY24  six months ended Jul 30, 2023
    Q1FY25  three months ended Apr 28, 2024     FY24    fiscal year ended Jan 28, 2024
    AT_2024-07-28, AT_2024-01-28, AT_2024-04-28, ... point-in-time balances
    Q3FY25E  outlook for the quarter ending Oct 2024
    NONE    no period (standing facts)            OTHER:<text>

Extraction is one model call per passage, so the cost grows with the number of
passages, not with questions x passages. The program then keeps a fact only if
its quote is in the passage and, for numbers, its value is too.
"""
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from .. import config, llm
from ..ingest import load_chunks
from ..helpers import figures, same_figure

EXTRACT_SYSTEM = (
    "Extract the facts stated in a passage from {doc}.\n"
    "Numeric facts: one per value. metric is the line item or quantity as the filing names "
    "it (e.g. 'Revenue', 'Net income', 'Shares repurchased', 'Gross margin'); scope narrows "
    "it (segment, market platform, region, security type, line item group) or null; period "
    "is one code: Q2FY25 (three months ended Jul 28, 2024), Q2FY24 (three months ended Jul "
    "30, 2023), H1FY25 (six months ended Jul 28, 2024), H1FY24 (six months ended Jul 30, "
    "2023), Q1FY25 (three months ended Apr 28, 2024), FY24 (fiscal year ended Jan 28, 2024), "
    "AT_YYYY-MM-DD (a balance at a date), Q3FY25E (outlook for the next quarter), NONE, or "
    "OTHER:<text>. Use the [Columns: ...] lines to tell which period each table column is; "
    "spanning headers apply to consecutive column pairs in order. If you cannot tell the "
    "period of a number, use OTHER:unclear. value is the number as written; unit is one of "
    "USD_millions, USD_billions, USD_per_share, percent, shares_millions, count, other.\n"
    "Statements: facts that are not single numbers (an accounting policy, a risk, a reason "
    "for a change, a legal matter, a plan term). topic is a short noun phrase; text is a "
    "one-sentence paraphrase.\n"
    "quote: the shortest verbatim span of the passage that states the fact.\n"
    "Skip page numbers, note numbers and boilerplate. At most 40 facts.\n"
    'Reply as JSON: {{"facts": [{{"kind": "number", "metric": "...", "scope": null, '
    '"period": "Q2FY25", "value": "16,599", "unit": "USD_millions", "quote": "..."}}, '
    '{{"kind": "statement", "topic": "...", "period": "Q2FY25", "text": "...", "quote": "..."}}]}}'
)

PERIOD_RE = re.compile(r"^(Q[1-4]FY\d\d|H[12]FY\d\d|9MFY\d\d|FY\d\d|AT_\d{4}-\d\d-\d\d|Q[1-4]FY\d\dE|NONE|OTHER:.*)$")

# For several filings: NVIDIA's fiscal calendar, so each table column can be coded.
EXTRACT_SYSTEM_CORPUS = (
    "Extract the facts stated in a passage from {doc}. The passage starts with a [Source: ...] "
    "line naming its filing.\n"
    "NVIDIA's fiscal quarters end on these dates: Q1FY23 May 1, 2022; Q2FY23 Jul 31, 2022; "
    "Q3FY23 Oct 30, 2022; Q4FY23 and FY23 Jan 29, 2023; Q1FY24 Apr 30, 2023; Q2FY24 Jul 30, "
    "2023; Q3FY24 Oct 29, 2023; Q4FY24 and FY24 Jan 28, 2024; Q1FY25 Apr 28, 2024; Q2FY25 Jul "
    "28, 2024; Q3FY25 Oct 27, 2024; FY22 Jan 30, 2022.\n"
    "Numeric facts: one per value. metric is the line item or quantity as the filing names it; "
    "scope narrows it (segment, market platform, region, line item group) or null; period is one "
    "code: QnFYyy (the three months ending that quarter), H1FYyy (six months), 9MFYyy (nine "
    "months), FYyy (fiscal year), AT_YYYY-MM-DD (a balance at a date), QnFYyyE (an outlook for "
    "that quarter), NONE, or OTHER:<text>. Use the [Columns: ...] lines to tell which period each "
    "table column is; spanning headers apply to consecutive column pairs in order. If you cannot "
    "tell the period, use OTHER:unclear. value is the number as written; unit is one of "
    "USD_millions, USD_billions, USD_per_share, percent, shares_millions, count, other.\n"
    "Statements: facts that are not single numbers. topic is a short noun phrase; text is a "
    "one-sentence paraphrase.\n"
    "quote: the shortest verbatim span of the passage that states the fact.\n"
    "Skip page numbers, note numbers and boilerplate. At most 40 facts.\n"
    'Reply as JSON: {{"facts": [{{"kind": "number", "metric": "...", "scope": null, '
    '"period": "Q2FY25", "value": "16,599", "unit": "USD_millions", "quote": "..."}}, '
    '{{"kind": "statement", "topic": "...", "period": "Q2FY25", "text": "...", "quote": "..."}}]}}'
)


def _norm(s):
    return " ".join(re.sub(r"[^a-z0-9%$.]+", " ", (s or "").lower()).split())


_CANON = None


def key(f):
    """Grouping key for confusable facts: same canonical metric and scope."""
    global _CANON
    if _CANON is None:
        _CANON = canonical_map()
    metric = _CANON.get(f.get("metric"), f.get("metric"))
    return (_norm(metric), _norm(f.get("scope") or ""))


def _valid(f, text):
    flat, q = _norm(text), _norm(f.get("quote"))
    if not q or q not in flat:
        return "quote not in passage"
    if not PERIOD_RE.match(f.get("period") or ""):
        return "bad period code"
    if f.get("kind") == "number":
        val = figures(str(f.get("value", "")))
        if not val or not any(same_figure(val[0], p) for p in figures(text)):
            return "value not in passage"
    return None


_COLUMN_PERIODS = ("Q2FY25", "Q2FY24", "H1FY25", "H1FY24", "Q1FY25", "FY24", "Q1FY24", "Q3FY24",
                   "Q3FY25", "H1FY24", "9MFY24", "9MFY25", "FY23", "FY22", "Q1FY23", "Q2FY23", "Q3FY23")


def _unheaded_row(f, text):
    """True when the fact comes from a table row and no [Columns: ...] line
    precedes that row in the passage, and the period is a column period (a date
    in the row label itself, e.g. 'Balances, Jul 28, 2024', is fine)."""
    if f.get("period") not in _COLUMN_PERIODS:
        return False
    q = (f.get("quote") or "").strip()
    pos = text.find(q[:40]) if q else -1
    if pos < 0 or " | " not in text[pos:pos + max(len(q), 40)] and "|" not in q:
        return False
    return "[Columns:" not in text[:pos]


def extract(chunk, model=None):
    prompt = EXTRACT_SYSTEM_CORPUS if config.PARSER == "corpus" else EXTRACT_SYSTEM
    out = llm.chat_json(prompt.format(doc=config.DOC_DESCRIPTION),
                        f"Passage (pages {chunk.page_start}-{chunk.page_end}):\n{chunk.text}",
                        model=model or config.CHECK_MODEL)
    kept, rejected = [], []
    for f in out.get("facts") or []:
        if not isinstance(f, dict):
            continue
        reason = _valid(f, chunk.text)
        f = dict(f, chunk=chunk.id, page=chunk.page_start)
        if not reason and f.get("kind") == "number" and _unheaded_row(f, chunk.text):
            # A table row with no column header before it in this passage: the
            # extractor can only have guessed the period, so do not trust it.
            f = dict(f, period="OTHER:unclear", period_guess=f.get("period"))
        (rejected if reason else kept).append(dict(f, reject=reason) if reason else f)
    return kept, rejected


def path():
    tag = f"{config.PARSER}_{config.CHUNK_MIN_TOKENS}_{config.CHUNK_MAX_TOKENS}"
    return config.DATA / f"facts_{tag}.jsonl"


def build_index(model=None):
    chunks = load_chunks()
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        results = list(pool.map(lambda c: extract(c, model), chunks))
    facts = [f for kept, _ in results for f in kept]
    rejected = [f for _, rej in results for f in rej]
    with open(path(), "w", encoding="utf-8") as fh:
        for i, f in enumerate(facts):
            fh.write(json.dumps(dict(f, id=f"f{i:05d}"), ensure_ascii=False) + "\n")
    reasons = defaultdict(int)
    for f in rejected:
        reasons[f["reject"]] += 1
    groups = confusable_groups(load_index())
    report = {"chunks": len(chunks), "facts": len(facts),
              "numbers": sum(f["kind"] == "number" for f in facts),
              "statements": sum(f["kind"] == "statement" for f in facts),
              "rejected": dict(reasons), "confusable_groups": len(groups),
              "unclear_period": sum(str(f.get("period", "")).startswith("OTHER:unclear") for f in facts)}
    print(json.dumps(report, indent=2))
    return report


def load_index():
    with open(path(), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def confusable_groups(facts):
    """Numeric facts sharing metric and scope with values for two or more
    distinct known periods. Asking for one of them makes the others distractors."""
    groups = defaultdict(list)
    for f in facts:
        if f["kind"] == "number" and not f["period"].startswith("OTHER"):
            groups[key(f)].append(f)
    out = {}
    for k, fs in groups.items():
        periods = {f["period"] for f in fs}
        if len(periods) >= 2:
            out[k] = fs
    return out


def matching(facts, metric, scope, period):
    """Facts whose metric and scope match a key and whose period equals the code."""
    k = key({"metric": metric, "scope": scope})
    return [f for f in facts if f["kind"] == "number" and key(f) == k and f["period"] == period]


# ---------------------------------------------------------------- metric names

MERGE_SYSTEM = (
    "These metric names were extracted from {doc}. Group the names that refer to exactly "
    "the same quantity, so a question about one is answered by a value under another (e.g. "
    "'Revenue' and 'Total revenue'). Keep apart related but different quantities: a level vs "
    "its growth or change, a total vs a share or percentage, a gross vs a net amount, an "
    "expense vs that expense as % of revenue. Give each group a short canonical name. Every "
    "input name must appear in exactly one group.\n"
    'Reply as JSON: {{"groups": [{{"canonical": "...", "names": ["...", "..."]}}]}}'
)


def _components(names, vecs, threshold):
    import numpy as np
    sims = vecs @ vecs.T
    parent = list(range(len(names)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(names)):
        for j in np.nonzero(sims[i, i + 1:] >= threshold)[0]:
            parent[find(i)] = find(i + 1 + int(j))
    comps = defaultdict(list)
    for i in range(len(names)):
        comps[find(i)].append(i)
    return list(comps.values())


def merge_metrics(threshold=0.75, max_size=30):
    """Map every metric name to a canonical name. Candidate clusters come from
    embedding similarity; a model decides which names in a cluster are the same
    quantity. Writes the map next to the fact index."""
    import numpy as np
    facts = load_index()
    names = sorted({f["metric"] for f in facts if f["kind"] == "number" and f.get("metric")})
    vecs = np.array(llm.embed(names))
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    clusters = []
    for comp in _components(names, vecs, threshold):
        if len(comp) <= max_size:
            clusters.append(comp)
        else:  # split oversized components with a stricter threshold
            sub = _components([names[i] for i in comp], vecs[comp], threshold + 0.1)
            clusters += [[comp[k] for k in s] for s in sub]
    system = MERGE_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    mapping = {}

    def one(cl):
        group = [names[i] for i in cl]
        if len(group) == 1:
            return {group[0]: group[0]}
        out = llm.chat_json(system, json.dumps(group, ensure_ascii=False), model=config.CHECK_MODEL)
        m = {}
        for g in out.get("groups") or []:
            for n in g.get("names") or []:
                if n in group:
                    m[n] = g.get("canonical") or n
        for n in group:  # names the model left out keep their own name
            m.setdefault(n, n)
        return m
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        for m in pool.map(one, clusters):
            mapping.update(m)
    out_path = path().with_name(path().stem + "_metric_map.json")
    out_path.write_text(json.dumps(mapping, indent=2, ensure_ascii=False), encoding="utf-8")
    canon = set(mapping.values())
    print(f"{len(names)} metric names -> {len(canon)} canonical; "
          f"{sum(len(c) > 1 for c in clusters)} multi-name clusters checked")
    return mapping


def canonical_map():
    p = path().with_name(path().stem + "_metric_map.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
