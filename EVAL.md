# Evaluation Standard & Scoreboard

This file says what "working" means and records each measured change. What is
planned lives in `docs/09_24_26CompleteAssessment.md` §8. The governed numbers
(Tier A targets, the pytest floor) live in `eval/targets.json` and nowhere
else. Rows 0–98 and their investigation notes are in `EVAL_ARCHIVE.md`.

---

## Rules

1. **A change to `src/`, `scripts/` or reference data records one scoreboard
   row.** `scripts/eval_row.py` writes it, so nobody types it:

   ```bash
   PYTHONPATH=. .venv/bin/python scripts/eval_row.py --tier-b \
       --append "what changed, in one line" --update-baseline
   ```

   Documentation, tests and tooling need no row.
2. **Label sets and scorers change only on a written owner decision.** The
   decision is a commit trailer, `Owner-Decision: "<the owner's words>"
   (YYYY-MM-DD)`, and `.githooks/commit-msg` blocks a commit that edits a
   protected path (listed in `AGENTS.md`) or lowers a number in
   `eval/targets.json` without one. Appending a row needs no decision;
   editing a row above the last one does.
3. **Never report a single blended score.** A wrong merge inflates a count
   that may support legal action; a missed merge only fails to add value.
   The two directions are always reported apart.
4. **Per-row diff, not headline counts.** The script compares Tier A against
   `eval/tier_a_baseline.csv` and lists every complaint whose decision, entity
   or pass state moved. `--update-baseline` then makes this run the new
   baseline.
5. **Labels are frozen once reviewed.** Regenerating a label set invalidates
   the rows above it, so the row that does it says so and why.

---

## What is measured

Two tiers, scored separately. They test different things, and neither
substitutes for the other.

### Tier A — Resolution (regression guard)

Four label sets, scored by `scripts/eval_against_labels.py`:
`eval_dirty_cases_1/2/3` and `adversarial_cases_codex_3_address_alternates`.
Their targets are in `eval/targets.json`; anything below target is a
regression.

The rows are string corruptions of registered names: typos, abbreviations,
quadrant swaps. That is the error mode the project sponsor described, so they
test typo tolerance and prove that other work did not break resolution.

`adversarial_cases_codex_4_address_alternates_50` is not counted. Every one of
its 50 rows duplicates a codex_3 row, so counting it would double-weight those
scenarios. See its `_NOTES.md`.

### Tier B — Clustering

Scored by `scripts/score_clusters.py` against `data/eval/cluster_labels_v1.csv`:

```
row_id, entered_name, entered_address, true_brand_id, true_location_entity_id, source
```

`true_brand_id` is a generated brand key, because no registry field holds
brand. `true_location_entity_id` is a registry `entity_id`, or blank for a
brand-only row. `source` is `registry_derived`, `hand_labeled` or `synthetic`,
and metrics are broken out by it.

| Metric | Definition | Why it matters |
|---|---|---|
| **Wrong-merge rate** | 1 − pairwise precision | Two businesses counted as one. The dangerous direction. |
| **Missed-merge rate** | 1 − pairwise recall | Variants left apart. No better than today. |
| **Count-exact %** | brands whose reported count equals the true count | The legible number. |
| **Location %** | rows carrying the right `entity_id` within their brand | Tier A's check, applied to clusters. |

Report them all. Never combine them into an F1.

### Tier C — Effort

Lookups avoided is rows minus the resolution decisions actually made. The
residual queue is REVIEW plus UNKNOWN plus flagged sub-clusters. Hours saved
depend on an assumed seconds-per-lookup that nobody at OAG has been timed on,
so state it as an assumption every time ("at X seconds per lookup, Y hours"),
and always report the residual queue beside it.

**Determinism is a gate.** Identical input must produce byte-identical
clusters, or the per-row diff is noise.

### Known gaps in the labels

- `registry_derived` rows contain no typos; Tier A covers misspellings.
- Registry naming is not complaint naming. A `hand_labeled` set from real
  complaints is still missing.
- Nothing checked that each expected `entity_id` is the best-supported answer
  for its input. Rows can pin an outcome without pinning its cause.
- A registry refresh can disarm a guardrail row without any code changing.
  `AGENTS.md` gives the three allowed responses.

---

## Scoreboard

One row per change to `src/`, `scripts/` or reference data, appended by
`scripts/eval_row.py`. Rows 0–98 are in `EVAL_ARCHIVE.md`.

| # | Date | Change | Tier A | Tier B | Rows changed | Owner decision |
|---|---|---|---|---|---|---|
| 99 | 2026-09-24 | Governance reset: EVAL.md rows 0-98 archived to EVAL_ARCHIVE.md; governed numbers moved to eval/targets.json; rows now written by scripts/eval_row.py; owner approval is an Owner-Decision commit trailer (.githooks/commit-msg); AGENTS.md rewritten; three presentation drift tests retired; code comments re-pointed to the archive. No matcher code changed; pytest 854 (floor 854). | 44/44 45/45 20/21 90/90 = 199/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 82.25% | none | "I accept all of your cuts and changes." (2026-09-24) |
| 100 | 2026-09-24 | Cap HIGH at MEDIUM when the complaint has no house number (blank counts as none); six partial-address labels downgraded to MEDIUM to match | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 82.25% | C022 HIGH→MEDIUM; C023 HIGH→MEDIUM; C025 HIGH→MEDIUM; C027 HIGH→MEDIUM; C031 HIGH→MEDIUM; C141 HIGH→MEDIUM; C304 HIGH→MEDIUM now passes | "A complaint with no house number can never be rated HIGH." (2026-09-24) |
| 101 | 2026-09-24 | Confidence policy: ceilings C1-C4 and rule table in src/confidence_policy.py; apply_ceilings replaces inline HIGH caps; MEDIUM rows now carry house_number_mismatch/suite_conflict/no_house_number/intersection_address reason codes | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 82.25% | none | — |
| 102 | 2026-09-24 | Close two confidence-policy breaches: unit numbers and ordinals no longer count as house numbers (D10); out-of-district name matches held at REVIEW (C4), detector gains neighbouring-city and guarded non-DC ZIP signals; adversarial ceiling test set | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 103 | 2026-09-24 | Refactor: post-resolution confidence rules move from pipeline.py into ordered pure stages (src/decision.py STAGES); 0 of 12,509 corpus rows differ in any column | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 82.25% | none | — |
| 104 | 2026-09-24 | Keep an entered unit in the corrected address; C2-C4 signed | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 82.25% | none | — |
| 105 | 2026-09-24 | Name every capped MEDIUM row; @ and / are intersections; pin chain-without-location | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 82.25% | none | — |
| 106 | 2026-09-24 | Chain name without a street -> REVIEW (ZIP picks a lone branch); city/ZIP-only address treated as blank | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 83.94% | none | — |
| 107 | 2026-09-24 | Step 2: SQLite store + service (intake/match/decide/export); app decisions move from JSON to SQLite | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 83.94% | none | — |
| 108 | 2026-09-24 | Step 3: audit rows keep candidates shown + snapshot; labelled-pair export with fixed 20% held-out split | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 83.94% | none | — |
| 109 | 2026-09-24 | Step 7: offline MAR geocoder, generic layer snapshots (MAR, OTR ITSPE, CONDORELATE), OTR housing owners incl. condo unit owners, source_record_id off GLOBALID | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 83.94% | none | — |
| 110 | 2026-09-24 | Step 6: merge-control table validated per entry (decision/status/reviewer); builder address dedup key case-folded; repoint_merge_controls.py for refreshes | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 83.94% | none | — |
| 111 | 2026-09-24 | Step 6 completion: registry rebuilt with case-folded dedup (19,053 -> 19,006); merge table re-pointed (44 retired, 6 active); 13 Tier B label rows re-pointed to absorbing rows | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 112 | 2026-09-24 | Step 4: expired-lane result keyed to the entry it was searched for (Gregory's Coffee stale carry-over) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 113 | 2026-09-24 | Step 5: Fellegi-Sunter scorer in shadow (numpy EM, no Splink install); report in docs/fs_shadow, recommends no switch | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 114 | 2026-10-01 | Audit1 fixes 3/6/7: keep_apart vetoes a same-pair merge; missing residential source warns; condo unit owners kept per record | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 115 | 2026-10-03 | LLM shortlist reviewer in shadow (off by default, writes llm_* columns only) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 116 | 2026-10-03 | LLM reviewer: reply budget 8000 tokens, timeout 300s, so reasoning models do not return empty replies | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 117 | 2026-10-03 | LLM reviewer: default model nemotron-3-super (bake-off winner); 403 no longer blamed on the key | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 118 | 2026-10-03 | LLM reviewer out of shadow: reviewer-requested 'Ask AI for a suggestion' button in the app (suggests / leans toward); selects and records nothing | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 119 | 2026-10-03 | LLM reviewer: snapshot_id docstring no longer claims app and shadow share answers (comment only) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 120 | 2026-10-03 | Reviewer UI: legibility pass (contrast >= 4.5:1, 16px body, plain labels), AI box below candidates with track record and Helpful/Wrong feedback (ai_feedback table, schema v3) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 121 | 2026-10-03 | app.py split into ui/ + src/residential_evidence.py (shadow script shares it); scripts/ai_feedback_report.py; Salesforce client (mocked, dry-run default) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 122 | 2026-10-03 | Expired search in batch review (D8 rewritten); Salesforce sends the property ID for housing, never the party hash; clean_batch.py uses the shared housing routing | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 123 | 2026-10-06 | DSLBD CBE list snapshotted from its ArcGIS layer (fetch_layer_snapshot.py dslbd); shipped registry unchanged | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 124 | 2026-10-06 | RentRegistry daily export fetched from the portal's ListExports endpoint when newer than CURRENT (fetch_rentregistry.py); relationship file not rebuilt | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 125 | 2026-10-06 | DSLBD builder reads the adopted snapshot and carries D ids forward (certification, name+address, MAR+name, unique name) via data/reference/dslbd_id_crosswalk.csv; shipped registry unchanged | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 126 | 2026-10-06 | Housing lane rebuilt from the 2026-10-06 RentRegistry snapshot (builder defaults to the adopted snapshot, dated from its manifest); lapsed DSLBD certifications kept in dc_dslbd_lapsed.csv and read by the expired lane | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.13% | none | — |
| 127 | 2026-10-06 | Generic words pinned per registry (generic_tokens.json, pin_generic_tokens.py): a refresh crossing GENERIC_TOKEN_MIN_ROWS is held until accepted (TAX, LEE held). Live DSLBD list installed: 19,036 rows, ids carried forward, 74 lapsed to the expired lane | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 83.94% | none | — |
| 128 | 2026-10-07 | Safety: Streamlit binds 127.0.0.1; AI button needs OAG_ALLOW_EXTERNAL_AI=1 besides the key (no matcher change) | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 129 | 2026-10-07 | Intake: src/intake.py reads CSV/TSV/;// text, Excel (python-calamine) and JSON; finds the header row and sheet; maps headers by synonym and remembers confirmed mappings; placeholders read as blank; blank/footer rows dropped; uploads and stored batches read as text so IDs keep leading zeros (no matcher change) | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 130 | 2026-10-07 | Business location keys: data/reference/dc_business_locations.csv gives each registry business its MAR_ID (98.4%) and SSL (97.4%), published first, offline geocoder for gaps (agrees with published 17,900/17,916); no matcher change | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 131 | 2026-10-07 | Drop 71 BBL rows that duplicate a DSLBD row (src/registry_dedup.py, both builders); re-point 5 Tier B labels to the surviving D rows; re-pin generic words | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.00% | none | — |
| 132 | 2026-10-07 | Opt-in unified search (OAG_UNIFIED_SEARCH=1; src/unified_search.py): one ranked list across storefront, housing and office-nickname candidates, evidence-ranked and never by cross-lane scores; MAR/SSL same-building links; nickname-only capped at MEDIUM (R21 office_nickname); ResidentialIndex.lookup_properties; eval_row --unified-search. Switch off: no output change. Switch on, measured by scripts/measure_unified_search.py: Tier A 200/200 and Tier B unchanged, no row moved, office list empty. pytest 1444 (floor 1444). | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.00% | none | — |
| 133 | 2026-10-07 | Unified search (opt-in): a nickname to one housing property/party lifts an unresolved row to MEDIUM with a suggestion, never an entity (owner ruling 2026-10-07); D7 reworded | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.00% | none | — |
| 134 | 2026-10-07 | R20 policy row lists MEDIUM to match promote_residential_matches (doc-only in code) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.47% · missed-merge 0.98% · count-exact 98.03% · location 84.00% | none | — |
| 135 | 2026-10-10 | Stage 0a structural veto (src/clustering.py): a WRatio-only containment that is not a leading-token prefix, or two single-address stems differing only by DC/WASHINGTON/a state name, is proposed for review instead of merged; splits Aramark stand 201, El Camino DC/LLC, Guerilla Arts Ink | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.43% · missed-merge 0.98% · count-exact 98.94% · location 84.13% | none | — |
| 136 | 2026-10-10 | Claude API provider for the shadow LLM picker (OAG_LLM_PROVIDER=anthropic, src/llm_review_claude.py); default OpenRouter path unchanged. pytest 1473 (floor 1473) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.43% · missed-merge 0.98% · count-exact 98.94% · location 84.13% | none | — |
| 137 | 2026-10-10 | extract_stem keeps structure markers; admission guard: distinctive-token fuzz.ratio < 80 (tokens and joins) blocks compact_sim-only admits | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.02% · missed-merge 0.90% · count-exact 98.64% · location 84.02% | none | — |
| 138 | 2026-10-10 | Merge fix/stem-and-admission-guard into main: Stage 0a veto + stem/admission guard combined | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 139 | 2026-10-10 | Claude provider default model claude-haiku-5-5 (OpenRouter default unchanged); fallbacks sent only to models that support them, not Haiku. pytest 1476 (floor 1476) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 140 | 2026-10-10 | Generic-word pin: a names_hash mismatch now raises GenericPinStaleWarning naming generic_tokens.json and the re-pin command; behaviour unchanged (count rule applies, as before). pytest 1479 (floor 1479) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 141 | 2026-10-10 | Intake picks the delimiter whose header maps best (semicolon files with title rows now read); unified search: a property-targeted nickname never suggests a private individual's name (company party, else withheld label). pytest 1484 (floor 1484) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 142 | 2026-10-10 | clean_batch --store registers CLI batches in the reviewer store; intake drops trailing summary footers; unified_candidates withholds individuals' names; BBL builder strips trailing commas (registry not rebuilt); unified-search pilot expander + office_names.example.csv; scripts/measure_impact.py. pytest 1528 (floor 1528) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 143 | 2026-10-10 | Reviewer name required before Confirm / No match / Confirm all; recorded on every decision and its audit row (no matcher change). pytest 1530 (floor 1530) | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 144 | 2026-10-10 | Reviewer app clusters by brand without changing any row (process_complaints_with_clusters attaches brand_cluster/sub_cluster); held brand merges approved/rejected in the app (store schema v4, audited, store overrides CSV); queue builder skips decided pairs. pytest 1544 (floor 1544) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 145 | 2026-10-10 | fuzzy_match drops containment-only fragments (Maketto alternates M/ETTO gone); residential promotion needs whole-name similarity (C312 Cafe Riggs stays REVIEW in app path); placeholder addresses (N/A, -, unknown...) resolve like blank; expired-lane search reuses indexes keyed on file identity (3.09s -> 0.11s); gate test fails when generic_tokens.json pin does not match the installed registry. pytest 1603 (floor 1603) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 146 | 2026-10-11 | Re-pin inside both registry builders (repin, atomic write); pin_status; eval_row reports pin and --check fails when unpinned | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 147 | 2026-10-11 | Expired lane skips the approved mapping | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 148 | 2026-10-12 | Integrate 2026-10-11: drift report (step 3), rental_vocabulary_only stage R14a (T015), apostrophe fuse at suggestion retrieval (Gregory's), residential guard + AppTest picker tests; floor 1632 | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 149 | 2026-10-18 | Real-data fixes 1: lone-word HIGH cap (R8a lone_word_overlap), typo fallback only for tokens unknown to the registry, NaN-safe sub-cluster spot check; floor 1641 | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 150 | 2026-10-18 | Real-data fixes 2: partial name with no address never MEDIUM (owner 2026-10-18; R9c partial_name_no_address), wrong-number MEDIUM with unexplained registry word withheld (R9d), veto escape when registry name leads the entered name (WP Company); floor 1654 | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 151 | 2026-10-18 | Real-data fixes 3: financial-services vocabulary declared non-brand (FINANCIAL_SERVICES_WORDS, 32 words, owner 2026-10-18); CFPB REVIEW 693->550, NO_MATCH 309->452, H/M rows unchanged; floor 1656 | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 152 | 2026-10-24 | Add OAG_DEMO_MODE for a public synthetic-data deployment | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 153 | 2026-10-27 | Word statistics count storefront rows only; drop street-echo candidates in address disambiguation (housing shadow 200/200) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 154 | 2026-10-27 | Housing shadow script scores tenant label sets; add tenant_cases_v2_housing_pool (5 rows, pool 4/5) | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 155 | 2026-10-27 | D7 halfway: residential step records property_id (MAR/SSL/address key) and raises a routed tenant row naming one corporate party to MEDIUM (tenant_cases_v1: 10 of 18 routed rows) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | keep D7's model and let them meet halfway |
| 156 | 2026-10-27 | Cleanup: stale housing/registry comments corrected; dense-premise figures re-derived (next group 49) and guarded by a test | 44/44 45/45 21/21 90/90 = 200/200 | not run | none | — |
| 157 | 2026-10-27 | Rental rules: routed tenant rows with a property but no party get note residential_property_only (R24, tier unchanged); rental-word list and NO_MATCH promotion exclusion measured and documented | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 158 | 2026-10-29 | Property-only tenant rows rise from NO_MATCH to REVIEW (R24) | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | Make them REVIEW |
| 159 | 2026-10-29 | LLM review withholds every party sharing a withheld party's name | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 160 | 2026-10-29 | Opt-in OAG_CLAUDE_EFFORT; Claude replies report token usage | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 161 | 2026-10-29 | Demo: housing-mixed demo file in data/demo/, registry search by address, plainer review copy | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
| 162 | 2026-11-02 | Prebuilt residential index (load_or_build_index) and shared demo match cache; no matching change | 44/44 45/45 21/21 90/90 = 200/200 | wrong-merge 0.00% · missed-merge 0.90% · count-exact 99.24% · location 84.15% | none | — |
