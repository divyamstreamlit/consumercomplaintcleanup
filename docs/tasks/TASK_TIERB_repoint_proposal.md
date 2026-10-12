# Tier B label re-point proposal (for owner review)

Nothing under `data/eval/**` changed. `docs/tasks/TIERB_repoint_proposal.csv` lists each Tier B row that lost location accuracy at registry adoption `f17d574`, with a proposed new id or a suggested action. Applying it is a protected edit and needs an Owner-Decision trailer.

Tags: MEASURED means run and read.

## Population (MEASURED)

I re-ran the clusterer at `6b3f7d6` (July registry), at `f17d574` (September registry) and at HEAD. A row counts when its `entity_id` matched the label at `6b3f7d6` and missed it at `f17d574`. That gives 140 rows, one fewer than the 141 in `TASK_TIERB_location_gap.md`. Of the 140, 137 carry a label id absent from the September registry and 3 carry one that is still present.

| Category | Rows | Meaning |
|---|---|---|
| rekeyed | 83 | A current `dc_businesses.csv` row has the same normalised name, ZIP and address (STE/SUITE/UNIT/APT removed). The earlier note counted 81; the join here finds 2 more. |
| no_successor | 54 | No current row matches. The earlier note counted 60 over all 141 vanished ids. Four of those ids did not regress (the row was not correct at `6b3f7d6`), and the join here moves 2 into rekeyed. |
| undiagnosed | 3 | The label id survives but the September output is blank. Two (R00021, R00826) were re-pointed later at HEAD. R00570 is correct again at HEAD. |

The proposed ids are `BL` licence ids from the current registry, so the later re-key (D6) is already accounted for.

## Projected accuracy (MEASURED)

I scored a scratch copy of the labels in the session scratchpad (not in the repo) against HEAD's clusters with `score_clusters.location`. HEAD labels give 84.15% of 1596. Re-pointing only the 83 rekeyed rows gives 89.29% of 1596, a gain of 82 rows. One rekeyed row (R00007) gains nothing because HEAD's pipeline returns a blank for it. Wrong-merge and missed-merge are unaffected, since only `true_location_entity_id` moves.

## No-successor rows

The CSV column `suggested_action` follows AGENTS.md ("When a refresh disarms a guardrail row"). No row is relabelled to green.

- 6 rows were already re-pointed at HEAD (987d3d7, 4321d16); no action.
- 28 rows: HEAD's pipeline returns some other entity. The owner decides whether it is the same business; if so, re-point after an ablation, otherwise retire.
- 18 rows: HEAD returns a blank and the business has no successor. Retire.
- 2 rows: the business is in the expired registry. Retire. (These two are not among the 6 above.)

The four buckets sum to 54, matching the no-successor total in the table.

These are INFERRED suggestions, not checked by ablation. Each re-point or retirement needs its ablation first, and a retirement also lowers the suite target in `eval/targets.json` in the same commit.

## Caveat

The match is on name, ZIP and address only. Every rekeyed row had a single candidate in the current registry, and 82 of the 83 are also what HEAD's pipeline returns, which supports the match. I did not re-read the label rows by hand.
