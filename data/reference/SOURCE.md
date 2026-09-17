# Reference data provenance

Raw source files (large, re-downloadable, gitignored) live in `data/raw/`:
`DC_Basic_Business_Licenses.csv`, `DC_Certified_Business_Enterprise_-_DSLBD.csv`,
`DC_Corporate_Registration_Registry.csv`. (`DC_Trade_Name_registry.csv` was
evaluated and removed — no address field, never usable for this pipeline.)

`dc_businesses.csv` is a **mix of real and synthetic data**, by entity_id prefix:

- **`B#####` (17,085 rows)** — real data from DC's **Basic Business
  License (BBL)** registry (opendata.dc.gov, DLCP), built via
  `scripts/build_reference_from_bbl.py`. Current snapshot: 2026-09-16,
  278,616 raw records, adopted 2026-09-16 (see "September refresh ADOPTED"
  below). July's 16,080 rows over 268,400 raw records are superseded and
  kept here only as provenance. This is the primary, current source of truth — it licenses per
  *physical premise*, not per legal entity, so unlike the corporate
  registry it correctly captures real DC storefronts for national chains
  (CVS, Starbucks, Walgreens, Target, Home Depot, 7-Eleven, Google Store,
  etc.), not just locally-headquartered businesses. Superseded and replaced
  the `E0xx` synthetic chain rows and the single `C00001` manual entry
  (both retired 2026-07-22 once real BBL equivalents were confirmed).
  Filter/build logic (see script docstring for full detail): `LICENSESTATUS
  = Active`, `LICENSETYPE = Business License` (excludes individual/personal
  licenses), then housing is excluded by `BUSINESSACTIVITY` through the
  shared rule in `scripts/bbl_activity.py`. DC requires a Business License to
  rent out residential units, so that rule removes **37,007 of September's
  70,429 active Business Licences (52.5%)**, plus 8 blank-activity rows
  quarantined separately and retained in the denominator. July's retired
  `LICENSESUBTYPE` rule excluded `Housing: Residential` / `Housing: Transient`
  and removed 36,999 of 68,205 (54.2%); September's export no longer
  publishes those subtype fields, so the old mechanism is provenance rather
  than current behaviour. **ROADMAP item 3 tried removing this exclusion
  2026-07-28 and reverted it the same day** — see `ROADMAP.md` and
  `EVAL.md` scoreboard blocks 3/4; the larger, more heterogeneous registry
  it produced degraded WRatio candidate ranking broadly, not just on
  housing-shaped queries. **That item was dropped outright 2026-08-15**, so
  this exclusion is a settled scope boundary rather than a pending TODO —
  the consequence, stated plainly because the sponsor's office is Consumer
  and *Tenant* Response: tenant/rental complaints are outside this
  registry's coverage and will not resolve. Notably does **not** filter on `PREMISEINDC` —
  spot-checking found that flag is wrong on some real DC storefronts
  (confirmed on the actual Google Store Georgetown record); the script's
  own address-parsing `state == 'DC'` check is used instead, since it
  validates the address text directly.
- **`D#####` (1,968 rows)** — real data from DSLBD's Certified Business
  Enterprise (CBE) list, scoped to small/local/disadvantaged-certified
  businesses, built via `scripts/build_reference_from_dslbd.py` (verified to
  reproduce these exact rows from `data/raw/DC_Certified_Business_Enterprise_-_DSLBD.csv`).
  Kept alongside `B#####` rather than replaced by it, since DSLBD
  certification status isn't present in BBL and is useful metadata in its
  own right. `scripts/build_reference_from_bbl.py` skips adding any BBL row
  that's a near-duplicate of an existing `D#####` row (same business,
  different source) rather than creating two rows for the same storefront.
- **`C#####`** — real data manually pulled one row at a time from
  `DC_Corporate_Registration_Registry.csv`, kept as a fallback for
  businesses with no BBL license record (e.g. some professional services).
  Expected usage is now rare given `B#####` coverage. `C00001` (Clyde's) was
  retired in favor of its real `B#####` BBL equivalent.
- **`E0xx`** — retired 2026-07-22. Previously held 31 hand-authored
  synthetic chain-store rows; fully replaced by real `B#####` BBL data.

## Why BBL, and known residual limitations

`DC_Corporate_Registration_Registry.csv` (501K rows) and
`DC_Trade_Name_registry.csv` (61K rows) were evaluated earlier and rejected
as the primary source — national chains register at out-of-state HQs in the
corporate registry, and the trade-name file has no address field at all.
BBL's `PREMISEADDRESS` field solves this directly: confirmed live against
Google Store Georgetown (exact match), and BBL has far more real locations
per chain than the old hand-picked synthetic set (e.g. 47 real CVS
locations, 42 Starbucks, vs. 3 each before).

**Known residual gaps, found during the migration to BBL:**
- **Multi-tenant buildings**: a single street address can house many
  unrelated real businesses (e.g. Union Station's food court — several
  different vendors share the exact address `50 Massachusetts Ave NE`).
  **Status corrected 2026-08-27:** the historical `1231 Marion Barry Ave SE`
  failure no longer reproduces. A bare or near-category name such as `Medical
  Supply` / `Anacostia Medical Supplies` stays at `REVIEW`, while the qualified
  `Anacostia Medical Supply` resolves to its own row; regression tests pin both
  sides. Suite/unit conflict parsing also exists when both sides record a unit.
  A density-stratified 300-business probe at shared premises (exact name plus a
  one-substitution arm, 600 outcomes) found **0 wrong entity assertions**. The
  residual limitation is narrower: a shared address alone remains insufficient
  to identify a tenant, absent registry suites remain neutral, and ambiguous
  rows intentionally require human review. See
  `docs/tasks/TASK_MULTITENANT_reviewer_rank_tie_break.md` and `EVAL.md` row 38.
- **Generic-vocabulary business names**: at ~18K reference rows, some
  legitimate business names (e.g. "District Electrical Services") are now
  composed entirely of words common enough across other real DC businesses
  to be flagged generic by `is_generic_token` (see `src/config.py`,
  `GENERIC_TOKEN_MIN_ROWS`), so they correctly fall to `REVIEW` rather than
  a confident match. This is intentional caution, not a bug, but means some
  real, resolvable businesses now require human review that didn't before.

## Generic-token detection at this scale

`src/clean_names.py`'s `token_document_frequency`/`is_generic_token` and
`src/config.py`'s `DC_NEIGHBORHOOD_WORDS`/`COMMON_NONBRAND_WORDS` were
extended during the BBL migration after two real false-collision bugs were
found against the larger dataset:
1. Real chains commonly embed a per-location store number in their BBL
   trade name ("CVS#1842", "CVS/PHARMACY #10415") — naive distinct-name
   counting treated every location as a genuinely different name, pushing
   "CVS" itself over the generic-token floor. Fixed by stripping purely
   numeric tokens before counting distinct names (see
   `_strip_numeric_tokens` in `clean_names.py`).
2. DC's diagonal avenues are named after states, so a real business naming
   itself after its own street ("Connecticut Avenue Amoco") could
   coincidentally outrank the actually-intended business at a nearby
   address on the same avenue. Fixed by reusing the existing state-name
   table from `src/clean_addresses.py` (`STATE_NAMES`) as an additional
   generic-token signal, rather than maintaining a second list.

## Refresh cadence

BBL refreshes regularly (`DATAREFRESHEDON` field present in the source);
re-run `scripts/build_reference_from_bbl.py` periodically against a fresh
download. The DSLBD CBE list should also be re-downloaded periodically
(certifications expire — see `EXPIRATIONDATE` in the source file, not
currently carried into `dc_businesses.csv`). No fixed cadence committed for
either yet.

## September refresh ADOPTED (2026-09-16)

**The shipped registry is now the September file: 19,053 rows — 17,085 BBL
`B#####` plus 1,968 retained DSLBD `D#####`.** The `16,080` and `18,048` figures
in the sections above describe the superseded 2026-07-22 snapshot and are kept
for provenance, not as current counts.

Source: `data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv`, 278,616
raw rows (July: 268,400). The July export is preserved at
`data/raw/snapshot_2026-07-22/`. Rebuild with:

```
PYTHONPATH=. .venv/bin/python scripts/build_reference_from_bbl.py \
  --input data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv \
  --replace-bbl --write
```

`--replace-bbl` is a deliberate snapshot replacement; the default remains
additive.

**Schema change.** September removes `LICENSESUBTYPE`, `PRIMARYACTIVITY`,
`BILLINGENTITY` and `BUSINESSOWNERADDRESS`, and adds `CATEGORYSERVICETYPE` and
`PRIMARYACTIVITYFLAG`. The housing exclusion therefore no longer names
`LICENSESUBTYPE` — it is expressed on `BUSINESSACTIVITY`, which is present in
both snapshots and was calibrated against July where `LICENSESUBTYPE` still
provides ground truth. `business_type` is likewise descriptive
`BUSINESSACTIVITY`. Both premise parsers accept a final `USA` token without
changing ZIP rules.

**Addresses were reformatted, and this matters more than the row count.**
September drops unit designators (`STE 700` → `700`) and collapses address
ranges (`1504 1506 21ST ST NW` → `1504 21ST ST NW`). Because `entity_id` hashes
`address_line1` (`src/entity_ids.py`), **1,093 of the 1,574 disappearing
`B#####` ids (69%) are the same business under a rewritten address**, not a
closure; only 343 names are genuinely absent, and 138 relocated or were caught
by DC's Good Hope Rd SE → Marion Barry Ave SE rename. Expect this on every
future refresh, and do not read a vanished id as a closed business without
checking.

Adoption opened three Tier A rows, 201/201 → 198/201, as a deliberate and
explained baseline move; `approved_entity_group_mapping.csv` was migrated with
`scripts/migrate_approved_mapping.py` and all twenty `src/config.py`
`[df-claims]` figures were re-derived, with no threshold changed. All three were
resolved the same day. `C306` and `C314` were re-pointed at same-address
ambiguity that still exists in the September registry, each verified by
ablation — the competitor was deleted and the outcome confirmed to become
confident — and `C028` was retired by owner decision once its diagnosis was
corrected. **Tier A is 200/200 over a frozen set that moved from 201 rows to
200.** Full record: `docs/tasks/TASK_11_registry_adoption.md` §6, §6a and §6b,
and EVAL rows 93, 94 and 95.

One open item survives the refresh and is recorded rather than tested. When a
complaint names a street with no house number, a distinctive name still resolves
correctly, but a name whose non-generic residue is thin can reach MEDIUM on a
corridor carrying several plausible candidates — `Marion Barry Ave SE` holds 92
registry rows. No guard covers that combination yet. `C028` appeared to cover it
and did not; it was passing on a neighbouring licence that expired in September,
so it pinned an outcome without pinning a cause.
