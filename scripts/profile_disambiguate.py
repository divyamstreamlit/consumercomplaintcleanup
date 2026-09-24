"""Fine-grained profile of disambiguate_by_address, the largest remaining cost
in the clustered run (62.0s of 129.2s at EVAL_ARCHIVE.md row 12, and never profiled
before 2026-08-15).

bench_pipeline.py wraps whole functions, which is why this cost sat as one
opaque 88.5 ms/call number for four scoreboard rows. This goes inside it.

Three stages, one command:
  1. capture -- run the clustered pipeline once with a spy on
     disambiguate_by_address to record its 701 real (name, address) argument
     pairs. Cached to scripts/.disambig_calls.json so stages 2-3 can be
     re-run offline without paying 129s each time.
  2. profile -- replay the captured calls under cProfile.
  3. ablate  -- time the Step 1 registry scan under four variants, to attribute
     the cost across the three independent defects the profile exposes.

Usage:
    .venv/bin/python -u scripts/profile_disambiguate.py          # all stages
    .venv/bin/python -u scripts/profile_disambiguate.py --ablate # stage 3 only

Findings as of 2026-08-15 are written up in EVAL_ARCHIVE.md's "Investigation notes --
disambiguate_by_address profile". Short version: ~97% of the 62s is the Step 1
scan over all 18,048 registry rows, and three separable defects account for it.
"""
import cProfile
import json
import os
import pstats
import sys
import time

sys.path.insert(0, ".")  # run from repo root
import pandas as pd
from rapidfuzz import fuzz

import src.disambiguate as D
import src.pipeline as P
from src.clean_names import (
    is_generic_token, is_sole_brand_phrase, token_document_frequency, token_name_index,
)
from src.disambiguate import (
    _distinctive_overlap, _significant_tokens, _strip_trailing_possessive,
    build_address_index, build_overlap_index, build_phrase_index,
    build_registry_token_index, disambiguate_by_address,
)

CACHE = os.path.join(os.path.dirname(__file__), ".disambig_calls.json")
COMPLAINTS = "data/eval/cluster_labels_v1.csv"
REFERENCE = "data/reference/dc_businesses.csv"


def capture():
    """Stage 1: record the real arguments disambiguate_by_address receives."""
    if os.path.exists(CACHE):
        with open(CACHE) as f:
            calls = json.load(f)
        print(f"reusing {len(calls)} captured calls from {CACHE} "
              f"(delete it to re-capture)\n")
        return calls

    captured = []
    real = D.disambiguate_by_address

    def spy(name, address, reference_df, *a, **kw):
        captured.append((name, address))
        return real(name, address, reference_df, *a, **kw)

    D.disambiguate_by_address = spy
    P.disambiguate_by_address = spy
    complaints = pd.read_csv(COMPLAINTS).rename(columns={"entered_name": "entered_business_name"})
    t0 = time.perf_counter()
    P.process_complaints_clustered(complaints, pd.read_csv(REFERENCE))
    print(f"full clustered run: {time.perf_counter() - t0:.1f}s, "
          f"{len(captured)} disambiguate_by_address calls")
    D.disambiguate_by_address = real
    P.disambiguate_by_address = real
    with open(CACHE, "w") as f:
        json.dump(captured, f)
    print(f"cached -> {CACHE}\n")
    return captured


def indexes(ref):
    """The registry-derived indexes the live clustered call passes.

    Must stay in step with src/pipeline.py's disambiguate_by_address call. It
    drifted once, and the drift is dated precisely because it decides which of
    this script's own recorded numbers are still good. This script landed in
    `67d88a9` at 06:56 on 2026-08-15; PERF-5 (`fcddfea`, 07:38 the same day)
    added overlap_index and reference_by_id to disambiguate_by_address and did
    not update this function. Because both kwargs have build-if-None fallbacks
    (src/disambiguate.py:1356-1360), their absence was silent -- every replayed
    call rebuilt both over all 18,048 registry rows instead of reusing one
    build.

    MEASURED 2026-09-05 over the 701 cached calls, replayed both ways: the
    five-index shape took 92.4s (131.8 ms/call) against 13.4s (19.2 ms/call)
    with these two supplied -- the profiler was over-reporting its own subject
    by 6.9x, paying 79.0s to rebuild indexes that cost 0.108s once. Decisions
    were identical 701/701, so this is a measurement fix and not a behaviour
    change.

    Which numbers this invalidates: only profile()'s, and only those taken
    between `fcddfea` and 2026-09-05. The 2026-08-15 findings in this module's
    docstring and in EVAL_ARCHIVE.md predate PERF-5, so the five-index shape *was* the
    live shape when they were taken and they stand. ablate() is unaffected in
    either period -- it reads four keys from this dict and never calls
    disambiguate_by_address.

    `mapping` is the one kwarg the live call passes that is deliberately left
    out: it is the approved entity-group mapping, a decision input rather than
    a registry index, and Step 1's cost does not depend on it.
    """
    doc_freq = token_document_frequency(ref)
    name_index = token_name_index(ref)
    registry_tokens = build_registry_token_index(ref)
    return dict(
        doc_freq=doc_freq,
        name_index=name_index,
        address_index=build_address_index(ref),
        registry_tokens=registry_tokens,
        phrase_index=build_phrase_index(name_index),
        overlap_index=build_overlap_index(ref, doc_freq, registry_tokens),
        reference_by_id={row.entity_id: row for row in ref.itertuples(index=False)},
    )


def profile(calls, ref, idx):
    """Stage 2: cProfile the replay."""
    def replay():
        for name, address in calls:
            disambiguate_by_address(name, address, ref, **idx)

    t0 = time.perf_counter()
    replay()
    raw = time.perf_counter() - t0
    print(f"uninstrumented replay: {raw:.1f}s ({raw / len(calls) * 1000:.1f} ms/call)\n")

    pr = cProfile.Profile()
    pr.enable()
    replay()
    pr.disable()
    pstats.Stats(pr).sort_stats("tottime").print_stats(14)


def ablate(calls, ref, idx):
    """Stage 3: attribute the Step 1 scan's cost across three separable defects.

    (a) the loop reads only row.entity_id but itertuples builds a 7-field
        namedtuple per row; the string columns are Arrow-backed, so each row
        costs 6 arrow->python conversions
    (b) stripped_input / distinctive_input inside _distinctive_overlap are
        loop-invariant -- they depend only on the entered name, but are
        rebuilt once per registry row
    (c) stripped_ref / distinctive_ref are pure functions of the registry and
        doc_freq, so they are RUN-invariant -- the same defect shape rows 9-12
        fixed, one level deeper
    """
    doc_freq, name_index = idx["doc_freq"], idx["name_index"]
    registry_tokens, phrase_index = idx["registry_tokens"], idx["phrase_index"]
    th = D._TOKEN_TYPO_THRESHOLD
    names = [n for n, _a in calls]
    overlap = {eid: (rt, {_strip_trailing_possessive(t) for t in rt},
                     {t for t in rt if not is_generic_token(t, doc_freq)})
               for eid, rt in registry_tokens.items()}

    def v0():
        for name in names:
            it = _significant_tokens(name)
            for row in ref.itertuples(index=False):
                _distinctive_overlap(it, registry_tokens[row.entity_id], doc_freq,
                                     name_index, use_phrase_rescue=True,
                                     phrase_index=phrase_index)

    def v1():
        for name in names:
            it = _significant_tokens(name)
            for _eid, rt in registry_tokens.items():
                _distinctive_overlap(it, rt, doc_freq, name_index,
                                     use_phrase_rescue=True, phrase_index=phrase_index)

    def v2():
        for name in names:
            it = _significant_tokens(name)
            si = {_strip_trailing_possessive(t) for t in it}
            di = {t for t in it if not is_generic_token(t, doc_freq)}
            for _eid, rt in registry_tokens.items():
                ex = (it & rt) | (si & {_strip_trailing_possessive(t) for t in rt})
                if ex and any(not is_generic_token(t, doc_freq) for t in ex):
                    continue
                if is_sole_brand_phrase({_strip_trailing_possessive(t) for t in ex},
                                        phrase_index, doc_freq):
                    continue
                dr = {t for t in rt if not is_generic_token(t, doc_freq)}
                any(fuzz.ratio(a, b) >= th for a in di for b in dr)

    def v3():
        for name in names:
            it = _significant_tokens(name)
            si = {_strip_trailing_possessive(t) for t in it}
            di = {t for t in it if not is_generic_token(t, doc_freq)}
            for _eid, (rt, sr, dr) in overlap.items():
                ex = (it & rt) | (si & sr)
                if ex and any(not is_generic_token(t, doc_freq) for t in ex):
                    continue
                if is_sole_brand_phrase({_strip_trailing_possessive(t) for t in ex},
                                        phrase_index, doc_freq):
                    continue
                any(fuzz.ratio(a, b) >= th for a in di for b in dr)

    print("\nStep 1 registry scan, cumulative ablation:")
    prev = None
    for label, fn in [("v0  as shipped (itertuples + _distinctive_overlap)", v0),
                      ("v1  + (a) iterate the token dict, no namedtuples  ", v1),
                      ("v2  + (b) hoist input-side loop invariants        ", v2),
                      ("v3  + (c) precompute registry side once per run   ", v3)]:
        t0 = time.perf_counter()
        fn()
        el = time.perf_counter() - t0
        print(f"  {label}: {el:6.2f}s" + (f"   (-{prev - el:5.1f}s)" if prev else ""))
        prev = el


def main():
    only_ablate = "--ablate" in sys.argv
    calls = capture()
    ref = pd.read_csv(REFERENCE)
    idx = indexes(ref)
    print(f"{len(calls)} calls, {len(ref)} registry rows")
    if not only_ablate:
        profile(calls, ref, idx)
    ablate(calls, ref, idx)


if __name__ == "__main__":
    sys.exit(main())
