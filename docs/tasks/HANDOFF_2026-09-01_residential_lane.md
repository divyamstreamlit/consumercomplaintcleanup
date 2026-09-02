# Handoff — residential property-first lane

**Date:** 2026-09-01  
**Branch / starting HEAD:** `ui-redesign` / `3be750e`  
**State:** implemented and verified, uncommitted

## Working-tree implementation

- `src/residential.py`: separate property-first relationship index keyed by
  MAR, SSL, or unit-insensitive/quadrant-preserving address. Names are ranked
  only after a property is known. Roles and source provenance remain separate;
  shared agents or addresses never infer a control group.
- `scripts/build_residential_reference.py`: deterministic builder from active
  D.C. BBL Housing Residential/Transient records, with an optional unique exact
  corporate-name crosswalk. Its generated gzip is gitignored.
- `app.py` and `src/review.py`: residential routing, one cached index per source
  snapshot, explicit unselected reviewer choices, and role/source fields in
  decision exports. No residential candidate is auto-resolved.
- Tests cover index isolation, builder determinism, routing, reviewer exports,
  app behavior, and six Greystar spelling/legal-name variants.

Do not touch the user's untracked `.claude/launch.json` or `api_smoke.csv`.
No commit was made.

## Measured BBL build

- 268,400 raw rows; 36,999 active housing-license rows
- 1,497 rows without a published party name omitted
- 35,364 relationships; 4,991 unique exact corporate links
- 23,827 indexed properties; 34,155 deduplicated relationships
- deterministic gzip rebuild confirmed byte-identical

## Verification already run

- Baseline: `539 passed`, 51 warnings.
- Finished implementation: `555 passed`, 51 warnings.
- Tier A: `45/45`, `45/45`, `21/21`, `90/90` = `201/201`.
- Exact baseline-vs-shipped comparison: `0/201` rows changed across all 37
  pre-residential pipeline columns.
- Final Greystar test-only addition: `tests/test_residential.py` = `14 passed`.
- Live `AppTest`: Skyland Apartments routed to an unselected
  `SKYLAND PLACE, LLC` housing-licensee record, with storefront choices
  suppressed and no exception.

The final full suite was not repeated after the test-only Greystar cases, per
the user's request to stop without extending usage. Record that caveat rather
than claiming a fresh 561-test run.

## Greystar finding

The synthetic relationship test covers `Greystar`, `Graystar`, `Grey Star`,
`Greystar Property Management`, `Greystar Management Services LP`, and
`GREYSTAR MANAGEMENT SERVICES, L.P.`. At 300 Neal Place NE, all six rank the
source-supplied manager above the distinct property LLC, without merging the
parties or inventing a control group.

Against the real BBL-built source, the same property returns only
`350 Morse CPK Owner, LLC` as `housing_licensee`; the generated source contains
zero `GREYSTAR` or `GRAYSTAR` strings. This is a source-coverage miss, not a
fuzzy-name miss. Do not hard-code Greystar as an alias of the property LLC.

## Best next task

Add a RentRegistry adapter producing additive, dated `housing_provider` and
`property_manager` relationships in the existing schema:

1. obtain and archive an authorized export plus its data dictionary;
2. map property identifiers and role semantics explicitly;
3. measure exact MAR/SSL/address join coverage against BBL properties;
4. keep every legal party and role as a distinct relationship;
5. add Greystar/Theory as a source-backed fixture only if present;
6. repeat the 201-row diff, Tier A, full pytest, and live picker check.

Official starting points:

- https://rentregistry.dc.gov/data-exports/
- https://rentregistry.dc.gov/Privacy/
- https://www.theorydc.com/contact
- https://oag.dc.gov/sites/default/files/2023-11/DC%20OAG%20RealPage%20Complaint%20-%20Filed.pdf

## Commands

```bash
PYTHONPATH=. .venv/bin/python scripts/build_residential_reference.py \
  --input data/raw/DC_Basic_Business_Licenses.csv \
  --corporate data/raw/DC_Corporate_Registration_Registry.csv

PYTHONPATH=. .venv/bin/python -m pytest -q tests/test_residential.py \
  tests/test_build_residential_reference.py tests/test_review.py tests/test_app.py

PYTHONPATH=. .venv/bin/python -m pytest -q
```

Then run the four Tier-A commands in `AGENTS.md`. Do not edit labels, scorers,
or prior scoreboard rows. Commit only if the user authorizes it; stage explicit
paths rather than using `git add -A`.
