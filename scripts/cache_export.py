"""Move the model-call cache between machines.

data/llm_cache.sqlite is too large for git, almost all of it embeddings. The
chat entries (answers, routing, judging, question generation) are small and
are what makes a rerun reproduce the saved results; embeddings are cheap to
recompute.

  python scripts/cache_export.py export   # sqlite -> data/llm_cache_chat.jsonl.gz
  python scripts/cache_export.py import   # the reverse; existing entries are kept
"""
import gzip
import json
import sqlite3
import sys

sys.path.insert(0, ".")
from rag_eval import config  # noqa: E402

DUMP = config.DATA / "llm_cache_chat.jsonl.gz"


def export():
    db = sqlite3.connect(config.CACHE_PATH)
    n = 0
    with gzip.open(DUMP, "wt", encoding="utf-8") as f:
        for k, v in db.execute("SELECT k, v FROM cache ORDER BY k"):
            if not v.startswith("["):  # embeddings are stored as lists
                f.write(json.dumps([k, v]) + "\n")
                n += 1
    print(f"{n} chat entries -> {DUMP} ({DUMP.stat().st_size / 1e6:.1f} MB)")


def load():
    config.DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.CACHE_PATH)
    db.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT)")
    before = db.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
    with gzip.open(DUMP, "rt", encoding="utf-8") as f:
        db.executemany("INSERT OR IGNORE INTO cache VALUES (?,?)", (json.loads(line) for line in f))
    db.commit()
    print(f"{db.execute('SELECT COUNT(*) FROM cache').fetchone()[0] - before} entries added")


if __name__ == "__main__":
    {"export": export, "import": load}[sys.argv[1] if len(sys.argv) > 1 else "export"]()
