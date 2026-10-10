"""Pins for Stage 0a's narrow-margin merge veto and its review loop.

The veto is the first thing in this pipeline that declines a merge the scorer
would have made, so the tests that matter are the ones proving it declines the
*right* ones and that a reviewer can get a declined merge back.

Threshold provenance: 4.0 is not tuned here. It was measured against the frozen
Tier B labels (EVAL_ARCHIVE.md, "Investigation notes -- Stage 0a merge evidence") --
33 of 39 wrong admissions caught, 2 of 72 correct ones given up. Changing it is
an evaluation question, not a unit-test question.
"""

import csv
import warnings
from pathlib import Path

import pytest

from src.brand_merge_decisions import (
    BrandMergeDecisionsLoadWarning,
    load_merge_decisions,
    merge_key,
)
from src.clustering import cluster_records


def _brands(results: list[dict]) -> dict[str, str]:
    return {r["row_id"]: r["brand_cluster"] for r in results}


# STARBUCKS COFFEE / STARBUCKS CAFE: a shared-distinctive-token pair at
# different addresses, margin about 1.67 -- inside the veto. It replaced
# HAKI/HARIKA CONSULTING when the admission guard began rejecting that pair
# before it reached the veto; this pair is admitted by the guard (it shares
# STARBUCKS), so it still exercises the veto and review loop.
HAKI = [
    {"row_id": "1", "entered_name": "Starbucks Coffee", "entered_address": "1200 14th St NW"},
    {"row_id": "2", "entered_name": "Starbucks Cafe", "entered_address": "800 Rhode Island Ave NE"},
]

# STARBUCKS: a correct merge, max score 90.0, margin 5.0 -- outside the veto.
STARBUCKS = [
    {"row_id": "1", "entered_name": "Starbucks", "entered_address": "1200 14th St NW"},
    {"row_id": "2", "entered_name": "Starbucks", "entered_address": "1200 14th St NW"},
    {"row_id": "3", "entered_name": "Starbucks Coffee", "entered_address": "800 Rhode Island Ave NE"},
]


def test_narrow_margin_merge_is_vetoed_and_queued():
    pending = []
    results = cluster_records(HAKI, pending_merges=pending)
    brands = _brands(results)

    assert brands["1"] != brands["2"], "a narrow margin should not auto-merge"
    assert len(pending) == 1
    p = pending[0]
    assert {p["seed_stem"], p["cand_stem"]} == {"STARBUCKS COFFEE", "STARBUCKS CAFE"}
    assert p["margin"] == pytest.approx(1.67, abs=0.01)
    assert p["reason"] == "low_margin"
    assert p["address_relation"] == "conflict"
    # The proposal records what it would have done, so a reviewer approving it
    # knows which cluster absorbs which.
    assert p["would_have_joined"].startswith("BRAND_")


def test_wide_margin_merge_still_applies():
    """The veto must not swallow ordinary correct merges."""
    pending = []
    results = cluster_records(STARBUCKS, pending_merges=pending)
    brands = _brands(results)

    assert brands["1"] == brands["2"] == brands["3"], "margin 5.0 should still merge"
    assert pending == []


def test_veto_disabled_restores_pre_veto_behavior():
    with_veto = cluster_records(HAKI)
    without = cluster_records(HAKI, veto_margin=None)
    assert _brands(with_veto)["1"] != _brands(with_veto)["2"]
    assert _brands(without)["1"] == _brands(without)["2"]


def test_approved_decision_applies_the_vetoed_merge():
    decisions = {merge_key("STARBUCKS COFFEE", "STARBUCKS CAFE"): "APPROVED"}
    pending = []
    results = cluster_records(HAKI, merge_decisions=decisions, pending_merges=pending)

    assert _brands(results)["1"] == _brands(results)["2"], "APPROVED should merge"
    assert pending == [], "an approved pair is no longer pending"


def test_rejected_decision_blocks_a_merge_the_veto_would_have_allowed():
    """REJECTED outranks the margin, so a reviewer's no is permanent."""
    decisions = {merge_key("STARBUCKS", "STARBUCKS COFFEE"): "REJECTED"}
    pending = []
    results = cluster_records(STARBUCKS, merge_decisions=decisions, pending_merges=pending)

    brands = _brands(results)
    assert brands["1"] != brands["3"]
    assert len(pending) == 1
    assert pending[0]["reason"] == "reviewer_rejected"


def test_decision_key_is_order_independent():
    """Seed/candidate order flips with corpus frequency; the key must not."""
    assert merge_key("A", "B") == merge_key("B", "A")
    decisions = {merge_key("STARBUCKS CAFE", "STARBUCKS COFFEE"): "APPROVED"}
    assert _brands(cluster_records(HAKI, merge_decisions=decisions))["1"] == \
           _brands(cluster_records(HAKI, merge_decisions=decisions))["2"]


def test_pending_merges_is_deterministic():
    a, b = [], []
    cluster_records(HAKI, pending_merges=a)
    cluster_records(HAKI, pending_merges=b)
    assert a == b


# --- the decisions loader ----------------------------------------------------

def _write(tmp_path: Path, rows: list[dict], columns=None) -> str:
    columns = columns or ["stem_a", "stem_b", "decision", "reviewer_notes", "decided_at_build"]
    path = tmp_path / "decisions.csv"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        # Restricted to `columns` so the missing-column case can write a file
        # that genuinely lacks them.
        w.writerows([{k: r[k] for k in columns if k in r} for r in rows])
    return str(path)


def _row(a="A", b="B", decision="APPROVED"):
    return {"stem_a": a, "stem_b": b, "decision": decision,
            "reviewer_notes": "", "decided_at_build": "2026-08-15"}


def test_missing_decisions_file_is_silent_and_empty():
    """"Nothing reviewed yet" is the normal state, not a fault to warn about."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert load_merge_decisions("/nonexistent/approved_brand_merges.csv") == {}


def test_wellformed_decisions_load(tmp_path):
    path = _write(tmp_path, [_row("STARBUCKS COFFEE", "STARBUCKS CAFE", "APPROVED"),
                             _row("X", "Y", "REJECTED")])
    loaded = load_merge_decisions(path)
    assert loaded[merge_key("STARBUCKS CAFE", "STARBUCKS COFFEE")] == "APPROVED"
    assert loaded[merge_key("Y", "X")] == "REJECTED"


def test_empty_but_wellformed_file_is_valid(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert load_merge_decisions(_write(tmp_path, [])) == {}


@pytest.mark.parametrize("rows,columns", [
    ([_row(decision="approved")], None),                    # wrong case
    ([_row(decision="")], None),                            # un-reviewed
    ([_row(decision="MAYBE")], None),                       # unrecognised
    ([_row(a="")], None),                                   # blank stem
    ([_row()], ["stem_a", "stem_b", "decision"]),           # missing columns
    ([_row(decision="APPROVED"), _row(decision="REJECTED")],  # conflicting pair
     None),
])
def test_loader_fails_closed_never_partially(tmp_path, rows, columns):
    """Any defect disables every decision, rather than applying the good rows.

    A half-applied decisions file would merge on unreviewed evidence, which is
    the exact failure the veto exists to prevent.
    """
    path = _write(tmp_path, rows, columns)
    with pytest.warns(BrandMergeDecisionsLoadWarning):
        assert load_merge_decisions(path) == {}


def test_duplicate_row_with_the_same_decision_is_not_a_conflict(tmp_path):
    path = _write(tmp_path, [_row(decision="APPROVED"), _row(decision="APPROVED")])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert load_merge_decisions(path) == {merge_key("A", "B"): "APPROVED"}


def test_unreadable_decisions_leave_every_merge_vetoed(tmp_path):
    """The fail-closed path must land on 'stay apart', not 'merge anyway'."""
    path = _write(tmp_path, [_row("STARBUCKS COFFEE", "STARBUCKS CAFE", "yes please")])
    with pytest.warns(BrandMergeDecisionsLoadWarning):
        decisions = load_merge_decisions(path)
    results = cluster_records(HAKI, merge_decisions=decisions)
    assert _brands(results)["1"] != _brands(results)["2"]


# Two wide-margin wrong merges from the Tier B labels, which the margin veto
# cannot see. Each is proposed instead, with its own reason.
ARAMARK = [
    {"row_id": "1", "entered_name": "STAND 201- ARAMARK ENTERTAINMENT", "entered_address": "601 F ST NW UNIT 201"},
    {"row_id": "2", "entered_name": "ARAMARK ENTERTAINMENT, LLC", "entered_address": "601 F ST NW STE"},
]

EL_CAMINO = [
    {"row_id": "1", "entered_name": "El Camino DC", "entered_address": "108 RHODE ISLAND AVE NW"},
    {"row_id": "2", "entered_name": "EL CAMINO LLC", "entered_address": "108 RHODE ISLAND AVE NW"},
]

# SUBWAY: a correct merge across a place word, kept because SUBWAY is a chain.
SUBWAY = [
    {"row_id": "1", "entered_name": "Subway", "entered_address": "1200 14th St NW"},
    {"row_id": "2", "entered_name": "Subway", "entered_address": "800 Rhode Island Ave NE"},
    {"row_id": "3", "entered_name": "Subway DC", "entered_address": "500 H St NE"},
]


def test_containment_not_at_name_start_is_proposed():
    pending = []
    brands = _brands(cluster_records(ARAMARK, pending_merges=pending))

    assert brands["1"] != brands["2"]
    assert [p["reason"] for p in pending] == ["containment_not_prefix"]
    assert pending[0]["margin"] == 5.0


def test_location_qualifier_between_single_locations_is_proposed():
    pending = []
    brands = _brands(cluster_records(EL_CAMINO, pending_merges=pending))

    assert brands["1"] != brands["2"]
    assert [p["reason"] for p in pending] == ["location_qualifier_only"]
    assert pending[0]["address_relation"] == "compatible"


def test_location_qualifier_on_a_chain_still_merges():
    pending = []
    brands = _brands(cluster_records(SUBWAY, pending_merges=pending))

    assert brands["1"] == brands["2"] == brands["3"]
    assert pending == []


def test_approved_decision_applies_a_structural_veto():
    decisions = {merge_key("EL CAMINO DC", "EL CAMINO"): "APPROVED"}
    brands = _brands(cluster_records(EL_CAMINO, merge_decisions=decisions))
    assert brands["1"] == brands["2"]
