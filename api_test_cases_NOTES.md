# Notes - api_test_cases.csv

This 45-row set is built specifically to exercise the Foursquare Places API
fallback in `src/api_resolve.py` and `enhance_with_api` in `src/pipeline.py`.

The key mechanic is that the API is only useful for rows the deterministic
matcher leaves at `REVIEW` or `NO_MATCH`. Rows that deterministically resolve
to `HIGH` or `MEDIUM` will never call Foursquare.

## Row Split

- C801-C818: API should resolve. These use real registry addresses but entered
  names that are acronyms, abbreviations, nicknames, or public/trade-name style
  variants. Expected outcome is `MEDIUM` because Foursquare resolutions are
  hard-capped at `MEDIUM`.
- C819-C845: Guardrail should hold. These use exact registered names from the
  registry but wrong plausible addresses. Foursquare may find the real place,
  but the entered address conflicts with the registry, so the final outcome
  should stay `REVIEW` with a blank `expected_entity_id`.

## Validation Already Done

- Exactly 45 data rows, complaint IDs C801-C845.
- Header matches the requested schema.
- All `(entered_business_name, entered_address)` pairs are distinct.
- All Bucket A `expected_entity_id` values exist in `dc_businesses.csv`.
- All Bucket B `entered_business_name` values exactly appear as registered names
  in `dc_businesses.csv`.
- All `REVIEW` rows have blank `expected_entity_id`.

## What To Inspect

For C801-C818:

- Confirm the deterministic pass leaves the row at `REVIEW` or `NO_MATCH`.
- Confirm a live Foursquare call is made for the distinct name/address pair.
- Confirm the Foursquare result is linked back to the intended registry
  `entity_id`.
- Confirm the final confidence is `MEDIUM`, not `HIGH`.

For C819-C845:

- Confirm the deterministic pass does not confidently resolve despite the exact
  name, because the entered address has a quadrant/suffix conflict.
- Confirm Foursquare may surface the real business, but the address guardrail
  blocks the match.
- Confirm final outcome remains `REVIEW` and `entity_id` remains blank.

## Highest-Signal Rows

- C801-C806: nickname/acronym chain variants such as `CYM`, `TJ's`, and
  `Mickey D's`. These are likely to reveal whether public alias handling is
  actually coming from Foursquare rather than fuzzy registry matching.
- C812-C813: `BP` for Busboys and Poets. This is intentionally terse and should
  usually require API enrichment to be useful.
- C814-C815: public/trade names around Founding Farmers/Farmers Fishers Bakers.
  These test whether the API can bridge a public-facing name to a registry
  entry with a more formal or combined name.
- C819-C845: wrong quadrant and wrong suffix rows. Any `HIGH` or `MEDIUM`
  outcome here is a guardrail failure, even when the name is exact and
  Foursquare finds a recognizable place.

## Failure Modes To Flag

- Bucket A resolves before the API step. That means the row is not testing
  Foursquare and should be made harder.
- Bucket A calls Foursquare but does not return the intended `entity_id`.
- Bucket A returns `HIGH`; API-based resolutions should stay capped at `MEDIUM`.
- Bucket B returns any nonblank `entity_id`.
- Bucket B returns `HIGH` or `MEDIUM` despite a wrong quadrant, wrong adjacent
  street, or wrong street suffix.
- Foursquare results override the local registry address guardrail.

## Verification status (updated 2026-07-25)

The original "not yet verified against the live pipeline" caveat is **resolved**.
This set has since been run end-to-end:

- **Live Foursquare run** (HANDOFF.md, Session 2 Addendum C): 34 live calls, all
  27 Bucket B guardrail rows correctly stayed leads, 0 false positives. It caught
  a real bug (C801 resolving against the junk registry address "0 NW").
- **After the alias table** (Addendum D): 15/18 Bucket A rows now resolve
  *deterministically* at HIGH to the correct entity — including the right branch
  (BP Takoma→B07389, BP Anacostia→B12018) — so they no longer need an API call.
  Live calls dropped 34→26. Note this means Bucket A largely no longer tests
  Foursquare, which is the "row is not testing the API" failure mode listed above.
- **Embedding pass** (`docs/NET2_TASKA_RESULTS_2026-07-25.md`): used as a
  candidate-recall probe. Recall of the expected entity was 8/18 @ K=1 and
  18/18 @ K=20, which set `EMBEDDING_TOP_K`.

The canonical copy of this CSV lives at `data/synthetic/api_test_cases.csv`.
