"""Build a relationship-shaped reference from DC's RentRegistry registrations.

This adapter emits up to three responsible-party relationships per input
registration -- owner, property manager, and registered agent -- keyed onto
the *same* ``property_id`` scheme as ``build_residential_reference.py`` (BBL)
whenever a MAR ID is available.  That shared key, not any fuzzy matching, is
what lets a RentRegistry row and a BBL row resolve to the same property.

See docs/tasks/TASK_RR1_rentregistry_adapter.md for the measurements and
decisions behind every choice here (evidence tier, party_id shape, and why
the "Populate Owner in Property Manager" / "Populate Owner in Agent" flags
are ignored entirely).

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_rentregistry_reference.py
        (reads the snapshot scripts/fetch_rentregistry.py adopted; --input names any other export)
"""

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, ".")

from scripts.build_residential_reference import _distinct_aliases, _stable_id, _text
from src.mar_geocode import MarGeocoder, fill_property_ids
from src.mar_geocode import load_current as load_mar_geocoder
from src.registry_snapshot import DEFAULT_SNAPSHOT_ROOT, current_snapshot, raw_path
from src.residential import RELATIONSHIP_COLUMNS


DEFAULT_OUTPUT = "data/reference/dc_rentregistry_relationships.csv.gz"
SOURCE = "RENTREGISTRY"

REQUIRED_COLUMNS = [
    "BBL MAR ID",
    "BBL Site Address",
    "Owner of the Property",
    "PMC Entity Name",
    "Agent Entity Name",
    "Agent Trade Name of Business",
    "Trade name of busines",  # sic: the source export spells it this way
    "Registration Expiry Date",
    "Created On",
    "Registration Number",
    "ID",
    "Number of Residential Units",
    "PMC Street Address",
    "AgentStreet Address",
]

_RETRIEVED_AT_RE = re.compile(r"(\d{4}-\d{2}-\d{2})T")


def _property_id(mar_id: str, premise_address: str) -> str:
    """Byte-identical to build_residential_reference.py's ``_property_id``.

    RentRegistry has no SSL field, so this only ever takes the MAR or address
    branch -- but the address-fallback hash must match the sibling builder
    exactly for the two sources to land on the same property key.
    """
    if mar_id:
        return f"mar:{mar_id}"
    return _stable_id("address", premise_address)


def _retrieved_at(input_path: str) -> str:
    """Pull the export date out of the RentRegistry filename, deterministically.

    The public portal names each export ``registrations_<ISO-timestamp>.csv``.
    Parsing the filename (rather than calling datetime.now()) keeps two runs
    of this builder byte-identical regardless of when they happen to run.
    A snapshot's file is ``raw.csv.gz``; its manifest keeps the portal's name.
    """
    name = Path(input_path).name
    manifest = Path(input_path).parent / "manifest.json"
    if not _RETRIEVED_AT_RE.search(name) and manifest.exists():
        name = json.loads(manifest.read_text()).get("source_file", "")
    match = _RETRIEVED_AT_RE.search(name)
    return match.group(1) if match else ""


def _party_id(name: str) -> str:
    """Name-only stable id, distinct from BBL's ``bbl-party:`` prefix.

    Per docs/tasks/TASK_RR1_rentregistry_adapter.md decision 3: PMC/agent
    street addresses are inconsistently populated in this export and would
    fragment one firm into several parties, and RentRegistry parties are
    deliberately kept a separate namespace from BBL parties.
    """
    return _stable_id("rr-party", name)


def _role_records(row: pd.Series, row_number: int, retrieved_at: str) -> list[dict]:
    mar_id = _text(row.get("BBL MAR ID"))
    premise_address = _text(row.get("BBL Site Address"))
    property_id = _property_id(mar_id, premise_address)
    valid_from = _text(row.get("Created On"))
    valid_to = _text(row.get("Registration Expiry Date"))
    registration_number = _text(row.get("Registration Number"))
    record_id = _text(row.get("ID"))
    # `ID` first, and not `Registration Number`: MEASURED on the 19,936-row
    # export, `ID` is unique (19,936 distinct) while `Registration Number`
    # collides on 160 rows -- one registration can cover several properties.
    # Keying on the registration number produced 280 colliding
    # `source_record_id` values, 54 of them spanning more than one property,
    # which silently broke the reviewer's trace back to a single source row.
    base_record_id = record_id or registration_number or f"row-{row_number}"

    # "Trade name of busines" (sic) is a registration-level DBA that, when it
    # appears, is overwhelmingly the *owner's* trade name (MEASURED: of 7,256
    # non-blank values, 2,770 exactly match "Owner of the Property" once
    # normalized, versus 325 matching PMC and 326 matching the agent -- the
    # owner is by far the most common match, and the rest are still the
    # registration's declared trade name, not a manager/agent alias). It is
    # therefore offered as an alias candidate on the owner row only.
    registration_trade_name = _text(row.get("Trade name of busines"))

    # Fall back to the agent's trade name when no entity name is filed. MEASURED
    # on the 19,936-row export: `Agent Entity Name` carries 9,017 rows and this
    # fallback carries 6,278 more, which together are exactly the 15,295 emitted
    # `registered_agent` rows -- dropping the fallback would cost 41.0% of the
    # role. Where both fields are present and differ (2,017 rows) the trade name
    # becomes an alias on the agent row, never a second party.
    # See docs/tasks/TASK_RR1_rentregistry_adapter.md decision 4, which this
    # comment exists to keep honest: the brief described the entity-name test
    # alone until 2026-09-04 and did not mention this fallback at all.
    agent_entity_name = _text(row.get("Agent Entity Name"))
    agent_trade_name = _text(row.get("Agent Trade Name of Business"))
    agent_name = agent_entity_name or agent_trade_name

    # The registered agent is a property-registration-level attribute, so it
    # is recorded on every role row for this registration (mirroring how the
    # sibling BBL builder fills `registered_agent` on every row it emits),
    # not only on the row whose party_role happens to be "registered_agent".
    base = {
        "property_id": property_id,
        "mar_id": mar_id,
        "ssl": "",
        "premise_address": premise_address,
        "city": "",
        "state": "",
        "zip": "",
        "control_group_id": "",
        "corporate_file_number": "",
        "source": SOURCE,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "retrieved_at": retrieved_at,
        "evidence_tier": "strong",
        "entity_type": "",
        "registered_agent": agent_name,
        "mailing_address": "",
    }

    records = []

    owner_name = _text(row.get("Owner of the Property"))
    if owner_name:
        records.append(
            {
                **base,
                "party_id": _party_id(owner_name),
                "party_name": owner_name,
                "party_role": "property_owner",
                "party_aliases": _distinct_aliases(owner_name, registration_trade_name),
                "source_record_id": f"RR-{base_record_id}-property_owner",
            }
        )

    pmc_name = _text(row.get("PMC Entity Name"))
    if pmc_name:
        records.append(
            {
                **base,
                "party_id": _party_id(pmc_name),
                "party_name": pmc_name,
                "party_role": "property_manager",
                "party_aliases": _distinct_aliases(pmc_name),
                "mailing_address": _text(row.get("PMC Street Address")),
                "source_record_id": f"RR-{base_record_id}-property_manager",
            }
        )

    if agent_name:
        records.append(
            {
                **base,
                "party_id": _party_id(agent_name),
                "party_name": agent_name,
                "party_role": "registered_agent",
                "party_aliases": _distinct_aliases(agent_name, agent_trade_name),
                "mailing_address": _text(row.get("AgentStreet Address")),
                "source_record_id": f"RR-{base_record_id}-registered_agent",
            }
        )

    return records


def build_rentregistry_reference(input_path: str,
                                 geocoder: MarGeocoder | None = None) -> tuple[pd.DataFrame, dict]:
    """Build up to three responsible-party relationships per registration row."""
    registrations = pd.read_csv(input_path, dtype=str, keep_default_na=False, low_memory=False)
    missing = [column for column in REQUIRED_COLUMNS if column not in registrations.columns]
    if missing:
        print(
            "RentRegistry export missing required columns: " + ", ".join(missing),
            file=sys.stderr,
        )
        sys.exit(2)

    retrieved_at = _retrieved_at(input_path)
    records: list[dict] = []
    for row_number, (_, row) in enumerate(registrations.iterrows(), start=1):
        records.extend(_role_records(row, row_number, retrieved_at))

    frame = pd.DataFrame(records, columns=RELATIONSHIP_COLUMNS).fillna("")
    geocoded = {}
    if geocoder is not None:
        frame, geocoded = fill_property_ids(frame, geocoder)
    rows_before_dedup = len(frame)
    frame = frame.drop_duplicates(ignore_index=True)
    frame = frame.sort_values(
        by=["property_id", "party_role", "party_id", "source_record_id"],
        ignore_index=True,
    )

    role_counts = frame["party_role"].value_counts().to_dict()
    stats = {
        "rows_read": len(registrations),
        "rows_property_owner": role_counts.get("property_owner", 0),
        "rows_property_manager": role_counts.get("property_manager", 0),
        "rows_registered_agent": role_counts.get("registered_agent", 0),
        "duplicate_rows_dropped": rows_before_dedup - len(frame),
        "distinct_properties": frame["property_id"].nunique(),
        "distinct_parties": frame["party_id"].nunique(),
        "rows_written": len(frame),
        **geocoded,
    }
    return frame, stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a DC RentRegistry relationship reference."
    )
    parser.add_argument("--input", help="A RentRegistry registrations CSV (default: the adopted snapshot)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help=f"Output CSV (default: {DEFAULT_OUTPUT})")
    parser.add_argument("--no-mar", action="store_true", help="Skip filling missing MAR_IDs from the adopted MAR snapshot")
    args = parser.parse_args()

    if args.input is None:
        snapshot_id = current_snapshot(DEFAULT_SNAPSHOT_ROOT, "rentregistry_registrations")
        if snapshot_id is None:
            raise SystemExit("no adopted RentRegistry snapshot; run scripts/fetch_rentregistry.py or pass --input")
        args.input = raw_path(DEFAULT_SNAPSHOT_ROOT, "rentregistry_registrations", snapshot_id)
    reference, stats = build_rentregistry_reference(args.input, None if args.no_mar else load_mar_geocoder())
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
