# TASK 10 — measure row-path versus clustered-path agreement

**Date:** 2026-09-16
**Status:** measurement complete; recommend owner approval for a separate
wiring task.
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

## 7. Recommendation

**Recommend that the owner approve wiring the clustered path in a separate
task, because it caused zero harmful disagreements across the 201
authoritative rows and the duplicate-inclusive 251-row run; do not change a
call site until that approval arrives.**

This recommendation is limited to correctness on the instrument's synthetic
population. It makes no performance claim and does not use the ordinary Tier A
gate as evidence for clustered-path safety.

## 8. Repository effect

This measurement changed no code, evaluation label, scorer, source data,
generated output, call site, or prior `EVAL.md` row. It therefore adds no
scoreboard row: this was a path-agreement investigation, not a build session.

**Post-measurement validation:** pytest passed `803 passed, 62 warnings in
112.29s`. The four scored Tier A suites passed `45/45`, `45/45`, `21/21`, and
`90/90`, for `201/201`. These gates show that the investigation left no
executable residue; they are not evidence for clustered-path safety.
