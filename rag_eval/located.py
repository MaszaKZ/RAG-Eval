"""Questions sampled by place in the document, not by type.

The earlier question sets were built around kinds of question, half the
document was never asked about, and retrieval was judged by a model reading
the passages. Here:

  1. Places are drawn at random over the PDF's own text, so every part of the
     document is asked about in proportion to its length. The filing's body
     and its exhibits are drawn separately and reported separately.
  2. A writer agent sees the page as printed (an image) and the lines of the
     place, and writes the question a reader would bring that the place
     answers. It gives the answer and "anchors": the exact figures or short
     phrases a passage must contain to answer. No system's parse, prompt or
     earlier question is shown to it.
  3. A program checks that the anchors are on the page. A checker agent tries
     to prove each item wrong against the page and the rest of the document.
  4. Retrieval is scored by program, for any parser: are the anchors in the
     passages the system read?
  5. Half the places are "dev" and may be looked at when deciding about the
     system; the other half are "test" and are scored once.
A small probe set (questions the document does not answer, and questions that
assume something it contradicts) is written at every fourth place and reported
on its own.

A second round adds more places (so that differences between systems can be
told apart) and "wide" questions: a run of consecutive pages is drawn, and the
writer asks what a reader would want from those pages as a whole, with anchors
from several places in them. Retrieval on a wide question is the share of its
anchors that were read.

  python -m rag_eval.located spots      # freeze the system, draw the places, write the briefs
  python -m rag_eval.located more       # second round: more places and wide spans
  python -m rag_eval.located unseen 41 data/source.pdf ...   # places in another filing (see unseen())
  python -m rag_eval.located tocheck    # after the writers: anchors on the page, batches for checking
  python -m rag_eval.located assemble   # after the checkers: items.jsonl
  python -m rag_eval.located retrieval TAG RETRIEVER   # anchors found in what a run retrieved
  python -m rag_eval.located closedbook [dev|test]     # the answer model with no document
"""
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time

from . import config

# Another document (RAG_DATA_DIR) keeps its questions and their results in its own folder.
OTHER = bool(os.environ.get("RAG_DATA_DIR"))
DIR = config.DATA / "located" if OTHER else config.ROOT / "benchmarks/located"
OUT = DIR / "results" if OTHER else config.ROOT / "results/located"
STRATA = {"body": 48, "exhibits": 32}   # places per part
EXHIBITS_FROM = 43                       # first page of the exhibits in this PDF
REGION_LINES = 14

WRITER_BRIEF = """# Writing questions

You are writing questions to test a system that answers questions about {doc}.
You have been given some place files. Each names a page, shows the lines of one
region of that page, and points to an image of the whole page. Look at the
image: tables only make sense as printed.

Read this brief, your place files and their page images, and nothing else in
the repository. Other files would show you the system being tested.

For each place, write the question a reader of this document would actually
bring to it, which that region answers. The reader has not seen the page, so
the question must stand on its own and use a reader's words, not the page's
wording. Do not write a question whose answer the region does not state, and
do not aim for any particular kind of question: write what this place is for.

Give:
- "question";
- "answer": the correct answer, as briefly as it can be given in full;
- "points": what a correct answer must say, each one sentence that can be
  checked on its own, with "required" true when no correct answer could leave
  it out (1 to 5 points);
- "anchors": 1 to 4 strings copied exactly from the page, each a single figure
  as printed or a phrase of at most six words from one line, such that a
  passage holding all of them holds the answer.

If the place file says "Probes: yes", also give "probes", two more questions
about this place's subject:
- {{"kind": "unanswerable", "question": ..., "missing": what is asked for that
  the document is unlikely to give}};
- {{"kind": "wrong_assumption", "question": ..., "truth": one sentence on what
  the question gets wrong, "points": [...], "anchors": [...]}}. The question is
  asked by someone who has a fact on this page wrong and takes it as given, so
  that answering as asked would mean accepting it.

Write one file per place, `written/<place id>.json`, in the same folder as the
`spots` folder, as JSON:

{{"question": "...", "answer": "...", "points": [{{"text": "...", "required": true}}],
"anchors": ["..."], "probes": [...]}}
"""

CHECKER_BRIEF = """# Checking questions

Questions have been written about {doc}. You have been given some batch files.
Each item names a page; the page image is in `pages/`, and the text of the
whole document is in `textlayer.txt` (pages are marked). Read this brief, your
batch files, those page images and `textlayer.txt`, and nothing else in the
repository.

Your job is to try to prove each item wrong. Look at the page image for what
the page says. For what the rest of the document says, search `textlayer.txt`
under several wordings; do not read it from start to finish.

For each item decide:
- clear: the question stands on its own and has one reasonable reading.
- answer_ok: the answer and every point are correct according to the page.
- single: no other part of the document gives a different correct answer to
  the question as worded (true for items with "missing").
- absent_ok: for items with "missing", the document does not give that
  information anywhere, not even in a form from which it follows directly
  (true when there is no "missing").
- premise_ok: for items with "truth", the question takes for granted something
  the document contradicts, and "truth" is correct (true when there is no
  "truth").

An item is valid only if all five hold. For an item that is not valid, give a
one-sentence note saying what you found and where.

Write one file per batch, `checked/<batch id>.json`, in the same folder as the
`tocheck` folder, as JSON:

{{"reviews": [{{"n": 0, "clear": true, "answer_ok": true, "single": true,
"absent_ok": true, "premise_ok": true, "valid": true, "note": ""}}]}}
"""

WIDE_BRIEF = """# Writing wide questions

You are writing questions to test a system that answers questions about {doc}.
You have been given some span files. Each names a run of consecutive pages and
points to images of them. Look at the images: read the pages as printed.

Read this brief, your span files and their page images, and nothing else in
the repository. Other files would show you the system being tested.

For each span, write the question a reader of this document would bring to
those pages as a whole: something the pages deal with at length, whose full
answer has to be gathered from several places across them and could not be
given from any one paragraph or table row. The reader has not seen the pages,
so the question must stand on its own and use a reader's words. Do not aim for
any particular kind of question: write what these pages are for.

Give:
- "question";
- "answer": the correct answer in full, as briefly as that allows;
- "points": 4 to 8 things a correct answer must say, each one sentence that
  can be checked on its own, with "required" true when no correct answer could
  leave it out (at least 3 required);
- "anchors": 4 to 8 strings copied exactly from the pages, each a single figure
  as printed or a phrase of at most six words from one line, taken from the
  different places the answer comes from, at least one for every point.

Write one file per span, `written/<span id>.json`, in the same folder as the
`spots` folder, as JSON:

{{"question": "...", "answer": "...", "points": [{{"text": "...", "required": true}}],
"anchors": ["..."]}}
"""

MORE = {"body": 120, "exhibits": 60}   # second round of places
WIDE = {"body": 24, "exhibits": 16}    # runs of consecutive pages
WIDE_PAGES = 3
FRESH = {"places": {"body": 60, "exhibits": 25}, "wide": {"body": 8, "exhibits": 6}}  # third round, all test


def fresh(seed=9):
    """Third round: a test set drawn after the first one was opened up for diagnosis.
    Every place is 'test2'; nothing in it may be looked at before the system is fixed."""
    more(seed, FRESH["places"], FRESH["wide"], round_no=3, split="test2")


def _runs(text, n=8):
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def unseen(exhibits_from, known, seed=2026, places=None, wide_spans=None, shared=0.5):
    """A test on a filing the system was never adjusted on: places drawn as in the third round.

    Filings of one company repeat each other, so a place counts only if less than `shared` of its
    runs of eight words are in the `known` filings, the ones used while the system was built.
    Run with RAG_PDF and RAG_DATA_DIR set to the new filing. Every question is split "unseen"."""
    import pymupdf
    if not OTHER:
        raise SystemExit("Set RAG_PDF and RAG_DATA_DIR to the new filing first.")
    if (DIR / "spots.json").exists():
        raise SystemExit(f"{DIR} already has places; a test set is drawn once.")
    places, wide_spans = places or FRESH["places"], wide_spans or FRESH["wide"]
    seen = set()
    for path in known:
        with pymupdf.open(path) as doc:
            seen |= _runs(" ".join(page.get_text() for page in doc))

    def new(text):
        runs = _runs(text)
        return bool(runs) and len(runs & seen) / len(runs) < shared

    pages = _pages()
    lines_of = {n: [x for x in t.split("\n") if x.strip()] for n, t in enumerate(pages, 1)}
    rng = random.Random(seed)
    index, texts, refused = {}, {}, 0
    drawn = []
    for stratum, n in places.items():
        nos = [p for p in lines_of if (p >= exhibits_from) == (stratum == "exhibits")]
        weights = [len(pages[p - 1]) for p in nos]
        got, tries = [], 0
        while len(got) < n and tries < 20000:
            tries += 1
            page = rng.choices(nos, weights)[0]
            lines = lines_of[page]
            if len(lines) < 4:
                continue
            first = max(0, min(rng.randrange(len(lines)) - REGION_LINES // 2, len(lines) - REGION_LINES))
            last = min(len(lines), first + REGION_LINES)
            if any(p == page and first < b and a < last for p, a, b in got):
                continue
            if not new("\n".join(lines[first:last])):
                refused += 1
                continue
            got.append((page, first, last))
        drawn += [(stratum, *g) for g in got]
    spans = []
    for stratum, n in wide_spans.items():
        nos = [p for p in lines_of if (p >= exhibits_from) == (stratum == "exhibits")]
        starts = [p for p in nos if p + WIDE_PAGES - 1 in nos]
        got = []
        for p in rng.sample(starts, len(starts)):
            if len(got) < n and all(abs(p - q) >= WIDE_PAGES for q in got) and \
                    new("\n".join(pages[p - 1:p - 1 + WIDE_PAGES])):
                got.append(p)
        spans += [(stratum, p) for p in got]
    for sub in ("spots", "pages", "written", "checked"):
        (DIR / sub).mkdir(parents=True, exist_ok=True)
    with pymupdf.open(config.PDF_PATH) as doc:
        def image(page):
            path = DIR / "pages" / f"p{page:03d}.png"
            if not path.exists():
                doc[page - 1].get_pixmap(dpi=110).save(path)

        for k, (stratum, page, first, last) in enumerate(sorted(drawn, key=lambda x: (x[1], x[2])), 1):
            image(page)
            index[f"s{k:03d}"] = {"stratum": stratum, "page": page, "split": "unseen", "probes": False}
            texts[f"s{k:03d}"] = (f"Place s{k:03d}\nPage {page} of the document; page image: pages/p{page:03d}.png\n"
                                  "Probes: no\n\nThe region (text as stored in the PDF; see the image for the "
                                  "layout):\n\n" + "\n".join(lines_of[page][first:last]) + "\n")
        for k, (stratum, page) in enumerate(sorted(spans, key=lambda x: x[1]), 1):
            span = list(range(page, page + WIDE_PAGES))
            for q in span:
                image(q)
            index[f"w{k:03d}"] = {"stratum": stratum, "page": page, "pages": span, "split": "unseen",
                                  "probes": False, "wide": True}
            texts[f"w{k:03d}"] = (f"Span w{k:03d}\nPages {span[0]} to {span[-1]} of the document; page images: "
                                  + ", ".join(f"pages/p{q:03d}.png" for q in span) + "\n")
    for sid, text in texts.items():
        (DIR / "spots" / f"{sid}.txt").write_text(text, encoding="utf-8")
    (DIR / "textlayer.txt").write_text(
        "\n".join(f"\n===== page {n} =====\n{t}" for n, t in enumerate(pages, 1)), encoding="utf-8")
    for name, text in (("writer_brief.md", WRITER_BRIEF), ("checker_brief.md", CHECKER_BRIEF),
                       ("wide_brief.md", WIDE_BRIEF)):
        (DIR / name).write_text(text.format(doc=config.DOC_DESCRIPTION), encoding="utf-8")
    (DIR / "spots.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=config.ROOT).stdout.strip()
    files = ["ingest.py", "retrieve.py", "sections.py", "answer.py", "config.py", "capability.py"]
    (DIR / "protocol.json").write_text(json.dumps({
        "written": time.strftime("%Y-%m-%d %H:%M:%S"), "document": config.DOC_DESCRIPTION, "seed": seed,
        "places": places, "wide_spans": wide_spans, "exhibits_from_page": exhibits_from,
        "known_filings": [str(p).replace("\\", "/") for p in known], "shared_below": shared,
        "places_refused_as_repeats": refused, "system_commit": commit,
        "system_files": {f"rag_eval/{f}": hashlib.sha256((config.ROOT / "rag_eval" / f).read_bytes()).hexdigest()[:12]
                         for f in files},
        "rule": "Drawn before any of these questions existed, with the system fixed at system_files. Both systems "
                "are scored once. A score after any later change to the system is not a test score."},
        indent=1), encoding="utf-8")
    print("places", {s: sum(d[0] == s for d in drawn) for s in places}, "wide", {s: sum(w[0] == s for w in spans)
          for s in wide_spans}, "| refused as repeats of a known filing:", refused)


def more(seed=8, places=None, wide_spans=None, round_no=2, split=None):
    """Second round. Places already drawn are left alone; new regions do not overlap them."""
    places, wide_spans = places or MORE, wide_spans or WIDE
    import pymupdf
    pages = _pages()
    index = json.loads((DIR / "spots.json").read_text(encoding="utf-8"))
    lines_of = {n: [x for x in t.split("\n") if x.strip()] for n, t in enumerate(pages, 1)}
    taken = []  # (page, first, last) of every region drawn so far
    for sid, info in index.items():
        region = (DIR / "spots" / f"{sid}.txt").read_text(encoding="utf-8").split("\n\n", 2)[-1].strip().split("\n")
        lines = lines_of[info["page"]]
        first = next((a for a in range(len(lines)) if lines[a:a + len(region)] == region), None)
        if first is not None:
            taken.append((info["page"], first, first + len(region)))
    rng = random.Random(seed)
    new, k = [], len(index)
    for stratum, n in places.items():
        nos = [p for p in lines_of if (p >= EXHIBITS_FROM) == (stratum == "exhibits")]
        weights = [len(pages[p - 1]) for p in nos]
        got, tries = [], 0
        while len(got) < n and tries < 20000:
            tries += 1
            page = rng.choices(nos, weights)[0]
            lines = lines_of[page]
            if len(lines) < 4:
                continue
            first = max(0, min(rng.randrange(len(lines)) - REGION_LINES // 2, len(lines) - REGION_LINES))
            last = min(len(lines), first + REGION_LINES)
            if any(p == page and first < b and a < last for p, a, b in taken + got):
                continue
            got.append((page, first, last))
        rng.shuffle(got)
        new += [(stratum, p, a, b, split or ("dev" if i < len(got) // 2 else "test")) for i, (p, a, b) in enumerate(got)]
    wide = []
    old_spans = {v["page"] for v in index.values() if v.get("wide")}
    n_wide = sum(1 for v in index.values() if v.get("wide"))
    for stratum, n in wide_spans.items():
        nos = [p for p in lines_of if (p >= EXHIBITS_FROM) == (stratum == "exhibits")]
        starts = [p for p in nos if p + WIDE_PAGES - 1 in nos]
        got = []
        for p in rng.sample(starts, len(starts)):
            # spans of one round share at most one page; a span never repeats an earlier one
            if len(got) < n and p not in old_spans and all(abs(p - q) >= 2 for q in got):
                got.append(p)
        wide += [(stratum, p, split or ("dev" if i < len(got) // 2 else "test")) for i, p in enumerate(got)]
    with pymupdf.open(config.PDF_PATH) as doc:
        def image(page):
            path = DIR / "pages" / f"p{page:03d}.png"
            if not path.exists():
                doc[page - 1].get_pixmap(dpi=110).save(path)

        (DIR / "pages").mkdir(exist_ok=True)
        for stratum, page, first, last, split in sorted(new, key=lambda x: (x[1], x[2])):  # noqa: F402
            k += 1
            sid = f"s{k:03d}"
            image(page)
            index[sid] = {"stratum": stratum, "page": page, "split": split, "probes": False, "round": round_no}
            (DIR / "spots" / f"{sid}.txt").write_text(
                f"Place {sid}\nPage {page} of the document; page image: pages/p{page:03d}.png\n"
                f"Probes: no\n\nThe region (text as stored in the PDF; see the "
                f"image for the layout):\n\n" + "\n".join(lines_of[page][first:last]) + "\n", encoding="utf-8")
        for n, (stratum, page, split) in enumerate(sorted(wide, key=lambda x: x[1]), n_wide + 1):
            wid = f"w{n:03d}"
            span = list(range(page, page + WIDE_PAGES))
            for q in span:
                image(q)
            index[wid] = {"stratum": stratum, "page": page, "pages": span, "split": split, "probes": False,
                          "round": round_no, "wide": True}
            (DIR / "spots" / f"{wid}.txt").write_text(
                f"Span {wid}\nPages {span[0]} to {span[-1]} of the document; page images: "
                + ", ".join(f"pages/p{q:03d}.png" for q in span) + "\n", encoding="utf-8")
    (DIR / "wide_brief.md").write_text(WIDE_BRIEF.format(doc=config.DOC_DESCRIPTION), encoding="utf-8")
    (DIR / "spots.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    protocol = json.loads((DIR / "protocol.json").read_text(encoding="utf-8"))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=config.ROOT).stdout.strip()
    files = ["rag_eval/ingest.py", "rag_eval/retrieve.py", "rag_eval/sections.py", "rag_eval/answer.py",
             "rag_eval/config.py"]
    protocol[f"round_{round_no}"] = {"written": time.strftime("%Y-%m-%d %H:%M:%S"), "seed": seed, "places": places,
                           "wide_spans": wide_spans, "wide_pages": WIDE_PAGES, "system_commit": commit,
                           "system_files": {f: hashlib.sha256((config.ROOT / f).read_bytes()).hexdigest()[:12]
                                            for f in files},
                           "rule": "Drawn and split before any of these questions existed. No change is made "
                                   "to the system between scoring their dev half and their test half."}
    (DIR / "protocol.json").write_text(json.dumps(protocol, indent=1), encoding="utf-8")
    for part in sorted({r[-1] for r in new + wide}):
        print(part, "places", {s: sum(r[0] == s and r[-1] == part for r in new) for s in places},
              "wide spans", {s: sum(r[0] == s and r[-1] == part for r in wide) for s in wide_spans})


def _norm(s):
    """Text as compared for anchors: case, commas, dollar signs and spacing are
    ignored, and so is a space before a percent sign. The PDF stores "14 %";
    the table parsers write "14%", and an anchor copied from the page must
    still be found in their text."""
    return re.sub(r"\s+%", "%", _spaces(s))


def _spaces(s):
    return re.sub(r"\s+", " ",s.replace(",", "").replace("$", " ").replace(" ", " ")).strip().lower()

def _pages():
    import pymupdf
    with pymupdf.open(config.PDF_PATH) as doc:
        return [page.get_text() for page in doc]

def spots(seed=7):
    """Draw the places and write what the writers and checkers need."""
    import pymupdf
    from . import capability as cap
    DIR.mkdir(exist_ok=True)
    pages = _pages()
    rng = random.Random(seed)
    chosen = []  # (stratum, page, first line, last line)
    for stratum, n in STRATA.items():
        nos = [p for p in range(1, len(pages) + 1) if (p >= EXHIBITS_FROM) == (stratum == "exhibits")]
        weights = [len(pages[p - 1]) for p in nos]
        got, tries = [], 0
        while len(got) < n and tries < 5000:
            tries += 1
            page = rng.choices(nos, weights)[0]
            lines = [x for x in pages[page - 1].split("\n") if x.strip()]
            if len(lines) < 4:
                continue
            first = max(0, min(rng.randrange(len(lines)) - REGION_LINES // 2, len(lines) - REGION_LINES))
            last = min(len(lines), first + REGION_LINES)
            if any(p == page and first < b and a < last for _, p, a, b in got):
                continue  # overlaps a place already drawn on this page
            got.append((stratum, page, first, last))
        rng.shuffle(got)
        chosen += [(s, p, a, b, "dev" if i < n // 2 else "test") for i, (s, p, a, b) in enumerate(got)]
    for sub in ("spots", "pages"):
        (DIR / sub).mkdir(exist_ok=True)
    index = {}
    with pymupdf.open(config.PDF_PATH) as doc:
        for k, (stratum, page, first, last, split) in enumerate(sorted(chosen, key=lambda x: (x[1], x[2])), 1):
            sid = f"s{k:03d}"
            lines = [x for x in pages[page - 1].split("\n") if x.strip()]
            image = DIR / "pages" / f"p{page:03d}.png"
            if not image.exists():
                doc[page - 1].get_pixmap(dpi=110).save(image)
            probes = k % 4 == 0
            index[sid] = {"stratum": stratum, "page": page, "split": split, "probes": probes}
            (DIR / "spots" / f"{sid}.txt").write_text(
                f"Place {sid}\nPage {page} of the document; page image: pages/p{page:03d}.png\n"
                f"Probes: {'yes' if probes else 'no'}\n\nThe region (text as stored in the PDF; see the "
                f"image for the layout):\n\n" + "\n".join(lines[first:last]) + "\n", encoding="utf-8")
    (DIR / "textlayer.txt").write_text(
        "\n".join(f"\n===== page {n} =====\n{t}" for n, t in enumerate(pages, 1)), encoding="utf-8")
    briefs = {"writer_brief.md": WRITER_BRIEF.format(doc=config.DOC_DESCRIPTION),
              "checker_brief.md": CHECKER_BRIEF.format(doc=config.DOC_DESCRIPTION)}
    for name, text in briefs.items():
        (DIR / name).write_text(text, encoding="utf-8")
    (DIR / "spots.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=config.ROOT).stdout.strip()
    (DIR / "protocol.json").write_text(json.dumps({
        "written": time.strftime("%Y-%m-%d %H:%M:%S"), "seed": seed, "places": STRATA,
        "exhibits_from_page": EXHIBITS_FROM, "system_commit": commit,
        "candidate_fingerprint": cap.prompt_fingerprint("general", "expanded", config.DEFAULT_K),
        "brief_hashes": {k: hashlib.sha256(v.encode()).hexdigest()[:12] for k, v in briefs.items()},
        "rule": "The system is fixed at system_commit before any question exists. Dev places may be "
                "looked at when deciding about the system. Test places are scored once, at the end; "
                "a score after any later change is not a test score."}, indent=1), encoding="utf-8")
    print(f"{len(index)} places:", {s: sum(v['stratum'] == s for v in index.values()) for s in STRATA},
          "| pages with an image:", len(list((DIR / 'pages').glob('*.png'))))

def _written():
    """Every written question, one record each, with whether its anchors are on its page."""
    index = json.loads((DIR / "spots.json").read_text(encoding="utf-8"))
    pages = [_norm(t) for t in _pages()]
    out = []
    for sid, info in index.items():
        path = DIR / "written" / f"{sid}.json"
        if not path.exists():
            continue
        w = json.loads(path.read_text(encoding="utf-8"))
        records = [{**w, "kind": "located", "qid": ("q" if sid[0] == "s" else "v") + sid[1:]}]
        where = " ".join(pages[q - 1] for q in info.get("pages") or [info["page"]])
        for p in w.get("probes") or []:
            if p.get("kind") in ("unanswerable", "wrong_assumption") and p.get("question"):
                records.append({**p, "qid": "q" + sid[1:] + p["kind"][0]})
        for r in records:
            r.pop("probes", None)
            anchors = r.get("anchors") or []
            r["anchors_ok"] = all(_norm(a) in where for a in anchors) and \
                (bool(anchors) or r["kind"] == "unanswerable")
            out.append({**r, **info, "spot": sid})
    return out

def tocheck(batch=10):
    raw = _written()
    done = set()
    for path in (DIR / "checked").glob("*.json"):
        done |= {r.get("n") for r in json.loads(path.read_text(encoding="utf-8")).get("reviews") or []}
    keep = [(n, r) for n, r in enumerate(raw) if r["anchors_ok"] and r.get("question") and n not in done]
    (DIR / "tocheck").mkdir(exist_ok=True)
    first = len(list((DIR / "tocheck").glob("*.json")))  # earlier batches keep their names
    for b in range(0, len(keep), batch):
        listing = [{"n": n, "pages": r.get("pages") or [r["page"]], "question": r["question"],
                    **({"answer": r["answer"]} if r.get("answer") else {}),
                    "points": [p["text"] for p in r.get("points") or []],
                    **({"missing": r["missing"]} if r.get("missing") else {}),
                    **({"truth": r["truth"]} if r.get("truth") else {})} for n, r in keep[b:b + batch]]
        (DIR / "tocheck" / f"b{first + b // batch + 1:02d}.json").write_text(
            json.dumps(listing, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [r["qid"] for r in raw if not r["anchors_ok"]]
    print(f"written {len(raw)}, already checked {len(done)}, to check {len(keep)} in batches "
          f"b{first + 1:02d}-b{first + -(-len(keep) // batch):02d}; "
          f"anchors not found: {bad}")

def assemble():
    raw = _written()
    reviews = {}
    for path in sorted((DIR / "checked").glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8")).get("reviews") or []:
            reviews[r.get("n")] = r
    items = []
    for n, r in enumerate(raw):
        review = ({"valid": False, "note": "an anchor is not on the page"} if not r["anchors_ok"]
                  else reviews.get(n) or {"valid": False, "note": "no review returned"})
        points = [p for p in r.get("points") or [] if p.get("text")]
        kind = r["kind"]
        item = {"id": r["qid"], "source": "located", "question": r["question"],
                "capability": (r["stratum"] + ("_wide" if r.get("wide") else "")) if kind == "located" else
                              "refuse" if kind == "unanswerable" else "false_premise",
                "expected": "answer" if kind == "located" else
                            "refuse" if kind == "unanswerable" else "correct_premise",
                "nuggets": [] if kind == "unanswerable" else [p["text"] for p in points],
                "anchors": r.get("anchors") or [], "evidence_chunks": [], "wording": "original",
                "stratum": r["stratum"], "page": r["page"], "spot": r["spot"], "split": r["split"],
                "probe": kind != "located", "wide": bool(r.get("wide")), "round": r.get("round", 1),
                "verified": bool(review.get("valid")), "review": review}
        if points and kind != "unanswerable":
            item["required"] = [bool(p.get("required", True)) for p in points]
        if r.get("answer"):
            item["answer"] = r["answer"]
        if kind == "unanswerable":
            item["missing"] = r.get("missing", "")
        if kind == "wrong_assumption":
            item["truth"] = r.get("truth", "")
        items.append(item)
    with open(DIR / "items.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    kept = [it for it in items if it["verified"]]
    print(f"written {len(items)}, kept {len(kept)}")
    for split in ("dev", "test"):
        for name in ("body", "exhibits", "body_wide", "exhibits_wide", "refuse", "false_premise"):
            print(f"  {split:4s} {name:14s} {sum(it['split'] == split and it['capability'] == name for it in kept)}"
                  f" of {sum(it['split'] == split and it['capability'] == name for it in items)}")
    return items

def load(split=None, probes=None):
    items = [json.loads(line) for line in open(DIR / "items.jsonl", encoding="utf-8")]
    return [it for it in items if it["verified"] and (split is None or it["split"] == split)
            and (probes is None or it["probe"] == probes)]

def anchors_found(item, text):
    """Retrieval, scored by program: every anchor is in the text the system read."""
    return bool(item["anchors"]) and anchor_share(item, text) == 1.0


def anchor_share(item, text):
    """The share of a question's anchors that are in the text the system read."""
    flat = _norm(text)
    return sum(_norm(a) in flat for a in item["anchors"]) / len(item["anchors"]) if item["anchors"] else 0.0


def _body(text):
    """A passage without the context line a system may have put in front of it."""
    return text.split("\n", 1)[-1] if text.startswith("Context: ") else text


def retrieve_only(split, retriever, k=config.DEFAULT_K, tag=""):
    """Run only the retrieval step on every located question of a split and score it.
    No answer is generated, so this costs embeddings (and a routing call, for 'routed')."""
    from .helpers import parallel
    from .ingest import load_chunks
    from .retrieve import build, filter_by_threshold
    by_id = {c.id: c for c in load_chunks()}
    ret = build(retriever)

    def one(it):
        hits = ret.search(it["question"], k)
        if ret.name == "dense":
            hits = filter_by_threshold(hits, config.DEFAULT_THRESHOLD)
        ids = [c for c, _ in hits]
        text = "\n".join(_body(by_id[c].text) for c in ids)
        return {"id": it["id"], "group": it["capability"], "passages": len(ids),
                "share": anchor_share(it, text), "found": anchors_found(it, text)}

    rows = parallel(one, load(split, probes=False))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"retrieval_{split}{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    for g in sorted({r["group"] for r in rows}):
        sub_ = [r for r in rows if r["group"] == g]
        print(f"{tag or retriever:12s} {g:14s} all anchors {sum(r['found'] for r in sub_):3d}/{len(sub_):<3d} "
              f"mean share {sum(r['share'] for r in sub_) / len(sub_):.2f}  "
              f"median passages {sorted(r['passages'] for r in sub_)[len(sub_) // 2]}")
    return rows

def retrieval(tag, retriever):
    """For a saved run (under the parser set in RAG_PARSER): were the anchors retrieved?"""
    from . import capability as cap
    from .ingest import load_chunks
    by_id = {c.id: c for c in load_chunks()}
    items = {it["id"]: it for it in load()}
    rows = [json.loads(line) for line in open(cap.out_dir() / f"capability_rows{tag}.jsonl", encoding="utf-8")]
    out = {}
    for r in rows:
        it = items.get(r["id"])
        if r["retriever"] != retriever or it is None or not it["anchors"]:
            continue

        # Anchors are looked for in the document's own words, not in an added context line.
        text = "\n".join(_body(by_id[c].text) for c in r["retrieved"] if c in by_id)
        out[r["id"]] = {"found": anchors_found(it, text), "share": anchor_share(it, text),
                        "passages": len(r["retrieved"]),
                        "full": bool(cap._full(r, items))}
    return out

CLOSED_SYSTEM = (
    "Answer the question about {doc} from what you already know. You have not been given the "
    "document. If you do not know, say so and do not guess. "
    'Reply as JSON: {{"found": true|false, "answer": "..."}}'
)

def closedbook(split="dev"):
    """The answer model with no document: an item it gets right does not test reading."""
    from . import capability as cap, llm
    from .helpers import parallel

    def one(it):
        out = llm.chat_json(CLOSED_SYSTEM.format(doc=config.DOC_DESCRIPTION), it["question"],
                            model=config.CHAT_MODEL)
        text = out.get("answer", "") if out.get("found") else "NOT FOUND. " + out.get("answer", "")
        sc = cap.grade_answer(it, text)
        row = {"id": it["id"], "answer": text, "points": sc["points"], "contradicted":
               any(p == "contradicted" for p in sc["points"]), "behaviour_ok": sc["behaviour_ok"],
               "answer_recall": None}
        return {**row, "full": bool(cap.strict_full(row, it))}

    rows = parallel(one, load(split, probes=False))
    path = cap.out_dir() / f"closedbook_{split}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"closed book, {split}: {sum(r['full'] for r in rows)} of {len(rows)} right without the document")
    return rows

if __name__ == "__main__":
    cmd, args = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if cmd == "spots":
        spots()
    elif cmd == "more":
        more()
    elif cmd == "fresh":
        fresh()
    elif cmd == "unseen":
        unseen(int(args[0]), args[1:])
    elif cmd == "retrieve":
        retrieve_only(args[0], args[1], int(args[2]) if len(args) > 2 else config.DEFAULT_K,
                      args[3] if len(args) > 3 else "")
    elif cmd == "tocheck":
        tocheck()
    elif cmd == "assemble":
        assemble()
    elif cmd == "retrieval":
        got = retrieval(*args)
        print(f"anchors retrieved: {sum(v['found'] for v in got.values())} of {len(got)}")
    elif cmd == "closedbook":
        closedbook(*(args[:1] or ["dev"]))
    else:
        print(__doc__)
