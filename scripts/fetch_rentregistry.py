"""Download the newest RentRegistry export when it is newer than the adopted one.

    PYTHONPATH=. .venv/bin/python scripts/fetch_rentregistry.py [--dataset registrations] [--no-adopt]

The portal (rentregistry.dc.gov/data-exports/) publishes a fresh CSV daily.
Exit 0 when up to date or adopted, 1 when the new file fails validation.
Rebuild the relationship file from the adopted snapshot with:

    PYTHONPATH=. .venv/bin/python scripts/build_rentregistry_reference.py \\
        --input data/raw/snapshots/rentregistry_registrations/<id>/raw.csv.gz
"""

import argparse
import sys

import requests

sys.path.insert(0, ".")
from scripts.build_rentregistry_reference import REQUIRED_COLUMNS  # noqa: E402
from src.registry_snapshot import (  # noqa: E402
    DEFAULT_SNAPSHOT_ROOT, RENTREGISTRY_DATASETS, adopt, fetch_rentregistry_candidate, raw_path,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", choices=RENTREGISTRY_DATASETS, default="registrations")
    parser.add_argument("--root", default=DEFAULT_SNAPSHOT_ROOT)
    parser.add_argument("--no-adopt", action="store_true")
    args = parser.parse_args()
    required = REQUIRED_COLUMNS if args.dataset == "registrations" else ()
    result = fetch_rentregistry_candidate(requests.Session(), args.root, dataset=args.dataset,
                                          required_columns=required)
    if result is None:
        print(f"{args.dataset}: up to date")
        return 0
    snapshot_id, manifest = result
    validation = manifest["validation"]
    print(f"{args.dataset} {snapshot_id} from {manifest['source_file']}: "
          f"{validation['row_count']} rows, passed={validation['passed']}")
    for line in validation["blocking"] + validation["warnings"]:
        print(f"  {line}")
    if validation["passed"] and not args.no_adopt:
        adopt(args.root, f"rentregistry_{args.dataset}", snapshot_id, actor="fetch_rentregistry")
        print(f"adopted: {raw_path(args.root, f'rentregistry_{args.dataset}', snapshot_id)}")
    return 0 if validation["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
