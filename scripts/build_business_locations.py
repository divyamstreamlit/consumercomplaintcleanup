"""Give every registry business the durable location keys housing already uses.

    PYTHONPATH=. .venv/bin/python scripts/build_business_locations.py [--write]

Writes data/reference/dc_business_locations.csv: one row per entity_id in
data/reference/dc_businesses.csv with its MAR address point (mar_id), its tax
parcel (ssl) and how each was found. Names and addresses are re-filed by DC;
a MAR point and an SSL are not, so these keys are what lets a storefront
business and a housing property be recognized as the same building.

Order of evidence, strongest first:
  published  the key DC publishes on the business's own record: the BBL
             licence (matched on licence number and premise address) or the
             DSLBD certification (via data/reference/dslbd_id_crosswalk.csv)
  geocoded:<method>  the offline MAR geocoder over the registry address
             (src/mar_geocode.py), used only where nothing was published
An SSL missing from the published record is taken from its MAR point.
Without --write it prints coverage and the published/geocoded agreement rate
and writes nothing.
"""
import argparse
import sys

import pandas as pd

sys.path.insert(0, ".")
from src.mar_geocode import load_current as load_mar  # noqa: E402
from src.registry_snapshot import DEFAULT_SNAPSHOT_ROOT, current_snapshot, raw_path  # noqa: E402

REFERENCE = "data/reference/dc_businesses.csv"
CROSSWALK = "data/reference/dslbd_id_crosswalk.csv"
OUTPUT = "data/reference/dc_business_locations.csv"
COLUMNS = ["entity_id", "mar_id", "ssl", "mar_source", "ssl_source"]


def _num(value) -> str:
    text = str(value or "").strip()
    return text[:-2] if text.endswith(".0") else text


def _addr(value) -> str:
    return " ".join(str(value or "").upper().replace(",", " ").split())


def published_keys(reference: pd.DataFrame, bbl_raw: pd.DataFrame, crosswalk: pd.DataFrame) -> dict:
    """entity_id -> (mar_id, ssl) as DC publishes them."""
    by_licence: dict[str, list] = {}
    for row in bbl_raw.itertuples(index=False):
        by_licence.setdefault(str(row.CUSTOMERNUMBER).strip(), []).append(row)
    out = {}
    for row in reference.itertuples(index=False):
        eid = row.entity_id
        if eid.startswith("BL"):
            rows = by_licence.get(eid[2:].split("-")[0], [])
            same = [r for r in rows if _addr(r.PREMISEADDRESS).startswith(_addr(row.address_line1))] or rows
            keyed = [r for r in same if _num(r.MAR_ID)] or same
            if keyed:
                out[eid] = (_num(keyed[0].MAR_ID), str(keyed[0].SSL or "").strip().upper())
    for row in crosswalk.itertuples(index=False):
        if _num(row.mar_id):
            out[row.entity_id] = (_num(row.mar_id), "")
    return out


def build(reference: pd.DataFrame, published: dict, geocoder) -> tuple[pd.DataFrame, dict]:
    rows, agree, compared = [], 0, 0
    for row in reference.itertuples(index=False):
        mar, ssl = published.get(row.entity_id, ("", ""))
        mar_source = "published" if mar else ""
        ssl_source = "published" if ssl else ""
        geo = geocoder.geocode(f"{row.address_line1}, {row.city}, {row.state} {row.zip}") if geocoder else None
        if mar and geo is not None and geo.point is not None:
            compared += 1
            agree += geo.point.mar_id == mar
        if not mar and geo is not None and geo.point is not None:
            mar, mar_source = geo.point.mar_id, f"geocoded:{geo.method}"
        if mar and not ssl and geocoder is not None:
            point = geocoder.point(mar)
            if point is not None and point.ssl:
                ssl, ssl_source = point.ssl, "mar_point"
        rows.append({"entity_id": row.entity_id, "mar_id": mar, "ssl": ssl,
                     "mar_source": mar_source or "missing", "ssl_source": ssl_source or "missing"})
    frame = pd.DataFrame(rows, columns=COLUMNS)
    stats = {
        "businesses": len(frame),
        "mar_id": int((frame.mar_id != "").sum()),
        "ssl": int((frame.ssl != "").sum()),
        "mar_by_source": frame.mar_source.value_counts().to_dict(),
        "geocoder_agrees_with_published": f"{agree} of {compared}",
    }
    return frame, stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    reference = pd.read_csv(REFERENCE, dtype=str, keep_default_na=False)
    snapshot = current_snapshot(DEFAULT_SNAPSHOT_ROOT, "bbl")
    bbl = pd.read_csv(raw_path(DEFAULT_SNAPSHOT_ROOT, "bbl", snapshot), dtype=str, keep_default_na=False,
                      usecols=["CUSTOMERNUMBER", "PREMISEADDRESS", "MAR_ID", "SSL"])
    crosswalk = pd.read_csv(CROSSWALK, dtype=str, keep_default_na=False)
    frame, stats = build(reference, published_keys(reference, bbl, crosswalk), load_mar())
    for key, value in stats.items():
        print(f"{key}: {value}")
    if args.write:
        frame.to_csv(OUTPUT, index=False)
        print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
