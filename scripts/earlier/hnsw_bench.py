"""HNSW trade-offs in Chroma: recall, latency, build time and memory.

The filing has only ~200 chunks, too few for an approximate index to matter.
This builds a synthetic corpus around the real embeddings: each vector is a
real chunk embedding plus Gaussian noise, renormalized, so the corpus keeps
the real clustering instead of being uniform random. Ground truth is exact
cosine search with numpy; recall@10 is the share of the true top 10 that HNSW
returns.

Run from the project root: python scripts/earlier/hnsw_bench.py [n_vectors]
"""
import json
import sys
import time

import numpy as np

sys.path.insert(0, ".")
import chromadb  # noqa: E402

from rag_eval import config  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 50_000
N_QUERIES, K, NOISE = 200, 10, 0.012


def real_vectors():
    db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    vecs = []
    for name in ("chunks_tables_300_500", "chunks_tables_200_300", "chunks_tables_600_800", "chunks_300_500"):
        try:
            vecs.append(np.array(db.get_collection(name).get(include=["embeddings"])["embeddings"]))
        except Exception:
            pass
    return np.vstack(vecs)


def synth(centers, n, rng):
    idx = rng.integers(0, len(centers), n)
    x = centers[idx] + rng.normal(0, NOISE, (n, centers.shape[1]))
    return (x / np.linalg.norm(x, axis=1, keepdims=True)).astype(np.float32)


def main():
    rng = np.random.default_rng(0)
    centers = real_vectors()
    data, queries = synth(centers, N, rng), synth(centers, N_QUERIES, rng)
    d = data.shape[1]
    probe = centers[:50] / np.linalg.norm(centers[:50], axis=1, keepdims=True)
    noisy = probe + rng.normal(0, NOISE, probe.shape)
    noisy /= np.linalg.norm(noisy, axis=1, keepdims=True)
    print(f"{N:,} vectors x {d} dims from {len(centers)} real centres; a synthetic vector keeps "
          f"cosine {float(np.mean(np.sum(noisy * probe, axis=1))):.2f} with its own centre")
    t = time.perf_counter()
    truth = np.argsort(-(queries @ data.T), axis=1)[:, :K]
    brute_ms = (time.perf_counter() - t) / N_QUERIES * 1000
    client = chromadb.EphemeralClient()
    ids = [str(i) for i in range(N)]
    rows = []
    # ef_search set after creation (collection.modify) did not change results in
    # this Chroma version, so every (M, ef_search) pair gets its own build.
    for m in (8, 16, 32):
        for ef in (10, 50, 200):
            name = f"bench_m{m}_ef{ef}"
            col = client.create_collection(name, configuration={"hnsw": {
                "space": "cosine", "max_neighbors": m, "ef_construction": 100, "ef_search": ef}})
            t = time.perf_counter()
            for s0 in range(0, N, 5000):
                col.add(ids=ids[s0:s0 + 5000], embeddings=data[s0:s0 + 5000])
            build = time.perf_counter() - t
            t = time.perf_counter()
            res = col.query(query_embeddings=queries, n_results=K)
            ms = (time.perf_counter() - t) / N_QUERIES * 1000
            got = [[int(x) for x in r] for r in res["ids"]]
            recall = np.mean([len(set(g) & set(tr)) / K for g, tr in zip(got, truth.tolist())])
            rows.append({"M": m, "ef_search": ef, "recall@10": round(float(recall), 3),
                         "ms_per_query": round(ms, 2), "build_s": round(build, 1)})
            print(rows[-1])
            client.delete_collection(name)
    print(f"exact numpy search: {brute_ms:.2f} ms per query (batched)")

    # Memory model: raw float32 vectors plus the HNSW graph (layer 0 keeps up to
    # 2*M neighbour ids of 4 bytes per vector; upper layers add about 1/M more).
    print("\nMemory estimate (GB) = vectors x dims x 4 B + vectors x 2M x 4 B x (1 + 1/M)")
    print("| vectors | dims | raw vectors | graph M=16 | total |")
    print("|---|---|---|---|---|")
    for n in (1e4, 1e6, 1e8):
        for dims in (256, 1536, 3072):
            raw = n * dims * 4 / 1e9
            graph = n * 2 * 16 * 4 * (1 + 1 / 16) / 1e9
            print(f"| {n:,.0f} | {dims} | {raw:,.2f} | {graph:,.2f} | {raw + graph:,.2f} |")
    (config.ROOT / "results/earlier/v3" / "hnsw_bench.json").write_text(json.dumps(
        {"n": N, "dims": d, "noise": NOISE, "rows": rows, "exact_ms_per_query": brute_ms}, indent=2))


if __name__ == "__main__":
    main()
