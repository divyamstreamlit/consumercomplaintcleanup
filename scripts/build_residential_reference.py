"""Build a separate, relationship-shaped reference for DC rental licenses.

This builder deliberately does not write into ``dc_businesses.csv``.  The
storefront resolver and the residential lane have different candidate shapes:
a rental complaint is about a property and one or more responsible parties,
not a consumer-facing store name.  Keeping the extract separate also avoids
repeating the candidate-ranking regression caused by adding rental licenses to
the storefront registry.

Usage:
    .venv/bin/python scripts/build_residential_reference.py \
        --input data/raw/DC_Basic_Business_Licenses.csv

The optional corporate export is only an exact-name crosswalk.  It is never a
fuzzy join, and a repeated normalized corporate name is intentionally left
unlinked for human review.
"""

import argparse
import hashlib
import json
import re
import sys
import warnings
from pathlib import Path

import pandas as pd

sys.path.insert(0, ".")

from src.clean_names import normalize_name
from src.mar_geocode import MarGeocoder, fill_property_ids
from src.mar_geocode import load_current as load_mar_geocoder
from scripts.bbl_activity import active_business_lanes


DEFAULT_OUTPUT = "data/reference/dc_residential_relationships.csv.gz"
SOURCE = "DC Basic Business License (BBL)"
OUTPUT_COLUMNS = [
    "property_id",
    "mar_id",
    "ssl",
    "premise_address",
    "city",
    "state",
    "zip",
    "party_id",
    "party_name",
    "party_role",
    "party_aliases",
    "control_group_id",
    "corporate_file_number",
    "source",
    "source_record_id",
    "valid_from",
    "valid_to",
    "retrieved_at",
    "evidence_tier",
    "entity_type",
    "registered_agent",
    "mailing_address",
]

# Trailing punctuation is tolerated; a second number is not.  MEASURED
# 2026-09-05 over the 36,999 active housing rows: the strict form
# `^(\d{5})(?:-\d{4})?$` dropped 15 rows on a zip it could not read, and 14
# of those are rows to keep -- a bare trailing hyphen (`20009-` x8, `20007-`
# x3, `20001-`, `20003-`, `20020-`).  They carry 13 properties that were
# absent from the built index entirely, 8 of them the Columbia Heights
# Village Apartments buildings at 1300-1311 Columbia Rd NW.  The 15th,
# `20152 349`, is malformed and still drops: `[\s.,-]*` admits punctuation
# and never a digit, so a 6-digit `200019` is refused rather than truncated
# to `20001` -- which is what the storefront builder's looser `^\d{5}` match
# used to do to that same string (**closed 2026-09-05, scoreboard row 57**:
# `scripts/build_reference_from_bbl.py:91` now compiles this same pattern).  See
# docs/tasks/TASK_PARSE1_premise_address_divergence.md.
_ZIP_RE = re.compile(r"^(\d{5})(?:-\d{4})?[\s.,-]*$")
_MISSING_VALUES = {"", "*", "-", "N/A", "NA", "NONE", "NULL", "NAN"}


def _text(value) -> str:
    """Return a stripped source value, with common source placeholders blank."""
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    return "" if text.upper() in _MISSING_VALUES else text


def _first_nonempty(*values) -> str:
    return next((text for value in values if (text := _text(value))), "")


def _full_name(row: pd.Series, prefix: str) -> str:
    """Build a display name from a BBL FIRST/MIDDLE/LAST field family."""
    return " ".join(
        part
        for part in (
            _text(row.get(f"{prefix}FIRSTNAME")),
            _text(row.get(f"{prefix}MIDDLENAME")),
            _text(row.get(f"{prefix}LASTNAME")),
        )
        if part
    )


def parse_premise_address(raw: str):
    """Parse BBL's structured comma address into street, city, state, zip.

    BBL may include commas in a unit/building portion.  Its final three comma
    components remain city, state, and zip, so preserve every preceding
    component as the premise line instead of trying to re-parse it as a single
    free-text address.
    """
    if not isinstance(raw, str):
        return None
    parts = [part.strip() for part in raw.split(",")]
    # September appends this country token after the existing ZIP component.
    if parts[-1].upper() == "USA":
        parts.pop()
    if len(parts) < 4:
        return None
    zip_match = _ZIP_RE.fullmatch(parts[-1])
    if not zip_match or parts[-2].upper() != "DC":
        return None
    street = ", ".join(part for part in parts[:-3] if _text(part))
    city = _text(parts[-3])
    if not street or not city:
        return None
    return street, city, "DC", zip_match.group(1)


def _stable_id(prefix: str, *parts: str) -> str:
    material = "\x1f".join(normalize_name(_text(part)) for part in parts)
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}:{digest}"


def _property_id(mar_id: str, ssl: str, premise_address: str) -> str:
    if mar_id:
        return f"mar:{mar_id}"
    if ssl:
        return f"ssl:{ssl}"
    return _stable_id("address", premise_address)


def _distinct_aliases(selected_name: str, *candidates: str) -> str:
    """Encode display aliases without treating spelling variants as parties."""
    selected_key = normalize_name(selected_name)
    aliases = []
    seen = {selected_key} if selected_key else set()
    for candidate in candidates:
        candidate = _text(candidate)
        key = normalize_name(candidate)
        if candidate and key and key not in seen:
            aliases.append(candidate)
            seen.add(key)
    return json.dumps(aliases, ensure_ascii=False)


def load_unique_corporate_matches(path: str | None) -> dict[str, tuple[str, str]]:
    """Return only unambiguous exact normalized corporate-name matches.

    An entity can have many filings.  This builder attaches a filing only when
    a normalized ``BUSINESS_NAME`` maps to exactly one nonblank ``FILE_NUMBER``.
    Ambiguity is preserved as an absent crosswalk rather than guessed away.
    """
    if path is None:
        return {}
    corporate = pd.read_csv(path, dtype=str, keep_default_na=False, low_memory=False)
    required = {"BUSINESS_NAME", "FILE_NUMBER"}
    missing = required - set(corporate.columns)
    if missing:
        raise ValueError(f"Corporate export missing required columns: {sorted(missing)}")

    by_name: dict[str, set[tuple[str, str]]] = {}
    for row in corporate.itertuples(index=False):
        name = _text(getattr(row, "BUSINESS_NAME"))
        file_number = _text(getattr(row, "FILE_NUMBER"))
        key = normalize_name(name)
        if key and file_number:
            by_name.setdefault(key, set()).add((file_number, name))
    return {key: next(iter(values)) for key, values in by_name.items() if len(values) == 1}


def _registered_agent(row: pd.Series) -> str:
    return _first_nonempty(row.get("AGENTENTITY"), _full_name(row, "AGENT"))


def _source_record_id(row: pd.Series, row_number: int, repeated_licences: frozenset = frozenset()) -> str:
    """The licence number, which survives republication; GLOBALID and OBJECTID
    are reminted every time DC GIS republishes the layer. A licence listed more
    than once is told apart by a digest of its premise and owner, the fields
    its listings differ in."""
    licence = _text(row.get("CUSTOMERNUMBER"))
    if licence:
        if licence in repeated_licences:
            return _stable_id(f"bbl:{licence}", row.get("PREMISEADDRESS"), _full_name(row, "BUSINESSOWNER"))
        return f"bbl:{licence}"
    return _first_nonempty(row.get("GLOBALID"), row.get("OBJECTID"), f"row-{row_number}")


def build_residential_reference(bbl_path: str, corporate_path: str | None = None,
                                geocoder: MarGeocoder | None = None) -> tuple[pd.DataFrame, dict]:
    """Build one BBL licensee relationship per active residential license."""
    bbl = pd.read_csv(bbl_path, dtype=str, keep_default_na=False, low_memory=False)
    required = {
        "LICENSESTATUS",
        "LICENSETYPE",
        "BUSINESSACTIVITY",
        "PREMISEADDRESS",
        "ENTITYNAME",
        "ENTITYTRADENAME",
    }
    missing = required - set(bbl.columns)
    if missing:
        raise ValueError(f"BBL export missing required columns: {sorted(missing)}")

    # These July contact sources have no equivalent in the September schema.
    # Preserve them when supplied, but report their loss even if no rows parse.
    unavailable_contact_fields = [
        field for field in ("BILLINGENTITY", "BUSINESSOWNERADDRESS")
        if field not in bbl.columns
    ]
    if unavailable_contact_fields:
        warnings.warn(
            "Unavailable BBL contact fields: " + ", ".join(unavailable_contact_fields)
            + "; their name/alias and mailing-address fallbacks are omitted. "
            "Remaining published sources are retained; no equivalents inferred.",
            UserWarning,
            stacklevel=2,
        )

    filtered = bbl[active_business_lanes(bbl).eq("housing")]
    corporate_matches = load_unique_corporate_matches(corporate_path)
    licences = filtered["CUSTOMERNUMBER"].map(_text) if "CUSTOMERNUMBER" in filtered else pd.Series(dtype=str)
    repeated_licences = frozenset(licences[licences.ne("") & licences.duplicated(keep=False)])
    records = []
    unparseable_addresses = 0
    missing_party_names = 0
    corporate_links = 0

    for row_number, (_, row) in enumerate(filtered.iterrows(), start=1):
        parsed_address = parse_premise_address(_text(row.get("PREMISEADDRESS")))
        if parsed_address is None:
            unparseable_addresses += 1
            continue
        premise_address, city, state, zip_code = parsed_address
        legal_name = _text(row.get("ENTITYNAME"))
        trade_name = _text(row.get("ENTITYTRADENAME"))
        billing_entity = _text(row.get("BILLINGENTITY"))
        owner_name = _full_name(row, "BUSINESSOWNER")
        party_name = _first_nonempty(legal_name, billing_entity, owner_name, trade_name)
        if not party_name:
            # A property/license with no published party is useful source
            # coverage information, but it is not a responsible-party
            # relationship a reviewer can select. Do not mint one shared
            # anonymous party identity for these rows.
            missing_party_names += 1
            continue
        mailing_address = _first_nonempty(row.get("BILLINGADDRESS"), row.get("BUSINESSOWNERADDRESS"))
        mar_id = _text(row.get("MAR_ID"))
        ssl = _text(row.get("SSL"))

        corporate_match = corporate_matches.get(normalize_name(legal_name)) if legal_name else None
        if corporate_match is not None:
            corporate_file_number, _corporate_name = corporate_match
            party_id = f"dc-corp:{corporate_file_number}"
            corporate_links += 1
        else:
            corporate_file_number = ""
            party_id = _stable_id("bbl-party", party_name, mailing_address)

        records.append(
            {
                "property_id": _property_id(mar_id, ssl, premise_address),
                "mar_id": mar_id,
                "ssl": ssl,
                "premise_address": premise_address,
                "city": city,
                "state": state,
                "zip": zip_code,
                "party_id": party_id,
                "party_name": party_name,
                "party_role": "housing_licensee",
                "party_aliases": _distinct_aliases(
                    party_name, trade_name, billing_entity, owner_name, legal_name
                ),
                # Cross-record control is not inferred from shared addresses,
                # registered agents, or similar names.  That requires reviewed
                # DHCD/OTR/beneficial-owner evidence in a later enrichment pass.
                "control_group_id": "",
                "corporate_file_number": corporate_file_number,
                "source": SOURCE,
                "source_record_id": _source_record_id(row, row_number, repeated_licences),
                "valid_from": _text(row.get("LICENSESTARTDATE")),
                "valid_to": _text(row.get("LICENSEENDDATE")),
                "retrieved_at": _text(row.get("DATAREFRESHEDON")),
                "evidence_tier": "strong",
                "entity_type": _text(row.get("ENTITYTYPE")),
                "registered_agent": _registered_agent(row),
                "mailing_address": mailing_address,
            }
        )

    result = pd.DataFrame(records, columns=OUTPUT_COLUMNS).fillna("")
    # Listings identical in licence, premise and owner are numbered in input
    # order; being identical, their numbering carries no meaning to lose.
    repeat = result.groupby("source_record_id").cumcount()
    if (repeat > 0).any():
        result.loc[repeat > 0, "source_record_id"] += ":" + (repeat[repeat > 0] + 1).astype(str)
    stats = {
        "unavailable_contact_fields": unavailable_contact_fields,
        "relationships_without_mailing_address": int(result["mailing_address"].eq("").sum()),
        "bbl_rows": len(bbl),
        "active_housing_license_rows": len(filtered),
        "unparseable_premise_addresses": unparseable_addresses,
        "missing_published_party_names": missing_party_names,
        "relationships_written": len(result),
        "unique_exact_corporate_links": corporate_links,
    }
    if geocoder is not None:
        result, geocoded = fill_property_ids(result, geocoder)
        stats.update(geocoded)
    return result, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a DC residential BBL relationship reference.")
    parser.add_argument("--input", required=True, help="Path to the downloaded DLCP BBL CSV")
    parser.add_argument("--corporate", help="Optional DC corporate-registration CSV for exact-name crosswalks")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help=f"Output CSV (default: {DEFAULT_OUTPUT})")
    parser.add_argument("--no-mar", action="store_true", help="Skip filling missing MAR_IDs from the adopted MAR snapshot")
    args = parser.parse_args()

    geocoder = None if args.no_mar else load_mar_geocoder()
    reference, stats = build_residential_reference(args.input, args.corporate, geocoder)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    compression = (
        {"method": "gzip", "mtime": 0}
        if output.name.endswith(".gz")
        else "infer"
    )
    reference.to_csv(output, index=False, compression=compression)
    print("Build summary:")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    print(f"Wrote {len(reference)} rows to {output}")


if __name__ == "__main__":
    main()
