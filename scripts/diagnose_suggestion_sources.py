"""Compare the reviewer app's two suggestion sources on rows the pipeline held back.

Serves the reviewer-app layout question: `app.py` renders name-fuzzy runner-ups
(`alt_*`, "Other possible matches") above address-aware branch suggestions
(`sugg_*`, collapsed behind an expander in the queue). That ordering encodes a
claim about which source a reviewer should read first. This script measures the
claim.

This is a **diagnostic, not a scorer**: it computes no metric that belongs in
the scoreboard, edits nothing, and reads the Tier B label file only to ask which
suggestion was right. Tier A stays with scripts/eval_against_labels.py; Tier B
stays with scripts/score_clusters.py.

Population: `data/eval/cluster_labels_v1.csv` (Tier B, 1,605 rows). It is the
only label set carrying a truth entity id for rows the pipeline *declines* to
resolve. Tier A cannot serve here -- it passes 251/251, so every Tier A row that
reaches REVIEW is *labelled* REVIEW with a blank expected id, and a suggestion
on it has nothing to be scored against.

Two caveats that belong with any number this prints:
  - 93% of Tier B is `registry_derived`, whose names are professionally entered
    and therefore cleaner than complaint text. Name-fuzzy is flattered by that.
  - Coverage is the address signal's weakness, and this reports it: the
    address-aware source stays silent on most rows. Read "offers anything at
    all" before reading any accuracy figure below it.

Usage:
    PYTHONPATH=. .venv/bin/python -u scripts/diagnose_suggestion_sources.py
"""

import sys

sys.path.insert(0, ".")  # run from repo root; same as scripts/eval_path_agreement.py
import pandas as pd

from src.pipeline import process_complaints

LABELS = "data/eval/cluster_labels_v1.csv"
REFERENCE = "data/reference/dc_businesses.csv"

# The two sources, each as (top-1 column, top-3 columns). They are deliberately
# different data -- see src/pipeline.py's NUM_ALTERNATES comment and
# src/review.py's branch_suggestions docstring -- and are never merged.
FUZZ_TOP1 = "suggested_entity_id"
FUZZ_TOPK = ["suggested_entity_id", "alt_entity_id_2", "alt_entity_id_3"]
SUGG_TOP1 = "sugg_1_entity_id"
SUGG_TOPK = ["sugg_1_entity_id", "sugg_2_entity_id", "sugg_3_entity_id"]


def _clean(value) -> str:
    return "" if pd.isna(value) else str(value).strip()


def main() -> None:
    labels = pd.read_csv(LABELS, keep_default_na=False)
    reference = pd.read_csv(REFERENCE)

    entered = labels.rename(columns={"entered_name": "entered_business_name"})[
        ["entered_business_name", "entered_address"]
    ]
    results = process_complaints(entered, reference)
    results["row_id"] = labels["row_id"].values
    merged = results.merge(
        labels[["row_id", "true_location_entity_id"]], on="row_id"
    )

    held = merged[
        (merged["confidence"].map(_clean) == "REVIEW")
        & (merged["entity_id"].map(_clean) == "")
    ]
    scorable = held[held["true_location_entity_id"].map(_clean) != ""]

    print(f"rows total                        {len(merged)}")
    print(f"held back at REVIEW, no entity_id {len(held)}")
    print(f"  of which a truth id exists      {len(scorable)}")
    print()

    tally = dict.fromkeys(
        [
            "fuzz_offered", "sugg_offered", "fuzz_hit1", "sugg_hit1",
            "fuzz_hit3", "sugg_hit3", "both_offered", "both_hit1",
            "only_sugg_hit1", "only_fuzz_hit1",
        ],
        0,
    )

    for row in scorable.to_dict("records"):
        truth = _clean(row["true_location_entity_id"])
        fuzz_top, sugg_top = _clean(row.get(FUZZ_TOP1)), _clean(row.get(SUGG_TOP1))
        fuzz_k = [v for v in (_clean(row.get(c)) for c in FUZZ_TOPK) if v]
        sugg_k = [v for v in (_clean(row.get(c)) for c in SUGG_TOPK) if v]

        fuzz_right = bool(fuzz_top) and fuzz_top == truth
        sugg_right = bool(sugg_top) and sugg_top == truth

        tally["fuzz_offered"] += bool(fuzz_k)
        tally["sugg_offered"] += bool(sugg_k)
        tally["fuzz_hit1"] += fuzz_right
        tally["sugg_hit1"] += sugg_right
        tally["fuzz_hit3"] += truth in fuzz_k
        tally["sugg_hit3"] += truth in sugg_k

        if fuzz_k and sugg_k:
            tally["both_offered"] += 1
            tally["both_hit1"] += fuzz_right and sugg_right
            tally["only_sugg_hit1"] += sugg_right and not fuzz_right
            tally["only_fuzz_hit1"] += fuzz_right and not sugg_right

    total = len(scorable)
    pct = lambda key: f"{100 * tally[key] / total:5.1f}%" if total else "  n/a"

    print(f"{'':34s} {'name-fuzzy':>12s} {'address-aware':>14s}")
    print(f"{'offers anything at all':34s} {tally['fuzz_offered']:12d} {tally['sugg_offered']:14d}")
    print(f"{'top-1 is the truth':34s} {tally['fuzz_hit1']:12d} {tally['sugg_hit1']:14d}")
    print(f"{'  as % of scorable held-back rows':34s} {pct('fuzz_hit1'):>12s} {pct('sugg_hit1'):>14s}")
    print(f"{'truth anywhere in its top 3':34s} {tally['fuzz_hit3']:12d} {tally['sugg_hit3']:14d}")
    print()
    print(f"rows where both offered something   {tally['both_offered']}")
    print(f"  both top-1 correct                {tally['both_hit1']}")
    print(f"  ONLY address-aware correct        {tally['only_sugg_hit1']}")
    print(f"  ONLY name-fuzzy correct           {tally['only_fuzz_hit1']}")


if __name__ == "__main__":
    main()
