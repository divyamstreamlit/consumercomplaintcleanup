# Annotation: `adversarial_cases_codex_4_address_alternates_50.csv` status

- **Status:** **Retained on disk, no longer counted in the Tier A headline.**
  Settled 2026-08-24 under `EVAL.md` scoreboard **Block 5**, an authorised
  eval-surface change (`OAG_EVAL_EDIT_AUTHORISED=1`).
- **Tier A headline is now 201 rows across four sets**, not 251 across five.
- **The file is not deleted and not moved.** Do not "tidy" it away — see
  §3 below for the four things that would break.

---

## 1. Why it stopped counting

Every one of its 50 rows is an **exact content duplicate** of a row in
`adversarial_cases_codex_3_address_alternates.csv`, differing only in
`complaint_id`. Verified 2026-08-24 by comparing all columns except
`complaint_id`:

```
codex_3 rows: 90     codex_4 rows: 50
codex_4 rows with an exact content twin in codex_3:  50 / 50
codex_4 rows with no twin:                            0
distinct codex_3 rows covered:                       50   (1-to-1, no collisions)
test_categories present in codex_4 but not codex_3:  none
```

The mapping is `C701→C601, C702→C603, C703→C604, … C750→C686` — a strict
one-to-one onto 50 of codex_3's 90 rows.

**Counting it inflated the Tier A denominator by 50 and silently double-weighted
those 50 scenarios**, so a regression on a duplicated row cost two points and a
regression on a codex_3-only row cost one. That weighting was never intended and
was never recorded anywhere.

## 2. What this does and does not change

- **No coverage is lost.** Every scenario codex_4 tested is still tested, by its
  codex_3 twin, in the same run.
- **No label was edited.** Not one row's `expected_entity_id` or
  `expected_outcome` changed, in either file. This is a change to *what is
  counted*, not to *what is correct*.
- **The pipeline did not change.** The consolidation commit touches no file
  under `src/`.
- **Scoreboard rows 0–21 remain reproducible**, which is the reason the file
  stays on disk. Every one of them quotes five numbers; deleting the file would
  make all 22 rows permanently un-re-derivable and would violate the spirit of
  Rule 5 far more than the renumbering does.

## 3. What still reads this file — check before moving or deleting it

| Reader | Note |
|---|---|
| `scripts/eval_path_agreement.py` | **Protected path.** Still enumerates all five sets and still reports over 251 rows — deliberately, see §4. |
| `scripts/probe_cdist_batching.py` | Historical performance probe. |
| `scripts/probe_oracle_resolution_ceiling.py` | Historical ceiling probe. |
| `scripts/rekey_entity_ids.py` | Re-keys ids across every label file; must keep this one in its list or the file would drift out of sync with the registry. |

Several `docs/tasks/TASK_*.md` briefs also carry shell loops naming all five
sets. Those are historical records of how a past measurement was taken and are
correct as written for the commit they describe. **Do not retro-edit them.**

## 4. Open follow-up, deliberately not done here

`scripts/eval_path_agreement.py` is a protected scorer measuring a *different*
signal — whether the row pipeline and the clustered pipeline agree per row — so
it was left alone. Duplicate rows do not invalidate an agreement check; they
weight 50 of its comparisons twice, the same distortion Tier A just removed.

Bringing it to 201 is defensible and is **a separate authorised decision**, not
part of this one. Until then, expect path agreement to be quoted over **251
rows** and Tier A over **201**. That is not a contradiction; it is two
measurements over two populations, and any scoreboard row quoting both should
say so.
