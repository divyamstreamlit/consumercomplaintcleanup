"""Step 3 acceptance: reviewer actions become labelled pairs with a fixed held-out split."""

import pandas as pd

from src.labels import HELD_OUT_PERCENT, labelled_pairs, split_for
from src.review import Candidate, Decision
from src.service import Service
from src.store import Store

COMPLAINTS = [
    {"complaint_id": "A", "entered_business_name": "Acme Hardware", "entered_address": "1 Main St NW"},
    {"complaint_id": "B", "entered_business_name": "Bobs Diner", "entered_address": "2 Main St NW"},
    {"complaint_id": "C", "entered_business_name": "Cafe C", "entered_address": "3 Main St NW"},
    {"complaint_id": "D", "entered_business_name": "Dry Cleaner", "entered_address": "4 Main St NW"},
]


def _cand(entity_id, source="matched"):
    return Candidate(entity_id=entity_id, name=f"Name {entity_id}", address="", source=source, detail="")


def _session(path) -> Store:
    """A synthetic review session: accept, correct via search, unresolved, and
    a decision the reviewer later cleared."""
    service = Service(Store(str(path)), pd.DataFrame(), "snap-1", matcher=lambda f: f)
    batch = service.intake(COMPLAINTS, "march.csv")
    view = service.decisions(batch)
    view.show("A", [_cand("E1"), _cand("E2", "alternate")])
    view.record(Decision(row_key="A", action="accept", entity_id="E1", reviewer="r1", decided_at="t1"))
    view.show("B", [_cand("E3"), _cand("E4", "alternate")])
    view.record(Decision(row_key="B", action="correct", entity_id="E9", name="Found By Search",
                         reviewer="r2", decided_at="t2"))
    view.show("C", [_cand("E5")])
    view.record(Decision(row_key="C", action="unresolved", reviewer="r1", decided_at="t3"))
    view.show("D", [_cand("E6")])
    view.record(Decision(row_key="D", action="accept", entity_id="E6", reviewer="r1", decided_at="t4"))
    view.clear("D")
    return service.store


def test_synthetic_session_produces_the_expected_pairs(tmp_path):
    pairs = labelled_pairs(_session(tmp_path / "s.sqlite"))
    got = sorted(zip(pairs.row_key, pairs.candidate_entity_id, pairs.label, pairs.candidate_source))
    assert got == [
        ("A", "E1", 1, "matched"),
        ("A", "E2", 0, "alternate"),
        ("B", "E3", 0, "matched"),
        ("B", "E4", 0, "alternate"),
        ("B", "E9", 1, "reviewer_search"),
        ("C", "E5", 0, "matched"),
    ]
    assert set(pairs.snapshot_id) == {"snap-1"}
    a = pairs[pairs.row_key == "A"].iloc[0]
    assert (a.entered_business_name, a.entered_address, a.reviewer, a.decided_at) == (
        "Acme Hardware", "1 Main St NW", "r1", "t1")


def test_audit_keeps_who_when_candidates_and_snapshot(tmp_path):
    store = _session(tmp_path / "s.sqlite")
    first = store.audit("march")[0]
    assert first["reviewer"] == "r1" and first["at"] and first["snapshot_id"] == "snap-1"
    assert '"E2"' in first["candidates"]


def test_held_out_split_is_the_same_on_every_run(tmp_path):
    one = labelled_pairs(_session(tmp_path / "a.sqlite"))
    two = labelled_pairs(_session(tmp_path / "b.sqlite"))
    assert one.drop(columns=["decided_at"]).equals(two.drop(columns=["decided_at"]))
    keys = [("march", f"C{i}") for i in range(2000)]
    assert [split_for(*k) for k in keys] == [split_for(*k) for k in reversed(keys)][::-1]
    held = sum(split_for(*k) == "held_out" for k in keys) / len(keys)
    assert abs(held - HELD_OUT_PERCENT / 100) < 0.03


def test_a_complaints_pairs_share_one_split(tmp_path):
    pairs = labelled_pairs(_session(tmp_path / "s.sqlite"))
    assert pairs.groupby("row_key")["split"].nunique().max() == 1


def test_candidates_fall_back_to_the_stored_match_result(tmp_path, registry_df, registry_indexes):
    from src.pipeline import process_complaints
    from src.review import add_review_columns

    matcher = lambda f: add_review_columns(process_complaints(f, registry_df, **registry_indexes))
    service = Service(Store(str(tmp_path / "s.sqlite")), registry_df, "snap-1", matcher)
    batch = service.intake(
        [{"complaint_id": "P", "entered_business_name": "Pupatella", "entered_address": "301 Massachusetts Ave NE"}],
        "p.csv")
    service.match(batch)
    service.decide(batch, Decision(row_key="P", action="accept", entity_id="BL931324000180"))
    pairs = labelled_pairs(service.store)
    assert list(pairs[pairs.label == 1].candidate_entity_id) == ["BL931324000180"]
    assert "BL931324000180" in service.store.audit()[0]["candidates"]
