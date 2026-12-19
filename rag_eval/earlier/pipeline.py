"""One command from corpus to report: python -m rag_eval pipeline --config <file>

Stages, each writing under results/earlier/runs/<name>/ and skipped when its output exists:

corpus   parse, chunk and embed the corpus for every embedding model used
facts    fact index and metric-name merging
items    generate structured questions, then label them from the fact index
review   sampled review by another model family, acceptance test per type,
         automatic escalation, human queue
split    assign every accepted item to dev or test (fixed by seed and id), and
         add independently written questions, which always go to test
systems  run every configured RAG system on the DEV items
report   capability tables with confidence intervals, paired tests against the
         baseline system, review statistics, judge calibration and the human
         work per 100 items
test     run every system on the TEST items. Never part of a default run: ask
         for it with --stages test once the systems are final. Each run is
         logged with the fingerprint of the system's prompts and settings, and
         the report shows how many different versions have seen the test set.

Develop against dev: read its failures, change prompts and settings, rerun
`--stages systems,report --force systems`. A test score is only held out for
the first version scored on it.

Every stage runs in its own process with the environment the config gives it,
because some settings are read when modules are imported.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from .. import config

DEFAULT_STAGES = ["corpus", "facts", "items", "review", "split", "systems", "report"]
ITEM_WRITER = "gpt-4.1"  # config.JUDGE_MODEL default: phrases the questions


def _env(base, extra=None):
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (base or {}).items()})
    env.update({k: str(v) for k, v in (extra or {}).items()})
    return env


def _py(code, env, log):
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(f"\n$ {code[:200]}\n")
        fh.flush()
        r = subprocess.run([sys.executable, "-u", "-c", code], cwd=config.ROOT, env=env,
                           stdout=fh, stderr=subprocess.STDOUT)
    if r.returncode:
        raise SystemExit(f"stage failed, see {log}")


def _load(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def _save(rows, path):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def roles(cfg):
    """Which model family plays which part, from the config and its env."""
    from ..capability import family
    env = cfg.get("env", {})
    out = {"item writer": family(env.get("RAG_JUDGE_MODEL", os.environ.get("RAG_JUDGE_MODEL", ITEM_WRITER))),
           "fact index and grader": family(env.get("RAG_CHECK_MODEL", config.CHECK_MODEL)),
           "reviewer": family(cfg["review"]["model"])}
    for s in cfg["systems"]:
        out[f"answerer of '{s['name']}'"] = family(
            s.get("env", {}).get("RAG_CHAT_MODEL", env.get("RAG_CHAT_MODEL", config.CHAT_MODEL)))
    return out


def reviewer_conflicts(cfg):
    """Parts that share the reviewer's model family. A reviewer from the same
    family as an answerer keeps the items that family finds natural, and one
    from the grader's family repeats the grader's mistakes."""
    r = roles(cfg)
    return [name for name, fam in r.items() if name != "reviewer" and fam == r["reviewer"]]


def assign_split(items, test_fraction=0.5, seed=0):
    """Deterministic dev/test split, stratified by capability. An item keeps a
    split it already has, so adding items later never moves old ones."""
    groups = defaultdict(list)
    for it in items:
        if it.get("split") not in ("dev", "test"):
            groups[it["capability"]].append(it)
    for cap, group in groups.items():
        group.sort(key=lambda it: hashlib.sha256(f"{seed}:{it['id']}".encode()).hexdigest())
        n_test = math.floor(len(group) * test_fraction + 0.5)
        for i, it in enumerate(group):
            it["split"] = "test" if i < n_test else "dev"
    return items


def external_items(path):
    """Questions written by someone who has not seen the system's prompts or its
    failures (see pipelines/external_items.example.jsonl). They are the only
    items that do not come from this project's own generator, so they are
    reported on their own and always belong to the test set."""
    out = []
    for i, r in enumerate(r for r in _load(path) if "_comment" not in r):
        missing =[k for k in ("question", "expected", "nuggets") if k not in r]
        if missing or r["expected"] not in ("answer", "partial", "refuse", "correct_premise"):
            raise SystemExit(f"{path} line {i + 1}: needs question, expected "
                             f"(answer|partial|refuse|correct_premise) and nuggets")
        out.append({"evidence_chunks": [], **r, "id": f"e{i:03d}", "capability": "external",
                    "source": "external", "wording": "original", "split": "test", "verified": True})
    return out


def _ids(items_path, split):
    return [it["id"] for it in _load(items_path) if it.get("split") == split]


def _run_system(sysc, base, items_path, out, log, ids, suffix=""):
    run = dict(sysc["run"])
    run.setdefault("retrievers", ["dense"])
    args = ", ".join(f"{k}={v!r}" for k, v in run.items())
    tag = f"_{sysc['name']}{suffix}"
    code = (f"from rag_eval import capability as cap; cap.run({args}, tag={tag!r}, ids={ids!r})")
    env = _env(base, {**sysc.get("env", {}), "RAG_ITEMS": items_path, "RAG_RUN_DIR": out})
    if suffix == "_test":
        # Log which version of the system saw the test set.
        code += (f"; import json, time; open(r'{out / 'test_runs.jsonl'}', 'a', encoding='utf-8').write(json.dumps("
                 f"{{'system': {sysc['name']!r}, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'fingerprint': "
                 f"cap.prompt_fingerprint({run.get('system')!r}, {run['retrievers'][0]!r}, "
                 f"{run.get('k', config.DEFAULT_K)!r})}}) + chr(10))")
    _py(code, env, log)


def run(config_path, force=(), stages=None):
    cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    out = config.ROOT / "results" / "earlier" / "runs" / cfg["name"]
    out.mkdir(parents=True, exist_ok=True)
    log = out / "pipeline.log"
    base = cfg.get("env", {})
    want = stages or DEFAULT_STAGES
    done = lambda name, path: path.exists() and name not in force  # noqa: E731

    clash = reviewer_conflicts(cfg)
    if clash and not cfg["review"].get("allow_shared_family"):
        raise SystemExit(f"review.model {cfg['review']['model']} is from the same model family as: "
                         f"{', '.join(clash)}. Choose a reviewer from another family, or set "
                         "review.allow_shared_family to true (the report will say so).")

    if "corpus" in want:
        for model in cfg["corpus"]["embed_models"]:
            mark = out / f".corpus_{model.replace('/', '-')}"
            if not done("corpus", mark):
                _py("from rag_eval import ingest; ingest.run()", _env(base, {"RAG_EMBED_MODEL": model}), log)
                mark.write_text("ok")
            print(f"corpus: {model} ready")

    if "facts" in want:
        mark = out / ".facts"
        if not done("facts", mark):
            _py("from rag_eval.earlier import facts; facts.build_index(); facts._CANON = None; facts.merge_metrics()",
                _env(base), log)
            mark.write_text("ok")
        print("facts: ready")

    items_raw, items_reviewed, items_path = (out / "items_labelled.jsonl", out / "items_reviewed.jsonl",
                                             out / "items.jsonl")
    if "items" in want:
        if not done("items", items_raw):
            ic = cfg["items"]
            _py("from rag_eval.earlier import corpus_items as ci; from rag_eval.ingest import load_chunks; "
                f"by_id = {{c.id: c for c in load_chunks()}}; "
                f"items = ci.label(ci.generate(per_pattern={ic.get('per_pattern', 8)}, seed={ic.get('seed', 0)}), by_id); "
                f"ci.save([i for i in items if i['expected'] != 'drop'], r'{items_raw}'); "
                f"ci.save([i for i in items if i['expected'] == 'drop'], r'{out / 'items_dropped_by_label.jsonl'}')",
                _env(base), log)
        n = sum(1 for _ in open(items_raw, encoding="utf-8"))
        print(f"items: {n} labelled")

    if "review" in want:
        rv = cfg["review"]
        if not done("review", items_reviewed):
            _py("import json; from rag_eval.earlier import sampled_review as sr; from rag_eval.ingest import load_chunks; "
                "from rag_eval.retrieve import build; "
                f"items = [json.loads(l) for l in open(r'{items_raw}', encoding='utf-8')]; "
                "by_id = {c.id: c for c in load_chunks()}; s = build('hybrid'); "
                f"kept, dropped, human, rep = sr.run(items, by_id, s.search, '{rv['model']}', rate={rv.get('rate', 0.25)}, "
                f"min_per={rv.get('min_per', 4)}, max_error={rv.get('max_error', 0.15)}); "
                "kept = [dict(i, verified=True) for i in kept]; "
                f"[open(p, 'w', encoding='utf-8').write(''.join(json.dumps(x, ensure_ascii=False) + chr(10) for x in xs)) "
                f"for p, xs in ((r'{items_reviewed}', kept), (r'{out / 'review_dropped.jsonl'}', dropped), "
                f"(r'{out / 'human_queue.jsonl'}', human))]; "
                f"open(r'{out / 'review_report.json'}', 'w').write(json.dumps(rep, indent=2))",
                _env(base, {"RAG_EMBED_MODEL": cfg["corpus"]["embed_models"][-1]}), log)
        print("review:", json.loads((out / "review_report.json").read_text())["totals"])

    if "split" in want:
        if not done("split", items_path):
            sp = cfg.get("split", {})
            # Items that already have a split (an earlier items.jsonl) keep it.
            old = {it["id"]: it.get("split") for it in _load(items_path)} if items_path.exists() else {}
            items = [dict(it, split=old.get(it["id"])) for it in _load(items_reviewed)]
            items = assign_split(items, sp.get("test_fraction", 0.5), sp.get("seed", 0))
            ext = cfg.get("external_items")
            if ext and (config.ROOT / ext).exists():
                items += external_items(config.ROOT / ext)
            _save(items, items_path)
        its = _load(items_path)
        print(f"split: dev {sum(i['split'] == 'dev' for i in its)}, test {sum(i['split'] == 'test' for i in its)} "
              f"(of which written independently: {sum(i.get('source') == 'external' for i in its)})")

    if "systems" in want:
        ids = _ids(items_path, "dev")
        for sysc in cfg["systems"]:
            if not done("systems", out / f"capability_rows_{sysc['name']}.jsonl"):
                _run_system(sysc, base, items_path, out, log, ids)
            print(f"system {sysc['name']}: dev done")

    if "test" in want:
        ids = _ids(items_path, "test")
        for sysc in cfg["systems"]:
            if not done("test", out / f"capability_rows_{sysc['name']}_test.jsonl"):
                _run_system(sysc, base, items_path, out, log, ids, suffix="_test")
            print(f"system {sysc['name']}: test done")

    if "report" in want or "test" in want:
        os.environ["RAG_ITEMS"] = str(items_path)
        os.environ["RAG_RUN_DIR"] = str(out)
        from .pipeline_report import write
        path = write(cfg, out)
        print(f"report: {path}")
