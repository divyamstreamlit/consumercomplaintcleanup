"""Reference baselines for Tier B, so a clustering score has something to mean.

These are not clustering algorithms and are not TASK_B. They are the trivial
things a clusterer must beat, kept in the repository because the alternative is
a scoreboard full of percentages nobody can place. Four of them:

    oracle    the labels themselves — every metric ideal. If this does not
              score perfectly, the scorer is broken, not the clusterer.
    none      every row its own cluster. Perfect wrong-merge rate, zero value.
    all       one cluster. Perfect missed-merge rate, catastrophic count.
    stem      normalized name minus store numbers and corporate suffixes,
              matched exactly. A real but dumb rule, and **the bar**: it scores
              0% wrong-merge / 14.90% missed-merge / 95.90% count-exact.

The `stem` number is the one that matters. A clusterer landing near it has
demonstrated nothing that strip-the-suffixes-and-exact-match does not already
do; the interesting question is the residual, which is punctuation variants
(MCDONALD'S vs MCDONALDS), sub-brand qualifiers (CAVA vs CAVA MEZZE GRILL) and
the brand-only rows.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/baseline_clusters.py --which stem \
        --out output/baseline_stem.csv
    PYTHONPATH=. .venv/bin/python scripts/score_clusters.py \
        --clusters output/baseline_stem.csv
"""

import argparse
import csv
import re
from pathlib import Path

from src.clean_names import normalize_name

LABELS = Path("data/eval/cluster_labels_v1.csv")

# Same set build_cluster_labels.py uses, repeated rather than imported: this
# baseline exists to be an *independent* reference point, and a shared constant
# would quietly couple the bar to the thing it is a bar for.
_SUFFIXES = {
    "INC", "LLC", "LLP", "LP", "CO", "CORP", "CORPORATION", "COMPANY",
    "INCORPORATED", "LTD", "PC", "PLLC", "USA", "STORE", "STORES", "PHARMACY",
}


def _stem(name: str) -> str:
    normalized = re.sub(r"^THE ", "", normalize_name(name))
    tokens = [t for t in normalized.split() if not re.search(r"\d", t)]
    tokens = [t for t in tokens if t not in _SUFFIXES]
    # Falling back to the full name keeps all-numeric names ("7 11 22639B")
    # apart rather than collapsing them into one empty-string cluster.
    return " ".join(tokens) or normalized


def build(which: str, row: dict) -> dict:
    row_id = row["row_id"]
    entity = row["true_location_entity_id"]
    if which == "oracle":
        return {"row_id": row_id, "brand_cluster": row["true_brand_id"],
                "sub_cluster": entity or "UNKNOWN", "entity_id": entity}
    if which == "none":
        return {"row_id": row_id, "brand_cluster": row_id,
                "sub_cluster": row_id, "entity_id": entity}
    if which == "all":
        return {"row_id": row_id, "brand_cluster": "C1",
                "sub_cluster": "C1", "entity_id": entity}
    stem = _stem(row["entered_name"])
    address = row["entered_address"]
    return {
        "row_id": row_id,
        "brand_cluster": stem,
        "sub_cluster": f"{stem}|{address}" if address else "UNKNOWN",
        "entity_id": entity,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--which", choices=["oracle", "none", "all", "stem"], default="stem")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    rows = list(csv.DictReader(LABELS.open()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "brand_cluster", "sub_cluster", "entity_id"])
        w.writeheader()
        for row in rows:
            w.writerow(build(args.which, row))
    print(f"{args.which}: {len(rows)} rows -> {args.out}")


if __name__ == "__main__":
    main()
