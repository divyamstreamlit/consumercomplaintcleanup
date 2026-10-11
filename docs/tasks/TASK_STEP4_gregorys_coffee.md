# Step 4: Gregory's Coffee inconsistency (diagnosis)

Status: diagnosed, not fixed. No `src/` change. Tags: MEASURED, INHERITED, INFERRED.
The owner's exact demo inputs were not available; the cases below are a sweep.

## Result

The lane is deterministic: repeated identical calls return identical output
(MEASURED, below). The "plausible, then both-mismatched" pattern reproduces
as a difference between inputs, not between repeats.

- MEASURED: `"Gregory's Coffee"` (ASCII apostrophe or U+2019) with an address
  on file for one of the four rows returns MEDIUM at that row; for example
  `1900 L St NW` gives BL930518000049.
- MEASURED: the same name with any address not on file (`2000 Pennsylvania
  Ave NW`, `1234 Main St`, `1500 K St NW`) returns REVIEW with suggestions
  `Tim Gregory Consulting`, `STEWART P GREGORY`, `GREGORY GILLIAM`. Name and
  address both mismatch, which is the demo symptom.
- MEASURED: the identical entry without the apostrophe (`Gregorys Coffee`)
  at the same unmatched addresses returns REVIEW with three `GREGORYS COFFEE`
  suggestions at real chain locations. Only the apostrophe differs.

## Mechanism

MEASURED by ablation: `normalize_name` (src/clean_names.py:152) keeps the
apostrophe, so `GREGORY'S` never equals the registry token `GREGORYS`. Making
`normalize_name` drop apostrophes, rebound in all nine importing modules
(`inspect.getsource` confirmed live in `src.pipeline`), changes the
`"Gregory's Coffee"` / `1234 Main St` suggestions from the three
Gregory-person rows to three `GREGORYS COFFEE` rows. A matching address
rescues the entry because the address path finds the row, so the lane
looks consistent only when the address is on file.

NOT established: which downstream step (token index, candidate pool, or
fuzzy ranking) turns the lost token into person-name candidates. The ablation
shows the apostrophe is a lever; it does not show it is the only one, and I
did not ablate each step. INFERRED: the same loss affects the active lane,
since both call `process_complaints`; not run here.

## Hypotheses from the brief

1. Reviewer alias re-points the name: not supported. MEASURED by grep:
   `src/pipeline.py` imports only `expand_business_alias` (static, src/aliases.py)
   and `app.py` has no alias use on this path. Not tested through a live
   Streamlit session.
2. Active-registry defaults applied to the expired table: not the cause of
   this symptom. The ablation above reproduces the fix without touching
   mapping or merge decisions. INFERRED that nothing else applies; the
   approved mapping is loaded by `build_reference_indexes` against the expired
   table (6 of 50 entries skipped as absent), which is a separate, harmless-looking
   defect worth a later look.
3. Chain disambiguation with partial address: partial addresses (`Connecticut
   Ave`, `L St NW`, `20th St NW`) all picked the right row, MEDIUM. MEASURED.
4. Cache or session state: the shared prepared index is not mutated by
   searches (MEASURED: DataFrame CSV hash and repr hash of every index
   unchanged across 15 calls). Cached vs fresh-build output: see below.
   Commit 61e2c18 postdates the demo's symptom class and is not the lever.
   The Streamlit `st.cache_resource` DataFrame was not exercised in a live app.

## Repeat and cache evidence

- Three rounds of five queries through the cache: one distinct output per query
  (MEASURED, `distinct outputs: 1` for all five).
- Cached vs fresh DataFrame build: 0 differences over 10 shuffled cached calls against a fresh-DataFrame baseline (MEASURED, 5 inputs); fresh builds repeat identically. The cache is not the cause.

## Reproduce

`PYTHONPATH=. .venv/bin/python -W ignore scripts/diag_gregorys_coffee.py`

## Owed and out of scope

- Fix (class, not row): fold apostrophes in `normalize_name` or the token
  index on both sides. Needs a Tier A/B eval row; not done here. a crude grep finds hundreds of registry names with an apostrophe (INFERRED breadth, not joined to outcomes).
- Regression test: not written; it belongs with the fix. It should assert
  `"Gregory's Coffee"` and `"Gregorys Coffee"` give the same suggestion names
  at an unmatched address, and must fail on the current code.
- Ask the owner for the demo inputs to confirm this is the demo's path.
