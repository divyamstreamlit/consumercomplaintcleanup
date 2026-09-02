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
