"""Semantic retrieval tests.

Generated questions tend to reuse the passage's words, so keyword search does
well on them and the benchmark says little about understanding meaning. This
module measures and removes that advantage three ways:

1. Lexical overlap: the share of a question's content words found in its
   evidence. Retrieval scores are reported by overlap bucket.
2. Variants: each question rewritten as a paraphrase that avoids the evidence
   words, a casual question with abbreviations, a Chinese question and a short
   keyword query. A judge confirms each variant asks for the same thing, so it
   inherits the original's evidence labels; no new human labels are needed.
3. Consistency (a metamorphic test): rewordings of one question should retrieve
   the same chunks. This needs no labels at all, and it flags brittle cases
   where the original is found and a rewording is not.
"""
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import bench, config, llm, metrics
from .ingest import load_chunks, relevant_chunk_ids
from .retrieve import build

STOPWORDS = set("""
a an the of in on at to for from by with and or as is are was were be been being
what which who whom how why when where does do did has have had this that these those
its it their there than then into over under about during per vs any all each
much many more most less our your his her they them we you i
""".split())

VARIANT_TYPES = ("paraphrase", "casual", "chinese", "keywords")


def _stem(word):
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def content_words(text):
    words = re.findall(r"[a-z]+|\d[\d,.]*", text.lower())
    return {_stem(w.replace(",", "")) for w in words if w not in STOPWORDS and len(w) > 1}


def lexical_overlap(question, evidence):
    """Share of the question's content words that appear in the evidence.
    1.0 means every content word is copied; near 0 means only meaning connects
    them. Chinese questions score near 0 by construction."""
    q = content_words(question)
    if not q:
        return 0.0
    return len(q & content_words(evidence)) / len(q)


def overlap_bucket(x):
    if x < 0.3:
        return "low (<0.3)"
    if x < 0.6:
        return "mid (0.3-0.6)"
    return "high (>=0.6)"


# ---------------------------------------------------------------- variants

VARIANT_SYSTEM = (
    "Rewrite a search question about {doc}, four ways. Every version must ask for "
    "exactly the same information.\n"
    "paraphrase: a full English question that avoids these words where any synonym "
    "or description works: {avoid}. Keep names and figures.\n"
    "casual: how a non-specialist would type it, short and informal, using common "
    "abbreviations such as Q2 FY25, rev, YoY.\n"
    "chinese: the question in natural Simplified Chinese.\n"
    "keywords: a 2 to 5 word search-box query.\n"
    'Reply as JSON: {{"paraphrase": "...", "casual": "...", "chinese": "...", "keywords": "..."}}'
)

EQUIV_SYSTEM = (
    "Two search queries are compared. Answer whether the second asks for the same "
    "information as the first, so that the same evidence answers both. A keyword "
    "query counts as the same if it clearly targets that information; a query that "
    "drops the period or the metric does not. "
    'Reply as JSON: {"same": true|false, "reason": "..."}'
)


def make_variants(row):
    # v3 questions can span several passages and have no single quote; the
    # reference answer then stands in for the evidence wording.
    evidence = (row["evidence"][0].get("quote") if row.get("evidence") else "") or row["reference_answer"]
    avoid = sorted(w for w in content_words(row["question"]) & content_words(evidence)
                   if not w[0].isdigit())
    out = llm.chat_json(VARIANT_SYSTEM.format(doc=config.DOC_DESCRIPTION, avoid=", ".join(avoid) or "(none)"),
                        f"Question: {row['question']}\nEvidence: {evidence}",
                        model=config.JUDGE_MODEL, temperature=0.7)
    variants = []
    for vtype in VARIANT_TYPES:
        text = (out.get(vtype) or "").strip()
        if not text:
            continue
        verdict = llm.chat_json(EQUIV_SYSTEM, f"First: {row['question']}\nSecond: {text}",
                                model=config.JUDGE_MODEL)
        variants.append({
            "id": f"{row['id']}-{vtype}", "parent": row["id"], "variant": vtype,
            "question": text, "evidence": row["evidence"], "type": row["type"],
            "overlap": lexical_overlap(text, evidence),
            "equivalent": bool(verdict.get("same")), "judge_reason": verdict.get("reason", ""),
        })
    return variants


def build_variants(verified_only=False):
    rows = [r for r in bench.load(verified_only) if r["answerable"]]
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        groups = list(pool.map(make_variants, rows))
    variants = [v for g in groups for v in g]
    path = config.BENCH_DIR / "variants.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for v in variants:
            f.write(json.dumps(v, ensure_ascii=False) + "\n")
    kept = sum(v["equivalent"] for v in variants)
    print(f"{len(variants)} variants for {len(rows)} questions; {kept} judged equivalent, "
          f"{len(variants) - kept} dropped from evaluation")
    by_type = defaultdict(list)
    for v in variants:
        if v["equivalent"]:
            by_type[v["variant"]].append(v["overlap"])
    orig = [r.get("overlap", lexical_overlap(r["question"], r["evidence"][0]["quote"])) for r in rows]
    print(f"mean word overlap with evidence: original {sum(orig) / len(orig):.2f}, " + ", ".join(
        f"{t} {sum(x) / len(x):.2f}" for t, x in by_type.items() if x))
    return variants


def load_variants():
    with open(config.BENCH_DIR / "variants.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f if json.loads(line)["equivalent"]]


# ---------------------------------------------------------------- evaluation

def _jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def eval_semantic(retrievers=("bm25", "dense", "hybrid"), k=5,
                  min_tokens=config.CHUNK_MIN_TOKENS, max_tokens=config.CHUNK_MAX_TOKENS,
                  verified_only=False):
    originals = [r for r in bench.load(verified_only) if r["answerable"]]
    parents = {r["id"] for r in originals}
    variants = [v for v in load_variants() if v["parent"] in parents]
    rows = [dict(r, variant="original", parent=r["id"],
                 overlap=r.get("overlap", lexical_overlap(r["question"], r["evidence"][0]["quote"])))
            for r in originals] + variants
    chunks = load_chunks(min_tokens, max_tokens)
    by_id = {c.id: c for c in chunks}
    gold = {r["id"]: set().union(*(set(relevant_chunk_ids(chunks, tuple(ev["span"])))
                                   for ev in r["evidence"])) for r in rows}
    config.RESULTS_DIR.mkdir(exist_ok=True)
    tag = f"{min_tokens}_{max_tokens}"
    report = {}

    for name in retrievers:
        ret = build(name, min_tokens, max_tokens)
        with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
            hits = list(pool.map(lambda r: [cid for cid, _ in ret.search(r["question"], k)], rows))
        res = {}
        for r, ids in zip(rows, hits):
            res[r["id"]] = {"ids": ids, "hit": metrics.hit_at_k(ids, gold[r["id"]], k),
                            "mrr": metrics.mrr(ids, gold[r["id"]])}

        by_variant = {}
        for vtype in ("original",) + VARIANT_TYPES:
            group = [r for r in rows if r["variant"] == vtype]
            if not group:
                continue
            entry = {"n": len(group),
                     f"hit@{k}": metrics.bootstrap_ci([res[r["id"]]["hit"] for r in group]),
                     "mrr": metrics.bootstrap_ci([res[r["id"]]["mrr"] for r in group]),
                     "mean_overlap": sum(r["overlap"] for r in group) / len(group)}
            if vtype != "original":
                a = [res[r["parent"]]["hit"] for r in group]
                b = [res[r["id"]]["hit"] for r in group]
                entry[f"delta_hit@{k}"] = (sum(b) - sum(a)) / len(group)
                # P(variant is not worse than original) under paired resampling.
                entry["p_not_worse"] = metrics.paired_bootstrap(b, a)
                entry[f"jaccard@{k}"] = sum(_jaccard(res[r["id"]]["ids"], res[r["parent"]]["ids"])
                                            for r in group) / len(group)
            by_variant[vtype] = entry

        by_overlap = defaultdict(list)
        for r in rows:
            by_overlap[overlap_bucket(r["overlap"])].append(res[r["id"]]["hit"])
        report[name] = {
            "by_variant": by_variant,
            "by_overlap": {b: (metrics.bootstrap_ci(by_overlap[b]), len(by_overlap[b]))
                           for b in ("low (<0.3)", "mid (0.3-0.6)", "high (>=0.6)")
                           if by_overlap[b]},
        }
        _write_brittle(name, tag, k, rows, res, by_id)

    out = config.RESULTS_DIR / f"semantic_{tag}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    _print(report, retrievers, k)
    print(f"\nfull results: {out}")
    return report


def _write_brittle(name, tag, k, rows, res, by_id):
    """Questions found in their original wording and missed after rewording."""
    by_parent = {r["id"]: r for r in rows if r["variant"] == "original"}
    lines = [f"# Brittle questions: {name}, chunks {tag}, top {k}\n",
             "Each entry was retrieved in its original wording and missed after rewording.\n"]
    for r in rows:
        if r["variant"] == "original":
            continue
        if res[r["parent"]]["hit"] and not res[r["id"]]["hit"]:
            p = by_parent[r["parent"]]
            lines.append(f"## {r['id']} (overlap {p['overlap']:.2f} -> {r['overlap']:.2f})\n")
            lines.append(f"Original: {p['question']}\n")
            lines.append(f"Variant: {r['question']}\n")
            lines.append(f"Evidence: {r['evidence'][0]['quote']}\n")
            for cid in res[r["id"]]["ids"][:3]:
                lines.append(f"- retrieved {cid}: {by_id[cid].text[:200]}...")
            lines.append("")
    (config.RESULTS_DIR / f"brittle_{name}_{tag}.md").write_text("\n".join(lines), encoding="utf-8")


def _fmt(ci):
    return f"{ci[0]:.2f} [{ci[1]:.2f}, {ci[2]:.2f}]"


def _print(report, retrievers, k):
    print(f"\nSemantic robustness, hit@{k} by wording (mean [95% CI]); delta is paired with "
          "the original question; jaccard is top-k overlap with the original's results\n")
    print(f"| retriever | wording | n | word overlap | hit@{k} | delta | P(not worse) | jaccard |")
    print("|---|---|---|---|---|---|---|---|")
    for name in retrievers:
        for vtype, e in report[name]["by_variant"].items():
            delta = f"{e[f'delta_hit@{k}']:+.2f}" if f"delta_hit@{k}" in e else ""
            p = f"{e['p_not_worse']:.2f}" if "p_not_worse" in e else ""
            jac = f"{e[f'jaccard@{k}']:.2f}" if f"jaccard@{k}" in e else ""
            print(f"| {name} | {vtype} | {e['n']} | {e['mean_overlap']:.2f} | "
                  f"{_fmt(e[f'hit@{k}'])} | {delta} | {p} | {jac} |")
    print(f"\nhit@{k} by word overlap between question and evidence (all wordings pooled):\n")
    print("| retriever | " + " | ".join(report[retrievers[0]]["by_overlap"]) + " |")
    print("|---" * (len(report[retrievers[0]]["by_overlap"]) + 1) + "|")
    for name in retrievers:
        cells = [f"{_fmt(ci)} (n={n})" for ci, n in report[name]["by_overlap"].values()]
        print(f"| {name} | " + " | ".join(cells) + " |")
