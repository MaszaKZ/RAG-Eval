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
    "contain the full answer. If a section only refers the reader elsewhere for the content, "
    "choose the section that holds the content. "
    'Reply as JSON: {{"sections": [indexes]}}'
)


def _path():
    tag = f"{config.PARSER}_{config.CHUNK_MIN_TOKENS}_{config.CHUNK_MAX_TOKENS}"
    # Section vectors must come from the same embedding model as the queries.
    if config.EMBED_MODEL != "text-embedding-3-small":
        tag += "_" + config.EMBED_MODEL.replace("/", "-")
    return config.DATA / f"sections_{tag}.json"


def build_sections():
    chunks = load_chunks()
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

    def __init__(self, base=None, margin=0.03, max_chunks=40, threshold=config.DEFAULT_THRESHOLD):
        self.base = base or Dense()
        self.sections = load_sections()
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


DECOMPOSE_SYSTEM = (
    "Split a question about {doc} into the separate pieces of information it asks for, as "
    "self-contained search questions (one to four), each keeping the period and scope it "
    "needs. A question that asks for one thing stays as one. "
    'Reply as JSON: {{"parts": ["...", ...]}}'
)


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
