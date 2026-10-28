"""Shadow Tier A: the shipped registry versus the same registry plus housing.

Diagnostic, not a gate (docs/research/LARGE_POOL_MATCHING.md §5.1). Builds the
housing lane of the raw BBL export with the shipped builder's own parsing,
dedup and licence ids, appends it to dc_businesses.csv in memory, and runs
every Tier A suite against both pools. Writes nothing under data/.

    PYTHONPATH=. .venv/bin/python scripts/diagnose_housing_pool.py \\
        [--bbl data/raw/DC_Basic_Business_Licenses.csv] [--out <dir>]

--out writes the housing rows and the per-row comparison as CSVs, so a
displacing competitor can be ablated without rebuilding.
"""
import argparse
import os
import sys
import tempfile

import pandas as pd

sys.path.insert(0, ".")
import scripts.build_reference_from_bbl as bbl  # noqa: E402
from scripts.eval_against_labels import evaluate  # noqa: E402
from scripts.eval_row import REFERENCE, load_targets, run_tier_a  # noqa: E402
from src.entity_ids import licence_entity_ids  # noqa: E402

# v1 expects the shipped design (housing reached through the residential lane);
# v2 expects the housing licence itself, so it is only meaningful on the pool.
TENANT_SUITES = (
    "data/synthetic/tenant_cases_v1.csv",
    "data/synthetic/tenant_cases_v2_housing_pool.csv",
)

TENANT_WORDS = r"\b(?:APARTMENTS?|APTS?|LANDLORD|RENT|RENTAL|LEASE|UNIT|TENANTS?|CONDO\w*)\b"


def load_housing(bbl_path: str) -> pd.DataFrame:
    """Run the storefront loader with the lanes swapped, so housing goes through
    the identical name, address and dedup rules."""
    real = bbl.active_business_lanes

    def housing_as_storefront(frame, statuses):
        lanes = real(frame, statuses)
        return lanes.map({"housing": "storefront", "storefront": "excluded"}).fillna(lanes)

    bbl.active_business_lanes = housing_as_storefront
    try:
        rows = bbl.load_bbl_storefronts(bbl_path)
    finally:
        bbl.active_business_lanes = real
    return rows


def build_pool(reference: pd.DataFrame, housing: pd.DataFrame) -> pd.DataFrame:
    keys = set(reference["registered_name"].apply(bbl._name_dedup_key)
               + "|" + reference["address_line1"].apply(bbl._address_dedup_key))
    housing = housing[~housing["_dedupe_key"].isin(keys)].reset_index(drop=True)
    ids = licence_entity_ids(housing)
    housing = housing.drop(columns=["_dedupe_key", "CUSTOMERNUMBER"])
    housing.insert(0, "entity_id", ids)
    return pd.concat([reference, housing], ignore_index=True), housing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bbl", default="data/raw/DC_Basic_Business_Licenses.csv")
    parser.add_argument("--out", help="Directory for housing_rows.csv and shadow_rows.csv")
    args = parser.parse_args()

    targets = load_targets()
    reference = pd.read_csv(REFERENCE, dtype={"zip": str})
    pool, housing = build_pool(reference, load_housing(args.bbl))
    print(f"Registry {len(reference):,} rows; housing adds {len(housing):,}; pool {len(pool):,}")
    if pool["entity_id"].duplicated().any():
        print(f"WARNING: {int(pool['entity_id'].duplicated().sum())} duplicate entity_ids in pool")

    base = run_tier_a(targets, REFERENCE)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
    pool_path = os.path.join(args.out or tempfile.mkdtemp(), "shadow_pool.csv")
    pool.to_csv(pool_path, index=False)
    shadow = run_tier_a(targets, pool_path)

    rows = base.merge(shadow, on=["suite", "complaint_id"], suffixes=("_base", "_pool"))
    housing_ids = set(housing["entity_id"])
    rows["pool_picked_housing"] = rows["entity_id_pool"].isin(housing_ids)

    print(f"\n{'suite':55s} {'base':>6s} {'pool':>6s} {'target':>6s}")
    for path, target in targets["tier_a"].items():
        suite = os.path.splitext(os.path.basename(path))[0]
        s = rows[rows["suite"] == suite]
        print(f"{suite:55s} {int(s['pass_base'].sum()):>3d}/{len(s):<2d} "
              f"{int(s['pass_pool'].sum()):>3d}/{len(s):<2d} {target:>6d}")

    moved = rows[(rows["entity_id_base"] != rows["entity_id_pool"])
                 | (rows["confidence_base"] != rows["confidence_pool"])
                 | (rows["pass_base"] != rows["pass_pool"])]
    lost = moved[moved["pass_base"] & ~moved["pass_pool"]]
    gained = moved[~moved["pass_base"] & moved["pass_pool"]]
    print(f"\nMoved {len(moved)}; lost {len(lost)}; gained {len(gained)}; "
          f"lost rows whose pool pick is a housing row: {int(lost['pool_picked_housing'].sum())}")
    print("Lost rows by (base -> pool) confidence:")
    print(lost.groupby(["confidence_base", "confidence_pool"]).size().to_string())

    labels = pd.concat([pd.read_csv(p).assign(suite=os.path.splitext(os.path.basename(p))[0])
                        for p in targets["tier_a"]])
    tenantish = labels["entered_business_name"].fillna("").str.upper().str.contains(TENANT_WORDS)
    print(f"\nTier A rows whose entered name carries a tenant word: {int(tenantish.sum())}/{len(labels)}")

    print(f"\n{'tenant suite':55s} {'base':>6s} {'pool':>6s}")
    for path in TENANT_SUITES:
        labels = pd.read_csv(path)
        on_base = evaluate(labels, reference)
        on_pool = evaluate(labels, pool)
        print(f"{os.path.splitext(os.path.basename(path))[0]:55s} "
              f"{int(on_base['pass'].sum()):>3d}/{len(labels):<2d} {int(on_pool['pass'].sum()):>3d}/{len(labels):<2d}")
        for _, r in on_pool[~on_pool["pass"]].iterrows():
            print(f"    {r['complaint_id']}: expected {r['expected_outcome']} {r['expected_entity_id'] if pd.notna(r['expected_entity_id']) else ''}"
                  f" -> {r['confidence']} {r['entity_id'] if pd.notna(r['entity_id']) else ''}")

    if args.out:
        rows.to_csv(os.path.join(args.out, "shadow_rows.csv"), index=False)
        housing.to_csv(os.path.join(args.out, "housing_rows.csv"), index=False)
    else:
        os.remove(pool_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
