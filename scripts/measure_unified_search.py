"""Measure the opt-in unified search against the storefront-only pipeline.

    PYTHONPATH=. .venv/bin/python scripts/measure_unified_search.py [--tier-b] [--office-names PATH]

Runs every Tier A suite, the tenant cases and the path-agreement sets twice,
once with OAG_UNIFIED_SEARCH unset and once with it set to 1, and prints:

  - Tier A pass counts per suite, from the unchanged scorer, for each mode
  - every row whose entity, confidence or note moved when the switch went on
  - tenant cases: the storefront-only outcome buckets for each mode
  - path agreement between the row path and the clustered path, for each mode
  - lane statistics for the switch-on run: how often the top candidate sits in
    a different lane than routing alone would pick
  - with --tier-b, the clustering metrics for each mode, then the Tier B rows
    that moved and their lane statistics (about ten minutes in all)

It writes nothing and changes no label file. With the switch off, a row has
no `unified_*` column, so "top candidate changed lanes" is zero by definition;
the figures it prints for the switch-on run are the ones to read.
"""
import argparse
import json
import os
import sys

import pandas as pd

sys.path.insert(0, ".")
from scripts import eval_path_agreement  # noqa: E402
from scripts.diagnose_tenant_cases import CASES_PATH, q1_bucket, run_q1  # noqa: E402
from scripts.eval_against_labels import evaluate  # noqa: E402
from scripts.eval_row import REFERENCE, load_targets, run_tier_b  # noqa: E402
from src.config import UNIFIED_SEARCH_ENV  # noqa: E402
from src.pipeline import process_complaints_clustered  # noqa: E402

CODEX_4 = "data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv"
TIER_B_LABELS = "data/eval/cluster_labels_v1.csv"
DECISION_COLUMNS = ["entity_id", "confidence", "resolution_notes"]


def _set_mode(on: bool) -> None:
    if on:
        os.environ[UNIFIED_SEARCH_ENV] = "1"
    else:
        os.environ.pop(UNIFIED_SEARCH_ENV, None)


def _blank(value) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)


def lane_stats(frame: pd.DataFrame) -> dict:
    """Counts over a switch-on result that carries the `unified_*` columns."""
    stats = dict(rows=len(frame), housing_listed=0, top_off_routing=0, named_top_off_routing=0,
                 top_housing=0, contested=0, nickname_rows=0, decided_not_on_top=0)
    for row in frame.itertuples(index=False):
        cands = json.loads(row.unified_candidates)
        stats["housing_listed"] += any(c["lane"] == "housing" for c in cands)
        stats["top_housing"] += row.unified_top_lane == "housing"
        stats["contested"] += bool(row.unified_contested)
        stats["nickname_rows"] += bool(row.unified_nickname_hits)
        if cands and row.unified_top_lane != row.unified_routed_lane:
            stats["top_off_routing"] += 1
            stats["named_top_off_routing"] += cands[0]["name_class"] >= 1
        decided = [c for c in cands if c["decided"]]
        if decided and cands[0]["id"] != decided[0]["id"]:
            stats["decided_not_on_top"] += 1
    return stats


def moved_rows(off: pd.DataFrame, on: pd.DataFrame, key: str) -> list[str]:
    merged = off[[key] + DECISION_COLUMNS].merge(on[[key] + DECISION_COLUMNS], on=key, suffixes=("_off", "_on"))
    moved = []
    for r in merged.to_dict("records"):
        changes = [
            f"{col} {_blank(r[col + '_off']) or 'none'}→{_blank(r[col + '_on']) or 'none'}"
            for col in DECISION_COLUMNS
            if _blank(r[col + "_off"]) != _blank(r[col + "_on"])
        ]
        if changes:
            moved.append(f"{r[key]}: " + "; ".join(changes))
    return moved


def tier_a_modes(reference: pd.DataFrame, paths: list[str]) -> dict:
    """suite -> (off frame, on frame), each from the unchanged scorer."""
    out = {}
    for path in paths:
        labels = pd.read_csv(path)
        _set_mode(False)
        off = evaluate(labels, reference)
        _set_mode(True)
        on = evaluate(labels, reference)
        out[os.path.splitext(os.path.basename(path))[0]] = (off, on)
    _set_mode(False)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tier-b", action="store_true", help="also run Tier B in both modes")
    parser.add_argument("--office-names", help="office name list to use instead of the default path")
    parser.add_argument("--reference", default=REFERENCE)
    args = parser.parse_args()
    if args.office_names:
        import src.unified_search as unified

        default_loader = unified.load_office_names
        unified.load_office_names = lambda path=args.office_names: default_loader(path)

    reference = pd.read_csv(args.reference, dtype={"zip": str})
    targets = load_targets()
    paths = list(targets["tier_a"]) + [CODEX_4]

    print("== Tier A (unchanged scorer), switch off vs on ==")
    suites = tier_a_modes(reference, paths)
    all_on = []
    for suite, (off, on) in suites.items():
        counted = "" if suite != "adversarial_cases_codex_4_address_alternates_50" else "  (not counted: duplicates codex_3)"
        print(f"{suite:62s} off {int(off['pass'].sum())}/{len(off)}  on {int(on['pass'].sum())}/{len(on)}{counted}")
        moved = moved_rows(off, on, "complaint_id")
        for line in moved:
            print(f"    moved  {line}")
        all_on.append(on)
    stats = lane_stats(pd.concat(all_on, ignore_index=True))
    print("\nLane statistics, Tier A suites with the switch on:", stats)

    print("\n== Tenant cases (storefront buckets, then lane statistics) ==")
    cases = pd.read_csv(CASES_PATH, keep_default_na=False)
    _set_mode(False)
    tenant_off = run_q1(cases, reference)
    _set_mode(True)
    tenant_on = run_q1(cases, reference)
    _set_mode(False)
    for label, frame in (("off", tenant_off), ("on", tenant_on)):
        buckets = pd.Series([q1_bucket(r["confidence"], r["entity_id"]) for _, r in frame.iterrows()]).value_counts()
        print(f"  {label}: {buckets.to_dict()}")
    for line in moved_rows(tenant_off, tenant_on, "complaint_id"):
        print(f"    moved  {line}")
    print("  switch-on lane statistics:", lane_stats(tenant_on))

    print("\n== Path agreement (row path vs clustered path) ==")
    for mode in (False, True):
        _set_mode(mode)
        frames = [eval_path_agreement.compare_set(pd.read_csv(p), reference)
                  for _, p in eval_path_agreement.TIER_A_SETS]
        merged = pd.concat(frames, ignore_index=True)
        print(f"  {'on ' if mode else 'off'}: entity agree {int(merged['entity_agree'].sum())}/{len(merged)}  "
              f"confidence agree {int(merged['confidence_agree'].sum())}/{len(merged)}")
    _set_mode(False)

    if args.tier_b:
        print("\n== Tier B (scorer) ==")
        for mode in (False, True):
            _set_mode(mode)
            print(f"  {'on ' if mode else 'off'}: {run_tier_b()}")
        _set_mode(False)
        print("\n== Tier B inputs, clustered path, rows that moved and lane statistics ==")
        labels = pd.read_csv(TIER_B_LABELS, dtype={"row_id": "string"}, keep_default_na=False)
        complaints = labels[["entered_name", "entered_address"]].rename(columns={"entered_name": "entered_business_name"})
        complaints.index = labels["row_id"].astype(str).str.strip()
        complaints.index.name = "row_id"
        _set_mode(False)
        off = process_complaints_clustered(complaints, reference)
        _set_mode(True)
        on = process_complaints_clustered(complaints, reference)
        _set_mode(False)
        moved = moved_rows(off.reset_index(), on.reset_index(), "row_id")
        print(f"  rows {len(on)}, moved {len(moved)}")
        for line in moved[:12]:
            print(f"    moved  {line}")
        print("  switch-on lane statistics:", lane_stats(on))
    return 0


if __name__ == "__main__":
    sys.exit(main())
