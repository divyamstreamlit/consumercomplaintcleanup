# Recommendations - Entity Matching Failure Modes

This file summarizes recommendations from reviewing
`adversarial_cases_codex.csv` against the cleaned output. The focus is manual
consumer/attorney entry of DC business names and addresses, using
`data/reference/dc_businesses.csv` as the registry source of truth.

## Stage 1 - Input Preflight

Add lightweight checks before fuzzy matching.

- Detect placeholder values and short-circuit them to `NO_MATCH` or `REVIEW`:
  `N/A`, `unknown business`, `not sure`, `see complaint narrative attached`,
  `online seller only`, empty names, and similar intake boilerplate.
- Detect address-only or category-only descriptions:
  `the restaurant at...`, `pharmacy`, `bar`, `medical supplies`, `fish place`.
  These should not become confident matches without a strong business-name token.
- Normalize obvious copy/paste noise:
  HTML tags, casing, punctuation, legal suffixes, periods in directionals
  (`N.E.` -> `NE`), apostrophes, and common OCR substitutions.
  > **Editor's note (2026-07-23):** Apostrophe stripping was attempted in
  > `normalize_name` and reverted — it caused "JOE'S"→"JOE" to fuzzy-match
  > "JOSE", contaminating Trader Joe's matching. A narrower fix scoped to
  > `disambiguate.py`'s `_significant_tokens` is the recommended path forward.
  > See HANDOFF.md § "Known open gap" for full details.

Rows this would help: C443, C445-C448, C441, C442.

## Stage 2 - Address Guardrails

Make address evidence safer before using it to raise confidence.

- Treat explicit quadrant conflict as a hard blocker for `HIGH`.
  If entered address says `NW` and the candidate is `NE`, force `REVIEW`
  unless there is an exact known exception.
- If a registry address omits a quadrant but the user omits it too, cap
  confidence at `MEDIUM` unless the business is unique and the address is
  otherwise exact.
- Require stronger name evidence at high-density/shared addresses.
  Addresses like `1231 Marion Barry Ave SE`, `1309 5th St NE`, and `1390 V St NW`
  host multiple entities, so generic names should force `REVIEW`.
- Treat street-only addresses for franchises cautiously. Brand + street may be
  enough for `MEDIUM` only when there is one plausible location on that street.

Rows this would help: C429, C430, C431, C435, C439.

## Stage 3 - Name Specificity Scoring

Add a specificity check to separate real business names from generic category
phrases.

- Downweight neighborhood words used alone: `Georgetown`, `Dupont`, `Shaw`,
  `Union Market`.
- Downweight category nouns used alone: `restaurant`, `bar`, `pharmacy`,
  `medical supplies`, `coffee`, `pizza`, `shop`.
- Require at least one distinctive token for `HIGH`, especially at shared
  addresses.
- Allow small edits on distinctive names:
  `PUPATELLA P1ZZA`, `M@ketto`, pluralization like `Supply` -> `Supplies`.

Rows this would help: C403, C418, C423, C437, C439, C440, C442.

## Stage 4 - Duplicate Registry Policy

Define how to handle multiple registry records that appear to describe the same
public business.

- Same/similar name + same/similar address can be treated as a duplicate cluster.
- Decide a deterministic preference rule, for example:
  prefer public health food/pharma records for consumer-facing establishments,
  prefer exact registered-name match, or prefer BBL over DSLBD when both exist.
- If no policy exists, return `REVIEW` rather than selecting an arbitrary record.
- Preserve alternates in output so a reviewer can see the cluster.

Rows this would help: C413, C414.

## Stage 5 - Public-Facing Alias Layer

Some businesses are known to consumers by names that differ from registry names.
This is only partly solvable from the registry.

- Maintain a local alias table for known cases found during review:
  `Cafe Riggs` -> possible lead `Riggs Washington DC`;
  `Lincoln's Waffle Shop` -> possible lead `Lincoln House Restaurant`.
- Do not make these automatic `HIGH` matches unless the alias relationship is
  verified.
- Surface parent/co-located businesses as reviewer leads when the address is
  strong, but keep outcome `REVIEW` if the entered public name is absent from the
  registry.

Rows this would help: C408, C411.

## Stage 6 - External Places API

Use Google Places, Foursquare Places, or a similar place database when registry
data is not enough.

Best use cases:

- Confirm public-facing names not present in `dc_businesses.csv`.
- Identify subtenants inside hotels, food halls, markets, and shared buildings.
- Check whether a consumer-facing business exists at the entered address.
- Gather common aliases, DBA-style names, and venue names.

Suggested rule:

- External API can provide evidence and reviewer leads, but should not mint
  registry IDs. Final `expected_entity_id` must still be a real `B#####` or
  `D#####` from `dc_businesses.csv`, or blank for `REVIEW`/`NO_MATCH`.

Rows this would help: C408, C411, C423, C443, and future public-name/subtenant
cases.

## Stage 7 - Optional LLM Review Layer

Use an LLM as a reasoning layer, not as the source of truth.

Good LLM tasks:

- Classify input type:
  specific business, generic category, placeholder, address-only, public-facing
  alias, possible franchise, possible subtenant.
- Explain why a result should be `REVIEW` instead of a confident match.
- Compare candidate names semantically when script scores are close.
- Produce reviewer notes for ambiguous cases.

Guardrails:

- Never let the LLM invent an entity ID.
- Require every proposed ID to be checked against `dc_businesses.csv`.
- Do not let the LLM override hard script blockers like explicit quadrant
  conflict or placeholder input.

Rows this would help: C413, C414, C431, C437, C439, C443, C447.

## Priority Order

1. Add preflight placeholder/category detection.
2. Add hard quadrant-conflict blocking.
3. Add shared-address confidence caps.
4. Add name-specificity scoring.
5. Add duplicate-registry clustering policy.
6. Add a small verified alias table for known public-name/subtenant cases.
7. Add external places API lookup for unresolved public-facing names.
8. Add optional LLM review for explanation and ambiguous-case triage.

The highest-risk remaining failures are confident matches for generic or
placeholder inputs: C439, C443, and C447. Those should be addressed before tuning
minor HIGH-vs-MEDIUM confidence boundaries.
