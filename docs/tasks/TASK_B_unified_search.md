# Task B: one search across storefronts and housing (opt-in trial)

## Why

The office files complaints under the names people use, not the names the
registries hold. A reviewer who types "XY Realty" means the company that runs
Delta Pearl Apartments, but the tool cannot connect the two today:

- Aliases (`src/aliases.py`, `src/reviewer_aliases.py`) expand a name only at
  its start, and only into the storefront registry.
- Housing lives in a separate index (`src/residential.py`,
  `src/residential_sources.py`), reached only when `is_residential_complaint`
  routes the row there.

A misrouted complaint therefore never sees the right candidate. The owner
wants the MAR address ID and SSL parcel to be the durable identity, and one
search that looks at both lanes.

## What to build

An **opt-in unified search mode**, off by default. With the switch off, every
output must be byte-identical to today. With it on:

1. **One candidate list.** Query the storefront registry and the housing index
   for every row and merge the results into one ranked list. Routing
   (`is_residential_complaint`) becomes a ranking hint, not a gate.
2. **Shared location key.** `data/reference/dc_business_locations.csv` gives
   each storefront business its MAR ID and SSL. The housing index is already
   keyed on MAR ID, then SSL. Use these to show that a storefront candidate and
   a housing candidate sit at the same building. Use them to explain the
   connection, never to merge records.
3. **Office name list.** One table maps an office nickname to a target, which
   is a business `entity_id`, a housing property, or a party. A match
   anywhere in the entered name counts, not only at its start. Pick a file
   format and location and say why. Seed it with the "XY Realty" →
   "Delta Pearl Apartments" style case as a fixture, not as real data.
4. **Confidence cap.** A candidate reached only through an office nickname is
   capped at **MEDIUM**. The owner has not ruled on HIGH, so MEDIUM is the
   default.

Name the switch clearly in `src/config.py` or wherever the pipeline's options
live. Add a way to run the evals with it on.

## Rules that still hold

- **D7.** Owners, managers and agents are dated relationships to a property.
  Never merge them by shared address, agent or similar name. Unified search
  only lists candidates side by side.
- **D9, D10, D11.** Unreviewed MEDIUM rows export as `pending`. A row with no
  house number never earns HIGH. The AI model only suggests.
- Every existing veto still applies to every candidate, whichever lane it
  came from: quadrant conflict, street mismatch, house-number mismatch, name
  evidence.
- **Comparing scores across lanes is the main hazard.** On 2026-07-28, mixing
  the housing rows into the storefront pool regressed Tier A and was reverted.
  rapidfuzz `WRatio` gives 90 to any containment, even one letter
  (`fuzz.WRatio("MAKETTO", "A") == 90`). Two lanes' fuzzy scores therefore do
  not compare. Rank with a rule you can defend, such as a per-lane best,
  routing as tiebreak, or address agreement first, and measure it.
- **Leave the protected paths alone.** See `AGENTS.md`: `data/eval/**`,
  `data/synthetic/*.csv`, and the three scorers. Do not lower any number in
  `eval/targets.json`. If the work seems to need a protected edit, stop and
  report it.
- Tag any claim about why a row moved as MEASURED, INHERITED or INFERRED, and
  run the `verify-diagnosis` skill before you build on one.

## Measure

Report each number twice, with the switch off and with it on:

- pytest: green, at or above `pytest_floor`. Raise the floor by your new tests.
- Tier A: per suite, plus every complaint that changed decision. With the
  switch off, this must be 200/200 with no row moved.
- Tier B: wrong-merge and missed-merge reported separately.
- The housing cases (`data/synthetic/tenant_cases_v1.csv`) and the
  path-agreement scorer (`scripts/eval_path_agreement.py`), if they run.
- For each mode, the number of rows whose top candidate changed lanes.

Append one scoreboard row with `scripts/eval_row.py` (switch off). Put the
switch-on numbers in its note or in your report.

## Done

Work on a branch, committed there, not merged to main. The owner decides on
merging, and on rewording D7, after seeing the numbers. Report:

- what you built, file by file;
- both sets of numbers;
- every row that moved under the switch, with the reason, tagged;
- any second defect you found, written down and not fixed;
- open questions for the owner.
