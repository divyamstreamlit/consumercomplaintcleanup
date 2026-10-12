# Tier B backfill for rows 128, 129, 130 and 143

EVAL.md records Tier B as "not run" for these four rows. Each row's commit was
checked out in a scratch worktree and run the way `scripts/eval_row.py` runs
Tier B: `python -m scripts.produce_cluster_eval --output <csv>`, then
`scripts/score_clusters.py --clusters <csv>`, with `PYTHONPATH=.`. The four
metrics are reported apart. The scoreboard rows are unchanged.

| Row | Commit | Wrong-merge | Missed-merge | Count-exact | Location | Delta vs previous measured row |
|---|---|---|---|---|---|---|
| 128 | 1bf4774 | 0.47% | 0.98% | 98.03% | 83.94% (of 1594) | none against row 127 (0.47 / 0.98 / 98.03 / 83.94) |
| 129 | 7ab7fae | 0.47% | 0.98% | 98.03% | 83.94% (of 1594) | none against row 128 |
| 130 | 204ba24 | 0.47% | 0.98% | 98.03% | 83.94% (of 1594) | none against row 129 |
| 143 | e0caaec | 0.00% | 0.90% | 99.24% | 84.15% (of 1596) | none against row 142 (0.00 / 0.90 / 99.24 / 84.15) |

Rows 128 to 130 sit between the last measured row 127 and the next measured
row 131 (wrong-merge 0.47%, missed-merge 0.98%, count-exact 98.03%, location
84.00%). The three rows move nothing on Tier B, which fits their descriptions
(no matcher change). Row 143 matches row 142 exactly.

## Method notes

- Row 143's commit (e0caaec) changes only EVAL.md and eval/targets.json. The
  code it scores is the preceding commit's, which is the code row 143 describes.
- Each worktree symlinked `.venv`, `data/raw`, `data/cache` and the three
  gitignored `data/reference/*_relationships.csv.gz` files from the main
  checkout. Those ignored and raw files are today's, not each commit's, so a
  run reproduces the code at the commit against current external data.
- Tracked label sets and reference CSVs came from each commit's own tree.
