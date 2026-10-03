"""Send a batch's decided complaints to Salesforce, or write the requests for review.

A dry run is the default and makes no network call. A live run needs --live and
SF_LOGIN_URL, SF_CLIENT_ID and SF_CLIENT_SECRET in the environment.

    PYTHONPATH=. .venv/bin/python scripts/salesforce_sync.py \
        --mapping config/salesforce_mapping.json --batch <batch_id> \
        --report outputs/salesforce_dry_run.json

The source is a batch in the store (--batch, read through Service.export, so
the batch needs a stored match result) or an export CSV (--export, with
--dataset and --batch-id naming where its decisions live). Opening a store can
apply a pending schema migration; run against a copy to be sure it is not
touched.
"""

import argparse
import sys

import pandas as pd

sys.path.insert(0, ".")

from src.salesforce_client import (  # noqa: E402
    Credentials,
    SalesforceClient,
    SalesforceError,
    load_mapping,
    prepare,
    summarize,
    write_report,
)

DEFAULT_REFERENCE = "data/reference/dc_businesses.csv"


def _no_matcher(_complaints):
    raise ValueError("this batch has no stored match result; run it in the app first")


def load_export(args) -> tuple:
    """(export frame, dataset, batch id) from --batch or --export."""
    if args.export:
        frame = pd.read_csv(args.export, dtype=str, keep_default_na=False)
        return frame, args.dataset or "", args.batch_id or ""
    from src.service import Service, store_path
    from src.store import Store

    store = Store(args.store or store_path())
    batch = store.get_batch(args.batch)
    if batch is None:
        raise SystemExit(f"unknown batch {args.batch} in {store.path}")
    reference = pd.read_csv(args.reference, dtype=str, keep_default_na=False)
    service = Service(store, reference, batch["snapshot_id"], matcher=_no_matcher)
    try:
        return service.export(args.batch), batch["dataset"], args.batch
    finally:
        store.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--batch", help="batch id in the store")
    source.add_argument("--export", help="export CSV (Service.export output)")
    parser.add_argument("--store", help="SQLite store (default: OAG_STORE_PATH or output/oag.sqlite)")
    parser.add_argument("--reference", default=DEFAULT_REFERENCE, help="registry CSV the export resolves names from")
    parser.add_argument("--dataset", help="with --export: the dataset the decisions are stored under")
    parser.add_argument("--batch-id", help="with --export: the batch id, for the evidence ID")
    parser.add_argument("--mapping", required=True, help="Salesforce object and field names (JSON)")
    parser.add_argument("--report", help="write the requests and outcomes here (.json or .csv)")
    parser.add_argument("--live", action="store_true", help="send the requests (default is a dry run)")
    parser.add_argument("--dry-run", action="store_true", help="write the requests, call nothing (the default)")
    parser.add_argument("--no-readback", action="store_true", help="skip the read-back check after each write")
    args = parser.parse_args(argv)
    if args.live and args.dry_run:
        parser.error("--live and --dry-run contradict each other")

    try:
        mapping = load_mapping(args.mapping)
        if args.live and mapping.example:
            raise SalesforceError("the mapping still carries placeholder names ('_example'); "
                                  "supply the admin's names before a live run")
        frame, dataset, batch_id = load_export(args)
        prepared = prepare(frame, mapping, dataset, batch_id)
        credentials = Credentials.from_env() if args.live else None
        client = SalesforceClient(mapping, credentials, readback=not args.no_readback)
        results = client.upsert(prepared.records, dry_run=not args.live)
    except (SalesforceError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    summary = summarize(results, prepared)
    if args.report:
        write_report(args.report, results, summary, mapping, dry_run=not args.live, prepared=prepared)
    mode = "LIVE" if args.live else "DRY RUN (no network)"
    print(f"{mode}: {summary['records']} record(s) built from {len(frame)} export row(s)")
    print(f"sent: {summary['sent']}  skipped-pending: {summary['skipped_pending']}  "
          f"failed: {summary['failed']}  read-back mismatches: {summary['readback_mismatches']}")
    if args.live:
        print(f"created: {summary['created']}  updated: {summary['updated']}  "
              f"read-back unverified: {summary['readback_unverified']}")
    if args.report:
        print(f"report: {args.report}")
    return 1 if args.live and (summary["failed"] or summary["readback_mismatches"]
                               or summary["readback_unverified"]) else 0


if __name__ == "__main__":
    sys.exit(main())
