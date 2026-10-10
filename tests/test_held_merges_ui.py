"""The batch review page runs the clustered pipeline and acts on held merges.

The veto proposes narrow-margin merges to pending_merges. The page lists them
with Approve / Reject, records the answer through the service (SQLite store),
and the next run merges an approved pair and stops proposing a rejected one.

This file replaces the earlier read-only panel's tests: the panel no longer
says "This list is read-only", and held_brand_merges takes the cache-key
versions that run_pipeline takes.
"""

import sys

import pandas as pd
import pytest

import ui.data as ui_data
from src.pipeline import process_complaints
from src.store import Store
from src.uploads import read_uploaded_csv

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None

# Same pair as tests/test_merge_veto.py HAKI: margin 1.67, held as low_margin.
STARBUCKS_CSV = b"""complaint_id,entered_business_name,entered_address
C1,Starbucks Coffee,1200 14th St NW
C2,Starbucks Cafe,800 Rhode Island Ave NE
"""

# Same brand twice at one address: a correct merge, nothing held.
SAME_BRAND_CSV = b"""complaint_id,entered_business_name,entered_address
C1,Starbucks,1200 14th St NW
C2,Starbucks,1200 14th St NW
"""


@pytest.fixture
def store_path(tmp_path, monkeypatch):
    """A private store for the app, so no decision leaks between tests, and a
    cold cache before and after."""
    path = str(tmp_path / "oag.sqlite")
    monkeypatch.setenv("OAG_STORE_PATH", path)
    ui_data.review_service.clear()
    ui_data.clustered_run.clear()
    yield path
    ui_data.review_service.clear()
    ui_data.clustered_run.clear()


def _run(payload, name="f.csv"):
    """What the page does: the held list and the result, keyed on the decisions."""
    version = ui_data.brand_merge_decisions_version()
    return (
        ui_data.run_pipeline(payload, name, "", "", version),
        ui_data.held_brand_merges(payload, name, "", "", version),
    )


def test_held_pair_reports_rule_stems_and_both_sides(store_path):
    _, held = _run(STARBUCKS_CSV)

    assert len(held) == 1
    item = held[0]
    assert item["rule"] == "low_margin"
    assert item["margin"] == pytest.approx(1.67, abs=0.01)
    assert item["stem_a"] and item["stem_b"] and item["stem_a"] != item["stem_b"]
    sides = {tuple(item["names_a"]), tuple(item["names_b"])}
    assert sides == {("Starbucks Coffee",), ("Starbucks Cafe",)}
    assert {tuple(item["addresses_a"]), tuple(item["addresses_b"])} == {
        ("1200 14th St NW",), ("800 Rhode Island Ave NE",),
    }


def test_file_with_no_held_merge_returns_nothing(store_path):
    assert _run(SAME_BRAND_CSV)[1] == []


def test_the_app_result_carries_the_cluster_columns(store_path):
    result, _ = _run(STARBUCKS_CSV)
    assert {"brand_cluster", "sub_cluster"} <= set(result.columns)
    assert result["brand_cluster"].nunique() == 2


def test_brand_groups_counts_rows_and_locations(store_path):
    csv = (
        b"complaint_id,entered_business_name,entered_address\n"
        b"C1,Starbucks,1200 14th St NW\n"
        b"C2,Starbucks,1200 14th St NW\n"
        b"C3,Starbucks,800 Rhode Island Ave NE\n"
        b"C4,Hakuna Matata Cafe,10 Main St\n"
    )
    result, _ = _run(csv)
    groups = ui_data.brand_groups(result)
    top = groups.iloc[0]
    assert (top["Brand"], top["Rows"], top["Locations"]) == ("Starbucks", 3, 2)
    assert groups["Rows"].sum() == 4


def test_per_row_columns_equal_the_unclustered_path(store_path):
    """Tier A is per row: the clustered app path must not change any column
    process_complaints writes, apart from run_id (minted per run)."""
    path = "data/synthetic/eval_dirty_cases_1.csv"
    payload = open(path, "rb").read()
    reference = ui_data.load_reference()
    complaints = read_uploaded_csv(payload, "eval_dirty_cases_1.csv")

    old = process_complaints(complaints, reference)
    new = ui_data.run_pipeline(payload, "eval_dirty_cases_1.csv", "", "", ui_data.brand_merge_decisions_version())

    assert len(old) == len(new)
    cluster_cols = {"brand_cluster", "sub_cluster"}
    assert cluster_cols <= set(new.columns)
    compared = [c for c in old.columns if c != "run_id"]
    assert set(compared) <= set(new.columns)
    for col in compared:
        same = (old[col].reset_index(drop=True) == new[col].reset_index(drop=True)) | (
            old[col].reset_index(drop=True).isna() & new[col].reset_index(drop=True).isna()
        )
        assert same.all(), f"{col} differs on rows {list(same[~same].index)}"


def test_a_disagreeing_subcluster_does_not_change_any_member_row(store_path):
    """The full clustered path resolves one representative per location
    sub-cluster, and a spot check demotes members that disagree with it. Three
    registry concessions at one address share a sub-cluster there (MEASURED:
    HIGH -> REVIEW, "subcluster_disagreement"); the app's path must keep what
    process_complaints says for each row."""
    from src.pipeline import process_complaints_clustered, process_complaints_with_clusters

    complaints = pd.DataFrame({
        "entered_business_name": ["CONCESSIONS 5.38", "CONCESSIONS 5.35.01", "CONCESSIONS 3.08"],
        "entered_address": ["1500 SOUTH CAPITOL ST SE 400"] * 3,
    })
    reference = ui_data.load_reference()
    old = process_complaints(complaints, reference)
    clustered = process_complaints_clustered(complaints, reference)
    new = process_complaints_with_clusters(complaints, reference)

    assert clustered["confidence"].tolist() != old["confidence"].tolist(), "premise: the full clustered path demotes these"
    for col in ("entity_id", "confidence", "resolution_notes", "suggested_entity_id"):
        assert new[col].tolist() == old[col].tolist(), col
    assert new["brand_cluster"].tolist() == clustered["brand_cluster"].tolist()
    assert new["sub_cluster"].tolist() == clustered["sub_cluster"].tolist()


def test_approval_round_trips_through_the_service_and_the_store(store_path):
    _, held = _run(STARBUCKS_CSV)
    a, b = held[0]["stem_a"], held[0]["stem_b"]
    service = ui_data.review_service()

    saved = service.record_brand_merge_decision(b, a, "APPROVED", reviewer="ana", note="same chain")

    assert saved["decision"] == "APPROVED" and saved["reviewer"] == "ana"
    assert service.brand_merge_decisions()[frozenset((a, b))] == "APPROVED"
    # Reopened from disk: the decision is durable and audited.
    store = Store(store_path)
    assert store.brand_merge_decisions() == {frozenset((a, b)): "APPROVED"}
    event = [e for e in store.audit() if e["event"] == "brand_merge_decision"]
    assert len(event) == 1 and event[0]["reviewer"] == "ana"
    with pytest.raises(ValueError):
        service.record_brand_merge_decision(a, b, "MAYBE")


def test_a_later_answer_replaces_the_first_and_keeps_both_in_the_audit(store_path):
    service = ui_data.review_service()
    service.record_brand_merge_decision("AAA", "BBB", "APPROVED", reviewer="ana")
    service.record_brand_merge_decision("BBB", "AAA", "REJECTED", reviewer="ben")

    assert service.brand_merge_decisions() == {frozenset(("AAA", "BBB")): "REJECTED"}
    assert len(service.store.brand_merge_decision_rows()) == 1
    assert len([e for e in service.store.audit() if e["event"] == "brand_merge_decision"]) == 2


def test_an_approved_pair_merges_on_the_next_run(store_path):
    result, held = _run(STARBUCKS_CSV)
    assert result["brand_cluster"].nunique() == 2
    ui_data.review_service().record_brand_merge_decision(
        held[0]["stem_a"], held[0]["stem_b"], "APPROVED", reviewer="ana"
    )

    result, held = _run(STARBUCKS_CSV)

    assert result["brand_cluster"].nunique() == 1
    assert held == []


def test_a_rejected_pair_stays_apart_and_is_no_longer_proposed(store_path):
    _, held = _run(STARBUCKS_CSV)
    ui_data.review_service().record_brand_merge_decision(
        held[0]["stem_a"], held[0]["stem_b"], "REJECTED", reviewer="ana"
    )

    result, held = _run(STARBUCKS_CSV)

    assert result["brand_cluster"].nunique() == 2
    assert held == []


def test_the_clustered_run_is_cached_until_a_decision_changes_its_key(store_path, monkeypatch):
    import ui.data as data

    calls = []
    real = data.process_complaints_with_clusters
    monkeypatch.setattr(data, "process_complaints_with_clusters", lambda *a, **k: calls.append(1) or real(*a, **k))

    _, held = _run(STARBUCKS_CSV)
    _run(STARBUCKS_CSV)
    assert len(calls) == 1

    data.review_service().record_brand_merge_decision(
        held[0]["stem_a"], held[0]["stem_b"], "REJECTED"
    )
    _run(STARBUCKS_CSV)
    assert len(calls) == 2


def test_the_queue_builder_skips_decided_pairs(tmp_path, store_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "build_brand_merge_review_queue", "scripts/build_brand_merge_review_queue.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    complaints = tmp_path / "c.csv"
    complaints.write_bytes(STARBUCKS_CSV)

    def proposed(out_name):
        out = tmp_path / out_name
        monkeypatch.setattr(sys, "argv", [
            "q", "--input", str(complaints), "--out", str(out), "--store", store_path,
        ])
        module.main()
        return list(pd.read_csv(out).itertuples())

    assert len(proposed("before.csv")) == 1
    _, held = _run(STARBUCKS_CSV)
    ui_data.review_service().record_brand_merge_decision(
        held[0]["stem_a"], held[0]["stem_b"], "REJECTED", reviewer="ana"
    )

    assert proposed("after.csv") == []


@pytest.mark.skipif(AppTest is None, reason="streamlit.testing.v1.AppTest is not available")
def test_batch_page_buttons_record_a_decision_and_empty_the_panel(store_path):
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.text_input[0].set_value("Dana")
    at.sidebar.file_uploader[0].set_value(("starbucks.csv", STARBUCKS_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    labels = [e.label for e in at.expander]
    assert "Proposed merges held for review (1)" in labels
    assert any(label.startswith("Brand groups") for label in labels)
    approve = [b for b in at.button if b.label == "Approve"]
    reject = [b for b in at.button if b.label == "Reject"]
    assert len(approve) == 1 and len(reject) == 1

    approve[0].click()
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    rows = Store(store_path).brand_merge_decision_rows()
    assert len(rows) == 1
    assert rows[0]["decision"] == "APPROVED" and rows[0]["reviewer"] == "Dana"
    assert "Proposed merges held for review (0)" in [e.label for e in at.expander]
    assert not [b for b in at.button if b.label in ("Approve", "Reject")]
