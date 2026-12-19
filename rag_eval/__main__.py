"""Command line: python -m rag_eval <command> [options]"""
import argparse
import json

from . import config


def main():
    p = argparse.ArgumentParser(prog="rag_eval")
    sub = p.add_subparsers(dest="cmd", required=True)

    def chunk_opts(sp):
        sp.add_argument("--min-tokens", type=int, default=config.CHUNK_MIN_TOKENS)
        sp.add_argument("--max-tokens", type=int, default=config.CHUNK_MAX_TOKENS)

    sp = sub.add_parser("ingest", help="PDF -> chunks -> embeddings -> Chroma")
    chunk_opts(sp)
    sp.add_argument("--no-embed", action="store_true", help="chunk only, no API calls")

    sp = sub.add_parser("ask", help="answer one question")
    chunk_opts(sp)
    sp.add_argument("question")
    sp.add_argument("--retriever", default="hybrid",
                    choices=["dense", "bm25", "hybrid", "rerank", "routed", "decomposed", "expanded", "picked", "fulldoc"])
    sp.add_argument("--system", default=None, choices=["slotcheck", "general"],
                    help="answer prompt: default is the assignment's; slotcheck checks the period first")
    sp.add_argument("-k", type=int, default=config.DEFAULT_K)
    sp.add_argument("--threshold", type=float, default=config.DEFAULT_THRESHOLD)

    sp = sub.add_parser("bench", help="generate the benchmark")
    sp.add_argument("--n", type=int, default=60, help="answerable questions to attempt")
    sp.add_argument("--n-neg", type=int, default=15, help="unanswerable questions")
    sp.add_argument("--seed", type=int, default=0)

    sub.add_parser("import-review", help="copy human marks from benchmarks/earlier/v1/review.csv")

    sp = sub.add_parser("eval-retrieval")
    chunk_opts(sp)
    sp.add_argument("--retrievers", default="bm25,dense,hybrid")
    sp.add_argument("--verified-only", action="store_true")

    sp = sub.add_parser("eval-generation")
    chunk_opts(sp)
    sp.add_argument("--retriever", default="hybrid", choices=["dense", "bm25", "hybrid"])
    sp.add_argument("-k", type=int, default=config.DEFAULT_K)
    sp.add_argument("--threshold", type=float, default=config.DEFAULT_THRESHOLD)
    sp.add_argument("--verified-only", action="store_true")

    sp = sub.add_parser("variants", help="reword each question four ways and verify")
    sp.add_argument("--verified-only", action="store_true")

    sp = sub.add_parser("eval-semantic", help="retrieval by wording, overlap, consistency")
    chunk_opts(sp)
    sp.add_argument("--retrievers", default="bm25,dense,hybrid")
    sp.add_argument("-k", type=int, default=config.DEFAULT_K)
    sp.add_argument("--verified-only", action="store_true")

    sp = sub.add_parser("pilot-slots", help="slot-level judging on a sample of questions")
    sp.add_argument("--n", type=int, default=10)
    sp.add_argument("--second-model", default=None, help="e.g. google/gemini-3.8-flash")

    sp = sub.add_parser("pipeline", help="corpus -> facts -> items -> review -> systems -> report")
    sp.add_argument("--config", required=True)
    sp.add_argument("--force", default="", help="comma-separated stages to rerun")
    sp.add_argument("--stages", default="", help="comma-separated stages to run (default all)")

    sp = sub.add_parser("calibrate", help="judge vs human agreement")
    sp.add_argument("--tag", required=True, help="e.g. hybrid_k5_300_500")

    a = p.parse_args()
    if a.cmd == "ingest":
        from . import ingest
        ingest.run(a.min_tokens, a.max_tokens, embed=not a.no_embed)
    elif a.cmd == "ask":
        from .answer import answer
        from .ingest import load_chunks
        from .retrieve import build
        by_id = {c.id: c for c in load_chunks(a.min_tokens, a.max_tokens)}
        ret = build(a.retriever, a.min_tokens, a.max_tokens)
        print(json.dumps(answer(a.question, ret, by_id, a.k, a.threshold, system=a.system), indent=2,
                         ensure_ascii=False))
    elif a.cmd == "bench":
        from .earlier import bench
        bench.run(a.n, a.n_neg, a.seed)
    elif a.cmd == "import-review":
        from .earlier import bench
        bench.import_review()
    elif a.cmd == "eval-retrieval":
        from .earlier.evaluate import eval_retrieval
        eval_retrieval(tuple(a.retrievers.split(",")), min_tokens=a.min_tokens,
                       max_tokens=a.max_tokens, verified_only=a.verified_only)
    elif a.cmd == "eval-generation":
        from .earlier.evaluate import eval_generation
        eval_generation(a.retriever, a.k, a.threshold, a.min_tokens, a.max_tokens,
                        a.verified_only)
    elif a.cmd == "variants":
        from .earlier.semantic import build_variants
        build_variants(a.verified_only)
    elif a.cmd == "eval-semantic":
        from .earlier.semantic import eval_semantic
        eval_semantic(tuple(a.retrievers.split(",")), a.k, a.min_tokens, a.max_tokens,
                      a.verified_only)
    elif a.cmd == "pilot-slots":
        from .earlier.slots import pilot
        pilot(a.n, second_model=a.second_model)
    elif a.cmd == "pipeline":
        from .earlier.pipeline import run
        run(a.config, force=tuple(x for x in a.force.split(",") if x),
            stages=[x for x in a.stages.split(",") if x] or None)
    elif a.cmd == "calibrate":
        from .earlier.evaluate import calibrate
        calibrate(a.tag)


if __name__ == "__main__":
    main()
