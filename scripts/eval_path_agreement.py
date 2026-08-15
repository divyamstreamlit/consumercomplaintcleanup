"""Measure ROADMAP item 2's acceptance signal: **path agreement**.

Item 2 ("Cluster -> registry resolution") states its signal as: the five Tier A
eval sets driven through cluster->resolve produce the same `entity_id` per row
as the row pipeline does today, compared per row.

This is a DIFFERENT check from Tier A, and EVAL.md/ROADMAP both say so. Tier A
runs the *unchanged row pipeline* against the labels as a regression tripwire --
it says nothing about the clustered path. This script runs both paths over the
same input and compares them to each other, then uses the labels only to say
*which* path is right where they differ. Do not conflate the two.

Raw agreement rate on its own is not the interesting number: clustering
deliberately resolves one representative per sub-cluster and propagates that
result to its members, so it is *expected* to differ from per-row resolution
somewhere. What matters is whether each disagreement is the clustered path
fixing a row the row path got wrong, or breaking one it got right.

Usage:
    .venv/bin/python -u scripts/eval_path_agreement.py
    .venv/bin/python -u scripts/eval_path_agreement.py --show-rows
"""

import argparse
import sys

sys.path.insert(0, ".")  # run from repo root; same as scripts/profile_disambiguate.py
import pandas as pd

from src.pipeline import process_complaints, process_complaints_clustered

# The five Tier A sets, in the order EVAL.md lists them.
TIER_A_SETS = [
    ("eval_dirty_cases_1", "data/synthetic/eval_dirty_cases_1.csv"),
    ("eval_dirty_cases_2", "data/synthetic/eval_dirty_cases_2.csv"),
    ("eval_dirty_cases_3", "data/synthetic/eval_dirty_cases_3.csv"),
    ("adversarial_codex_3", "data/synthetic/adversarial_cases_codex_3_address_alternates.csv"),
    ("adversarial_codex_4", "data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv"),
]
REFERENCE = "data/reference/dc_businesses.csv"

INPUT_COLS = ["complaint_id", "entered_business_name", "entered_address"]


# Explicit stand-in for "this path resolved no entity". A sentinel, not None:
# pandas compares object columns element-wise, and None == None evaluates to
# False there, so leaving nulls as None silently reports every unresolved row
# as a path DISAGREEMENT. Both paths declining to resolve a row is agreement.
NO_ENTITY = "(none)"


def _norm(value):
    """Same null-normalization eval_against_labels.py uses, for comparability."""
    if value is None or value == "" or pd.isna(value):
        return NO_ENTITY
    return str(value).strip()


def compare_set(labels_df: pd.DataFrame, reference_df: pd.DataFrame) -> pd.DataFrame:
    """Run both paths over one eval set and align them per row."""
    complaints_df = labels_df[INPUT_COLS]
    row_out = process_complaints(complaints_df, reference_df)
    clu_out = process_complaints_clustered(complaints_df, reference_df)

    # Both paths preserve complaint_id and the caller's row order (see
    # process_complaints_clustered's closing comment), so align on the label
    # frame's index rather than trusting a merge to stay 1:1.
    out = pd.DataFrame({
        "complaint_id": labels_df["complaint_id"].values,
        "entered_business_name": labels_df["entered_business_name"].values,
        "expected_entity_id": labels_df["expected_entity_id"].map(_norm).values,
        "expected_outcome": labels_df["expected_outcome"].map(_norm).values,
        "row_entity_id": row_out["entity_id"].map(_norm).values,
        "clu_entity_id": clu_out["entity_id"].map(_norm).values,
        "row_confidence": row_out["confidence"].map(_norm).values,
        "clu_confidence": clu_out["confidence"].map(_norm).values,
    })
    out["entity_agree"] = out["row_entity_id"] == out["clu_entity_id"]
    out["confidence_agree"] = out["row_confidence"] == out["clu_confidence"]

    def _verdict(r):
        """On a disagreement, which path matches the label?

        Rows the labels expect to land in REVIEW/NO_MATCH have no single
        correct entity_id by definition -- eval_against_labels.py exempts them
        from its entity check for the same reason -- so they are reported
        separately rather than scored.
        """
        if r["entity_agree"]:
            return "agree"
        if r["expected_outcome"] in ("REVIEW", "NO_MATCH"):
            return "unscoreable (label expects REVIEW/NO_MATCH)"
        row_ok = r["row_entity_id"] == r["expected_entity_id"]
        clu_ok = r["clu_entity_id"] == r["expected_entity_id"]
        if clu_ok and not row_ok:
            return "clustered path CORRECT, row path wrong"
        if row_ok and not clu_ok:
            return "row path CORRECT, clustered path wrong"
        return "both wrong"

    out["verdict"] = out.apply(_verdict, axis=1)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show-rows", action="store_true",
                        help="Print every disagreeing row, not just the counts")
    args = parser.parse_args()

    reference_df = pd.read_csv(REFERENCE)
    frames = []

    print(f"{'set':<22} {'rows':>5} {'entity agree':>14} {'confidence agree':>18}")
    print("-" * 62)
    for name, path in TIER_A_SETS:
        labels_df = pd.read_csv(path)
        cmp_df = compare_set(labels_df, reference_df)
        cmp_df.insert(0, "set", name)
        frames.append(cmp_df)
        n = len(cmp_df)
        ea, ca = int(cmp_df["entity_agree"].sum()), int(cmp_df["confidence_agree"].sum())
        print(f"{name:<22} {n:>5} {ea:>7}/{n:<3} {ea / n:>5.0%} {ca:>9}/{n:<3} {ca / n:>5.0%}")

    allrows = pd.concat(frames, ignore_index=True)
    n = len(allrows)
    ea, ca = int(allrows["entity_agree"].sum()), int(allrows["confidence_agree"].sum())
    print("-" * 62)
    print(f"{'TOTAL':<22} {n:>5} {ea:>7}/{n:<3} {ea / n:>5.0%} {ca:>9}/{n:<3} {ca / n:>5.0%}")

    print("\nDisagreements by verdict:")
    verdicts = allrows[allrows["verdict"] != "agree"]["verdict"].value_counts()
    if verdicts.empty:
        print("  none -- the two paths agree on entity_id for every row")
    for v, c in verdicts.items():
        print(f"  {c:>3}  {v}")

    if args.show_rows and len(allrows) - ea:
        print("\nDisagreeing rows:")
        cols = ["set", "complaint_id", "entered_business_name", "expected_entity_id",
                "row_entity_id", "clu_entity_id", "row_confidence", "clu_confidence", "verdict"]
        print(allrows[~allrows["entity_agree"]][cols].to_string(index=False))

    conf_only = allrows[allrows["entity_agree"] & ~allrows["confidence_agree"]]
    if len(conf_only):
        print(f"\nSame entity_id, different confidence ({len(conf_only)} rows):")
        print(conf_only.groupby(["row_confidence", "clu_confidence"]).size().to_string())


if __name__ == "__main__":
    main()
