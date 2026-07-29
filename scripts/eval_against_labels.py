"""Run the pipeline against a labeled evaluation CSV and report pass/fail.

Usage:
    .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/<file>.csv

Expects the labels CSV to follow data/synthetic/EVAL_CSV_SPEC.md: columns
complaint_id, entered_business_name, entered_address, expected_entity_id,
expected_outcome, test_category, with expected_entity_id values drawn from
the real data/reference/dc_businesses.csv registry.
"""

import argparse

import pandas as pd

from src.pipeline import enhance_with_embeddings, process_complaints


def _norm(value):
    if pd.isna(value) or value == "":
        return None
    return str(value).strip()


def evaluate(
    labels_df: pd.DataFrame, reference_df: pd.DataFrame, use_embeddings: bool = False
) -> pd.DataFrame:
    complaints_df = labels_df[["complaint_id", "entered_business_name", "entered_address"]]
    result = process_complaints(complaints_df, reference_df)
    # Off by default so the headline number stays the deterministic baseline.
    # The Foursquare pass is deliberately still not wired in here — it spends a
    # metered quota and needs a live key, so it stays a manual step.
    if use_embeddings:
        result = enhance_with_embeddings(result, reference_df)

    merged = result.merge(labels_df, on="complaint_id", suffixes=("", "_expected"))

    def _entity_match(r):
        # When the expected outcome is REVIEW/NO_MATCH there's no single
        # "correct" entity by definition (that's the whole point of those
        # outcomes) — so only judge entity_id on rows expected to resolve.
        if _norm(r["expected_outcome"]) in ("REVIEW", "NO_MATCH"):
            return True
        return _norm(r["entity_id"]) == _norm(r["expected_entity_id"])

    merged["entity_match"] = merged.apply(_entity_match, axis=1)
    merged["outcome_match"] = merged.apply(
        lambda r: _norm(r["confidence"]) == _norm(r["expected_outcome"]), axis=1
    )
    merged["pass"] = merged["entity_match"] & merged["outcome_match"]
    return merged


def main():
    parser = argparse.ArgumentParser(description="Evaluate the pipeline against labeled test cases.")
    parser.add_argument("--labels", required=True, help="Path to the labeled eval CSV")
    parser.add_argument(
        "--reference",
        default="data/reference/dc_businesses.csv",
        help="Path to the reference business-registry CSV",
    )
    parser.add_argument(
        "--use-embeddings",
        action="store_true",
        help="Also run the local embedding pass (src/embedding_resolve.py) on REVIEW/NO_MATCH rows",
    )
    args = parser.parse_args()

    labels_df = pd.read_csv(args.labels)
    reference_df = pd.read_csv(args.reference)

    merged = evaluate(labels_df, reference_df, use_embeddings=args.use_embeddings)

    total = len(merged)
    passed = int(merged["pass"].sum())
    print(f"Overall: {passed}/{total} passed ({passed / total:.0%})\n")

    if "test_category" in merged.columns:
        by_category = (
            merged.groupby("test_category")["pass"]
            .agg(["sum", "count"])
            .rename(columns={"sum": "passed", "count": "total"})
        )
        by_category["rate"] = (by_category["passed"] / by_category["total"]).map("{:.0%}".format)
        print("By test_category:")
        print(by_category.to_string())
        print()

    failures = merged[~merged["pass"]]
    if len(failures):
        print(f"Failures ({len(failures)}):")
        cols = [
            "complaint_id",
            "entered_business_name",
            "entered_address",
            "expected_entity_id",
            "entity_id",
            "expected_outcome",
            "confidence",
            "test_category",
        ]
        cols = [c for c in cols if c in failures.columns]
        print(failures[cols].to_string(index=False))


if __name__ == "__main__":
    main()
