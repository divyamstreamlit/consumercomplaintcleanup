# Residential relationship reference provenance

`dc_residential_relationships.csv.gz` is a deliberately separate, compressed
and regenerable local reference for
residential complaints. It is built by
`scripts/build_residential_reference.py` from DC DLCP's Basic Business License
(BBL) export, using only active `Business License` rows with subtype
`Housing: Residential` or `Housing: Transient`.

Each row is one **housing-licensee relationship**. It identifies the licensed
party at a premise; it does not declare that party to be the property owner,
manager, or a member of a corporate family. The `property_id` uses MAR_ID when
available, then SSL, then a stable address hash. `party_id` uses a uniquely
matched DC corporate file number only for an exact normalized legal-name match;
otherwise it is a source-scoped hash of the BBL party name and mailing/billing
address. Shared addresses, registered agents, and fuzzy name similarity never
create a control group. `control_group_id` is therefore blank in this source.

BBL's `BUSINESSOWNER*` fields are license/contact fields, **not OTR property
ownership evidence**. The builder uses them only as a conservative fallback
for a licensee display name and alias, and never relabels them as an owner.
Similarly, `BILLINGENTITY` and `BILLINGADDRESS` are retained as BBL party
contact information, not proof of ownership or control.

The source captures BBL validity dates and the source refresh timestamp. It
does not establish who was responsible at a different date, nor does it settle
the relationship among a property LLC, a management company, a beneficial
owner, and a registered agent. Future DHCD Rent Registry, OTR property-tax,
Recorder of Deeds, corporate/trade-name, and beneficial-owner records are
additive evidence: they should add dated, role-specific relationships rather
than overwrite or collapse these BBL rows.

The storefront registry `dc_businesses.csv` intentionally excludes these
housing rows. Do not append this extract to it; the residential lane must route
by property and relationship role before any name scoring.

Rows with no published party name are reported by the builder and omitted from
the relationship file: a license at a property is not enough to mint a
selectable anonymous responsible party. The generated file is gitignored
because it contains refreshable public-source contact fields and should be
rebuilt from the office's approved source snapshots.

## DHCD Rent Registry adapter

`dc_rentregistry_relationships.csv.gz` is a second, independently generated
relationship file, built from a public DHCD Rent Registry export:
`registrations_2026-09-01T18-00-00-473Z.csv` (19,936 rows, 15,035,564 bytes),
downloaded from the public portal https://rentregistry.dc.gov/data-exports/
("registrations" export). This is **not** an office-sanctioned or
authenticated snapshot -- it is a self-service download from a public portal,
carrying whatever the portal happened to have live at download time, and it
ships no accompanying data dictionary.

It emits three roles: `property_owner`, `property_manager`, and
`registered_agent` -- `property_manager` and `registered_agent` only when the
export's own PMC/Agent entity-name field is non-empty for that row. The
portal's separate "Populate Owner in Property Manager/Agent" flag is not used
to infer a role: it is set on 7,382 rows, and of those, `PMC Entity Name` is
blank on 5,503 -- the flag mostly means "copy the owner's own name into the
manager field" for an individual owner, not "a manager exists," so a role is
emitted only when the entity-name field itself is actually populated. As with
the BBL source above, `control_group_id` stays blank here too: a shared
agent, manager, or mailing address never implies a corporate family.

This file is **additive** evidence, joined on the same shared `mar:<MAR ID>`
property key the BBL file uses (falling back to a stable address hash for the
small share of rows with no MAR ID). It does not overwrite or collapse the
BBL rows above -- both sources concatenate into the same relationship table,
and `ResidentialIndex`'s existing `(property_id, party_id, party_role)` dedup
is what reconciles any overlap between them, exactly as it already does
within a single source.

**Privacy note.** Roughly 95.4% of `property_owner` parties in this source are
natural persons -- individual DC landlords, not companies -- covering about
14,271 distinct normalized names tied to addresses. Unlike BBL (where a person
name is only a fallback *display* name, never labelled as ownership), the
Rent Registry filer is affirmatively declaring ownership, so this file
attaches real names to real addresses at meaningful scale. The generated file
is gitignored, must stay local, and must not be redistributed.

Registration `Status` is not used as a filter: the public export ships no
data dictionary, so any status-based filter would be a guess rather than a
documented rule. Staleness is instead handled the same way the schema already
handles it elsewhere -- the export's registration expiry date is carried in
`valid_to`, and `ResidentialIndex._active_on` drops an expired row whenever a
caller supplies `as_of`.

## September BBL contact schema (builder ready; adoption pending)

The 2026-09-16 export has 278,616 raw rows. The current builder selects active
`Business License` rows using the reviewed `BUSINESSACTIVITY` housing vocabulary
in `scripts/bbl_activity.py`: 37,007 rows before address parsing. The subtype
filter above describes the earlier source build, not the current builder.

September removes `BILLINGENTITY` and `BUSINESSOWNERADDRESS`, with no equivalent
replacement columns. The builder reports these unavailable sources in a warning
and in `unavailable_contact_fields` in its build summary. It omits the billing
entity name/alias source and the owner-address fallback. It retains `ENTITYNAME`,
`BUSINESSOWNER*NAME`, `ENTITYTRADENAME` and `BILLINGADDRESS` in their existing
precedence. Registered agents remain separate contact evidence.

`mailing_address` remains an output column; it is empty when no retained source
supplies an address. `relationships_without_mailing_address` counts such emitted
relationships. The missing-column report also appears when address parsing emits
no relationships, so zero output cannot conceal schema loss. July inputs retain
the two legacy fallbacks when those columns are present.

On July's current activity-selected housing slice, 23,508 rows had a billing
entity and 2,641 selected it ahead of the remaining name fallbacks. No row had a
nonblank owner address. These are historical exposure counts, not September
relationship losses. A changed selected name or mailing address can change a
source-scoped party ID; a removed billing alias can reduce name coverage.

This stage does not regenerate or adopt residential files. Both parsers now
support the September country suffix, and the storefront registry candidate was
separately adopted on 2026-09-16 (Tier A 200/200 over a 200-row frozen set; see
`SOURCE.md`). **That adoption covers the storefront registry only.** The
residential relationship files have not been rebuilt against the September
export. `dc_residential_relationships.csv.gz` is built over the 2026-07-22 BBL
snapshot and `dc_rentregistry_relationships.csv.gz` over the 2026-09-01 Rent
Registry export, so any claim that this project's data is now uniformly
September is wrong for this lane. Generated relationship files must stay local,
gitignored, and uncommitted; only aggregate diagnostics are recorded here.

## MAR locations and OTR owners of record

Both builders fill a relationship's missing MAR_ID from an adopted snapshot of
MAR Address Points (`data/raw/snapshots/mar/`). The fill is exact on house
number, street, type and quadrant; the unit is dropped, so a unit address lands
on its building. A source-published MAR_ID is never overwritten. MEASURED
2026-09-24 against MAR snapshot `20260925T003552Z` (144,426 points): rows keyed
on an address hash fall from 3,382 to 495 (BBL 2,903 → 385, Rent Registry 476 →
110). The remainder are addresses MAR does not hold at that number, glued
ranges such as `12011203 EUCLID ST NW`, and placeholder addresses such as `0 SE`.

`dc_otr_owner_relationships.csv.gz` is a third source, built by
`scripts/build_otr_owner_reference.py` from OTR's Integrated Tax System Public
Extract (`Property_and_Land_WebMercator/MapServer/53`) and its CONDORELATE table
(`/52`). Each housing tax lot yields one `owner` relationship, dated by its last
sale. A condo unit is its own lot; CONDORELATE hangs it on the building's MAR
point as a `unit_owner` that keeps the unit's own SSL, and a building lookup
lists unit owners beneath the building-level parties. Only OTR use codes 001–029
are kept, less 018 (condo parking); hotels, clubs and every commercial code are
left out so that a storefront address finds no landlord. The build on
2026-09-24 kept 173,956 of 221,592 lots: 120,023 owners and 53,933 unit owners.
11,802 lots map to no single MAR point and stay keyed on their SSL.

OTR's data dictionary (`/66`) describes SSL as square, suffix and lot. The
extract stores it as 12 characters, square (4) + suffix padded to 4 + lot (4),
as in `5729W   0801` and `5729    2083`. MAR and BBL use the same form, and every
SSL here is kept in it unchanged.
