# Multi-tenant premises probe and duplicate-identity tie-break

**Date:** 2026-08-27
**Status authority:** `EVAL.md` scoreboard row 38. This note records the
measurement and implementation boundary; it does not independently declare the
task done.

## The inherited mechanism was wrong

Scoreboard row 37 found duplicate registry rows for one normalized business
name at one address and observed that the reviewer suggestions ranked four of
the correct filings above their less-complete siblings. The handoff hypothesized
that a co-location check gated ahead of that ranking.

The resolver and reviewer were actually using different rankings:

- `disambiguate_by_address` ranked candidates by `fuzz.token_set_ratio` over a
  street line. A complete address and the same address without its quadrant or
  house number can both score 100 because one token set is a subset of the
  other.
- `suggest_for_row` ran only after the final decision and ranked categorical
  house-number, street/type, and directional evidence before its raw address
  score. Its serialized `sugg_*_rank_evidence` never fed back into resolution.
- `address_registered_businesses` was also populated after the unresolved
  decision. It correlated with the duplicate, but did not cause the tie.

Measured directly on the five real duplicate cases, both rows passed the
resolver's name-leading and exact-overlap checks. Four pairs differed on the
reviewer's categorical address evidence; `G0058` did not.

## Population probe before implementation

The live 18,048-row registry contains **2,491** range-aware premise groups with
at least two distinct normalized business names. **10,127 rows (56.1%)** belong
to those groups. The six largest groups contain 50, 50, 60, 71, 73, and 281
registrations.

A deterministic sample (`seed=20260827`) selected 75 globally unique-name
businesses from each of four density bands: 2–4, 5–9, 10–49, and 50+ distinct
names at the premise. Each was run through the real `process_complaints` twice:
once with its exact registered name and once with one substitution in a
distinctive brand token. The address was the seeded row's own registry address.

| arm | correct entity | held | wrong entity |
|---|---:|---:|---:|
| exact name | 300 | 0 | 0 |
| one brand substitution | 296 | 4 | 0 |

This found no general different-business-at-one-address defect. It is also why
the shipped rule is not a general multi-tenant ranker.

## Broad experiment refused

The first implementation applied the reviewer categories to every unresolved
address tie. An explicit ablation diff over all eight corpora found two adopted
Tier A movements:

- `C124` would move `REVIEW` → `MEDIUM` with entity `Bd753af77261b` (`RHODE
  ISLAND AVE BP`). Direction agreement would incorrectly outrank the entered
  HOME DEPOT name after the real Home Depot rows were excluded by their
  quadrant conflict. This violates the frozen `REVIEW` label.
- `C308` stayed `REVIEW` but gained rejected candidate `B576bc6486c72` and a
  `quadrant_conflict` note.

The broad experiment was not shipped. The near-miss is the guard's reason for
existing: categorical address quality may choose between duplicate filings for
one identity, but it cannot identify one tenant among different businesses.

## Shipped rule

Inside the existing `ADDRESS_TIE_GAP` branch, after the existing unique
name-leading check:

1. Build the candidate pool from multiple name-leading candidates, or all tied
   candidates when none leads.
2. Require every candidate in that pool to have the same `normalize_name` of
   `registered_name`.
3. Rank only the categorical reviewer dimensions, in their existing order:
   house number (`match`, `unavailable`, `mismatch`), base street/type, then
   direction (`agree`, `unknown`, `conflict`).
4. Resolve only if exactly one candidate owns the best categorical tuple.

Raw `addr_score` is deliberately excluded because using it inside the
five-point tie window would erase `ADDRESS_TIE_GAP`. `entity_id`, the reviewer's
last deterministic display key, is also excluded because it is not evidence.
An equal evidence tuple remains unresolved. Candidate order does not matter.

The primitives now live in `src/disambiguate.py` and are imported by
`src/suggestions.py`, so the two paths cannot drift on the shared categories.
Suggestion rows remain display-only.

## Measured result

- Real row-37 cases: `G0140`, `G0169`, `G0216`, and `G0240` move
  `REVIEW`/blank → `HIGH`/seeded entity. `G0058` remains `REVIEW` because both
  rows have identical categorical evidence. `G0207` remains outside this path;
  its primary name tie returns before address disambiguation.
- All eight corpora: **0 of 486 rows move** versus a direct ablation of the new
  categorical rank. In particular, `C124` and `C308` remain byte-identical on
  decision fields.
- Tier A: **201/201** (45/45, 45/45, 21/21, 90/90).
- Tier B: 16 registry-derived rows gain their frozen correct `entity_id`; no
  brand or sub-cluster changes. Location accuracy improves **89.71% → 90.72%**
  of 1,594 judged rows. Wrong-merge **0.47%**, missed-merge **0.98%**,
  count-exact **98.03%**, max overcount **9**, unknown-bucket **6.54%**, and
  brand-only attach **100.00% of 98** are unchanged.
- The 16 Tier B rows are `R00189 R00203 R00204 R00210 R00240 R00252 R00258
  R00538 R00545 R00678 R00681 R01056 R01305 R01362 R01471 R01503`.
- Pytest: **514 passed**, 51 warnings. The two gain parameters fail when the
  new preference assignment is ablated; equal-evidence and different-business
  controls remain green.
- Timed full suite: baseline **92.86s**, shipped **91.20s**. Added time is
  **-1.66s in this run**, comfortably inside the owner's maximum +45s.

## Non-goals

- No registry rows are collapsed or deleted.
- Different businesses at a shared premise are never ranked automatically by
  this rule.
- Missing suite data is not treated as a conflict; the existing both-present
  `suite_conflict` contract remains unchanged.
- Reviewer suggestion output does not become resolver input.
