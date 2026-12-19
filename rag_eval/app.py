"""A page in the browser that shows what each step of the system did with a question.

  rag-eval app            then open http://127.0.0.1:8017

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

from . import config, llm, located
from .answer import answer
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
    """{ranking, shown, picked, read, note}: every passage by similarity, then what each step kept."""
    base = getattr(retriever, "base", retriever)
    ranking = base.search(question, total)
    if not hasattr(retriever, "pick"):
        read = retriever.search(question, k)
        if retriever.name == "dense":
            read = filter_by_threshold(read, config.DEFAULT_THRESHOLD)
        return {"ranking": ranking, "shown": ranking[:k], "picked": None, "read": read, "note": ""}
    shown = retriever.candidates(question)[0]
    note = ""
    try:
        picked = retriever.pick(question, shown)
        if not picked:
            note = "Nothing was picked, so the passages nearest to the question were read."
    except Exception as e:  # noqa: BLE001  as in Picked.search: similarity alone still answers
        picked, note = [], f"Picking failed ({type(e).__name__}), so the passages nearest to the question were read."
    if picked:
        read = retriever.around(picked[: retriever.max_picks])
    else:
        read = retriever.around([(c, s) for c, s in shown[:k] if s >= retriever.ratio * shown[0][1]])
    return {"ranking": ranking, "shown": shown, "picked": picked, "read": read, "note": note}


def holds(anchor, text):
    """Is the text an answer needs in a passage? A figure counts only as a whole: 40 is not in
    1,400. (The saved scores match any part of the text, so they can be a little kinder.)"""
    a = located._norm(anchor)
    start, end = (r"(?<![\d.,])" if a[:1].isdigit() else ""), (r"(?![.,]?\d)" if a[-1:].isdigit() else "")
    return bool(a) and re.search(start + re.escape(a) + end, text) is not None


def facts(item, steps, texts):
    """For each piece of text the answer needs: how far it got."""
    place = {c: n for n, (c, _) in enumerate(steps["ranking"], 1)}
    out = []
    for anchor in item["anchors"]:
        having = {c for c, t in texts.items() if holds(anchor, t)}
        got = {name: any(c in having for c, _ in steps[name] or []) for name in ("shown", "read")}
        where = ("read" if got["read"] else "not in the index" if not having else "ranked too low" if not got["shown"]
                 else "below the cutoff" if steps["picked"] is None else "not picked")
        out.append({"text": anchor, "where": where, "rank": min((place[c] for c in having if c in place), default=None)})
    return out


def verdict(needed, shown):
    """Where the question went wrong, in one sentence: the earliest step that lost something."""
    lost = {w: [f for f in needed if f["where"] == w]
            for w in ("not in the index", "ranked too low", "below the cutoff", "not picked")}
    if lost["not in the index"]:
        return "Lost before searching: some of the text the answer needs is in no passage. Look at parsing and splitting."
    if lost["ranked too low"]:
        worst = max(f["rank"] or 0 for f in lost["ranked too low"])
        return f"Lost in the ranking: some of the text the answer needs ranks {worst}, and only the first {shown} are looked at."
    if lost["below the cutoff"]:
        return "Lost at the similarity cutoff: the text the answer needs was near enough to be shown and scored too low to be read."
    if lost["not picked"]:
        return "Lost in the picking: the small model was shown the text the answer needs and did not pick it."
    return "Everything the answer needs was read. If the answer is wrong, the answer step is at fault."


class Inspector:
    def __init__(self, asker, preset, compare=None):
        self.by_id, self.retriever, self.k = asker.by_id, asker.retriever, asker.k
        self.name, self.system, self.compare = asker.preset, preset["system"], compare
        self.texts = {c: located._norm(located._body(x.text)) for c, x in self.by_id.items()}
        own = config.DATA == config.ROOT / "data" and (located.DIR / "items.jsonl").exists()
        self.items = {it["id"]: it for it in located.load("test2", probes=False)} if own else {}
        self.lock = threading.Lock()  # one question at a time, so what it spent can be told

    def info(self):
        return {"document": config.DOC_DESCRIPTION, "system": self.name, "passages": len(self.by_id),
                "models": {"embedding": config.EMBED_MODEL, "answer": config.CHAT_MODEL,
                           "picking": config.PICK_MODEL if hasattr(self.retriever, "pick") else None},
                "compare": self.compare is not None, "pdf": config.PDF_PATH.exists(),
                "questions": [{"id": i, "question": it["question"], "wide": it["wide"]} for i, it in self.items.items()]}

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
        cited = [c for c in out.get("citations") or [] if c in self.by_id]
        item = self.items.get(item) if item else None
        if item and " ".join(item["question"].split()) != question:
            item = None  # the question was edited, so the reference no longer belongs to it
        needed = facts(item, steps, self.texts) if item else []
        place, score = {c: n for n, (c, _) in enumerate(steps["ranking"], 1)}, dict(steps["ranking"])
        picked, read = ({c for c, _ in steps[name] or []} for name in ("picked", "read"))
        shown = [c for c, _ in steps["shown"]]
        rows = []
        for c in shown + [c for c, _ in steps["read"] if c not in shown]:
            x = self.by_id[c]
            context = x.text.split("\n", 1)[0][len("Context: "):] if x.text.startswith("Context: ") else ""
            rows.append({"id": c, "rank": place.get(c), "score": round(score.get(c, 0.0), 3),
                         "pages": [x.page_start, x.page_end], "context": context, "text": strip_context(x.text).strip(),
                         "shown": c in shown, "picked": c in picked, "read": c in read, "cited": c in cited,
                         "holds": [n for n, f in enumerate(needed) if holds(f["text"], self.texts[c])]})
        return {"question": question, "found": out.get("found"),
                "answer": page_refs((out.get("answer") or "").strip(), self.by_id) if with_answer else None,
                "counts": {"all": len(self.by_id), "shown": len(shown),
                           "picked": None if steps["picked"] is None else len(picked), "read": len(read),
                           "cited": len(set(cited)) if with_answer else None},
                "note": steps["note"], "passages": rows, "needed": needed,
                "verdict": verdict(needed, len(shown)) if item else "", "reference": item["answer"] if item else "",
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
            path = self.path.split("?")[0]
            if path == "/":
                self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/info":
                self.reply(inspector.info())
            elif path == "/source.pdf" and config.PDF_PATH.exists():
                self.reply(config.PDF_PATH.read_bytes(), "application/pdf")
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


def serve(asker, preset, compare, port, browser=True):
    from .cli import Stop
    try:
        server = Server(("127.0.0.1", port), handler(Inspector(asker, preset, compare), port))
    except OSError as e:
        raise Stop(f"Port {port} cannot be used ({e.strerror}). Choose another with --port.")
    url = f"http://127.0.0.1:{port}"
    print(f"{url}   (Ctrl+C ends)", flush=True)
    if browser:
        webbrowser.open(url)
    server.serve_forever()
