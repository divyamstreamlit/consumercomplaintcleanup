"""Wall-clock baseline of the clustered pipeline, with the hot functions wrapped
by a counting timer.

cProfile is deliberately not used: its per-call overhead inflates this
call-heavy workload past 25 minutes and reorders the ranking.

Usage:
    .venv/bin/python -u scripts/bench_pipeline.py
"""

import time
from collections import defaultdict

import pandas as pd

import src.pipeline as P

LABELS = "data/eval/cluster_labels_v1.csv"
REFERENCE = "data/reference/dc_businesses.csv"

STATS = defaultdict(lambda: [0, 0.0])  # name -> [calls, seconds]


def wrap(module, name):
    fn = getattr(module, name)

    def timed(*a, **kw):
        t = time.perf_counter()
        try:
            return fn(*a, **kw)
        finally:
            s = STATS[name]
            s[0] += 1
            s[1] += time.perf_counter() - t

    setattr(module, name, timed)


# Wrapped where pipeline.py looks them up -- it imported them by name.
for fname in (
    "fuzzy_match",
    "disambiguate_by_address",
    "suggest_for_row",
    "token_document_frequency",
    "token_name_index",
    "build_address_index",
    "build_street_suffix_index",
    "build_name_choices",
    "build_registry_token_index",
    "build_exact_token_entity_index",
    "build_phrase_index",
    "load_approved_mapping",
):
    if hasattr(P, fname):
        wrap(P, fname)


def main():
    labels = pd.read_csv(LABELS)
    complaints = pd.DataFrame({
        "entered_business_name": labels["entered_name"],
        "entered_address": labels["entered_address"],
    })
    reference = pd.read_csv(REFERENCE)

    t0 = time.perf_counter()
    result = P.process_complaints_clustered(complaints, reference)
    total = time.perf_counter() - t0

    print(f"\nTOTAL: {total:.1f}s on {len(complaints)} rows "
          f"({total / len(complaints) * 1000:.0f} ms/row)")
    print(f"confidence: {result['confidence'].value_counts().to_dict()}\n")
    print(f"{'function':32} {'calls':>7} {'total s':>9} {'ms/call':>9} {'% of run':>9}")
    for name, (calls, secs) in sorted(STATS.items(), key=lambda kv: -kv[1][1]):
        print(f"{name:32} {calls:7d} {secs:9.1f} "
              f"{secs / max(calls, 1) * 1000:9.1f} {secs / total * 100:8.1f}%")


if __name__ == "__main__":
    main()
