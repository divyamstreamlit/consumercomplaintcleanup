"""Print which confidence-policy rule and ceilings each Tier A category reaches.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/policy_category_map.py

One Markdown row per ``test_category``: every (rule, tier, ceilings) the
pipeline produced for that category's rows, with counts. A category that
reaches more than one rule is counted at the end; see ARCHITECTURE.md,
"Confidence policy".
"""

import argparse
import collections

import pandas as pd

from src.confidence_policy import ceiling_for, rule_for
from src.pipeline import process_complaints

TIER_A = [
    "data/synthetic/eval_dirty_cases_1.csv",
    "data/synthetic/eval_dirty_cases_2.csv",
    "data/synthetic/eval_dirty_cases_3.csv",
    "data/synthetic/adversarial_cases_codex_3_address_alternates.csv",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference", default="data/reference/dc_businesses.csv")
    args = parser.parse_args()

    reference_df = pd.read_csv(args.reference)
    by_category = collections.defaultdict(collections.Counter)
    for path in TIER_A:
        labels = pd.read_csv(path)
        complaints = labels[["complaint_id", "entered_business_name", "entered_address"]]
        result = process_complaints(complaints, reference_df)
        merged = result.merge(labels[["complaint_id", "test_category"]], on="complaint_id")
        for r in merged.itertuples():
            rule = rule_for(r.resolution_notes)
            ceilings = ",".join(ceiling_for(r.entered_address)[1])
            by_category[r.test_category][(rule.id, r.confidence, ceilings)] += 1

    print("| test_category | rule, tier [ceilings] × rows |")
    print("|---|---|")
    split = 0
    for category in sorted(by_category):
        hits = by_category[category]
        if len({rule_id for rule_id, _, _ in hits}) > 1:
            split += 1
        cells = "; ".join(
            f"{rule_id} {tier}{f' [{ceilings}]' if ceilings else ''} ×{n}"
            for (rule_id, tier, ceilings), n in sorted(hits.items())
        )
        print(f"| `{category}` | {cells} |")
    print(f"\n{len(by_category)} categories; {split} reach more than one rule.")


if __name__ == "__main__":
    main()
