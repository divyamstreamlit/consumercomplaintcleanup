# Residential-1 — Property-first reviewer research card

**Date:** 2026-09-01  
**Status authority:** `EVAL.md` remains the project's status and measurement
authority. This note records the implemented scope and its evidence boundary;
it does not claim residential matching accuracy.

## Purpose

Residential complaints need a different record shape from storefront
complaints. A building may be associated with a property LLC, housing
licensee, management company, trade name, beneficial owner, and registered
agent — distinct parties with distinct legal and functional roles. The initial
feature supplies a reviewer with property-scoped government-record leads,
without pretending those leads answer who is ultimately responsible.

It deliberately does **not** rebuild `dc_businesses.csv` with rental licenses.
That mixed-registry experiment is ROADMAP item 3, dropped on 2026-08-15 after
it severely regressed the storefront fuzzy matcher. This separate lane reopens
residential research support without reversing that decision.

## Implemented scope

`scripts/build_residential_reference.py` builds the locally generated,
gitignored `data/reference/dc_residential_relationships.csv.gz` from active
DLCP Basic Business License (BBL) rows whose subtype is `Housing: Residential`
or `Housing: Transient`:

```
PYTHONPATH=. .venv/bin/python scripts/build_residential_reference.py \
    --input data/raw/DC_Basic_Business_Licenses.csv \
    --corporate data/raw/DC_Corporate_Registration_Registry.csv
```

The `--corporate` argument is optional. When supplied, it makes only a unique
exact normalized legal-name crosswalk to a corporate file number; it does not
fuzzy-link parties or establish common control.

The Streamlit reviewer routes a declared residential complaint (or the
existing conservative residential name fallback) only when the storefront
pipeline has not already resolved it. It then:

1. identifies a property by exact MAR ID, SSL, or a unit-insensitive,
   quadrant-preserving street key;
2. retrieves only relationships at that property;
3. scores an entered party name only within that property-scoped set; and
4. displays party, role, address, evidence tier, source record, validity, and
   entered-name score for an explicit reviewer selection.

The relationship index is built once per local source snapshot and reused for
lookups. There is no global fuzzy search over owners, licensees, or management
companies; a party name without a property locator returns no candidate.

Selecting a record remains a human decision. The lane neither fills a
storefront `entity_id` nor changes the storefront confidence decision. An
accepted selection exports the party identifier with its role, evidence source,
source record ID, and control-group ID. The reviewer is never given a default
selection.

## Evidence boundaries

The first generated source represents one BBL **housing-licensee** relationship
per usable license row. BBL's `BUSINESSOWNER*`, `BILLINGENTITY`, and billing
address fields are party/contact evidence; they are not OTR property ownership
or proof that the party manages the property. The current source therefore
does not claim to identify a property owner or manager.

The schema preserves `property_id`, MAR/SSL, party ID/name/aliases/role,
corporate file number when exactly linked, source/source-record ID,
valid-from/valid-to, retrieved-at, evidence tier, registered agent, mailing
address, and `control_group_id` (blank unless later reviewed evidence supplies one). Roles are preserved rather than
flattened into one canonical respondent. Shared address, shared registered
agent, and fuzzy name similarity never create a control group or shell-entity
merge. A later, reviewed control grouping may aid investigation, but it must
not erase the separate legal parties or their source-specific roles.

Rows without a published party name are counted by the builder then omitted:
a license at a property alone is not a selectable responsible party. This is a
research card, not a liability finding, and it does not establish historical
responsibility beyond the dated source fields supplied.

## Measured BBL source coverage and performance

The following are a one-time probe of the 2026-07-22 BBL snapshot, not a claim
about a later refresh:

| Measure | Result |
|---|---:|
| Active `Housing: Residential` / `Housing: Transient` BBL rows | 36,999 |
| Unparseable premise addresses | 138 |
| Rows with no published party name, omitted | 1,497 |
| Relationship rows written | 35,364 |
| Row-level unique exact corporate links | 4,991 |
| Compressed output size | 3.3 MB |

One local timing run on the current filtered source (35,364 CSV rows) measured
gzip read at **0.181 s**, `ResidentialIndex` construction at **2.191 s**,
23,827 indexed properties, and 34,155 deduplicated in-memory relationships.
It measured 1,000 repeated property-first lookups at **0.074 s**. These are
single-run measurements, not a general performance benchmark.

## Verification currently available

Current focused coverage consists of eight core residential-index tests and
five residential-builder tests, plus app/reviewer integration tests. A full
suite result is not claimed here.

A live Streamlit `AppTest` used a one-row upload:
`R-DEMO,Skyland Apartments,2330 Skyland Pl SE Apt 4`. The row remained a blank
storefront entity at `NO_MATCH`, was residential-routed with one candidate,
and entered the `lead` queue. The reviewer rendered one **Residential property
records** radio containing `SKYLAND PLACE, LLC`, with no initial selection and
no storefront `Name match`, `Address-aware suggestion`, or `Which business is
this?` radios. Selecting it rendered the distinct `Housing Licensee` role;
the test saw no exception. The candidate was
`dc-corp:L00007399605`, from BBL record
`{57311DC7-1729-36DF-E063-792F520A561A}`, with an entered-name score of 100.

This demonstrates the UI and routing boundary, not correctness of the party
for an adjudicated complaint.

## Next increments and evaluation needed

Add authoritative sources as additive, dated role-specific relationships:

- DHCD Rent Registry for housing-provider/property and management information;
- OTR property-tax records for owner and tax-mailing evidence;
- DLCP corporate, trade-name, and beneficial-owner records for legal identity,
  DBA, and reviewed common-control research; and
- Recorder of Deeds records for deed, transfer, lien, and other property-record
  confirmation.

Each new source needs an explicit join/coverage probe, source ID, retrieval
time, and role semantics. None should overwrite a BBL party relationship or
automatically collapse a property shell, manager, owner, beneficial owner, or
registered agent.

The essential missing evaluation is 50–100 attorney-adjudicated or
attorney-authored residential cases spanning building name, manager, property
LLC, individual landlord, former party, unlicensed property, and ambiguous
same-address cases. Measure correct party **and** correct role, temporal
validity at complaint date, property-link coverage, and false control-group
merges separately. Until that exists, keep this lane reviewer-facing and
lead-only.
