# Scale lane — cleaning large files unattended

**Date:** 2026-09-01
**Origin:** owner's stakeholder asked for the residential work to run over larger
sets ("this might run on 30,000 entries, but overnight if that makes sense"),
plus an app decluttering to three modes.

## The throughput question, answered by measurement

The "overnight" framing turned out to be far more generous than the work needs.

**MEASURED** — `src.pipeline.process_complaints` against the real 18,048-row
`data/reference/dc_businesses.csv`, rows resampled from
`eval_dirty_cases_1/2` + `adversarial_cases_codex_3`:

| rows | wall | per row | vs previous |
|---|---|---|---|
| 100 | 7.94 s | 79.4 ms | — |
| 400 | 23.66 s | 59.1 ms | 2.98x for 4x rows |
| 1600 | 81.03 s | 50.7 ms | 3.43x for 4x rows |
| 3200 | 162.31 s | 50.7 ms | 2.00x for 2x rows |

Cost is **linear** in row count across a 32x range; the final doubling is
exactly 2.00x. There is no quadratic term waiting at scale. Fixed per-call
index-build cost is ~2.9 s (the 100-row run's 7.94 s less 100 x 50.7 ms).

**MEASURED** — the table above resampled *with replacement* from a 180-row pool,
so each row recurred ~18x at n=3200. A control at n=800 comparing duplicated
rows against the same rows with every name made unique:

| variant | per row | projected 30k |
|---|---|---|
| duplicated | 51.1 ms | 25.5 min |
| distinct | 63.1 ms | 31.5 min |

So duplicate-heavy input is ~23% optimistic. There is **no** memoization in
`pipeline.py` / `disambiguate.py` / `clean_names.py` (checked), so the gap is
input difficulty, not caching: the distinct variant appends a digit suffix to
every name, which forces rows down the more expensive fallback paths. Treat
63 ms/row as a pessimistic bound.

**INFERRED** from the above: 30,000 rows lands at **~32 minutes**, and stays
inside a 2-hour budget even if real complaint data is 2x worse than the
synthetic worst case. The owner declined to generate a real 30k set, correctly:
linearity is established and a generated set would only re-measure it.

## Decisions

1. **Chunk without sharing indexes.** `process_complaints` accepts prebuilt
   indexes but rebuilds them when not supplied. The bulk lane calls it once per
   1,000-row chunk and pays the ~2.9 s rebuild each time: ~6% overhead on a 30k
   run, in exchange for progress reporting and resumability, and with **zero**
   change to `src/`. Sharing indexes would mean refactoring the eval-critical
   path to save minutes on a half-hour job.
2. **Two outputs, not one.** Rows where `review_bucket == BUCKET_AUTO` go to a
   cleaned CSV; everything else goes to a review-queue CSV that loads back into
   the "Review a batch" mode. Keeps the automatic/human boundary explicit and
   feeds the existing reviewer flow rather than duplicating it.
3. **App reduced to three modes.** "Entity Aggregation (Demo)" and "Batch
   summary" removed (~263 lines, plus `cached_process_complaints_clustered`
   which only the dashboard used). Kept: "Review a batch", "Look up one
   business". Added: "Clean a large file".
4. **Embedding and Foursquare passes retired from the UI.** Owner: repeated
   tuning attempts never made embeddings pay on their hardware, and Foursquare's
   200-lookup daily cap is meaningless at 30k. Both sidebar toggles removed and
   `sentence-transformers` dropped from `requirements.txt` (~1-2 GB of torch).
   The `src/` code paths are left dormant on purpose — excising ~100 references
   across nine files buys nothing visible and can only cost Tier A points.
   `scripts/eval_against_labels.py` is protected and needed **no** edit: it
   only calls the embedding pass behind `--use-embeddings`, which the governed
   Tier A runs never pass.

## RentRegistry: unparked, and the source is measured

The owner located the DHCD Rent Registry exports on 2026-09-01. Three files are
published; **`registrations` is the one to use.**

**MEASURED** — `registrations`, 19,936 rows:

| field | populated |
|---|---|
| `BBL Site Address` | 100.0% |
| `Registration Number`, `Registration Expiry Date` | 100.0% |
| `BBL Number` | 99.5% |
| `Owner of the Property` | 99.1% |
| **`BBL MAR ID`** | **98.9%** |
| `Commercial Name` | 76.1% |
| **`PMC Entity Name`** (property management co.) | **54.0%** |
| `Agent Trade Name of Business` | 50.0% |
| `Agent Entity Name` | 45.2% |

The decisive fact is `BBL MAR ID` at 98.9%. `src/residential.py` already keys
`property_id` on MAR_ID first, so this is a **key join, not a fuzzy address
match** — the single largest risk in the original six-step spec is simply absent.

**MEASURED** — join against the built BBL index (35,364 relationships /
23,827 properties, 21,182 carrying a MAR ID):

- registrations contribute 14,065 distinct MAR IDs; 11,795 are already known to
  the index — **83.9%** of the registry joins to a known property
- **55.7%** of indexed properties gain a RentRegistry record
- 9,237 joinable registrations carry a `PMC Entity Name`, covering **6,979
  distinct properties** that currently have no manager relationship at all

That is the Greystar-class gap closing at scale: BBL supplies the housing
licensee, RentRegistry supplies the manager, and they meet on MAR_ID.

**Two cautions, both measured.** `GREYSTAR` appears in `PMC Entity Name` exactly
**once**, so the specific Theory/Greystar case stays thin — do not treat this
source as a fix for that fixture. And the PMC column contains case-variant
duplicates of the same firm (`BMG LAUREL LLC` vs `BMG Laurel LLC` rank as
separate managers), so the adapter must normalise names through
`src.clean_names.normalize_name` rather than trusting the source's spelling.

The other two exports are not needed: `housing accommodation units` is unit-level
rent and amenity data with no party names at all, and `registered_accommodations`
is amenity data whose only unique contribution is a property spine
(`MAR Address ID`, lat/long, ward) worth reaching for only to rescue the 1.1% of
registrations lacking a MAR ID.

**Still required before building:** the export is the *public* portal download,
not an office-sanctioned snapshot. `RESIDENTIAL_SOURCE.md` requires the
provenance be recorded, and the additive rule still governs — new roles are
dated, role-specific relationships that never overwrite or collapse BBL rows,
and `control_group_id` stays blank.

## Rule 1 obligations for this lane

Tier A must stay 201/201 and the per-row diff must show **0/201 rows changed** —
the bulk lane and the app are downstream of `process_complaints`, so any nonzero
is a bug rather than a baseline move. Full-suite baseline is 564 passed.
