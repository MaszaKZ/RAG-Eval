"""A page in the browser that shows what each step of the system did with a question.

  rag-eval app                        then open http://127.0.0.1:8017
  rag-eval app --documents FILE       over several documents searched together

For a question: the passages most similar to it, which of them the small model picked, which
were read, which the answer cites, and the answer. For a written test question also where the
text its answer needs was lost: in the index, in the ranking, in the picking, or not at all.
It runs the system's own retriever and answer step. Standard library only, this computer only."""
import json
import os
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from . import config, llm, located
from .answer import answer
from .errors import Stop
from .ingest import strip_context
from .retrieve import filter_by_threshold

PAGE = Path(__file__).with_name("app.html")


class Found:
    """What was already retrieved, in the shape the answer step asks a retriever for."""
    name = "found"

    def __init__(self, hits):
        self.hits = hits

    def search(self, query, k):
        return self.hits


def retrieve(retriever, question, k, total):
    """{ranked, shown, picked, read, looked_in, note}: every passage's place and score by
    similarity, then what each step kept. With several documents a passage's place is the one in
    its own document, and looked_in names the documents that were searched."""
    base = getattr(retriever, "base", retriever)
    parts = getattr(base, "parts", None)
    ranked = {}
    for label, part in parts.items() if parts else [(None, base)]:
        for n, (c, s) in enumerate(part.search(question, total), 1):
            ranked[f"{label}:{c}" if label else c] = (n, s)
    if not hasattr(retriever, "pick"):
        read = retriever.search(question, k)
        if retriever.name == "dense":
            read = filter_by_threshold(read, config.DEFAULT_THRESHOLD)
        return {"ranked": ranked, "shown": base.search(question, k), "picked": None, "read": read, "looked_in": None, "note": ""}
    seen = {}
    read = retriever.around(retriever.hits(question, k, seen))
    shown = [h for pool in seen["pools"] for h in pool]
    note = ""
    if seen["failed"]:
        note = f"Picking failed ({', '.join(seen['failed'])}), so the passages nearest to the question were read in its place."
    elif not seen["picked"]:
        note = "Nothing was picked, so the passages nearest to the question were read."
    if question in getattr(retriever, "unchosen", ()):
        note = f"No document could be chosen, so all of them were looked in. {note}".strip()
    looked_in = list(dict.fromkeys(c.split(":")[0] for c, _ in shown)) if parts else None
    return {"ranked": ranked, "shown": shown, "picked": seen["picked"], "read": read, "looked_in": looked_in, "note": note}


def holds(anchor, text):
    """Is the text an answer needs in a passage? A figure counts only as a whole: 40 is not in
    1,400. (The saved scores match any part of the text, so they can be a little kinder.)"""
    a = located._norm(anchor)
    start, end = (r"(?<![\d.,])" if a[:1].isdigit() else ""), (r"(?![.,]?\d)" if a[-1:].isdigit() else "")
    return bool(a) and re.search(start + re.escape(a) + end, text) is not None


def needs(item):
    """What an answer needs: [{show, texts}]. The texts must stand together in one passage. Empty
    for a question that came without it: then nothing is said about where it went wrong."""
    return item.get("needs") or [{"show": a, "texts": [a]} for a in item.get("anchors") or []]


def has(need, text):
    return all(holds(t, text) for t in need["texts"])


def cited(ids, read):
    """(the passages read that an answer cites, how many of its citations are none of them). With
    several documents the model sometimes leaves out which one an id is of; it is then the one
    passage read that has this number, if there is just one."""
    out, lost = [], 0
    for c in dict.fromkeys(str(i) for i in ids or []):
        same = [c] if c in read else [r for r in read if r.endswith(f":{c}")]
        if len(same) == 1:
            out.append(same[0])
        else:
            lost += 1
    return list(dict.fromkeys(out)), lost


def facts(item, steps, texts):
    """For each thing the answer needs: how far it got, and its best rank in what was searched."""
    out = []
    for need in needs(item):
        having = {c for c, t in texts.items() if has(need, t)}
        got = {name: any(c in having for c, _ in steps[name] or []) for name in ("shown", "read")}
        looked = {c for c in having if steps["looked_in"] is None or c.split(":")[0] in steps["looked_in"]}
        where = ("read" if got["read"] else "not in the index" if not having else "document not looked in" if not looked
                 else "ranked too low" if not got["shown"] else "below the cutoff" if steps["picked"] is None else "not picked")
        out.append({"text": need["show"], "where": where, "marks": need["texts"],
                    "rank": min((steps["ranked"][c][0] for c in looked if c in steps["ranked"]), default=None)})
    return out


def verdict(needed, shown):
    """Where the question went wrong, in one sentence: the earliest step that lost something."""
    lost = {f["where"] for f in needed}
    if "not in the index" in lost:
        return "Lost before searching: some of the text the answer needs is in no passage. Look at parsing and splitting."
    if "document not looked in" in lost:
        return "Lost in choosing the documents: one that holds text the answer needs was not looked in."
    if "ranked too low" in lost:
        worst = max(f["rank"] or 0 for f in needed if f["where"] == "ranked too low")
        return f"Lost in the ranking: some of the text the answer needs ranks {worst}, and only the first {shown} are looked at."
    if "below the cutoff" in lost:
        return "Lost at the similarity cutoff: the text the answer needs was near enough to be shown and scored too low to be read."
    if "not picked" in lost:
        return "Lost in the picking: the small model was shown the text the answer needs and did not pick it."
    return "Everything the answer needs was read. If the answer is wrong, the answer step is at fault."


def checked(spec):
    """(description, documents, questions) of a documents file. Raises ValueError saying what is
    missing, here and not after a question has been paid for."""
    def words(x, *names):
        return isinstance(x, dict) and all(isinstance(x.get(n), str) and x[n].strip() for n in names)

    def all_text(x):
        return isinstance(x, list) and all(isinstance(t, str) and t.strip() for t in x)
    if not words(spec, "description"):
        raise ValueError('it needs a "description" of the documents together')
    documents, questions = spec.get("documents"), spec.get("questions") or []
    if not isinstance(documents, list) or not documents:
        raise ValueError('it needs a list of "documents"')
    for n, d in enumerate(documents, 1):
        if not words(d, "label", "name", "dir"):
            raise ValueError(f'document {n} needs a "label", a "name" and a "dir"')
        if not re.fullmatch(r"\w+", d["label"]):   # it becomes part of each passage's id
            raise ValueError(f'the label {d["label"]!r} may hold only letters, digits and _')
    if not isinstance(questions, list):
        raise ValueError('"questions" must be a list')
    for n, q in enumerate(questions, 1):
        if not words(q, "id", "question"):
            raise ValueError(f'question {n} needs an "id" and a "question"')
        if not all_text(q.get("anchors") or []):
            raise ValueError(f'the "anchors" of question {q["id"]} must be a list of texts')
        if not all(words(x, "show") and x.get("texts") and all_text(x["texts"]) for x in q.get("needs") or []):
            raise ValueError(f'each of the "needs" of question {q["id"]} needs a "show" and a list of "texts"')
    for what, names in (("label", [d["label"] for d in documents]), ("id", [q["id"] for q in questions])):
        twice = [x for x in names if names.count(x) > 1]
        if twice:
            raise ValueError(f"the {what} {twice[0]!r} is there twice")
    return spec["description"], documents, [{"group": "Questions", **q} for q in questions]


def unbuilt(directory):
    """Whether a document has no index there. Looks without opening it: that would make one."""
    from .ingest import chunks_path
    chunks = chunks_path(config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS).name
    return not ((directory / chunks).exists() and (directory / "chroma").is_dir())


def several(path):
    """What --documents FILE describes: (asker, documents, questions). The documents are searched
    together as in RESULTS section 34.3: choose the documents, pick in each, read in their order.
    The file names each one's index directory, in order of time, and may hold questions."""
    from .retrieve import Multi
    from .sections import picked_over
    try:
        described, documents, questions = checked(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        raise Stop(f"{path} does not describe documents to search: {e}.")
    dirs = {d["label"]: config.ROOT / d["dir"] for d in documents}

    def build(d):
        return (f"{d['name']} has no index for the improved system in {dirs[d['label']]}.\nBuild it first:  rag-eval "
                f"--pdf \"{d.get('pdf', 'FILE')}\" --data-dir \"{d['dir']}\" --doc \"what the document is\" build")
    for d in documents:
        if unbuilt(dirs[d["label"]]):
            raise Stop(build(d))
    try:
        multi = Multi(dirs)
        retriever = picked_over(multi, dirs, chosen=True)
    except (OSError, RuntimeError) as e:   # built in part, or with other settings
        raise Stop(f"The documents of {path} cannot be searched: {e}")
    config.DOC_DESCRIPTION = described
    return SimpleNamespace(by_id=multi.chunks, retriever=retriever, k=config.DEFAULT_K, preset="improved"), documents, questions


class Inspector:
    def __init__(self, asker, preset, compare=None, documents=None, questions=None):
        self.by_id, self.retriever, self.k = asker.by_id, asker.retriever, asker.k
        self.name, self.system, self.compare = asker.preset, preset["system"], compare
        self.texts = {c: located._norm(located._body(x.text)) for c, x in self.by_id.items()}
        self.names = {d["label"]: d["name"] for d in documents or []}
        self.pdfs = {d["label"]: config.ROOT / d["pdf"] for d in documents if d.get("pdf")} if documents else {"": config.PDF_PATH}
        if questions is None:
            own = config.DATA == config.ROOT / "data" and (located.DIR / "items.jsonl").exists()
            questions = [{**it, "group": "Answer in several places" if it["wide"] else "Answer in one place"}
                         for it in (located.load("test2", probes=False) if own else [])]
        self.items = {it["id"]: it for it in questions}
        self.lock = threading.Lock()  # one question at a time, so what it spent can be told

    def info(self):
        return {"document": config.DOC_DESCRIPTION, "system": self.name, "passages": len(self.by_id),
                "models": {"embedding": config.EMBED_MODEL, "answer": config.CHAT_MODEL,
                           "picking": config.PICK_MODEL if hasattr(self.retriever, "pick") else None},
                "compare": self.compare is not None, "pdfs": [label for label, p in self.pdfs.items() if p.exists()],
                "questions": [{"id": i, "question": it["question"], "group": it["group"]} for i, it in self.items.items()]}

    def ask(self, question, item=None, with_answer=True, with_baseline=False):
        from .cli import page_refs
        with self.lock:
            before = spent()
            steps = retrieve(self.retriever, question, self.k, len(self.by_id))
            out = {}
            if with_answer:
                out = answer(question, Found(steps["read"]), self.by_id, self.k, system=self.system)
            other = self.compare(question) if with_baseline and self.compare else None
            after = spent()
        was_read = [c for c, _ in steps["read"]]
        cites, lost = cited(out.get("citations"), was_read)
        note = steps["note"]
        if lost:
            note = f"{note} {lost} of the answer's citations could not be matched to a passage that was read.".strip()
        item = self.items.get(item) if item else None
        if item and " ".join(item["question"].split()) != question:
            item = None  # the question was edited, so the reference no longer belongs to it
        needed = facts(item, steps, self.texts) if item else []
        picked, read = ({c for c, _ in steps[name] or []} for name in ("picked", "read"))
        shown, labels = [c for c, _ in steps["shown"]], list(self.names)
        rows = []
        for c in shown + [c for c, _ in steps["read"] if c not in shown]:
            x, label = self.by_id[c], c.split(":")[0] if ":" in c else ""
            rank, score = steps["ranked"].get(c, (None, 0.0))
            context = x.text.split("\n", 1)[0][len("Context: "):] if x.text.startswith("Context: ") else ""
            rows.append({"id": c, "rank": rank, "score": round(score, 3), "label": label, "document": self.names.get(label, ""),
                         "order": labels.index(label) if label in labels else 0,
                         "pages": [x.page_start, x.page_end], "context": context, "text": strip_context(x.text).strip(),
                         "shown": c in shown, "picked": c in picked, "read": c in read, "cited": c in cites,
                         "holds": [n for n, need in enumerate(needs(item) if item else []) if has(need, self.texts[c])]})
        looked = steps["looked_in"]
        most = max((sum(c.startswith(f"{x}:") for c in shown) for x in looked or []), default=0)
        at_most = f"{most} in each document" if looked else len(shown)
        return {"question": question, "found": out.get("found"),
                "answer": page_refs((out.get("answer") or "").strip(), self.by_id, self.names, was_read) if with_answer else None,
                "counts": {"all": len(self.by_id), "shown": len(shown),
                           "picked": None if steps["picked"] is None else len(picked), "read": len(read),
                           "cited": len(cites) if with_answer else None},
                "looked_in": None if looked is None else [self.names.get(x, x) for x in looked],
                "note": note, "passages": rows, "needed": needed,
                "verdict": verdict(needed, at_most) if needed else "", "reference": item.get("answer", "") if item else "",
                "baseline": other, "calls": after[0] - before[0], "cost": round(after[1] - before[1], 5)}


def spent():
    """(calls, dollars) this app has recorded; a call answered from the cache is not recorded."""
    rows = llm.usage(os.environ["RAG_RUN_TAG"]).values()
    return sum(r["calls"] for r in rows), sum(r["cost"] for r in rows)


def handler(inspector, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body, kind="application/json", status=200):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            # A question can cost money, so another site open in the same browser must not ask one.
            origin = self.headers.get("Origin")
            if self.headers.get("Host") in hosts and (origin is None or origin.split("://")[-1] in hosts):
                return True
            self.reply({"error": "This page answers only to itself."}, status=403)
            return False

        def do_GET(self):
            if not self.allowed():
                return
            path, query = urlsplit(self.path).path, parse_qs(urlsplit(self.path).query)
            if path == "/":
                self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/info":
                self.reply(inspector.info())
            elif path == "/source.pdf":
                pdf = inspector.pdfs.get(query.get("document", [""])[0])   # only the ones the app was started with
                if pdf is None or not pdf.exists():
                    return self.reply({"error": "No such document."}, status=404)
                self.reply(pdf.read_bytes(), "application/pdf")
            else:
                self.reply({"error": "No such page."}, status=404)

        def do_POST(self):
            length = self.headers.get("Content-Length") or "0"
            if not length.isdigit():
                return self.reply({"error": "The request could not be read."}, status=400)
            body = self.rfile.read(min(int(length), 100_000))
            if not self.allowed():
                return
            if self.path != "/api/ask" or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply({"error": "No such page."}, status=404)
            try:
                asked = json.loads(body)
                question = " ".join(str(asked["question"]).split())
            except (ValueError, KeyError, TypeError):
                return self.reply({"error": "The request could not be read."}, status=400)
            if not question:
                return self.reply({"error": "Type a question first."}, status=400)
            try:
                self.reply(inspector.ask(question, asked.get("item"), asked.get("answer", True), asked.get("baseline", False)))
            except Exception as e:  # noqa: BLE001  shown on the page; the server goes on
                text = f"{type(e).__name__}: {e}"
                if any(w in text.lower() for w in ("credentials", "api_key", "api key")):
                    text = ("No API key is set, so only questions asked before can be answered. "
                            "Set OPENROUTER_API_KEY and start the app again.")
                self.reply({"error": text.splitlines()[0][:300]}, status=500)

    return Handler


class Server(ThreadingHTTPServer):
    # On Windows reusing an address lets a second copy share the port: both start, one gets
    # every request, and the other's system is never the one on the page.
    allow_reuse_address = os.name != "nt"


def serve(asker, preset, compare, port, browser=True, documents=None, questions=None):
    try:
        server = Server(("127.0.0.1", port), handler(Inspector(asker, preset, compare, documents, questions), port))
    except OSError as e:
        raise Stop(f"Port {port} cannot be used ({e.strerror}). Choose another with --port.")
    url = f"http://127.0.0.1:{port}"
    print(f"{url}   (Ctrl+C ends)", flush=True)
    if browser:
        webbrowser.open(url)
    server.serve_forever()
