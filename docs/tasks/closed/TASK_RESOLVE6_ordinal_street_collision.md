# TASK RESOLVE-6 — ordinal-street collision in the street matcher

**Status: CLOSED 2026-08-24 — negative result. No `src/` change.**

Investigated during RESOLVE-5 cleanup: `fuzz.ratio("25TH", "5TH") == 85.7`,
one point over `_STREET_NAME_MATCH_THRESHOLD = 85` at
`src/disambiguate.py:579`, so `address_consistency_check` treats
`1101 25TH ST NE` and `1309 5TH ST NE` as the same street. Visible on Tier A
row C122 of `data/synthetic/eval_dirty_cases_2.csv`
(`"Trader Joe's 25th NE" @ "1101 25th St NE"` resolving to
`B251170df4f17 EAJ 1309 5TH STREET LLC. @ 1309 5TH ST NE`, label MEDIUM).
That row is frozen twice over — the Tier A label and
`tests/test_pipeline.py::test_legitimate_fuzzy_matches_unaffected_by_unaccounted_token_guard`
— and this task does not reopen it.

## What was measured

**1. The collision class, from the registry vocabulary.** Built the set of
distinct ordinal street names actually used in
`data/reference/dc_businesses.csv` (`address_line1`, parsed with `usaddress`,
canonicalized the same way the pipeline does) and ran `rapidfuzz.fuzz.ratio`
over every pair.

- **62 distinct ordinal street names**, **56 with at least one collider**,
  **56 colliding pairs** at `ratio >= 85`.
- Every colliding pair lands at exactly **85.7** — one point over the
  threshold. This is a structural property of `fuzz.ratio` on 3-4 character
  tokens, not a coincidence specific to 25TH/5TH: dropping or inserting a
  leading digit barely moves the ratio, so every single-digit ordinal
  (`1ST`–`9TH`) collides with its "teen" counterpart and with every two-digit
  ordinal ending in that digit (`5TH`↔`25TH`/`35TH`/`45TH`/`50TH`/`55TH`/
  `56TH`/`57TH`/`58TH`, etc.).
- Exposure is not confined to obscure streets: `14TH` (480 registry rows),
  `18TH` (265), `7TH` (247), `8TH` (189), `3RD` (179), `1ST` (175), `5TH`
  (174), `9TH` (166) each collide with something.

**2. A candidate fix, and its safety against the OCR-repair path.** Candidate:
when both `entered_street` and `ref_street` are well-formed ordinals
(`_CANONICAL_ORDINAL_RE`, `src/clean_addresses.py:288`) and unequal, skip the
fuzzy ratio and return `street_name_mismatch` directly — an ordinal is an
exact-token thing, not a fuzzy one. Verified this is disjoint from the
deliberate OCR-ordinal-repair block at `src/disambiguate.py:632-644`
(`"2lst"`→`"21ST"`, `"Sth"`→`"5TH"`): that repair only fires when
`entered_street not in suffix_index`, and every well-formed ordinal the
registry uses is in `suffix_index` by construction, so the two code paths
never overlap. The insertion point (`src/disambiguate.py:649-650`, after the
repair block, before the `fuzz.ratio` fallbacks) is correct and the repairs
keep working under the candidate fix.

**3. Tier A impact.** Ran all five Tier A sets and flagged every row that
resolves across two *different* well-formed ordinals — the exact population
the candidate rule converts to `street_name_mismatch`:

| set | rows affected |
|---|---:|
| eval_dirty_cases_1 | 0 |
| **eval_dirty_cases_2** | **1 — C122** |
| eval_dirty_cases_3 | 0 |
| adversarial_cases_codex_3_address_alternates | 0 |
| adversarial_cases_codex_4_address_alternates_50 | 0 |

Only C122 moves, and it is already double-frozen. Per this task's own stop
condition ("if a fix moves any Tier A row, stop and report"), that alone is
enough to halt — but the more important result is a level below Tier A:

**4. Exposure probe: does the collision cause wrong resolutions, or absorb
typos?** `scripts/diagnose_ordinal_collision.py` (read-only, no eval surface
touched) drew 300 registry rows from the **3,692 registry rows sitting on a
colliding ordinal street** (seed 20260823), swapped each row's ordinal for one
of its colliders, and fed the **exact registered name** back in:

| outcome | rows | |
|---|---:|---|
| returned the **same (correct)** entity anyway | 295 | 98.3% |
| held at REVIEW / no id | 5 | 1.7% |
| asserted a **different** entity | **0** | **0.0%** |

Zero wrong-entity assertions in 300 trials. The defect the fix targets did not
occur once in this population. What the fuzzy ordinal match is actually doing
is letting a row survive a wrong or damaged ordinal when the name and house
number corroborate the match — and `street_name_mismatch` nulls the
`entity_id`, so the candidate fix would convert those 295 correct resolutions
into REVIEW.

*Caveat that cuts against this result:* the probe feeds the exact registered
name, so 295/300 is an upper bound on the helpful behavior — real complaint
names are messier and would corroborate less strongly. The direction (net
harm, not net help) is not in doubt; the magnitude might be smaller in
practice.

## Why neither eval tier would have caught this

- **Tier A** contains exactly one row on an ordinal collision (C122). It
  cannot measure a 3,692-row population, and a return to 251/251 after
  authorizing C122 would report nothing about the actual blast radius.
- **Tier B** is ~93% `registry_derived` — the entered address *is* the
  registry address, so no street collision ever fires. Zero occurrences there
  is zero *observed*, not zero *exposure*, the same blind spot recorded for
  RESOLVE-5's quadrant-flip defect.

A flat or near-flat score on a change like this is not a safety signal by
itself; it has to be paired with a measurement of how often the changed
condition is actually reachable in the data the eval doesn't sample.

## Decision

**Do not apply the fix.** The reasoning behind it was sound and the citations
check out — the vocabulary scan, the OCR-repair disjointness argument, and the
insertion point are all correct — but the measured behavior of the code being
removed is net positive (helps ~98% of the time it fires, hurts 0% of the
time, on this population). Fixing the mechanism would remove more correct
resolutions than it prevents wrong ones.

**Kept for the record, unresolved:** `_STREET_NAME_MATCH_THRESHOLD = 85` sits
directly on a cliff. All 56 ordinal-collision pairs score exactly 85.7 —
one point over the line. Moving that constant by a single point in either
direction flips this entire collision class at once, across 3,692 registry
rows, and neither Tier A (1 exposed row) nor Tier B (0 exposed rows, wrong
population) would show the flip happening. Any future change to that
threshold — for any reason, not just this one — needs the same population
probe (`scripts/diagnose_ordinal_collision.py`) run before and after, not just
the standard Tier A/B pass.

No `src/` change. Tier A unmoved at **251/251** (45, 45, 21, 90, 50); pytest
unmoved at **456 passed**. `scripts/diagnose_ordinal_collision.py` is the
reusable probe going forward, in the same family as
`scripts/diagnose_quadrant_flip.py`.

See also `docs/tasks/closed/TASK_RESOLVE6_ordinal_collision_MEASUREMENT.md` — an
independent verification of this same finding, produced while this brief was
in progress, reaching the same numbers by the same method.
