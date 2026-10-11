# Tier B location gap: 90.97% to 82.25%

Defect 5 in `docs/09_24_26CompleteAssessment.md` section 2 asks when Tier B location accuracy fell from 90.97% to 82.25%. The fall happened in one commit, `f17d574` ("Adopt the 2026-09-16 registry refresh", scoreboard row 93). The September registry replaced the July one, and the frozen Tier B location labels still named July entity ids that the new file no longer carries.

Tags: MEASURED means I ran it and read the result. INFERRED means reasoned, not run.

## 1. Bracketing (MEASURED)

Scoreboard rows 72-97 (EVAL_ARCHIVE.md) record Tier B as "NOT RUN" or inherit it, so the rows alone cannot place the drop. The last recorded 90.97% is row 71 (2c4d151, 2026-09-12); the first recorded 82.25% is row 98 (39fc9b1, 2026-09-24). I checked out each commit in a scratch worktree and ran `scripts.produce_cluster_eval` then `scripts/score_clusters.py`, the same pair `eval_row.py --tier-b` runs.

| Commit | What it is | Wrong-merge | Missed-merge | Count-exact | Location |
|---|---|---|---|---|---|
| 2c4d151 | row 71 | 0.47% | 0.98% | 98.03% | 90.97% of 1594 |
| 6b3f7d6 | parent of f17d574 | 0.47% | 0.98% | 98.03% | 90.97% of 1594 |
| f17d574 | registry adoption (row 93) | 0.47% | 0.98% | 98.03% | 82.25% of 1594 |
| 6fcea64 | parent of 39fc9b1 | 0.47% | 0.98% | 98.03% | 82.25% of 1594 |

The commit between 6b3f7d6 and f17d574 is adjacent, so no further bisect was needed. Three metrics stay flat across all four, and the denominator is 1594 throughout (the four labels blanked at row 46 explain why older notes say 1598). The drop is not a comparability break in the metric.

## 2. What f17d574 changed (MEASURED from `git show --stat`)

`data/reference/dc_businesses.csv` (18,048 to 19,053 rows), `approved_entity_group_mapping.csv`, `src/config.py`, and tests and docs. It did not touch `data/eval/` or any scorer: the label files are byte-identical at 6b3f7d6 and f17d574 (checked by equality of the loaded frames).

## 3. Mechanism (MEASURED for the counts, INFERRED where marked)

Per-row comparison of the Tier B outputs at 6b3f7d6 and f17d574, joined to `true_location_entity_id`:

- 1461 rows correct before, 1322 after: 141 rows go right to wrong, 2 go wrong to right (net 139 rows; 139/1594 is 8.7 points, matching the 8.72-point drop; these counts run over all 1605 label rows, while the scorer judges 1594).
- Brand clusters did not move for any of the 141, so the loss is entirely in `entity_id`, not in clustering.
- 137 of the 141 carry a label id that no longer exists in the September registry. Of the 1503 non-blank labels, 100% resolve in the July registry and 90.6% in the September one. 110 of the 137 now resolve to a different entity; 27 resolve to blank.
- The four others: 3 have a label id still in the registry but a blank result, 1 has a label id absent from both files (a synthetic row). I did not diagnose these four.

Why the ids vanished:

- 141 distinct label ids are absent from the new registry, covering exactly the 141 affected label rows.
- 81 of those 141 reappear in the new registry under the same name, ZIP and address once `STE`/`SUITE`/`UNIT` tokens are removed (MEASURED by a normalised join, see the scratch scripts' logic below). Example: `B21a0bd1c743e` ICE CREAM JUBILEE at "301 WATER ST SE STE 105" is now `Bb07c27b040c6` at "301 WATER ST SE 105".
- `data/reference/SOURCE.md` line 147 at f17d574 states that September drops unit designators (`STE 700` to `700`). INHERITED as the stated cause; the 81-row join is consistent with it. Entity ids at that commit were a name+address hash, so any address-text change re-keys the entity (INFERRED from the id scheme in row 98's description; I did not re-read the hash code).
- Registry-wide, 1574 old ids are absent from the new file, and 904 of them match a new row under the same normalised join. The same effect hit the whole registry; Tier B just samples it.
- The other 60 vanished label ids have no same-name, same-address successor (business gone, moved, or renamed). These cannot be repaired by re-keying.

Scoring consequence: the scorer compares `entity_id` to the label string exactly, so a correctly resolved row scores as wrong when the registry re-keys its business.

## 4. Was a label re-point or registry change the cause?

A registry change, not code and not a label edit. Labels were unchanged at the drop. The later label work (987d3d7 on 2026-09-24 and 4321d16 on 2026-10-07) re-pointed 13 and 5 rows and is part of why HEAD reads 84.15% rather than 82.25% (the 987d3d7 row 111 and row 131 figures are 84.13% and 84.00%). It did not recover the rest (not itemised here).

Limit of the evidence: f17d574 also edited `src/config.py`. I did not ablate that edit. The 137/141 label-id absence accounts for the bulk of the loss without it, so I treat the config change as not load-bearing here, but that is INFERRED.

## 5. Consequence and owed decision

The 8.7-point drop is largely a label-staleness artefact, not a matcher regression: the pipeline picks the same business, and the label names the July id for it. The assessment's note that "this commit did not cause the gap" (row 98) is consistent with this finding. Repairing the 81 re-keyed labels is a label edit; AGENTS.md section "Protected paths" makes `data/eval/**` need an Owner-Decision trailer, so I changed nothing. The 60 successor-less ids would need the retire-or-re-point treatment in AGENTS.md "When a refresh disarms a guardrail row". No rows were relabelled.

## Reproduction

Scratch worktrees at the four commits above, each with `.venv`, `data/raw`, `data/cache` and the gitignored residential files symlinked, running `PYTHONPATH=. .venv/bin/python -m scripts.produce_cluster_eval --output <csv>` then `scripts/score_clusters.py --clusters <csv>`. Row-level join: labels merged on `row_id` with each commit's output `entity_id`; normalisation upper-cases and strips non-alphanumerics, and removes the tokens STE, SUITE, UNIT, APT from addresses. Scratch scripts were not committed.
