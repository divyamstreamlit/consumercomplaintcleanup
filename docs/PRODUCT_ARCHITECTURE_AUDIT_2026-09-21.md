# OAG Consumer Complaint Entity Cleaner: product and architecture baseline

> **Superseded plan (2026-09-24):** the work order now lives in docs/09_24_26CompleteAssessment.md; next-step lists below are historical.

Audit date: 2026-09-21

Original audit scope: read-only repository audit. The audit session modified no code, tests, data, documentation, configuration, Git state, or `EVAL.md`; installed no packages; and appended no scoreboard row. This revised baseline document was then added at the owner's request.

Document status: **starting point for future buildouts and documentation**

Source: Luna Max repository audit, revised after owner review on 2026-09-21.

This document preserves the audit's verified repository findings while updating
their interpretation and implementation sequence. In particular, the reduction
from 201 to 200 governed Tier A rows was an intentional owner-authorized purge,
not a quality downgrade or unexplained loss. The current governed result is
**200/200**. Totals from the former 201-row population remain historical and are
not directly comparable as headline scores.

Evidence labels:

- **MEASURED** — established during this audit by commands or current code.
- **INHERITED** — stated in existing project documentation but not independently established as current behavior.
- **INFERRED** — reasoned from implementation or repository structure.
- **UNVERIFIED** — requires external source, IT, API, deployment, or stakeholder confirmation.

## 1. Executive summary

The repository is a substantial and testable local entity-resolution prototype. Its strongest foundations are:

- deterministic business matching and address disambiguation;
- a separate property-first residential lane;
- explicit evidence, alternatives, and review routing;
- broad unit and integration tests;
- protected Tier A evaluation governance;
- local operation without requiring live external services.

It is not yet ready to serve as the accuracy-first operational intake and review system described in the product direction.

The main blockers are architectural rather than a lack of matching heuristics:

1. **Registry data is locally built, not API-managed.** There is no authoritative business or housing API client, snapshot manifest, adoption pointer, rollback mechanism, or refresh history.
2. **Business identity is conflated with name-and-address content.** The current `entity_id` is a hash of normalized registered name and address, not a stable organization, location, or license identity.
3. **Reviewer state is not operationally durable.** Decisions are stored in local JSON files keyed largely by source filename and row identity. There is no concurrent-user control, immutable revision history, source-snapshot binding, or safe recovery from corrupt state. Unreviewed `MEDIUM` rows can export as `"auto"`.
4. **Runtime paths diverge.** The Streamlit application uses row-level processing, while the CLI defaults to clustered processing. The application’s residential enrichment also differs from `scripts/clean_batch.py`.
5. **Salesforce remains documentation only.** There is no stable JSON contract, transport client, authentication boundary, retry model, or transmission audit.
6. **Housing resolution is promising but incomplete.** The property-first model is directionally correct, but current source coverage, refresh currency, property-party truth, and outcome evaluation are insufficient for automatic resolution.
7. **Documentation has not caught up with intentional project changes.** The current registry has 19,053 active rows, and the owner-authorized evaluation purge established a 200-row Tier A roster. Several standing documents still cite the former 18,048-row registry, 201-row evaluation population, or older test floors. This is documentation staleness, not evidence that evaluation quality declined.

**Recommendation:** do not create a parallel project yet. Two bounded milestones inside this repository can establish the required boundaries while preserving the existing matcher and residential separation. Milestone A should make intake, proposals, review decisions, and exports safe and snapshot-bound. Milestone B should prove one authoritative business-registry API connector from retrieval through candidate-snapshot validation and manual adoption. Salesforce transmission remains later work.

---

## 2. Current product and architecture map

### Current operational shape

| Layer | Current implementation | Assessment |
|---|---|---|
| Intake | Streamlit CSV upload, single-entry form, CLI CSV processing | Active local prototype |
| Input adaptation | `column_mapping.py` maps arbitrary headers to canonical name/address fields | Useful adapter, not a Salesforce contract |
| Business reference | `data/reference/dc_businesses.csv` | Active local snapshot |
| Expired business reference | Separate `dc_businesses_expired.csv` | Reviewer-triggered second look, not normal search |
| Housing reference | Gitignored residential relationship files | Separate and property-first, but refresh is local/manual |
| Matching | `src/pipeline.py`, `clean_names.py`, `clean_addresses.py`, `disambiguate.py` | Strong prototype core |
| Residential resolution | `src/residential.py`, `residential_sources.py` | Good separation and property-first design |
| Review state | Streamlit controls plus `DecisionStore` JSON | Functional, not production-safe |
| Manual knowledge | Approved entity groups, reviewer aliases, brand-merge loader | Narrow and incomplete lifecycle governance |
| Batch output | CSV/DataFrame-shaped results and review queue | Active |
| JSON/API | Residential candidate serialization and optional Foursquare code | No generic intake or Salesforce API |
| Deployment | Local Streamlit process and local filesystem | Simple, but no operational controls |
| External integration | Planning documents only | Not implemented |

The main business path is assembled in [`src/pipeline.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/src/pipeline.py:155), which builds indexes once per invocation and then processes rows through matching, address parsing, disambiguation, confidence routing, vetoes, and suggestion generation. The clustered path is a separate implementation in the same module ([`src/pipeline.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/src/pipeline.py:765)).

The Streamlit application calls the row-level path from [`app.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/app.py:595). The CLI path defaults to clustered processing. That is an important unresolved product decision, not merely an internal implementation detail.

---

## 3. Feature inventory

| Feature | Purpose, entry point, sources, output | Coverage and limitations | Status |
|---|---|---|---|
| Batch complaint processing | Streamlit “Review batch” and “Clean large file”; `scripts/clean_batch.py`; local business and optional residential references; CSV outputs and review queue | Broad tests exist. Review batch and clean-large-file have different persistence and enrichment behavior | **Active, duplicated paths** |
| Single-entry processing | Streamlit “Single lookup”; in-memory history; candidate and explanation display | Good interactive inspection, but history is session-local and not durable | **Active, partial** |
| Business-name matching | `clean_names.py`, `pipeline.py`; RapidFuzz, token indexes, optional embeddings; returns entity/confidence/notes | Tier A and Tier B cover much of the business path. Identity is name/address-derived rather than license- or organization-stable | **Active** |
| Address parsing | `clean_addresses.py`; `usaddress` and local parsing rules | Direct tests are strong. Input-schema assumptions remain implicit | **Active** |
| Address disambiguation | `disambiguate.py`; exact, normalized, quadrant, suffix, and reverse-address evidence | Strong safety guards; review leads remain possible | **Active** |
| Confidence and review routing | `classify_match`, pipeline vetoes, review buckets, decision controls | Explicit confidence bands and queue buckets exist. Unreviewed `MEDIUM` results can export as `"auto"` | **Active, safety defect** |
| Reviewer suggestions | `suggestions.py`, review context, alternatives and registry search | Display-oriented and tested, but not separately governed by Tier A; suggestions can still be wrong | **Active, partial** |
| Residential/property resolution | `residential.py`, residential builders, Streamlit residential controls; MAR/SSL/address roots and dated relationships | Property-first and role-aware. Current source coverage and evaluation are incomplete; it is not a closed-world automatic resolver | **Active, partial** |
| Expired-license search | `expired_lane.py`, Streamlit explicit expired search | Current implementation is reviewer-triggered and caps expired matches at `MEDIUM`; EVAL row 96 records a negative expansion result | **Active, intentionally narrow** |
| Approved entity mappings | `entity_group_mapping.py`, approved mapping CSV | Fail-closed stale-ID behavior exists, but lifecycle, scope, supersession, and source evidence are limited | **Active, narrow** |
| Reviewer aliases | `reviewer_aliases.py`, `output/reviewer_aliases.json` | Atomic local writes and provenance fields exist. Aliases are process-global and lack expiration or supersession | **Active, partial** |
| Brand merges | `brand_merge_decisions.py`, optional approved CSV | Loader is fail-closed; file is absent in the current reference directory, so no brand-merge decisions are active | **Partial / disconnected** |
| Business registry build | `build_reference_from_bbl.py`, `build_reference_from_dslbd.py`, `bbl_activity.py`; local exports | Performs parsing, classification, deduplication, and validation. No API retrieval, pagination, retries, or snapshot adoption | **Active, local-only** |
| Housing registry build | `build_residential_reference.py`, `build_rentregistry_reference.py` | Builds normalized relationships from local BBL and manual RentRegistry exports. No authoritative API client | **Active, local-only** |
| Tier A evaluation | Four protected label suites and `eval_against_labels.py` | Current audit run: 200/200. The standing `AGENTS.md` text still describes 201/201 | **Active, governed** |
| Tier B evaluation | Clustered predictions and `score_clusters.py` | Current diagnostic was run in memory only. EVAL has not accepted a post-September Tier B scoreboard row | **Active, not currently governed for adoption** |
| Path-agreement evaluation | `eval_path_agreement.py` | Current run showed 250/250 agreement, including duplicate Codex 4 cases. Raw agreement does not prove safe propagation | **Diagnostic** |
| Streamlit reviewer workflow | `app.py`, `review.py`, AppTest tests | Upload, mapping, candidate review, residential roles, decisions, and export work functionally | **Active prototype** |
| CSV interface | Uploads and CLI inputs/outputs | Main supported interface; source fields are partly preserved | **Active** |
| JSON interface | Decision JSON, residential candidate serialization, cache files | No stable generic intake/result schema | **Partial / disconnected** |
| Salesforce preparation | `docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md`, `PLAN_SALESFORCE_IMPLEMENTATION_OPTIONS.md` | Architecture proposals exist; no client, endpoint, auth, retry, or contract tests | **Planned only** |
| Deployment/configuration | Streamlit, `requirements.txt`, `.streamlit/config.toml`, local output directories | Simple local deployment; no service boundary, authentication, tenancy, backup, or lock management | **Prototype-only** |

The README accurately describes many prototype behaviors, including CSV upload, review controls, and a separate residential lane ([`README.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/README.md:54) lines 54–151). It also still frames the product as synthetic/demo-oriented in places ([`README.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/README.md:178) lines 178–243).

---

## 4. Verified end-to-end workflows

### 4.1 Business complaint

**MEASURED**

1. A CSV or single-entry form provides at least a submitted business name and address.
2. `column_mapping.py` adapts common input headers.
3. `app.py` loads the active business reference and cached auxiliary data.
4. `process_complaints` builds or receives business indexes.
5. The row goes through:
   - alias expansion;
   - fuzzy name matching;
   - name classification;
   - address parsing;
   - address disambiguation;
   - consistency and challenger checks;
   - confidence and review routing;
   - reverse-address and alternative suggestions;
   - out-of-district, junk, and multiple-business safeguards.
6. Output includes proposed entity fields, confidence, notes, alternatives, and run/reference versions.
7. The reviewer can confirm, choose an alternative, search the registry, defer, discard, or teach a name alias.
8. `DecisionStore` writes local JSON, and the application can export a CSV.

The output is useful evidence for a reviewer, but the current `reference_version` is only a content hash over the loaded DataFrame. It does not identify source URI, retrieval time, effective dates, source status, or builder version ([`src/pipeline.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/src/pipeline.py:91) lines 91–129).

### 4.2 Housing complaint

**MEASURED**

1. A residential complaint is declared or remains unresolved by the storefront path.
2. The application loads separate residential relationship files.
3. `ResidentialIndex` indexes MAR, SSL, and safe address identities.
4. Property candidates are found first by stable property locators or sufficiently safe address identity.
5. Parties are searched only within candidate properties.
6. Candidate results preserve party role, source, source record, validity dates, and evidence tier.
7. The reviewer chooses a party role and candidate; the system does not infer ownership or control from co-location, an agent field, or fuzzy name alone.

The residential model is the clearest existing foundation for the proposed product direction. Its relationship schema already includes property ID, party ID, role, source, source record, dates, evidence tier, registered agent, and mailing address ([`src/residential.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/src/residential.py:38) lines 38–64).

The Streamlit app also uses residential evidence to reclassify some storefront `REVIEW`/`NO_MATCH` rows to `MEDIUM` when a strong property-first residential signal exists ([`app.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/app.py:442) lines 442–559). That is a reviewer lead, not a property or party auto-resolution.

### 4.3 Batch uploaded through the reviewer app

**MEASURED**

The “Review batch” workflow:

1. uploads a CSV;
2. maps columns;
3. installs any session aliases;
4. runs the row-level pipeline;
5. enriches residential evidence;
6. adds review fields and queue buckets;
7. loads or creates a source-stem-based `DecisionStore`;
8. allows row-level and bulk review;
9. exports the current results.

The separate “Clean large file” path processes chunks and writes partial output/state, but does not provide the same decision workflow or exactly the same residential enrichment behavior ([`app.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/app.py:1886) lines 1886–2004; [`scripts/clean_batch.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/scripts/clean_batch.py:217) lines 217–368).

### 4.4 Reviewer correction

**MEASURED**

A reviewer can select a candidate, search the local registry, choose a residential role, confirm, correct, mark unresolved, discard, or skip. The decision records include action, entity/property fields, evidence source, source record, control group, note, reviewer, and timestamp ([`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:186) lines 186–213).

A reviewer can also teach a name-only alias. That alias is not a stable mapping record with effective dates or scope; it is an application-level matching input stored in a local JSON file ([`src/reviewer_aliases.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/reviewer_aliases.py:155) lines 155–201).

### 4.5 Current JSON or API-style invocation

**MEASURED**

There is no generic JSON intake endpoint or API-style invocation. JSON is currently used for:

- reviewer decision persistence;
- reviewer aliases;
- residential candidate serialization;
- local caches.

`src/api_resolve.py` is a Foursquare enrichment/fallback mechanism, not a business- or housing-registry ingestion client. It performs a single `requests.get`, catches errors to `None`, and has no pagination, retry, rate-limit, or schema-adoption behavior ([`src/api_resolve.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/api_resolve.py:77) lines 77–119).

---

## 5. Business-registry findings

### Current source and build

**MEASURED**

- Current active business reference: 19,053 data rows.
- Separate expired reference: 19,882 data rows.
- Current active and expired files have no duplicate `entity_id` values.
- Current approved mapping IDs all resolve against the current active reference.
- Current active reference hash: `2b6250e0ced28159d73a32fe4a532a5b36e68349dffc33d61bcedd7a8dd4fa9`.

The active registry is built from local BBL and DSLBD-style exports. The BBL builder selects active Business License records, classifies `BUSINESSACTIVITY`, normalizes addresses, and deduplicates name/address records ([`scripts/build_reference_from_bbl.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/scripts/build_reference_from_bbl.py:218) lines 218–307; [`scripts/bbl_activity.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/scripts/bbl_activity.py:222) lines 222–242).

**INHERITED**

The source documentation says the September registry was adopted after schema repair and that address rewrites account for many new or vanished IDs. It also says `EXPIRATIONDATE` is not carried into the storefront output ([`data/reference/SOURCE.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/data/reference/SOURCE.md:115) lines 115–173).

### Identity weakness

**MEASURED**

`entity_id` is derived from normalized registered name and address content, with collision handling in [`src/entity_ids.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/entity_ids.py:50) lines 50–110.

That means the current ID is simultaneously being used as:

- a registry row identity;
- a business-location identity;
- an implicit matching target;
- a historical comparison key.

It is not a durable:

- organization identity;
- license identity;
- location identity;
- renewal identity;
- source-record identity.

A name correction, address reformulation, move, split, or consolidation can create a new ID without proving that the underlying organization closed or changed.

### Active and expired licenses

The separate expired file is useful for reviewer-triggered evidence, but it does not provide a temporal license model. Active versus expired is currently represented primarily by which CSV is loaded, not by a normalized license record with status, issue date, expiration date, effective interval, source, and source record ID.

EVAL row 96 records that expanding expired-license searching produced monotone regressions: the current narrow lane remained the safe choice. The row also says the next step requires a closure corpus and size-robust ranking, not broader automatic search ([`EVAL.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/EVAL.md:1576) lines 1576–1579).

Therefore, API-backed expired-licence data should not simply be concatenated
into the active matching index. Preserve it as a temporal, reviewer-visible
candidate lane until a closure corpus and size-robust ranking demonstrate that
broader participation is safe.

### Business-registry recommendation

Introduce separate concepts alongside the current `entity_id`:

- `BusinessOrganization`
- `BusinessLocation`
- `BusinessLicense`
- `RegistryRecord`
- `ComplaintRespondent`

Use a stable source/license key when available. Treat the current name/address hash as a snapshot-local record key or fallback fingerprint, not as the permanent domain identity. This should be an additive migration, not an immediate rewrite: preserve current IDs and mappings while the new organization, location, licence, property, and source-record semantics are validated against real refreshes.

---

## 6. Housing/property findings

### What is already right

**MEASURED**

The residential implementation is explicitly separate from the storefront registry. It uses a property-first flow, candidate properties, dated relationships, role-specific parties, and fail-closed address handling ([`src/residential.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/residential.py:494) lines 494–621 and [`src/residential.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/residential.py:661) lines 661–779).

This separation should remain. Merging housing data into `dc_businesses.csv` would erase the distinction between:

- a property;
- a licensee;
- an owner;
- a manager;
- an agent;
- a storefront business.

The source documentation explicitly warns that BBL contact fields do not establish OTR ownership or property control ([`data/reference/RESIDENTIAL_SOURCE.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/data/reference/RESIDENTIAL_SOURCE.md:19) lines 19–41).

### Current limitations

**MEASURED**

- Residential source loading combines local relationship files and uses a `sources_version` based on file size and modification time, not content hash or source manifest ([`src/residential_sources.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/residential_sources.py:31) lines 31–80).
- Current residential files are July-derived according to source documentation, while the storefront reference has undergone the September refresh.
- The BBL residential builder operates on local exports and active housing classifications; it does not retrieve authoritative updates ([`scripts/build_residential_reference.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/scripts/build_residential_reference.py:193) lines 193–304).
- RentRegistry is a manually supplied public-portal export adapter, not an authenticated office source or API client ([`scripts/build_rentregistry_reference.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/scripts/build_rentregistry_reference.py:35) lines 35–231).
- The property index intentionally withholds unsafe quadrantless keys. That improves precision but creates recall loss for properties whose only safe key is withheld.
- No residential ground-truth evaluation set establishes false property matches, missed property matches, or role errors at operational scale.

### Model readiness

The existing model can represent:

- multiple parties at one property;
- different roles;
- source records;
- validity intervals;
- source disagreement as separate relationship records.

It cannot yet safely represent:

- a canonical organization across sources;
- superseding owner or manager relationships;
- source confidence changes over time;
- source snapshot provenance at the property and relationship level;
- reviewer corrections as versioned relationship assertions.

The right next step is to strengthen the property/relationship model and its evidence, not to fold housing into the storefront registry.

---

## 7. Registry API-readiness findings

| Capability | Business data | Housing data |
|---|---|---|
| Current source | Local BBL/DSLBD exports | Local BBL export plus manual RentRegistry export |
| API client | None | None |
| Raw snapshot storage | Not operationally versioned; raw inputs are ignored/local | Same |
| Normalized storage | CSV registry | Gzipped relationship CSVs |
| Pagination | Not implemented | Not implemented |
| Retry/rate limits | Not implemented | Not implemented |
| Schema-drift detection | Some strict field/classification checks, but no source contract | Required-column checks, but no source contract |
| Full/incremental refresh | Full/local rebuild; limited merge helpers | Local rebuild |
| Active/expired support | Separate active and expired files, no temporal license model | Relationship dates exist, but source refresh lifecycle is weak |
| Snapshot version | DataFrame content hash only | Size/mtime-derived version |
| Provenance | Partial source notes and generated files | Relationship-level provenance exists; snapshot-level provenance does not |
| Adoption validation | Tier A and builder tests; no transactional current-pointer adoption | Builder/index tests; no adoption gate |
| Rollback | Git/manual file replacement | Git/manual file replacement |
| Refresh failure behavior | Script failure; no last-known-good service pointer | Missing files can disable residential enrichment |
| Ingestion tests | Builder/parser tests; no live contract tests | Builder/parser tests; no live contract tests |

**Conclusion: the repository does not yet implement governed authoritative API refresh.**

The repository does not establish:

- which official APIs exist;
- credentials or access rules;
- rate limits;
- field semantics;
- pagination semantics;
- change-feed support;
- source retention permissions;
- expiration semantics;
- acceptable refresh cadence.

Those are **UNVERIFIED** and require external source research. API-backed refresh is nevertheless a product requirement for both the business and housing registries. The connector may differ by source: one source may provide REST, while another may provide a dataset endpoint, authenticated feed, or scheduled export. The common contract is retrieval, immutable snapshotting, validation, adoption, and rollback—not necessarily one transport protocol.

### Recommended operating model

Use authoritative APIs to refresh and validate local snapshots, but do not make complaint resolution depend on a live API call.

A validated local snapshot provides:

- reproducibility;
- deterministic batch results;
- offline operation;
- lower latency;
- auditable evidence;
- safe rollback;
- a known source version for every proposal.

A live API can be used later for opt-in enrichment or refresh, but it should not silently change a reviewer’s proposal during a batch. A complaint run should bind to one validated snapshot.

---

## 8. Manual knowledge and repeated failures

Current mechanisms include:

1. approved entity-group mappings;
2. reviewer aliases;
3. optional brand-merge decisions;
4. per-batch reviewer decisions;
5. hard-coded classification and safety vocabularies.

The approved entity-group loader validates canonical IDs and fails closed on stale records ([`src/entity_group_mapping.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/entity_group_mapping.py:78) lines 78–148). The reviewer alias store records reviewer, note, timestamp, and source row, but no effective date, expiration, supersession, evidence bundle, or scope ([`src/reviewer_aliases.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/reviewer_aliases.py:155) lines 155–201).

### Can these support a governed parallel index?

**INFERRED: not safely in their current form.**

They could become the basis for one, but the index needs explicit records such as:

- `mapping_id`;
- mapping type;
- exact key or normalized key;
- target entity/property/license/relationship;
- scope;
- author;
- reviewer;
- reason;
- evidence references;
- source snapshot;
- created date;
- effective date;
- optional expiration;
- superseded-by;
- status;
- allowed automation level.

Supported mapping types should include:

- normalized address → property;
- name + address → entity or license;
- alias → entity/location;
- explicit exclusion;
- known ambiguity;
- reviewer-confirmed property relationship.

Current aliases are not direct automatic force matches, which is a useful safety property. However, they are process-global and can affect future rows with the same alias. Without scope or expiration, a once-correct decision can remain active indefinitely.

The smallest safe first step is a **review-only mapping index**. Automatic application should require explicit evidence, exact scope, current snapshot compatibility, and a governed approval level.

---

## 9. Reviewer application findings

### Strengths

**MEASURED**

The application currently supports:

- batch upload;
- header mapping;
- single-entry lookup;
- candidate alternatives;
- explanation text;
- business and residential presentations;
- residential role selection;
- expired-license second look;
- explicit confirm/correct/defer/discard actions;
- reviewer aliases;
- local decision persistence;
- CSV export.

The residential controls expose role, source, source record, and validity information, which is materially better than presenting one opaque “match” label.

### Safety issues

#### Unreviewed `MEDIUM` rows can export as `"auto"`

**MEASURED**

`apply_decisions` assigns `"auto"` to unreviewed rows that already have an entity ID. That includes rows that were routed to a verification queue, not only high-confidence automatic matches ([`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:814) lines 814–870).

This is a P1 safety issue. The export contract must distinguish at least:

- automatic proposal;
- reviewer-confirmed proposal;
- reviewer-corrected proposal;
- unresolved;
- deferred;
- rejected;
- failed.

#### Decision storage is not operationally durable

**MEASURED**

`DecisionStore` writes a local JSON file using a temporary replacement pattern, but a corrupt file degrades to an empty store rather than producing a hard failure ([`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:725) lines 725–777).

The batch decision path is based on the source filename. Different uploads with the same filename can therefore collide. The decision key falls back to row position when no complaint ID exists, and duplicate complaint IDs receive positional suffixes ([`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:232) lines 232–239; [`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:420) lines 420–460).

This is insufficient for interrupted work, multiple reviewers, reordered batches, or repeated submissions.

### Explanation and alternatives

The current reviewer context does expose alternatives, address evidence, residential relationships, and notes. That is a good foundation.

The missing piece is a structured evidence model that distinguishes:

- submitted evidence;
- registry evidence;
- inferred evidence;
- contradictory evidence;
- source freshness;
- rejected alternatives;
- reviewer-added evidence;
- manual mapping provenance.

### Business versus housing presentation

The application does maintain a meaningful distinction:

- storefront candidates use business entity fields;
- residential candidates use property, party, role, and source fields;
- residential candidates can be shown when storefront matching is unsafe.

That separation should be preserved in the future UI.

### Recovery, export, deployment, and accessibility

**INFERRED**

- Recovery is local and best-effort, not transactional.
- There is no durable audit history of every decision revision.
- There is no multi-user locking or conflict resolution.
- There is no validation gate requiring every export row to have an explicit disposition.
- There is no Salesforce transmission or delivery receipt.
- Single-lookup history is session-local.
- Functional AppTest coverage exists, but no visual screenshot comparison or accessibility acceptance test was run.
- Local deployment has no authentication, tenancy, backup, retention, or health-check boundary.

The AppTest files establish functional behavior, including residential controls, but do not prove visual usability ([`tests/test_app.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/tests/test_app.py:416) lines 416–548).

---

## 10. Salesforce-boundary findings

### Existing plans

**MEASURED**

Salesforce integration exists in planning documents, not code. The documents propose an adapter boundary, staged integration, and a result envelope, but there is no client or endpoint implementation ([`docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md:14) lines 14–69).

`column_mapping.py` is only a generic CSV input adapter ([`column_mapping.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/column_mapping.py:1) lines 1–99).

### Required contract

A future JSON contract should separate:

- intake identity;
- submitted fields;
- source coverage;
- proposed resolution;
- reviewer state;
- evidence;
- alternatives;
- snapshot provenance;
- mapping provenance;
- transmission state.

At minimum:

```text
complaint_id
respondent_id
submitted_name
submitted_address
complaint_category
source_system
intake_received_at
resolution_domain
proposed_entity_or_property
decision_status
confidence
reviewer_action
evidence[]
alternatives[]
registry_source
registry_snapshot_id
manual_mapping_ids[]
error_state
retry_state
```

`respondent_id` should not be fabricated by splitting a free-text name. The existing multi-business detection correctly routes such rows to review rather than inventing respondent records.

### Evidence artifact tradeoff

A living CSV is acceptable as a pilot exchange artifact, but it is a poor canonical audit store because it has:

- weak concurrent-write behavior;
- no transactional revision history;
- weak row-level permissions;
- fragile links;
- unclear retention;
- poor supersession semantics;
- high risk of accidental overwrite.

A transactional evidence store is safer as the canonical store. Salesforce should receive a compact, allowlisted resolution record and a stable evidence-record reference. The detailed evidence store can retain alternatives, source snapshots, reviewer history, and mapping provenance. The audit does not select SQLite, PostgreSQL, or another implementation: that decision depends on deployment location, reviewer concurrency, IT ownership, backup requirements, and Salesforce permissions.

That design keeps Salesforce from becoming the registry, matcher, evidence warehouse, and relationship database simultaneously.

### Transport boundary

Salesforce transport should be separate from:

- matching;
- registry ingestion;
- reviewer state;
- evidence generation.

It needs:

- idempotency keys;
- explicit retryable versus terminal errors;
- dry-run mode;
- request/response audit;
- reconciliation;
- allowlisted fields;
- authentication and secret management;
- no automatic creation of contacts or relationships without an approved data model.

All Salesforce object names, API fields, authentication, permissions, retention, and retry requirements remain **UNVERIFIED**.

---

## 11. Test and evaluation gaps

### Current verification

**MEASURED**

- Tier A:
  - `eval_dirty_cases_1.csv`: 44/44
  - `eval_dirty_cases_2.csv`: 45/45
  - `eval_dirty_cases_3.csv`: 21/21
  - `adversarial_cases_codex_3_address_alternates.csv`: 90/90
  - Current total: **200/200**
- Path agreement: **250/250** entity and confidence agreement, including the duplicate Codex 4 suite.
- Pytest: **822 passed, 71 warnings**.
- Current active and expired registry IDs: no duplicates.
- Current approved mapping IDs: no missing canonical IDs.

The current Tier A total is 200 because the owner intentionally purged retired evaluation material. `EVAL.md` row 95 records the authorized retirement of `C028` and the resulting 44/44, 45/45, 21/21, 90/90 baseline. The standing `AGENTS.md` requirement still describes the former 201/201 population. That statement is stale; it does not establish a current regression. The GitHub workflow should be checked against the adopted 44/45/21/90 roster ([`AGENTS.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/AGENTS.md:110) lines 110–160; [`.github/workflows/eval.yml`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/.github/workflows/eval.yml:35) lines 35–91; [`EVAL.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/EVAL.md:1578)).

### Tier B diagnostic

**MEASURED, not a governed scoreboard result**

The current in-memory Tier B run over 1,605 rows produced:

- wrong-merge: 0.47%;
- missed-merge: 0.98%;
- count-exact: 98.03%;
- maximum overcount: 9;
- location accuracy: 82.25% of 1,594 judged rows;
- unknown bucket: 6.54%.

The inherited EVAL baseline records location accuracy around 90.97%, but EVAL row 96 says Tier B was not rerun after the September registry adoption. Therefore, the current 82.25% result must be treated as a diagnostic requiring population and label reconciliation, not as a new official baseline or a proven code regression.

The earlier path-agreement work also establishes why 250/250 raw agreement is not sufficient: singleton-heavy agreement does not exercise cluster propagation. The project’s own evaluation history requires harmful-versus-beneficial, propagated-row analysis before wiring clustered processing into production.

### Coverage matrix

| Capability | Current coverage | Gap |
|---|---|---|
| Business matching | Direct unit tests, Tier A, Tier B | Stable identity and refreshed-snapshot behavior |
| Address parsing/disambiguation | Strong unit tests and Tier A | Real intake-schema coverage |
| Confidence routing | Unit tests and Tier A | Export semantics for unreviewed `MEDIUM` |
| Residential lookup | Unit/index/builder tests and AppTest | No meaningful labeled property/role truth set |
| Expired licenses | Unit tests and EVAL probe | No closure corpus or validated historical-search gate |
| API ingestion | None | No client, schema, pagination, retry, adoption, or rollback tests |
| Manual mappings | Loader and alias tests | No lifecycle, expiry, supersession, scope, or concurrency tests |
| Reviewer app | Functional AppTest | No visual, accessibility, multi-user, or interrupted-session tests |
| Salesforce boundary | None | No JSON schema, transport, retry, idempotency, or reconciliation tests |
| Batch resume | Some `clean_batch` tests | No cross-run/snapshot identity or corruption tests |
| Failure handling | Some unit coverage | Silent API failure and corrupt decision-store behavior remain risky |

### Metric risks

The Tier A scorer accepts some `REVIEW`/`NO_MATCH` outcomes as correct at the entity-outcome level. That can conceal whether the system withheld the correct candidate or merely avoided choosing. Headline pass rates therefore do not replace per-row evidence.

The project’s governing rules correctly require separate false-match and missed-match reporting and per-row diffs ([`EVAL.md`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/EVAL.md:11) lines 11–30). Future evaluation should extend that discipline to:

- reviewer queue impact;
- propagated rows;
- residential property errors;
- role errors;
- manual mapping activation;
- expired-license candidate size;
- snapshot-to-snapshot diffs.

---

## 12. Documentation disposition

| Document or group | Classification | Recommendation and preserved decisions |
|---|---|---|
| `EVAL.md` | **Authoritative and necessary** | Preserve append-only history and protected labels/scorers. It remains the status authority |
| `AGENTS.md` | **Necessary operating contract, partly stale** | Keep. Reconcile the 18,048/201/816 statements only through an authorized documentation update |
| `README.md` | **Authoritative product/operation document, partly stale** | Keep and eventually reframe around intake/review rather than a historical cleanup demo |
| `ROADMAP.md` | **Mixed active roadmap and historical docket** | Replace with one current backlog only after preserving path-agreement, housing, registry-refresh, and expired-lane decisions |
| `data/reference/SOURCE.md` | **Necessary provenance reference** | Keep; extend with manifest and adoption history once implemented |
| `data/reference/RESIDENTIAL_SOURCE.md` | **Necessary provenance and safety reference** | Keep; update source currency and authority status |
| `docs/IT_DATA_FLOW.md` | **Useful reference** | Keep and promote its boundaries into the future architecture document |
| `docs/CODEMAP.md` | **Stale or contradicted by code** | Regenerate after boundaries stabilize; do not use as current status |
| `docs/COO_SUMMARY.md` | **Useful external narrative, stale metrics** | Keep for stakeholder history, but date-stamp or reconcile figures |
| `docs/FLUENCY.md` | **Presentation/reference document** | Keep if used externally; do not treat it as architecture or status |
| `AUTOPSY_2026-07-26.md` | **Historical evidence worth preserving** | Keep; it explains why prior workflows failed |
| `DIAGNOSIS_FAILURE_CATALOGUE.md` | **Useful historical method** | Keep; it records evaluation safeguards |
| `DEMO_INPUTS.md` | **Useful reference** | Keep verified demo cases |
| Stress-set decisions and rulings | **Historical evaluation evidence** | Preserve; do not delete or rewrite without owner approval |
| `docs/tasks/TASK_10`, `TASK_11`, `TASK_12` | **Current evidence and decisions** | Keep, but link from one active backlog |
| Salesforce planning documents | **Useful proposed design** | Consolidate into an approved architecture/backlog after IT decisions |
| Old handoffs and sequencing documents | **Superseded or duplicative** | Retain as historical evidence until the owner approves archival |
| `docs/tasks/closed/` | **Historical evidence archive** | Preserve; do not delete or silently rewrite |
| `ARCHITECTURE.md` | **Missing** | Create only after approval, using current executable boundaries rather than historical plans |

The repository has no single current architecture document. That is the largest documentation gap.

---

## 13. Product release blockers and architectural risks

The original audit labelled several items `P0`. Because this repository is not
yet the paralegal's deployed production system, this revision uses **release
blocker** for conditions that must be resolved before operational deployment.
The label does not imply an active production incident.

### Release blocker 1 — unsafe reviewer export state

**Evidence:** unreviewed rows with an entity ID can receive `"auto"`; corrupted decision JSON becomes an empty store ([`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:725) and [`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:814)).

**Impact:** a reviewer queue can be mistaken for confirmed output.

### Release blocker 2 — no validated registry snapshot lifecycle

**Evidence:** local builders exist, but no API client, manifest, current pointer, rollback, or source adoption transaction exists.

**Impact:** a refresh can alter proposals without a durable source explanation or reliable rollback.

### Release blocker 3 — insufficient identity model for temporal refreshes

**Evidence:** business IDs hash name and address; active and expired data use separate files rather than temporal license records.

**Impact:** address formatting, relocation, renewal, or source changes can appear as entity creation, closure, or replacement. Introduce durable source, licence, location, and organization identifiers alongside the current IDs before migrating existing behavior.

### P1 — divergent production paths

**Evidence:** Streamlit uses row-level processing; CLI defaults to clustered processing; batch enrichment differs between `app.py` and `clean_batch.py`.

**Impact:** the same complaint can receive different behavior depending on entry point.

### P1 — non-durable review identity

**Evidence:** source-stem decision files and row-position fallback keys.

**Impact:** repeated filenames, reordered rows, duplicate IDs, or interrupted sessions can misassociate decisions.

### P1 — incomplete housing evidence and evaluation

**Evidence:** property-first model exists, but residential sources are local/manual and no property/role ground-truth evaluation is present.

**Impact:** a correct structural model can still produce unsupported or stale relationship proposals.

### P1 — no Salesforce contract or transmission boundary

**Evidence:** only planning documents exist.

**Impact:** future integration could couple transport, matching, review, and evidence in an unsafe way.

### P1 — manual knowledge lacks lifecycle governance

**Evidence:** aliases and approved mappings lack scope, expiration, supersession, and snapshot compatibility.

**Impact:** one correction can remain active too broadly or indefinitely.

### P2 — documentation and CI lag after intentional changes

**Evidence:** 19,053 versus 18,048; the current owner-authorized 200-row population versus historical 201-row references; 822 tests versus the 816 floor; workflow and CODEMAP use older expectations.

**Impact:** operators can misread current readiness and future gates can validate the wrong population.

### P2 — deployment and accessibility gaps

**Evidence:** local Streamlit/filesystem operation, functional AppTest but no visual or accessibility verification.

**Impact:** the application may be usable in a developer environment but unsafe or confusing in an intake office.

### P2 — performance refactor risk

The current code does build indexes once in the main paths. Existing profiling identifies fuzzy matching and address disambiguation as dominant costs, while index construction is small. Refactoring should therefore be justified as maintainability and testability work, not advertised as a measured runtime optimization.

---

## 14. Recommended target boundaries

The repository can support the product direction if the following boundaries are made explicit.

1. **Intake adapter**
   - CSV and future Salesforce input.
   - Produces immutable complaint/respondent records.
   - Preserves submitted fields and source identifiers.

2. **Registry snapshot service**
   - Retrieves or accepts source exports.
   - Stores raw snapshot manifest and normalized snapshot.
   - Records source, retrieval time, effective dates, status, schema, hash, builder version, validation results, and adoption state.
   - Exposes one selected snapshot to matching.

3. **Business resolution service**
   - Resolves organization, location, license, and registry records separately.
   - Does not own review persistence or transport.

4. **Property and relationship service**
   - Keeps properties separate from storefront businesses.
   - Represents owners, managers, licensees, agents, and other parties as dated relationships.
   - Treats property identity as the root.

5. **Evidence and proposal model**
   - Stores candidate, confidence, evidence, alternatives, contradictions, source snapshot, and uncertainty.
   - Makes explanations structured rather than only rendered prose.

6. **Review workflow service**
   - Stores immutable decision revisions.
   - Separates machine proposal status from reviewer decision status.
   - Supports resume, locking, audit history, correction provenance, and export validation.

7. **Governed knowledge index**
   - Stores aliases, mappings, exclusions, ambiguities, and reviewer-confirmed relationships with lifecycle metadata.
   - Defaults to review-only application.

8. **Integration/export service**
   - Produces an allowlisted JSON contract.
   - Handles Salesforce transport, retries, idempotency, reconciliation, and delivery audit.
   - Does not perform matching or own registry data.

9. **Reviewer UI**
   - Displays proposals, evidence, alternatives, uncertainty, source freshness, and required reviewer action.
   - Calls services rather than reimplementing domain decisions.

---

## 15. Recommendations and delivery sequence

The recommendations below remain useful, but their original numbering should
not be read as implementation order. Use this sequence for future buildouts:

1. **Reviewer safety:** separate machine proposal state from reviewer decision
   state; prevent unreviewed verification rows from exporting as automatic;
   detect corrupt state; give uploads and rows stable identities.
2. **Internal contracts:** define JSON-compatible complaint, respondent,
   proposal, evidence, decision, and error records; retain CSV as an adapter;
   never fabricate respondents from a multi-business free-text field.
3. **Snapshot lifecycle:** add manifests, validation results, adoption records,
   last-known-good selection, and rollback for business, expired-licence, and
   housing snapshots.
4. **First API connector:** retrieve the authoritative business source into an
   immutable candidate snapshot; handle pagination, retries, rate limits, and
   schema validation; compare it with the adopted registry; require manual
   adoption.
5. **Second API connector:** reuse the refresh infrastructure for housing and
   property relationships while preserving the property-first model and dated
   roles.
6. **Governed manual knowledge:** add scoped, evidenced, expiring, supersedable
   review-only mappings before considering automatic use.
7. **Salesforce sandbox integration:** implement the approved JSON contract,
   idempotency, retry classification, reconciliation, and transmission audit.
8. **Reviewer UI redesign:** build around batch intake, evidence comparison,
   explicit disposition, safe resume, and export readiness; validate it with
   the intake paralegal.
9. **Documentation consolidation:** keep the operating contract and evaluation
   history current, then consolidate architecture and roadmap material after
   the first boundaries are established. Classify old documents before any
   archive or deletion.

### R1. Establish one current architecture and status core

- **Problem addressed:** contradictory counts, stale roadmap/CODEMAP claims, and no architecture boundary.
- **Evidence:** current source files contain 19,053 rows while standing instructions still cite 18,048; the owner-authorized Tier A population is now 200 rows while old documents cite the former 201-row population.
- **Proposed change:** after approval, create `ARCHITECTURE.md`, make one roadmap/backlog authoritative, and reconcile stale operational counts without rewriting EVAL history.
- **User benefit:** one reliable explanation of what is shipped and what is proposed.
- **Risk:** documentation changes can erase historical decisions if files are deleted or rewritten.
- **Validation:** compare every current claim against executable entry points, hooks, and tests; preserve dated corrections.
- **Dependencies:** owner approval and a decision about which roadmap is active.
- **Horizon:** required now.

### R2. Add snapshot manifests and validated adoption

- **Problem addressed:** no source version, effective dates, current pointer, rollback, or refresh history.
- **Evidence:** builders consume local files; `reference_version` is only a DataFrame content hash; residential versioning is size/mtime-based.
- **Proposed change:** introduce a manifest and adoption record for current business, expired, and residential snapshots, then prove API retrieval through source-specific connectors. Complaint resolution should consume adopted local snapshots rather than depend on live source availability.
- **User benefit:** every proposal can be traced to a reproducible source snapshot, and outages can safely use the last validated snapshot.
- **Risk:** incorrect adoption rules could replace a safe snapshot with a bad one.
- **Validation:** schema checks, duplicate checks, identity reconciliation, Tier A, Tier B diagnostic, residential checks, and rollback simulation.
- **Dependencies:** source definitions, acceptance gates, and owner decisions about active/expired semantics.
- **Horizon:** required now.

### R3. Define an internal intake and result contract

- **Problem addressed:** the system is CSV/DataFrame-shaped and has no stable JSON boundary.
- **Evidence:** `column_mapping.py` is only an input adapter; no `respondent_id` contract or result envelope exists.
- **Proposed change:** add an internal JSON-compatible contract for complaint, respondent, source, proposal, evidence, alternatives, reviewer action, and errors; keep CSV as an adapter.
- **User benefit:** Salesforce can be added later without changing the matcher or reviewer domain model.
- **Risk:** premature field choices could freeze the wrong Salesforce assumptions.
- **Validation:** schema tests, duplicate and missing-ID tests, round-trip CSV/JSON tests, explicit PII allowlist.
- **Dependencies:** owner decision on complaint/respondent cardinality and Salesforce identifiers.
- **Horizon:** required now.

### R4. Repair review-state safety and durability

- **Problem addressed:** unreviewed `MEDIUM` rows can export as `"auto"`; local JSON is not a concurrent audit store.
- **Evidence:** [`src/review.py`](/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-EntryCleanUp-Project/src/review.py:814) lines 814–870 and lines 725–777.
- **Proposed change:** separate proposal status from review status; require explicit export disposition; bind decisions to complaint/respondent, input fingerprint, run, and snapshot; add revision history and locking.
- **User benefit:** reviewers can safely resume work and exported results cannot silently appear confirmed.
- **Risk:** changing status semantics affects existing exports and tests.
- **Validation:** interrupted-session, corrupt-store, duplicate-upload, reorder, concurrent-write, and export-gate tests.
- **Dependencies:** R2 and R3.
- **Horizon:** required now.

### R5. Choose and unify the production processing path

- **Problem addressed:** row-level, clustered, app, and CLI paths can differ.
- **Evidence:** `app.py` uses row-level processing; the CLI defaults to clustered; `clean_batch.py` duplicates residential enrichment.
- **Proposed change:** expose one application service with an explicit mode; make the operational intake path row-level or clustered by owner decision; move shared enrichment into that service.
- **User benefit:** the same complaint receives the same result regardless of entry point.
- **Risk:** clustered processing currently has unresolved propagation risk; wiring it prematurely could spread errors.
- **Validation:** per-row path diffs, propagated-row counts, harmful-versus-beneficial disagreements, Tier A, Tier B, and batch equivalence tests.
- **Dependencies:** owner decision on operational clustering and a governed Tier B rerun.
- **Horizon:** required now.

### R6. Build a residential truth and source-governance lane

- **Problem addressed:** property-first structure lacks sufficient current-source and outcome validation.
- **Evidence:** residential sources are local/manual; no residential labeled evaluation set exists.
- **Proposed change:** define property and relationship truth sets, source authority rules, dated relationship semantics, and explicit reviewer-only versus automatic outcomes.
- **User benefit:** housing proposals become explainable and safe without inferring ownership from weak evidence.
- **Risk:** relationship labels are sensitive and may be difficult to obtain or verify.
- **Validation:** false-property, missed-property, wrong-role, stale-relationship, source-conflict, and expired-relationship cases.
- **Dependencies:** source-owner approval and privacy/retention decisions.
- **Horizon:** required now for housing expansion; useful later for broader automation.

### R7. Add a governed manual knowledge index

- **Problem addressed:** aliases and mappings lack scope, expiration, supersession, and evidence.
- **Evidence:** current alias and approved mapping schemas are narrow and process-local.
- **Proposed change:** create review-only mapping records with author, reason, evidence, source snapshot, effective/expiration dates, scope, approval, and supersession.
- **User benefit:** repeated failure modes can be corrected without hard-coding permanent force matches.
- **Risk:** bad mappings can systematically repeat mistakes.
- **Validation:** exact-key and near-key trap suites, whole-registry sweeps, activation counts, expiration tests, and per-row diffs.
- **Dependencies:** R2 and explicit automation-level policy.
- **Horizon:** useful later, after the first review-state slice.

### R8. Implement Salesforce transport only after contract approval

- **Problem addressed:** Salesforce plans exist without a transport boundary.
- **Evidence:** no Salesforce code, schema tests, credentials, retry policy, or object mapping exists.
- **Proposed change:** add a separate client after IT decisions; use allowlisted JSON, idempotency, dry-run, retry classification, reconciliation, and delivery audit.
- **User benefit:** confirmed results can move to Salesforce without making Salesforce the matcher or evidence store.
- **Risk:** incorrect write permissions or duplicate retries can create harmful records.
- **Validation:** contract tests, mock transport tests, duplicate/retry tests, permission tests, reconciliation tests, and end-to-end sandbox validation.
- **Dependencies:** R3, evidence-store decision, Salesforce object/API decisions, authentication, and retention policy.
- **Horizon:** useful later.

### R9. Harden reviewer deployment and visual usability

- **Problem addressed:** functional smoke tests do not prove visual hierarchy, accessibility, or operational recovery.
- **Evidence:** AppTest coverage exists, but no visual comparison or accessibility acceptance suite was run.
- **Proposed change:** define reviewer acceptance criteria, add visual snapshots or explicit manual review, keyboard/focus/error-state checks, authentication, backup, and deployment health checks.
- **User benefit:** intake staff can understand uncertainty and operate safely under real conditions.
- **Risk:** visual changes can distract from unresolved data-model safety if done too early.
- **Validation:** real or de-identified batch pilot, visual review, accessibility checklist, interrupted-session test, and export audit.
- **Dependencies:** R4 and a representative pilot dataset.
- **Horizon:** useful later, after safety boundaries are stable.

---

## 16. Open decisions requiring owner input

1. Is the first operational scope:
   - storefront businesses only;
   - storefront plus residential review leads;
   - or full property-party resolution?

2. What are the authoritative business and housing sources, and what access, retention, refresh, and redistribution rules apply?

3. What is the canonical identity policy for:
   - organization;
   - location;
   - license;
   - property;
   - respondent?

4. Should a license renewal retain one business/location identity or create a new license record under the same organization/location?

5. Is clustered processing allowed in the operational intake path, or should row-level processing remain the canonical safety path?

6. What Salesforce object and field contract will represent:
   - complaint;
   - respondent;
   - proposed resolution;
   - reviewer decision;
   - evidence reference?

7. Should the canonical evidence store be SQLite for a controlled pilot, PostgreSQL/a managed service, or another approved system?

8. Which manual mappings may automatically affect proposals, and which must remain review-only?

9. What reviewer roles, approval requirements, retention periods, and correction supersession rules apply?

10. What real or de-identified complaint population will validate:
    - housing behavior;
    - expired-license behavior;
    - source refresh behavior;
    - reviewer usability?

11. Is the existing aggregate/dashboard work to remain out of scope, or should it return as an operational reporting feature?

---

## 17. Commands run and verification results

| Command or check | Result |
|---|---|
| Read `AGENTS.md`, `README.md`, `EVAL.md`, `ROADMAP.md` | Completed before audit |
| `git status --short --branch` | `## main`; clean |
| `git remote -v` | No configured remote/upstream |
| `git log --oneline -n 12` | Latest commit `97bebad Rewrite the spoken document as prose`; recent work includes expired-license lane, September registry work, residential safeguards, and Salesforce planning |
| `.venv/bin/python -m pytest -q -p no:cacheprovider` | **822 passed, 71 warnings in 136.52s** |
| Tier A `eval_dirty_cases_1.csv` | **44/44** |
| Tier A `eval_dirty_cases_2.csv` | **45/45** |
| Tier A `eval_dirty_cases_3.csv` | **21/21** |
| Tier A `adversarial_cases_codex_3_address_alternates.csv` | **90/90** |
| `scripts/eval_path_agreement.py` | **250/250** entity and confidence agreement; includes duplicate Codex 4 suite and is not the governed Tier A total |
| In-memory current Tier B diagnostic | 0.47% wrong-merge, 0.98% missed-merge, 98.03% count-exact, 82.25% location accuracy over 1,594 judged rows; no output file written |
| Current reference duplicate-ID check | 0 duplicates |
| Expired reference duplicate-ID check | 0 duplicates |
| Approved mapping IDs against current reference | 0 missing IDs |
| `git diff --check` | No output; no whitespace errors |
| `git diff --numstat HEAD -- EVAL.md` | No output; `EVAL.md` unchanged |
| Final `git status --short --branch` | Clean |

The 71 warnings are primarily expected fixture/reference warnings, including reduced-fixture approved-mapping warnings and known BBL activity/contact warnings. They did not fail the test run.

---

## 18. Bounded starting program

After owner approval, begin with two bounded milestones inside this repository.
They establish product safety first and then prove the registry-refresh
architecture with real source data.

### Milestone A — snapshot-bound intake, proposal, review, and export

Scope:

1. Define internal complaint and respondent input records.
2. Add CSV and JSON adapters without adding Salesforce transport.
3. Bind each run to a local snapshot manifest.
4. Reuse the current row-level matcher and separate residential lane.
5. Emit a structured proposal containing the proposed entity or property,
   confidence, evidence, alternatives, source snapshot, uncertainty, and
   machine status.
6. Persist reviewer decisions with stable complaint, respondent, run, input,
   and snapshot keys.
7. Separate machine proposal status from reviewer decision status.
8. Export allowlisted JSON and CSV results with an explicit disposition.
9. Leave thresholds, labels, scorers, protected paths, and prior EVAL history
   unchanged.

Acceptance criteria:

- the current four Tier A suites remain **200/200** over the intentionally
  re-baselined 200-row population;
- pytest does not fall below the current governed floor, and the session
  reports the actual result rather than copying the audit's 822 count;
- no unreviewed `MEDIUM` row exports as confirmed or automatic;
- a repeated filename cannot reuse decisions from a different input;
- a changed input or snapshot cannot silently reuse prior decisions;
- interrupted and corrupt-state behavior is explicit and tested;
- no live API or Salesforce dependency is required.

### Milestone B — business-registry API to candidate snapshot

Scope:

1. Confirm the authoritative business source, access method, credentials,
   pagination, rate limits, status semantics, retention rules, and refresh
   cadence through current official documentation and stakeholder input.
2. Implement one source-specific connector that retrieves records into an
   immutable raw candidate snapshot.
3. Record retrieval metadata, schema version, hashes, source record IDs,
   effective and expiration fields, connector version, and errors.
4. Normalize the candidate into the internal registry schema without replacing
   the adopted snapshot.
5. Compare the candidate with the adopted snapshot at both source-record and
   domain-identity levels.
6. Run schema, duplicate, mapping, Tier A, Tier B diagnostic, and applicable
   refresh checks.
7. Require an explicit manual adoption decision and retain a rollback path.
8. Continue complaint resolution from the last validated snapshot when
   retrieval or validation fails.

Acceptance criteria:

- the connector handles pagination, retries, rate limits, partial failure, and
  schema drift explicitly;
- raw and normalized candidate snapshots have durable manifests;
- no refresh can silently become current;
- every changed, vanished, and added source record is reportable;
- failed retrieval or validation leaves the adopted snapshot untouched;
- complaint resolution remains deterministic within an adopted snapshot;
- expired licences remain a separate temporal candidate lane rather than being
  concatenated into the active fuzzy index.

After Milestone B, apply the same refresh contract to housing sources while
preserving the property-first relationship model. Salesforce transport and the
full reviewer visual redesign remain later milestones. This program validates
the target boundaries without creating a parallel repository or committing to
a wholesale rewrite.
