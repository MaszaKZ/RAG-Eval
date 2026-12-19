"""rag-eval: build an index for a PDF, ask it questions, and check it.

  rag-eval                                     open a session: every line you type is a question
  rag-eval ask What was total revenue?         one question; quotes are not needed
  rag-eval ask "first question" "second one"   several, each in quotes
  rag-eval ask -f questions.txt                one question per line (lines starting with # are skipped)
  rag-eval ask --compare ...                   the baseline's answer beside the improved system's
  rag-eval ask --sources ...                   also print the passages the answer cites
  rag-eval app                                 a page in the browser that shows what each step did

In a session a line is a question unless it starts with "/":
  /compare  /sources   switch the comparison or the cited passages on and off
  /info  /help  /quit

  rag-eval info                                which document, which system, what has been built
  rag-eval build                               parse, chunk, embed and index the document
  rag-eval check                               checks against the PDF that need no questions
  rag-eval probes --answers 30                 program-made probes: retrieval, and answers on a sample

Options for every command, before or after it:
  --preset improved|baseline   improved (default): tables kept whole, each passage labelled with where
                               it sits, sections read around a hit. baseline: the assignment's pipeline.
  --pdf FILE                   another document; its index is kept in data_other/<file name>
  --data-dir DIR               keep (or find) the document's index here instead
  --doc "what the document is" given once at build: it labels every passage and is named in prompts

Every setting can also be given as an environment variable (see README); the
options here only fill in what is not already set. Model calls need
OPENROUTER_API_KEY or OPENAI_API_KEY. The older research commands remain under
`python -m rag_eval`.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import textwrap

from .errors import Stop

PRESETS = {
    "baseline": {"env": {"RAG_PARSER": "unstructured"}, "retriever": "dense", "system": None},
    "improved": {"env": {"RAG_PARSER": "layout", "RAG_CONTEXT": "1", "RAG_PROMPT_SET": "general",
                         "RAG_TRANSLATE": "1", "RAG_CHAT_MODEL": "anthropic/claude-haiku-5.5",
                         "RAG_UNITS": "paragraph"},
                 "retriever": "picked", "system": "general"},
}
COMMON = {"preset": "improved", "pdf": None, "data_dir": None, "doc": None, "debug": False}


def parser():
    # The same options are accepted before and after the command. They have no
    # default in either place (main fills in COMMON afterwards): a default set
    # on the command's copy would overwrite what was given before the command.
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--preset", choices=sorted(PRESETS), help="which system (default: improved)")
    common.add_argument("--pdf", metavar="FILE", help="the document (default: data/source.pdf)")
    common.add_argument("--data-dir", metavar="DIR", help="where the document's index is kept")
    common.add_argument("--doc", metavar="TEXT", help="what the document is, in a few words (given at build)")
    common.add_argument("--debug", action="store_true", help="show the full error when something fails")

    p = argparse.ArgumentParser(prog="rag-eval", description=__doc__, parents=[common],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", metavar="{ask,app,info,build,check,probes,targeted}")

    sp = sub.add_parser("ask", parents=[common], help="answer questions",
                        description="Answer questions from the document. With no question and no file, "
                                    "questions are read from the keyboard (or from a pipe), one per line.")
    sp.add_argument("questions", nargs="*", metavar="QUESTION")
    sp.add_argument("-f", "--file", help="a text file with one question per line")
    sp.add_argument("-c", "--compare", action="store_true", help="answer with the baseline as well")
    sp.add_argument("-s", "--sources", action="store_true", help="print the cited passages")
    sp.add_argument("-k", type=int, default=None, help="passages to retrieve before sections are read (default 5)")
    sp.add_argument("--json", action="store_true", help="print the results as JSON")

    sp = sub.add_parser("app", parents=[common], help="see in the browser what each step did with a question")
    sp.add_argument("--port", type=int, default=8017)
    sp.add_argument("--no-browser", action="store_true", help="do not open the page")
    sp.add_argument("--documents", metavar="FILE", help="a JSON file naming several built documents to search together")

    sub.add_parser("info", parents=[common], help="which document and system; what has been built")

    sp = sub.add_parser("build", parents=[common], help="parse, chunk, embed and index the document")
    sp.add_argument("--no-embed", action="store_true", help="parse and chunk only; no API calls")

    sp = sub.add_parser("check", parents=[common], help="checks against the PDF that need no questions")
    sp.add_argument("--no-search", action="store_true", help="skip the check that calls the embedding API")

    sp = sub.add_parser("probes", parents=[common], help="generate probes from the PDF and score the system on them")
    sp.add_argument("--answers", type=int, default=0, metavar="N",
                    help="also answer N sampled probes (one model call each), graded by exact match")
    sp.add_argument("--short", action="store_true",
                    help="also word the sentence probes as short questions (two small model calls each) and score them")
    sub.add_parser("targeted", parents=[common],
                   help="score the system on the questions that each target one bottleneck")
    return p


def settings(a):
    """Put the options into the environment, where rag_eval.config reads them
    when it is imported. Anything the caller has already set is left alone."""
    for key, value in PRESETS[a.preset]["env"].items():
        os.environ.setdefault(key, value)
    if a.pdf:
        if not os.path.exists(a.pdf):
            raise Stop(f"No such file: {a.pdf}")
        os.environ["RAG_PDF"] = os.path.abspath(a.pdf)
        if not a.data_dir and "RAG_DATA_DIR" not in os.environ:
            # Each document has its own index; without a place named, it goes by the file's name.
            stem = os.path.splitext(os.path.basename(a.pdf))[0]
            os.environ["RAG_DATA_DIR"] = os.path.join("data_other", stem)
    if a.data_dir:
        os.environ["RAG_DATA_DIR"] = os.path.abspath(a.data_dir)
    if a.doc:
        os.environ["RAG_DOC_DESCRIPTION"] = a.doc
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def again(a, command):
    """The command line that repeats this document's options, for messages."""
    parts = ["rag-eval"]
    if a.preset != "improved":
        parts += ["--preset", a.preset]
    if a.pdf:
        parts += ["--pdf", f'"{a.pdf}"']
    if a.data_dir:
        parts += ["--data-dir", f'"{a.data_dir}"']
    return " ".join(parts + [command])


def built(a):
    """The chunks of the index, or a plain message saying how to build it."""
    from . import config
    from .ingest import chunks_path, load_chunks, missing_index
    if not chunks_path(config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS).exists() or missing_index():
        if not config.PDF_PATH.exists():
            raise Stop(f"No document at {config.PDF_PATH}. Name one with --pdf FILE.")
        raise Stop(f"{config.PDF_PATH.name} has no index for the {a.preset} system in {config.DATA}.\n"
                   f"Build it first:  {again(a, 'build')}")
    return load_chunks()


def questions_from(a):
    """Questions from the command line, a file, a pipe or the keyboard, in that order.

    On the command line a question may be typed without quotes: the shell then
    hands over its words one by one, and words with no space in any of them are
    one question. Several questions are given in quotes, one each."""
    if a.questions:
        if any(" " in q.strip() for q in a.questions):
            yield from a.questions
        else:
            yield " ".join(a.questions)
    if a.file:
        if not os.path.exists(a.file):
            raise Stop(f"No such file: {a.file}")
        with open(a.file, encoding="utf-8-sig") as f:
            yield from (line.strip() for line in f if line.strip() and not line.lstrip().startswith("#"))
    if a.questions or a.file:
        return
    if not sys.stdin.isatty():
        yield from (line.strip() for line in sys.stdin if line.strip())
        return
    print("Type a question and press Enter. /help lists the actions; /quit or an empty line ends.", file=sys.stderr)
    while True:
        try:
            line = input("? ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not line:
            return
        yield line


ACTIONS = """  /compare   answer with the baseline as well (switch on or off)
  /sources   print the passages each answer cites (switch on or off)
  /info      which document and system this is
  /help      this list
  /quit      end the session"""


def action(a, line):
    """A line of a session that starts with "/": an action, never a question.
    Returns False when the session should end."""
    word = line[1:].split()[0].lower() if line[1:].split() else "help"
    if word in ("quit", "exit", "q"):
        return False
    if word in ("compare", "sources"):
        if word == "compare" and a.preset == "baseline":
            print("  this session is already the baseline; start without --preset baseline to compare")
        else:
            setattr(a, word, not getattr(a, word))
            print(f"  {word} {'on' if getattr(a, word) else 'off'}")
    elif word == "info":
        info(a)
    else:
        print(ACTIONS if word == "help" else f"  no such action: /{word}\n{ACTIONS}")
    return True


class Asker:
    """Answers with the system this process was started for. The index is loaded once."""

    def __init__(self, a):
        from . import config
        from .retrieve import build
        self.preset = a.preset
        self.by_id = {c.id: c for c in built(a)}
        self.retriever = build(PRESETS[a.preset]["retriever"])
        self.k = a.k or config.DEFAULT_K

    def __call__(self, question):
        from .answer import answer
        from .ingest import strip_context
        out = answer(question, self.retriever, self.by_id, self.k, system=PRESETS[self.preset]["system"])
        cited = [c for c in out.get("citations") or [] if c in self.by_id]
        return {"question": question, "system": self.preset, "found": bool(out.get("found")),
                "answer": page_refs((out.get("answer") or "").strip(), self.by_id),
                "passages_read": len(out.get("retrieved", [])),
                "citations": [{"id": c, "pages": [self.by_id[c].page_start, self.by_id[c].page_end],
                               "text": strip_context(self.by_id[c].text).strip()} for c in cited]}


def page_refs(text, by_id, names=None, read=()):
    """Passage ids the answer model wrote into its text (c0053, c0053-c0054) as page numbers:
    the ids are the system's own and mean nothing to the reader. With several documents an id
    carries a label (10k:c0053), and names says what to call each. An id without its label is
    placed when just one of the passages read has that number."""
    names = names or {}

    def swap(m):
        label, first, last = m.group(1) or "", m.group(2), m.group(3) or m.group(2)
        before = ""
        if label + first not in by_id and label[:-1] not in names:   # "Source:c0053": a word, not a document
            same = [c for c in read if c.endswith(f":{first}")]
            before, label = label, same[0][:-len(first)] if len(same) == 1 else ""
        if label + first not in by_id or label + last not in by_id:
            return m.group(0)
        a, b = by_id[label + first].page_start, by_id[label + last].page_end
        name = names.get(label[:-1], "")
        return before + (f"{name}, " if name else "") + (f"p. {a}" if a == b else f"pp. {a}-{b}")
    return re.sub(r"\b(\w+:)?(c\d{4})\b(?:\s*[-–]\s*(?:\1)?(c\d{4})\b)?", swap, text)


def other_system(a, base_env, questions):
    """The baseline's answers, from a second process: a system's settings are
    read once, when the package is imported, so two systems cannot share one."""
    cmd = [sys.executable, "-m", "rag_eval.cli", "--preset", "baseline", "ask", "--json"]
    for flag, value in (("--pdf", a.pdf), ("--data-dir", a.data_dir), ("--doc", a.doc)):
        if value:
            cmd += [flag, value]
    env = dict(base_env, PYTHONIOENCODING="utf-8")
    done = subprocess.run(cmd + list(questions), env=env, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise Stop("The baseline could not answer: " + (done.stderr.strip().splitlines() or ["no message"])[-1])
    return json.loads(done.stdout)


def pages(result):
    nums = sorted({p for c in result["citations"] for p in range(c["pages"][0], c["pages"][1] + 1)})
    return ("p. " if len(nums) == 1 else "pp. ") + ", ".join(map(str, nums)) if nums else "no passage cited"


def show(result, label="", sources=False):
    width = 96
    head = f"{label}: " if label else ""
    text = result["answer"] if result["found"] else "Not found in the passages read. " + result["answer"]
    for n, para in enumerate(text.split("\n")):
        pad = "  " if label else ""
        print(textwrap.fill(para, width, initial_indent=head if n == 0 else pad, subsequent_indent=pad) if para else "")
    print(f"  [{pages(result)}; {result['passages_read']} passages read]")
    if sources:
        for c in result["citations"]:
            a, b = c["pages"]
            print(f"\n  -- page {a if a == b else f'{a}-{b}'} ({c['id']})")
            body = " ".join(c["text"].split())
            print(textwrap.fill(body[:700] + (" ..." if len(body) > 700 else ""), width,
                                initial_indent="     ", subsequent_indent="     "))


def ask(a, base_env):
    if a.compare and a.preset == "baseline":
        raise Stop("--compare sets the baseline beside the improved system; leave out --preset baseline.")
    asker = Asker(a)
    session = not (a.questions or a.file)  # lines come from the keyboard or a pipe
    typed = session and sys.stdin.isatty()
    results, n = [], 0
    for question in questions_from(a):
        if session and question.startswith("/"):
            if not action(a, question):
                break
            continue
        n += 1
        row = [asker(question)]
        if a.compare:
            row = other_system(a, base_env, [question]) + row
        results += row
        if a.json:
            continue
        if not typed:
            print(f"{'' if n == 1 else chr(10)}{n}. {question}")
        for r in row:
            show(r, r["system"] if a.compare else "", a.sources)
        if typed:
            print()
    if a.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    elif not results and not session:
        raise Stop("No question given.")


def app(a, base_env):
    from . import app as page
    a.k = None
    # The app's calls are recorded under a name of their own, the baseline's process included,
    # so the cost it shows is not mixed with that of another run.
    os.environ["RAG_RUN_TAG"] = base_env["RAG_RUN_TAG"] = f"app-{os.getpid()}"
    if a.documents:
        if a.preset == "baseline":
            raise Stop("--documents searches with the improved system; leave out --preset baseline.")
        asker, documents, questions = page.several(a.documents)
        return page.serve(asker, PRESETS[a.preset], None, a.port, not a.no_browser, documents, questions)
    compare = None if a.preset == "baseline" else lambda question: other_system(a, base_env, [question])[0]
    page.serve(Asker(a), PRESETS[a.preset], compare, a.port, not a.no_browser)


def info(a):
    from . import config, ingest, sections
    lo, hi = config.CHUNK_MIN_TOKENS, config.CHUNK_MAX_TOKENS
    print(f"document     {config.PDF_PATH}{'' if config.PDF_PATH.exists() else '  (missing)'}")
    print(f"described as {config.DOC_DESCRIPTION}")
    print(f"index in     {config.DATA}")
    print(f"system       {a.preset}: parser {config.PARSER}, embeddings {config.EMBED_MODEL}, "
          f"answers by {config.CHAT_MODEL}, retriever {PRESETS[a.preset]['retriever']}")
    path = ingest.chunks_path(lo, hi)
    if not path.exists():
        print(f"built        no  ->  {again(a, 'build')}")
        return
    if ingest.missing_index():
        print(f"built        no, the passages are there and their vectors are not  ->  {again(a, 'build')}")
        return
    chunks = ingest.load_chunks()
    line = f"built        yes: {len(chunks)} passages of {lo}-{hi} tokens, pages 1-{chunks[-1].page_end}"
    if config.UNITS and ingest.units_path(lo, hi).exists():
        line += f"; {sum(1 for _ in open(ingest.units_path(lo, hi), encoding='utf-8'))} search units"
    if config.QUESTIONS and ingest.questions_path(lo, hi).exists():
        line += f"; {sum(1 for _ in open(ingest.questions_path(lo, hi), encoding='utf-8'))} indexed questions"
    print(line)
    if config.PARSER == "layout" and sections._path().exists():
        cut = json.loads(sections.cutoff_path().read_text(encoding="utf-8")) if sections.cutoff_path().exists() else {}
        print(f"outline      {len(sections.load_sections())} sections; a hit is kept at "
              f"{cut.get('ratio', '?')} of the best score")
    key = "OPENROUTER_API_KEY" if os.environ.get("OPENROUTER_API_KEY") else \
        "OPENAI_API_KEY" if os.environ.get("OPENAI_API_KEY") else None
    print(f"API key      {key or 'not set (OPENROUTER_API_KEY or OPENAI_API_KEY); only cached calls will work'}")


def build(a):
    from . import config, ingest
    if not config.PDF_PATH.exists():
        raise Stop(f"No document at {config.PDF_PATH}. Name one with --pdf FILE.")
    config.DATA.mkdir(parents=True, exist_ok=True)
    ingest.run(embed=not a.no_embed)
    if config.PARSER == "layout" and not a.no_embed:
        from . import retrieve, sections
        sections._path().unlink(missing_ok=True)
        sections.cutoff_path().unlink(missing_ok=True)
        print(f"{len(sections.build_sections())} sections in the outline; similarity cutoff "
              f"{sections.calibrate_cutoff(retrieve.Dense())['ratio']} of each search's best score")
    print(f"Ready:  {again(a, 'ask')} \"your question\"")


def check(a):
    from . import checks, config
    built(a)
    for name, value in checks.check(config.PARSER, search=not a.no_search).items():
        print(f"{name}: {value}")


def probes(a):
    from . import config, probes as pr
    built(a)
    preset = PRESETS[a.preset]
    pr.auto()
    pr.retrieve("auto", preset["retriever"], config.DEFAULT_K, f"_{a.preset}", name="auto_items.jsonl")
    if a.short:
        pr.short()
        pr.retrieve("auto", preset["retriever"], config.DEFAULT_K, f"_{a.preset}", name="short_items.jsonl")
    if a.answers:
        pr.answers(preset["retriever"], a.answers, tag=f"_{a.preset}", system=preset["system"])


def targeted(a):
    from . import targeted as tg
    built(a)
    if not tg.load():
        raise Stop(f"No targeted questions in {tg.DIR}. Build them first: python -m rag_eval.targeted build "
                   "(then the writing and checking steps its brief files describe, and assemble).")
    preset = PRESETS[a.preset]
    # A name of its own: rows_improved and rows_baseline are the results the report quotes.
    tg.run(preset["retriever"], f"_{a.preset}_rerun", preset["system"])


def main(argv=None):
    a = parser().parse_args(argv)
    for name, default in COMMON.items():
        if not hasattr(a, name):
            setattr(a, name, default)
    if a.cmd is None:  # no command: a session of questions
        a = argparse.Namespace(**{**vars(a), "cmd": "ask", "questions": [], "file": None, "compare": False,
                                  "sources": False, "k": None, "json": False})
    base_env = dict(os.environ)
    try:
        settings(a)
        {"ask": lambda: ask(a, base_env), "app": lambda: app(a, base_env), "info": lambda: info(a), "build": lambda: build(a),
         "check": lambda: check(a), "probes": lambda: probes(a), "targeted": lambda: targeted(a)}[a.cmd]()
    except Stop as e:
        sys.exit(f"rag-eval: {e}")
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:  # noqa: BLE001
        if a.debug:
            raise
        text = f"{type(e).__name__}: {e}"
        if "credentials" in text.lower() or "api_key" in text.lower() or "api key" in text.lower():
            text = ("No API key. Set OPENROUTER_API_KEY or OPENAI_API_KEY; without one only calls "
                    "already in the cache can be answered.")
        sys.exit(f"rag-eval: {text.splitlines()[0][:300]}\n(run again with --debug for the full error)")


if __name__ == "__main__":
    main()
