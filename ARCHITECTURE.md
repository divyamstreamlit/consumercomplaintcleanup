# Architecture and standing decisions

Last revised 2026-09-24. This file says what the product is, which decisions
are settled, and what comes next. `EVAL.md` remains the record of what was
measured. The evidence behind most of this file is the 2026-09-21 audit,
`docs/PRODUCT_ARCHITECTURE_AUDIT_2026-09-21.md`; where this file and the audit
disagree, this file is newer.

## What the product is now

The tool began as a batch script for cleaning historical complaints, with a
reviewer app attached as a demo. It is now an intake product. Complaints
arrive continuously, and the intake paralegal reviews each batch before
classifying complaints by industry and practice area. For every complaint, the
tool proposes a business or a housing property, shows its evidence, and
records the paralegal's decision.

Two consequences follow from that shift. Accuracy outranks speed, because a
batch can take minutes if its proposals are right. The reviewer app is part
of the product, so its safety and clarity carry the same weight as the
matcher's.

## Settled decisions

Each decision names what would reopen it. A decision without a reopening
condition is not settled; it is merely unexamined.

**D1. Row-level processing is the intake path.** Intake arrives in small
batches, and clustering exists to reconcile a large historical backlog. The
app already runs row-level; the CLI's clustered default is kept for backfill
only. *Reopen if* a governed Tier B run shows clustering improves intake-sized
batches without harmful propagation (TASK 10's "do not wire" stands until then).

**D2. Streamlit remains the UI for the pilot.** One paralegal on one machine
does not justify a web framework, a server, and authentication. Domain logic
lives in `src/`, and the UI calls it, so the UI can be replaced later without
touching matching. `app.py` is the entry point and holds the three-mode
navigation; the screens and their render helpers live in the `ui/` package.
Housing routing is `src/residential_evidence.py`, which the app and the LLM
shadow script share. *Reopen when* more than one reviewer
needs concurrent access, or IT requires hosted deployment.

**D3. SQLite is the pilot's decision and evidence store.** It ships with
Python, is a single file IT can back up, and gives transactions and revision
history that per-batch JSON files cannot. It sits behind a small repository
interface. *Reopen when* D2 reopens; the interface then moves to PostgreSQL or
whatever IT hosts.

The store is `src/store.py`, at `output/oag.sqlite` or `OAG_STORE_PATH`. Its
callers use `src/service.py`: `intake`, `match`, `decide` and `export`. A
batch is keyed on its input fingerprint and the registry snapshot, and its
match result is stored, so an export after a restart reads what the tool
proposed rather than re-running. Decisions are keyed on the dataset and the
complaint, so they survive a pipeline re-run, and every write lands in an
audit log. A reviewer's verdict on an AI suggestion (Helpful or Wrong) is kept
apart in `ai_feedback`, one current verdict per reviewer per complaint, and
never changes a decision or an export. A store that cannot be trusted raises `StoreCorruptError` rather
than opening empty. On first open the store imports the JSON decisions in
`output/review_decisions/`; `scripts/import_review_state.py` reports the
counts.

**D4. Salesforce receives compact fields and an evidence reference.** A
complaint record gets the resolution status, the resolved entity or property
ID, and an evidence ID. Alternatives, source snapshots, and reviewer history
stay in the evidence store. A "living CSV" is an export format, never the
system of record, because CSVs have no transactions, revisions, or row
permissions. Writes use upsert by external ID so retries cannot duplicate.

**D5. Registries are refreshed from the publisher's API into immutable
snapshots, and matching never calls an API.** Every batch binds to one adopted
snapshot, so its results are reproducible and an API outage costs freshness,
not availability. Implemented for the business registry in
`src/registry_snapshot.py`.

**D6. A business licence is keyed on `CUSTOMERNUMBER`.** MEASURED 2026-09-24:
every July licence number survives into September, while `GLOBALID` and
`OBJECTID` are regenerated on each publication and share nothing between
exports. The old `entity_id` hashed name and address, so it changed
whenever DC reformatted either; "The first live refresh" below shows what
that cost. **Implemented 2026-09-24** under an owner decision. A BBL row's ID
is now `BL` plus the lowest licence number in its dedup group, and that same
licence supplies the row's displayed name and activity, so a reordered export
cannot change either. Every label file was re-keyed through a one-to-one
crosswalk by `scripts/rekey_to_licence_ids.py`; no label changed its meaning.
On today's live feed, Tier A rises from 182 to 195 of 200, and all 50
approved-mapping rows resolve.

**D7. Housing stays property-first, beside the storefront registry and never
merged into it.** The root is the MAR address ID, then the SSL parcel, then a
safe address key. Owners, managers, licensees, and agents are dated
relationships to a property, never merged by shared address, agent, or
similar name. The owner ruled on 2026-10-07: "housing and storefronts can be
shown side by side but not merged." Unified search (`src/unified_search.py`)
lists both lanes in one candidate list and links a storefront and a property
that share a MAR ID or SSL; a housing candidate never sets `entity_id`.

For a tenant complaint the identified thing is the property: its MAR ID,
else its SSL, else the safe address key. The owner ruled on 2026-10-27 to
"keep D7's model and let them meet halfway". A routed row therefore carries
the property key as its result. It may also carry a named party at MEDIUM,
never HIGH, but only when the entered name distinctively matches a
corporate party on file at that property. A generic phrase ("my landlord")
or a natural person never earns the party. A routed row whose property
resolved but whose name names no party is REVIEW, not NO_MATCH, because the
property is there to confirm (owner, 2026-10-29: "Make them REVIEW"). Housing licences stay out of the
storefront registry; `scripts/diagnose_housing_pool.py` shows the matcher
would tolerate them, but D7 does not need them there.

Office nicknames follow three rulings from the same day. A nickname match
never earns HIGH. A nickname that reaches a housing property or party raises
an unresolved row to MEDIUM, with the party as the suggestion. The intake
paralegal maintains the office name list (`data/reference/office_names.csv`).

**D8. Expired licences stay in their own index.** EVAL row 96 measured that
merging them into the active index costs 11 regressions and doubles query
time. On a REVIEW or NO_MATCH storefront row, both batch review and single
lookup offer a "Search expired licences" button. The reviewer chooses to widen
the search, as with the AI suggestion (D11), so a closed business never
appears beside the active candidates unasked. A result is a lead to read,
capped at MEDIUM, and never an option the reviewer can record. *Reopen if*
reviewers press the button on most held rows, which would make the click a
cost rather than a choice.

**D9. Unreviewed rows never export as decided.** Only a HIGH-confidence
automatic match fills `final_*` without a human. A MEDIUM row that nobody
reviewed exports as `pending` with blank finals; the proposal stays visible in
the pipeline's own columns. Implemented 2026-09-24 in `src/review.py`.

**D10. A complaint without a house number never earns HIGH.** The owner
ruled on 2026-09-24: "A complaint with no house number can never be rated
HIGH." Under D9, HIGH exports without review, and only a house number
confirms which premises the consumer meant. A blank address counts as having
no house number. `has_house_number` in `src/clean_addresses.py` decides, and
`src/pipeline.py` caps such rows at MEDIUM in both the row-level and the
clustered paths. EVAL row 100 records the cap and the six labels it moved.

**D11. An AI model suggests a candidate; it never decides.** On any row
that is not HIGH, the reviewer may press "Ask AI for a suggestion". A free
OpenRouter model then picks from the shortlist the reviewer already sees, or
answers "none". Nothing leaves the machine until the reviewer asks. The
request carries the entered name and address, the reason the row was held,
and the candidates, and it withholds every housing party that looks like a
natural person. The answer selects no candidate and records no decision, so
D9 holds unchanged. A reviewer's verdict on the answer goes to `ai_feedback`.
`src/llm_review.py` holds the request and the display rules, and
`docs/llm_shadow/FINDINGS.md` holds the measurements that justified moving
it out of shadow, including why the model was chosen. *Reopen if* reviewer
feedback shows the model wrong often enough to mislead, if the office forbids
sending complaint-derived fields to an outside model, or if anyone proposes
an automatic use such as pre-selecting the AI's pick.

## Confidence policy

**Status: draft for owner approval.** Only C1 is signed (D10). The code is
`src/confidence_policy.py`, and `tests/test_confidence_policy.py` holds the
pipeline to it.

Every complaint leaves the pipeline with one of four tiers. The policy governs
those tiers in two layers. Ceilings, the first layer, are the rules the owner
signs. The rule table, the second layer, describes how the code reaches each
tier. One invariant joins the layers: no output and no label may sit above its
ceiling. A violation fails the test suite on every run and on every registry
refresh, so a contradiction like C304's surfaces at once.

### Layer A: ceilings

A ceiling is judged from the complaint's own address text and never from the
registry, so a refresh cannot move it. A row's ceiling is the lowest one that
applies.

| ID | Rule | Highest tier | Status |
|---|---|---|---|
| C1 | No house number, or a blank address, never earns HIGH. | MEDIUM | signed (D10) |
| C2 | An intersection or cross-street address never earns HIGH. | MEDIUM | signed 2026-09-24 |
| C3 | An address that names no street never resolves to a business. | REVIEW | signed 2026-09-24 |
| C4 | An address outside DC never resolves to a business. | REVIEW | signed 2026-09-24 |

C1 and C2 are enforced by `apply_ceilings`, which the row and clustered paths
both call. A corrected address is the registry's canonical one, and it keeps
a unit the complainant entered whenever the registry names none. The unit is
optional: an entry without one, or with one the parser cannot read, gets the
plain registry address. C3 and C4 must also withdraw the entity, so the `no_street` and
`out_of_district` stages of `src/decision.py` enforce them, and the invariant
test guards them.

### Layer B: rule table

`RULES` in `src/confidence_policy.py` lists every reason code the pipeline
writes to `resolution_notes`, with the tiers each may produce and the
function that sets it. The pipeline runs in two phases. Resolution produces
a proposal: an entity, a first tier and a provenance note. `decide` in
`src/decision.py` then passes the proposal through `STAGES`, an ordered chain
of pure functions. Each stage sees what earlier stages did, so order is
policy, and `STAGES` is the one place it lives. A strict first-match table
was considered and refused, not measured: later rules deliberately read
earlier outcomes (the junk floor clears a quadrant veto's suggestion, for
one), so independent rows would change outputs by design.

The tests require every (reason code, tier) pair on six label sets to appear
in the table, every MEDIUM rule to have reviewer text in
`review.NOTE_EXPLANATIONS`, and the order of `STAGES` to follow the table.

### Measured on this branch

- Tier A is 200/200 with no row moved, and Tier B is unchanged.
- Disabling `apply_ceilings` produces 18 ceiling violations on Tier A,
  including C304, so the invariant catches the failure it exists for.
- No Tier A label sits above its ceiling.
- The invariant shares its detectors with the pipeline, so a detector gap
  passes it silently. `tests/test_confidence_ceilings_adversarial.py` guards
  against that with addresses from no label set, whose expectations come from
  this policy. Its first run found two breaches, both now fixed: a unit
  number read as a house number let `Apt 3316, 14th St NW` export as HIGH
  against D10, and an out-of-district address kept a name-resolved row at
  MEDIUM.
- A MEDIUM row whose address lacks a house number, or gives an intersection,
  now carries that ceiling's code even when resolution set MEDIUM before the
  ceiling ran. `@` and `/` count as intersection connectors, so those rows get
  `intersection_address` rather than `no_house_number`. On the 12,509-row
  corpus this changed 500 rows, all in `resolution_notes`. The MEDIUM rows
  still without a code have a full house number and fall under R1: the name
  match is not strong enough for HIGH (INFERRED from the route).
- A corrected address keeps the unit the complainant entered. Before this,
  31 HIGH rows lost it (`C129` "#201", `S1007` "Suite 400"). On the corpus
  283 rows changed, all in `suggested_address`.
- A chain name without a street resolves to no entity at REVIEW
  (`chain_without_location`), as the step 1 goal requires. The
  `chain_location` stage finds a chain by brand words, not the exact
  registered name, so store numbers and legal words are ignored: "Giant Food"
  finds its branches at Park Rd NW, Brentwood Rd NE and Connecticut Ave NW.
  A ZIP that holds exactly one branch picks it at MEDIUM
  (`chain_branch_by_zip`).
- An address that gives only a city, state or ZIP is treated as blank (owner
  ruling 2026-09-24: an address without a ZIP or street is still matched if
  possible). A unique name on such an address matches at MEDIUM under C1
  instead of being held at REVIEW by C3.
- `scripts/policy_category_map.py` prints the rule each Tier A category
  reaches. Of the 75 categories, 10 reach more than one rule, because a
  category describes how the input is dirty rather than which rule should
  fire. The step 1 acceptance test, "every category maps to exactly one row",
  therefore cannot hold for the existing column.

### Open for the owner

1. Decide whether the label files gain a `policy_rule` column, which would make
   the one-category-one-rule check possible. This is a label change.
2. Decide whether to rename the tiers by next action (AUTO, CONFIRM, RESEARCH,
   NONE). The rename touches the Salesforce status field (D4) and every label
   file.
3. Decide whether a ZIP that contradicts a single-location business should
   stop the match. "Pupatella, DC 20010" still matches its one registry
   location in 20003 at MEDIUM.

## Registry sources

Verified live on 2026-09-24.

| Data | Source | Access | Stable key |
|---|---|---|---|
| Business licences, all statuses | DLCP Basic Business License, `maps2.dcgis.dc.gov/dcgis/rest/services/FEEDS/DCRA/FeatureServer/0` | Public ArcGIS REST; 278,979 records; 2,000 per page; refreshed daily | `CUSTOMERNUMBER` |
| Housing licences | Same layer, housing `BUSINESSACTIVITY` rows | Same | `CUSTOMERNUMBER`; property by `MAR_ID`/`SSL` |
| Property owner of record | OTR Integrated Tax System Public Extract | Public ArcGIS REST; service name is date-stamped (`ITSPE_08172026`), so resolve it through the opendata.dc.gov catalog, not a fixed URL | `SSL` |
| Address identity | MAR Address Points, `DCGIS_DATA/Location_WebMercator/FeatureServer/0` | Public ArcGIS REST | MAR address ID |
| Rental registration (owner, manager, agent) | DHCD Rent Registry, rentregistry.dc.gov data exports | Portal download only; no API found | registration row |
| Certified Business Enterprises | DSLBD CBE list | Portal download | none stable (current `D#####` rows hash name+address) |

The storefront builder reads exactly the file the API connector writes.
Building from the imported September export reproduced the shipped
`dc_businesses.csv` byte for byte.

The residential builder currently records `GLOBALID` as each relationship's
`source_record_id` (`scripts/build_residential_reference.py:189`). Because
`GLOBALID` is regenerated on every publication, a reviewer decision citing it
goes stale on refresh. It should use `CUSTOMERNUMBER`.

## Snapshot lifecycle

```
publisher API ─fetch─▶ candidate snapshot ─validate─▶ diff vs CURRENT
                         raw.csv.gz + manifest.json
                                     │
                         adopt (explicit, by a named person)
                                     ▼
                     CURRENT pointer + adoptions.jsonl ◀─ rollback
                                     │
             build_reference_from_bbl.py --input <raw.csv.gz>
                                     │
                             Tier A gate, then ship
```

Snapshots live under `data/raw/snapshots/<source>/<id>/` and are never
rewritten. A fetch blocks on schema drift, a short count, duplicate object
IDs, or a publication that changed mid-fetch. A failed fetch writes nothing
and leaves CURRENT alone. Commands:

```
PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py fetch bbl
PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py status bbl
PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py adopt bbl <id> --actor <name>
PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py rollback bbl --actor <name>
```

## The first live refresh, 2026-09-24

The September 16 export was imported as the baseline and adopted. A live
fetch then took 143 requests and 92 seconds. Keyed on licence number, it found
325 new licences, 44 newly inactive, 114 reactivated, and none removed. The
registry built from it has 19,088 rows, 35 more than shipped.

That registry scores **182/200** on Tier A, and it was **not adopted**. The 18
failures were measured, not assumed:

- **Six rows** fail because four approved-mapping IDs vanished, and the
  mapping loader skips each entry whose ID is missing. Dropping the
  four entries restores all six. The same six failed the same way on
  September 16.
- **Eight rows** expect `MAKETTO, LLC.` at 1351 H ST NE and now get
  `Maketto` at the same address. DC changed the licence's listed name and
  activity overnight, so the name+address hash produced a new ID. The tool's
  answer did not change; only the ID did.
- **Three rows** expect the DSLBD row for Iconic Plumbing and now fall to
  REVIEW. A new BBL licence for the same company writes the address as
  `1919 11th ST NW` where DSLBD writes `1919 11TH STREET NW`, so the
  near-duplicate check misses it and one business becomes two tied rows.
- **One row**, `C030`, moved from REVIEW to MEDIUM. Not yet diagnosed.

Seventeen of eighteen failures therefore trace to identity, not matching. Every
daily refresh will reproduce this churn until D6 is implemented, which makes D6
the next piece of work.

## Next, in order

The work order now lives in `docs/09_24_26CompleteAssessment.md` §8, which
supersedes this section. That document names the eight steps, their goals,
current code state, deliverables, acceptance tests, and model recommendations.
This file preserves the settled decisions (D1–D11); read the assessment for
what is being built and in what sequence.

## Open: owner decisions

1. **Salesforce object and field names** from the office's admin (step 8).
