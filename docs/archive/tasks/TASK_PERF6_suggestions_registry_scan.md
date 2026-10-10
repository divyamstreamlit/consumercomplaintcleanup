# PERF-6 — reviewer-suggestion registry scan

**Date:** 2026-08-27
**Status authority:** `EVAL.md` scoreboard row 39. This note records the
implementation boundary and measurement; it does not independently declare the
task done.

## Defect

`suggest_for_row` scanned `reference_df.itertuples(index=False)` for every
REVIEW row. The admission test read only `entity_id` from each materialized
seven-column row, then looked up the already-precomputed name tokens in
`registry_tokens`. The other registry fields were needed only for the small
number of rows surviving exact distinctive-brand overlap.

The clustered pipeline had already built both indexes needed to avoid that
work:

- `registry_tokens`, in registry order, maps each entity ID to its significant
  name tokens.
- `reference_by_id` maps the same entity IDs to complete registry rows.

Rebuilding or rescanning the registry here was redundant.

## Change

`suggest_for_row` now accepts an optional `reference_by_id` beside its existing
optional `registry_tokens`:

1. Walk `registry_tokens.items()` in its inherited registry order.
2. Run the unchanged `_distinctive_overlap` admission test on those tokens.
3. Fetch `reference_by_id[entity_id]` only for exact-overlap survivors that need
   address parsing and ranking.

Both indexes retain build-if-None fallbacks for direct callers. The row-level
and clustered pipeline paths pass their once-per-run `reference_by_id` map.
Candidate admission, ranking, tie order, reason text, and serialized evidence
are unchanged.

## Non-vacuous tests

- A fake reference object raises if `itertuples` is called while both indexes
  are supplied. The optimized suggestion call succeeds and equals the fallback
  output.
- Reversing `reference_by_id` insertion order leaves suggestions unchanged,
  pinning `registry_tokens` as the load-bearing candidate order.

## Measured result

The same frozen 1,605-row Tier B input was run immediately before and after the
change. Both runs used the real clustered pipeline and the 18,048-row registry.

| measurement | before | after |
|---|---:|---:|
| full clustered pipeline | 79.135 s | 72.646 s |
| change | | **-6.489 s (-8.2%)** |
| output | 1,605 rows, 34 columns | exact frame equality |

The equality check used `pandas.testing.assert_frame_equal(...,
check_exact=True)` over every column, including all reviewer `sugg_*` fields,
legacy `alt_*` fields, decisions, notes, and cluster identifiers. The frozen
four-column Tier B prediction was also byte-identical to the row-38 baseline;
the scorer's determinism gate passed.

Verification:

- pytest: **516 passed**, up from 514 through two additive tests.
- Tier A: **201/201** (45/45, 45/45, 21/21, 90/90).
- Tier B: wrong-merge **0.47%**, missed-merge **0.98%**, count-exact **98.03%**,
  max overcount **9**, and location accuracy **90.72%** — all unchanged.
- `git diff --check`: clean.

## Non-goals

- No inverted token-to-entity candidate index was added; candidate admission is
  unchanged and remains linear in the token index.
- `_distinctive_overlap`, its thresholds, and its phrase rescue are untouched.
- Registry loading and dtypes are untouched.
- `api_resolve.py`'s separately identified per-call index build is not bundled.
