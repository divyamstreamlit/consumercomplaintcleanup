"""Probe, not a landed feature: does rapidfuzz.process.cdist beat fuzzy_match's
per-query process.extract loop, and does swapping to it change anything a
downstream consumer can see?

Written during the investigation of why the PERF track (EVAL_ARCHIVE.md rows 9-12)
plateaued at 129.2s against what was then a 90s target -- see EVAL_ARCHIVE.md's
"Investigation notes" subsection for what this found, what it leaves open,
and why the idea is currently parked. Not wired into src/clean_names.py or
src/pipeline.py; this only measures the idea in isolation against the real
registry, the five Tier A sets, and the Tier B label set.

Mirrors src/pipeline.py:181-186 exactly -- expand_business_alias() before
normalize_name(), and classify_match() called with lookup_name (the
alias-expanded name), not the raw entered string. An earlier version of this
probe skipped both and so was not measuring the pipeline's actual path.

Two separate equivalence questions, because they have different answers:
  - DECISION: does (entity_id, suggested_name, confidence) change? No, 0/1855.
  - WRITTEN OUTPUT: does the top-3 that lands in alt_name_2/3 + alt_score_2/3
    change? Yes, 50/1855 (2.7%) -- all top-3 ORDER changes among tied scores.
    pipeline.py:414 writes round(score, 1), which absorbs the raw score noise
    entirely; ordering is what survives it.

Usage:
    .venv/bin/python -u scripts/probe_cdist_batching.py
"""
import sys
import time

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

sys.path.insert(0, ".")  # run from repo root
from src.aliases import expand_business_alias
from src.clean_names import MatchCandidate, build_name_choices, classify_match, normalize_name

REFERENCE = "data/reference/dc_businesses.csv"
TOP_N = 3  # NUM_ALTERNATES

DATASETS = [
    ("TIER A  eval_dirty_cases_1", "data/synthetic/eval_dirty_cases_1.csv", "entered_business_name"),
    ("TIER A  eval_dirty_cases_2", "data/synthetic/eval_dirty_cases_2.csv", "entered_business_name"),
    ("TIER A  eval_dirty_cases_3", "data/synthetic/eval_dirty_cases_3.csv", "entered_business_name"),
    ("TIER A  adversarial_codex_3",
     "data/synthetic/adversarial_cases_codex_3_address_alternates.csv", "entered_business_name"),
    ("TIER A  adversarial_codex_4",
     "data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv", "entered_business_name"),
    ("TIER B  cluster_labels_v1", "data/eval/cluster_labels_v1.csv", "entered_name"),
]


def run(label, path, col, name_choices, choice_values, choice_ids):
    raw = pd.read_csv(path)[col].fillna("").astype(str).tolist()
    lookups = [expand_business_alias(r) for r in raw]
    pairs = [(lu, normalize_name(lu)) for lu in lookups]
    nonblank = [(lu, nm) for lu, nm in pairs if nm]

    # ---- current: one process.extract call per query ----
    t0 = time.perf_counter()
    current = [process.extract(nm, name_choices.choices, scorer=fuzz.WRatio, limit=TOP_N)
               for _lu, nm in nonblank]
    t_cur = time.perf_counter() - t0

    # ---- candidate: one process.cdist call for every query at once ----
    t0 = time.perf_counter()
    matrix = process.cdist([nm for _lu, nm in nonblank], choice_values,
                           scorer=fuzz.WRatio, workers=-1)
    batched = []
    for row in matrix:
        part = np.argpartition(-row, TOP_N - 1)[:TOP_N]
        idx = part[np.argsort(-row[part], kind="stable")]  # tie -> lower original index
        batched.append([(choice_values[i], float(row[i]), choice_ids[i]) for i in idx])
    t_bat = time.perf_counter() - t0

    mismatches, order_diff, written_diff = [], 0, 0
    for (lu, _nm), cur, bat in zip(nonblank, current, batched):
        cur_c = [MatchCandidate(entity_id=e, registered_name=name_choices.lookup[e], score=s)
                 for _n, s, e in cur]
        bat_c = [MatchCandidate(entity_id=e, registered_name=name_choices.lookup[e], score=s)
                 for _n, s, e in bat]
        if classify_match(cur_c, lu) != classify_match(bat_c, lu):
            mismatches.append((lu, classify_match(cur_c, lu), classify_match(bat_c, lu)))
        if [c.entity_id for c in cur_c] != [c.entity_id for c in bat_c]:
            order_diff += 1
        # what actually reaches the CSV: pipeline.py:414 rounds to 1dp
        if ([(c.entity_id, round(c.score, 1)) for c in cur_c]
                != [(c.entity_id, round(c.score, 1)) for c in bat_c]):
            written_diff += 1

    print(f"{label:30s} n={len(nonblank):5d}  extract {t_cur:6.2f}s  cdist {t_bat:6.2f}s  "
          f"{t_cur / t_bat:4.1f}x  |  decision-mismatch {len(mismatches):3d}  "
          f"top3-order {order_diff:3d}  written-output {written_diff:3d}")
    for lu, dc, db in mismatches[:10]:
        print(f"    !! {lu!r}\n       current={dc}\n       batched={db}")
    return len(mismatches), order_diff, written_diff, len(nonblank)


def main():
    reference_df = pd.read_csv(REFERENCE)
    name_choices = build_name_choices(reference_df)
    choice_ids = list(name_choices.choices.keys())      # insertion order, load-bearing
    choice_values = list(name_choices.choices.values())  # same order
    print(f"registry: {len(choice_values)} choices\n")

    totals = [0, 0, 0, 0]
    for label, path, col in DATASETS:
        for i, v in enumerate(run(label, path, col, name_choices, choice_values, choice_ids)):
            totals[i] += v
    mm, order, written, n = totals
    print(f"\nTOTAL n={n}:  decision mismatches {mm}   top-3 order changes {order}   "
          f"written-output changes {written}")


if __name__ == "__main__":
    sys.exit(main())
