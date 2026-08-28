# Adjudication — the `zip` disagreement on GRPd7bc1ae40808 (CVS#1338)

Date: 2026-08-28. Accompanies scoreboard row 49.

## The question

`scripts/build_approved_entity_group_mapping.py` has never compared the
registry's `zip` column. A hard zip gate was written and reverted on
2026-08-28 (scoreboard row 48) because it refuses `GRPd7bc1ae40808` — the
`CVS#1338` / `CVS/pharmacy #1338` pair at 661 Pennsylvania Ave SE that this
whole approved-mapping mechanism was built to resolve.

```
Bfcc0473e7b66,CVS#1338,661 PENNSYLVANIA AVE SE,WASHINGTON,DC,20020,Public Health Food Establish
Baf6d3e21d9a7,CVS/pharmacy #1338,661 PENNSYLVANIA AVE SE,WASHINGTON,DC,20003,Public Health Pharma
```

Byte-identical `address_line1`. Two different zips. One of them is wrong.
Which — and does the registry, the queue row, or neither record it?

## Ruling: `Bfcc0473e7b66`'s zip 20020 is the wrong cell. The correct value is 20003.

**MEASURED on the registry's own corpus, not inferred from geography.** The
prior reasoning available to this session was "661 Pennsylvania Ave SE is
Capitol Hill, so 20020 (Anacostia) looks wrong" — an appeal to outside
knowledge that had never been checked. It is not the evidence here. The
registry answers the question by itself:

| Evidence | Measurement |
| --- | --- |
| Pennsylvania Ave SE, 200–1500 blocks | **203 rows filed 20003, 1 filed 20020.** The single exception is `Bfcc0473e7b66`. |
| Where 20020 actually starts on that avenue | The **2300 block** and above: 69 rows filed 20020 across the 2300–3900 blocks, plus a single 20007 outlier on the 2300 block. **No 20003 is interleaved** above the 1500 block, and no 20020 below the 2300 block except the row under adjudication. |
| The 600 block alone | **47 rows at 20003**, plus `Bfcc0473e7b66` at 20020. |
| The pair's own twin | `Baf6d3e21d9a7`, byte-identical `address_line1`, filed **20003**. |

A zip that appears once at a house number where 47 neighbours and its own
duplicate registration all say something else, and whose value belongs to a
stretch of the same avenue starting 17 blocks away, is a defective cell.
`Baf6d3e21d9a7` is not in doubt.

## Where it is recorded: the queue row. Not the registry.

`data/reference/dc_businesses.csv` is **not** a protected path (scoreboard row
47 says so explicitly), so editing it was permitted. It was still the wrong
place, for two independent reasons:

1. **It is a generated artifact.** `scripts/build_reference_from_bbl.py
   --write` rebuilds it from the raw BBL export, taking `zip` from the last
   comma-separated field of `PREMISEADDRESS`. The defect is upstream, in DC's
   own BBL data. A hand-edited cell would be silently reverted by the next
   refresh, and would leave no trace of why it had been edited.
2. **The registry is source data.** Correcting it would make the checkout
   disagree with the export it claims to be derived from, with no
   reconciliation step. That is a different and larger change than this task.

One thing that is *not* a reason, and was checked rather than assumed:
`entity_id` is keyed on `(registered_name, address_line1)` only
(`src/entity_ids.py:_key`) — **not** on `zip`. Editing the zip cell would not
have moved `Bfcc0473e7b66`, which is a frozen Tier A target (`C003`, `C037` in
`eval_dirty_cases_1.csv`) and a frozen Tier B target (`R00315` in
`cluster_labels_v1.csv`). Rule 5 does not forbid the registry edit. Provenance
does.

So the adjudication lives on the queue row `GRPd7bc1ae40808`, in
`reviewer_notes` (which propagates into
`data/reference/approved_entity_group_mapping.csv`) and as a new
`ZIP_VARIANT_ACKNOWLEDGED` token in `risk_flag`.

## The gate that follows

`validate_approved_rows` now compares zips, as a **token gate**, not a hard
refusal — checked after the street line so a group differing on both is still
reported as a street-level failure:

| Tier | Disagreement | Outcome |
| --- | --- | --- |
| 1 | street line | hard refusal, always |
| 2 | `zip` | needs `ZIP_VARIANT_ACKNOWLEDGED` |
| 3 | unit/suite | needs `UNIT_VARIANT_ACKNOWLEDGED` |

The two tokens are deliberately not interchangeable, and a test pins that. They
also mean different things. `UNIT_VARIANT_ACKNOWLEDGED` means *both renderings
are tenable and a reviewer looked at both*. `ZIP_VARIANT_ACKNOWLEDGED` means
*one of these cells is wrong and the reviewer has said which, in the notes* —
the refusal message asks for the entity_id and the correct value by name.

**Blast radius, MEASURED.** Exactly **1 of the 199 queue rows** has a zip
disagreement: 1 of 27 APPROVED, 0 of 4 REJECTED, 0 of the 168 blank. The new
gate can refuse this one group and no part of the unreviewed backlog.

## Second defects — written down, not fixed

Per AGENTS.md scope discipline.

1. **The wrong zip is user-visible today.** `Bfcc0473e7b66`'s zip reaches
   `suggested_address` through `full_ref_address`
   (`src/disambiguate.py:1191,1277,1573`, `src/pipeline.py:320,325`,
   `src/suggestions.py:363`), and `standardize_address` emits a zip when the
   input carries one. MEASURED: C003 and C037 both resolve `HIGH` to
   `Bfcc0473e7b66` and display
   `661 PENNSYLVANIA AVE SE, WASHINGTON, DC 20020` — a Capitol Hill pharmacy
   shown with an Anacostia zip. `full_ref_address` is built *after* the
   decision in every one of those six call sites and is never scored, so this
   is a display defect only. Fixing it means fixing the BBL ingest or the
   registry, which is a separate task.
2. **`B2f3d1a981a39` DHAKA TECHNOLOGIES has the identical defect.** Filed
   20020 at 1015 15th St NW; **22 of the 23 rows** on that street line are
   20005. Across the 15th St NW 600–1500 blocks, 159 of 164 rows are 20005
   against this one 20020 (the other four are 3 × 20071 and 1 × 20036, both
   on the 1100 block). Same shape, same wrong value. It needs no action here: its
   pair with `Bc6f148891841` is a key-B pair from row 47's adjudication and
   has **no queue row**. The queue group that does exist,
   `GRPe86320a5eab9` (`Bc6f148891841 | D91c0031a2dc5`), is **20005 on both
   sides** — no mismatch — and is unreviewed, not REJECTED. The rejection
   recorded in row 47 is of the *key-B pair*, on three-way grounds, not of
   this queue row.
3. **110 street-level groups registry-wide disagree on zip**, out of 2,435
   groups with more than one row (~4.5%), covering 769 rows. `Bfcc0473e7b66`
   and `B2f3d1a981a39` are two instances of a population that has not been
   swept. No minority zip dominates: the most common are 20037 (10 groups),
   20001 (9), 20036 (7). A block-consensus sweep of all 110 is a task on its
   own, and is the principled fix for defect 1.
