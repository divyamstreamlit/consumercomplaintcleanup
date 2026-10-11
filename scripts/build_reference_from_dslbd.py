"""Build D##### reference rows from DC's DSLBD Certified Business Enterprise export.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_reference_from_dslbd.py
        (reads the adopted DSLBD snapshot; --input names any other CBE CSV)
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
- Keeps each business's previous D id across refreshes (src/id_carryforward.py),
  matched against the crosswalk the last --write left in CROSSWALK_PATH. Every
  build writes a per-row report saying how each id was found or retired.
"""

import argparse
import re
import sys

import pandas as pd

sys.path.insert(0, ".")
from src.entity_ids import assign_entity_ids  # noqa: E402
from src.registry_dedup import drop_bbl_duplicates_of_dslbd  # noqa: E402
from scripts.pin_generic_tokens import repin, report_crossings  # noqa: E402
from src.id_carryforward import CROSSWALK_COLUMNS, carry_forward  # noqa: E402
from src.registry_snapshot import DEFAULT_SNAPSHOT_ROOT, current_snapshot, raw_path  # noqa: E402

REFERENCE_PATH = "data/reference/dc_businesses.csv"
PROPOSED_PATH = "data/reference/dc_businesses_proposed.csv"
CROSSWALK_PATH = "data/reference/dslbd_id_crosswalk.csv"
REPORT_PATH = "data/reference/dslbd_id_report.csv"
PROPOSED_REPORT_PATH = "data/reference/dslbd_id_report_proposed.csv"
LAPSED_PATH = "data/reference/dc_dslbd_lapsed.csv"
PROPOSED_LAPSED_PATH = "data/reference/dc_dslbd_lapsed_proposed.csv"
LAPSED_TYPE = "Certified Business Enterprise (DSLBD), certification lapsed"
REGISTRY_COLUMNS = ["registered_name", "address_line1", "city", "state", "zip", "business_type"]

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
    df = pd.read_csv(path, dtype=str, low_memory=False)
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

    df["certification"] = df["CERTIFICATIONNUMBER"].fillna("").str.strip()
    df["mar_id"] = df["MAR_ID"].fillna("") if "MAR_ID" in df else ""
    return df[REGISTRY_COLUMNS + ["certification", "mar_id"]]


def update_lapsed(current: pd.DataFrame, report: pd.DataFrame, active_ids, lapsed_path: str = LAPSED_PATH):
    """The lapsed-certification file after this build: earlier lapsed rows,
    minus any business active again, plus the rows this build retired, taken
    whole from the registry being replaced."""
    try:
        lapsed = pd.read_csv(lapsed_path, dtype=str, keep_default_na=False)
    except FileNotFoundError:
        lapsed = pd.DataFrame(columns=["entity_id"] + REGISTRY_COLUMNS)
    retired = set(report.loc[report["method"] == "retired", "entity_id"])
    newly = current[current["entity_id"].isin(retired)].assign(business_type=LAPSED_TYPE)
    out = pd.concat([lapsed, newly], ignore_index=True).drop_duplicates("entity_id", keep="last")
    return out[~out["entity_id"].isin(set(active_ids))].reset_index(drop=True)


def default_input(root: str = DEFAULT_SNAPSHOT_ROOT) -> str:
    snapshot_id = current_snapshot(root, "dslbd")
    if snapshot_id is None:
        raise SystemExit("no adopted DSLBD snapshot; run scripts/fetch_layer_snapshot.py dslbd or pass --input")
    return raw_path(root, "dslbd", snapshot_id)


def build_reference(dslbd_path: str, crosswalk_path: str = CROSSWALK_PATH):
    """The merged registry, build stats, the new crosswalk and the per-row id report."""
    current = pd.read_csv(REFERENCE_PATH, dtype={"zip": str})
    dslbd = load_dslbd_rows(dslbd_path)

    kept = current[~current["entity_id"].str.startswith("D")].copy()
    stats = {
        "dslbd_source_rows": len(dslbd),
        "existing_d_rows_replaced": (current["entity_id"].str.startswith("D")).sum(),
    }

    dslbd = dslbd.reset_index(drop=True)
    try:
        previous = pd.read_csv(crosswalk_path, dtype=str, keep_default_na=False)
    except FileNotFoundError:
        previous = None
    if previous is None:
        # First build: content-derived ids, the scheme the crosswalk starts from.
        ids = assign_entity_ids(dslbd, "D")
        report = dslbd.assign(entity_id=ids, method="new", previous_entity_id="")
    else:
        ids, report = carry_forward(previous, dslbd, "D")
    dslbd.insert(0, "entity_id", ids)
    stats["new_d_rows"] = len(dslbd)
    for method, count in report["method"].value_counts().sort_index().items():
        stats[f"ids_{method}"] = int(count)

    # DSLBD rows first, as the shipped registry orders them.
    merged = pd.concat([dslbd[["entity_id"] + REGISTRY_COLUMNS], kept], ignore_index=True)
    merged, dropped = drop_bbl_duplicates_of_dslbd(merged)
    stats["bbl_duplicates_dropped"] = len(dropped)
    for row in dropped.itertuples():
        print(f"  dropped {row.dropped_entity_id} {row.registered_name!r} {row.address_line1!r}"
              f" (duplicate of {row.survivor_entity_id})")
    stats["final_row_count"] = len(merged)
    return merged, stats, dslbd[list(CROSSWALK_COLUMNS)], report


def main():
    parser = argparse.ArgumentParser(description="Build D##### reference rows from DC's DSLBD CBE export.")
    parser.add_argument("--input", help="A DSLBD CBE CSV (default: the adopted snapshot)")
    parser.add_argument("--write", action="store_true", help="Overwrite the live reference file")
    args = parser.parse_args()

    merged, stats, crosswalk, report = build_reference(args.input or default_input())

    print("Build summary:")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    # Read before writing: the lapsed rows come from the registry being replaced.
    current = pd.read_csv(REFERENCE_PATH, dtype=str, keep_default_na=False)
    out_path = REFERENCE_PATH if args.write else PROPOSED_PATH
    merged.to_csv(out_path, index=False)
    report.to_csv(REPORT_PATH if args.write else PROPOSED_REPORT_PATH, index=False)
    lapsed = update_lapsed(current, report, merged["entity_id"])
    lapsed.to_csv(LAPSED_PATH if args.write else PROPOSED_LAPSED_PATH, index=False)
    print(f"Lapsed DSLBD rows for the expired lane: {len(lapsed)}")
    if args.write:
        crosswalk.to_csv(CROSSWALK_PATH, index=False)
    print(f"\nWrote {len(merged)} rows to {out_path}")
    # The pin's hash derives from the registry's names, so it is written after the registry.
    pin, crossings = repin(out_path, write=args.write)
    report_crossings(pin, crossings)
    if args.write:
        print(f"pin rewritten for names_hash {pin['names_hash']}")
    if not args.write:
        print("Dry run — re-run with --write to overwrite the live reference file.")


if __name__ == "__main__":
    main()
