# OAG IT discovery questions — Salesforce integration

**Written:** 2026-09-12  
**Purpose:** questions to resolve before Salesforce integration is promoted
from the pre-roadmap into committed product scope  
**Companion:** `docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md`

The public Experience Cloud form establishes what complainants enter. These
questions concern the internal Salesforce record model, staff workflow and
deployment controls that cannot be inferred from that form.

## Bring to the first technical meeting

If possible, ask OAG IT for a sandbox schema export or screenshots from Setup,
not complaint contents. Useful artifacts are an object relationship diagram,
field list with API names and types, relevant picklist values, and a list of
Flows or triggers on the affected objects.

## A. Required before a CSV pilot

| Question for OAG IT | Why the answer changes the design | Useful artifact |
|---|---|---|
| 1. Which object stores a submitted complaint, and is it a standard Case, a custom object or part of a managed package? | Establishes the stable case key and the supported extension surface. | Object label and API name. |
| 2. Where are respondent businesses stored? Is there one business per complaint, a child collection, fields on the complaint, or a relationship to Account? | Determines whether one exported row represents a complaint or a respondent. | Relationship diagram and cardinality. |
| 3. What are the API names, data types and requiredness for the visible business fields? | Replaces labels seen in the public form with a reproducible adapter mapping. | Field export for business name, DC-location answer, structured address, email, phone and website. |
| 4. Can one complaint name multiple businesses or other responsible parties, and how does staff record them today? | A safe result needs a respondent-level key; a case ID alone is ambiguous when parties repeat. | Example record shape with synthetic values. |
| 5. Which field distinguishes consumer from tenant complaints, and what are its exact stored values? | The residential router needs real categories or record types, not guessed wording. | Picklist or record-type values. |
| 6. What is the current staff correction and approval workflow for a business name or address? | The cleaner should attach to the existing accountable decision point. | Workflow steps and responsible roles. |
| 7. Which object is OAG's canonical business entity, if one exists? | Prevents a parallel master list or automatic creation of thousands of Account records. | Object owner, matching keys and deduplication policy. |

## B. Required before automated extract or writeback

| Question for OAG IT | Why the answer changes the design | Useful artifact |
|---|---|---|
| 8. Which Flows, Apex triggers, validation rules, duplicate rules or managed-package automations run on the complaint, respondent and business objects? | Batch updates can cause side effects, validation failures or duplicate notifications. | Automation inventory and sandbox test path. |
| 9. Is there a full or partial sandbox with representative object structure, and may it contain an approved de-identified sample? | Integration behavior and permissions need testing without live complaint data. | Sandbox type, refresh policy and sample-data approval. |
| 10. Which integration pattern does OAG permit: scheduled file exchange, Bulk API, REST API, middleware, or a Salesforce-hosted callout? | Determines the service boundary, credentials, retry model and operator. | Platform standard or architecture decision. |
| 11. Can OAG provision a dedicated least-privilege integration user and External Client App? | Server-to-server access should not depend on a staff member's account. | Authentication standard and permission-set owner. |
| 12. What data may leave Salesforce, and what are the rules for encryption, logging, retention, deletion, backup and incident response? | Defines the minimum payload and whether OAG can host or call the current Python service. | Data classification and security requirements. |
| 13. What are the expected historical volume, daily change volume, API limits and processing window? | Selects CSV, Bulk API or smaller REST upserts from measured load rather than preference. | Row counts, peak batch and schedule. |
| 14. Which timestamp or change marker supports incremental extraction, and how should stale results be rejected? | Prevents an old run from overwriting a record staff changed after extraction. | System-modstamp policy or change-data mechanism. |
| 15. How should partial failures be reconciled, retried and reported? | Every source respondent needs a visible final state after batch writeback. | Operations owner and error-handling standard. |

## C. Required before an in-Salesforce review page

| Question for OAG IT | Why the answer changes the design | Useful artifact |
|---|---|---|
| 16. On which staff page should suggestions appear: complaint, respondent, business, or an existing review queue? | Determines whether the UI is a Lightning component, Flow screen, related list or fields in an existing package. | Staff workflow screenshot or page assignment. |
| 17. Which staff roles may view, accept, replace or dismiss a suggestion? | Defines field-level security and the audit actor. | Permission matrix. |
| 18. Must a second person approve bulk or high-confidence changes? | Determines whether acceptance is one action or a staged approval. | Existing approval policy. |
| 19. Which evidence can staff see when deciding: filed values, registry source, alternates, confidence, residential role and source history? | Defines the smallest useful review card and guards against unsupported responsibility claims. | Current case-review conventions. |
| 20. Where should reviewer decisions and corrections be retained, and for how long? | Makes feedback auditable without silently turning every correction into a training label. | Audit and records-retention policy. |
| 21. Which accessibility and language requirements govern the staff surface? | A custom component must meet OAG's actual standards and user needs. | Applicable design-system and accessibility requirements. |

## D. Reference ownership and reporting

| Question for OAG IT or the business owner | Why the answer changes the design | Useful artifact |
|---|---|---|
| 22. Who owns refreshes of the DLCP and DHCD reference snapshots, and how often should they occur? | A match must identify the reference version that supported it. | Owner, cadence and source URLs or jobs. |
| 23. How are obsolete, duplicate or disputed canonical entities handled? | The public registry contains data-quality limits that a writeback cannot silently resolve. | Existing exception and correction process. |
| 24. Which reports should use the approved canonical entity relationship? | Grounds the integration in a concrete operational outcome. | Current complaint-count reports and grouping rules. |
| 25. What baseline should measure staff effort and reviewer overturns? | Time-savings claims need observed workflow data, not estimates. | Pilot reviewers, sampling method and timing method. |

## Decisions to leave open until these answers arrive

- Salesforce object and field API names.
- Whether suggestions live on a respondent, a child suggestion object or an
  existing review object.
- Whether OAG's Account or another object is the canonical business master.
- CSV, Bulk API, REST, middleware or Salesforce-callout architecture.
- Batch cadence and whether change events add value.
- Exact tenant-routing values.
- Staff UI technology and page placement.
- Retention, outbound-data and authentication controls.

The meeting can still produce a useful decision if it answers only the first
seven questions: those answers are enough to replace the provisional adapter
with an exact CSV mapping and define a controlled pilot.

