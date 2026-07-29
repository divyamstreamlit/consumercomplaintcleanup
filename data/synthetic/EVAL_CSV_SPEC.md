# Spec: generating a labeled evaluation CSV for this project

Use this when asking any model (or writing by hand) to generate a "dirty
cases" test file for the entity cleaner. The earlier attempt invented its
own business registry (`DC001`–`DC020`) that didn't correspond to anything
in this repo, so none of it was actually testable. This spec fixes that by
anchoring every row to the real reference list already in
`data/reference/dc_businesses.csv`.

## Required columns

```
complaint_id,entered_business_name,entered_address,expected_entity_id,expected_outcome,test_category
```

- `complaint_id` — unique row ID, e.g. `C001`, `C002`, ...
- `entered_business_name` — the messy/colloquial input to test.
- `entered_address` — the messy/colloquial address to test (may be blank).
- `expected_entity_id` — **must be one of the `entity_id` values already in
  `data/reference/dc_businesses.csv`, or blank** if the row is meant to be
  genuinely unresolvable (NO_MATCH) or ambiguous by design (REVIEW). Today
  those IDs are `B#####` (Basic Business License) and `D#####` (DSLBD) rows.
  Never invent a new ID.

  > ⚠️ **Retired IDs:** earlier drafts of this spec used a small invented
  > registry `E001`–`E035`. **Those no longer exist** and must never appear in
  > a test row. If you see `E0xx` anywhere, it's stale. Every ID you use must
  > be copied verbatim from the *current* `dc_businesses.csv` (~18,000 rows).
- `expected_outcome` — one of exactly: `HIGH`, `MEDIUM`, `REVIEW`, `NO_MATCH`.
- `test_category` — free-text label describing what the row is testing
  (e.g. `typo`, `abbreviation`, `franchise_landmark_context`,
  `natural_landmark`, `blank_address`, `garbage_input`).

## Ground truth to build rows from

Every "dirty" row must be a corruption of a **real** row that is *currently*
in `data/reference/dc_businesses.csv`. Don't work from a fixed table pasted
into a prompt — the registry has ~18,000 rows and changes when it's rebuilt,
so **search it live** and copy the exact triple you find:

```
grep -i "compass coffee" data/reference/dc_businesses.csv
```

Copy the exact `entity_id, registered_name, address_line1` from a real hit.

### A few verified anchors to start from
These were confirmed present in the current registry — good, varied seeds.
Search the file yourself to confirm and to find more.

| entity_id | registered_name | address_line1 | good for testing |
|---|---|---|---|
| B02564 | Maketto, LLC. | 1351 H ST NE | distinctive single-location name |
| B08215 | Pupatella Pizza | 301 MASSACHUSETTS AVE NE | distinctive single-location name |
| B13854 | Compass Coffee | 555 13TH ST | one of ~10 Compass locations (franchise) |
| B13453 | Trader Joe's #819 | 5335 WISCONSIN AVE NW | one of several Trader Joe's (franchise) |
| B14719 | Starbucks Coffee Company | 1501 CONNECTICUT AVE NW | franchise, typo-target brand |
| B12940 | Busboys and Poets-14 & V | 1390 V ST NW | chain; note a 2nd Busboys entity shares this address |
| B07378 | Lincoln House Restaurant | 504 506 10TH ST NW | **sub-tenant parent** for "Lincoln's Waffle Shop" |
| B03842 | Riggs Washington DC | 900 F ST NW | **sub-tenant parent** for "Café Riggs" |
| D00187 | Anacostia Medical Supply | 1231 Marion Barry Avenue SE | near-name clash at a shared address |

### Built-in ambiguity to exploit (verify counts by searching)
- **Franchises** repeat a brand across many rows: `grep -ic "compass coffee"`
  → ~10, `trader joe` → several, `starbucks` and `cvs` → many. A franchise
  brand with no distinguishing address is a genuine tie → `REVIEW` (blank id).
- **Sub-tenant gap**: a public-facing business ("Lincoln's Waffle Shop",
  "Café Riggs") licensed under a parent's name is **absent** from the registry
  under its own name → `REVIEW`/`NO_MATCH`. If the entered address carries a
  house number, the pipeline surfaces the parent (see the `B07378`/`B03842`
  anchors) in the `address_registered_businesses` output column as a reviewer
  lead — but it still stays `REVIEW`, because a shared address doesn't prove
  the same entity.
- **Shared address, different tenants**: e.g. `1390 V ST NW` and
  `1231 Marion Barry Ave SE` host several registered businesses — good for
  co-location and near-name-clash tests.

## Rules for the generation prompt

1. Every row's "true" business must exist in the current
   `dc_businesses.csv` (search it live — see "Ground truth" above). Do not
   invent new `entity_id`s, business names, or addresses.
2. `expected_outcome` should reflect what a reasonable reviewer — not the
   current code — would consider correct, so the eval set stays a fixed
   target as the matching logic improves.
3. Rows testing genuine ambiguity (e.g., "the CVS on Connecticut" with no
   further detail) should leave `expected_entity_id` blank and use
   `expected_outcome=REVIEW`, since >1 location plausibly matches.
4. Rows testing true unresolvability (garbage input, blank fields) should
   leave `expected_entity_id` blank and use `expected_outcome=NO_MATCH`.
5. Keep `entered_address` realistic to DC (quadrant suffixes NW/NE/SE/SW),
   consistent with the existing `sample_complaints.csv` style.
6. Save the result to `data/synthetic/eval_dirty_cases_<N>.csv`, following the
   naming already used by `eval_dirty_cases_1.csv` and `eval_dirty_cases_2.csv`
   in this directory.

## How this repo will test against it

Once a file following this spec exists, run (from the project root, with the
venv active):

```
PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_<N>.csv
```

To also generate a full cleaned-output CSV (not just the pass/fail summary):

```
.venv/bin/python -m src.pipeline --input data/synthetic/eval_dirty_cases_<N>.csv --output output/eval_dirty_cases_<N>_cleaned.csv
```

This compares the pipeline's actual `(entity_id, confidence)` output per row
against `(expected_entity_id, expected_outcome)`, and reports pass/fail
counts broken down by `test_category` — see that script for exact matching
rules (e.g., whether `MEDIUM` vs `HIGH` counts as a partial pass).
