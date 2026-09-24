"""Build a registered-agent / point-of-contact side table, keyed by entity_id.

Usage:
    .venv/bin/python scripts/build_contact_reference.py

Writes data/reference/dc_businesses_contacts.csv. A side table, not a change
to dc_businesses.csv itself. BBL rows join to the built registry on the
builder's own dedup key (normalised name + canonical address), so every licence
in a dedup group lands on that group's `BL<licence>` id. DSLBD rows still
recompute content_entity_id() (src/entity_ids.py) from each raw source row.

Why a side table and not a new column on dc_businesses.csv: the two BBL
builders (build_reference_from_bbl.py, build_reference_from_dslbd.py) already
have a merge/dedup/collision pipeline that keeps entity_id stable across
rebuilds. Feeding new columns through that pipeline means touching working,
tested logic to add fields nothing else in it needs. Joining on the same key
the builder deduplicates by reaches the same rows without touching that code.

Two sources, two different kinds of contact:
- BBL rows (entity_id prefix B): AGENTENTITY/AGENTFIRSTNAME/AGENTLASTNAME is
  the registered agent DC requires on file; BUSINESSOWNERFIRSTNAME/LASTNAME
  and BILLINGENTITY/BILLINGADDRESS are the licensee's own contact. No phone
  or email in this export.
- DSLBD rows (entity_id prefix D): CONTACTNAME/PHONE/EMAIL, a direct contact
  the certification itself collects.

A small number of BBL/DSLBD rows carry real people's names here
(BUSINESSOWNERFIRSTNAME/LASTNAME, AGENTFIRSTNAME/LASTNAME, CONTACTNAME) —
sole proprietors and small-business filers, not chains. Same category of
exposure the residential lane already warns about for property owners; carry
the same care displaying it.

Until 2026-09-24 BBL rows were keyed by recomputing the content hash, which
missed collision-suffixed ids. The dedup-key join has no such gap, because
each key is unique among the registry's BBL rows.
"""

import re
import sys

import pandas as pd

sys.path.insert(0, ".")

from scripts.build_reference_from_bbl import (
    _address_dedup_key,
    _name_dedup_key,
    parse_premise_address,
)
from scripts.build_reference_from_dslbd import parse_dslbd_address
from scripts.bbl_activity import active_business_lanes
from src.entity_ids import content_entity_id

BBL_PATH = "data/raw/DC_Basic_Business_Licenses.csv"
DSLBD_PATH = "data/raw/DC_Certified_Business_Enterprise_-_DSLBD.csv"
OUT_PATH = "data/reference/dc_businesses_contacts.csv"
REFERENCE_PATH = "data/reference/dc_businesses.csv"

_PLACEHOLDER = {"", "*", "-", "N/A", "NA", "NONE", "NULL", "NAN"}


def _clean(value) -> str:
    text = "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value).strip()
    return "" if text.upper() in _PLACEHOLDER else text


def _person_name(first, last) -> str:
    parts = [p for p in (_clean(first), _clean(last)) if p]
    return " ".join(parts)


def _dedup_keys(names, addresses) -> list[str]:
    return [f"{_name_dedup_key(n)}|{_address_dedup_key(a)}" for n, a in zip(names, addresses)]


def load_bbl_contacts(path: str, reference: pd.DataFrame) -> pd.DataFrame:
    bbl_ref = reference[reference["entity_id"].str.startswith("B")]
    keys = _dedup_keys(bbl_ref["registered_name"], bbl_ref["address_line1"])
    if len(set(keys)) != len(keys):
        raise SystemExit("registry BBL rows share a dedup key; the contact join would be ambiguous")
    id_by_key = dict(zip(keys, bbl_ref["entity_id"]))
    # _address_dedup_key keeps case, so a licence can read "2311 Ainger PL SE"
    # in the raw file while its group's registry row reads "2311 AINGER PL SE".
    # The case-folded key is a fallback only where it names one registry row:
    # the registry itself holds pairs that differ only in case.
    folded = pd.Series(list(bbl_ref["entity_id"]), index=[k.upper() for k in keys])
    id_by_folded = folded[~folded.index.duplicated(keep=False)].to_dict()

    df = pd.read_csv(path, low_memory=False)
    filtered = df[active_business_lanes(df).eq("storefront")].copy()
    filtered["registered_name"] = filtered["ENTITYTRADENAME"].fillna(filtered["ENTITYNAME"])
    filtered = filtered[filtered["registered_name"].notna()]

    parsed = filtered["PREMISEADDRESS"].apply(parse_premise_address)
    filtered = filtered[parsed.notna()].copy()
    parsed = parsed[parsed.notna()]
    filtered["address_line1"] = [p[0] for p in parsed]

    filtered["entity_id"] = [
        id_by_key.get(key) or id_by_folded.get(key.upper(), "")
        for key in _dedup_keys(filtered["registered_name"], filtered["address_line1"])
    ]
    filtered["registered_agent"] = [
        _clean(agent_entity) or _person_name(first, last)
        for agent_entity, first, last in zip(
            filtered["AGENTENTITY"], filtered["AGENTFIRSTNAME"], filtered["AGENTLASTNAME"]
        )
    ]
    filtered["business_owner"] = [
        _person_name(first, last)
        for first, last in zip(filtered["BUSINESSOWNERFIRSTNAME"], filtered["BUSINESSOWNERLASTNAME"])
    ]
    filtered["billing_entity"] = filtered["BILLINGENTITY"].apply(_clean)
    filtered["billing_address"] = filtered["BILLINGADDRESS"].apply(_clean)
    filtered["contact_name"] = ""
    filtered["contact_phone"] = ""
    filtered["contact_email"] = ""
    filtered["source"] = "BBL"

    out_cols = [
        "entity_id", "source", "registered_agent", "business_owner",
        "billing_entity", "billing_address", "contact_name", "contact_phone", "contact_email",
    ]
    out = filtered[out_cols].copy()
    # A store often has several license/renewal rows at the same key; keep the
    # one row with the most non-blank contact fields so a renewal that dropped
    # a field (e.g. re-filed without BILLINGENTITY) doesn't blank out a row
    # that already had it.
    out["_filled"] = out[out_cols[2:]].apply(lambda r: sum(bool(v) for v in r), axis=1)
    out = out.sort_values("_filled", ascending=False).drop_duplicates("entity_id").drop(columns="_filled")
    return out


def load_dslbd_contacts(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, low_memory=False)
    df = df[df["BUSINESSNAME"].notna() & df["ADDRESS"].notna()].copy()

    parsed = df["ADDRESS"].apply(parse_dslbd_address)
    df = df[parsed.notna()].copy()
    parsed = parsed[parsed.notna()]
    df["address_line1"] = [p[0] for p in parsed]
    df["registered_name"] = df["BUSINESSNAME"].str.strip()

    df["entity_id"] = [
        content_entity_id("D", name, addr)
        for name, addr in zip(df["registered_name"], df["address_line1"])
    ]
    df["registered_agent"] = ""
    df["business_owner"] = df["PRINCIPALOWNER"].apply(_clean)
    df["billing_entity"] = ""
    df["billing_address"] = ""
    df["contact_name"] = df["CONTACTNAME"].apply(_clean)
    df["contact_phone"] = df["PHONE"].apply(_clean)
    df["contact_email"] = df["EMAIL"].apply(_clean)
    df["source"] = "DSLBD"

    out_cols = [
        "entity_id", "source", "registered_agent", "business_owner",
        "billing_entity", "billing_address", "contact_name", "contact_phone", "contact_email",
    ]
    out = df[out_cols].copy()
    out = out.drop_duplicates("entity_id")
    return out


def main():
    reference = pd.read_csv(REFERENCE_PATH, dtype=str)
    bbl = load_bbl_contacts(BBL_PATH, reference)
    dslbd = load_dslbd_contacts(DSLBD_PATH)
    combined = pd.concat([bbl, dslbd], ignore_index=True)

    matched = combined["entity_id"].isin(reference["entity_id"])

    print("Build summary:")
    print(f"  bbl_contact_rows: {len(bbl)}")
    print(f"  dslbd_contact_rows: {len(dslbd)}")
    print(f"  combined_rows: {len(combined)}")
    print(f"  matched_to_reference: {int(matched.sum())} of {len(reference)} reference rows")
    print(f"  unmatched_contact_rows: {int((~matched).sum())} (DSLBD rows with no registry entry, BBL rows outside the registry)")

    combined[matched].to_csv(OUT_PATH, index=False)
    print(f"\nWrote {int(matched.sum())} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()
