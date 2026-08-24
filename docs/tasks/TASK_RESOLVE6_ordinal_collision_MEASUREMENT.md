# RESOLVE-6 measurement note — read before applying the ordinal-street fix

**Not the task brief.** This is an independent measurement taken 2026-08-24
while reviewing the proposed fix, recorded because it changes the answer.
The investigating session owns `TASK_RESOLVE6_ordinal_street_collision.md`.

---

## What the proposal gets right

Verified independently:

- `_CANONICAL_ORDINAL_RE` is at `src/clean_addresses.py:288`
  (`^\d+(ST|ND|RD|TH)$`), reusable as claimed.
- The insertion point at `src/disambiguate.py:649-650` is correct — after the
  OCR-repair block, before the `fuzz.ratio` fallbacks.
- **The OCR-repair safety argument is correct.** The repair fires only when
  `entered_street not in suffix_index`, and every well-formed ordinal the
  registry uses is in `suffix_index` by construction, so the two paths are
  disjoint. `"2lst"` and `"Sth"` are unaffected.
- The vocabulary scan is right: **62 ordinal street names** in
  `data/reference/dc_businesses.csv`, **56 with at least one collider** at
  `fuzz.ratio >= 85`, **56 colliding pairs**. Every collision lands at exactly
  **85.7** — one point over `_STREET_NAME_MATCH_THRESHOLD = 85`.

## Blocking: exactly one Tier A row is affected, and it is C122

Measured by resolving all five Tier A sets and flagging every row that resolves
across two *different* well-formed ordinals — precisely the set the rule
converts to `street_name_mismatch`:

| set | rows affected |
|---|---:|
| eval_dirty_cases_1 | 0 |
| **eval_dirty_cases_2** | **1 — C122** |
| eval_dirty_cases_3 | 0 |
| adversarial_cases_codex_3_address_alternates | 0 |
| adversarial_cases_codex_4_address_alternates_50 | 0 |

```
C122  Trader Joe's 25th NE @ 1101 25th St NE   25TH -> 5TH   got=MEDIUM  label=MEDIUM
```

So the plan's step 3 ("if C122 or any other Tier A row moves, stop and revert")
**will fire.** This is the same double-frozen row that stopped RESOLVE-5: the
`eval_dirty_cases_2` label *and*
`tests/test_pipeline.py::test_legitimate_fuzzy_matches_unaffected_by_unaccounted_token_guard`.

*Worth noting for whoever revisits C122: two unrelated fixes have now
independently converged on that single row, and both say REVIEW.*

## The finding that inverts the proposal

**The collision is not causing wrong resolutions. It is working as typo
tolerance, and the fix would remove it.**

Probe, same shape as `scripts/diagnose_quadrant_flip.py`: take registry rows on
a colliding ordinal street, swap the ordinal for one that collides with it, feed
the **exact registered name** back, and see what the pipeline asserts. 300 rows,
seed 20260823, drawn from the **3,692 registry rows on a colliding ordinal
street**.

| outcome | rows | |
|---|---:|---|
| returned the **same (correct)** entity anyway | **295** | **98.3%** |
| held at REVIEW | 5 | 1.7% |
| asserted a **different** entity | **0** | **0.0%** |

**Zero wrong-entity assertions in 300 trials.** The defect the fix targets did
not occur once. What the fuzzy ordinal match is actually doing is letting a row
survive a wrong or damaged street ordinal when the name and house number
corroborate the match — and `street_name_mismatch` nulls the `entity_id`, so
the fix converts those 295 correct resolutions into REVIEW.

*Caveat, stated because it cuts against this note:* the probe feeds the exact
registered name, so 295/300 is an upper bound on the helpful behaviour. Real
complaint names are messier. The direction is not in doubt; the magnitude is.

## Why neither tier would have caught this

- **Tier A** contains exactly **one** row on an ordinal collision (C122). It
  cannot measure a 3,692-row population.
- **Tier B** is 93% `registry_derived`, so the entered address *is* the registry
  address and no street collision fires at all. **Zero occurrences, not zero
  exposure** — the same blindness recorded for RESOLVE-5.

A flat or near-flat eval on this change is **not** a safety signal, and any
scoreboard row must say so rather than claim it as one. If C122 were authorised
and Tier A returned to 251/251, that 251/251 would be measuring nothing about
the actual blast radius.

## Recommendation

**Do not apply the rule as proposed.** Not because it is badly built — the
reasoning and the citations are sound — but because the measurement says the
behaviour it removes is currently helping ~98% of the time and harming 0%.

What is worth keeping from this work regardless:

**`_STREET_NAME_MATCH_THRESHOLD = 85` sits on a cliff.** All 56 ordinal
collisions score exactly **85.7**. Nudging that constant by one point flips 56
street pairs at once, across 3,692 registry rows, and neither tier would show
it. That is a genuine fragility worth recording in the writeup whether or not
anything is fixed.
