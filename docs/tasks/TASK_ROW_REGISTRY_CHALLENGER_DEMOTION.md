# Row-to-registry challenger demotion and exact-token retrieval

**Date:** 2026-08-27  
**Scope:** row-to-registry `entity_id` assignments only  
**Decision:** demotion-only; automatic redirection remains unimplemented

## Goal and reviewed design

Prevent a resolved row from naming a poorly supported registry entity when a
different entity has materially stronger identity and address evidence, without
adding another full-registry scan.

The shipped gate requires both sides of the comparison:

1. **Evidence against the selected entity:** its distinctive-name overlap is
   typo-only, its house number mismatches, and its base street does not match.
2. **Evidence for a competitor:** exact distinctive-name overlap, matching
   house number, and matching base street/name type.

A competitor may still carry a directional conflict. That is evidence that the
current assignment is unsafe, but not enough to identify the correct location.
The pipeline therefore clears `entity_id`, sets `confidence=REVIEW`, retains the
rejected selected entity in `suggested_entity_id`, and records
`stronger_exact_challenger`. It never redirects to the competitor.

This is a categorical gate, not a blended score. The broader reviewed variant
allowed either selected house-number mismatch or selected base-street mismatch;
it reached no additional governed row and was rejected as needless surface.

## Candidate retrieval

`build_exact_token_entity_index` inverts the existing once-per-run
`registry_tokens` mapping with the same narrow possessive fold used by
`_distinctive_overlap`. Retrieval skips generic-only input tokens and then
re-runs the existing exact-overlap predicate before admitting a candidate.

The same index is shared by:

- the automatic assignment-safety gate; and
- display-only reviewer suggestions.

The reviewer path now retrieves a small exact-token candidate set instead of
walking all 18,048 registry token sets for every REVIEW row. Its total sort key
still determines output order, so set iteration does not affect results.

Measured on the real registry, the implemented index has 14,047 keys and
53,033 postings, builds in a median **13.877 ms** over 20 trials
(13.733-22.336 ms), and occupies approximately **2.9 MB** deep size.

## Population and regression probes

Pre-implementation, the strict and broader gates were evaluated over all four
Tier A suites and all 1,605 frozen Tier B rows using the real resolver output.

- Tier A: strict and broad each flagged only `C122`.
- Tier B: neither form flagged any row.
- The accepted strict rule therefore had one known governed gain and zero
  observed governed costs; no broader population-gain claim is made.

An explicit shipped-vs-gate-ablated Tier A diff confirms exactly one decision
movement:

- `C122`: `B251170df4f17` / `MEDIUM` -> blank / `REVIEW`;
  `suggested_entity_id=B251170df4f17` and
  `resolution_notes=stronger_exact_challenger`.

The competitor appears as reviewer suggestion 1:
`B304c8dad0426`, `TRADER JOE'S EAST INC.`. It is not assigned because its
registered `NW` conflicts with the entered `NE`.

The full 1,605-row clustered Tier B result is exactly equal to the pre-change
34-column DataFrame under `pandas.testing.assert_frame_equal(check_exact=True)`,
including every `sugg_*`, `alt_*`, decision, note, and cluster field. Frozen
Tier B scores remain:

- wrong-merge: **0.47%**
- missed-merge: **0.98%**
- count-exact: **98.03%**
- max overcount: **9**
- location accuracy: **90.72%** of 1,594 judged rows
- unknown bucket: **6.54%**
- brand-only attach: **100.00%** of 98

## Runtime

Paired full clustered runs on the same checkout and inputs measured:

- pre-change: **71.915 s**
- shipped: **62.714 s**
- change: **-9.201 s (-12.8%)**

A second instrumented shipped run measured **61.6 s**. In that run,
`suggest_for_row` consumed about **0.1 s total across 327 calls** and the exact
index build consumed **14.8 ms**. The implementation therefore improves runtime
rather than spending the owner's allowed 45-second test-suite increase.

## Tests and boundaries

Additive tests cover:

- a generalized paired-evidence challenger with a still-conflicting quadrant;
- refusal when the competitor's house number does not support it;
- refusal when the selected entity already has exact-name evidence;
- exact reviewer-suggestion parity through the precomputed index;
- a no-full-token-scan guard; and
- once-per-clustered-run construction and precomputed-index threading.

The C122 known-defect test was inverted with a replacement docstring, as its
governance decision required. No test was deleted. No label, scorer, or metric
definition changed. Automatic challenger redirection remains a separate task
requiring its own positive population probe.
