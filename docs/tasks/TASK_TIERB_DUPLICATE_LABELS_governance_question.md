# Tier B duplicate-identity labels — governance decision

**Status: DECIDED 2026-08-28 — Option 3. See §10.** The document is kept in
its original interrogative form below, including the options that were not
chosen, because a decision record that deletes the alternatives cannot be
audited. It was written before the decision, as the write-up of a question
raised by the read-only duplicate-registry identity audit (2026-08-28); at that
time nothing in `data/eval/`, `EVAL.md`, `src/`, or `data/reference/` had been
changed.

**The question, in one sentence:** four frozen Tier B label rows demand that the
resolver distinguish two registry entities that are identical after
normalization, and the owner needs to decide whether the labels stay as they
are, are corrected, or the four rows stop bearing location truth.

**Decision owner:** Divyam Sharma, repository author and label owner.
**Protected files involved:** `data/eval/cluster_labels_v1.csv` (Rule 2 /
Rule 5), and `EVAL.md` if a block break follows.

---

## 1. The four rows

From `data/eval/cluster_labels_v1.csv`. All four are `source=registry_derived`.

| row_id | entered_name | entered_address | true_location_entity_id |
|---|---|---|---|
| R00838 | `SPECTRUM MANAGEMENT, LLC.` | `1220 12TH ST SE STE 280` | `B03eb737e359f` |
| R00839 | `SPECTRUM MANAGEMENT, LLC.` | `1220 12th ST SE STE 280` | `B03eb737e359f-2` |
| R00980 | `TECH ANALYSIS INC` | `3018 26TH ST NE` | `Bcce394157b91` |
| R00981 | `Tech Analysis, Inc.` | `3018 26th Street NE` | `D4fcd3afc2eb3` |

Within each pair the two rows differ **only** in letter case and in
`ST` vs `Street`. The truth ids differ.

## 2. Why they cannot be satisfied

The four cited registry rows, with the pipeline's own normalized forms
(**MEASURED**, `normalize_name` and `standardize_address(parse_address(...))`
run against `data/reference/dc_businesses.csv`):

| entity_id | registered_name | business_type | normalized name | standardized address |
|---|---|---|---|---|
| `B03eb737e359f` | `SPECTRUM MANAGEMENT, LLC.` | General Service and Repair | `SPECTRUM MANAGEMENT LLC` | `1220 12TH ST SE, STE 280, WASHINGTON, DC` |
| `B03eb737e359f-2` | `SPECTRUM MANAGEMENT, LLC.` | General Service and Repair | `SPECTRUM MANAGEMENT LLC` | `1220 12TH ST SE, STE 280, WASHINGTON, DC` |
| `Bcce394157b91` | `TECH ANALYSIS INC` | General Business | `TECH ANALYSIS INC` | `3018 26TH ST NE, WASHINGTON, DC` |
| `D4fcd3afc2eb3` | `Tech Analysis, Inc.` | Certified Business Enterprise (DSLBD) | `TECH ANALYSIS INC` | `3018 26TH ST NE, WASHINGTON, DC` |

Each pair is **byte-identical on both keys the resolver uses**. The distinctions
the labels rely on — case, `ST`/`Street`, punctuation — are exactly what the
normalizers exist to erase. No complaint text can carry evidence that separates
them, because there is no such evidence in the registry either.

**The SPECTRUM pair is a build-time near-duplicate, not a hash accident.**
`src/entity_ids.py` keys ids on `(registered_name, address_line1)` after
upper-casing and whitespace collapse, so `12TH` and `12th` hash to the same base
id and the second row takes a `-2` suffix. That module's own docstring states
the design decision: *"A collision means two rows share a name and an address,
i.e. the same premises licensed twice. They are kept as distinct rows, never
merged."* These are the only two `-N` ids in the 18,048-row registry.
**MEASURED**, read from source.

**A stability risk specific to R00839.** `assign_entity_ids` warns that a *new*
colliding row sorting ahead of an existing one takes the base id and bumps the
existing row to `-2`. A label pinned to `B03eb737e359f-2` is therefore pinned to
a suffix whose owner a future BBL refresh could reassign, silently. Every other
label in the file cites a content-stable id; this one does not.

**The TECH ANALYSIS pair is cross-source.** `Bcce394157b91` comes from BBL,
`D4fcd3afc2eb3` from DSLBD. The prefix keeps their ids apart, so no collision
suffix appears, but the two rows describe one business from two registries.
That "one business" reading is **INFERRED** from name, address, and licence
category — not verified against corporate records.

## 3. What the pipeline does today

**MEASURED**, through `process_complaints` on the four entered strings:

| row | entity_id | confidence | suggested_entity_id | resolution_notes | alt_score_2 |
|---|---|---|---|---|---|
| R00838 | *(blank)* | REVIEW | *(none)* | *(blank)* | 100.0 |
| R00839 | *(blank)* | REVIEW | *(none)* | *(blank)* | 100.0 |
| R00980 | *(blank)* | REVIEW | *(none)* | *(blank)* | 100.0 |
| R00981 | *(blank)* | REVIEW | *(none)* | *(blank)* | 100.0 |

Two candidates, both scoring 100.0, indistinguishable after normalization on
name and address. The resolver declines. **This is the correct behavior** — it
is what every safety net in the codebase is built to produce when the evidence
cannot separate two candidates. The labels score it as four errors.

All four sit in their home brand cluster (`BRAND_SPECTRUM`,
`BRAND_TECH ANALYSIS`), so all four are judged by `location()` and all four are
counted wrong. The brand tier is unaffected.

## 4. The options, measured

Baseline Tier B location accuracy is **90.72% of 1,594**
(`registry_derived` 91.84%). Both Tier B runs behind these numbers pass the
scorer's `--determinism-check` against independent re-runs.

| # | Option | Location accuracy | Protected-file cost |
|---|---|---|---|
| **1** | **Do nothing.** Labels stand; the four rows stay permanently wrong. | 90.72% (unchanged) | none |
| **2** | **Collapse the labels** onto one canonical id per pair, *and* extend `approved_entity_group_mapping.csv` with the two groups. | **90.97%** (all four correct) | label edit + Rule 5 block break + mapping edit |
| **3** | **Blank `true_location_entity_id`** on all four rows. | **90.97%** (all four correct) | label edit + Rule 5 block break |
| **4** | **Deduplicate the registry** so only one row per business survives. | not measured | out of scope — see §6 |

Two things worth reading carefully in that table.

**Options 2 and 3 land on the identical number.** `location()` compares
`got == expected` on stripped strings, so a blank truth scores *correct* against
the pipeline's blank output, and the denominator does not shrink — it stays
1,594 either way. **MEASURED**, by re-scoring the frozen output with the four
truths blanked: 90.72% → **90.97%**, `registry_derived` 91.84% → **92.11%**.

**Option 2 costs strictly more than Option 3 for the same result.** It needs the
mapping expansion as well as the label edit, and the mapping expansion is the
only reason the duplicate audit's recommendation touches frozen labels at all.
Without those two groups, a 26-group mapping expansion moves **0 of 1,605
Tier B rows and 0 of 486 corpus rows** — MEASURED — so the governance question
is separable from the duplicate work entirely, not a prerequisite for it.

**The whole question is worth 0.25 percentage points of one metric.** That is
the honest scale. It is being written up because a frozen label that no
implementation can ever satisfy is a governance defect regardless of its
weight, not because the number matters.

## 5. Recommendation

**Option 3 — blank `true_location_entity_id` on R00838, R00839, R00980, and
R00981, keeping `true_brand_id` and every other field unchanged.**

Three reasons, in order of weight.

1. **It states something true.** A blank location truth asserts *"the evidence
   does not determine which registry row this complaint names."* For these four
   rows that is a fact about the registry, not a concession about the resolver.
   This is the same instinct as the C122 correction, which replaced a wrong
   assertion with blank/REVIEW on the ground that genuine ambiguity is what the
   row actually contains — see `TASK_C122_governance_decision.md`.
2. **It asserts nothing the audit could not verify.** Option 2 requires
   declaring that `Bcce394157b91` and `D4fcd3afc2eb3` are one business. The
   audit tagged that INFERRED from name, address, and licence category. A frozen
   label should not encode an unverified corporate-identity claim; a blank
   encodes only what is observable.
3. **It removes the `-N` suffix dependency.** R00839 is the only label in the
   file pinned to a collision suffix whose owner a rebuild can reassign (§2).

The direction that makes this *uncomfortable*, stated plainly rather than
argued away: blanking makes an eval row stop testing something. Four rows that
currently record "the registry contains duplicates and the pipeline cannot see
past them" would stop recording it. If that signal is worth keeping, **Option 1
is the honest way to keep it** — leave the labels red, and let them stand as the
eval's memory of a registry defect. Option 1 is a defensible answer to this
question and costs nothing to choose.

**What is not defensible is choosing Option 2 for the metric.** It buys the same
0.25 points as Option 3 while additionally asserting a business merge nobody
verified.

## 6. What is explicitly not being proposed

- **No `src/` change.** The audit measured the resolver reaching the tie branch
  on 48 of 51 duplicate names and declining every time, correctly, because the
  categorical evidence is identical on both sides. There is no code fix here and
  none should be attempted.
- **No registry deduplication (Option 4).** `cluster_labels_v1.csv` cites 4
  key-B ids and 70 review-queue ids in `true_location_entity_id`; collapsing
  rows in the reference build would invalidate them wholesale, and
  `build_reference_from_bbl.py` is append-only (INHERITED from
  `DIAGNOSIS_FAILURE_CATALOGUE` #7; not re-run). Far larger blast radius than
  the problem.
- **No change to the 26 label-safe duplicate groups.** They are independent of
  this decision and move nothing measurable either way.

## 7. If Option 2 or 3 is chosen — the required procedure

1. Owner grants explicit, written authorization to edit
   `data/eval/cluster_labels_v1.csv`, naming the four row_ids and the exact
   field change. The `OAG_EVAL_EDIT_AUTHORISED=1` grant is per-session and does
   not carry forward (scoreboard row 29's note).
2. `EVAL.md` **starts a new block** with the reason. Rule 5 is explicit that
   regenerating a label set invalidates every scoreboard row above it, and
   `EVAL.md` Block 6 is the precedent: the C122 label correction opened a new
   block rather than being folded into the one above.
3. The pre-edit copy of the label file is scored and held outside the repository
   so both forms are on the record, as Block 6 / row 40 did.
4. Tier B is re-run and re-scored under the corrected labels, with the
   `--determinism-check` gate, and the per-row diff is recorded (Rule 4).
5. Tier A is unaffected — it shares no rows with `cluster_labels_v1.csv` — but
   is re-run and reported anyway (Rule 1).

## 8. Reproduction

```bash
cd <repo>

# §2 — normalized forms of the four cited registry rows
PYTHONPATH=. .venv/bin/python -c "
import pandas as pd
from src.clean_names import normalize_name
from src.clean_addresses import parse_address, standardize_address
ref = pd.read_csv('data/reference/dc_businesses.csv', dtype=str).fillna('')
ids = ['B03eb737e359f','B03eb737e359f-2','Bcce394157b91','D4fcd3afc2eb3']
for _, r in ref[ref.entity_id.isin(ids)].iterrows():
    print(r.entity_id, '|', normalize_name(r.registered_name), '|',
          standardize_address(parse_address(r.address_line1)))"

# §3 — the pipeline's current verdict on the four entered strings
#      (build the four-row frame from the label file, run process_complaints)

# §4 — the blank-label counterfactual, scored with the frozen scorer unchanged
#      load() the existing Tier B output, blank true_location_entity_id on the
#      four row_ids, and call location() again: 90.72% -> 90.97% of 1594.
```

Full measurement context: the read-only duplicate-registry identity audit,
2026-08-28. That audit made no repository change; this document is its only
repository artefact.

## 9. Rule compliance for this document

No `src/`, `tests/`, `data/`, or `scripts/` file changed, and **no scoreboard
row is appended** — the owner scoped the underlying audit read-only and no
`EVAL.md` authorization has been given. Scoreboard row 37 is the precedent for a
read-only diagnosis that nonetheless earned a row, and row 29 records that rows
20 and `EVAL.md:1208` genuinely disagree about whether such a session should get
one. Flagged here rather than decided: if the owner wants this on the record,
row 37 is the shape it should take.


---

## 10. Resolution — 2026-08-28

**Decision: Option 3.** The owner, Divyam Sharma, repository author and label
owner, read this document and instructed: *"blank the four labels."* The
authorization was given in-session and confirmed before any protected file was
touched.

`data/eval/cluster_labels_v1.csv` now carries a blank `true_location_entity_id`
on R00838, R00839, R00980, and R00981. `true_brand_id`, `entered_name`,
`entered_address`, and `source` are unchanged on all four, and no other row or
column moved.

Recorded in `EVAL.md` **Block 7 / scoreboard row 46**, which opens a new block
per Rule 5. Measured outcome, with both directions apart:

- **Location accuracy 90.72% → 90.97% of 1,594** (`registry_derived`
  91.84% → 92.11%; `synthetic` 73.47% unchanged). Four rows move wrong →
  correct; none moves the other way.
- **Every brand-tier number unchanged** (0.47% / 0.98% / 98.03% / 9), because
  `true_brand_id` was not touched.
- **No pipeline output changed.** One clustered output file was scored twice,
  once under each form of the label file, so the delta is the labels alone.
- **Tier A 201/201** and **pytest 533 passed**, re-run after the edit.
- **One health signal's population moved and is reported, not absorbed:**
  `brand_only_attach` selects blank-location rows, so its denominator goes
  **98 → 102** at an unchanged 100.00% rate. The four rows are not
  address-less, so that bucket now includes four rows that do not match its
  documented shape.

The pre-edit label file was copied outside the repository before the edit and
scored first — `sha256 85ce987a0af52d842de9693814be4330f087b13812de72c7e59e9592681f2d77` —
so both forms are on the record, as Block 6 did for C122.

**What Option 3 gives up, restated here so it is not lost:** four rows stop
testing something. §5 named this as the honest cost and named Option 1 as the
defensible way to avoid it. The finding those rows encoded — that the registry
contains duplicate identities the resolver cannot see past — survives in §2 of
this document, in row 46's notes, and in the 2026-08-28 audit.
