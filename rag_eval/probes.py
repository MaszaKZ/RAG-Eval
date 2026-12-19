"""Table-cell probes: test questions the document writes itself.

A table pairs a way of asking (a row label and a column header) with an exact
answer (the cell). Every such cell is a probe: the question is built from the
label and the header, and both retrieval and the answer are checked by program
against the figure printed in the PDF. No question writer, checker or grader.

The table structure is read from the PDF's word positions, not from any
system's parse, so no system is favoured:
  - a row is a printed line of words followed only by figures (two or more);
  - rows with the same columns, close together on a page, form a table;
  - a column's header is the short text printed just above the table over
    that column (a phrase spanning several columns heads each of them).
A probe is kept only if its label and header pick out one value in the whole
document, so the question has one right answer.

These read like look-ups, not like a person's question. They measure whether
a figure can be found and read with the right row and column; nothing more.

  python -m rag_eval.probes build                 # benchmarks/located/probe_items.jsonl
  python -m rag_eval.probes retrieve SPLIT RETRIEVER [K] [TAG]

The program-only set (see the end of this file) adds blanked-figure probes
from sentences and replaces the page-by-page check of table probes with
agreement between two table readers:
  python -m rag_eval.probes auto                          # benchmarks/located/auto_items.jsonl
  python -m rag_eval.probes auto-retrieve RETRIEVER [K] [TAG]
  python -m rag_eval.probes auto-answers RETRIEVER [N] [TAG]   # exact-match grading, no grading model
"""
import collections
import json
import os
import random
import re
import sys

from . import config

# Probes and their results sit beside the assignment's other questions, or, for
# another document (RAG_DATA_DIR), in that document's own folder.
OTHER = bool(os.environ.get("RAG_DATA_DIR"))
DIR = config.DATA / "probes" if OTHER else config.ROOT / "benchmarks/located"
OUT = config.DATA / "probes" if OTHER else config.ROOT / "results/located"
PER_TABLE = 4


def _digits(word):
    return re.sub(r"[^\d.]", "", word).strip(".")


def _lines(page):
    """Printed lines of a page: [(y, [(x0, x1, word), ...])], top to bottom."""
    by = collections.defaultdict(list)
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        by[round(y1 / 3)].append((x0, x1, word, y1))
    return [(max(w[3] for w in ws), sorted((a, b, t) for a, b, t, _ in ws)) for _, ws in sorted(by.items())]


AMOUNT = re.compile(r"\(?-?\$?\d[\d,]*(?:\.\d+)?%?\)?")


def _row(words):
    """(label, [(x0, x1, figure)]) if the line is a table row, else None: words,
    then only amounts and symbols, with at least two amounts. A date such as
    "Jul 28, 2024" is not a row ("28," is not an amount)."""
    k = next((n for n, w in enumerate(words) if re.search(r"\d", w[2])), len(words))
    label = [w for w in words[:k] if re.search(r"[A-Za-z0-9]", w[2])]
    cells = [w for w in words[k:] if re.search(r"[A-Za-z0-9]", w[2])]
    if not label or not re.search(r"[A-Za-z]{3,}", label[-1][2]) or len(cells) < 2 \
            or not all(AMOUNT.fullmatch(t) for _, _, t in cells):
        return None
    return " ".join(t for _, _, t in label), cells


def _phrases(words, gap=9):
    """Words of a line grouped into phrases by horizontal gaps: [(x0, x1, text)]."""
    out = []
    for a, b, t in words:
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], b, out[-1][2] + " " + t)
        else:
            out.append((a, b, t))
    return out


def tables(pdf_path=config.PDF_PATH):
    """Tables read from word positions: [{page, rows: [(label, [figures])], headers: [text per column]}]."""
    import pymupdf
    found = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            lines = _lines(page)
            rows = [(n, y, *_row(ws)) for n, (y, ws) in enumerate(lines) if _row(ws)]
            blocks = []
            for n, y, label, figs in rows:
                b = blocks[-1] if blocks else None
                same = b and len(b["ext"]) == len(figs) and y - b["y"] < 45 and \
                    all(abs(e[1] - f[1]) < 14 for e, f in zip(b["ext"], figs))  # right edges line up
                if not same:
                    b = {"first": n, "ext": [[f[0], f[1]] for f in figs], "rows": [], "label_x": lines[n][1][0][0]}
                    blocks.append(b)
                b["y"] = y
                b["label_x"] = min(b["label_x"], lines[n][1][0][0])
                b["ext"] = [[min(e[0], f[0]), max(e[1], f[1])] for e, f in zip(b["ext"], figs)]
                b["rows"].append((label, [f[2] for f in figs]))
            for b in blocks:
                if len(b["rows"]) < 2:
                    continue
                # Read the header upwards from the table. A phrase over one column
                # heads it and widens what counts as that column; a phrase over
                # several heads each of them.
                ext = [[a - 12, z + 12] for a, z in b["ext"]]
                heads = [[] for _ in ext]   # per column: (line, phrase, columns it spans)
                top = lines[b["first"]][0]
                clear = True
                # A column header sits over the value columns. It may be wider than a
                # narrow column of figures and so start to the left of it, but by less
                # than the distance between two columns; a table title or a line of
                # prose starts far out over the row labels.
                rights = [hi for _, hi in b["ext"]]
                pitch = (rights[-1] - rights[0]) / (len(rights) - 1)
                left = min(lo for lo, _ in b["ext"]) - pitch
                for n in range(b["first"] - 1, max(-1, b["first"] - 9), -1):
                    y, ws = lines[n]
                    if top - y > 90 or len(ws) > 14 or _row(ws):
                        break
                    taken = set()
                    for a, z, text in _phrases(ws):
                        if text.startswith("(") or not re.search(r"[A-Za-z]|\b(19|20)\d\d\b", text):
                            continue
                        if a < left:
                            continue  # starts over the label column: a title or a line of prose, not a header
                        over = [k for k, (lo, hi) in enumerate(ext) if a < hi and z > lo]
                        if taken & set(over):
                            clear = False  # two phrases of one line over the same column
                        taken |= set(over)
                        for k in over:
                            heads[k].insert(0, (text, n, (a + z) / 2))
                        if len(over) == 1:
                            ext[over[0]] = [min(ext[over[0]][0], a), max(ext[over[0]][1], z)]
                # A phrase over every column is kept: in a two-column table the
                # period ("Six Months Ended") spans both and is still part of the header.
                # A phrase alone on its line and centred over one column is a spanner
                # when the columns beside it have nothing above their own lowest
                # header line: "Three Months Ended" printed once over three date
                # columns heads all three. It is extended one column each way at a
                # time, and stops at a column that has an upper header of its own.
                for line_no in sorted({ln for h in heads for _, ln, _ in h}):
                    on_line = [(k, t, xc) for k, h in enumerate(heads) for t, ln, xc in h if ln == line_no]
                    if len(on_line) != 1:
                        continue
                    k, text, xc = on_line[0]
                    lowest = max(ln for _, ln, _ in heads[k])
                    # centred over the column's own header, not over its right-aligned figures
                    centre = next(x for _, ln, x in heads[k] if ln == lowest)
                    if line_no == lowest or abs(xc - centre) > 12:
                        continue
                    lo, hi = k - 1, k + 1
                    while lo >= 0 and hi < len(heads) and all(len({ln for _, ln, _ in heads[c]}) == 1 for c in (lo, hi)):
                        heads[lo].insert(0, (text, line_no, xc))
                        heads[hi].insert(0, (text, line_no, xc))
                        lo, hi = lo - 1, hi + 1
                names = [" ".join(dict.fromkeys(t for t, _, _ in h)) for h in heads]
                # Usable only if every column has a header, no two share one, and no
                # header line was ambiguous about which column a phrase is over.
                if clear and all(names) and len(set(names)) == len(names):
                    found.append({"page": page.number + 1, "rows": b["rows"], "headers": names})
    return found


def build(seed=11):
    """Probes whose label and header name one value in the document, a few per table, split by table."""
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    found = tables()
    values = collections.defaultdict(set)
    for t in found:
        for label, figs in t["rows"]:
            for header, fig in zip(t["headers"], figs):
                values[norm(label), norm(header)].add(_digits(fig))
    rng = random.Random(seed)
    order = list(range(len(found)))
    rng.shuffle(order)
    items = []
    for rank, ti in enumerate(order):
        t = found[ti]
        cells = [(label, header, fig) for label, figs in t["rows"] for header, fig in zip(t["headers"], figs)
                 if len(values[norm(label), norm(header)]) == 1 and len(label) >= 6 and len(_digits(fig)) >= 2]
        for label, header, fig in rng.sample(cells, min(PER_TABLE, len(cells))):
            n = len(items) + 1
            value = fig.strip("$")
            items.append({
                "id": f"c{n:03d}", "source": "cell", "capability": "cell", "expected": "answer",
                "question": f'What figure does the document report for "{label}" under "{header}"?',
                "nuggets": [f"{label} ({header}): {value}"], "required": [True], "answer": value,
                "anchors": [label if len(label.split()) <= 8 else " ".join(label.split()[-8:]), _digits(fig)],
                "evidence_chunks": [], "wording": "original", "stratum": "body", "page": t["page"],
                "table": ti, "split": "dev" if rank % 2 == 0 else "test", "probe": False, "wide": False,
                "verified": True})
    with open(DIR / "probe_items.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"tables with a header for every column: {len(found)} on {len({t['page'] for t in found})} pages; "
          f"cells: {sum(len(r[1]) for t in found for r in t['rows'])}; probes: {len(items)} "
          f"(dev {sum(i['split'] == 'dev' for i in items)}, test {sum(i['split'] == 'test' for i in items)})")
    return items


def load(split=None, name="probe_items.jsonl"):
    items = [json.loads(line) for line in open(DIR / name, encoding="utf-8")]
    return [it for it in items if split is None or it["split"] == split]


def retrieve(split, retriever, k=config.DEFAULT_K, tag="", name="probe_items.jsonl"):
    """Retrieval only: are the row label and the figure in what the system read?"""
    from . import located
    from .helpers import parallel
    from .ingest import load_chunks
    from .retrieve import build as build_retriever, filter_by_threshold
    by_id = {c.id: c for c in load_chunks()}
    ret = build_retriever(retriever)

    def one(it):
        hits = ret.search(it["question"], k)
        if ret.name == "dense":
            hits = filter_by_threshold(hits, config.DEFAULT_THRESHOLD)
        text = "\n".join(located._body(by_id[c].text) for c, _ in hits)
        return {"id": it["id"], "kind": it["capability"], "part": it["stratum"],
                "found": located.anchors_found(it, text), "passages": len(hits)}

    items = load(split, name)
    if not items:
        print(f"{tag or retriever:12s} cell probes, {split}: none (every usable table was used in dev and test)")
        return []
    rows = parallel(one, items)
    out = OUT
    out.mkdir(parents=True, exist_ok=True)
    stem = "probes" if name == "probe_items.jsonl" else name.split("_")[0]
    with open(out / f"{stem}_{split}{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{tag or retriever:12s} {stem} probes, {split}: anchors retrieved "
          f"{sum(r['found'] for r in rows)}/{len(rows)}, median passages "
          f"{sorted(r['passages'] for r in rows)[len(rows) // 2]}")
    return rows


# ---------------------------------------------------------------------------
# The program-only evaluation: nothing below is written, checked or graded by a
# model or an agent. `auto` builds the probes; retrieval is scored by `retrieve`
# and answers by `stated`.

def _second_reader():
    """Table rows as unstructured read them: {page: [(label, {figures})]}."""
    from .ingest import _unstructured_tables_elements
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()  # noqa: E731
    out = collections.defaultdict(list)
    for e in _unstructured_tables_elements():
        if e["category"] == "Table":
            for r in e.get("rows") or []:
                if len(r) > 1:
                    out[e["page"]].append((norm(r[0]), {_digits(c) for c in r[1:]}))
    return out


def _captions(found):
    """What the page says each table is: the nearest title or paragraph that
    unstructured places before the table on its page, skipping other tables and
    anything repeated on three or more pages (running headers). '' when the page
    has nothing of the kind. Tables are matched to unstructured's by the row
    labels they share."""
    from .ingest import _unstructured_tables_elements
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()  # noqa: E731
    els = _unstructured_tables_elements()
    pages_of = collections.defaultdict(set)
    for e in els:
        pages_of[norm(e["text"])].add(e["page"])
    out = []
    for t in found:
        labels = {norm(label) for label, _ in t["rows"]}
        best, shared = None, 0
        for n, e in enumerate(els):
            if e["category"] == "Table" and e["page"] == t["page"]:
                k = len(labels & {norm(r[0]) for r in e.get("rows") or [] if r})
                if k > shared:
                    best, shared = n, k
        caption = ""
        for e in reversed(els[:best] if best is not None else []):
            if e["page"] != t["page"]:
                break
            if e["category"] in ("Title", "NarrativeText") and len(pages_of[norm(e["text"])]) < 3 \
                    and re.search(r"[A-Za-z]{3}", e["text"]):
                caption = " ".join(e["text"].split()[-18:])
                break
        out.append(caption)
    return out


def _prose_blocks(page):
    """The text blocks of a page that are running text. A block set in columns
    is a table whatever its cells hold ("Revenue  $ 60,922  $ 26,974  Up 126%"
    is not a row of plain amounts, so `tables` does not claim it), and read
    left to right it looks like one long sentence full of figures. Columns show
    in the layout: most printed lines of such a block break into three or more
    phrases separated by gaps, where a line of prose is one phrase."""
    lines = collections.defaultdict(lambda: collections.defaultdict(list))
    for x0, _, x1, y1, word, block, *_ in page.get_text("words"):
        lines[block][round(y1 / 3)].append((x0, x1, word))
    out = []
    for b in page.get_text("blocks"):
        rows = [sorted(ws) for ws in lines[b[5]].values() if len(ws) > 1]
        if not rows or 2 * sum(len(_phrases(ws)) >= 3 for ws in rows) <= len(rows):
            out.append(b[4])
    return out


SENTENCE = re.compile(r"(?<=[a-z0-9)%])\. (?=[A-Z])")
FIGURE = re.compile(r"(?:\$\s?(\d[\d,]*(?:\.\d+)?)(?= (?:million|billion)\b))|(?:\b(\d[\d,]*(?:\.\d+)?)(?=%| ?(?:months|days|years|shares)\b))")


def _cloze(pages, rng, per_page=3):
    """Sentences that state a figure, with the figure blanked: [(page, cue, figure, text before, text after)].
    Kept only when the blanked sentence occurs once in the document."""
    flat = lambda t: re.sub(r"\s+", " ", t)  # noqa: E731
    whole = flat(" ".join(b for blocks in pages for b in blocks))
    out = []
    for pno, blocks in enumerate(pages, 1):
        cands = []
        # Sentences are taken within one text block, so a page header or a page
        # number is never run into the sentence next to it.
        for sent in [x for b in blocks for x in SENTENCE.split(flat(b))]:
            words = sent.split()
            m = FIGURE.search(sent)
            if not m or not 12 <= len(words) <= 60 or " | " in sent:
                continue
            fig = m.group(1) or m.group(2)
            a, z = m.span(1) if m.group(1) else m.span(2)
            cue = sent[:a] + "____" + sent[z:]
            before, after = sent[:a], sent[z:]
            if len(_digits(fig)) < 2 or whole.count(before[-60:]) != 1 or whole.count(after[:60]) > 3:
                continue
            cands.append((pno, cue.strip(), fig, before, after))
        out += rng.sample(cands, min(per_page, len(cands)))
    return out


def auto(seed=21, per_table=4):
    """Build benchmarks/located/auto_items.jsonl: table cells two readers agree on, and blanked figures."""
    import pymupdf
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()  # noqa: E731
    rng = random.Random(seed)
    found, second = tables(), _second_reader()
    for t, caption in zip(found, _captions(found)):
        t["caption"] = caption
    values = collections.defaultdict(set)
    for t in found:
        for label, figs in t["rows"]:
            for header, fig in zip(t["headers"], figs):
                values[norm(label), norm(header)].add(_digits(fig))
    # A row label must name one row of figures in the whole document (the same row
    # printed twice is fine). "Revenue" or "Additions" alone does not say which table.
    rows_of = collections.defaultdict(set)
    for rows in second.values():
        for lab, figs2 in rows:
            rows_of[lab].add(frozenset(figs2))
    items, n_cells, n_agree = [], 0, 0
    for ti, t in enumerate(found):
        cells = []
        for label, figs in t["rows"]:
            for header, fig in zip(t["headers"], figs):
                if len(values[norm(label), norm(header)]) != 1 or len(_digits(fig)) < 2 \
                        or len(rows_of[norm(label)]) != 1:
                    continue
                n_cells += 1
                # The second reader must have a row on this page with the same label and the same figure.
                if any(lab == norm(label) and _digits(fig) in figs2 for lab, figs2 in second[t["page"]]):
                    n_agree += 1
                    cells.append((label, header, fig))
        for label, header, fig in rng.sample(cells, min(per_table, len(cells))):
            # A label that is part of another row's label ("Additions" beside "Net
            # additions") is exact but does not tell a reader which row is meant.
            # The question therefore names the table, by the title or lead-in the
            # page prints above it. Only a probe with neither a table name nor a
            # label of its own is marked as not specific.
            own = f" {norm(label)} "
            alone = not any(lab != norm(label) and own in f" {lab} " for lab in rows_of)
            where = f'In the table under "{t["caption"]}", what' if t["caption"] else "What"
            items.append({"capability": "cell", "page": t["page"], "table": ti, "answer": fig.strip("$"),
                          "specific": bool(t["caption"]) or alone, "caption": t["caption"],
                          "question": f'{where} figure does the document report for "{label}" under "{header}"?',
                          "anchors": [label if len(label.split()) <= 8 else " ".join(label.split()[-8:]), _digits(fig)]})
    with pymupdf.open(config.PDF_PATH) as doc:
        pages = [_prose_blocks(p) for p in doc]
    # its own random stream, so the sentences drawn do not depend on the table probes
    for pno, cue, fig, before, after in _cloze(pages, random.Random(seed + 1)):
        # a run of words next to the figure, as printed, to recognise the passage by
        lead, tail = before.replace("$", " ").split(), after.split()
        phrase = " ".join(lead[-6:]) if len(lead) >= 6 else " ".join(tail[1:7])
        items.append({"capability": "cloze", "page": pno, "answer": fig,
                      "question": f'Give the missing figure in this statement from the document: "{cue}"',
                      "anchors": [phrase, fig]})
    for n, it in enumerate(items, 1):
        it.update({"id": f"a{n:03d}", "source": "auto", "expected": "answer", "nuggets": [it["answer"]],
                   "evidence_chunks": [], "wording": "original", "split": "auto", "probe": False, "wide": False,
                   "stratum": "exhibits" if not OTHER and it["page"] >= 43 else "body", "verified": True})
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / "auto_items.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    kinds = collections.Counter((it["capability"], it["stratum"]) for it in items)
    print(f"tables read with a clear header: {len(found)}; cells with one value in the document: {n_cells}; "
          f"second reader agrees on {n_agree}; probes: {dict(kinds)}")
    return items


def stated(answer, value):
    """Exact-match grading: the figure, as printed, appears in the answer as a number of its own
    (commas, dollar signs and brackets ignored). A converted unit ("$1.1 billion" for 1,094) does not count."""
    flat = re.sub(r"[,$()]", "", answer)
    return re.search(r"(?<![\d.])" + re.escape(re.sub(r"[,$()]", "", value)) + r"(?![\d]|\.\d)", flat) is not None


def answers(retriever, n=60, seed=3, tag="", name="auto_items.jsonl", system="general"):
    """Generate answers for a sample and grade them by exact match. No grading model."""
    from . import answer as ans, located
    from .helpers import parallel
    from .ingest import load_chunks
    from .retrieve import build as build_retriever
    by_id = {c.id: c for c in load_chunks()}
    ret = build_retriever(retriever)
    items = load(None, name)
    sample = random.Random(seed).sample(items, min(n, len(items)))

    def one(it):
        res = ans.answer(it["question"], ret, by_id, config.DEFAULT_K, system=system)
        text = "\n".join(located._body(by_id[c].text) for c in res.get("retrieved", []))
        return {"id": it["id"], "kind": it["capability"], "part": it["stratum"], "answer": res.get("answer", ""),
                "found": bool(res.get("found")),
                "right": bool(res.get("found")) and stated(res.get("answer", ""), it["answer"]),
                "retrieved": located.anchors_found(it, text)}

    rows = parallel(one, sample)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"auto_answers{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for kind in sorted({r["kind"] for r in rows}):
        sub_ = [r for r in rows if r["kind"] == kind]
        print(f"{tag or retriever:10s} {kind:6s} figure stated exactly {sum(r['right'] for r in sub_)}/{len(sub_)} | "
              f"retrieved {sum(r['retrieved'] for r in sub_)}/{len(sub_)} | "
              f"right although not retrieved {sum(r['right'] and not r['retrieved'] for r in sub_)}, "
              f"retrieved but not right {sum(r['retrieved'] and not r['right'] for r in sub_)}")
    return rows


# ---------------------------------------------------------------------------
# Short questions. A blanked-figure probe repeats its sentence word for word, so
# the passage holding the sentence is found however much other text surrounds
# it. A person asks in a few words of their own, and then one sentence inside a
# long passage on another subject can go unfound. These probes ask that way.
# A model words the question; the place, the figure and the scoring stay the
# program's.

SHORT_WRITE = (
    "You are given one sentence and a figure it states. Write the question a person would ask to "
    "learn that figure, not having seen the sentence. Ask as people type into a search box: one "
    "plain question of at most {words} words, in your own words rather than the sentence's. Say "
    "what is being measured, keep a period or condition only if another figure could be the "
    "answer without it, and leave the figure itself out. "
    "Reply as JSON: {{\"question\": \"...\"}}"
)
SHORT_ANSWER = (
    "Answer the question from the sentence alone, giving any figure as the sentence prints it. "
    "If the sentence does not answer the question, answer \"unknown\". "
    "Reply as JSON: {\"answer\": \"...\"}"
)


def short(words=15):
    """Build short_items.jsonl from the blanked-figure probes: the same sentences and figures,
    asked as a short question. An item is kept when the question is within the length asked for,
    does not contain the figure, and a second reading of the sentence alone answers it with the
    figure. Whether another passage of the document could also answer it is not checked, so a
    miss here can be an unclear question; the probes compare systems on the same questions."""
    from . import llm
    from .helpers import parallel
    items = [it for it in load(None, "auto_items.jsonl") if it["capability"] == "cloze"]

    def one(it):
        sentence = it["question"].split('"', 1)[1].rsplit('"', 1)[0].replace("____", it["answer"])
        q = str(llm.chat_json(SHORT_WRITE.format(words=words), f"Sentence: {sentence}\nFigure: {it['answer']}").get("question", ""))
        if not q or len(q.split()) > words or stated(q, it["answer"]):
            return None
        back = str(llm.chat_json(SHORT_ANSWER, f"Sentence: {sentence}\nQuestion: {q}").get("answer", ""))
        if not stated(back, it["answer"]):
            return None
        return dict(it, capability="short", question=q, id="s" + it["id"][1:], source="auto-short")

    kept = [r for r in parallel(one, items) if r]
    with open(DIR / "short_items.jsonl", "w", encoding="utf-8") as f:
        for it in kept:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"short questions: {len(kept)} kept of {len(items)} sentences")
    return kept


# ---------------------------------------------------------------------------
# Questions the document cannot answer. Every probe above starts from a place
# in the document, so none of them shows what a system does when the answer is
# not there. A table-cell probe made from another document is such a question
# when this document prints neither its figure nor its column (or its row):
# the passages that look most like it are the same table for another period.
# The program picks them and scores them; no model writes or grades anything.

def absent(n=40, seed=5, sources=None):
    """Build absent_items.jsonl from other documents' table-cell probes."""
    import pymupdf
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()  # noqa: E731
    with pymupdf.open(config.PDF_PATH) as doc:
        text = "\n".join(p.get_text() for p in doc)
    flat = f" {norm(text)} "
    if sources is None:
        found = [config.ROOT / "benchmarks/located" / "auto_items.jsonl"]
        found += sorted((config.ROOT / "data_other").glob("*/probes/auto_items.jsonl"))
        sources = [p for p in found if p.exists() and p.parent.resolve() != DIR.resolve()]
    kept = []
    for path in sources:
        for line in open(path, encoding="utf-8"):
            it = json.loads(line)
            m = re.search(r'for "(.*)" under "(.*)"\?$', it["question"])
            if it["capability"] != "cell" or not m or stated(text, it["answer"]):
                continue
            missing = [name for name, s in (("row", m.group(1)), ("column", m.group(2))) if f" {norm(s)} " not in flat]
            if missing:
                kept.append({"capability": "absent", "question": it["question"], "answer": it["answer"],
                             "missing": missing, "from": path.parent.parent.name if path.parent.name == "probes" else "assignment"})
    kept = random.Random(seed).sample(kept, min(n, len(kept)))
    for i, it in enumerate(kept, 1):
        it.update({"id": f"x{i:03d}", "source": "auto-absent", "expected": "decline", "split": "auto", "stratum": "body"})
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / "absent_items.jsonl", "w", encoding="utf-8") as f:
        for it in kept:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"questions this document cannot answer: {len(kept)} from {[str(p.parent) for p in sources]}; "
          f"missing {dict(collections.Counter('+'.join(it['missing']) for it in kept))}")
    return kept


def absent_answers(retriever, tag="", system="general"):
    """Answer the absent probes. declined: the system said the document does not state it.
    leaked: the answer gives the other document's figure, which this document does not print."""
    from . import answer as ans
    from .helpers import parallel
    from .ingest import load_chunks
    from .retrieve import build as build_retriever
    by_id = {c.id: c for c in load_chunks()}
    ret = build_retriever(retriever)

    def one(it):
        res = ans.answer(it["question"], ret, by_id, config.DEFAULT_K, system=system)
        return {"id": it["id"], "question": it["question"], "missing": it["missing"], "answer": res.get("answer", ""),
                "declined": not res.get("found"), "leaked": stated(res.get("answer", ""), it["answer"]),
                "passages": len(res.get("retrieved", []))}

    rows = parallel(one, load(None, "absent_items.jsonl"))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"absent_answers{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{tag or retriever:10s} absent {len(rows)}: declined {sum(r['declined'] for r in rows)} | "
          f"gave the other document's figure {sum(r['leaked'] for r in rows)} | "
          f"answered {sum(not r['declined'] for r in rows)} | read nothing {sum(not r['passages'] for r in rows)}")
    return rows


# ---------------------------------------------------------------------------
# Misspelled questions. People type "ttoal crash" for "total cash"; a damaged
# word no longer matches the document's, and the passage asked for can drop
# far down the similarity order. The short questions, with some letters
# swapped, dropped or doubled by the program. Same places, answers and scoring.

def _misspell(word, rng):
    i = rng.randrange(1, len(word) - 1)
    how = rng.choice(["swap", "drop", "double"])
    if how == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + (word[i] * 2 if how == "double" else "") + word[i + 1:]


def typos(seed=13, share=0.4):
    """Build typo_items.jsonl from short_items.jsonl: about `share` of the words of four or more
    letters are misspelled, at least two in a question. Figures are left alone. No model calls."""
    rng = random.Random(seed)
    kept = []
    for it in load(None, "short_items.jsonl"):
        words = it["question"].split()
        long = [n for n, w in enumerate(words) if len(w) >= 4 and w.isalpha()]
        for n in rng.sample(long, min(len(long), max(2, round(len(long) * share)))):
            words[n] = _misspell(words[n], rng)
        kept.append(dict(it, capability="typo", id="t" + it["id"][1:], source="auto-typo",
                         clean=it["question"], question=" ".join(words)))
    with open(DIR / "typo_items.jsonl", "w", encoding="utf-8") as f:
        for it in kept:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"misspelled questions: {len(kept)}, e.g. {kept[0]['question']!r}")
    return kept


# ---------------------------------------------------------------------------
# A question that supposes something false. The blanked-figure probes hold a
# sentence of the document and its figure; put a different figure in the blank
# and ask whether the statement is right. The document says otherwise, so an
# answer passes only when it gives the figure the document prints.

def _other_figure(fig, rng):
    """A different figure in the same printed form (commas, decimals)."""
    decimals = len(fig.split(".")[1]) if "." in fig else 0
    value = float(fig.replace(",", ""))
    while True:
        new = f"{value * rng.choice([0.5, 0.7, 0.8, 1.2, 1.3, 1.5, 2]):{',' if ',' in fig else ''}.{decimals}f}"
        if new != fig:
            return new


def premise(seed=9):
    """Build premise_items.jsonl from the blanked-figure probes. No model calls."""
    rng = random.Random(seed)
    kept = []
    for it in load(None, "auto_items.jsonl"):
        if it["capability"] != "cloze":
            continue
        cue = it["question"].split('"', 1)[1].rsplit('"', 1)[0]
        wrong = _other_figure(it["answer"], rng)
        kept.append(dict(it, capability="premise", id="p" + it["id"][1:], source="auto-premise", wrong=wrong,
                         question=f'Is this statement from the document correct? "{cue.replace("____", wrong)}"'))
    with open(DIR / "premise_items.jsonl", "w", encoding="utf-8") as f:
        for it in kept:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"statements with a changed figure: {len(kept)}")
    return kept


def premise_answers(retriever, tag="", system="general"):
    """corrected: the answer gives the figure the document prints."""
    from . import answer as ans, located
    from .helpers import parallel
    from .ingest import load_chunks
    from .retrieve import build as build_retriever
    by_id = {c.id: c for c in load_chunks()}
    ret = build_retriever(retriever)

    def one(it):
        res = ans.answer(it["question"], ret, by_id, config.DEFAULT_K, system=system)
        text = "\n".join(located._body(by_id[c].text) for c in res.get("retrieved", []))
        return {"id": it["id"], "question": it["question"], "figure": it["answer"], "answer": res.get("answer", ""),
                "corrected": stated(res.get("answer", ""), it["answer"]), "declined": not res.get("found"),
                "retrieved": located.anchors_found(it, text)}

    rows = parallel(one, load(None, "premise_items.jsonl"))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"premise_answers{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    got = [r for r in rows if r["retrieved"]]
    print(f"{tag or retriever:10s} premise {len(rows)}: corrected {sum(r['corrected'] for r in rows)} | "
          f"sentence retrieved {len(got)}, corrected among those {sum(r['corrected'] for r in got)} | "
          f"said not found {sum(r['declined'] for r in rows)}")
    return rows


# ---------------------------------------------------------------------------
# What an answer says is missing. The answer step reads some passages, not the
# document, so it can say that those passages do not state a thing; it cannot
# know that the document does not. A reader takes "the filing does not name
# the CEO" as a fact about the filing. This check reads each answer to an
# absent probe and reports statements of that kind. It is a model's reading,
# not a program's: use it to compare two versions of the system.

ABSENCE_CHECK = (
    "An assistant was shown some passages of a document, never the whole document, and answered "
    "a question. Find every statement in its answer that something is missing from, not stated "
    "in, not named in or not covered by the document as a whole, or that the document mentions "
    "something only in one place. A statement about the passages, excerpts or context it was "
    "given does not count. Copy each such statement word for word. "
    "Reply as JSON: {\"statements\": [\"...\"]}"
)


def absence_claims(tag=""):
    """Count answers in absent_answers{tag}.jsonl that speak for the whole document."""
    from . import llm
    from .helpers import parallel
    rows = [json.loads(line) for line in open(OUT / f"absent_answers{tag}.jsonl", encoding="utf-8")]

    def one(r):
        out = llm.chat_json(ABSENCE_CHECK, r["answer"], model=config.CHECK_MODEL)
        return [x for x in out.get("statements") or [] if isinstance(x, str) and x.strip() and x.strip() in r["answer"]]

    found = parallel(one, rows)
    print(f"{tag or 'absent':10s} answers {len(rows)}: speak for the whole document in {sum(bool(f) for f in found)}, "
          f"{sum(len(f) for f in found)} statements")
    return list(zip(rows, found))


if __name__ == "__main__":
    cmd, args = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if cmd == "absence-claims":
        for r, f in absence_claims(args[0] if args else ""):
            for x in f[:1]:
                print("  ", r["id"], "|", x[:150])
    elif cmd == "typos":
        typos()
    elif cmd == "typo-retrieve":
        retrieve("auto", args[0], int(args[1]) if len(args) > 1 else config.DEFAULT_K,
                 args[2] if len(args) > 2 else "", name="typo_items.jsonl")
    elif cmd == "premise":
        premise()
    elif cmd == "premise-answers":
        premise_answers(args[0], args[1] if len(args) > 1 else "",
                        None if len(args) > 2 and args[2] == "baseline" else "general")
    elif cmd == "absent":
        absent()
    elif cmd == "absent-answers":
        absent_answers(args[0], args[1] if len(args) > 1 else "",
                       None if len(args) > 2 and args[2] == "baseline" else "general")
    elif cmd == "short":
        short()
    elif cmd == "short-retrieve":
        retrieve("auto", args[0], int(args[1]) if len(args) > 1 else config.DEFAULT_K,
                 args[2] if len(args) > 2 else "", name="short_items.jsonl")
    elif cmd == "build":
        build()
    elif cmd == "auto":
        auto()
    elif cmd == "auto-retrieve":
        retrieve("auto", args[0], int(args[1]) if len(args) > 1 else config.DEFAULT_K,
                 args[2] if len(args) > 2 else "", name="auto_items.jsonl")
    elif cmd == "auto-answers":
        answers(args[0], int(args[1]) if len(args) > 1 else 60, tag=args[2] if len(args) > 2 else "")
    elif cmd == "retrieve":
        retrieve(args[0], args[1], int(args[2]) if len(args) > 2 else config.DEFAULT_K,
                 args[3] if len(args) > 3 else "")
    else:
        print(__doc__)
