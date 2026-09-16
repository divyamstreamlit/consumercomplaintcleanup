# TASK 10 — measure row-path versus clustered-path agreement

**Date:** 2026-09-16
**Status:** measurement extended to Tier B; do not wire.
**Scope:** measurement and recommendation only. This task does not authorise
changes to `src/`, `app.py`, `scripts/clean_batch.py`, labels, or scorers.

---

## 0. Question

The user-facing entry points call the row pipeline. The clustered pipeline
resolves one representative per location sub-cluster and propagates that
result to the remaining members. This investigation asks whether the measured
row-level differences support asking the owner to wire the clustered path into
those entry points.

Tier A and path agreement answer different questions. Tier A tests the row
pipeline against frozen labels. Path agreement compares the row and clustered
pipelines, then uses the labels only to adjudicate disagreements. A green Tier
A result cannot establish that the clustered path is safe.

## 1. Pre-registered acceptance criterion

The following criterion was written before the path-agreement run:

> Recommend wiring the clustered path only if every entity-id disagreement is
> either the clustered path correcting a row that the row path got wrong or a
> case that the label cannot adjudicate, and zero disagreements are the
> clustered path breaking a row that the row path got right. Classify and name
> every disagreeing row. Report each set separately, and treat the four scored
> suites without `adversarial_codex_4` as the authoritative aggregate because
> `adversarial_codex_4` duplicates 50 rows from `adversarial_codex_3`. Before
> attributing any disagreement to clustering, determine whether stale approved
> entity-group mappings affected the two paths unevenly. Any harmful
> disagreement, any unclassified row, or any unresolved uneven stale-mapping
> effect blocks a recommendation to wire.

This gate has zero tolerance in the harmful direction. The raw agreement rate
is descriptive rather than dispositive because representative propagation is
expected to differ from row-by-row resolution somewhere.

## 2. Starting gate

**MEASURED 2026-09-16 before the path-agreement run:** `803 passed, 62
warnings in 112.36s`. The command was `.venv/bin/python -m pytest -q`.

## 3. Planned measurement

Run all five instrument sets through `process_complaints()` and
`process_complaints_clustered()` with
`scripts/eval_path_agreement.py --show-rows`. Preserve the full standard output
and standard error in a scratch file outside the repository. For every
entity-id disagreement, record exactly one bucket:

1. clustered path right, row path wrong;
2. clustered path wrong, row path right; or
3. both wrong, or the label does not adjudicate.

The final report will give per-set figures and totals both with and without the
duplicate `adversarial_codex_4` suite. It will also test whether the known
stale approved-mapping warning affects the paths unevenly before it assigns a
cause to any disagreement.

## 4. Result

**MEASURED 2026-09-16:** the two paths agree on both `entity_id` and confidence
for every row in all five instrument sets.

| set | rows | entity-id agreement | confidence agreement |
|---|---:|---:|---:|
| `eval_dirty_cases_1` | 45 | 45/45 | 45/45 |
| `eval_dirty_cases_2` | 45 | 45/45 | 45/45 |
| `eval_dirty_cases_3` | 21 | 21/21 | 21/21 |
| `adversarial_codex_3` | 90 | 90/90 | 90/90 |
| `adversarial_codex_4` | 50 | 50/50 | 50/50 |
| **Authoritative total, excluding duplicate codex_4** | **201** | **201/201** | **201/201** |
| **Descriptive total, including duplicate codex_4** | **251** | **251/251** | **251/251** |

The four-suite total is authoritative. The fifth suite duplicates 50 rows from
`adversarial_codex_3`, so including it gives those scenarios a second vote.
The five-suite total is shown only because the existing instrument runs all
five sets.

## 5. Directional classification

The run produced no entity-id disagreements. The three required buckets are:

1. **Clustered path right, row path wrong:** none; row ids: none.
2. **Clustered path wrong, row path right:** none; row ids: none.
3. **Both wrong, or the label does not adjudicate:** none; row ids: none.

The harmful bucket is empty. No row needs a causal attribution because no row
moved between the two paths.

## 6. Approved-mapping staleness check

The anticipated `ApprovedMappingLoadWarning` did not occur in the
path-agreement run. Its captured standard output and standard error contain no
warning. A direct census against the supplied registry found:

- 18,048 registry rows;
- 54 approved-mapping rows covering 27 canonical entity ids;
- 0 canonical entity ids absent from the registry; and
- 54 mapping entries loaded with 0 warnings.

The warning does appear in the full pytest run, but those warnings come from
tests that pass reduced fixture registries to the default 54-row mapping. All
27 canonical ids are absent from those smaller supplied registries. That test
condition does not describe the instrument's full registry, where all 27 ids
are present.

Both measured paths use the same default mapping file and full registry. The
row path loads the mapping inside `process_complaints()`. The clustered path
loads it once, then passes the same mapping object into its representative and
spot-check calls. The measurement disabled approved-group address-tie
resolution for neither path, so an uneven stale-mapping effect cannot explain
the agreement.

## 7. Limitations of the Tier A result

The original run satisfied the task's process criterion, but its fixtures did
not exercise representative propagation deeply enough to settle the wiring
decision. A direct census reproduced this sub-cluster distribution:

| set | rows | sub-cluster histogram | propagated rows | vetoed merges |
|---|---:|---:|---:|---:|
| `eval_dirty_cases_1` | 45 | `{1: 45}` | 0 | 2 |
| `eval_dirty_cases_2` | 45 | `{1: 45}` | 0 | 6 |
| `eval_dirty_cases_3` | 21 | `{1: 17, 2: 2}` | 2 | 0 |
| `adversarial_codex_3` | 90 | `{1: 84, 2: 3}` | 3 | 3 |
| `adversarial_codex_4` | 50 | `{1: 50}` | 0 | 3 |
| **Total** | **251** | **`{1: 241, 2: 5}`** | **5** | **14** |

Only 5 of 251 rows received a result propagated from another row. Two scored
suites, containing 90 rows, and the 50-row duplicate suite exercised
propagation zero times. Agreement on a singleton means that the clustered path
resolved that row itself; it does not test propagation safety. The empty
directional buckets in section 5 remain an honest account of the run, but Tier
A cannot settle the wiring question on its own.

`data/reference/approved_brand_merges.csv` does not exist. Stage 0a therefore
left all 14 low-margin merge proposals unapplied: 2, 6, 0, 3, and 3 by set.
The Tier A result describes only the no-decisions state. An approved merge
could enlarge a cluster and create propagation that this run never exercised.

## 8. Tier B path agreement

The same unchanged acceptance criterion was applied to
`data/eval/cluster_labels_v1.csv`. This frozen Tier B population contains 1,605
rows and carries `true_location_entity_id`, which adjudicates an entity-id
disagreement directly. A blank truth value was treated as the correct absence
of a resolved entity, matching the Tier B scorer's location contract.

The measurement produced 1,568 location sub-clusters with this histogram:

| sub-cluster size | number of sub-clusters | rows represented |
|---:|---:|---:|
| 1 | 1,531 | 1,531 |
| 2 | 37 | 74 |

No sub-cluster exceeded two rows. The clustered path resolved one
representative in each sub-cluster and propagated results to **37 rows**. Thus
74 rows occupied multi-row sub-clusters, while 1,531 rows remained singletons.
Stage 0a also vetoed 43 low-margin merge proposals because the decisions file
remained absent.

The paths agreed on both entity id and confidence for 1,544 of 1,605 rows.
That blended figure is descriptive only. The unchanged directional buckets
decide the gate:

1. **Clustered path right, row path wrong — 1 row:** `R01509`.
2. **Clustered path wrong, row path right — 60 rows:**

   ```text
   R00034 R00041 R00042 R00043 R00056 R00057 R00288 R00289 R00307 R00315
   R00342 R00346 R00349 R00350 R00354 R00357 R00362 R00363 R00417 R00418
   R00429 R00430 R00438 R00444 R00445 R00448 R00453 R00454 R00459 R00460
   R00474 R00475 R00479 R00480 R00563 R00564 R00565 R00567 R00730 R00731
   R00782 R00783 R00840 R00841 R00910 R00915 R00931 R00971 R00974 R01017
   R01018 R01020 R01022 R01033 R01034 R01071 R01073 R01080 R01229 R01236
   ```

3. **Both wrong, or the label does not adjudicate — 0 rows:** none.

For all 60 harmful disagreements, the row path returned the labelled entity at
`HIGH`, while the clustered path returned no entity at `REVIEW`. The single
beneficial disagreement moved `R01509` from an incorrect `HIGH` entity to the
labelled absence of an entity at `REVIEW`. The harmful bucket is non-empty, so
the pre-registered zero-tolerance criterion fails and blocks wiring.

The 37 propagated row ids were:

```text
R00041 R00043 R00057 R00289 R00342 R00346 R00350 R00357 R00363 R00418
R00430 R00445 R00448 R00454 R00460 R00475 R00480 R00563 R00565 R00567
R00731 R00783 R00839 R00841 R00931 R00929 R00974 R00981 R01018 R01022
R01034 R01073 R01081 R01602 R01605 R01236 R01565
```

## 9. Recommendation

**Do not wire the clustered path. Tier A does not decide the question, and
Tier B fails the unchanged criterion with 60 harmful disagreements.**

A future approval would require a separate task to diagnose and correct the
multi-row sub-cluster behavior, followed by a clean Tier B rerun in which the
harmful bucket is empty. If reviewer decisions later populate
`approved_brand_merges.csv`, that exact decided configuration must also clear
the same gate because approved merges can change the clusters. This record
makes no performance claim.

## 10. Repository effect

This measurement changed no code, evaluation label, scorer, source data,
generated output, call site, or prior `EVAL.md` row. It therefore adds no
scoreboard row: this was a path-agreement investigation, not a build session.

**Post-measurement validation:** pytest passed `803 passed, 62 warnings in
112.29s`. The four scored Tier A suites passed `45/45`, `45/45`, `21/21`, and
`90/90`, for `201/201`. These gates show that the investigation left no
executable residue; they are not evidence for clustered-path safety.

**Tier B extension gates:** before the extension, pytest passed `803 passed,
62 warnings in 110.30s`, and the four Tier A suites passed `45/45`, `45/45`,
`21/21`, and `90/90`. After the extension, pytest passed `803 passed, 62
warnings in 108.75s`, and the same suites again passed `45/45`, `45/45`,
`21/21`, and `90/90`. The Tier B probe and its full output remained in the
scratch directory. This extension changed no executable or generated
repository file and therefore adds no scoreboard row.
