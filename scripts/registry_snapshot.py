"""Fetch, inspect, adopt and roll back authoritative registry snapshots.

    PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py fetch bbl
    PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py status bbl
    PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py import bbl PATH.csv
    PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py adopt bbl SNAPSHOT_ID --actor NAME
    PYTHONPATH=. .venv/bin/python scripts/registry_snapshot.py rollback bbl --actor NAME

`fetch` writes a candidate and never changes what matching uses. `adopt`
moves the CURRENT pointer; rebuilding `data/reference/dc_businesses.csv` from
the adopted snapshot is still `scripts/build_reference_from_bbl.py --input
<raw.csv.gz>`, gated by Tier A as before. `import` registers a hand-downloaded
portal CSV as a snapshot, so the September export can be the first adopted
baseline a live fetch is diffed against. See `src/registry_snapshot.py`.
"""
import argparse
import datetime as dt
import json
import os
import sys

import pandas as pd

from src import registry_snapshot as rs


def _print(payload) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


def cmd_fetch(args) -> int:
    import requests

    if args.source != "bbl":
        print(f"no connector for {args.source!r} yet", file=sys.stderr)
        return 2
    session = requests.Session()
    session.headers["User-Agent"] = "oag-entity-cleaner-registry-snapshot/1"
    client = rs.ArcGISClient(session)
    last = [0]

    def progress(n):
        if n - last[0] >= 20000:
            print(f"  fetched {n:,}", file=sys.stderr)
            last[0] = n

    try:
        snapshot_id, manifest = rs.fetch_bbl_candidate(client, args.root, progress=progress)
    except rs.SnapshotError as exc:
        print(f"FETCH FAILED, nothing written, CURRENT unchanged: {exc}", file=sys.stderr)
        return 1
    summary = {k: manifest[k] for k in ("snapshot_id", "server_count", "source_refreshed_on",
                                        "requests_made", "validation", "comparison")}
    summary["path"] = rs.snapshot_path(args.root, "bbl", snapshot_id)
    _print(summary)
    return 0 if manifest["validation"]["passed"] else 1


def cmd_import(args) -> int:
    frame = pd.read_csv(args.path, dtype=str, low_memory=False, encoding="utf-8-sig")
    fields = list(frame.columns)
    validation = rs.validate_bbl(frame, expected_count=len(frame), field_names=fields)
    refreshed = sorted(set(frame["DATAREFRESHEDON"].dropna())) if "DATAREFRESHEDON" in frame else []
    manifest = {
        "dataset": "Basic Business Licenses",
        "endpoint": f"file:{os.path.abspath(args.path)}",
        "query": {"imported_from": "portal CSV export"},
        "connector_version": rs.CONNECTOR_VERSION,
        "retrieval_finished": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "server_count": len(frame),
        "source_refreshed_on": refreshed[-1] if refreshed else None,
        "layer_fields": fields,
        "validation": validation,
        "comparison": None,
    }
    snapshot_id = rs.write_snapshot(args.root, args.source, frame, manifest)
    _print({"snapshot_id": snapshot_id, "validation": validation})
    return 0 if validation["passed"] else 1


def cmd_status(args) -> int:
    source_dir = os.path.join(args.root, args.source)
    current = rs.current_snapshot(args.root, args.source)
    rows = []
    for name in sorted(os.listdir(source_dir)) if os.path.isdir(source_dir) else []:
        manifest_file = os.path.join(source_dir, name, rs.MANIFEST_FILE)
        if not os.path.isfile(manifest_file):
            continue
        manifest = rs.read_manifest(args.root, args.source, name)
        rows.append({
            "snapshot_id": name,
            "current": name == current,
            "rows": manifest.get("server_count"),
            "source_refreshed_on": manifest.get("source_refreshed_on"),
            "validation_passed": manifest.get("validation", {}).get("passed"),
            "endpoint": manifest.get("endpoint"),
        })
    _print({"current": current, "snapshots": rows})
    return 0


def cmd_adopt(args) -> int:
    try:
        event = rs.adopt(args.root, args.source, args.snapshot_id, actor=args.actor, note=args.note)
    except rs.SnapshotError as exc:
        print(f"ADOPT REFUSED: {exc}", file=sys.stderr)
        return 1
    _print(event)
    print(f"\nNext: rebuild the registry from "
          f"{rs.raw_path(args.root, args.source, args.snapshot_id)} and run Tier A.", file=sys.stderr)
    return 0


def cmd_rollback(args) -> int:
    try:
        event = rs.rollback(args.root, args.source, actor=args.actor, note=args.note)
    except rs.SnapshotError as exc:
        print(f"ROLLBACK REFUSED: {exc}", file=sys.stderr)
        return 1
    _print(event)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=rs.DEFAULT_SNAPSHOT_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fetch"); p.add_argument("source"); p.set_defaults(func=cmd_fetch)
    p = sub.add_parser("status"); p.add_argument("source"); p.set_defaults(func=cmd_status)
    p = sub.add_parser("import"); p.add_argument("source"); p.add_argument("path"); p.set_defaults(func=cmd_import)
    for name, func in (("adopt", cmd_adopt), ("rollback", cmd_rollback)):
        p = sub.add_parser(name)
        p.add_argument("source")
        if name == "adopt":
            p.add_argument("snapshot_id")
        p.add_argument("--actor", required=True)
        p.add_argument("--note", default="")
        p.set_defaults(func=func)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
