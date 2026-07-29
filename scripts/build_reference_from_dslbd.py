"""Build D##### reference rows from DC's DSLBD Certified Business Enterprise export.

Usage:
    .venv/bin/python scripts/build_reference_from_dslbd.py --input data/raw/DC_Certified_Business_Enterprise_-_DSLBD.csv
        (dry run: prints a summary and writes the proposed registry to
        data/reference/dc_businesses_proposed.csv for review)

    .venv/bin/python scripts/build_reference_from_dslbd.py --input data/raw/DC_Certified_Business_Enterprise_-_DSLBD.csv --write
        (overwrites data/reference/dc_businesses.csv after the same checks)

This is the D##### counterpart to scripts/build_reference_from_bbl.py — added
for reproducibility, since the current D##### rows in dc_businesses.csv were
originally built via one-off interactive commands rather than a saved script.
Running this against the same source file should reproduce the same rows
(same filtering, same D##### numbering by source-file row order).

What this does (see data/reference/SOURCE.md for the full narrative):
- Parses the DSLBD ADDRESS field ("2235 NEWTON STREET NE Washington DC
  20018"), which always ends in "Washington DC <zip>" for this DC-only
  certification list — a dedicated regex split, not usaddress.tag(), for
  the same reason build_reference_from_bbl.py uses its own splitter: the
  input is a pre-structured single string, not general free text.
- Uses BUSINESSNAME as registered_name (DSLBD doesn't have a separate
  trade-name field the way BBL does).
- Drops rows with a name, address, or unparseable ADDRESS.
"""

import argparse
import re
import sys

import pandas as pd

from src.entity_ids import assign_entity_ids

sys.path.insert(0, ".")

REFERENCE_PATH = "data/reference/dc_businesses.csv"
PROPOSED_PATH = "data/reference/dc_businesses_proposed.csv"

_ADDRESS_RE = re.compile(r"^(.*?),?\s+(?:Washington|WASHINGTON)\s+DC\s+(\d{5})\s*$")


def parse_dslbd_address(raw: str):
    """Split a DSLBD ADDRESS string into (street_line, zip). Returns None if unparseable."""
    if not isinstance(raw, str):
        return None
    match = _ADDRESS_RE.match(raw.strip())
    if not match:
        return None
    street = match.group(1).strip().rstrip(",").strip()
    if not street:
        return None
    return street, match.group(2)


def load_dslbd_rows(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, low_memory=False)
    df = df[df["BUSINESSNAME"].notna() & df["ADDRESS"].notna()].copy()

    parsed = df["ADDRESS"].apply(parse_dslbd_address)
    df = df[parsed.notna()].copy()
    parsed = parsed[parsed.notna()]
    df["address_line1"] = [p[0] for p in parsed]
    df["zip"] = [p[1] for p in parsed]
    df["registered_name"] = df["BUSINESSNAME"].str.strip()
    df["city"] = "Washington"
    df["state"] = "DC"
    df["business_type"] = "Certified Business Enterprise (DSLBD)"

    # Drop exact duplicate (name, address) pairs within the source file.
    df["_dedupe_key"] = df["registered_name"] + "|" + df["address_line1"]
    df = df.drop_duplicates(subset="_dedupe_key")

    return df[["registered_name", "address_line1", "city", "state", "zip", "business_type"]]


def build_reference(dslbd_path: str) -> tuple[pd.DataFrame, dict]:
    current = pd.read_csv(REFERENCE_PATH, dtype={"zip": str})
    dslbd = load_dslbd_rows(dslbd_path)

    kept = current[~current["entity_id"].str.startswith("D")].copy()
    stats = {
        "dslbd_source_rows": len(dslbd),
        "existing_d_rows_replaced": (current["entity_id"].str.startswith("D")).sum(),
    }

    dslbd = dslbd.reset_index(drop=True)
    # Content-derived, not positional — see src/entity_ids.py for why.
    dslbd.insert(0, "entity_id", assign_entity_ids(dslbd, "D"))
    stats["new_d_rows"] = len(dslbd)

    merged = pd.concat([kept, dslbd], ignore_index=True)
    stats["final_row_count"] = len(merged)
    return merged, stats


def main():
    parser = argparse.ArgumentParser(description="Build D##### reference rows from DC's DSLBD CBE export.")
    parser.add_argument("--input", required=True, help="Path to the DSLBD CSV")
    parser.add_argument("--write", action="store_true", help="Overwrite the live reference file")
    args = parser.parse_args()

    merged, stats = build_reference(args.input)

    print("Build summary:")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    out_path = REFERENCE_PATH if args.write else PROPOSED_PATH
    merged.to_csv(out_path, index=False)
    print(f"\nWrote {len(merged)} rows to {out_path}")
    if not args.write:
        print("Dry run — re-run with --write to overwrite the live reference file.")


if __name__ == "__main__":
    main()
