# CODEMAP

The OAG Consumer Complaint Entity Cleaner standardizes messy consumer-typed business names and addresses against a DC storefront registry using fuzzy matching, address disambiguation, clustering, and fallback search nets. A separate reviewer-only residential lane resolves a property first and then exposes dated, role-specific party relationships for human selection; it never mixes rental licenses into storefront fuzzy matching. Newly arriving agents should start by reading `README.md` for tool capabilities and architecture, `ROADMAP.md` for active project scope, and `EVAL.md` for evaluation standards and status. The core cleaning and resolution logic lives in `src/`, while entry points and benchmark harnesses are located in `scripts/`.

**This file describes purpose, not status.** Progress, open work, and measured
results live in `ROADMAP.md` and `EVAL.md`. If this file and one of those
disagree about whether something is done, this file is wrong by construction —
it does not track that.

**Verified against commit:** eb955f3

## Orientation

| If you need to… | Go to |
|---|---|
| modify matching, clustering, address parsing, or review queue logic | `src/` |
| run evaluation benchmarks, profile performance, or rebuild registries | `scripts/` |
| run unit test suites or add regression coverage | `tests/` |
| review architectural specs and task implementation briefs | `docs/tasks/` |
| inspect reference business registries and source provenance | `data/reference/` |
| check frozen benchmark labels or evaluate cluster scoring | `data/eval/` |

**Residential data flow:** approved BBL (plus an optional exact corporate
crosswalk) → `build_residential_reference.py` → ignored local
`dc_residential_relationships.csv.gz` → cached `ResidentialIndex` in `app.py`
→ property-scoped reviewer candidates → explicit selection with role and source
provenance in the exported final fields. It never enters the storefront
registry or automatic resolver.

## Folder reference

### `repo root (top level)`

Contains repository configuration, dependency definitions, the Streamlit reviewer application, and foundational documents establishing project scope, authority, and status. An agent comes here to identify project boundaries, check evaluation benchmarks, review dependencies, or run the interactive reviewer.

| File | Purpose | Gotcha |
|------|---------|--------|
| `app.py` | Provides a Streamlit interface for OAG reviewers to inspect held-back matches, resolve queues, and export cleaned complaints. | `.venv/bin/streamlit run app.py` |
| `README.md` | Explains the tool's purpose for users, detailing what the cleaner standardizes, what it deliberately avoids, and confidence flags. | — |
| `ROADMAP.md` | Defines active project scope, superseding scope assumptions in `docs/archive/AUTOPSY_2026-07-26.md` and prior handoffs. | Do not revive §1.2 or §5.2 from the deleted file — the decision against them is newer than it is. |
| `EVAL.md` | Defines the five evaluation rules, the three tiers, and the compact scoreboard from row 99 on. | Rows are appended by `scripts/eval_row.py`, never typed or edited. Rows 0–98 are in `EVAL_ARCHIVE.md`. |
| `docs/archive/AUTOPSY_2026-07-26.md` | Diagnoses why the project circled and inventories existing codebase components without providing a backlog, priorities, or next steps. | Contains no backlog, priorities, or next steps; deferred to the roadmap. |
| `AGENTS.md` | The working agreement for coding agents: evaluation rules, protected paths, definition of done, scope, environment. | Protected edits need an `Owner-Decision:` commit trailer quoting the owner. |
| `.githooks/commit-msg` | Enforces Rule 2: blocks a commit that edits a protected label set or scorer, or lowers a number in `eval/targets.json`, unless the message carries an `Owner-Decision:` trailer. | The only approval gate; the older `pre-commit` env-var gate is gone. |
| `.githooks/pre-push` | Runs pytest against `pytest_floor` and Tier A against its targets, both read from `eval/targets.json`. | Verifies only; it never writes to an eval file. |
| `.github/workflows/eval.yml` | Runs pytest and `scripts/eval_row.py --check` on push and pull request. | **The repo has no git remote, so this never fires — `.githooks/pre-push` is the gate that actually runs.** |
| `requirements.txt` | Lists required third-party Python dependencies for fuzzy matching, address parsing, testing, reviewer UI, and local semantic embeddings. | — |
| `.gitignore` | Prevents local virtual environments, test/build caches, raw inputs, and stray root-level pipeline outputs from entering version control. | — |
| `column_mapping.py` | Maps a differently-named export's headers onto the two columns the pipeline accepts. | — |
| `ARCHITECTURE.md` | Records the settled design decisions (D1-D11) and the confidence policy. | Owner rulings; propose changes rather than edit them. |
| `EVAL_ARCHIVE.md` | Holds scoreboard rows 0-98, moved out of `EVAL.md`. | — |
| `eval/targets.json` | Holds every governed number, including the Tier A targets and `pytest_floor`. | Lowering a number needs an `Owner-Decision` trailer. |
| `eval/tier_a_baseline.csv` | Stores the per-complaint Tier A decisions that `scripts/eval_row.py` diffs against. | — |
| `config/salesforce_mapping.example.json` | Example field mapping for the Salesforce client. | — |
| `.streamlit/config.toml` | Sets the reviewer app's Streamlit theme and options. | — |
| `api_smoke.csv` | A one-row complaints file for smoke-testing the intake path. | — |

### `src/`

Holds the core entity resolution pipeline, normalization rules, clustering logic, and review-queue processing modules. Agents come here to modify matching algorithms, adjust address parsing and guardrails, or maintain fallback candidate generators.

| File | Purpose | Gotcha |
|------|---------|--------|
| `__init__.py` | UNCLEAR — no docstring; defines no top-level names. | — |
| `aliases.py` | Expands known DC business abbreviations and colloquial shorthand into canonical names before fuzzy and API matching. | Only add unmistakable DC institutions with aliases specific enough to avoid matching unrelated names. |
| `api_resolve.py` | Queries the Foursquare Places API as an opt-in fallback to propose candidates for unresolved complaints. | Confidence is always capped at MEDIUM and hit entities must independently re-match a registry row. |
| `brand_merge_decisions.py` | Loads reviewer decisions on narrow-margin brand merges from CSV to apply or permanently block proposed merges in Stage 0a. | Fails closed to an empty lookup on any schema, format, or duplicate conflict error. |
| `clean_addresses.py` | Normalizes, parses, and standardizes raw complaint address strings into canonical formats using usaddress with regex fallbacks. | — |
| `clean_names.py` | Normalizes business names, classifies candidate matches, and performs fuzzy matching against the registry index. | Supplied name_choices must be built from the same reference_df without reordering, as insertion order breaks ties. |
| `clustering.py` | Groups raw complaint records into brand clusters and location sub-clusters prior to entity resolution. | — |
| `config.py` | Defines global scoring thresholds, default geography, and generic word lists used across resolution modules. | Thresholds are settled for the current registry size; do not recalibrate unless the registry is rebuilt. |
| `disambiguate.py` | Resolves ambiguous or tied name matches by evaluating brand-token overlap, address consistency, and co-located registry businesses. | Precomputed index iteration order is load-bearing for tie-breaking duplicate names and must not be reordered. |
| `embedding_resolve.py` | Generates semantic candidate matches over the registry using a local BGE embedding model for unresolved complaints. | Apply the BGE query prefix to query names only, never to the cached corpus embeddings. |
| `entity_group_mapping.py` | Loads the reviewer-approved entity-group mapping used as a last-resort tie-break for address-tied candidates. | Fails closed to an empty mapping on any validation error, missing column, or stale entity ID. |
| `entity_ids.py` | Generates deterministic, content-derived hexadecimal entity identifiers from business names and addresses to maintain stable IDs across registry rebuilds. | Do not decrease the 12-digit hash length, sized to prevent collisions across large registry rebuilds. |
| `pipeline.py` | Orchestrates complaint resolution across fuzzy matching, clustering, address disambiguation, fallback nets, and output generation. | Never overwrites original complaint name and address columns; suggestion columns must not be copied across sub-clusters. |
| `residential.py` | Defines the separate residential relationship schema, one-time property indexes, residential routing, and property-first candidate lookup. | Never search party names globally or infer common control from shared agents, addresses, or fuzzy similarity. |
| `reviewer_aliases.py` | Stores reviewer-taught nickname expansions as JSON and installs them as an overlay on the curated alias table. | Stores names only, never entity_ids: an expansion still has to clear the fuzzy match and both address nets, so its guarantee is never-AUTO rather than always-REVIEW. |
| `review.py` | Implements review-queue logic, decision storage, candidate preparation, and English explanations for the reviewer application. | Contains queue business logic separate from Streamlit UI to enable headless unit testing under pytest. |
| `unified_search.py` | Opt-in trial (`OAG_UNIFIED_SEARCH=1`): ranks storefront, housing and office-nickname candidates in one list, links same-building candidates by MAR ID or SSL, and lifts a nickname-only match to MEDIUM. | Never compares fuzzy scores across lanes and never merges a storefront and a housing record (D7). A housing candidate never sets `entity_id`; it changes `confidence` only as a nickname target, and then only to MEDIUM. |
| `suggestions.py` | Computes deterministic, display-only branch suggestions ranked by address proximity for human review of held-back complaints. | Strictly display-only; outputs must never feed back into automated resolver decisions or mutate resolver state. |
| `confidence_policy.py` | Holds the confidence policy: the owner-signed ceilings on the highest tier a complaint may earn, and the rule table the pipeline's reason codes must follow. | — |
| `decision.py` | Runs the second phase of resolution: passes a resolved proposal through the evidence stages that set its final tier and reason code. | — |
| `expired_lane.py` | Searches expired storefront licences when a reviewer asks for a second look at a REVIEW or NO_MATCH row. | Reviewer-triggered and capped; it never runs automatically and never displaces the active-licence pass. |
| `fs_scorer.py` | Scores candidate matches with a Fellegi-Sunter model so `scripts/fs_shadow.py` can compare it with the rules. | The pipeline never calls it. |
| `id_carryforward.py` | Keeps a business's registry id when a refreshed source file describes the same business again. | — |
| `intake.py` | Turns an uploaded Excel or CSV export into the complaints table the matcher reads, and reports how it read the file. | — |
| `llm_review.py` | Sends a held row's reviewer shortlist to an outside model that picks one candidate or none, in shadow. | Changes no shipped outcome. |
| `llm_review_claude.py` | Provides the Claude API transport that `src/llm_review.py` uses when the provider is `anthropic`. | — |
| `mar_geocode.py` | Resolves a DC street address to a MAR address point offline, against a MAR snapshot. | An address resolves to a building, never to a unit. |
| `plain_labels.py` | Supplies plain-English labels for the housing and contact evidence and party roles a reviewer reads. | Pure text helpers with no Streamlit import. |
| `registry_dedup.py` | Drops a BBL storefront row that duplicates a DSLBD row when the merged registry is built. | — |
| `registry_search.py` | Searches the business registry by name for a reviewer's manual lookup. | — |
| `registry_snapshot.py` | Fetches, validates, diffs, adopts and rolls back snapshots of the authoritative registry datasets. | — |
| `residential_evidence.py` | Attaches reviewer-only housing evidence to a processed batch, and promotes a REVIEW storefront row when the rental registry confirms it. | Routing never moves a decision; promotion is a separate step. |
| `residential_sources.py` | Lists the residential relationship files that `app.py` and `scripts/clean_batch.py` both load, and the cache key that tracks them. | — |
| `salesforce_client.py` | Upserts decided complaints to Salesforce by external ID, or writes the requests for review. | A dry run makes no network call. |
| `service.py` | Exposes the four service operations (intake, match, review decision, export) that the reviewer app and other callers use without touching storage. | — |
| `store.py` | Persists intake batches, match results, reviewer decisions and their audit trail in SQLite. | The only code that touches the database file. |
| `uploads.py` | Reads an uploaded complaints file into a DataFrame. | — |

### `scripts/`

Contains standalone CLI scripts for benchmark evaluation, registry ingestion, performance profiling, and error diagnosis. Agents come here to run evaluation harnesses, score cluster outputs, rebuild reference tables, or benchmark pipeline runtime.

| File | Purpose | Gotcha |
|------|---------|--------|
| `baseline_clusters.py` | Generates reference baseline clusterings to provide comparative benchmarks for Tier B clustering evaluation. | `PYTHONPATH=. .venv/bin/python scripts/baseline_clusters.py --which stem --out <path>` |
| `bench_pipeline.py` | Measures wall-clock execution time and invocation counts across hot pipeline functions without profiler overhead. | `.venv/bin/python -u scripts/bench_pipeline.py` |
| `build_approved_brand_merges.py` | Compiles a brand-merge decisions CSV from a reviewed queue, carrying only explicit APPROVED or REJECTED decisions. | `PYTHONPATH=. .venv/bin/python scripts/build_approved_brand_merges.py --queue <path>` |
| `build_approved_entity_group_mapping.py` | Compiles an approved source-to-canonical entity mapping CSV from human-reviewed queue rows and registry data. | `PYTHONPATH=. .venv/bin/python scripts/build_approved_entity_group_mapping.py` |
| `build_brand_merge_review_queue.py` | Generates a human-review queue CSV of narrow-margin brand merges declined by Stage 0a clustering. | `PYTHONPATH=. .venv/bin/python scripts/build_brand_merge_review_queue.py --input <path>` |
| `build_cluster_labels.py` | Derives candidate brand roots from registry name prefixes for human adjudication and freezes reviewed cluster labels. | `PYTHONPATH=. .venv/bin/python scripts/build_cluster_labels.py --stage candidates` |
| `build_entity_group_review_queue.py` | Generates a human-review queue CSV proposing same-premise duplicate entity groups from the business registry. | `PYTHONPATH=. .venv/bin/python scripts/build_entity_group_review_queue.py` |
| `build_reference_from_bbl.py` | Filters raw BBL active storefront records and standardizes addresses to build or update reference registry rows. | `.venv/bin/python scripts/build_reference_from_bbl.py --input <path> --write` |
| `build_residential_reference.py` | Builds the separate, property-to-party BBL rental-license relationship export, optionally adding unique exact corporate-file crosswalks. | Never append its output to `dc_businesses.csv`; BBL party/contact fields are not proof of OTR ownership or management. |
| `build_reference_from_dslbd.py` | Parses certified business enterprise exports to build and update reference registry rows with content-derived IDs. | `.venv/bin/python scripts/build_reference_from_dslbd.py --input <path> --write` |
| `diagnose_cvs_regression.py` | Traces pipeline scoring, candidate ranking, and guardrail decisions to diagnose specific regression test cases. | `.venv/bin/python scripts/diagnose_cvs_regression.py` |
| `diagnose_generic_phrases.py` | Audits registry business names where the phrase rescue treats individually generic words as distinctive brand combinations. | `PYTHONPATH=. .venv/bin/python scripts/diagnose_generic_phrases.py` |
| `diagnose_merge_evidence.py` | Analyzes and reports the distribution of classifier evidence behind Stage 0a brand merges over a labeled corpus. | `PYTHONPATH=. .venv/bin/python scripts/diagnose_merge_evidence.py --input <path>` |
| `diagnose_ordinal_collision.py` | Measures whether ordinal street name collisions in the registry cause incorrect entity resolutions or absorb typos. | `PYTHONPATH=. .venv/bin/python -u scripts/diagnose_ordinal_collision.py [N] [SEED]` |
| `diagnose_quadrant_flip.py` | Measures the frequency with which flipping address quadrants causes the pipeline to assert an incorrect entity. | `PYTHONPATH=. .venv/bin/python -u scripts/diagnose_quadrant_flip.py [N] [SEED]` |
| `diagnose_suggestion_sources.py` | Compares the accuracy and coverage of name-fuzzy alternates against address-aware branch suggestions on held-back complaints. | `PYTHONPATH=. .venv/bin/python -u scripts/diagnose_suggestion_sources.py` |
| `embedding_smoke.py` | Smoke-tests nearest-neighbor retrieval from the cached registry embedding index against representative test queries. | `PYTHONPATH=. .venv/bin/python scripts/embedding_smoke.py` |
| `eval_against_labels.py` | Evaluates pipeline resolution accuracy against labeled test sets, reporting per-row passes and outcome matches. | `.venv/bin/python scripts/eval_against_labels.py --labels <path>` |
| `eval_path_agreement.py` | Compares resolution outputs between the row-by-row and clustered pipeline paths across Tier A evaluation sets. | `.venv/bin/python -u scripts/eval_path_agreement.py` |
| `measure_unified_search.py` | Runs Tier A, the tenant cases and path agreement with the unified search off and on, and prints every row that moved and the lane statistics. | `PYTHONPATH=. .venv/bin/python scripts/measure_unified_search.py [--tier-b]` |
| `probe_cdist_batching.py` | Benchmarks batched distance matrix calculations against per-query extraction to evaluate potential fuzzy matching speedups. | `.venv/bin/python -u scripts/probe_cdist_batching.py` |
| `probe_oracle_resolution_ceiling.py` | Measures the maximum possible resolution accuracy by injecting known-correct candidate entities directly into pipeline guardrails. | `PYTHONPATH=. .venv/bin/python scripts/probe_oracle_resolution_ceiling.py` |
| `profile_disambiguate.py` | Captures, profiles, and ablates address disambiguation execution to identify performance bottlenecks across registry scans. | `.venv/bin/python -u scripts/profile_disambiguate.py` |
| `rekey_entity_ids.py` | Migrates legacy positional entity IDs in evaluation datasets and tests to deterministic content-derived hashes. | One-shot migration: reference file must not be rebuilt before running `PYTHONPATH=. .venv/bin/python scripts/rekey_entity_ids.py --apply`. |
| `score_clusters.py` | Scores cluster predictions against frozen Tier B labels, reporting pairwise precision, recall, and determinism metrics. | `PYTHONPATH=. .venv/bin/python scripts/score_clusters.py --clusters <path>` |
| `ai_feedback_report.py` | Reports how reviewers respond to the AI suggestion, as a drift signal. | — |
| `bbl_activity.py` | Classifies BBL activities for the storefront and housing lanes, shared by the builders. | Unknown activities stop the build; blank ones are quarantined from both lanes. |
| `build_business_locations.py` | Gives every registry business a MAR address point and tax parcel, written to `data/reference/dc_business_locations.csv`. | Writes only with `--write`. |
| `build_contact_reference.py` | Builds the registered-agent and point-of-contact side table keyed by `entity_id`. | — |
| `build_otr_owner_reference.py` | Builds dated owner-of-record relationships from OTR's tax extract for the residential lane. | — |
| `build_rentregistry_reference.py` | Builds owner, property-manager and registered-agent relationships from RentRegistry registrations, keyed to the same property ids as the BBL builder. | — |
| `build_stress_cases_150.py` | Builds the 150-row stress set by perturbing registry names and addresses. | — |
| `build_stress_set_report.py` | Runs the pipeline over the stress set and records, per row, which route produced its confidence. | Read-only against every protected path. |
| `clean_batch.py` | Cleans a large complaint export unattended from the command line. | — |
| `diagnose_ordinal_guard.py` | Measures what an exact-ordinal identity guard would cost on the current code. | — |
| `diagnose_tenant_cases.py` | Reports whether tenant-shaped complaints parse and where they land in the storefront and residential lanes. | Redacts individual parties from its output. |
| `export_labelled_pairs.py` | Exports reviewer decisions as labelled pairs, split into train and held-out files. | Use the held-out file for final evaluation only, never for tuning. |
| `fetch_layer_snapshot.py` | Snapshots a DC GIS layer (MAR, OTR ITSPE, CONDORELATE or DSLBD) and adopts it if it validates. | — |
| `fetch_rentregistry.py` | Downloads the RentRegistry export when it is newer than the adopted one. | Exits 1 when the new file fails validation. |
| `fs_shadow.py` | Runs the Fellegi-Sunter scorer beside the rules and writes a comparison report. | Changes no shipped outcome. |
| `import_review_state.py` | Imports the JSON reviewer decisions into the SQLite store once. | — |
| `llm_review_shadow.py` | Runs the LLM shortlist picker in shadow over held rows and writes a report. | Changes no shipped outcome; `--dry-run` skips the model calls. |
| `measure_impact.py` | Runs the reviewer pipeline over one complaints file twice and reports how the decisions differ between two git refs or two environment settings. | — |
| `migrate_approved_mapping.py` | Re-points `approved_entity_group_mapping.csv` at a rebuilt registry. | — |
| `pin_generic_tokens.py` | Pins which registry words count as generic, writing `data/reference/generic_tokens.json`. | Reports what a candidate registry would change unless told to adopt. |
| `policy_category_map.py` | Prints which confidence-policy rule and ceilings each Tier A test category reaches. | — |
| `probe_residential_coverage.py` | Probes how often the residential lane finds the building a tenant means. | A probe, not a scorer: it reads no label file and writes nothing. |
| `produce_cluster_eval.py` | Produces the clustered-pipeline CSV that the frozen Tier B scorer consumes. | Truth columns identify rows and are never passed to the pipeline. |
| `registry_snapshot.py` | Command-line front end to `src/registry_snapshot.py`: fetch, status, import, adopt and roll back registry snapshots. | — |
| `rekey_to_licence_ids.py` | Migrates content-hash `B` ids to DC licence-number `BL` ids through a crosswalk. | One-shot migration. |
| `repoint_merge_controls.py` | Re-applies the merge-control table to a rebuilt registry. | — |
| `salesforce_sync.py` | Sends a batch's decided complaints to Salesforce, or writes the requests for review. | Dry run by default; a live run needs `--live` and the SF credentials in the environment. |

### `tests/`

Contains automated pytest unit and regression test suites protecting the entity resolution pipeline, address parsing, and review queue logic. Agents come here to run test suites or add regression tests when modifying matching rules or guardrails.

| File | Purpose | Gotcha |
|------|---------|--------|
| `__init__.py` | UNCLEAR — no docstring; defines no top-level names. | — |
| `test_aliases.py` | Verifies business alias expansion for bare shorthand, trailing location qualifiers, punctuation variants, and word boundary constraints. | — |
| `test_api_resolve.py` | Verifies Foursquare API search parsing, failure handling, caching, confidence capping at MEDIUM, and unparseable address lead generation. | — |
| `test_app.py` | Protects reviewer app manual search, registry choice lookups, and batch review UI rendering from runtime errors. | — |
| `test_build_approved_entity_group_mapping.py` | Protects the mapping builder's two-tier address guard: a differing street line is always refused, a differing unit only with a reviewer's acknowledgement token. | Every test asserts its own precondition against the real registry, so a registry edit fails the test rather than passing it vacuously. |
| `test_clean_addresses.py` | Protects address normalization, cross-street and OCR correction, compass-letter street recovery, and intersection detection. | — |
| `test_clean_names.py` | Protects name normalization, fuzzy match scoring, generic token identification, distinctive phrase rescues, and precomputed registry index ordering. | — |
| `test_clustering.py` | Protects brand stem clustering, containment merges, generic street collision guards, location sub-clustering, and clustering determinism. | — |
| `test_disambiguate.py` | Protects address-assisted disambiguation, quadrant conflict guards, possessive handling, unique co-location resolutions, and approved mapping tie-breaking. | — |
| `test_embedding_resolve.py` | Protects semantic embedding candidate selection, single-survivor resolution, tie-window enforcement, and address guardrails using mock vectors. | — |
| `test_entity_group_mapping.py` | Protects approved entity-group mapping validation, ensuring failed loads disable gracefully with warnings rather than partial mappings. | — |
| `test_entity_ids.py` | Protects entity identifier stability against row additions, reordering, deletions, case drift, and normalization collisions. | — |
| `test_merge_evidence.py` | Protects classifier predicates and structured log generation for Stage 0a merge evidence without altering cluster assignments. | — |
| `test_merge_veto.py` | Protects Stage 0a narrow-margin merge veto behavior, approved decision overrides, and fail-closed decision loader handling. | — |
| `test_pipeline.py` | Protects end-to-end pipeline execution, clustered member resolution, alternate column generation, and display-only suggestion isolation. | — |
| `test_residential.py` | Protects property-first lookup, locator intersection, alias ranking, temporal fields, role preservation, and residential routing. | A party name alone must not retrieve an unrelated property. |
| `test_build_residential_reference.py` | Protects BBL housing filtering, conservative party fallback, exact-only corporate linking, stable IDs, and no shell collapse. | BBL party/contact fields must not become ownership or control evidence. |
| `test_reviewer_aliases.py` | Gates reviewer-taught aliases on the hostile case first: a deliberately wrong alias must never reach AUTO, proven against an ablation of both address nets. | — |
| `test_review.py` | Protects review queue bucketing, decision persistence, export generation, candidate ordering, and jargon-free explanations. | — |
| `test_suggestions.py` | Protects display-only brand branch suggestion ranking, direction conflict formatting, evidence serialization, and registry shuffle invariance. | — |
| `conftest.py` | Provides the session-scoped registry indexes that tests needing the real registry share. | — |
| `test_ai_feedback_report.py` | Covers `scripts/ai_feedback_report.py`: reviewer verdicts on the AI joined to their decisions. | — |
| `test_app_legibility.py` | Guards the reviewer app's colour contrast, type size and line measure against WCAG 2.2. | — |
| `test_bbl_housing_split.py` | Checks that BBL activity governs both lanes even when subtype is absent or contradictory. | — |
| `test_build_reference_from_bbl.py` | Covers `scripts/build_reference_from_bbl.py`: dedup against prior BBL rows and placeholder cities. | — |
| `test_build_rentregistry_reference.py` | Covers the RentRegistry relationship adapter. | — |
| `test_business_locations.py` | Covers `scripts/build_business_locations.py`: durable location keys per business. | — |
| `test_clean_batch.py` | Covers the headless large-file CLI on small fixtures. | — |
| `test_column_mapping.py` | Covers `column_mapping.py`: differently-named export columns reach the pipeline. | — |
| `test_commit_msg_hook.py` | Covers the commit-msg hook: protected edits need an `Owner-Decision` trailer. | — |
| `test_confidence_ceilings_adversarial.py` | Checks the confidence ceilings against addresses written from the policy and found in no label set. | — |
| `test_confidence_policy.py` | Checks that ceilings bound every output and that the rule table names every reason code and tier the pipeline produces. | — |
| `test_config_claims.py` | Binds the document frequencies quoted in `src/config.py` comments to the registry they describe. | — |
| `test_data_flow_claims.py` | Binds the data-flow claims made to IT reviewers to the files they describe. | — |
| `test_decision.py` | Checks that each decision stage is pure and that stage order matches the rule table. | — |
| `test_diagnose_tenant_cases.py` | Covers `scripts/diagnose_tenant_cases.py`, chiefly its redaction of individual parties. | — |
| `test_eval_row.py` | Covers `scripts/eval_row.py`: the per-row diff and the scoreboard line it writes. | — |
| `test_expired_lane.py` | Checks that the expired-licence lane is reviewer-triggered, capped and never displaces pass one. | — |
| `test_fs_scorer.py` | Covers `src/fs_scorer.py` against pairs drawn from a known model. | — |
| `test_generic_pin.py` | Checks that a pinned generic-token list keeps a registry refresh from flipping a word silently. | — |
| `test_held_merges_ui.py` | Covers the batch review page's handling of held merges: list, approve, reject, and the next run's behaviour. | — |
| `test_id_carryforward.py` | Covers `src/id_carryforward.py`: registry ids survive a refreshed source file. | — |
| `test_intake.py` | Covers `src/intake.py`: messy uploads become the complaints table. | — |
| `test_labels.py` | Checks that reviewer actions become labelled pairs with a fixed held-out split. | — |
| `test_llm_review.py` | Covers the shadow shortlist picker with its HTTP seam replaced. | No network. |
| `test_llm_review_claude.py` | Covers the Claude provider of the shadow picker against a mock HTTP transport. | No network. |
| `test_llm_review_shadow.py` | Covers the pure parts of `scripts/llm_review_shadow.py`: routing copy and measurement functions. | — |
| `test_mar_geocode.py` | Covers offline MAR geocoding, the generic layer snapshot, OTR owners and condo buildings. | No test touches the network or `data/raw`. |
| `test_measure_impact.py` | Covers `scripts/measure_impact.py`: the diff and report logic, plus one end-to-end run. | — |
| `test_multiple_business_names.py` | Sets precision gates for detecting several businesses in one respondent field. | — |
| `test_produce_cluster_eval.py` | Covers `scripts/produce_cluster_eval.py`. | — |
| `test_registry_dedup.py` | Covers `src/registry_dedup.py`: a BBL copy of a DSLBD row is dropped and the DSLBD row survives. | — |
| `test_registry_search.py` | Covers the reviewer's manual registry search without Streamlit. | — |
| `test_registry_snapshot.py` | Covers registry snapshot retrieval, validation, diff, adoption and rollback against a fake ArcGIS session. | No network. |
| `test_rentregistry_snapshot.py` | Covers the RentRegistry fetcher: download only a new export and hold back one that lost columns or rows. | No network. |
| `test_residential_evidence.py` | Covers the housing evidence step apart from any UI: routing, promotion and their combination. | — |
| `test_residential_sources.py` | Covers the shared multi-source residential loader and its cache invalidation. | — |
| `test_run_versioning.py` | Checks that the run, pipeline and reference version columns move when the thing they version moves and only then. | — |
| `test_salesforce_client.py` | Covers the Salesforce client against a mocked HTTP seam only. | — |
| `test_store_service.py` | Covers the SQLite store and the intake, match, decide, export service. | — |
| `test_stress_set_report.py` | Binds the stress report script's replicated pre-nets to the pipeline's. | — |
| `test_unified_search.py` | Covers the opt-in unified search over invented registry, housing and office-list fixtures. | — |

### `ui/`

Holds the reviewer app's presentation layer. An agent comes here to change how a mode, a control or a piece of evidence looks; queue and matching logic stay in `src/`.

| File | Purpose | Gotcha |
|------|---------|--------|
| `ui/__init__.py` | Marks the reviewer app's presentation layer: styles, shared components and the three modes. | — |
| `ui/bulk_clean.py` | Implements the mode that cleans a large file unattended and queues only the rows a person must decide. | — |
| `ui/components.py` | Holds render helpers shared by the three modes, each drawing one piece of evidence or one control. | Every value interpolated into HTML goes through `_safe()`. |
| `ui/data.py` | Provides paths, cached loaders and the cached pipeline run for the reviewer app. | — |
| `ui/decision_controls.py` | Draws the decision panel for one queued row in the batch review mode. | — |
| `ui/review_batch.py` | Implements the mode that uploads complaints, works the queue and exports a cleaned file. | — |
| `ui/single_lookup.py` | Implements the mode that looks up one business. | — |
| `ui/styles.py` | Defines the reviewer app's stylesheet and confidence colours. | `tests/test_app_legibility.py` parses `CUSTOM_CSS` and `CONFIDENCE_STYLE`. |

### `docs/tasks/`

Holds individual task implementation briefs specifying feature architectures, bug fixes, and performance optimization requirements. Agents visit this directory to review technical specifications, constraints, and scope boundaries for specific units of work.

| File | Purpose | Gotcha |
|------|---------|--------|
| `TASK_A_cluster_eval_harness.md` | Specifies building a frozen evaluation label set and scoring harness to measure per-entity complaint counting accuracy. | Carries no status authority; done-ness lives in the evaluation scoreboard. |
| `TASK_B_clustering_pass.md` | Specifies implementing a two-tier complaint clustering pass with brand-level counting clusters and location-level resolution sub-clusters. | Resolutions must run strictly at location sub-clusters, never at brand clusters. |
| `TASK_C122_governance_decision.md` | Records the authorized correction of C122 from an unrelated MEDIUM entity assignment to blank/REVIEW, the resulting Rule 5 block break, and the later demotion-only resolution. | Do not restore the old unrelated entity label or use C122 to justify automatic challenger redirection. |
| `TASK_ROW_REGISTRY_CHALLENGER_DEMOTION.md` | Records the indexed paired-evidence safety gate, its demotion-only boundary, population probes, exact Tier B parity, and runtime measurements. | A competitor may justify demoting the selected entity without justifying redirection; automatic replacement still requires a separate positive population probe. |
| `TASK_CLUSTER1_blank_address_subcluster.md` | Specifies preventing unparseable and blank address rows from being admitted into located sub-clusters during clustering. | Scope is limited to `src/clustering.py`; do not modify pipeline spot-check logic or disagreement guards. |
| `TASK_DELEGATED_codemap_and_ci.md` | Specifies refreshing the repository codemap and establishing a Tier A evaluation and unit testing CI gate. | Must be executed in a dedicated worktree with zero modifications to protected evaluation files. |
| `TASK_INSTR1_merge_evidence.md` | Specifies recording classifier evidence behind Stage 0a brand merges to evaluate the impact of demoting ambiguous merges. | Must change zero cluster assignments; diffs altering brand or sub-cluster values are invalid. |
| `docs/archive/tasks/TASK_MULTITENANT_reviewer_rank_tie_break.md` | Records the shared-premises population probe, the refused broad ranker, and the duplicate-identity-only resolver tie-break. | Reviewer categories may resolve only duplicate rows with one normalized registered name; never rank different tenants automatically. |
| `docs/archive/tasks/TASK_PERF1_hoist_name_index.md` | Specifies hoisting precomputed registry name choices out of repeated fuzzy matching calls without changing resolution outputs. | Changes must produce byte-identical matching output without altering score rankings or tie-break order. |
| `docs/archive/tasks/TASK_PERF5_disambiguate_step1_scan.md` | Specifies precomputing token overlap indexes and optimizing candidate scans during address disambiguation without changing outputs. | Do not edit `src/suggestions.py`; changes must preserve exact byte-identical outputs across all evaluation sets. |
| `docs/archive/tasks/TASK_PERF6_suggestions_registry_scan.md` | Records the reviewer-suggestion scan hoist, exact full-output equivalence gate, and measured clustered-pipeline speedup. | Candidate order comes from `registry_tokens`; fetch full rows from `reference_by_id` only after exact brand admission. |
| `TASK_RESOLVE1_exact_name_identity_escape.md` | Specifies allowing exact character-for-character registered name matches to bypass the generic-token veto. | Changes only the identity escape predicate; word lists and scoring thresholds must not be edited. |
| `TASK_RESOLVE2_ocr_ordinal_street_repair.md` | Specifies extending glyph-substitution OCR repair from house numbers to numbered ordinal street names under vocabulary checks. | Does not change `_STREET_NAME_MATCH_THRESHOLD`; depends on RESOLVE-1 landing first. |
| `TASK_RESOLVE3_street_transposition_repair.md` | Specifies admitting single adjacent transpositions for unrecognized street names matching registry streets. | Reuses vocabulary guard from RESOLVE-2; does not lower `_STREET_NAME_MATCH_THRESHOLD`. |
| `TASK_RESOLVE4_c028_label_question.md` | Documents evidence and owner authorization for correcting the benchmark label on test row C028. | Label changes require written owner decision and recording in EVAL.md under Rule 5. |
| `docs/archive/tasks/TASK_RESIDENTIAL1_property_first_research_card.md` | Records the first residential increment: a separate, property-first reviewer research card backed by a locally generated relationship export. | It is lead-only, preserves distinct party roles and provenance, and has no residential accuracy evaluation yet. |

### `docs/tasks/closed/`

Holds briefs whose work is finished — adopted, or closed as a negative result. They are kept because several are the only surviving record of *why* something was not built, and `ROADMAP.md` cites them. Nothing here is a live instruction: do not pick a brief out of this directory and implement it. `TASK_RESOLVE4_c028_label_question.md` deliberately stays in `docs/tasks/` despite being decided, because scoreboard row 20 in `EVAL.md` cites it at that path as the written authorisation behind a Rule 2 label edit.

| File | Purpose | Gotcha |
|------|---------|--------|
| `TASK_EVAL1_api_test_cases_adoption.md` | Evaluates whether to adopt legacy API test cases into Tier A and analyzes confidence model divergence. | Adopting test cases changes metric definitions and requires explicit repository owner authorization. |
| `TASK_RESOLVE5_wrong_quadrant_house_number.md` | Analyzes whether wrong address quadrants permit unintended cross-quadrant business matches. | Closed with negative result; code preserved unmerged on branch `archive/resolve-5-colocation`. |
| `TASK_RESOLVE6_ordinal_collision_MEASUREMENT.md` | Measures blast radius and error exposure of proposed ordinal-street collision fixes across the registry. | Independent measurement note providing evidence that supersedes the original task proposal. |
| `TASK_RESOLVE6_ordinal_street_collision.md` | Investigates ordinal street fuzzy matching collisions at the 85-point threshold and evaluates potential fixes. | Closed with negative result; probe showed fix causes false review demotions. |

### `data/reference/`

Contains reference business registries, approved entity-group mappings, and dataset provenance documentation. Agents visit this directory to inspect the ground-truth business dataset, check source provenance, or look up canonical entity group mappings.

| File | Purpose | Gotcha |
|------|---------|--------|
| `approved_entity_group_mapping.csv` | Maps reviewed source entity identifiers to canonical entity identifiers for approved same-premise business groups. | — |
| `brand_merge_review_queue_20260816.csv` | Holds narrow-margin brand merge proposals declined by Stage 0a clustering for human review and adjudication. | Builder refuses to overwrite existing file to protect hand-entered review decisions. |
| `dc_businesses.csv` | Serves as the primary reference registry of active District of Columbia storefronts and certified business enterprises. | Excludes residential rental housing licenses; those stay outside storefront resolution and use the separate reviewer lane when its local relationship export exists. |
| `dc_residential_relationships.csv.gz` | Locally generated, property-to-party rental-license relationship export used only by the residential reviewer lane. | Gitignored; each BBL row identifies a housing licensee, not necessarily an OTR owner or a property manager. |
| `entity_group_review_queue_20260728.csv` | Holds candidate same-premise duplicate license groups with a human reviewer's APPROVED/REJECTED decision and written reasoning in each row. | Carries hand-entered review decisions that exist nowhere else; regenerating it would discard them, so the builder refuses to overwrite it. |
| `RESIDENTIAL_SOURCE.md` | Documents the residential relationship export's BBL provenance and the limits on party, ownership, management, and control claims. | Add future DHCD/OTR/corporate evidence as dated role-specific relationships; do not overwrite or collapse BBL evidence. |
| `SOURCE.md` | Documents reference data provenance, license filtering rules, known multi-tenant limitations, and refresh procedures for the business registry. | — |

### `data/synthetic/`

Contains synthetic complaint evaluation datasets, sample input files, dataset authoring specifications, and benchmark test notes. Agents come here to inspect benchmark evaluation inputs or review the specification for generating labeled test cases.

| File | Purpose | Gotcha |
|------|---------|--------|
| `adversarial_cases_codex_3_address_alternates.csv` | Provides a labeled adversarial evaluation set testing address typos, OCR errors, transpositions, and alternate candidate rankings. | Frozen evaluation dataset; build sessions must not edit label rows or expected outcomes. |
| `adversarial_cases_codex_4_address_alternates_50.csv` | Retained fixture, **no longer counted in the Tier A headline** — all 50 rows are exact content duplicates of `adversarial_cases_codex_3` rows (EVAL.md Block 5). | Frozen evaluation dataset; build sessions must not edit label rows or expected outcomes. Do not delete or move it — `scripts/eval_path_agreement.py` and three probes still read it. See its `_NOTES.md`. |
| `adversarial_notes_codex_3_address_alternates.md` | Documents design intent, error categories, and expected candidate ranking behaviors for the third adversarial evaluation dataset. | — |
| `api_test_cases.csv` | Provides labeled evaluation cases for testing external API and semantic candidate lookup fallbacks. | — |
| `api_test_cases_NOTES.md` | Documents `api_test_cases.csv` as an unadopted research fixture and clarifies it is not one of the four counted Tier A suites. | — |
| `EVAL_CSV_SPEC.md` | Specifies requirements, schema columns, and reference anchoring rules for authoring labeled evaluation complaint datasets. | Every expected entity ID must be copied verbatim from the active reference registry without inventing IDs. |
| `eval_dirty_cases_1.csv` | Serves as a Tier A regression benchmark testing entity resolution on abbreviations and landmark-assisted complaints. | Frozen evaluation dataset; build sessions must not edit label rows or expected outcomes. |
| `eval_dirty_cases_2.csv` | Serves as a Tier A regression benchmark testing entity resolution on conversational phrasing and proximity references. | Frozen evaluation dataset; build sessions must not edit label rows or expected outcomes. |
| `eval_dirty_cases_3.csv` | Serves as a Tier A regression benchmark testing typo tolerance, quadrant checks, and co-located subtenant lead generation. | Frozen evaluation dataset; build sessions must not edit label rows or expected outcomes. |
| `eval_dirty_cases_3_NOTES.md` | Documents test rationale, category coverage, and known intentional judgment calls for the third dirty cases evaluation set. | — |
| `sample_complaints.csv` | Provides sample unlabelled complaint records for testing batch execution and pipeline formatting. | — |

### `data/eval/`

Holds frozen ground-truth evaluation datasets and candidate audit records for measuring complaint clustering accuracy. Agents come here to inspect Tier B evaluation labels or verify candidate brand groupings.

| File | Purpose | Gotcha |
|------|---------|--------|
| `cluster_label_candidates.csv` | Records candidate brand root proposals and human adjudication verdicts used to audit and generate frozen cluster labels. | Audit record read by build_cluster_labels.py freeze stage; edit only during candidate adjudication passes. |
| `cluster_labels_v1.csv` | Serves as the frozen Tier B ground-truth label set for evaluating complaint brand clustering and location sub-clustering accuracy. | Frozen benchmark label set; build sessions must not edit label rows or true identifiers. |

### `local-only artifacts (data/raw/, data/cache/, output/)`

Contains local, gitignored artifacts including raw government data downloads, regenerable semantic and API response caches, and pipeline evaluation outputs. Agents inspect these directories to examine intermediate benchmark outputs, verify cache validity, or review raw source data. Nothing under `output/` is a source of truth; anything worth keeping belongs in `data/reference/` instead.

| File | Purpose | Gotcha |
|------|---------|--------|
| `data/raw/DC_Basic_Business_Licenses.csv` | Stores raw open-data export records of District of Columbia Basic Business Licenses used to build reference storefront rows. | External raw download; regenerable and excluded from version control. |
| `data/raw/DC_Certified_Business_Enterprise_-_DSLBD.csv` | Stores raw Certified Business Enterprise export records from DSLBD used to build local business reference entries. | External raw download; regenerable and excluded from version control. |
| `data/raw/DC_Corporate_Registration_Registry.csv` | Stores raw corporate registration export records used as fallback reference data for businesses lacking basic business licenses. | External raw download; regenerable and excluded from version control. |
| `data/cache/foursquare_cache.json` | Caches raw venue search results returned by the Foursquare Places API to avoid redundant outbound network requests. | Regenerable runtime cache; safe to delete when testing live API behavior. |
| `output/api_log.csv` | Logs Foursquare API requests, recording timestamps, query inputs, cache hits, call status, and resolved entity identifiers. | Append-only diagnostic log; regenerable during pipeline API runs. |
| `data/cache/llm_review_cache.json` | Caches the outside model's replies to the shadow shortlist picker so a repeat run makes no new call. | Regenerable runtime cache. |
| `output/llm_review_log.csv` | Logs each call the shadow shortlist picker makes. | Append-only diagnostic log. |
| `output/oag.sqlite` | Holds the SQLite store of batches, matches, reviewer decisions and audit trail. | Local reviewer state; the reviewer app writes it. |

### `.claude/`

Contains Claude subagent prompt definitions and agent configurations. Agents come here to review role specifications and instructions for specialized automated audit and review workflows.

| File | Purpose | Gotcha |
|------|---------|--------|
| `skills/verify-diagnosis/SKILL.md` | Pre-flight gate an agent runs before asserting or building on a claim about *why* a row lands where it does. Classifies each claim MEASURED / INHERITED / INFERRED, lists the eight recorded genesis patterns with their cheap checks, and gives the rules for reading nulls, zeros and green evals. | Fires on causal claims, not on ordinary code reading. Its evidence base is `docs/DIAGNOSIS_FAILURE_CATALOGUE.md`; the two files are meant to be read together. |
| `agents/cluster-auditor.md` | Defines a read-only subagent prompt to audit clustering outputs for wrong business merges before appending scoreboard rows. | Read-only auditor; reports findings without modifying files and must never propose editing evaluation label files. |
| `settings.local.json` | Holds per-machine Claude Code settings for this working copy. | Gitignored; changes here affect only the local checkout. |
| `run_reviewer.py` | Launches the reviewer app with the checkout's environment loaded, for the preview tooling. | — |
| `launch.json` | Declares the dev-server configurations the preview tooling can start. | — |

### `docs/` (top level)

| File | Purpose | Gotcha |
|------|---------|--------|
| `DIAGNOSIS_FAILURE_CATALOGUE.md` | Enumerates 39 recorded instances — 32 where an asserted mechanism was later measured false, plus 7 that were true when written and decayed later — each with where the claim lives, how it was arrived at, and the cheap check that would have caught it. Also collects the repo's own anti-error rules and its 22 verification techniques. | The `genesis` column is marked [stated] or [inferred]; **[inferred] cells are the compiler's classification, not the repo's** — do not quote them as if the repo said them. §E lists what the compiling sweep did not read. |

### `docs/archive/prompts/`

Holds the prompt engineering used to regenerate this CODEMAP with an external model. Agents come here only when files have been added or removed and the map needs rebuilding.

| File | Purpose | Gotcha |
|------|---------|--------|
| `CODEMAP_generation.md` | Specifies the two-pass prompt design, per-folder batching rules, and acceptance checks for regenerating the codemap. | Rules here must stay in sync with `build_codemap_prompts.sh`, which carries the executable copy. |
| `build_codemap_prompts.sh` | Generates ready-to-send prompt files, one per folder, with repository contents and the current commit interpolated. | Wipes its output directory on every run: `bash docs/archive/prompts/build_codemap_prompts.sh` |

## Maintenance

> Regenerate with `docs/archive/prompts/CODEMAP_generation.md` when files are added or
> removed. Update the verified-against commit when you do. If an entry here is
> wrong, fix the entry — do not add a correction note beneath it.
