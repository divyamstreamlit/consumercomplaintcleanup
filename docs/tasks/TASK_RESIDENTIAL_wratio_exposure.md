# Residential promotion: how far WRatio containment still reaches

Measured 2026-10-10 on branch `worktree-agent-ad2c7d036a596c7cc` (base e789b13, which contains 801827a). Read-only: no change to `src/`, `scripts/` or `data/`. Claim tags follow `verify-diagnosis`: MEASURED, INHERITED, INFERRED.

## Answer in brief

1. **The defect as briefed is already closed on every corpus we own.** [MEASURED] Across 2,114 complaint rows (Tier A, Tier B, stress set and four other synthetic sets), `promote_residential_matches` promotes zero rows today. Before 801827a it would have promoted two; the whole-string requirement blocked both.
2. **The two blocked rows were not equally wrong.** [MEASURED scores; INFERRED verdict] "Cafe Riggs" at 900 F St NW (WRatio 85.5, whole-string 45.9) is a true containment hazard. "Melissa Sellevaag LICSW LLC" at 1226 Duncan Pl NE against party "SELLEVAAG, MELISSA M" (WRatio 89.7, whole-string 74.3) looks like the same person's practice, so the guard probably cost one correct promotion. No label says so; the Tier B label for that row points at a registry entity, not the owner.
3. **A residual hazard remains: a one-word typed name against a person's name.** [MEASURED, synthetic] "Fitzpatrick" against party "FITZPATRICK, AVA" scores plain ratio 84.6 and still promotes. On a synthetic probe over 9,000 typed names built from real parties at real addresses, the current guard promotes 219 of 5,725 strict sub-names (3.8%); the pre-801827a rule promoted 5,698 (99.5%).
4. **Proposed guard Q** (below) cuts those 219 to 100 and the single-token subset to 2 of 4,762, at a measured cost of 56 same-core promotions out of 2,268. Real-data benefit is unmeasured because the real corpora hold no such row. Recommendation: do not build Q until a real batch shows the pattern.

## What 801827a already covers

`full_name_score` in `src/residential_evidence.py` takes `max(fuzz.ratio, 0.95 * fuzz.token_sort_ratio)` over the party name and its aliases. A promotion needs the lead's `name_score` (WRatio) at least 80 and `full_name_score` at least 80. Partial ratio and token-set ratio, the two containment components, cannot supply the second bar. [MEASURED by reading the imported source and by the counts below.]

- The WRatio test is now redundant at the bar. [MEASURED] In 200,000 pairs of registry names, with half of them a prefix of the other, no pair had `full >= 80` and `WRatio < 80`. (`full` exceeded WRatio on 714 pairs, all below the bar.)
- The guard looks only at the top lead, which `lookup` sorts by WRatio. [INFERRED from `_candidates_at`] A containment lead scoring 90 can therefore sit above a genuine lead that clears the whole-string bar and hide it. This costs a missed promotion, never a wrong one. In the 30 REVIEW rows with leads, `any_lead_full` equals the top lead's score in every row, so the case did not occur. [MEASURED]
- Tier A and Tier B never call the residential layer. [MEASURED: `evaluate` and `produce_cluster_eval` call `process_complaints` and `process_complaints_clustered` only.] Their green status says nothing about promotions, so the exposure runs below call `attach_residential_routing` and `promote_residential_matches` directly on each corpus's `process_complaints` output.

## Population and method

Index: the combined residential index as built by `build_index(RESIDENTIAL_SOURCE_PATHS)`, 130,601 properties and 252,445 relationships. Each corpus ran through `process_complaints`, `attach_residential_routing` and `promote_residential_matches`. Every REVIEW row carrying residential address leads was logged with the top lead's WRatio, plain ratio, token_sort_ratio, partial_ratio, token_set_ratio and `full_name_score`. No real complaint batch exists under `data/`: `data/raw` holds registry downloads, and `output/` holds only derived artefacts. Real-data exposure is therefore unmeasured. [MEASURED absence]

`scripts/eval_row.py` (no flags, writes nothing) reports Tier A 200/200, meeting target, 0 rows changed vs baseline.

## Exposure on the corpora we own

| corpus | rows | REVIEW with leads | WRatio >= 80 | promoted today |
|---|---|---|---|---|
| eval_dirty_cases_1/2/3 | 110 | 4 | 1 (C312) | 0 |
| adversarial_cases_codex_3 / _4 | 140 | 6 | 0 | 0 |
| tenant_cases_v1, sample_complaints, api_test_cases | 109 | 5 | 0 | 0 |
| eval_stress_cases_v1_150 | 150 | 2 | 0 | 0 |
| Tier B cluster_labels_v1 | 1,605 | 13 | 1 (R00619) | 0 |
| total | 2,114 | 30 | 2 | 0 |

(Row totals include sets that overlap in content; counts are per file.) Pre-801827a rule: 2 promotions. Containment-only passes (WRatio >= 80 while plain ratio and token_sort_ratio both below 80): 2, which the current guard blocks. Passes only because of containment under the current code: 0 by construction.

| row | typed | top lead | WRatio | ratio | token_sort | partial | token_set | whole-string |
|---|---|---|---|---|---|---|---|---|
| C312 | Cafe Riggs | 900 F STREET OWNER LLC | 85.5 | 34.5 | 48.3 | 66.7 | 66.7 | 45.9 |
| R00619 | Melissa Sellevaag LICSW LLC | SELLEVAAG, MELISSA M | 89.7 | 60.9 | 78.3 | 73.7 | 94.4 | 74.3 |

The other 28 rows score below 80 on WRatio, so the containment question never arises for them.

## Counterfactual: the phenomenon, generated on purpose

A corpus holding two instances cannot size the hazard (`verify-diagnosis` section 5). The probe samples 9,000 real parties at real addresses (seed 7) and types a name against each, in three shapes: the party's first two tokens (A), one long token of the party (B), and the party name plus "Grill and Bar" (C). A case is "same core" when the typed name's tokens, after dropping initials and suffixes such as TRUSTEE and LLC, equal the party's. It is "strict sub-name" when they are a proper subset. All rows are forced to REVIEW at the party's own address. [MEASURED, synthetic: the shapes are mine, so the rates measure the guard's behavior and not real-world prevalence.]

| shape / class | n | pre-801827a | current | P | Q |
|---|---|---|---|---|---|
| A prefix, same core | 2,128 | 2,126 | 2,062 | 2,122 | 2,026 |
| A prefix, strict sub-name | 963 | 957 | 106 | 432 | 98 |
| B one token, same core | 140 | 139 | 74 | 74 | 54 |
| B one token, strict sub-name | 4,762 | 4,741 | 113 | 113 | 2 |
| C party inside typed name | 1,007 | 1,006 | 0 | 0 | 0 |
| all | 9,000 | 8,969 | 2,355 | 2,741 | 2,180 |

Pre-801827a promoted 99.7% of this population; the current guard promotes 26.2%, almost all of it A-shape pairs that are nearly the whole name. Shape C, the case the 801827a message names, goes from 1,006 to 0. [MEASURED]

Examples the current guard still promotes (strict sub-names) [MEASURED]:

- "Fitzpatrick" -> FITZPATRICK, AVA
- "Danying" -> YI, DANYING
- "Savannah" -> FOX, SAVANNAH
- "Randall-Bodman" -> RANDALL-BODMAN, CALEB
- "Claude W" -> Claude W Owen
- "CALEB FARRELL" -> CALEB FARRELL & HILARY WEHR
- "HENSON RIDGE" -> Henson Ridge II 2024 LP (and "Henson Ridge I 2024 LP": two different entities, same typed name)

Several are probably right ("SPIRIT INVESTMENT" -> SPIRIT INVESTMENT GROUP), so "strict sub-name" overstates wrongness. The first-name-only and surname-only rows are the clear hazard, because a single common word identifies a person weakly.

## Why those rows still pass

[MEASURED for the scores, INFERRED for the cause] Plain ratio is length-sensitive but forgiving when the extra material is short: "FITZPATRICK" against "FITZPATRICK AVA" is 2 * 11 / 26 = 84.6. The bar at 80 therefore admits any extra part up to about a quarter of the combined length. Containment of a long word in a person's name sits under that ceiling.

## Proposed guards (not applied)

**P, token-set rescue** (rejected). Let `token_set_ratio * 0.9` count when both sides share at least two non-initial tokens covering at least half of each side. Aim: recover R00619. Result: +326 strict sub-name promotions (106 -> 432 in shape A) for +60 same-core ones. [MEASURED] This reopens the containment path in a milder form and is a bad trade.

**Q, single-core-token subset veto.** In `full_name_score`, return 0 when the typed name has at most one core token (initials and suffixes dropped) and that token set is a proper subset of the core tokens of the party name or any alias. Equal sets still pass ("Smith" -> "SMITH, J A"). Effect on the probe [MEASURED, synthetic]:

- strict sub-names promoted: 219 -> 100 (B shape: 113 -> 2)
- same-core promoted: 2,136 -> 2,080 (cost: 56, mostly one-token typed names against LLC or TRUSTEE-suffixed parties and aliases)
- C312 and R00619 stay blocked; Tier A is untouched (200/200, no promotion occurs in any suite)

Q does not recover R00619, and it is a guess about which side of a one-word match is the safer error. On wrong-merge versus missed-merge cost, which EVAL.md says to keep apart: Q lowers wrong promotions by 119 per 9,000 probe cases and raises missed ones by 56. Both rates are synthetic.

## What I did not do

- Did not run the full pytest suite, because no `src/` or `scripts/` file changed.
- Did not measure a real complaint batch; none exists in `data/`.
- Did not run Tier B through `scripts/eval_row.py --tier-b`; I ran Tier B's inputs through the pipeline and residential layer directly, which is the part that can reach promotion. The clusterer path (`process_complaints_clustered`) was not exercised.
- The guards were monkeypatched in a scratch script outside the repo (module attribute `full_name_score` replaced for the duration of one call, restored after). No ablation of the existing guard's two clauses separately was run beyond the 200,000-pair redundancy check.

## Second defects, written down and left alone

- Lead ordering uses WRatio, so a containment lead can outrank a genuine lead (see above). It can only hide a promotion. Sorting leads by `full_name_score` first would fix it; no corpus row shows it.
- The Tier B label for R00619 points at registry entity B8baca441da8e, yet the lane would suggest the owner "SELLEVAAG, MELISSA M" as `suggested_name`. If the owner's name is the practice, the two should be linked; if not, the promotion would be wrong anyway.
