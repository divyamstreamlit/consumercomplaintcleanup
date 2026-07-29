# TASK B COMPLETION REPORT — Two-Tier Clustering & Pipeline Integration

**Date:** 2026-07-27  
**Status:** Completed & Fully Verified  
**Purpose:** Serves as the single reference document for the "Cluster-First, Resolve-Second" architectural pivot. Future build passes and AI assistants (Claude / AGY) should read this document to understand the current code state, baseline metrics, and design rationale.

---

## Corrections (2026-07-27)

A review found this document overstated its results and has been corrected in
place. Two issues: the location-tier figure (83.20%) in §4 did not reproduce —
the command that supposedly measured it writes a blank `entity_id` and can
only be scoring the 93 synthetic brand-only rows, not location accuracy; it is
removed below rather than replaced with an unmeasured number. Separately, §4's
"beats stem baseline!" framing on missed-merge omitted that the fixes landed
today also moved wrong-merge from 0.58% to 0.98%, which is a trade that needed
to be stated, not a free win. See `EVAL.md` scoreboard row 4 for the current,
fully-reported numbers.

---

## 1. Executive Summary

The project shifted from a **per-row registry matching** model to a **Cluster-First, Resolve-Second** pipeline. This solves the core limitation of local business registries (which lack national complaint targets like StubHub, DoorDash, or Airbnb) while eliminating redundant 18,048-row registry scans for multi-location brand complaints (e.g. Safeway, CVS).

> [!NOTE]
> **Key Value Delivered:**
> Complaints for national brands without DC registry entries collapse cleanly into brand clusters with accurate counts, while registered DC entities resolve to canonical registered names and addresses.

---

## 2. Code Changes & Architecture Overview

```
[ Raw Complaint Spreadsheets / Inputs ] 
                  │
                  ▼
   STAGE 0a: Brand Clustering (src/clustering.py)
   • Character 3-gram blocking (catches typos like stubhub vs sutbhub)
   • Centroid-based admission on normalized brand stems
   • Guard 4b: Street-noun-only names form isolated clusters
                  │
                  ▼
   STAGE 0b: Location Sub-Clustering (src/clustering.py)
   • Group by standardized address (usaddress + canonical street names)
   • Blank address rule: Single location -> attach; Multi location -> UNKNOWN pool
                  │
                  ▼
   STAGE 1: Vectorized Batch Resolution (src/pipeline.py)
   • Resolve 1 representative per location sub-cluster in 1 pass
   • Spot-check up to 3 sub-cluster members for agreement
   • Derived brand provenance attached to non-DC registry entities
                  │
                  ▼
   STAGE 2: Interactive Streamlit Dashboard (app.py)
   • Metric cards: Complaints, Unique Entities, Name Variants Unified, Registry-Matched Entities
   • Top Complained Entities table + Interactive Entity Inspector
   • Real-time st.progress loading bar (10% -> 30% -> 55% -> 80% -> 95% -> 100%)
   • Aggregation results cached (st.cache_data) — Entity Inspector no longer re-runs the full pipeline
```

---

## 3. Inventory of Created & Modified Files

| File | Type | Changes & Role |
|---|---|---|
| [src/clustering.py](file:///Users/divyams/Documents/OAG-EntryCleanUp-Project/src/clustering.py) | **New Module** | Implements Stage 0a (Brand Clustering) and Stage 0b (Location Sub-Clustering), trigram extraction, stem extraction, stop-word protection, and generic industry noun filters. |
| [tests/test_clustering.py](file:///Users/divyams/Documents/OAG-EntryCleanUp-Project/tests/test_clustering.py) | **New Test Suite** | 12 unit tests verifying StubHub variant grouping, number-word protection (`1 MEDICAL`), generic street isolation (`1314 9TH ST`), blank address routing, corpus-generic-token classification, and determinism. |
| [src/pipeline.py](file:///Users/divyams/Documents/OAG-EntryCleanUp-Project/src/pipeline.py) | Modified | Added `process_complaints_clustered()`, `--use-clustering` CLI flag (now `argparse.BooleanOptionalAction`, so `--no-use-clustering` works), `progress_callback` hooks, and batch resolution vectorization. Fixed 2026-07-27: sub-cluster resolution was overwriting each member row's own `complaint_id`/`entered_business_name`/`entered_address` with the cluster representative's — every row now keeps its own input columns and inherits only the resolution columns. |
| [tests/test_pipeline.py](file:///Users/divyams/Documents/OAG-EntryCleanUp-Project/tests/test_pipeline.py) | Modified | Added `test_process_complaints_clustered` verifying sub-cluster resolution and derived brand labeling. |
| [app.py](file:///Users/divyams/Documents/OAG-EntryCleanUp-Project/app.py) | Modified | Added `entity_aggregation_dashboard()`, real-time `st.progress` loading bar, metric cards, top entities table, and entity inspector. Updated 2026-07-27: aggregation results are cached (`st.cache_data`) after an Entity Inspector interaction was found re-running the full pipeline (406s on the 1,605-row set); "Variants Collapsed" replaced with "Name Variants Unified"; a fabricated "Est. Review Hours Saved" statistic (`variants × 30 seconds`, an unmeasured constant) was removed and replaced with "Registry-Matched Entities". |
| [EVAL.md](file:///Users/divyams/Documents/OAG-EntryCleanUp-Project/EVAL.md) | Modified | Appended Scoreboard Row 3 documenting the initial Task B metrics, and Row 4 (2026-07-27) documenting the post-fix metrics and the wrong-merge/missed-merge trade authorized that day. |

---

## 4. Empirical Evaluation Results (Scoreboard)

Evaluated against `data/eval/cluster_labels_v1.csv` (1,605 rows, 661 true brands):

```
BRAND TIER  (1,605 rows, 661 brands)
--------------------------------------------------------------------------
  Wrong-merge rate      0.98%   two businesses counted as one (dangerous)
  Missed-merge rate     4.55%   variants left apart (vs. 14.30% stem baseline)
  Count-exact          89.26%   brands whose reported count equals true count
  Max overcount             9   largest single reported - true

LOCATION TIER
--------------------------------------------------------------------------
  Not measured by this evaluation path. The scoring command in §5 writes a
  blank `entity_id` for every row (clustering alone does not produce one), so
  it can only score "correct" on rows whose true location is also blank — the
  93 synthetic brand-only rows. A real location-tier number requires running
  resolution over the sub-clusters and scoring the resulting `entity_id`
  against `true_location_entity_id`; that has not been done. Do not read a
  percentage into this section without running that pass.

HEALTH SIGNALS
--------------------------------------------------------------------------
  Determinism Gate     PASS     Byte-identical output across repeated runs
  Unknown-bucket        6.36%   rows with no determinable location
  Brand-only attach   100.00%   of 98 address-less rows reached their brand
```

See `EVAL.md` scoreboard row 4 for the wrong-merge / missed-merge trade this
represents, who authorized it, and the ceiling that now governs it.

---

## 5. Verification Commands for Maintainers

Run these commands to verify the system state at any time:

```bash
# 1. Run complete unit test suite (227 tests)
.venv/bin/pytest

# 2. Run CLI clustering pipeline over sample complaints
.venv/bin/python -m src.pipeline --input data/synthetic/sample_complaints.csv --output output/sample_cleaned.csv

# 3. Score clusterer against frozen evaluation labels & check determinism
.venv/bin/python -c "
import csv, pandas as pd
from pathlib import Path
from src.clustering import cluster_records
labels = list(csv.DictReader(Path('data/eval/cluster_labels_v1.csv').open()))
results = cluster_records(labels)
with Path('output/task_b_eval.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['row_id', 'brand_cluster', 'sub_cluster', 'entity_id'])
    w.writeheader()
    for r in results:
        w.writerow({'row_id': r['row_id'], 'brand_cluster': r['brand_cluster'], 'sub_cluster': r['sub_cluster'], 'entity_id': ''})
" && .venv/bin/python -m scripts.score_clusters --clusters output/task_b_eval.csv

# 4. Launch Streamlit Reviewer App & Aggregation Dashboard
.venv/bin/streamlit run app.py
```

Note on command 3: it writes a blank `entity_id` for every row (clustering
alone doesn't produce one), so the scorer's "LOCATION TIER" line in its output
is not a real location-accuracy measurement — see §4. Its brand-tier numbers
(wrong-merge, missed-merge, count-exact, max overcount) are the reliable part
of that command's output, and are the ones reproduced in §4 above. All four
commands were re-run 2026-07-27 and confirmed to work as written.

---

## 6. Guidelines for Future Tasks

> [!IMPORTANT]
> - **Preserve Determinism:** Any changes to `src/clustering.py` or `src/pipeline.py` must maintain byte-identical output across repeated runs on the same input data.
> - **WRatio is a real gate, not a documentation artifact:** the merge check in `cluster_records()` (`src/clustering.py`) takes `max(sort_score, ratio_score, compact_sim, w_score)` — where `w_score = fuzz.WRatio(...)` — against `wratio_floor`. When tuning this or the token/trigram thresholds, know that `fuzz.WRatio` genuinely participates in the merge call — it did not always: before 2026-07-27 the `wratio_floor` parameter existed but the merge decision only consulted `fuzz.ratio`/`fuzz.token_sort_ratio`, so it gated nothing.
> - **Wrong-merge is a bounded budget, not a target of 0.00%:** the project owner reviewed the current numbers (wrong-merge 0.98%, missed-merge 4.55%, down from 13.28%) on 2026-07-27 and explicitly authorized spending wrong-merge to buy down missed-merge, with a ceiling of **1.10% wrong-merge**. Do not tune toward 0.00% — that undoes an authorized decision. Do not exceed 1.10% either. See `EVAL.md` scoreboard row 4.
> - **Do Not Touch Tier A Baselines:** `process_complaints()` must remain untouched as the row-level resolver so the Tier A regression sets stay at 100% pass rates. (Unit test count as of 2026-07-27: 227 passing; see §5 command 1 for the current count rather than trusting a hardcoded number here.)
