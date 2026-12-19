"""Precision of the passages really read: how many of them hold something the answer needs.

    python scripts/precision.py            # the 80 test questions whose answer is in one place

After the cutoff (baseline) or after picking and reading the sections around the picks (improved).
Two ways of averaging: over the questions, where each counts alike, and over all the passages
together, where a question with many passages counts more. A figure counts only as a whole: 40 is
not in 1,400. Every call must be in the cache, so this costs nothing; like the indexes, the cache is
not in the repository, so it runs only where the systems were built. Its output is in RESULTS.md,
section 39.1."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rag_eval.cli import PRESETS  # noqa: E402

SYSTEMS = {"Baseline": ("baseline", {}),
           "Improved, gemini-3.8-flash picking": ("improved", {"RAG_PICK_MODEL": "google/gemini-3.8-flash"}),
           "Improved, claude-haiku-5.5 picking": ("improved", {"RAG_PICK_MODEL": "anthropic/claude-haiku-5.5"})}


def score(retriever):
    """In a process of its own, as the settings are read on import: one row of the table."""
    import warnings
    warnings.simplefilter("error")   # a picking call that fails falls back with a warning; here it must not
    from rag_eval import config, llm, located
    from rag_eval.app import holds
    from rag_eval.ingest import load_chunks
    from rag_eval.retrieve import build, filter_by_threshold

    def no_calls():
        raise RuntimeError("a call is not in the cache; this script makes no API calls")
    llm.client = no_calls
    texts = {c.id: located._norm(located._body(c.text)) for c in load_chunks()}
    system, rows = build(retriever), []
    for it in located.load("test2", probes=False):
        if it["wide"]:
            continue
        hits = system.search(it["question"], config.DEFAULT_K)
        if system.name == "dense":
            hits = filter_by_threshold(hits, config.DEFAULT_THRESHOLD)
        found = [[holds(a, texts[c]) for a in it["anchors"]] for c, _ in hits]
        rows.append((len(hits), sum(map(any, found)), sum(map(all, found))))
    read = sum(n for n, _, _ in rows)
    mean = lambda i: sum(r[i] / r[0] if r[0] else 0 for r in rows) / len(rows)
    print(f"ROW {len(rows)} | {read / len(rows):.1f} | {mean(1):.0%} | {mean(2):.0%} | {sum(r[1] for r in rows) / read:.0%} |")


def main():
    running = {}
    for name, (preset, more) in SYSTEMS.items():
        clean = {k: v for k, v in os.environ.items() if not k.startswith("RAG_")}
        env = {**clean, **PRESETS[preset]["env"], **more, "PYTHONIOENCODING": "utf-8"}
        running[name] = subprocess.Popen([sys.executable, __file__, "--score", PRESETS[preset]["retriever"]], cwd=ROOT,
                                         env=env, text=True, encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    print("| System | Questions | Passages read, mean | Hold some of it | Hold all of it | Hold some, all passages together |")
    print("|---|---|---|---|---|---|")
    failed = False
    for name, p in running.items():
        out, err = p.communicate()
        row = next((line[4:] for line in out.splitlines() if line.startswith("ROW ")), None)
        if row is None:
            failed = True
            print(f"{name}: not scored: {(err.strip().splitlines() or ['no message'])[-1]}", file=sys.stderr)
        else:
            print(f"| {name} | {row}")
    sys.exit(failed)


if __name__ == "__main__":
    score(sys.argv[2]) if sys.argv[1:2] == ["--score"] else main()
