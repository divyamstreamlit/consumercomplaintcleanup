# Notes - adversarial_cases_codex_3_address_alternates.csv

This batch targets a specific observed issue: when the entered address has a
human typo, the cleaned output may show two arbitrary alternate businesses
instead of ranking the most plausible intended business/address candidates.

The goal is not just pass/fail. For rows marked `REVIEW` or `MEDIUM`, inspect
the alternate columns and reviewer leads. The intended real registry business
should usually appear near the top when the name is strong and the address is a
small human error.

## What This Batch Tests

- Street-name typos:
  `Massachusets`, `Wisconson`, `Pennsylvnia`, `Captiol`, `Monore`,
  `Marion Berry`.
- OCR substitutions:
  `330I` for `3301`, `65O` for `650`, `8I4` for `814`, `9OO` for `900`,
  `Sth` for `5th`, `2lst` for `21st`.
- Transposed house numbers:
  `301` -> `310`, `1351` -> `1531`, `1545` -> `1455`,
  `1409` -> `1490`.
- Wrong street suffix:
  `Ave` vs `St`, `Street` vs `Avenue`, `Steet` typo.
- Wrong adjacent street:
  `H St` vs `I St`, `F St` vs `E St`, `M St` vs `N St`.
- Cross-street and "between two streets" phrasing:
  `between 13th and 14th`, `near 3rd`, `at 7th`.
- Spelled-out quadrant conflicts:
  `Northeast` where the registry anchor is `NW`, and vice versa.

## Expected Alternate-Ranking Behavior

For `HIGH` rows:

- The target `expected_entity_id` should be the selected entity.
- Alternates are less important, but they should not be random high-scoring
  entities from generic name overlap.

For `MEDIUM` rows:

- The target `expected_entity_id` should be selected when the business name is
  distinctive and the address error is minor or partial.
- If not selected, the target should appear as a top alternate with the correct
  normalized address.

For `REVIEW` rows:

- The script should not make a confident wrong match.
- If the name clearly identifies one business but the address is suspicious, the
  intended business should appear in reviewer leads or alternates.
- If the input is truly generic or shared-address-heavy, alternates should be
  address-relevant, not random businesses with common words.

## Rows To Inspect Closely

- C603, C608, C612, C617, C623, C628, C642, C648, C653, C657, C672, C687:
  transposed house-number rows. The correct entity should either be selected at
  `MEDIUM` or appear as the top alternate.
- C604, C619, C629, C632, C678, C688:
  wrong street suffix rows. These should usually be `REVIEW`; the correct entity
  should still be a strong alternate if the name is distinctive.
- C609, C613, C618, C624, C638, C643, C654, C658, C664, C668:
  wrong adjacent-street rows. These should not become `HIGH`, even when the name
  is exact.
- C610, C620, C625, C634, C639, C644, C650, C655, C659, C665, C669, C674,
  C680, C685, C689:
  cross-street rows. These test whether the script can use intersection clues
  as partial address evidence without overclaiming.
- C675 and C684:
  generic/shared-address rows. Alternates should be address-relevant, but the
  output should stay `REVIEW`.

## Failure Modes To Look For

- Correct business absent from `alt_entity_id_2` / `alt_entity_id_3` even though
  it is the obvious intended match.
- Alternates ranked by generic name overlap only, ignoring address proximity.
- Wrong quadrant still producing `HIGH`.
- Wrong adjacent street still producing `HIGH`.
- Address typo causing the correct business to disappear entirely.
- Generic terms like `Medical Supply`, `Fishwife`, `Cafe`, or `Pizza` pulling in
  unrelated businesses from elsewhere in DC.

## Improvement Idea

For alternate ranking, score candidates in layers:

1. Exact or normalized business-name match.
2. Address number similarity, including OCR and transposition.
3. Street-name similarity.
4. Street suffix compatibility.
5. Quadrant compatibility, with conflicts heavily penalized.
6. Same-block or cross-street proximity when available.
7. Shared-address density penalty.

Then show alternates from the highest combined name/address score, not just the
next two fuzzy name matches.
