# Task INSTR-1 — Record why each Stage 0a merge happened

**This task changes no cluster assignment.** It is a measurement pass. If your
diff alters a single `brand_cluster` or `sub_cluster` value, the diff is wrong —
see "Verification, Step 0".

Read `EVAL.md` Rules 1 and 2 before starting. Rule 2 in particular: you may run
evaluations, you may not edit them. That includes `data/eval/*.csv`,
`scripts/eval_against_labels.py`, `scripts/score_clusters.py`,
`scripts/eval_path_agreement.py`, and every scoreboard row above yours.

---

## Outcome

Stage 0a merges two names into one brand cluster and keeps no record of why. The
decision is irreversible (`src/clustering.py:280` — `if cand in stem_to_brand:
continue`) and the evidence that produced it is discarded at the end of the
loop.

After this task, every merge Stage 0a performs carries a structured record of
the evidence that carried it, and a diagnostic script reports the distribution
of that evidence over a labelled corpus.

**The deliverable is the distribution, not the code.** The code exists to
produce a number that answers one question: *if we demoted ambiguous merges to
human-reviewed suggestions instead of applying them, how many merges would that
affect?* If the answer is 2%, a three-valued merge policy is nearly free. If it
is 30%, the review queue swallows the Tier C saving and the policy needs
rethinking. Nobody currently knows, and the follow-on design cannot be scoped
until someone does.

---

## The two merge sites

This is the part most likely to be got wrong, so it comes first.

Stage 0a merges at **two** places, not one. They have different mechanisms,
different failure modes, and only one of them is visible as a decision.

### Site 1 — stem collapse (`src/clustering.py:235`)

```python
stem_counts = Counter(item["stem_name"] for item in processed_records)
```

`extract_stem` drops every token in `_CORPORATE_SUFFIXES` (line 84). When two
different normalized names produce the same stem, they become **one key in
`stem_counts`** and are thereafter the same entity to the rest of Stage 0a.

No score is computed. No candidate loop runs. No threshold is consulted. The
merge is a side effect of dictionary construction.

Measured (`extract_stem(normalize_name(x))`, this repo, commit `fa34800`):

| Input A | Stem A | Input B | Stem B | Same stem |
|---|---|---|---|---|
| `ACME HOLDINGS` | `ACME` | `ACME` | `ACME` | **yes** |
| `CVS PHARMACY` | `CVS` | `CVS` | `CVS` | **yes** |

Both collapse identically. The first is a parent company merged with its
operating entity — a wrong merge, and exactly the `T-MOBILE LEASING` shape. The
second is a chain merged with its own trade name — a correct merge, and one the
project wants. **Same mechanism, opposite correctness, zero evidence recorded
either way.**

`_CORPORATE_SUFFIXES` is one flat set holding three different kinds of token:

- **legal form** — `INC`, `INCORPORATED`, `LLC`, `LLP`, `LP`, `CO`, `CORP`,
  `CORPORATION`, `COMPANY`, `LTD`, `LIMITED`, `PC`, `PLLC`. Filing artifacts.
  Dropping them is nearly always right.
- **structure marker** — `GROUP`, `HOLDINGS`, `ENTERPRISES`, `ENTERPRISE`,
  `MANAGEMENT`, `PROPERTIES`, `PROPERTY`, `ASSOCIATES`, `PARTNERS`,
  `SOLUTIONS`, `SYSTEMS`, `SERVICES`, `SERVICE`, `INTERNATIONAL`, `GLOBAL`.
  These distinguish a parent from an operating entity. Dropping them is the
  wrong-merge generator.
- **trade descriptor** — `USA`, `STORE`, `STORES`, `PHARMACY`, `PHARMACIES`.
  Usually safe; `CVS PHARMACY` depends on it.

This task **classifies** those three groups. It does not change
`_CORPORATE_SUFFIXES` or `extract_stem` — see Constraints.

### Site 2 — candidate admission (`src/clustering.py:279-328`)

Two *different* stems merged by score. All four scores, `shared_distinctive`
and `is_prefix_match` are already computed as locals by the time line 327
decides. Recording them is plumbing.

**A pair reaching Site 2 has by definition not collapsed at Site 1.** Do not
write a Site 2 classifier that tries to detect suffix collapse; it cannot fire
there. Suffix evidence belongs to Site 1 records only.

---

## Measured baseline — do not re-derive

Measured on `fa34800` via `rapidfuzz.fuzz` against `extract_stem`ed forms. These
are the numbers your test pins must reproduce. If yours differ, stop and report
it rather than adjusting the pin.

| Pair (stems) | `ratio` | `token_sort` | `compact` | `WRatio` | max | ≥85 |
|---|---:|---:|---:|---:|---:|---|
| `STARBUCKS COFFEE` / `STARBUCKS` | 72.0 | 72.0 | 75.0 | **90.0** | 90.0 | WRatio only |
| `T-MOBILE LEASING` / `T-MOBILE` | 66.7 | 66.7 | 69.6 | **90.0** | 90.0 | WRatio only |
| `EL CAMINO DC` / `EL CAMINO` | 85.7 | 85.7 | 88.9 | 95.0 | 95.0 | all four |
| `HAKI CONSULTING` / `HARIKA CONSULTING` | 87.5 | 87.5 | 86.7 | 87.5 | 87.5 | all four |

Read the first two rows together. `STARBUCKS COFFEE`/`STARBUCKS` **must merge**
and `T-MOBILE LEASING`/`T-MOBILE` **must split** (`EVAL.md`, Tier B frozen
labels). Their score vectors are near-identical and both are carried by WRatio
alone. **No threshold on these four numbers separates them.** That is not a
tuning failure to be fixed later in this task; it is the finding, and it is why
the follow-on design routes this band to a human instead of to a better
constant.

Rows three and four are the other two known must-split pairs. Both clear the
floor on all four scores, and both sit in a narrow band above it — max 95.0 and
87.5 against a floor of 85.0.

---

## Design — settled, do not redesign

### API shape

`cluster_records` gains one optional keyword-only parameter:

```python
def cluster_records(
    records: list[dict],
    wratio_floor: float = 85.0,
    min_shared_trigrams: int = 2,
    *,
    merge_log: list[dict] | None = None,
) -> list[dict]:
```

When `merge_log` is `None` (the default), the function behaves exactly as
today and does no extra work beyond the `is not None` checks. When a list is
passed, evidence dicts are appended to it.

This is the same pattern as scoreboard rows 9-12 (optional keyword-only param,
caller may omit). It keeps `src/pipeline.py:489` — `cluster_records(records)` —
**unmodified**, which is a hard requirement.

Do not return a tuple. Do not use a module-level accumulator.

### Site 1 record

One record per stem that received contributions from **two or more distinct
normalized names**. Stems with a single contributing name did not merge and
must not be logged.

```python
{
    "site": "stem_collapse",
    "stem": "ACME",
    "contributing_names": ["ACME", "ACME HOLDINGS"],   # sorted, deduped
    "dropped_tokens": ["HOLDINGS"],                     # sorted, deduped
    "dropped_classes": ["structure_marker"],            # sorted, deduped
    "record_count": 7,
}
```

`dropped_tokens` is the union, across contributing names, of tokens
`extract_stem` removed. `extract_stem` drops two things — tokens in
`_CORPORATE_SUFFIXES`, and non-leading pure digits (line 87). Classify digits as
`store_number`; classify suffix tokens by the three-way split above.

`contributing_names` must be sorted and deduped for determinism.

### Site 2 record

One record per admitted merge, appended at the moment of assignment
(line 328) — **not** for candidates that were rejected.

```python
{
    "site": "candidate_admission",
    "seed_stem": "STARBUCKS",
    "cand_stem": "STARBUCKS COFFEE",
    "brand_id": "BRAND_STARBUCKS",
    "ratio": 72.0,
    "token_sort": 72.0,
    "compact_sim": 75.0,
    "wratio": 90.0,
    "max_score": 90.0,
    "margin": 5.0,                        # max_score - wratio_floor
    "shared_distinctive": ["STARBUCKS"],  # sorted; the seed_dist & cand_dist set
    "precondition_via": "shared_distinctive|prefix_match|compact_sim",
    "carried_by": ["wratio"],             # every score that is >= floor, sorted
    "containment_only": True,
    "address_relation": "not_applicable",
    "seed_record_count": 12,
    "cand_record_count": 3,
}
```

`precondition_via` records which arm of the line 315 gate was satisfied. When
more than one holds, record all, joined by `|` in the fixed order shown.

### The four classifiers — exact predicates

Ambiguity here produces a plausible-looking distribution that means nothing, so
these are stated as predicates, not descriptions.

**1. `containment_only`** (Site 2 only)

```
wratio >= wratio_floor
and ratio < wratio_floor
and token_sort < wratio_floor
and compact_sim < wratio_floor
```

True exactly when WRatio's partial/containment logic alone carried the merge.
Pins: both `STARBUCKS COFFEE`/`STARBUCKS` and `T-MOBILE LEASING`/`T-MOBILE`
must return `True`. Both. A classifier that returns `True` only for the wrong
merge has been fitted to the answer and is useless.

**2. `margin`** (Site 2 only)

`max_score - wratio_floor`, a float, recorded raw. **Do not bucket it and do not
apply a cutoff in this task** — the whole point is to see the distribution
before choosing a band. Report it as a histogram in the diagnostic output.

**3. `dropped_classes`** (Site 1 only)

Classify each dropped token against the three-way split of
`_CORPORATE_SUFFIXES` given above, plus `store_number` for digits. Every token
in `_CORPORATE_SUFFIXES` must fall into exactly one of `legal_form`,
`structure_marker`, `trade_descriptor` — the three lists in this brief are
exhaustive over that set. Assert that at import time so a future edit to
`_CORPORATE_SUFFIXES` fails loudly instead of silently classifying as unknown.

**4. `address_relation`** (Site 2 only) — three-valued, and read the rationale

```
not_applicable  if either side has 0 parseable addresses,
                or either side has >= 2 distinct parseable addresses
conflict        if both sides have exactly 1 distinct parseable address
                and they differ
compatible      if both sides have exactly 1 distinct parseable address
                and they are equal
```

**Why three-valued rather than boolean.** Stage 0a compares *stems*; addresses
live on *records*; one stem maps to many records. "Do the addresses conflict"
has no answer until someone picks an aggregation, and the obvious choices are
both wrong:

- *any-difference-is-conflict* flags every legitimate chain merge, since a real
  chain has many addresses by definition. It would fire on every Starbucks pair
  in the corpus.
- *all-must-agree* is the same rule stated backwards and fails the same way.

The signal is only informative in the single-location-versus-single-location
case — which is precisely the `MARIA'S CAFE` shape that motivates it (two
unrelated businesses, identical name, different addresses, `TASK_B` §5). When
either side is multi-location, address genuinely carries no evidence about the
merge, and recording `not_applicable` says so honestly instead of manufacturing
a boolean.

Use `standardized_address` for the comparison and count only records where
`is_blank_addr` is `False`. Both fields already exist on the processed records
(lines 216, 225).

---

## Rejected alternatives — read before "improving" the design

**Rejected: log rejected candidates too.** Tempting, and it would show what the
gates are excluding. But the candidate loop visits every trigram neighbour, so
the log would be dominated by obvious non-matches and the file would be large
enough to change how the diagnostic is run. The follow-on question is about
merges that *happened*; missed merges are already measured by Tier B's
missed-merge rate. Out of scope.

**Rejected: compute a single "confidence" number per merge.** It would collapse
the very distinctions the task exists to measure, and `EVAL.md` Rule 3 forbids
blended scores for the same reason. Record the components.

**Rejected: split `_CORPORATE_SUFFIXES` in `src/clustering.py` for real.** That
changes `extract_stem`, which changes stems, which changes clusters, which
breaks the byte-identical gate and makes this a behavior change. The three
classification lists are **additive, read-only, and consumed only by the
instrumentation.** Whether to act on them is the follow-on task's decision.

**Rejected: emit the evidence through the returned records.** Merge evidence is
per stem-pair, not per row; forcing it into row dicts would either duplicate it
across every member or require a synthetic row. It also changes the shape of
`cluster_records`' return value, which `src/pipeline.py` consumes.

---

## Change 1 — `src/clustering.py`

Additive only. Three edits:

1. Module-level: the three classification frozensets (`_LEGAL_FORM_SUFFIXES`,
   `_STRUCTURE_MARKER_SUFFIXES`, `_TRADE_DESCRIPTOR_SUFFIXES`) and the
   exhaustiveness assertion over `_CORPORATE_SUFFIXES`.
2. A pure helper, `classify_dropped_token(token: str) -> str`, returning one of
   `legal_form` / `structure_marker` / `trade_descriptor` / `store_number`.
3. `cluster_records`: the `merge_log` parameter, a Site 1 pass after line 235,
   and a Site 2 append at line 328.

Site 1 needs the map from stem to contributing normalized names. Build it in the
same loop that builds `stem_counts` rather than adding a second pass.

Guard every append with `if merge_log is not None:`. When it is `None` the
function must do no extra allocation — in particular, do not build the
stem-to-names map unconditionally.

**Emission order must be deterministic**: all Site 1 records first, sorted by
stem; then Site 2 records in the order the candidate loop assigns them, which is
already deterministic (`distinct_stems` is explicitly sorted at line 239, and
`candidate_counts` is iterated as a `Counter` built in that order). Do not sort
Site 2 records — that would hide an ordering bug rather than expose it.

## Change 2 — `scripts/diagnose_merge_evidence.py`

Named to match `diagnose_cvs_regression.py` and `diagnose_generic_phrases.py`.
It is a **diagnostic, not a scorer** — it must not import or modify anything in
the Tier A/Tier B scoring path.

```
PYTHONPATH=. .venv/bin/python scripts/diagnose_merge_evidence.py \
    --input data/eval/cluster_labels_v1.csv
```

Writes a per-merge CSV to `output/merge_evidence_<input-stem>.csv` and prints a
summary to stdout. `output/` is regenerable scratch — nothing there is a source
of truth, so the CSV is an artifact, and the numbers that matter go into
`EVAL.md`.

Summary must report, separately for each site:

- total merges recorded, and how many distinct names/stems they absorbed
- Site 1: counts by `dropped_classes`, with `structure_marker` broken out
  separately — that is the wrong-merge-suspect bucket
- Site 2: count and share where `containment_only` is `True`
- Site 2: histogram of `margin` in 1-point buckets from 0 to 15, plus a tail
  bucket
- Site 2: counts by `address_relation`
- Site 2: counts by `precondition_via`
- **the headline**: share of all Site 2 merges where `containment_only` is true
  **or** `margin <= 4.0` **or** `address_relation == "conflict"`, and the same
  share for Site 1 merges touching a `structure_marker`

That last line is the number the follow-on design needs. Report the three Site 2
conditions' overlap too — they are not disjoint, and a naive sum overstates the
band.

## Change 3 — tests

New file `tests/test_merge_evidence.py`. Six pins, all unit tests on the
classifiers and on `cluster_records` with a small hand-built record list. None
of them read `data/eval/`.

| # | Case | Must assert |
|---|---|---|
| 1 | `ACME HOLDINGS` + `ACME` | one Site 1 record; `dropped_tokens == ["HOLDINGS"]`; `dropped_classes == ["structure_marker"]`; **no** Site 2 record for the pair |
| 2 | `CVS PHARMACY` + `CVS` | one Site 1 record; `dropped_classes == ["trade_descriptor"]` — proves a flagged merge is not the same as a wrong merge |
| 3 | `STARBUCKS COFFEE` + `STARBUCKS` | Site 2; `containment_only is True`; scores match the baseline table |
| 4 | `T-MOBILE LEASING` + `T-MOBILE` | Site 2; `containment_only is True`; scores match the baseline table |
| 5 | `HAKI CONSULTING` + `HARIKA CONSULTING` | Site 2; `containment_only is False`; `carried_by` holds all four scorers; `margin == 2.5` |
| 6 | two records, same name, different single addresses | `address_relation == "conflict"`; and a third record giving one side a second address flips it to `not_applicable` |

Pins 3 and 4 are the important pair and they must both assert `True`. Pin 2 and
pin 5 exist to prove the classifiers do not simply fire on everything: pin 2 is
a desired merge that gets flagged at Site 1, pin 5 is a wrong merge that
`containment_only` **fails to catch**. Pin 5's failure is expected and correct —
`HAKI`/`HARIKA` is a typo-shaped pair that only the margin signal reaches. Do
not "fix" the classifier to make pin 5 flag; that would be fitting to the
answer.

Also add one test asserting `merge_log=None` leaves output byte-identical to a
call without the parameter.

---

## Verification

Name the input file in every claim. A previous brief reported a byte-identical
check on one file and timings from another, and the two claims silently covered
different data.

**Step 0 — baseline, before touching anything.** Serialize
`cluster_records(records)` output for both
`data/eval/cluster_labels_v1.csv` (1,605 rows) and
`data/synthetic/sample_complaints.csv`. Keep both. This is the gate everything
else rests on.

**Step 1 — byte-identical.** Re-serialize after the change, with and without
`merge_log` passed. All three must match the Step 0 baseline for both files. Any
difference means the instrumentation changed behavior; stop and report.

**Step 2 — Tier A, all five sets.** `scripts/eval_against_labels.py`. Expect
`44/45, 45/45, 21/21, 84/90, 46/50`, unchanged. Tier A does not call
`cluster_records`, so this is flat by construction — run it anyway, per
`EVAL.md` Rule 1.

**Step 3 — Tier B and the determinism gate.** `scripts/score_clusters.py` on
`data/eval/cluster_labels_v1.csv`. All four brand-tier metrics and location
accuracy unchanged. Determinism: two runs, byte-identical, **including the
`merge_log` contents** — that is a new surface and the gate now covers it.

**Step 4 — path agreement.** `scripts/eval_path_agreement.py`. Expect 251/251.

**Step 5 — the measurement.** Run `diagnose_merge_evidence.py` on
`data/eval/cluster_labels_v1.csv` and on
`data/synthetic/sample_complaints.csv`. Report both. The two files differ in
size by roughly an order of magnitude, and `compute_corpus_generic_tokens`'
`min_count=4` floor makes the generic-token classifier weaker on the smaller
one — so a materially different ambiguous-band share between the two files is
itself a finding worth stating, not an inconsistency to reconcile.

**Step 6 — tests.** Full suite. 398 passing before this task; expect 398 plus
your new ones, with none removed or rewritten.

---

## Done when

1. `cluster_records` accepts `merge_log`; `src/pipeline.py` is unmodified.
2. Step 1 byte-identical passes on both named files.
3. Tier A, Tier B, path agreement and the determinism gate are all unchanged.
4. All six pins pass, with 3 and 4 both asserting `containment_only is True`.
5. `diagnose_merge_evidence.py` runs on both files and its summary is recorded.
6. A new scoreboard row exists in `EVAL.md` carrying the headline share, with an
   investigation note holding the full distribution. No row above yours edited.
7. No file under `data/eval/` and no eval scorer has been modified.

---

## Constraints

- **Do not change any cluster assignment.** This is the whole task. If Step 1
  fails, the answer is never to update the baseline.
- Do not modify `_CORPORATE_SUFFIXES`, `_GENERIC_WORDS`, `_INDUSTRY_NOUNS`,
  `_STOP_WORDS`, `extract_stem`, `get_distinctive_tokens`,
  `compute_corpus_generic_tokens`, or any value in `src/config.py`.
- Do not change `src/pipeline.py`, `src/suggestions.py`, or `src/disambiguate.py`.
- Do not add a threshold, flag, or cutoff that changes merge behavior. The only
  new parameter is `merge_log`, and it is inert by default.
- Do not implement Apply/Suggest/Split. This task measures; it does not act.
- `EVAL.md` Rule 2 — you may run evals, you may not edit them.
- Preserve determinism, including in `merge_log` ordering.
- **Report what you measure.** Every number in this brief was measured on
  `fa34800` and is reproducible. If one of yours disagrees, say so with the
  output rather than adjusting the claim.

---

## What this brief does not decide

- **The veto band's final cutoffs.** `margin <= 4.0` appears in the summary as a
  reporting convenience, chosen because it is the smallest band containing both
  remaining must-split pairs (max 95.0 and 87.5 against a floor of 85.0). It is
  not a proposed threshold and must not be described as one.

  > **Corrected on execution (2026-08-15).** That justification is wrong.
  > `EL CAMINO DC` at max 95.0 has margin **10.0** and falls outside a 4.0
  > band; only `HAKI CONSULTING` (2.5) is inside. A band holding both would be
  > `margin <= 10.0`, covering 90.09% of admissions on its own. `4.0` stands as
  > a bare reporting convenience with no principled basis. See `EVAL.md`,
  > "Investigation notes — Stage 0a merge evidence".
- **Whether `_CORPORATE_SUFFIXES` should actually be split** in production.
- **The three-valued merge output**, the suggestion queue schema, and how
  approved suggestions feed back in. The existing
  `entity_group_review_queue_20260728.csv` →
  `approved_entity_group_mapping.csv` pattern is the intended model, but
  designing it is the follow-on task and depends on this one's numbers.
- **`TASK_B` §5's sanctioned brand-level wrong merge.** Still requires explicit
  re-affirmation or removal; this task gives it evidence, not a decision.
- **Brand granularity** (`ROADMAP.md`, Closed) and Stage 0a brand keys absorbing
  descriptors (`BRAND_STARBUCKS NEAR UNION STATION`). Both out of scope.

---

## Notes from how the last briefs were deployed

PERF-1, PERF-5 and CLUSTER-1 all held scope — every commit touched only the
named files. Keep that. Three carried forward, plus one specific to this task:

1. **PERF-1 projected numbers for things it had not measured and was ~2× wrong.**
   Everything in this brief's baseline table was measured directly. A materially
   different result means you deviated, and is worth stopping over.
2. **PERF-1 declared a verification step unnecessary on unmeasured grounds.** If
   you think a step here is redundant, run it and say so with the output.
3. **CLUSTER-1 was warned not to delete a test whose premise had vanished.** The
   equivalent trap here is pin 5: it asserts that `containment_only` **fails**
   to catch a known wrong merge. That will look like a bug. It is not. Leave it.
4. **Specific to this task:** the byte-identical gate proves you did not change
   clustering. It proves nothing about whether the *measurements* are right, and
   there is no test that catches a subtly wrong predicate — you would get a
   plausible distribution and never find out. The six pins are the only defence.
   If one of them is inconvenient to satisfy, that is a signal about the
   implementation, not about the pin.
