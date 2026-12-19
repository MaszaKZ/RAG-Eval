"""Markdown report for a pipeline run: results, review, calibration, work.

Dev and test are reported apart. Dev scores are what the systems were tuned
on; test scores are the claim. Every table gives "fully correct" two ways, on
the required key points and on all key points, so the choice of rule cannot
move a conclusion unnoticed."""
import json
from collections import Counter, defaultdict

from .. import capability as cap, config, metrics

CAL_SETS = [("score_review", "results/earlier/v3"), ("combo_review", "results/earlier/v3"), ("fulldoc_review", "results/earlier/v3")]


def _rows(out, name, retriever, items, suffix=""):
    path = out / f"capability_rows_{name}{suffix}.jsonl"
    rows = {}
    if not path.exists():
        return rows
    for r in map(json.loads, open(path, encoding="utf-8")):
        it = items.get(r["id"])
        if it and it.get("verified") and r["retriever"] == retriever:
            rows[r["id"]] = r | {"_full": float(cap.strict_full(r, it)), "_all": float(cap._full(r)),
                                 "_cap": it["capability"]}
    return rows


def judge_calibration():
    """Agreement of the answer grader with stored blind grades (single-filing
    calibration sets). Rerun whenever the grader's model or prompt changes."""
    agree = total = 0
    for stem, folder in CAL_SETS:
        key = config.ROOT / folder / f"{stem}_key.jsonl"
        grade = config.ROOT / folder / f"{stem}_grades.jsonl"
        if not key.exists() or not grade.exists():
            continue
        g = {json.loads(l)["rid"]: json.loads(l) for l in open(grade, encoding="utf-8")}
        for k in map(json.loads, open(key, encoding="utf-8")):
            if k["rid"] in g:
                total += 1
                agree += k["behaviour_ok"] == g[k["rid"]]["behaviour_ok"]
    return agree, total


def _cell(vals):
    if not vals:
        return "-"
    ci = metrics.bootstrap_ci(vals)
    return f"{ci[0]:.2f} [{ci[1]:.2f}, {ci[2]:.2f}]"


def _table(systems, data, base, title, note):
    m = lambda xs: sum(xs) / len(xs) if xs else float("nan")  # noqa: E731
    caps = sorted({r["_cap"] for rows in data.values() for r in rows.values()})
    lines = [f"## {title}", "", note, ""]
    if not caps:
        return lines + ["Not run.", ""]
    lines += ["Fully correct on the required key points, with a 95% bootstrap interval:", "",
              "| capability | n | " + " | ".join(s["name"] for s in systems) + " |",
              "|---" * (len(systems) + 2) + "|"]
    for c in ["ALL"] + caps:
        pick = lambda s, f: [r[f] for r in data[s["name"]].values() if c == "ALL" or r["_cap"] == c]  # noqa: E731
        n = max(len(pick(s, "_full")) for s in systems)
        lines.append(f"| {c} | {n} | " + " | ".join(_cell(pick(s, "_full")) for s in systems) + " |")
    lines += ["", "The same on all key points (the stricter rule): " + ", ".join(
        f"`{s['name']}` {m([r['_all'] for r in data[s['name']].values()]):.2f}" for s in systems
        if data[s["name"]]) + ".", "", f"Paired against `{base}`:", ""]
    for s in systems:
        if s["name"] == base:
            continue
        a, b = data[base], data[s["name"]]
        ids = sorted(set(a) & set(b))
        if not ids:
            continue
        for field, label in (("_full", "required points"), ("_all", "all points")):
            p = metrics.paired_bootstrap([a[i][field] for i in ids], [b[i][field] for i in ids])
            lines.append(f"- `{s['name']}`, {label}: {m([a[i][field] for i in ids]):.2f} -> "
                         f"{m([b[i][field] for i in ids]):.2f}, P(not better) = {p:.2f}")
    return lines + [""]


def write(cfg, out):
    from .pipeline import reviewer_conflicts, roles
    systems = cfg["systems"]
    base = cfg.get("baseline", systems[0]["name"])
    all_items = cap.load()
    items = {it["id"]: it for it in all_items}
    ret = lambda s: s["run"].get("retrievers", ["dense"])[0]  # noqa: E731
    dev = {s["name"]: _rows(out, s["name"], ret(s), items) for s in systems}
    test = {s["name"]: _rows(out, s["name"], ret(s), items, "_test") for s in systems}
    n_split = Counter(it.get("split") for it in all_items if it.get("verified"))
    n_ext = sum(it.get("source") == "external" for it in all_items)
    lines = [f"# Pipeline run: {cfg['name']}", "", cfg.get("description", ""), "",
             f"Items: {n_split.get('dev', 0)} dev, {n_split.get('test', 0)} test "
             f"({n_ext} of the test items were written independently of this project's generator).", ""]

    lines += ["## How far these numbers can be trusted", ""]
    runs_path = out / "test_runs.jsonl"
    runs = [json.loads(l) for l in open(runs_path, encoding="utf-8")] if runs_path.exists() else []
    if not runs:
        lines.append("- The test set has not been run. Everything below is a dev score: the systems' prompts "
                     "and settings may have been changed while looking at these items.")
    for s in systems:
        seen = list(dict.fromkeys(r["fingerprint"] for r in runs if r["system"] == s["name"]))
        if len(seen) == 1:
            lines.append(f"- `{s['name']}`: one version ({seen[0]}) has been scored on the test set. Its test "
                         "score is held out.")
        elif seen:
            lines.append(f"- `{s['name']}`: {len(seen)} different versions have been scored on the test set "
                         f"({', '.join(seen)}). Its test score is no longer held out; treat it as a dev score.")
    if n_ext == 0:
        lines.append("- No independently written questions. Dev and test items come from the same generator and "
                     "share its question patterns (a metric, a scope, a period), which the answer prompts were "
                     "also written around. A held-out score here shows the system is not fitted to particular "
                     "items; it does not show it handles questions of other kinds. Add questions with "
                     "`external_items` in the config (see pipelines/external_items.example.jsonl).")
    clash = reviewer_conflicts(cfg)
    lines.append("- Model families: " + "; ".join(f"{k}: {v}" for k, v in roles(cfg).items()) + "."
                 + (f" The reviewer shares a family with: {', '.join(clash)}." if clash else
                    " The reviewer shares a family with no other part."))
    lines.append("- Reviews and grades are by models. No item or grade here was checked by a person unless it is "
                 "in the human queue and someone worked through it.")
    lines.append("")

    lines += _table(systems, test, base, "Test results",
                    "Run once the systems were final (`--stages test`).")
    if n_ext:
        ext = {s["name"]: {i: r for i, r in test[s["name"]].items() if r["_cap"] == "external"} for s in systems}
        lines += _table(systems, ext, base, "Test results on independently written questions",
                        "The only items not produced by this project's generator.")
    lines += _table(systems, dev, base, "Dev results",
                    "The items the systems were developed against. Expect these to be higher than test.")

    rev = json.loads((out / "review_report.json").read_text())
    lines += ["## Item review (acceptance test per type)", "",
              "| capability | items | reviewed first | errors | error upper 95% | accepted | then reviewed | how |",
              "|---|---|---|---|---|---|---|---|"]
    for c, r in rev["per_capability"].items():
        lines.append(f"| {c} | {r['items']} | {r['sampled']} | {r['sample_errors']} | {r['error_upper_95']} | "
                     f"{'yes' if r['accepted'] else 'no'} | {r['escalated_reviews']} | {r.get('mode', '')} |")
    t = rev["totals"]
    lab_drop = sum(1 for _ in open(out / "items_dropped_by_label.jsonl", encoding="utf-8"))
    lines += ["", f"Labelling dropped {lab_drop} items automatically (a candidate contradicted the label). "
              f"Review dropped {t['dropped']} of {t['items']} items. "
              f"Reviews per 100 items: {t['reviews_per_100']}. Human queue: {t['human_queue']} items "
              f"({t['human_per_100']} per 100)."]

    agree, total = judge_calibration()
    lines += ["", "## Grader calibration", "",
              f"Behaviour verdicts agree with stored blind grades on {agree}/{total} calibration answers. "
              "The blind grades are by a model, from single-filing runs."]

    by_cap_exp = defaultdict(lambda: defaultdict(int))
    for it in all_items:
        if it.get("verified"):
            by_cap_exp[it["capability"]][f"{it.get('split', '?')} {it['expected']}"] += 1
    lines += ["", "## Item labels (from the fact index)", "", "| capability | split and expected behaviour |",
              "|---|---|"]
    for c, d in sorted(by_cap_exp.items()):
        lines.append(f"| {c} | " + ", ".join(f"{k} {v}" for k, v in sorted(d.items())) + " |")
    path = out / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
