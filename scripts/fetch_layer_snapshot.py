"""Snapshot a DC GIS layer (MAR address points, OTR ITSPE, CONDORELATE, DSLBD CBE) and adopt it if it validates.

    PYTHONPATH=. .venv/bin/python scripts/fetch_layer_snapshot.py {dslbd,mar,itspe,condorelate} [--root ...] [--no-adopt]
"""

import argparse
import sys

import requests

sys.path.insert(0, ".")
from src.registry_snapshot import (  # noqa: E402
    DEFAULT_SNAPSHOT_ROOT, DSLBD_CBE, MAR_ADDRESS_POINTS, OTR_CONDO_RELATE, OTR_ITSPE, ArcGISClient, adopt,
    fetch_layer_candidate,
)

SOURCES = {s.name: s for s in (MAR_ADDRESS_POINTS, OTR_ITSPE, OTR_CONDO_RELATE, DSLBD_CBE)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", choices=sorted(SOURCES))
    parser.add_argument("--root", default=DEFAULT_SNAPSHOT_ROOT)
    parser.add_argument("--no-adopt", action="store_true")
    args = parser.parse_args()
    source = SOURCES[args.source]
    client = ArcGISClient(requests.Session())
    snapshot_id, manifest = fetch_layer_candidate(
        client, source, args.root,
        progress=lambda n: print(f"\r{n} rows", end="", file=sys.stderr, flush=True))
    print(file=sys.stderr)
    validation = manifest["validation"]
    print(f"{source.name} {snapshot_id}: {validation['row_count']} rows, passed={validation['passed']}")
    for line in validation["blocking"] + validation["warnings"]:
        print(f"  {line}")
    if validation["passed"] and not args.no_adopt:
        adopt(args.root, source.name, snapshot_id, actor="fetch_layer_snapshot")
        print("adopted")
    return 0 if validation["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
