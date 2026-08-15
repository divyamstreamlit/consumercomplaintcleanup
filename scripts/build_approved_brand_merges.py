"""Build the brand-merge decisions file from a reviewed queue.

Read-only downstream artifact, same contract as
`scripts/build_approved_entity_group_mapping.py`: reads only the reviewed queue,
writes exactly one new CSV, refuses to overwrite it if it already exists, and
never touches the resolver, the registry, or the queue itself.

Only rows whose `decision` is exactly `APPROVED` or `REJECTED` are carried
through. Every other value -- blank, lowercase, a typo, a reviewer's prose -- is
excluded and reported, never guessed at. An un-reviewed pair stays vetoed, so
excluding it is the conservative outcome and needs no special handling.

The output is what `src/brand_merge_decisions.py` loads and Stage 0a consults:

    APPROVED   apply the merge on the next run despite its narrow margin
    REJECTED   never apply it, even if a future scoring change would clear
               the veto on its own

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_approved_brand_merges.py \\
        --queue data/reference/brand_merge_review_queue_20260815.csv
"""

import argparse
import csv
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from src.brand_merge_decisions import DEFAULT_DECISIONS_PATH, VALID_DECISIONS, merge_key

OUTPUT_COLUMNS = [
    "stem_a", "stem_b", "decision", "reviewer_notes", "decided_at_build",
    "pair_id", "margin", "address_relation",
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queue", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=Path(DEFAULT_DECISIONS_PATH))
    args = ap.parse_args()

    if args.out.exists():
        sys.exit(f"refusing to overwrite {args.out}: it encodes reviewer decisions "
                 f"already in force. Move or delete it first if you really mean to "
                 f"rebuild.")

    rows = list(csv.DictReader(args.queue.open()))
    stamp = f"{date.today():%Y-%m-%d}"

    kept, excluded, seen = [], Counter(), {}
    for row in rows:
        decision = (row.get("decision") or "").strip()
        stem_a = (row.get("stem_a") or "").strip()
        stem_b = (row.get("stem_b") or "").strip()

        if decision not in VALID_DECISIONS:
            excluded[decision or "(blank — un-reviewed)"] += 1
            continue
        if not stem_a or not stem_b:
            excluded["(blank stem)"] += 1
            continue

        # The loader fails closed on a pair carrying two decisions, so catch it
        # here where the reviewer can still be told which row to fix.
        key = merge_key(stem_a, stem_b)
        if key in seen and seen[key] != decision:
            sys.exit(f"conflict: {sorted(key)} is marked both {seen[key]} and "
                     f"{decision} in {args.queue}. Resolve it in the queue and "
                     f"re-run.")
        seen[key] = decision

        kept.append({
            "stem_a": stem_a,
            "stem_b": stem_b,
            "decision": decision,
            "reviewer_notes": row.get("reviewer_notes", ""),
            "decided_at_build": stamp,
            "pair_id": row.get("pair_id", ""),
            "margin": row.get("margin", ""),
            "address_relation": row.get("address_relation", ""),
        })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS)
        w.writeheader()
        w.writerows(sorted(kept, key=lambda r: (r["stem_a"], r["stem_b"])))

    counts = Counter(r["decision"] for r in kept)
    print(f"{args.queue}: {len(rows)} queue rows -> {len(kept)} decisions -> {args.out}")
    print(f"  APPROVED {counts['APPROVED']}, REJECTED {counts['REJECTED']}")
    if excluded:
        print("  excluded (left vetoed):")
        for value, n in excluded.most_common():
            print(f"    {value:<32} {n:>5}")


if __name__ == "__main__":
    main()
