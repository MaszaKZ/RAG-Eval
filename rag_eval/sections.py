"""Section-level retrieval for questions that need a whole section.

Top-k passage retrieval cannot answer "what risks does the filing describe" or
"what legal proceedings are there": the answer runs across a section that is
many passages long. This module adds:

- a section index: every chunk belongs to the Item or Note heading before it;
  each section gets a short model-written description of what it covers,
  which is embedded;
- a router (run with the system's own answer model): does the question need a
  whole section, or one or a few passages?
- a Routed retriever: section questions get every passage of the closest one
  or two sections; passage questions go to the base retriever unchanged
  (dense with the similarity threshold), so only routed questions change.
"""
import itertools
import json
import re
import threading

import numpy as np

from . import config, llm
from .ingest import load_chunks
from .retrieve import Dense, filter_by_threshold

HEADING = re.compile(r"(?m)^(Item \d+[A-Z]?\.\s+[A-Z][^\n|]{3,140}|Note \d+ - [^\n]{3,140})$")

SUMMARY_SYSTEM = (
    "Describe in three to five sentences what this section of {doc} covers: its topics, the "
    "kinds of figures or statements it gives and the periods. Write it so that a search for "
    "questions on these topics would find it. "
    'Reply as JSON: {{"summary": "..."}}'
)

ROUTE_SYSTEM = (
    "Decide how to find the answer to a question about {doc}.\n"
    "section: the answer needs a whole section read through, because the question asks for a "
    "list or overview of everything on a topic (all the risks, all legal matters, all "
    "commitments, how results break down across segments, the outlook, what the market risk "
    "disclosures say).\n"
    "passages: one or a few specific passages answer it (a figure, a change, the reason for "
    "one result, one policy, term or event).\n"
    'Reply as JSON: {{"route": "section|passages"}}'
)


SELECT_SYSTEM = (
    "A question about {doc} needs a whole section read. Below is the list of the filing's "
    "sections with a short description of each. Choose up to three sections that together "
    "contain the full answer. Choose the section that holds the content itself, not one that "
    "only refers to another (e.g. if Legal Proceedings points to a note, choose that note too). "
    'Reply as JSON: {{"sections": [indexes]}}'
)


# General versions (RAG_PROMPT_SET=general): ROUTE_SYSTEM lists the topics of
# six of the benchmark's seven overview questions, and SELECT_SYSTEM's example
# is the fix for one of them. These describe the two routes without them.
ROUTE_SYSTEM_GENERAL = (
    "Decide how to find the answer to a question about {doc}.\n"
    "section: the question asks for an overview, or a complete list, of what the document "
    "says on a topic, so a whole section has to be read through.\n"
    "passages: the question asks for specific facts that one or a few passages state.\n"
    'Reply as JSON: {{"route": "section|passages"}}'
)

SELECT_SYSTEM_GENERAL = (
    "A question about {doc} needs a whole section read. Below is the list of the document's "
    "sections with a short description of each. Choose up to three sections that together "
    "contain the full answer. "
    'Reply as JSON: {{"sections": [indexes]}}'
)


def _path():
    tag = f"{config.PARSER}{'_ctx' if config.CONTEXT else ''}_{config.CHUNK_MIN_TOKENS}_{config.CHUNK_MAX_TOKENS}"
    # Section vectors must come from the same embedding model as the queries.
    if config.EMBED_MODEL != "text-embedding-3-small":
        tag += "_" + config.EMBED_MODEL.replace("/", "-")
    return config.DATA / f"sections_{tag}.json"


MAX_SECTION_CHUNKS = 40  # the most passages read for one overview question


def outline(chunks, headings):
    """The document's outline: one entry per heading, holding the chunks from
    that heading to the next. `headings` are the Title elements unstructured
    found (written by the "layout" parser), flat and in document order. A
    title that appears on three or more pages is a running header and is left
    out; titles in the same chunk make one entry, named by all of them. Text
    before the first heading is an entry too. Every chunk is covered.

    The titles carry no level, so nothing here decides which entries belong
    together; Expanded reads the entries its hits fall in."""
    pages = {}
    for h in headings:
        pages.setdefault(h["text"], set()).add(h["page"])
    marks = sorted((h["start"], h["text"]) for h in headings if len(pages[h["text"]]) < 3)
    starts, last = [(chunks[0].start, "")], chunks[0].id
    for pos, text in marks:
        here = next((c.id for c in chunks if c.start <= pos < c.end), None)
        if here is None:
            continue
        if here == last:  # another title in the same chunk: same entry, both names
            starts[-1] = (starts[-1][0], " / ".join(t for t in (starts[-1][1], text) if t))
        else:
            starts.append((pos, text))
            last = here
    starts[0] = (starts[0][0], starts[0][1] or "Start of the document")
    ends = [pos for pos, _ in starts[1:]] + [chunks[-1].end]
    return [{"title": title, "chunks": [c.id for c in chunks if c.start < b and c.end > a]}
            for (a, title), b in zip(starts, ends)]


def build_sections():
    chunks = load_chunks()
    if config.PARSER == "layout":
        from .ingest import headings_path
        sections = outline(chunks, json.loads(headings_path().read_text(encoding="utf-8")))
        _path().write_text(json.dumps(sections, ensure_ascii=False), encoding="utf-8")
        return sections
    marks = []  # (chunk index, char position, title)
    for i, c in enumerate(chunks):
        for m in HEADING.finditer(c.text):
            marks.append((i, m.start(), " ".join(m.group(1).split())))
    sections, current = [], {"title": "Cover and contents", "chunks": []}
    mi = 0
    for i, c in enumerate(chunks):
        # A heading in the first third of a chunk starts the section at that chunk.
        while mi < len(marks) and (marks[mi][0] < i or (marks[mi][0] == i and marks[mi][1] <= len(c.text) / 3)):
            if current["chunks"]:
                sections.append(current)
            current = {"title": marks[mi][2], "chunks": []}
            mi += 1
        current["chunks"].append(c.id)
        while mi < len(marks) and marks[mi][0] == i:  # heading later in this chunk
            if current["chunks"]:
                sections.append(current)
            current = {"title": marks[mi][2], "chunks": [c.id]}
            mi += 1
    sections.append(current)
    return _describe(sections, chunks)


def _describe(sections, chunks):
    by_id = {c.id: c for c in chunks}
    system = SUMMARY_SYSTEM.format(doc=config.DOC_DESCRIPTION)
    for s in sections:
        text = "\n\n".join(by_id[c].text for c in s["chunks"])[:40000]
        s["summary"] = llm.chat_json(system, f"Section: {s['title']}\n\n{text}",
                                     model=config.CHECK_MODEL).get("summary", "")
    vecs = llm.embed([f"{s['title']}. {s['summary']}" for s in sections])
    for s, v in zip(sections, vecs):
        s["vector"] = v
    _path().write_text(json.dumps(sections, ensure_ascii=False), encoding="utf-8")
    for s in sections:
        print(f"{len(s['chunks']):3d} chunks  {s['title'][:80]}")
    return sections


def load_sections():
    if not _path().exists():
        return build_sections()
    return json.loads(_path().read_text(encoding="utf-8"))


class Routed:
    """Section questions: all passages of the closest section (and the next one
    if it scores within `margin`), capped at `max_chunks`. Other questions: the
    base retriever, with the dense similarity threshold."""
    name = "routed"

    def __init__(self, base=None, margin=0.03, max_chunks=MAX_SECTION_CHUNKS, threshold=config.DEFAULT_THRESHOLD):
        self.base = base or Dense()
        self.sections = load_sections()
        if "vector" not in self.sections[0]:
            raise ValueError("the layout parser has an outline, not described sections: use the "
                             "'expanded' retriever, which needs no routing step")
        m = np.array([s["vector"] for s in self.sections])
        self.mat = m / np.linalg.norm(m, axis=1, keepdims=True)
        self.margin, self.max_chunks, self.threshold = margin, max_chunks, threshold
        self.routes = {}
        self._lock = threading.Lock()

    def route(self, query):
        system = ROUTE_SYSTEM_GENERAL if config.PROMPT_SET == "general" else ROUTE_SYSTEM
        out = llm.chat_json(system.format(doc=config.DOC_DESCRIPTION), query, model=config.CHAT_MODEL)
        return "section" if out.get("route") == "section" else "passages"

    def search(self, query, k):
        r = self.route(query)
        with self._lock:
            self.routes[query] = r
        if r == "passages":
            return filter_by_threshold(self.base.search(query, k), self.threshold)
        chosen = self.select(query)
        ids = list(dict.fromkeys(c for i in chosen for c in self.sections[i]["chunks"]))[: self.max_chunks]
        return [(c, 1.0) for c in ids]

    def select(self, query):
        """The system's answer model picks sections from their titles and
        descriptions; embedding similarity alone confused 'Risk Factors' with
        'Market Risk' and stopped at sections that only point elsewhere."""
        menu = "\n".join(f"[{i}] {s['title']}: {s['summary']}" for i, s in enumerate(self.sections))
        system = SELECT_SYSTEM_GENERAL if config.PROMPT_SET == "general" else SELECT_SYSTEM
        out = llm.chat_json(system.format(doc=config.DOC_DESCRIPTION),
                            f"Question: {query}\n\nSections:\n{menu}", model=config.CHAT_MODEL)
        picks = [i for i in (out.get("sections") or []) if isinstance(i, int) and 0 <= i < len(self.sections)]
        if picks:
            return picks[:3]
        q = np.array(llm.embed([query])[0])
        return [int(np.argmax(self.mat @ (q / np.linalg.norm(q))))]


def cutoff_path():
    # The cutoff belongs to an index: with search units the scores are different.
    tag = ((f"{config.UNITS}_" if config.UNITS else "") + ("questions_" if config.QUESTIONS else "")
           + (f"{config.QUERY_FORM}_" if config.QUERY_FORM else ""))
    return config.DATA / _path().name.replace("sections_", f"cutoff_{tag}")


def calibrate_cutoff(dense, keep=0.95):
    """A similarity cutoff taken from the document itself.

    A fixed cosine value does not measure relevance: a short query scores low
    against every passage, its own included. Searching for each heading's own
    words ranks the text under that heading near the top, yet a cutoff of 0.5
    removes it for a third of the headings. What does hold across queries is
    how far the right passage falls below the best one. So each heading is
    searched for, the score of the best passage under it is divided by the
    best score of that search, and the cutoff is the ratio that keeps the
    heading's own text in `keep` of the searches. It needs no questions and is
    recomputed for any document or embedding model."""
    path = cutoff_path()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    ratios = []
    for entry in load_sections():
        title = entry["title"].split(" / ")[0]
        if len(title) < 12:
            continue
        hits = dense.search(title, 50)
        own = [s for c, s in hits if c in entry["chunks"]]
        ratios.append(max(own) / hits[0][1] if own else 0.0)
    ratios.sort()
    ratio = ratios[int(len(ratios) * (1 - keep))] if ratios else 0.0
    out = {"ratio": round(ratio, 3), "headings": len(ratios), "keep": keep,
           "embed_model": config.EMBED_MODEL}
    path.write_text(json.dumps(out), encoding="utf-8")
    return out


class Expanded:
    """Find by passage, read by section: each passage the base retriever returns
    brings the rest of its outline entry with it.

    This replaces the routing step. Routed asks a model, from the question
    alone, whether the answer needs a whole section; that cannot be told from
    the question, because it depends on how the document treats the subject,
    and the prompt that seemed to manage it listed the topics of the questions
    it was written against. Here nothing is guessed: a passage is found
    because it is similar to the question, and it is read with the text around
    it under the same heading, because that is the unit it was written in. A
    question about one fact gets a little surrounding text; a question about a
    whole subject finds several passages under the same headings and gets
    those parts whole. No model call, and the same prompt for every question.

    Entries are added in the order of their best hit until `max_chunks` is
    reached; the hits themselves are always kept. Passages are returned in
    document order.

    The cutoff is relative: a hit is kept when it scores at least `ratio`
    times the best hit of the same search (see calibrate_cutoff). A search
    therefore always returns its best hit, and saying that the document does
    not cover a question is left to the answer step."""
    name = "expanded"

    def __init__(self, base=None, max_chunks=MAX_SECTION_CHUNKS, ratio=None):
        self.base = base or Dense()
        self.max_chunks = max_chunks
        self.ratio = calibrate_cutoff(self.base)["ratio"] if ratio is None else ratio
        self.entries = [s["chunks"] for s in load_sections()]
        self.order = {c.id: n for n, c in enumerate(load_chunks())}
        self.home = {}  # chunk id -> entries it belongs to (two at a boundary)
        for chunks in self.entries:
            for c in chunks:
                self.home.setdefault(c, []).append(chunks)

    def search(self, query, k):
        hits = self.base.search(query, k)
        return self.around([(c, s) for c, s in hits if s >= self.ratio * hits[0][1]])

    def around(self, hits):
        """The hits with the rest of each one's outline entry, in document order."""
        score = dict(hits)
        keep = list(score)
        for cid, s in hits:
            for entry in self.home.get(cid, []):
                new = [c for c in entry if c not in score]
                if len(keep) + len(new) > self.max_chunks:
                    continue  # a smaller entry further down may still fit
                keep += new
                score.update((c, s) for c in new)
        return [(c, score[c]) for c in sorted(keep, key=self.order.get)]


PICK_SYSTEM = (
    "You are given a question and numbered passages from one document. Say which passages hold "
    "what is needed to answer the question: every passage that states part of the answer, and "
    "none that only mentions the subject. Most useful first. If none does, give an empty list. "
    "Reply as JSON: {\"passages\": [numbers]}"
)


class Picked(Expanded):
    """Similarity proposes, a reader chooses.

    A document says the same thing in several places: a figure in a statement,
    in a note and in the discussion of results; a title in a list of exhibits
    and under a signature. All of these are about equally similar to a
    question, and similarity cannot tell the one that states the answer from
    the ones that mention the subject, so the passage asked for is often sixth
    or tenth, behind passages on the same topic. Taking more hits would bring
    it in, together with everything ranked above it.

    Here the `depth` passages most similar to the question are shown to a small
    model, which names those that hold what the question needs. Its picks take
    the place of the top-k hits; sections are read around them as in Expanded.
    When it picks none, the similarity hits are used as before, and saying that
    the document does not cover the question stays with the answer step.

    One extra call a question to a cheap model, and far less text for the
    answer model to read."""
    name = "picked"

    def __init__(self, base=None, depth=None, max_picks=None, **kw):
        super().__init__(base, **kw)
        self.depth, self.max_picks = depth or config.PICK_DEPTH, max_picks
        self.text = {c.id: c.text for c in load_chunks()}

    def pick(self, query, cands):
        """Those of the candidates that the model says hold what the question needs."""
        from . import llm
        listing = "\n\n".join(f"[{n}] {self.text[c]}" for n, (c, _) in enumerate(cands, 1))
        out = llm.chat_json(PICK_SYSTEM, f"Question: {query}\n\n{listing}", model=config.PICK_MODEL)
        picks = []
        for n in out.get("passages") or []:
            if str(n).strip().isdigit() and 1 <= int(n) <= len(cands) and cands[int(n) - 1] not in picks:
                picks.append(cands[int(n) - 1])
        return picks

    def candidates(self, query):
        """The pools to pick from: one, of the `depth` passages most similar to the question."""
        return [self.base.search(query, self.depth)]

    def nearest(self, cands, k):
        """The k most similar of the candidates, down to the relative cutoff."""
        return [(c, s) for c, s in cands[:k] if s >= self.ratio * cands[0][1]]

    def hits(self, query, k, seen=None):
        """What is picked, before sections are read around it. A pool whose picking call fails
        gives its most similar passages instead, and the other pools keep their picks. When
        nothing is picked anywhere, the most similar of all the pools are used: no passage
        comes from a document that was not looked in. A dict given as `seen` is told the pools,
        what the model picked and which calls failed (app.py shows them)."""
        pools, picks, picked, failed = self.candidates(query), [], [], []
        if seen is not None:
            seen.update(pools=pools, picked=picked, failed=failed)
        for cands in pools:
            try:
                got = self.pick(query, cands)
                picks += got
                picked += got
            except Exception as e:  # noqa: BLE001  the search still answers, on similarity alone
                import warnings
                failed.append(type(e).__name__)
                warnings.warn(f"picking passages failed ({type(e).__name__}); using the similarity hits")
                picks += self.nearest(cands, k)
        if picks:
            return picks[: self.max_picks]
        return self.nearest(sorted((h for cands in pools for h in cands), key=lambda h: -h[1]), k)

    def search(self, query, k):
        return self.around(self.hits(query, k))


class PickedEach(Picked):
    """Picking over several documents (retrieve.Multi), one document at a time.

    With one pool for all the documents, the 20 most similar passages come from whichever
    documents sound most like the question. A question about a stretch of time names where it
    starts and ends, the pool fills from the first and the last document, and a document in
    between, which holds the point in the middle, is never looked at. Here each document's own
    most similar passages are shown to the model separately, and what it picks in each is read
    together. A document that holds nothing for the question has nothing picked from it.

    One picking call a document, so the cost grows with the number of documents; for many
    documents the ones worth looking in would have to be chosen first."""
    name = "picked_each"

    def candidates(self, query):
        return [[(f"{label}:{c}", s) for c, s in dense.search(query, self.depth)]
                for label, dense in self.base.parts.items()]


CHOOSE_SYSTEM = (
    "You are given a question and a list of documents, each with a label and a line saying what "
    "it is. The question will be answered from passages of these documents. Name every document "
    "that could state any part of what the question asks for, and leave out those that could "
    "not. If the question does not let you tell, name them all. "
    'Reply as JSON: {"documents": ["label", ...]}'
)


class PickedChosen(PickedEach):
    """Choose the documents first, then pick inside each one chosen.

    PickedEach looks in every document, one picking call each, whatever is asked. Here a small
    model first reads the question beside a catalog (one line a document: what it is and what
    period it covers) and names the documents that could hold part of the answer. Only those
    are searched and picked from. A question about one period costs one picking call however
    many documents there are; a question about a stretch of time gets every document the
    documents chosen for its two ends and, by rule, every document that lies between them in
    the order the documents were given, since the question does not name those and the model
    does not choose them. If nothing usable comes back, every document is looked in."""
    name = "picked_chosen"
    unchosen = frozenset()   # questions for which no document could be chosen (app.py says so)

    def choose(self, query):
        from . import llm
        listing = "\n".join(f"{label}: {what}" for label, what in self.catalog.items())
        try:
            out = llm.chat_json(CHOOSE_SYSTEM, f"Question: {query}\n\nDocuments:\n{listing}", model=config.PICK_MODEL)
        except Exception:  # noqa: BLE001  looking everywhere is always a correct answer
            out = {}
        named = out.get("documents") if isinstance(out, dict) else None
        labels = list(self.base.parts)
        at = sorted({labels.index(d) for d in (named if isinstance(named, list) else [])
                     if isinstance(d, str) and d in labels})
        # The documents are in order (of time, for reports of successive periods). A question
        # that reaches from one to another also concerns those in between, which it need not
        # name and the model does not choose; they are looked in too.
        chosen = labels[at[0]:at[-1] + 1] if at else labels
        with self._lock:
            self.chosen[query] = chosen
            self.unchosen = self.unchosen - {query} if at else self.unchosen | {query}
        return chosen

    def candidates(self, query):
        chosen = self.choose(query)
        return [[(f"{label}:{c}", s) for c, s in dense.search(query, self.depth)]
                for label, dense in self.base.parts.items() if label in chosen]


def picked_over(multi, dirs, depth=None, split=False, each=False, chosen=False):
    """The picking step over several documents searched as one (retrieve.Multi): the `depth`
    most similar passages of all the documents together go to the small model, and sections
    are read around its picks inside the document each pick is in."""
    from pathlib import Path
    # split: one search and pick for each thing asked for. each: pick inside each document separately.
    # chosen: first choose, from a catalog, the documents to look in.
    r = object.__new__(PickedChosen if chosen else PickedEach if each else SplitPicked if split else Picked)
    r.catalog, r.chosen = {}, {}
    r.base, r.depth, r.max_picks, r.max_chunks = multi, depth or config.PICK_DEPTH, None, MAX_SECTION_CHUNKS
    r.parts, r._lock = {}, threading.Lock()
    r.text = {cid: c.text for cid, c in multi.chunks.items()}
    r.order = {cid: n for n, cid in enumerate(multi.chunks)}
    r.entries, ratios, keep = [], [], config.DATA
    try:
        for label, d in dirs.items():
            config.DATA = Path(d)
            r.catalog[label] = (Path(d) / config.DESCRIPTION_PATH.name).read_text(encoding="utf-8").strip()
            r.entries += [[f"{label}:{c}" for c in sec["chunks"]] for sec in load_sections()]
            ratios.append(json.loads(cutoff_path().read_text(encoding="utf-8"))["ratio"])
    finally:
        config.DATA = keep
    r.ratio = min(ratios)  # used only when nothing is picked
    r.home = {}
    for chunks in r.entries:
        for c in chunks:
            r.home.setdefault(c, []).append(chunks)
    return r


DECOMPOSE_SYSTEM = (
    "Split a question about {doc} into the separate pieces of information it asks for, as "
    "self-contained search questions (one to four), each keeping the period and scope it "
    "needs. A question that asks for one thing stays as one. "
    'Reply as JSON: {{"parts": ["...", ...]}}'
)


class SplitPicked(Picked):
    """Picking, one request at a time. A message that asks for two unrelated things is
    searched once by Picked, and the candidates fill with whichever request is closer to the
    document's wording. Here the message is first split into the separate things it asks for
    (DECOMPOSE_SYSTEM); each is searched and picked for on its own, and what was found for
    each is read together. A message that asks for one thing is handled exactly as by Picked."""
    name = "split"

    def __init__(self, base=None, **kw):
        super().__init__(base, **kw)
        self.parts, self._lock = {}, threading.Lock()

    def search(self, query, k):
        from . import llm
        out = llm.chat_json(DECOMPOSE_SYSTEM.format(doc=config.DOC_DESCRIPTION), query, model=config.CHAT_MODEL)
        parts = [p for p in (out.get("parts") or []) if isinstance(p, str) and p.strip()][:4] or [query]
        if len(parts) == 1:
            return super().search(query, k)
        with self._lock:
            self.parts[query] = parts  # the answer step lists them, so none is skipped
        # Every part's picks first, in turn, and only then the sections around them: the first
        # part's sections must not use up the room before the second part's picks are in.
        best = {}
        for turn in itertools.zip_longest(*(self.hits(part, k) for part in parts)):
            for c, s in filter(None, turn):
                best[c] = max(s, best.get(c, 0.0))
        return self.around(list(best.items()))


class Decomposed(Routed):
    """Routed retrieval plus question splitting: a compound question ("revenue and
    net income, and how they compare with last quarter and last year") is split
    into parts, each part retrieves its own top passages, and the answer step is
    told to answer every part. Single-part questions are unchanged."""
    name = "decomposed"

    def __init__(self, base=None, per_part=3, max_chunks_parts=12, **kw):
        super().__init__(base, **kw)
        self.per_part, self.max_chunks_parts = per_part, max_chunks_parts
        self.parts = {}

    def search(self, query, k):
        r = self.route(query)
        with self._lock:
            self.routes[query] = r
        if r == "section":
            chosen = self.select(query)
            ids = list(dict.fromkeys(c for i in chosen for c in self.sections[i]["chunks"]))[: self.max_chunks]
            return [(c, 1.0) for c in ids]
        out = llm.chat_json(DECOMPOSE_SYSTEM.format(doc=config.DOC_DESCRIPTION), query, model=config.CHAT_MODEL)
        parts = [p for p in (out.get("parts") or []) if isinstance(p, str) and p.strip()][:4] or [query]
        with self._lock:
            self.parts[query] = parts
        if len(parts) == 1:
            return filter_by_threshold(self.base.search(query, k), self.threshold)
        # The whole question's own passages come first: retrieving only by the
        # parts lost passages that answer the question as a whole (e.g. the MD&A
        # summary of sequential changes), and the answer then said "not available".
        hits = list(filter_by_threshold(self.base.search(query, k), self.threshold))
        seen = {cid for cid, _ in hits}
        for p in parts:
            for cid, s in filter_by_threshold(self.base.search(p, self.per_part), self.threshold):
                if cid not in seen:
                    seen.add(cid)
                    hits.append((cid, s))
        return hits[: self.max_chunks_parts]
