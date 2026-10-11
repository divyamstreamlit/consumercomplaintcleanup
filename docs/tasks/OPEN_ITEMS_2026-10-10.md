# Open work items, 2026-10-10

Sources: the §8 work order in `docs/09_24_26CompleteAssessment.md`, scoreboard rows 98-145 in `EVAL.md`, the task notes in `docs/tasks/` written since 2026-09-24, and a TODO/FIXME grep of `src/`, `scripts/`, `app.py` and `ui/` (no hits). Status evidence was read from git log and code; no test or eval was run for this note. Sizes: S under a day, M one to three days, L more. "Decision" means an owner ruling or an `Owner-Decision` trailer is required before the work can land.

## 1. Assessment steps 1-8

| Step | Status | Evidence | Remaining |
|---|---|---|---|
| 1 Confidence policy | Done, awaiting owner sign-off on three questions | 55e66d5, 9614bd7; `ARCHITECTURE.md:140-240`, `src/confidence_policy.py` | "Open for the owner" at `ARCHITECTURE.md:233`: a `policy_rule` label column, tier renaming, ZIP-contradiction rule |
| 2 SQLite store and service | Done | 56dd6b5; `src/store.py` (schema 4), `src/service.py`, `scripts/import_review_state.py`; app split in row 121 | None found |
| 3 Decision logging | Partial | 85de18b; `src/labels.py:26` (20% held-out split), `scripts/export_labelled_pairs.py` | No override-rate-per-snapshot report and no daily auto-accept spot-check queue found in `src/` or `scripts/` |
| 4 Gregory's Coffee | Diagnosed, not fixed | e789b13; `docs/tasks/TASK_STEP4_gregorys_coffee.md:34-80` | Fix, regression test, owner's demo inputs |
| 5 Calibrated scorer, shadow | Done as shadow; switch-over undecided | 6be3d29; `docs/fs_shadow/REPORT.md`, `scripts/fs_shadow.py` | Owner reads the recommendation and decides on switch-over |
| 6 Override table and dedup key | Done | 0d0985d, 987d3d7; `src/entity_group_mapping.py:47` (statuses); row 131 (`src/registry_dedup.py`) | Live-feed adoption is separate (see item 3 below) |
| 7 Offline MAR geocoder | Done in code | 969aaf3, 204ba24; `src/mar_geocode.py`, `scripts/build_otr_owner_reference.py`; `scripts/build_residential_reference.py:189` keys on the licence number | Acceptance figures (tenant-case geocode rate, fallback count below 3,382, condo check, OTR data-dictionary check) not re-measured here |
| 8 Salesforce client | Partial | d23df0e, 850b9b6; `src/salesforce_client.py` (mocked, dry-run default), `scripts/salesforce_sync.py` | Sandbox round trip and field read-back never run; blocked on object and field names |

Follow-up owed on merge (§2, the `rekey_to_licence_ids.py --apply --state-dir output` run): done, by inference. The rekey commit 39fc9b1 landed 2026-09-24 13:29. In the main checkout, `output/review_decisions/eval_dirty_cases_1.json` and `api_smoke.json` carry `BL` entity ids and were last written at 13:49 that day, 20 minutes after the commit and one minute after the expired registry was rebuilt. `output/reviewer_aliases.json` does not exist, so there is nothing further to re-key. Nothing in git or `EVAL.md` records the run, so the evidence is file content and timestamps only (INFERRED).

## 2. Open items

| # | Item | Source | Status evidence | Size | Decision |
|---|---|---|---|---|---|
| 1 | Fold apostrophes in `normalize_name` (or the token index) on both sides; add the regression test | `docs/tasks/TASK_STEP4_gregorys_coffee.md:70-78` | Diagnosed by ablation (MEASURED); no fix commit; the note says which downstream step turns the lost token into person-name candidates is "NOT established" | S-M (needs a Tier A/B row) | No for the fix; the owner's demo inputs would confirm it is the demo path (`docs/DEMO_INPUTS.md` has no Gregory entry) |
| 2 | Run Tier B at HEAD for rows recorded "not run" (128-130, 143) | `EVAL.md:140-142,155` | Later rows 144-145 carry Tier B figures, so the gap is closed for the current head; the four rows stay unmeasured | S | No |
| 3 | Adopt the live registry feed (snapshot `20260924T165211Z`): rebuild, then run `pin_generic_tokens.py --write` without `--accept TAX` | `docs/tasks/TASK_C030_live_feed_diagnosis.md:100-125`; `data/raw/snapshots/bbl/adoptions.jsonl` (only the baseline is adopted) | Fix known but unapplied; `FORT` is a second held crossing, untested against other Tier A rows; Tier B not run on the live feed | M | Yes (adoption) |
| 4 | Explain why the committed `dc_businesses.csv` differs from a rebuild of the baseline snapshot (30 extra rows, 366 changed rows) | `docs/tasks/TASK_C030_live_feed_diagnosis.md:104-110` | INFERRED to be script drift, not traced; any rebuild changes the registry hash and drops the pin | M | No |
| 5 | Repair 81 stale Tier B label ids and retire or re-point 60 successor-less ids | `docs/tasks/TASK_TIERB_location_gap.md:49-51`; `AGENTS.md` "Protected paths" | The 8.7-point location drop is mostly label staleness; rows 111 and 131 recovered part of it (84.15% now, against 90.97% at row 71); no relabel done | M | Yes (Owner-Decision trailer) |
| 6 | Salesforce sandbox round trip, FLS read-back check, and real object and field names | Assessment §8 step 8 and §6 decision 2; `src/salesforce_client.py` | Client tested against a mock only (rows 121-122); no sandbox run recorded | M | Yes (names from the Salesforce admin) |
| 7 | Override-rate report per snapshot and daily spot-check queue | Assessment §8 step 3 | Not found in `src/` or `scripts/` | S-M | No |
| 8 | Decide whether to switch the calibrated scorer on | Assessment §8 step 5; `docs/fs_shadow/REPORT.md` | Shadow report, calibration and disagreements exist; shipped outcomes unchanged | M (decision), L (switch-over) | Yes |
| 9 | Answer the three step 1 policy questions | `ARCHITECTURE.md:233-245` | Open since 2026-09-24; question 1 and 2 touch protected label files | S | Yes |
| 10 | Supply an office-name list so unified-search nickname lift has data | `EVAL.md:144` ("office list empty"); `data/reference/office_names.example.csv` | Only an example file ships | S (owner supplies data) | Yes (data source) |
| 11 | Housing promotion at WRatio 80 or above (next step named in memory notes) | `EVAL.md:157` (row 145 requires whole-name similarity); no brief in `docs/tasks/` | No brief or commit found for a threshold change | M | Likely |
| 12 | Rebuild the registry with the BBL trailing-comma strip | `EVAL.md:154` (row 142: "registry not rebuilt") | Builder changed, shipped `dc_businesses.csv` unchanged | S (an eval row and a hash re-pin) | No |
| 13 | Measure glued name-and-address rows on a real complaint export | `docs/tasks/TASK_INTAKE1_glued_name_address_frequency.md:4-12` | Blocked at the frequency gate; no real export in the repo | S once data exists | Yes (data access) |
| 14 | Rule on filtering `property_owner` to entity-shaped owners (95.4% are natural persons) and on emitting `registered_agent` when it equals the owner (675 rows) | `docs/tasks/TASK_RR1_rentregistry_adapter.md:187-212` | "still unanswered" | S | Yes |
| 15 | Run the live `AppTest` picker check against both real reference files | `docs/tasks/TASK_RR1_rentregistry_adapter.md` "Still open" | Existing test uses a monkeypatched index | S | No |
| 16 | Decide C028 Option B (assert `D19a8c9ddc3bd`) | `docs/tasks/TASK_RESOLVE4_c028_label_question.md:18` | "remains open" | S | Yes (protected label) |
| 17 | Two tenant-case findings still open | `docs/tasks/TASK_TENANT1_tenant_case_measurement.md:300,348` | A fix was out of scope for that task; no follow-up brief | M | No |
| 18 | Governance question on duplicate Tier B labels, including registry deduplication | `docs/tasks/TASK_TIERB_DUPLICATE_LABELS_governance_question.md:106` | Dedup (row 131) shipped after the note; whether the question is now closed is not stated | S (re-read and close) | Yes |

## 3. Ranking, value over effort

1. Item 1, the apostrophe fix: a known demo-visible defect with a measured lever and a stated test.
2. Item 3, live-feed adoption with the re-pin: unblocks a fresh registry and fixes `C030`.
3. Item 2, Tier B at HEAD for rows left unmeasured: small, and it restores the scoreboard's continuity.
4. Item 12, the BBL comma strip rebuild: the code is merged, and only the rebuild remains.
5. Item 9, the step 1 policy questions: small owner decisions that unblock label work.
6. Item 5, the Tier B label repair: removes most of the 8.7-point location gap.
7. Item 7, override-rate report and spot-check queue: finishes step 3 and gives the drift signal.
8. Item 6, the Salesforce sandbox round trip: the last step of the integration, once names arrive.
9. Item 10, the office-name list: switches on a built feature.
10. Item 8, the scorer switch-over decision: the shadow work is complete and idle.
