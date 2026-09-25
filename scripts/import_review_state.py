"""Import the JSON reviewer decisions into the SQLite store, once.

    PYTHONPATH=. .venv/bin/python scripts/import_review_state.py \
        [--store output/oag.sqlite] [--dir output/review_decisions] [--force]

Prints, per dataset, the decisions in the JSON file and how many of them are in
the store afterwards, and exits non-zero if any did not survive. The app runs
the same import on first open (src/service.open_service), so this script is for
checking the counts, or for importing into a store at another path.
"""

import argparse
import sys

sys.path.insert(0, ".")
from src.service import LEGACY_DECISIONS_DIR, import_legacy_decisions, store_path  # noqa: E402
from src.store import Store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", default=store_path())
    parser.add_argument("--dir", default=LEGACY_DECISIONS_DIR)
    parser.add_argument("--force", action="store_true", help="import again even if already imported")
    args = parser.parse_args()

    store = Store(args.store)
    report = import_legacy_decisions(store, args.dir, force=args.force)
    if not report:
        print(f"{args.store}: already imported (pass --force to import again)")
        return 0
    lost = 0
    for dataset, (in_file, survived) in report.items():
        print(f"{dataset:30s} file {in_file:4d}  in store {survived:4d}")
        lost += in_file - survived
    print(f"total file {sum(v[0] for v in report.values())}  in store {sum(v[1] for v in report.values())}")
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
