"""Build dated owner-of-record relationships from OTR's tax extract (ITSPE).

Every tax lot yields one relationship. A condo unit is its own lot; it hangs
on its building's MAR address point (CONDORELATE) with role ``unit_owner`` and
keeps its own SSL, so a lookup of the building lists the building-level
parties first and the unit owners beneath them (src/residential.py). Any
other lot takes the MAR point that carries its SSL, role ``owner``.

The owner is dated: ``valid_from`` is the lot's latest sale date and
``retrieved_at`` is OTR's extract date.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_otr_owner_reference.py
"""

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, ".")

from scripts.build_residential_reference import _distinct_aliases, _stable_id, _text  # noqa: E402
from src.registry_snapshot import (  # noqa: E402
    DEFAULT_SNAPSHOT_ROOT, MAR_ADDRESS_POINTS, OTR_CONDO_RELATE, OTR_ITSPE, current_snapshot, raw_path,
)
from src.residential import RELATIONSHIP_COLUMNS  # noqa: E402

DEFAULT_OUTPUT = "data/reference/dc_otr_owner_relationships.csv.gz"
SOURCE = "dc_otr_itspe"

# OTR property use codes for dwellings: 01x houses and condo units, 02x flats,
# apartments and co-ops. 018 is a condo parking space. 03x (hotels, clubs,
# dorms) and 04x and up (retail, office) are not housing, and a storefront
# complaint must not find a landlord through them. OTR publishes no code
# table; the split is read off each code's sampled owners and addresses.
RESIDENTIAL_USE_CODES = frozenset(f"{n:03d}" for n in range(1, 30)) - {"018"}

_CITY_TAIL = re.compile(r"^(?P<street>.*?)\s+WASHINGTON\s+DC\s*(?P<zip>\d{5})?(?:-\d{4})?\s*$")


def _mar(value) -> str:
    text = _text(value)
    return text[:-2] if text.endswith(".0") else text


def _date(value) -> str:
    """`2025/05/06 04:00:00+00` -> `2025-05-06`."""
    text = _text(value)
    return text[:10].replace("/", "-") if text else ""


def _split_premise(value: str) -> tuple[str, str]:
    text = " ".join(_text(value).upper().split())
    match = _CITY_TAIL.match(text)
    if match:
        return match.group("street"), match.group("zip") or ""
    return text, ""


def _read(root: str, name: str) -> pd.DataFrame:
    snapshot_id = current_snapshot(root, name)
    if snapshot_id is None:
        raise SystemExit(f"no adopted {name} snapshot under {root}; run scripts/fetch_layer_snapshot.py {name}")
    return pd.read_csv(raw_path(root, name, snapshot_id), dtype=str, keep_default_na=False, low_memory=False)


def build_otr_owner_reference(itspe: pd.DataFrame, condo: pd.DataFrame, mar: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    unit_building = {
        _text(r.SSL).upper(): (_mar(r.MAR_ID), _text(r.UNITNUM) or _text(r.MARUNITNUM))
        for r in condo.itertuples(index=False) if _mar(r.MAR_ID)
    }
    # One MAR point per SSL where MAR has exactly one; a lot spanning several
    # address points stays on its SSL rather than picking one.
    by_ssl = mar[mar["MAR_ID"].ne("") & mar["SSL"].ne("")].assign(MAR_ID=lambda f: f["MAR_ID"].map(_mar))
    counts = by_ssl.groupby(by_ssl["SSL"].str.upper())["MAR_ID"].nunique()
    lot_point = by_ssl[by_ssl["SSL"].str.upper().isin(counts[counts.eq(1)].index)]
    lot_point = dict(zip(lot_point["SSL"].str.upper(), lot_point["MAR_ID"]))

    records, stats = [], {"lots": len(itspe), "not_housing": 0, "without_owner": 0, "unit_owner": 0,
                          "owner": 0, "on_mar_point": 0, "on_ssl_only": 0}
    for row in itspe.itertuples(index=False):
        ssl = _text(row.SSL).upper()
        owner = _text(row.OWNERNAME)
        if not ssl or not owner:
            stats["without_owner"] += 1
            continue
        if _text(row.USECODE) not in RESIDENTIAL_USE_CODES:
            stats["not_housing"] += 1
            continue
        street, zip_code = _split_premise(row.PREMISEADD)
        if ssl in unit_building:
            mar_id, unit = unit_building[ssl]
            role = "unit_owner"
            if unit and "#" not in street:
                street = f"{street} # {unit}"
        else:
            mar_id, role = lot_point.get(ssl, ""), "owner"
        stats[role] += 1
        stats["on_mar_point" if mar_id else "on_ssl_only"] += 1
        mailing = ", ".join(p for p in (_text(row.ADDRESS1), _text(row.ADDRESS2), _text(row.CITYSTZIP)) if p)
        records.append({
            "property_id": f"mar:{mar_id}" if mar_id else f"ssl:{ssl}",
            "mar_id": mar_id,
            "ssl": ssl,
            "premise_address": street,
            "city": "WASHINGTON",
            "state": "DC",
            "zip": zip_code,
            "party_id": _stable_id("otr-owner", owner, mailing),
            "party_name": owner,
            "party_role": role,
            "party_aliases": _distinct_aliases(owner, _text(row.OWNNAME2), _text(row.CAREOFNAME)),
            "control_group_id": "",
            "corporate_file_number": "",
            "source": SOURCE,
            "source_record_id": f"otr:{ssl}",
            "valid_from": _date(row.SALEDATE) or _date(row.DEEDDATE),
            "valid_to": "",
            "retrieved_at": _date(row.EXTRACTDAT),
            "evidence_tier": "strong",
            "entity_type": "",
            "registered_agent": "",
            "mailing_address": mailing,
        })
    frame = pd.DataFrame(records, columns=list(RELATIONSHIP_COLUMNS)).fillna("")
    frame = frame.sort_values(["property_id", "party_role", "ssl"], ignore_index=True)
    stats["relationships_written"] = len(frame)
    return frame, stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=DEFAULT_SNAPSHOT_ROOT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    frame, stats = build_otr_owner_reference(
        _read(args.root, OTR_ITSPE.name), _read(args.root, OTR_CONDO_RELATE.name),
        _read(args.root, MAR_ADDRESS_POINTS.name))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output, index=False, compression={"method": "gzip", "mtime": 0})
    print("Build summary:")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    print(f"Wrote {len(frame)} rows to {output}")


if __name__ == "__main__":
    main()
