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
does not justify a web framework, a server, and authentication. The work is to
move domain logic out of `app.py` into services the UI calls, so the UI can be
replaced later without touching matching. *Reopen when* more than one reviewer
needs concurrent access, or IT requires hosted deployment.

**D3. SQLite is the pilot's decision and evidence store.** It ships with
Python, is a single file IT can back up, and gives transactions and revision
history that per-batch JSON files cannot. It sits behind a small repository
interface. *Reopen when* D2 reopens; the interface then moves to PostgreSQL or
whatever IT hosts.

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

**D7. Housing stays property-first and separate from the storefront
registry.** The root is the MAR address ID, then the SSL parcel, then a safe
address key. Owners, managers, licensees, and agents are dated relationships
to a property, never merged by shared address, agent, or similar name. This
was already true; it is recorded here so it survives the documentation reset.

**D8. Expired licences stay in their own index.** EVAL row 96 measured that
merging them into the active index costs 11 regressions and doubles query
time. They should nonetheless surface automatically: when the active search
returns REVIEW or NO_MATCH, the expired lane's leads should appear without the
reviewer asking, still capped at MEDIUM. *Not yet built.*

**D9. Unreviewed rows never export as decided.** Only a HIGH-confidence
automatic match fills `final_*` without a human. A MEDIUM row that nobody
reviewed exports as `pending` with blank finals; the proposal stays visible in
the pipeline's own columns. Implemented 2026-09-24 in `src/review.py`.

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
  mapping loader disables the whole table when any ID is missing. Dropping the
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

1. **Case-blind dedup key, shipped with its mapping cleanup.** The builder's
   address key keeps case, so `1919 11th ST NW` and `1919 11TH STREET NW`
   stay two businesses; that split causes the three Iconic Plumbing failures
   on live data. Upper-casing the key drops 47 more BBL rows as DSLBD
   duplicates. Of those, 21 are source rows in the approved mapping, whose
   reviewers had merged by hand what the key missed, and 6 appear in Tier B
   labels. The fix must therefore retire those mapping rows and re-point
   those labels in the same change; alone, it scores 192 of 200 because the
   mapping loader fails closed.
2. **Reviewer state in SQLite (D3, D9).** Key decisions on input fingerprint,
   complaint ID, and snapshot ID, so a repeated filename or a changed snapshot
   cannot silently reuse old decisions. A corrupt store must fail loudly, not
   come back empty.
3. **Automatic expired-lane leads (D8).**
4. **Housing connectors** for BBL housing and OTR owners, reusing the snapshot
   lifecycle; move `source_record_id` to `CUSTOMERNUMBER`.
5. **JSON intake and result contract**, then a Salesforce sandbox client (D4).
6. **Split `app.py`** into services and pages (D2), then the reviewer-facing
   redesign, validated with the paralegal.

## Open: owner decisions

1. *Resolved 2026-09-24:* the owner authorised the ID crosswalk, and D6
   shipped with it.
2. *Resolved 2026-09-24 by D6:* the four approved-mapping rows no longer
   vanish, because their licence numbers survive the relisting.
3. **Salesforce object and field names** from the office's admin; see the
   admin questions in the Salesforce walkthrough.
4. **Can a complaint with no house number earn HIGH?** The labels disagree.
   `C304` (Maketto, `H St NE`) expects MEDIUM, and its notes call that "the
   honest cap". Five `partial_address` rows in `eval_dirty_cases_1` expect
   HIGH on the same evidence. One of them names `14th St NW`, which carries
   454 registry rows to H Street NE's 241 (street-line count). `C304` passed only while DC listed the business as
   "MAKETTO, LLC.", which kept the name score below exact. A cap would make
   `C304` pass and fail the other five; no cap leaves Tier A at 199 of 200.
   The recommendation is the cap, because HIGH exports without review, but
   it changes five labels and so is the owner's call.
