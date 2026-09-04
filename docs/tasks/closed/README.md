# Closed briefs

Work that is finished. Some of it shipped; several of these are negative
results that record why something was **not** built, which is why they were
kept rather than deleted.

**Nothing in this directory is a live instruction.** Do not pick a brief up
from here and implement it. If a brief here seems to describe work that still
needs doing, check `EVAL.md` — it is the status authority — and open a new
brief in `docs/tasks/`.

| brief | outcome |
|---|---|
| `TASK_EVAL1_api_test_cases_adoption.md` | resolved 2026-08-24; see its Resolution section |
| `TASK_RESOLVE5_wrong_quadrant_house_number.md` | closed 2026-08-24, negative result. Reverted, not shipped; code preserved unmerged on branch `archive/resolve-5-colocation` |
| `TASK_RESOLVE6_ordinal_street_collision.md` | closed 2026-08-24, negative result. No `src/` change |
| `TASK_RESOLVE6_ordinal_collision_MEASUREMENT.md` | the independent measurement behind RESOLVE-6's closure; travels with it |
| `TASK_RESOLVE6_ordinal_collision_REMEASUREMENT_2026-09-04.md` | RESOLVE-6 re-run on current code for the landlord lane; closure confirmed, control added. No `src/` change |

`ROADMAP.md` cites RESOLVE-5 and RESOLVE-6 at these paths.

**One decided brief deliberately stayed behind.**
`docs/tasks/TASK_RESOLVE4_c028_label_question.md` is closed too, but scoreboard
row 20 in `EVAL.md` cites it at that exact path as the written owner decision
authorising a Rule 2 label edit. `EVAL.md` is append-only, so that citation can
never be repointed — the file stays where the frozen record says it is.
