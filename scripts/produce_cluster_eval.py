"""Produce the clustered-pipeline CSV consumed by the frozen Tier-B scorer.

Usage:
    PYTHONPATH=. .venv/bin/python -m scripts.produce_cluster_eval \
        --output /tmp/oag-tier-b.csv

The input is the frozen Tier-B label surface. Truth columns are used only to
identify and validate rows; they are never passed to the pipeline or copied to
the prediction file. The output schema is exactly what score_clusters.py reads.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pandas as pd

from src.pipeline import process_complaints_clustered


DEFAULT_INPUT = Path("data/eval/cluster_labels_v1.csv")
DEFAULT_REFERENCE = Path("data/reference/dc_businesses.csv")
OUTPUT_COLUMNS = ["row_id", "brand_cluster", "sub_cluster", "entity_id"]
REQUIRED_INPUT_COLUMNS = ["row_id", "entered_name", "entered_address"]


def _validate_input(labels: pd.DataFrame, input_path: Path) -> None:
    missing = [column for column in REQUIRED_INPUT_COLUMNS if column not in labels.columns]
    if missing:
        raise ValueError(f"{input_path} is missing required column(s): {missing}")

    row_ids = labels["row_id"].fillna("").astype(str).str.strip()
    if (row_ids == "").any():
        raise ValueError(f"{input_path} contains a blank row_id")
    duplicates = sorted(row_ids[row_ids.duplicated(keep=False)].unique())
    if duplicates:
        raise ValueError(f"{input_path} contains duplicate row_id(s): {duplicates[:5]}")


def produce(
    input_path: Path,
    reference_path: Path,
    output_path: Path,
    *,
    mapping_path: str | None = None,
    brand_merge_decisions_path: str | None = None,
) -> int:
    """Run Tier B once and write a deterministic scorer-ready prediction file."""
    labels = pd.read_csv(input_path, dtype={"row_id": "string"}, keep_default_na=False)
    _validate_input(labels, input_path)

    row_ids = labels["row_id"].astype(str).str.strip()
    complaints = labels[["entered_name", "entered_address"]].rename(
        columns={"entered_name": "entered_business_name"}
    )
    # process_complaints_clustered intentionally uses the DataFrame index as
    # its stable row identifier. Preserve the frozen row_id there rather than
    # manufacturing positional ids that the scorer cannot join back to labels.
    complaints.index = row_ids
    complaints.index.name = "row_id"

    reference = pd.read_csv(reference_path)
    kwargs = {}
    if mapping_path is not None:
        kwargs["mapping_path"] = mapping_path
    if brand_merge_decisions_path is not None:
        kwargs["brand_merge_decisions_path"] = brand_merge_decisions_path
    clustered = process_complaints_clustered(complaints, reference, **kwargs)

    if len(clustered) != len(labels):
        raise RuntimeError(
            f"clustered pipeline returned {len(clustered)} rows for {len(labels)} inputs"
        )
    missing_output = [column for column in OUTPUT_COLUMNS[1:] if column not in clustered.columns]
    if missing_output:
        raise RuntimeError(f"clustered pipeline omitted output column(s): {missing_output}")
    if clustered["brand_cluster"].fillna("").astype(str).str.strip().eq("").any():
        raise RuntimeError("clustered pipeline returned a blank brand_cluster")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for position, row_id in enumerate(row_ids):
            row = clustered.iloc[position]
            entity_id = row["entity_id"]
            writer.writerow(
                {
                    "row_id": row_id,
                    "brand_cluster": str(row["brand_cluster"]),
                    "sub_cluster": str(row["sub_cluster"]),
                    "entity_id": "" if pd.isna(entity_id) else str(entity_id),
                }
            )
    return len(labels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mapping-path")
    parser.add_argument("--brand-merge-decisions-path")
    args = parser.parse_args()

    count = produce(
        args.input,
        args.reference,
        args.output,
        mapping_path=args.mapping_path,
        brand_merge_decisions_path=args.brand_merge_decisions_path,
    )
    print(f"clustered pipeline: {count} rows -> {args.output}")


if __name__ == "__main__":
    main()
