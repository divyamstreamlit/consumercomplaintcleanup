# 09_24_26 Complete Assessment

**Date:** 2026-09-24. **Branch:** `worktree-intake-foundation`, commit `39fc9b1`.
**Status:** this is the working plan. It replaces every earlier "next steps"
list; `ARCHITECTURE.md` holds the decisions, and this document holds the work.

Each numbered step in the work order below is written as a brief that one
agent can pick up cold. The brief states the goal, the current code, the
deliverable, the acceptance test, the dependencies, and a suggested model and
effort. Read "Ground truth" and "Rules every agent follows" first; the steps
assume both.

---

## 1. The product being built

The owner set these requirements in the 2026-09-21 audit session and
confirmed them on 2026-09-24:

- **User:** one intake paralegal at the DC Office of the Attorney General.
- **Priorities:** accuracy over speed; safer decisions, easier deployment,
  clearer explanations; maintainable, reliable, testable.
- **The reviewer app is the core product,** not a demo wrapper.
- **Expired licences are searched,** as a reviewer-triggered second look
  whose leads also surface automatically.
- **Intake and output are JSON,** delivered to Salesforce over REST.
- **Repeated failure modes are handled by a governed override index,** not by
  new rules.
- **Housing complaints resolve to a property** (address, parcel), because
  owners and managers change while the building does not.
- **Both registries are refreshed from DC's APIs.**
- **Documentation is pruned,** not grown.

## 2. Ground truth as of this commit

All figures are MEASURED on 2026-09-24 unless marked otherwise.

| Measure | Value |
|---|---|
| Registry | 19,053 rows (17,085 BBL + 1,968 DSLBD); expired index 19,882 rows |
| Business ID | `BL<lowest CUSTOMERNUMBER in dedup group>`; DSLBD rows keep `D<hash>` |
| Tier A (frozen, 200 rows) | **199/200** (44/44, 45/45, 20/21, 90/90); `C304` open, see §6 |
| Tier A on live 2026-09-24 feed (probe, not adopted) | 195/200 (was 182/200 under the old IDs) |
| Tier B (1,605 rows) | wrong-merge 0.47%, missed-merge 0.98%, count-exact 98.03%, location 82.25% |
| Tests | 847 passed |
| Throughput | ~39 ms per complaint (MEASURED 2026-09-04) |
| Housing identity | property keyed `mar:<MAR_ID>` on 92% of BBL housing rows and 99% of rent-registry rows |
| Registry snapshots | `data/raw/snapshots/bbl/`; CURRENT = September baseline `20260924T164843Z`; live candidate `20260924T165211Z` not adopted |

Known open defects:

1. **`C304`.** The labels contradict each other on whether a complaint with
   no house number can earn HIGH. The owner must decide (§6).
2. **Case-sensitive dedup key.** In `scripts/build_reference_from_bbl.py`,
   `_address_dedup_key` keeps case, so "1919 11th ST NW" and
   "1919 11TH STREET NW" stay two businesses. This causes three Iconic
   Plumbing failures on the live feed. The fix is measured and waiting on
   step 6.
3. **`C030`** moves REVIEW→MEDIUM on the live feed. Not diagnosed.
4. **Gregory's Coffee.** During the demo, the expired lane returned a
   plausible answer and later returned candidates whose name and address
   both mismatched. Not reproduced yet (step 4).
5. **Tier B location accuracy** reads 82.25% at HEAD, against 90.97%
   recorded at an earlier scoreboard row. This commit did not cause the gap;
   when it opened is not diagnosed.

Follow-up owed on merge: run
`PYTHONPATH=. .venv/bin/python scripts/rekey_to_licence_ids.py --new-reference <ref> --new-expired <exp> --apply --state-dir output`
in the main checkout, so saved reviewer decisions and aliases in `output/`
follow the new IDs. The script's docstring gives the two build commands that
produce `<ref>` and `<exp>`.

## 3. Verdict

**The project is not production-ready. Do not rebuild it from scratch.
Rebuild the decision layer.**

Scale is not the problem. At 39 ms a complaint, a thousand complaints take
under a minute, and a 19k-row registry is small for every tool considered
below.

**Keep the data foundation.** Current practice for a tool of this size
recommends exactly what it already does, as the research in §7 confirms:

- registry refresh by snapshot → validate → diff → explicit adoption → rollback
  (`src/registry_snapshot.py`);
- IDs taken from the authoritative source's own key (D6, this commit);
- housing identity rooted in the property, with owners as dated relationships
  (`src/residential.py`);
- unreviewed rows never exported as decided (D9);
- a frozen eval gate, and a scoreboard that records every change.

Throwing that away would cost months and buy nothing.

**Rebuild the decision core. Its current shape caused the demo failures.**

- **Confidence has no written policy.** HIGH, MEDIUM and REVIEW come from
  roughly 1,600 lines of accreted rules and "safety nets" in
  `src/disambiguate.py` and `src/pipeline.py`. Today's `C304` shows the
  cost. Six frozen labels encode opposite answers to one question, and
  nobody noticed. The tool passed only because DC happened to list Maketto
  as "MAKETTO, LLC.". When DC changed that name, the answer changed.
- **The eval set is too small and too synthetic to anchor rules.** 200
  mostly synthetic rows let rules overfit, and they cannot calibrate a
  score. No real reviewer decisions feed back into evaluation.
- **The override index is brittle.** `src/entity_group_mapping.py` fails
  closed: one bad row disables all 50 approved mappings. The mapping has
  also been quietly compensating for builder bugs. Fixing the dedup key
  turns 21 of its rows into dangling references.
- **State and structure will not survive production use.** Reviewer state
  lives in JSON files under `output/`, and `app.py` is 2,040 lines mixing
  UI, pipeline calls and persistence. JSON intake and Salesforce need a
  service layer that does not exist yet.

## 4. What changes and what stays

| Area | Keep | Rebuild or add |
|---|---|---|
| Parsing, normalization | `src/clean_addresses.py`, `src/clean_names.py` | nothing structural |
| Candidate generation | name/address indexes and blocking in `src/disambiguate.py` | nothing structural |
| Scoring and confidence | the evidence the rules compute | a written policy table, then a calibrated scorer in shadow mode (steps 1, 5) |
| Overrides | the reviewed content of `approved_entity_group_mapping.csv` | a merge-control table validated per entry (step 6) |
| Reviewer state | the decision semantics in `src/review.py` | SQLite (WAL) with an audit trail (step 2) |
| App | Streamlit as a thin UI | a service layer: intake → match → review → export (step 2) |
| Evaluation | Tier A and Tier B as gates | a decision log, a held-out real-decision set, override-rate drift (step 3) |
| Registry refresh | `src/registry_snapshot.py` | the same lifecycle for MAR Address Points (step 7) |
| Housing | the MAR-first property model | offline complaint geocoding to MAR_ID; SSL fill; OTR owners (step 7) |
| Integration | nothing yet | Salesforce upsert client (step 8) |

## 5. Housing identity: the answer to "SSL, parcel, or address?"

**Key housing on the MAR address point. Use SSL as the join to ownership.
Never key on owner.** The data already follows this:

| Source | Rows | Keyed on MAR_ID | Address-hash fallback | SSL filled |
|---|---|---|---|---|
| BBL housing (`dc_residential_relationships.csv.gz`) | 35,364 | 32,458 (92%) | 2,906 | 20,147 (57%) |
| Rent registry (`dc_rentregistry_relationships.csv.gz`) | 45,831 | 45,355 (99%) | 476 | 0 |

A MAR address point is a door, which is what a tenant complains about. An
SSL is a tax parcel. In a condo building every unit carries its own SSL
under one address, and one parcel can carry several addresses. So the
address is the stable identity, and the SSL is how an owner attaches to it.
Relationships already carry roles and `valid_from`/`valid_to`, so a change
of owner adds a dated row and leaves the property untouched.

The gap is on the complaint side. A complaint arrives as free text with no
MAR_ID. `ResidentialIndex.property_ids` (`src/residential.py:600`) intersects
MAR, SSL and address lookups; for free text only the address-key lookup ever
fires. Step 7 closes this with offline geocoding.

## 6. Decisions the owner must make

1. **`C304`: can a complaint with no house number earn HIGH?** `C304`
   (Maketto @ `H St NE`) expects MEDIUM, and its notes call MEDIUM "the
   honest cap". Five `partial_address` rows in `eval_dirty_cases_1` (C022,
   C023, C025, C027, C031) expect HIGH on the same evidence. One of them names
   `14th St NW`, which carries 454 registry rows to H Street NE's 241.
   - **Recommended: cap at MEDIUM,** because HIGH exports without review.
     Relabel the five rows to MEDIUM and add the cap in `src/pipeline.py`
     beside the intersection cap.
   - **Alternative:** relabel `C304` to HIGH.
   - Either choice restores 200/200. The pre-push hook blocks until one is
     made. This decision is the first row of step 1's policy table.
2. **Salesforce object and field names** from the office's Salesforce admin
   (step 8).
3. **Governance reset:** which of today's rules to keep (the `AGENTS.md`
   rewrite follows this document).

## 7. Research summary (2026-09-24)

A research subagent (Sonnet) surveyed current practice. Its findings, with
the sources it cited:

- **Matching architecture.** At 19k rows, keep rule-based blocking and add a
  Fellegi-Sunter scorer (Splink or `dedupe`) for calibrated match
  probabilities. Blocking rules, not dataset size, drive quality. Embeddings
  are a supplementary feature. An LLM may parse free text before lookup but
  must never make the match decision. Enterprise platforms (Senzing, AWS
  Entity Resolution, Zingg) are the wrong size.
  [Splink](https://moj-analytical-services.github.io/splink/topic_guides/blocking/blocking_rules.html),
  [ONS/UN on Splink](https://unstats.un.org/UNSDWebsite/resourceCatalog/documents/ONS%20Splink_UN.pdf).
- **Two thresholds.** Set the auto-accept threshold from an acceptable
  false-positive rate and the review threshold from an acceptable
  false-negative rate.
  [FCDS linkage monograph 2024](https://fcds.med.miami.edu/downloads/RecordLinkageMonograph/2024/linkage_monograph_2024.pdf),
  [Splink threshold tool](https://moj-analytical-services.github.io/splink/charts/threshold_selection_tool_from_labels_table.html).
- **Identity and overrides.** Use a registry-style crosswalk from source keys
  to persistent IDs, with survivorship decided per attribute. Keep manual
  merges in a merge-control table (pair, decision, reason, reviewer, date)
  that is re-applied on every run and re-confirmed when upstream data
  changes.
  [Informatica merge control](https://docs.informatica.com/master-data-management/mdm-registry-edition/10-0/_design-guide_mdm-registry-edition_10-0_ditamap/cluster_governance/merge_control_table.html),
  [Profisee survivorship](https://profisee.com/blog/mdm-survivorship/).
- **Human review.** Show evidence and the top two or three alternatives, not
  a bare score. Log the reviewer's own identity per decision. Spot-check a
  random sample of auto-accepted rows to catch automation bias. Keep
  decisions used for tuning apart from decisions used for evaluation.
- **Refresh.** Plain dated snapshots with a manifest pointer suit a tiny
  team; DVC and lakeFS are overkill.
  [lakeFS on DVC](https://lakefs.io/data-version-control/dvc-tools/).
- **Storage and app.** For one reviewer, SQLite with WAL is right. Self-host
  Streamlit behind the office network; never use Community Cloud with
  complaint data. [Streamlit security](https://streamlit.io/security).
- **Salesforce.** External Client App with the Client Credentials flow;
  REST upsert by an external-ID field for day-to-day volume, Bulk API 2.0
  for backfills only. Grant field-level security to the integration user
  explicitly, because a field it cannot write can silently come back blank.
  [Client credentials](https://help.salesforce.com/s/articleView?language=en_US&id=xcloud.remoteaccess_oauth_client_credentials_flow.htm&type=5),
  [REST upsert](https://developer.salesforce.com/docs/atlas.en-us.api_rest.meta/api_rest/dome_upsert.htm).
- **Evaluation.** A frozen set is necessary but not sufficient. Rotate in
  real reviewer decisions as a held-out check. Track the reviewer override
  rate over time, and re-run the eval whenever a registry refresh shifts
  sharply.

The research flagged these as uncertain: DC's exact SSL digit layout for
condo units, and whether Salesforce errors or silently drops a field the
integration user cannot write. Each is checked in its step.

---

## 8. Work order

Dependencies: step 1 comes before step 5. Step 2 comes before steps 3 and 8.
Steps 1, 2, 4 and 7 can start in parallel today. Model suggestions follow
the owner's rule: state the model and effort before dispatch, and use the
smallest model that can do the job.

### Step 1: Write the confidence policy

- **Goal.** A one-page table stating, for each kind of evidence, the highest
  outcome it may earn. Examples: exact house number plus street plus
  distinctive name → HIGH; street without number → the §6 decision;
  intersection → MEDIUM; landmark only → REVIEW; chain name without a
  location → REVIEW.
- **Why.** Every later step needs a written target. Without one, rules and
  labels drift apart, as `C304` did.
- **Current code.** The rules are implicit in `src/pipeline.py` (the
  confidence block, roughly lines 330–440: consistency verdicts, the
  intersection cap, the no-street hold) and in `src/disambiguate.py`
  (`MatchResult` at line 98; HIGH assigned at lines 1304 and 1576).
  Category-level expectations sit in the `test_category` column of the four
  Tier A files in `data/synthetic/`, with their `*_NOTES.md`.
- **Deliverable.** A policy section in `ARCHITECTURE.md`. Add a table
  mapping each Tier A `test_category` to its policy row, and list every
  label that contradicts the policy.
- **Acceptance.** The owner approves the table. Every Tier A category maps to
  exactly one row. Contradicting labels are listed, not silently changed.
- **Agent.** Opus, high effort. This is judgment work across 1,600 lines of
  rules, and its output is a policy the owner signs.

### Step 2: SQLite store and service layer

- **Goal.** One service API: `intake(json) → match → review decision →
  export`. It persists to SQLite and is called by Streamlit, the JSON
  intake, and later Salesforce.
- **Current code.**
  - `app.py` (2,040 lines) mixes UI, pipeline calls and file persistence.
  - Decisions are JSON files in `output/review_decisions/` (`app.py:97`).
  - Aliases are in `output/reviewer_aliases.json` (`app.py:106`).
  - Decision semantics are in `src/review.py` (`apply_decisions`; D9:
    unreviewed rows export `pending`).
  - Pipeline results are cached on file bytes (`app.py:595`).
- **Deliverable.**
  - `src/store.py`: SQLite with WAL and tables for intake batches,
    complaints, match results, decisions and an audit log. Key each row on
    input fingerprint + complaint ID + snapshot ID (ARCHITECTURE.md D3).
  - `src/service.py`: the four operations.
  - `app.py` split into pages that call the service.
  - A one-time import of the existing `output/` JSON state.
  - A store that fails loudly when corrupt, never coming back empty.
- **Acceptance.**
  - Tier A unchanged.
  - All tests pass.
  - A round-trip test: intake → decide → export → reload gives an identical
    export.
  - Existing decisions survive the import.
- **Agent.** Opus, medium effort. It is a structural refactor with data
  migration; mechanical sub-parts (page splitting) can go to Sonnet.

### Step 3: Decision logging as labelled data

- **Depends on** step 2.
- **Goal.** Every reviewer action (accept, reject, change entity, change
  confidence) is stored with who, when, the candidates shown and the
  snapshot ID. An export turns those actions into labelled pairs and keeps a
  held-out slice that is never used for tuning.
- **Deliverable.**
  - A decision schema in the store.
  - `scripts/export_decisions.py`.
  - An override-rate report per snapshot, as the drift signal.
  - A daily random sample of auto-accepted rows queued for spot-check.
- **Acceptance.** A synthetic review session produces the expected pairs.
  The held-out split is deterministic.
- **Agent.** Sonnet, medium effort.

### Step 4: Diagnose the Gregory's Coffee inconsistency

- **Goal.** Reproduce the demo failure and find its mechanism before
  fixing anything. A repeat query that gives a different, worse answer is a
  determinism failure, and determinism failures do the most damage in front
  of a user.
- **Current code.**
  - `src/expired_lane.py:62` `search_expired` calls `process_complaints`
    on the expired table.
  - `app.py:1526–1560` loads it and renders it.
  - The expired file holds four `GREGORYS COFFEE` rows
    (`BL930518000031`, `…049`, `…079`, `BL930519000019`) at four addresses,
    so the lane must pick between chain locations.
- **Hypotheses to test, not conclusions:**
  1. A reviewer alias taught during the demo re-points the name.
     `app.py:590` shows aliases feeding the cached run.
  2. `process_complaints` loads active-registry defaults (approved mapping
     via `DEFAULT_MAPPING_PATH`, brand-merge decisions) and applies them to
     the expired table, where they do not belong.
  3. Chain disambiguation ranks the wrong location when the entered address
     is partial.
  4. Streamlit cache or session state carries a previous result.
- **Deliverable.**
  - A reproduction script.
  - The mechanism, confirmed by ablation.
  - A regression test.
  - A fix that addresses the class, not the row.
- **Acceptance.** The same input gives the same answer across repeated runs
  and across app sessions. The regression test fails on the old code.
- **Agent.** Opus, high effort. It is a diagnosis with several live
  hypotheses. Ask the owner for the exact demo inputs (name, address, and
  what was clicked) before starting.

### Step 5: Calibrated scorer in shadow mode

- **Depends on** step 1, and is stronger after step 3.
- **Goal.** A Fellegi-Sunter scorer (Splink recommended) over the features
  the rules already compute: name similarity, token rarity, house-number
  relation, street, quadrant, suite, and source. It outputs a match
  probability. Two thresholds, set from target false-positive and
  false-negative rates, map it onto the step 1 policy.
- **Mode.** Run it beside the rules without changing output. Report every
  disagreement. Switch over only when it matches or beats the rules on
  Tier A, Tier B and the held-out real decisions.
- **Current code.** Candidate generation and features are in
  `src/disambiguate.py`. Embeddings live in `src/embedding_resolve.py` and
  stay optional.
- **Acceptance.** A disagreement report, calibration curves, and a
  recommendation. No shipped outcome changes in this step.
- **Agent.** Opus, high effort.
- **Package.** `splink` needs an install; the owner has lifted the install
  restriction, but record it in the scoreboard row.

### Step 6: Override table, shipped with the dedup-key fix

- **Goal.**
  - Replace the all-or-nothing loader in `src/entity_group_mapping.py` with a
    merge-control table: pair, decision, reason, reviewer, date, and status
    (active, retired, needs-reconfirmation).
  - Validate each entry on its own: a dangling entry is flagged and skipped,
    never disabling the rest.
  - Re-apply the table on every build.
  - Ship the case-blind dedup key in the same change.
- **Measured facts for the fix.**
  - Upper-casing the key in `_address_dedup_key`
    (`scripts/build_reference_from_bbl.py`) drops 47 more BBL rows as DSLBD
    duplicates.
  - 21 of them are source rows in `approved_entity_group_mapping.csv`, and
    6 appear in Tier B labels (`data/eval/cluster_labels_v1.csv`,
    `cluster_label_candidates.csv`).
  - Shipped alone, the fix scores 192/200 on the live feed, because the
    fail-closed loader switches the mapping off.
  - The builder docstring records the same measurement.
- **Deliverable.**
  - The new loader.
  - Migrated table rows.
  - The dedup fix.
  - Re-pointed Tier B labels, each re-pointed to the surviving DSLBD row by
    the same crosswalk method as `scripts/rekey_to_licence_ids.py`.
  - A scoreboard row.
- **Acceptance.** The three Iconic Plumbing rows pass on the live feed. Tier A
  does not regress. Tier B wrong-merge does not rise.
- **Agent.** Opus, medium effort. It touches protected labels, so the owner
  authorises before the label commit.

### Step 7: Offline MAR geocoder and housing ownership

- **Goal.** Resolve a complaint's free-text address to a MAR_ID locally, with
  no API call at match time, then find the property through the existing
  `ResidentialIndex`.
- **Sources.**
  - MAR Address Points, `https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Location_WebMercator/FeatureServer/0`.
    It carries MAR_ID and SSL; snapshot it through the `src/registry_snapshot.py`
    lifecycle.
  - OTR owner by SSL. The ITSPE service name is date-stamped (for example
    `ITSPE_08172026`), so resolve the current name through the
    opendata.dc.gov catalog.
- **Deliverable.**
  - A generalized snapshot connector (layer URL + expected fields + key).
  - `src/mar_geocode.py`: normalized address → MAR_ID, with the unit
    stripped for the building match.
  - SSL filled from MAR.
  - OTR owners as dated `owner` relationships.
  - `source_record_id` in `scripts/build_residential_reference.py` moved off
    `GLOBALID`, which is regenerated every publication.
- **Acceptance.**
  - Geocode rate over the tenant cases (`data/synthetic/tenant_cases_v1.csv`),
    reported with misses listed.
  - The address-hash fallback count falls from 3,382.
  - Condo buildings resolve to the building, with unit owners listed beneath.
  - Confirm the SSL layout against OTR's current data dictionary.
- **Agent.** Sonnet, high effort. It is connector work over a proven
  pattern.

### Step 8: Salesforce client

- **Depends on** step 2 and on owner decision 2 (object and field names).
- **Goal.**
  - Upsert decided results into Salesforce by an external-ID field that
    holds the complaint key.
  - Send compact fields plus an evidence reference (ARCHITECTURE.md D4).
  - Retry idempotently.
  - Include a dry-run mode.
- **Setup facts** (researched 2026-09-21):
  - Developer Edition signup at developer.salesforce.com/signup.
  - New Connected Apps are blocked since Spring '26; use an External Client
    App with the Client Credentials flow.
  - API v66.0.
  - 15k API calls per day on Developer Edition.
- **Deliverable.**
  - `src/salesforce_client.py`.
  - A sandbox round-trip test.
  - A check that reads back every written field, to catch fields
    field-level security silently dropped.
- **Acceptance.** Re-sending a batch creates no duplicates. An FLS-blocked
  field is reported, not silently lost.
- **Agent.** Sonnet, medium effort.

---

## 9. Rules every agent follows

- Work in a worktree. The worktree guard rejects compound shell commands
  that mix `cd`, heredocs or runtime-computed paths with python or git; put
  scripts in the job's tmp directory and run simple commands.
- Anything importing `src/` needs `PYTHONPATH=. .venv/bin/python`.
- Tier A: run `scripts/eval_against_labels.py --labels data/synthetic/<set>.csv --reference <registry>`
  for `eval_dirty_cases_1`, `eval_dirty_cases_2`, `eval_dirty_cases_3` and
  `adversarial_cases_codex_3_address_alternates`.
- Tier B: `python -m scripts.produce_cluster_eval --output X.csv`, then
  `scripts/score_clusters.py --clusters X.csv`.
- Measure, don't assume. Every claim in a scoreboard row or document is
  marked MEASURED or states that it was not measured.
- Fix classes of error, not rows. If a fix only moves one label, find the
  mechanism first; if labels conflict, stop and ask the owner.
- Label files under `data/synthetic/` and `data/eval/` change only with a
  written owner decision. The commit uses `OAG_EVAL_EDIT_AUTHORISED=1` and
  the scoreboard row quotes the decision.
- The governance rules themselves are under review; the rewritten
  `AGENTS.md` supersedes this list once it lands.
