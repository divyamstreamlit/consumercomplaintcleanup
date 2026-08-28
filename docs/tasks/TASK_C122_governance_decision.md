# C122 governance decision — blank entity / REVIEW

**Decision date:** 2026-08-27
**Decision owner:** Divyam Sharma, repository author and label owner
**Decision:** `C122` does not assert a registry entity. Its governed target is
blank `expected_entity_id` and `expected_outcome=REVIEW`.
**Status authority:** `EVAL.md` Block 6 and scoreboard row 40.

## Authorization and exact edit

The owner instructed: “relabel c122 to blank/REVIEW and start the required
evaluation block.” The one protected CSV line changes as follows:

| field | before | after |
|---|---|---|
| `expected_entity_id` | `B251170df4f17` | blank |
| `expected_outcome` | `MEDIUM` | `REVIEW` |
| `test_category` | `quadrant_swap_ambiguous` | unchanged |

No other label, scorer, or metric definition changes. Rule 5 therefore opens a
new scoreboard block instead of rewriting any result above it.

## Why the old label was wrong

The complaint says:

- entered name: `Trader Joe's 25th NE`
- entered address: `1101 25th St NE`

The old label asserted:

- `B251170df4f17`
- `EAJ 1309 5TH STREET LLC.`
- `1309 5TH ST NE`

That is a different business name, house number, and street. The current
pipeline reaches it because `fuzz.ratio("25TH", "5TH")` is 85.7, just above
`_STREET_NAME_MATCH_THRESHOLD = 85`.

The registry also contains `B304c8dad0426`, `TRADER JOE'S EAST INC.`, at
`1101 25TH ST NW`: the entered name, number, and street agree while the
quadrant conflicts. The evidence therefore supports genuine ambiguity and
manual review. It does not support automatically assigning the unrelated 5th
Street entity.

This agrees with the row's existing category, `quadrant_swap_ambiguous`, and
with the evaluation specification's contract that genuine ambiguity uses a
blank entity and REVIEW.

## What the correction means

This is a target correction, not a code improvement. On identical code:

- the old label passes;
- the corrected label fails because the pipeline still emits
  `B251170df4f17` / `MEDIUM`.

The new block therefore begins at Tier A **200/201**, with C122 as the single
failure. That red result is intentional and honest. It must not be normalized
away by lowering the gate or restoring the old label.

The prior broad RESOLVE-5 and RESOLVE-6 proposals remain rejected: each had a
measured population-level cost beyond C122. A future implementation must use a
narrow discriminator, start from this new block, and report every moved row.

## Unit-test treatment

The old parameter described C122 as a “legitimate fuzzy match,” contradicting
this decision. It is moved, without changing its assertions, into a diagnostic
test that explicitly pins the current known defect. When a separately governed
resolver fix lands, that test must be inverted and the change stated in its
docstring; it must not simply be deleted.

## Resolution — 2026-08-27

The known defect is earned by the general paired-evidence challenger gate
documented in `TASK_ROW_REGISTRY_CHALLENGER_DEMOTION.md`. The selected entity
has typo-only name evidence plus mismatching house number and base street; the
Trader Joe's competitor has exact distinctive-name overlap plus matching house
number and base street, but a quadrant conflict. The pipeline now demotes to
blank/REVIEW without redirecting, and the diagnostic test is inverted with its
reason preserved. The governed Tier A result returns to 201/201.
