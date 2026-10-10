"""Build a human-review queue of brand merges Stage 0a declined to apply.

Read-only proposal artifact, same contract as
`scripts/build_entity_group_review_queue.py`: reads a complaint CSV, reuses
(never edits) `src/clustering.py`, writes exactly one new CSV, and refuses to
overwrite it if it already exists. Never touches the resolver, the registry, or
any evaluation file -- this is a proposal for a human reviewer, not a decision.

**What is in this queue.** `cluster_records` applies a merge only when its
winning fuzzy score clears `wratio_floor` by more than `veto_margin` (4.0 by
default). A pair that cleared the floor by a hair is demoted from *applied* to
*proposed*: the two brands stay apart and land here. On
`data/eval/cluster_labels_v1.csv` that is 33 of the 39 wrong merges caught for 2
correct ones given up (EVAL_ARCHIVE.md, "Investigation notes -- Stage 0a merge
evidence").

**How a review comes back.** Fill `decision` with exactly `APPROVED` or
`REJECTED` (anything else, including blank, is treated as un-reviewed and the
pair stays vetoed), add `reviewer_notes`, then build the decisions file the
pipeline actually reads:

    PYTHONPATH=. .venv/bin/python scripts/build_approved_brand_merges.py \\
        --queue <this file>

`APPROVED` applies the merge on the next run despite the narrow margin;
`REJECTED` blocks it permanently, even if a future scoring change would clear
the veto on its own. A pair left un-reviewed stays vetoed indefinitely, which is
the safe direction here: a wrong merge inflates a count that supports action
against a business, a missed merge leaves the data as it already is.

A pair already decided -- in `data/reference/approved_brand_merges.csv` or in the
reviewer app's store (`--store`) -- is not queued again.

Rows are sorted by `margin` ascending -- the merges the algorithm was least
confident about come first, so a reviewer who works top-down spends their
attention where it is worth most.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_brand_merge_review_queue.py \\
        --input data/eval/cluster_labels_v1.csv
"""

import argparse
import csv
import hashlib
import sys
from datetime import date
from pathlib import Path

from src.brand_merge_decisions import combine_decisions, load_merge_decisions, undecided
from src.clustering import cluster_records

CSV_COLUMNS = [
    "pair_id", "stem_a", "stem_b", "would_have_joined", "margin", "max_score",
    "ratio", "token_sort", "compact_sim", "wratio", "shared_distinctive",
    "address_relation", "stem_a_record_count", "stem_b_record_count",
    "example_names_a", "example_names_b", "reason", "decision", "reviewer_notes",
]


def load_records(path: Path) -> list[dict]:
    """Same input contract as scripts/diagnose_merge_evidence.py."""
    rows = list(csv.DictReader(path.open()))
    records = []
    for idx, row in enumerate(rows):
        rid = row.get("row_id") or row.get("complaint_id") or str(idx)
        name = row.get("entered_name") or row.get("entered_business_name") or ""
        records.append({
            **row,
            "row_id": str(rid),
            "entered_name": str(name or ""),
            "entered_address": str(row.get("entered_address", "") or ""),
        })
    return records


def build_rows(pending: list[dict], results: list[dict]) -> list[dict]:
    """One queue row per proposed pair, with the raw names a reviewer needs.

    A stem is an algorithmic artifact ("MARIAS CAFE"); nobody can review one
    without seeing what people actually typed, so up to three example entered
    names per side travel with the row.
    """
    examples: dict[str, list[str]] = {}
    for r in results:
        seen = examples.setdefault(r["stem_name"], [])
        name = r.get("entered_name", "")
        if name and name not in seen and len(seen) < 3:
            seen.append(name)

    rows = []
    for p in sorted(pending, key=lambda p: (p["margin"], p["seed_stem"], p["cand_stem"])):
        a, b = sorted((p["seed_stem"], p["cand_stem"]))
        rows.append({
            # hashlib, not hash(): str hashing is salted per process, so hash()
            # would give the same pair a different id on every run.
            "pair_id": "MERGE_" + hashlib.sha256(
                "\x1f".join((a, b)).encode("utf-8")
            ).hexdigest()[:12],
            "stem_a": a,
            "stem_b": b,
            "would_have_joined": p["would_have_joined"],
            "margin": f"{p['margin']:.2f}",
            "max_score": f"{p['max_score']:.2f}",
            "ratio": f"{p['ratio']:.2f}",
            "token_sort": f"{p['token_sort']:.2f}",
            "compact_sim": f"{p['compact_sim']:.2f}",
            "wratio": f"{p['wratio']:.2f}",
            "shared_distinctive": " | ".join(p["shared_distinctive"]),
            "address_relation": p["address_relation"],
            "stem_a_record_count": p["seed_record_count"] if p["seed_stem"] == a else p["cand_record_count"],
            "stem_b_record_count": p["cand_record_count"] if p["seed_stem"] == a else p["seed_record_count"],
            "example_names_a": " | ".join(examples.get(a, [])),
            "example_names_b": " | ".join(examples.get(b, [])),
            "reason": p["reason"],
            "decision": "",
            "reviewer_notes": "",
        })
    return rows


def decided_pairs(store_path: str | None) -> dict:
    """Pairs a reviewer has already answered: the approved-merges CSV, plus the
    reviewer app's store when `store_path` exists. Without this the queue
    offers back every pair already decided."""
    from src.store import Store

    decisions = load_merge_decisions()
    if store_path and Path(store_path).exists():
        store = Store(store_path)
        try:
            decisions = combine_decisions(decisions, store.brand_merge_decisions())
        finally:
            store.close()
    return decisions


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None,
                    help="default data/reference/brand_merge_review_queue_<YYYYMMDD>.csv")
    ap.add_argument("--store", default=None,
                    help="reviewer app SQLite store whose brand-merge decisions are "
                         "also skipped (default: OAG_STORE_PATH or output/oag.sqlite, "
                         "when it exists)")
    args = ap.parse_args()
    if args.store is None:
        from src.service import store_path
        args.store = store_path()

    out = args.out or (Path("data/reference")
                       / f"brand_merge_review_queue_{date.today():%Y%m%d}.csv")
    if out.exists():
        sys.exit(f"refusing to overwrite {out}: a reviewed queue is not regenerable "
                 f"scratch. Move or delete it first if you really mean to rebuild.")

    records = load_records(args.input)
    decisions = decided_pairs(args.store)
    pending: list[dict] = []
    results = cluster_records(records, merge_decisions=decisions, pending_merges=pending)
    # A rejected pair is reported by the veto as pending; it is decided, so it
    # is not queued again.
    pending = undecided(pending, decisions)
    rows = build_rows(pending, results)

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)

    distinct = len({(r["stem_a"], r["stem_b"]) for r in rows})
    print(f"{args.input}: {len(records)} rows -> {len(rows)} proposed merges "
          f"({distinct} distinct pairs) -> {out}")
    print(f"  narrowest margin {rows[0]['margin'] if rows else 'n/a'}, "
          f"widest {rows[-1]['margin'] if rows else 'n/a'}")
    print("  fill `decision` with APPROVED or REJECTED, then run "
          "scripts/build_approved_brand_merges.py")


if __name__ == "__main__":
    main()
