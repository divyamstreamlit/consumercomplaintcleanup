"""Override-rate report per snapshot and the daily spot-check queue, read-only.

    PYTHONPATH=. .venv/bin/python scripts/drift_report.py [--store output/oag.sqlite]
        [--spot-check-out FILE.csv] [--day YYYY-MM-DD] [--sample 25]

Prints the override rate for each registry snapshot (src/drift.py). With
--spot-check-out it also writes the day's random sample of auto-accepted rows
for a reviewer to check; --day defaults to today (UTC). The store is opened
read-only and is never modified.
"""

import argparse
import sys
from datetime import datetime, timezone

sys.path.insert(0, ".")
from src.drift import DEFAULT_DAILY_SAMPLE, override_rate_by_snapshot, spot_check_queue  # noqa: E402
from src.service import store_path  # noqa: E402
from src.store import Store  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", default=store_path())
    parser.add_argument("--spot-check-out")
    parser.add_argument("--day", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    parser.add_argument("--sample", type=int, default=DEFAULT_DAILY_SAMPLE)
    args = parser.parse_args(argv)
    store = Store(args.store, read_only=True)
    report = override_rate_by_snapshot(store)
    print("Override rate per registry snapshot")
    print(report.to_string(index=False) if len(report) else "(no reviewer decisions yet)")
    if args.spot_check_out:
        queue = spot_check_queue(store, args.day, args.sample)
        queue.to_csv(args.spot_check_out, index=False)
        print(f"\nSpot-check queue for {args.day}: {len(queue)} rows -> {args.spot_check_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
