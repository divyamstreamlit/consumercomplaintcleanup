# Pre-roadmap — Salesforce integration and production-readiness scope

**Written:** 2026-09-12  
**Status:** discovery and sequencing document; it does not mark work complete  
**Status authority:** `EVAL.md`  
**Companion:** `docs/tasks/OAG_IT_DISCOVERY_QUESTIONS.md`

This document defines the Salesforce work that can be scoped before OAG IT
provides the internal object model, staff workflow and security constraints.
It is deliberately upstream of `ROADMAP.md`: the public complaint form shows
what a complainant enters, but it does not show where Salesforce stores that
information or how staff correct and approve it.

## 1. Evidence available now

Two owner-supplied screenshots show OAG's public complaint form running in a
Salesforce Experience Cloud site. The form has five steps: Consumer/Tenant
Contact, Business Information, What Happened, Certification and Attachments.
The visible fields establish two separate data domains.

| Domain | Visible fields | Matching use |
|---|---|---|
| Consumer or tenant | name, home address, email, telephone, ward, DC-resident answer, filing-for-self answer | Exclude from business matching. These fields contain complainant identity and contact information. |
| Respondent business | business name, contact name, DC-location answer, street, city, state, postal code, country, email, telephone, website | Use the business name, business address and explicit DC-location answer. Preserve the rest for traceability; do not score it in the first integration. |
| Case material | what happened, certification, attachments | Exclude from the matcher. The current pipeline needs no narrative, signature or file content. |

The business name and the answer to “Is the Business Located in DC?” are
required in the visible form. The business-address fields are not visibly
marked as required. Missing or incomplete addresses are therefore an ordinary
input shape, not automatically bad data.

The repository establishes the other side of the boundary. The current app
accepts `entered_business_name` and `entered_address`, recommends a stable
`complaint_id`, copies the input rows, and adds machine suggestions and review
fields. It does not read from or write to Salesforce.

## 2. Decisions that do not need the internal Salesforce schema

The first integration should run after submission. A post-submit process can
preserve the filed complaint, attach a suggestion, and let staff decide. It
also keeps a matching failure from blocking intake.

The integration should observe these rules from its first pilot:

1. Match only respondent-business data. Never substitute the consumer's home
   address when the business address is blank.
2. Preserve every original respondent value. Store canonical values as
   suggestions until a staff member approves them.
3. Treat the form's DC-location answer as a coverage signal. An explicit “No”
   should not be forced against a registry of licensed DC entities.
4. Accept a blank business address. The pipeline can still cluster or suggest
   by name, but the absence must remain visible to the reviewer.
5. Represent each respondent as its own matchable row. Repeated case IDs are
   already supported by the reviewer because one complaint may name more than
   one business.
6. Send the smallest useful payload to the matcher: a case key, respondent
   key, business name, business-address fields, DC-location answer and any
   routing field needed for the residential lane.
7. Keep automatic acceptance out of the first pilot. The existing `HIGH`,
   `MEDIUM`, `REVIEW` and `NO_MATCH` values express machine confidence; they do
   not substitute for OAG's approval policy.
8. Version every run. A reviewer must be able to tell which pipeline version,
   reference snapshot and run produced a suggestion.

## 3. Proposed adapter contract

The adapter should translate Salesforce fields into a narrow internal record.
The names on the Salesforce side remain placeholders until OAG IT supplies the
API names.

| Adapter field | Source | Requirement and handling |
|---|---|---|
| `complaint_id` | Salesforce case or complaint key | Required and immutable. Use the real Salesforce record ID or a stable external key. |
| `respondent_id` | respondent record key, or a deterministic case-plus-position key | Required for safe writeback when one complaint has several businesses. |
| `entered_business_name` | Name of Business | Required by the public form; preserve the exact filed value. |
| `entered_address` | composed business-address display value | Compose from business street, city, state, postal code and country. Blank is valid. |
| `business_street` through `business_country` | structured business-address fields | Preserve separately so a later adapter does not need to parse its own composed string. |
| `business_located_in_dc` | Is the Business Located in DC? | Preserve the source value and use it in the coverage gate. Do not infer it from a home address. |
| `complaint_category` or equivalent | internal routing field, if one exists | Needed to measure tenant routing. Its location and values are unknown. |
| `source_updated_at` | Salesforce system timestamp | Supports incremental extraction and stale-write protection. |

The first return contract should be additive. It can travel through CSV before
any API connection exists.

| Return field | Purpose |
|---|---|
| `run_id` | Idempotency and audit key for one processing run. |
| `pipeline_version` | Code version that produced the result. |
| `reference_version` | Registry snapshot used for the result. |
| `coverage_status` | `IN_SCOPE_DC`, `OUTSIDE_DC_REFERENCE`, `RESIDENTIAL_LEAD`, `INSUFFICIENT_INPUT` or `ATTEMPTED`. Final names can change during implementation, but these states must remain distinct. |
| `suggested_entity_id` | Stable canonical entity identifier when the pipeline can name one. |
| `suggested_name` and `suggested_address` | Proposed canonical display values. |
| `confidence` and `resolution_notes` | Machine confidence and concise evidence for review. |
| alternate or lead fields | Candidate evidence for uncertain storefront or residential rows. |
| `review_status` | Pending, accepted, changed or dismissed. |
| `reviewed_by` and `reviewed_at` | Human accountability. |
| `final_entity_id`, `final_name`, `final_address` | Approved result; blank until the workflow records a decision. |

For a Salesforce implementation, a suggestion or review object is preferable
to silently replacing fields on the complaint. Whether that object is a child
record, fields on an existing respondent object, or an existing review object
depends on OAG's schema. The design must avoid creating one Salesforce Account
for every row in the 18,048-record public registry. OAG IT must first identify
the office's canonical business object and its ownership rules.

## 4. Proposed end-to-end workflow

```mermaid
flowchart LR
    A[Experience Cloud complaint] --> B[Salesforce complaint record]
    B --> C[Respondent-only extract]
    C --> D[Adapter and coverage gate]
    D --> E[Entity Cleaner]
    R[Versioned DC reference snapshots] --> E
    E --> F[Suggestion and evidence]
    F --> G[Staff review in existing workflow]
    G --> H[Approved canonical relationship]
    H --> I[Entity-level counts and reports]
```

The approved relationship in the final two steps is the operational value.
The matcher creates a proposal; staff action turns that proposal into governed
case data. Reporting should count complaints through the approved canonical
relationship while retaining the filed business text for audit and correction.

Each writeback should use the complaint key, respondent key and run ID as an
idempotency key. It should also compare `source_updated_at` before applying a
result, so a run cannot overwrite a respondent record that staff changed after
the extract.

## 5. Sequenced scope

### Phase 0 — schema and workflow discovery

OAG IT supplies object names, field API names, relationships, picklist values,
automation dependencies, data classification and the current correction path.
The output is an approved mapping from the adapter contract above to Salesforce.
The questions are held in `OAG_IT_DISCOVERY_QUESTIONS.md`.

**Exit:** every imported value has one source field and one destination; every
write has an owner, permission and rollback path.

### Phase 1 — controlled CSV pilot

IT exports respondent-only records from a sandbox or approved de-identified
sample. The adapter produces the current pipeline's input, and the cleaner
returns suggestions through CSV. Staff review a bounded sample outside any
automatic writeback.

**Exit:** the import/export mapping round-trips stable record keys; no consumer
PII, narrative or attachments enter the matcher; reviewers can explain and
correct every sampled suggestion.

### Phase 2 — structured adapter and production-shaped evaluation

The code accepts structured business-address components, composes the current
display input in one place, and enforces the DC-location coverage gate. A
de-identified, attorney-reviewed sample measures the production distribution,
including blank addresses, non-DC businesses, tenant cases and multiple
respondents.

**Exit:** results report wrong merges and missed merges separately, with a
per-record decision diff. The sample also measures the review share and each
coverage status. Synthetic Tier A remains a regression gate; it does not stand
in for the production-shaped sample.

### Phase 3 — scheduled batch integration

A dedicated, least-privilege Salesforce integration identity extracts changed
respondents and writes suggestion records in batches. Salesforce Bulk API 2.0
is suited to larger asynchronous loads; REST upsert by an external ID is suited
to smaller idempotent writes. The final choice should follow measured daily
volume and OAG's platform standards.

**Exit:** sandbox runs are restartable, duplicate runs do not duplicate
suggestions, write failures reconcile to source records, and monitoring names
an accountable operator.

### Phase 4 — staff review inside Salesforce

A Lightning component, Flow screen or existing case-review surface presents
the suggestion, filed values, reason, alternates and residential leads. Staff
can accept, choose another candidate or dismiss the suggestion without leaving
the case workflow.

**Exit:** OAG staff can complete the full correction workflow with an audit
trail, and role-based permissions prevent the matcher from changing unrelated
case fields.

### Phase 5 — optional public-form assistance

Only after post-submit quality and governance are measured should OAG consider
showing a non-blocking suggestion in the public form. Any future control must
retain the user's text and offer “none of these.” It should never prevent a
complaint from being filed.

**Exit:** separate accessibility, language, abandonment and false-suggestion
testing supports the change. This phase is deferred; it is not needed for the
core integration.

## 6. Features and workstreams exposed by this scope

| Workstream | Value | Sequence |
|---|---|---|
| Salesforce field-mapping packet | Replaces guessed labels with object and field API names. | First; depends on OAG IT. |
| Structured respondent adapter | Prevents home/business address confusion and retains address components. | Can be briefed now; build after mapping. |
| DC-location coverage gate | Prevents an explicit non-DC respondent from being forced into a DC registry. | Can be briefed and tested now. |
| Multiple-respondent identity | Makes writeback safe when one complaint names several parties. | Confirm in discovery; current reviewer already tolerates repeated complaint IDs. |
| Governed production sample | Measures real field completeness and error directions. | Before any automated writeback. |
| Reference operations | Assigns ownership, refresh cadence, provenance and rollback for storefront and residential snapshots. | Before scheduled runs. |
| Integration monitoring | Tracks extract, processing, writeback, stale-record and duplicate-run failures. | With Phase 3. |
| Reviewer feedback data | Captures accepted, changed and dismissed suggestions for later evaluation. | With Phase 4; labels change only through explicit adjudication. |
| Canonical entity reporting | Produces complaint counts by approved entity while preserving original entries. | After governed writeback exists. |
| Website-domain evidence | May help distinguish businesses if OAG has a trusted canonical-domain source. | Later experiment; exclude from initial scoring. |
| Public-form suggestions | May reduce future formatting drift. | Defer until post-submit workflow is proven. |

An Apex rewrite, automatic creation of thousands of Account records, automatic
selection of a residential responsible party, narrative or attachment analysis,
real-time streaming and Data Cloud are not justified by the evidence available
now. Each adds platform or governance cost before the basic review loop exists.

## 7. Measurement plan

The integration should extend the project's current evaluation discipline.
It should never compress the two error directions into one accuracy number.

| Measure | Question answered |
|---|---|
| Wrong-merge rate | How often did the system attach a respondent to the wrong entity? |
| Missed-merge rate | How often did it fail to join entries that belong together? |
| Coverage by status | How many rows were in-scope DC, outside the reference, residential leads or insufficient? |
| Human-review share | How many suggestions required a person, by confidence and source shape? |
| Reviewer overturn rate | How often did staff change or dismiss each kind of suggestion? |
| Writeback reconciliation | Did every attempted write succeed once, fail visibly or get rejected as stale? |
| Time per reviewed row | What staff time did the workflow actually require? Measure it before claiming savings. |

Metrics should be stratified by blank address, non-DC answer, storefront versus
residential route, multiple respondent and source channel. A total can hide the
very populations this integration is meant to govern.

## 8. Platform fit, based on Salesforce's documented interfaces

Salesforce supports the proposed sequence without moving the matching logic
into Apex. Bulk API 2.0 supports asynchronous query and ingest jobs. REST
resources support create, update and upsert, including an external-ID pattern.
Salesforce documents dedicated integration users and OAuth client credentials
for server-to-server access. For new work, Salesforce recommends External
Client Apps; its Spring '26 guidance restricts creation of legacy connected
apps. A Lightning Web Component can call a private matching service through
Apex, with endpoint and authentication details held in a Named Credential, if
OAG later chooses an interactive staff panel.

These interfaces show that integration is technically plausible. They do not
answer which interface OAG permits, which objects the office uses, or whether
the current case package exposes supported extension points.

Official references:

- [Bulk API 2.0 ingest](https://developer.salesforce.com/docs/platform/api-asynch/guide/bulk-api-2-0-ingest.html)
- [REST upsert by external ID](https://developer.salesforce.com/docs/platform/api-rest/guide/dome-upsert.html)
- [OAuth and External Client Apps](https://developer.salesforce.com/docs/platform/api-rest/guide/intro-oauth-and-connected-apps.html)
- [Integration user and client-credentials flow](https://developer.salesforce.com/blogs/2024/02/invoke-rest-apis-with-the-salesforce-integration-user-and-oauth-client-credentials)
- [Named Credentials](https://developer.salesforce.com/docs/platform/named-credentials/guide/get-started.html)
- [Lightning Web Components calling APIs through Apex](https://developer.salesforce.com/docs/platform/lwc/guide/data-api-calls-apex.html)
- [sObject describe](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-sobject-describe.html)

## 9. Current boundary

This pre-roadmap does not authorize access to live complaint data, creation of
Salesforce objects, an API connection or a writeback. It makes the next meeting
productive: OAG IT can correct the assumed record shape, choose the supported
integration path and identify the staff approval surface. Those answers can
then promote bounded phases into `ROADMAP.md` and implementation briefs.

