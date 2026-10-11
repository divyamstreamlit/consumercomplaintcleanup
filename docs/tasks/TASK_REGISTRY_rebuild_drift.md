# Registry rebuild drift: why a rebuild of snapshot 20260924T164843Z differs from the shipped file

`docs/tasks/TASK_C030_live_feed_diagnosis.md` found that rebuilding the baseline
BBL snapshot with the current `scripts/build_reference_from_bbl.py`
(`--replace-bbl`) gives 18,995 rows against the committed
`data/reference/dc_businesses.csv` (18,965 rows). It also left 366 rows with a
changed name or address, and it called the cause INFERRED (script changes,
"including the case-sensitive dedup key"). This note traces both differences.
Tags: MEASURED means a command below produced the figure in this worktree on
2026-10-10; INHERITED means a document says so and the claim was not re-run;
INFERRED means reasoned, not run.

## Result

Two classes account for the whole difference, and no other row moves.

| Class | Rows | Responsible change |
|---|---|---|
| A. Trailing comma or whitespace removed from a B-row `registered_name` | 366 changed names | `149c300`, script change (2026-10-10) |
| B. B rows the rebuild admits that the committed file lacks | 30 added rows | `6754bb0`, data change (2026-10-06): a different DSLBD (D-row) list |

MEASURED: the rebuild has no row missing from the committed file. Every
committed entity_id is in the rebuild (extra 30, missing 0). Among the shared
18,965 rows, 366 differ and all 366 differ only in `registered_name`; address,
city, state, zip and business_type differ in 0. D rows differ in 0. Row order
is the same. Each of the 366 is the committed name with `[\s,]+$` removed.

## Class A: 366 renamed rows (script change `149c300`)

MEASURED. `149c300` ("Strip trailing commas and whitespace from BBL display
names") adds `clean_display_name` to the builder. Its message says the shipped
registry holds 366 such rows and is not rebuilt by that commit. The bracket
builds below confirm it. The builder at `161f0f6` (parent of `149c300`) changes
0 rows against the committed file, and the builder at `149c300` changes 366.
Entity ids do not move, because the licence number keys the id.

## Class B: 30 added rows (data change `6754bb0`, not a script change)

MEASURED. The 30 extra rows are all `BL...` ids with business types such as
General Business and General Contractor. Each one's dedup key (name less legal
suffixes, canonical address) equals the key of a D row in the registry shipped
at `987d3d7` (19,006 rows, built from this same snapshot). None equals a key of
any D row in the committed registry. Their old D partners split two ways:

- 26 partners are among the 74 D rows that `6754bb0` retired to
  `data/reference/dc_dslbd_lapsed.csv` (installing the 2026-10-07 DSLBD list:
  1,894 ids carried, 104 new, 74 lapsed).
- 4 partners kept their id but moved: the D row now has another name or
  address (`D166a1268463b` BPM Bi Inc. became Cognistra Labs Inc.;
  `D8c56d606852a`, `Dabd7a519bf01`, `D4c15f62d20b6` changed address). The
  report lists them as `certification` (3) and `name_moved` (1).

The mechanism: `987d3d7` shipped a B slice already deduplicated against the
old D rows, so these 30 BBL storefronts were skipped as duplicates of D rows.
`6754bb0` replaced the D rows without rebuilding the B slice. A rebuild now
deduplicates against the current D rows, finds no partner, and admits the 30.
The committed file therefore carries 30 B rows fewer than the current D list
justifies, and the rebuild is the more consistent of the two.

## The bracket builds

Each build runs the builder from a `git archive` of one commit, against the
committed `dc_businesses.csv` as the D-row source and the same decompressed
snapshot `20260924T164843Z`, with `--replace-bbl --output`. Only the code (or,
in the first two rows, the D-row source) varies.

| Code | D-row source | Rows | Extra vs shipped | Missing | Changed rows |
|---|---|---|---|---|---|
| `987d3d7` | registry at `987d3d7` | 19,006 | 0 | 0 | 0 |
| HEAD (`e789b13`) | registry at `987d3d7` | 19,006 | 0 | 0 | 367 names vs that file |
| `987d3d7` | committed | 18,995 | 30 | 0 | 0 |
| `6754bb0` | committed | 18,995 | 30 | 0 | 0 |
| `4321d16~1` | committed | 18,995 | 30 | 0 | 0 |
| `4321d16` | committed | 18,995 | 30 | 0 | 0 |
| `161f0f6` (parent of `149c300`) | committed | 18,995 | 30 | 0 | 0 |
| `149c300` | committed | 18,995 | 30 | 0 | 366 names |
| HEAD | committed | 18,995 | 30 | 0 | 366 names |

Reading the table. The first row shows the builder at `987d3d7` reproduces the
file it shipped, so the snapshot and that code agree. The second isolates the
code drift since then: only names change (367 there, one more than 366 because
one of the 71 rows dropped later also had a trailing comma). The third isolates
the data drift: the old code on the current D rows already gives +30 and 0 name
changes. Rows four to nine show the +30 holds from `6754bb0` to HEAD, with no
script commit between them moving the count, and the 366 appear at `149c300`
and nowhere earlier.

## The two named suspects

**Case-sensitive dedup key (defect 2 of `docs/09_24_26CompleteAssessment.md`):
not a cause of this drift.** MEASURED. The case fold (`.strip().upper()` in
`_address_dedup_key`) arrived in `0d0985d`, which is an ancestor of `987d3d7`,
the build that produced the committed B slice. The shipped file already had it.
The key is live, though: removing `.upper()` from `src/registry_dedup.py` in a
copy of HEAD gives 19,043 rows (DSLBD-duplicate skips 1,143 to 1,103), 48 more
than the current rebuild, which matches the "47" in the commit message to
within the within-BBL dedup. INHERITED and now corrected: defect 2 as written
in the assessment ("keeps case ... measured and waiting on step 6") describes a
state that ended on 2026-09-24, and the C030 note's attribution to this defect
is not supported. This note does not edit either document.

**BBL/DSLBD dedup (`4321d16`): not a cause of the builder's output.**
MEASURED. `4321d16` moved `_name_dedup_key` and `_address_dedup_key` into
`src/registry_dedup.py` without changing them, and put
`drop_bbl_duplicates_of_dslbd` in `scripts/build_reference_from_dslbd.py`
only. The BBL builder does not call it; the builds before and after `4321d16`
are identical (18,995 rows, same 30 extras). The function does explain the
committed file's size: it removed 71 B rows (19,036 to 18,965) that the
`6754bb0` D rows duplicated, and the rebuild also excludes those 71, because its
own `d_keys` check sees the same D rows. Running
`drop_bbl_duplicates_of_dslbd` on the rebuild drops 0 rows, so the 30 extras
are not duplicates of any current D row.

## What this note does not show

- Whether the 30 rows belong in the registry. They are active BBL licences
  whose DSLBD twin lapsed or moved; adopting them is an owner decision, and
  any adoption changes the `names_hash`, so `pin_generic_tokens.py` must run
  after it (see the C030 note).
- Whether the 30 or the 366 change a Tier A or Tier B row. Neither tier was
  run here. The C030 note measured Tier A on the 18,995-row rebuild (only C030
  moves), which includes both classes; Tier B is unmeasured.
- Snapshot `20260924T165211Z` (the candidate) was not examined.

No file under `src/`, `scripts/`, `data/` or any label set changed. Scratch
builds live outside the repo.
