"""Smoke-test the cached registry embedding index (Net 2, Task A).

Not a pass/fail test — an eyeball check that semantic similarity search over
the registry returns sane neighbours before any resolution logic (Task B) is
built on top of it. Queries are deliberately worded *differently* from the
registered names they should surface, since that mismatch is the entire reason
Net 2 exists: character-level fuzzy matching already handles the cases where
the spelling is close.

    PYTHONPATH=. .venv/bin/python scripts/embedding_smoke.py
    PYTHONPATH=. .venv/bin/python scripts/embedding_smoke.py --compare-prefix

`--compare-prefix` re-runs each query with the BGE instruction prefix omitted,
to confirm the asymmetric-prefix handling is actually earning its keep rather
than being cargo-culted from the model card.
"""

import argparse
import sys
import time

import numpy as np
import pandas as pd

from src.embedding_resolve import (
    BGE_QUERY_PREFIX,
    build_registry_embeddings,
    embed_queries,
    load_model,
)

REGISTRY_PATH = "data/reference/dc_businesses.csv"
TOP_K = 5

# (query, what a human would expect to see surface). The expectation is a note
# for the reader, not an assertion — several of these are genuinely ambiguous
# and seeing *why* they rank the way they do is the point of the exercise.
SMOKE_QUERIES = [
    ("the cupcake shop in georgetown", "GEORGETOWN CUPCAKE"),
    ("drugstore near dupont circle", "DUPONT CIRCLE PHARMACY"),
    ("corner market", "THE CORNER MARKET / FOUR CORNERS MARKET"),
    ("place that sells hardware and tools", "a hardware store"),
    ("chinese food restaurant", "a Chinese restaurant"),
    ("barber shop for haircuts", "a barber / salon"),
]


def _top_k(query_vecs: np.ndarray, matrix: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Return (indices, scores) of the k best registry rows per query.

    Both sides are unit-normalized, so the dot product *is* cosine similarity —
    no separate normalization step, and the whole 18k-row search is one matmul.
    """
    scores = query_vecs @ matrix.T
    idx = np.argsort(-scores, axis=1)[:, :k]
    return idx, np.take_along_axis(scores, idx, axis=1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare-prefix",
        action="store_true",
        help="also show results with the BGE query prefix omitted",
    )
    args = parser.parse_args()

    reference_df = pd.read_csv(REGISTRY_PATH, dtype=str)
    model = load_model()

    t0 = time.time()
    matrix, ids = build_registry_embeddings(reference_df, model=model)
    print(f"index: {matrix.shape[0]} rows x {matrix.shape[1]} dims  (ready in {time.time() - t0:.2f}s)")
    print(f"device: {model.device}\n")

    name_by_id = dict(zip(reference_df["entity_id"], reference_df["registered_name"]))

    queries = [q for q, _ in SMOKE_QUERIES]
    t0 = time.time()
    query_vecs = embed_queries(queries, model=model)
    idx, scores = _top_k(query_vecs, matrix, TOP_K)
    per_row_ms = (time.time() - t0) * 1000 / len(queries)

    if args.compare_prefix:
        # Same encode path, minus the instruction — isolates the prefix's effect.
        bare = model.encode(queries, convert_to_numpy=True, normalize_embeddings=True)
        bare_idx, bare_scores = _top_k(bare.astype(np.float32), matrix, TOP_K)

    for i, (query, expected) in enumerate(SMOKE_QUERIES):
        print(f'"{query}"')
        print(f"   expect: {expected}")
        for rank in range(TOP_K):
            entity_id = ids[idx[i, rank]]
            print(f"   {rank + 1}. {scores[i, rank]:.3f}  {name_by_id.get(entity_id, '?')}  [{entity_id}]")
        if args.compare_prefix:
            print("   -- without the BGE query prefix --")
            for rank in range(TOP_K):
                entity_id = ids[bare_idx[i, rank]]
                print(f"   {rank + 1}. {bare_scores[i, rank]:.3f}  {name_by_id.get(entity_id, '?')}  [{entity_id}]")
        print()

    print(f"query latency: {per_row_ms:.1f} ms/row (encode + full 18k-row search)")
    print(f"query prefix in use: {BGE_QUERY_PREFIX!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
