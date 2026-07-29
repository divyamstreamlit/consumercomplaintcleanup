# Notes - adversarial_cases_codex.csv

This batch focuses on realistic manual-entry failure modes for DC business names
and addresses. It ignores old eval sets 1 and 2 and uses the current
`data/reference/dc_businesses.csv` registry as the source of truth.

## Anchors Used

- B14260 - GEORGETOWN CUPCAKE LLC - 3301 M ST NW
- B00382 - Georgetown Smoke Shop - 1015 31ST ST NW
- B02759 - Georgetown Seafood, LLC - 1211 POTOMAC ST NW
- B14239 - CAFE GEORGETOWN - 3141 N ST NW
- B08152 - Capital One Cafe - Georgetown - 3150 M ST NW
- B03842 - RIGGS WASHINGTON DC - 900 F ST NW
- B02698 - RIGGS WINE & LIQUOR - 5581 SOUTH DAKOTA AVE NE
- B07378 - LINCOLN HOUSE RESTAURANT - 504 506 10TH ST NW
- D00713 / B00188 - Dupont Circle Pharmacy registrations at 1504/1506 21st St NW
- B12927 / B04432 - CVS/District of Columbia CVS Pharmacy at 6 7 Dupont Cir NW
- B09761 - DUPONT PIZZA - 2004 P ST NW
- B07944 - SHAW'S TAVERN - 512 520 FLORIDA AVE NW
- B00707 - SHAW MAIN STREETS INC. - 875 N ST NW STE 201
- B04736 - THE DISTRICT FISHWIFE - 1309 5TH ST NE
- B00037 / B03710 - Bammy's two known locations
- B02957 - Little Hiraya - 1309 5TH ST NE
- B02642 / B11823 - Trader Joe's locations
- B13421 / B13854 - Compass Coffee locations
- D00187 - Anacostia Medical Supply - 1231 Marion Barry Avenue SE, Suite 102
- B14566 - Emergency Medical Supplies and Training - 1231 Marion Barry AVE SE
- B08215 - PUPATELLA PIZZA - 301 MASSACHUSETTS AVE NE
- B02564 - MAKETTO, LLC. - 1351 H ST NE

## Rows To Double-Check

- C413 and C414 are marked REVIEW because the same apparent business has multiple
  registry records at the same or near-same address. A reviewer may want a local
  rule for choosing between license types instead of leaving these ambiguous.
- C431 is marked MEDIUM because "Trader Joe's" plus "14th Street NW" points to
  B11823, but lacks the house number. If reviewers consider the street enough for
  that franchise, this could be HIGH.
- C433 is marked MEDIUM because "Compass Coffee" plus "F Street NW" appears to
  identify B13421 without the house number. If address confirmation requires a
  street number, MEDIUM is the safer label.
- C435 is marked MEDIUM because B13854's registry address omits a quadrant and
  the entered address also omits a quadrant. If the system should require explicit
  DC quadrant confirmation, this may deserve REVIEW instead.
- C437 is marked HIGH because "Anacostia Medical Supplies" is a small pluralization
  variant of D00187 "Anacostia Medical Supply" at the same address. The shared
  building makes this worth watching, but under registry-name matching it should
  resolve to D00187.
- C442 is marked MEDIUM because the address is exact but the name has an OCR-style
  symbol substitution. If normalization treats "@" as "a", this could reasonably
  be HIGH.
- C443 is marked REVIEW because the input gives only a generic business description
  plus an address. Even if the address has a single obvious anchor here, a consumer
  or attorney did not provide a real business name.
- C445-C448 are NO_MATCH rows for common intake placeholders: unknown, N/A,
  online-only seller with no DC registry signal, and "see attached" with no
  actual business name in the structured field.

## Suspected Failure Modes

- Neighborhood words can overpower business identity: C403, C405, C418.
- DC quadrant swaps can create plausible but wrong confident matches: C402, C416,
  C420, C429, C434.
- Shared addresses can hide tenant identity: C413, C414, C423, C439.
- Public-facing names can differ from registered or parent names: C408, C411.
- OCR/copy-paste noise can preserve enough signal to match, but should not produce
  a wrong entity: C440, C442.
- Placeholder intake values should not become confident matches: C445-C448.
