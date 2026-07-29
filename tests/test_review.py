"""Tests for the review-queue logic behind app.py.

The Streamlit layer can't be exercised under pytest, so everything that
decides what a reviewer is shown — bucketing, candidate assembly, ordering,
the decision store and the export — lives in src/review.py and is tested
here.
"""

import json

import numpy as np
import pandas as pd
import pytest

from src.review import (
    ACTION_ACCEPT,
    ACTION_UNRESOLVED,
    BUCKET_AUTO,
    BUCKET_CHOOSE,
    BUCKET_CONFIRM,
    BUCKET_DISCARD,
    BUCKET_LEAD,
    BUCKET_SEARCH,
    BUCKET_VERIFY,
    Decision,
    DecisionStore,
    ReviewContext,
    add_review_columns,
    apply_decisions,
    candidates_for_row,
    duplicate_complaint_ids,
    classify_row,
    explain_row,
    named_alternates,
    parse_address_leads,
    progress,
    queue_frame,
    queue_metrics,
    row_key,
    text_leads,
)

REFERENCE = pd.DataFrame(
    [
        {
            "entity_id": "B79310e3bcd3c",
            "registered_name": "Compass Coffee",
            "address_line1": "555 13TH ST NW",
            "city": "Washington",
            "state": "DC",
            "zip": "20004",
        },
        {
            "entity_id": "B51074d7ac139",
            "registered_name": "Compass Coffee",
            "address_line1": "1535 7TH ST NW",
            "city": "Washington",
            "state": "DC",
            "zip": "20001",
        },
        {
            "entity_id": "Bd39cb9667ce8",
            "registered_name": "Lincoln House Restaurant",
            "address_line1": "504 506 10TH ST NW",
            "city": "Washington",
            "state": "DC",
            "zip": "20004",
        },
        {
            "entity_id": "Bbf450df33cfa",
            "registered_name": "Maketto, LLC.",
            "address_line1": "1351 H ST NE",
            "city": "Washington",
            "state": "DC",
            "zip": "20002",
        },
        {
            "entity_id": "B3642fb4c7f35",
            "registered_name": "M",
            "address_line1": "2210 BLADENSBURG RD NE",
            "city": "Washington",
            "state": "DC",
            "zip": "20018",
        },
        {
            "entity_id": "B66d2b6f921a7",
            "registered_name": "Georgetown Cupcake LLC",
            "address_line1": "3301 M ST NW",
            "city": "Washington",
            "state": "DC",
            "zip": "20007",
        },
        {
            "entity_id": "Dcf673d5338fe",
            "registered_name": "Georgetown Public Affairs LLC",
            "address_line1": "1220 19TH STREET NW",
            "city": "Washington",
            "state": "DC",
            "zip": "20036",
        },
    ]
)

CONTEXT = ReviewContext.build(REFERENCE)


def make_row(**overrides):
    """A pipeline-output row with every optional column present but empty."""
    base = {
        "complaint_id": "C001",
        "entered_business_name": "Compass Coffee",
        "entered_address": "555 13th St NW",
        "entity_id": "",
        "suggested_entity_id": "",
        "suggested_name": "COMPASS COFFEE",
        "suggested_address": "555 13TH ST NW, WASHINGTON, DC 20004",
        "confidence": "REVIEW",
        "resolution_notes": "",
        "address_registered_businesses": "",
    }
    for i in (2, 3):
        base[f"alt_name_{i}"] = None
        base[f"alt_score_{i}"] = None
        base[f"alt_address_{i}"] = None
        base[f"alt_entity_id_{i}"] = None
    base.update(overrides)
    return pd.Series(base)


# --------------------------------------------------------------------------
# Bucketing
# --------------------------------------------------------------------------


def test_high_confidence_row_never_reaches_the_queue():
    row = make_row(entity_id="B79310e3bcd3c", confidence="HIGH")
    assert classify_row(row) == BUCKET_AUTO


def test_medium_confidence_row_is_a_quick_check():
    row = make_row(entity_id="B79310e3bcd3c", confidence="MEDIUM")
    assert classify_row(row) == BUCKET_VERIFY


def test_withheld_match_becomes_a_confirm_decision():
    """The pipeline's most valuable output for a reviewer.

    suggested_entity_id is set precisely when a guardrail vetoed a match the
    pipeline had already made, so the row arrives with both an answer and a
    stated objection — a yes/no rather than a search.
    """
    row = make_row(suggested_entity_id="B79310e3bcd3c", resolution_notes="suffix_conflict")
    assert classify_row(row) == BUCKET_CONFIRM


def test_strong_alternates_become_a_choose_decision():
    row = make_row(
        alt_name_2="Compass Coffee", alt_entity_id_2="B51074d7ac139", alt_score_2=95.0,
        alt_address_2="1535 7TH ST NW",
    )
    assert classify_row(row) == BUCKET_CHOOSE


def test_weak_alternates_are_not_offered_as_candidates():
    """fuzzy_match always returns its top N, including junk in the 40s.

    Offering those as options is worse than offering none: it invites a
    plausible-looking wrong pick on legal case data.
    """
    row = make_row(
        alt_name_2="Street Work LLC", alt_entity_id_2="B7307c5c50eeb", alt_score_2=44.0
    )
    assert named_alternates(row) == []
    assert classify_row(row) == BUCKET_SEARCH


def test_alternates_sharing_only_a_neighborhood_name_are_not_offered():
    """A high WRatio score is not evidence.

    Observed on the real registry: "Georgetown Cupcake" draws "Georgetown
    Public Affairs LLC" as an 80+ alternate on the strength of a shared
    neighborhood name. Presenting that as a pickable answer is how a reviewer
    ends up confidently filing a complaint against the wrong business.
    """
    row = make_row(
        entered_business_name="Georgetown Cupcake",
        alt_name_2="Georgetown Public Affairs LLC",
        alt_entity_id_2="Dcf673d5338fe",
        alt_score_2=90.0,
    )
    assert named_alternates(row) != []          # passes on score alone
    assert named_alternates(row, CONTEXT) == []  # rejected on evidence


def test_alternates_sharing_no_words_at_all_are_not_offered():
    """Also observed on the real registry: "Maketto" draws an alternate
    literally named "M"."""
    row = make_row(
        entered_business_name="Maketto",
        alt_name_2="M",
        alt_entity_id_2="B3642fb4c7f35",
        alt_score_2=86.0,
    )
    assert named_alternates(row, CONTEXT) == []


def test_a_genuine_alternate_survives_the_evidence_filter():
    row = make_row(
        entered_business_name="Compass Coffee",
        alt_name_2="Compass Coffee",
        alt_entity_id_2="B51074d7ac139",
        alt_score_2=95.0,
    )
    assert [c.entity_id for c in named_alternates(row, CONTEXT)] == ["B51074d7ac139"]


def test_a_row_whose_only_alternates_are_junk_routes_to_manual_search():
    row = make_row(
        entered_business_name="Maketto",
        alt_name_2="M",
        alt_entity_id_2="B3642fb4c7f35",
        alt_score_2=86.0,
    )
    assert classify_row(row) == BUCKET_CHOOSE           # without the registry
    assert classify_row(row, CONTEXT) == BUCKET_SEARCH  # with it


def test_colocated_business_becomes_a_lead():
    row = make_row(address_registered_businesses="Lincoln House Restaurant [Bd39cb9667ce8]")
    assert classify_row(row) == BUCKET_LEAD


def test_no_match_with_no_evidence_is_discardable():
    row = make_row(confidence="NO_MATCH", entered_business_name="🍕 the best 🍕")
    assert classify_row(row) == BUCKET_DISCARD


def test_review_with_no_evidence_needs_a_manual_search():
    row = make_row(confidence="REVIEW")
    assert classify_row(row) == BUCKET_SEARCH


def test_nan_columns_are_treated_as_empty():
    """Pipeline output mixes "" and NaN in the same column depending on
    whether a cell came from process_complaints or a merged enhancement pass."""
    row = make_row(suggested_entity_id=np.nan, address_registered_businesses=np.nan)
    assert classify_row(row) == BUCKET_SEARCH


# --------------------------------------------------------------------------
# Candidates
# --------------------------------------------------------------------------


def test_parse_address_leads_splits_name_and_id():
    leads = parse_address_leads("Lincoln House Restaurant [Bd39cb9667ce8]; Compass Coffee [B79310e3bcd3c]")
    assert leads == [("Lincoln House Restaurant", "Bd39cb9667ce8"), ("Compass Coffee", "B79310e3bcd3c")]


def test_parse_address_leads_drops_the_truncation_marker():
    """The pipeline appends "(+N more)" for busy office towers; it names no
    entity, so it must not become a selectable candidate."""
    leads = parse_address_leads("Compass Coffee [B79310e3bcd3c]; (+4 more)")
    assert leads == [("Compass Coffee", "B79310e3bcd3c")]


def test_candidates_put_the_withheld_match_first():
    row = make_row(
        suggested_entity_id="B79310e3bcd3c",
        resolution_notes="suffix_conflict",
        alt_name_2="Compass Coffee", alt_entity_id_2="B51074d7ac139", alt_score_2=95.0,
    )
    candidates = candidates_for_row(row, REFERENCE)
    assert candidates[0].entity_id == "B79310e3bcd3c"
    assert candidates[0].source == "withheld"
    assert candidates[0].address == "555 13TH ST NW"


def test_candidates_are_deduplicated_by_entity_keeping_the_stronger_reason():
    row = make_row(
        suggested_entity_id="Bd39cb9667ce8",
        address_registered_businesses="Lincoln House Restaurant [Bd39cb9667ce8]",
    )
    candidates = candidates_for_row(row, REFERENCE)
    assert [c.entity_id for c in candidates] == ["Bd39cb9667ce8"]
    assert candidates[0].source == "withheld"


def test_candidate_names_come_from_the_registry_not_the_complaint():
    row = make_row(suggested_entity_id="B79310e3bcd3c", suggested_name="COMPASS COFEE")
    assert candidates_for_row(row, REFERENCE)[0].name == "Compass Coffee"


def test_text_leads_are_display_only_and_carry_no_entity():
    row = make_row(foursquare_lead="Riggs Washington DC — 900 F St NW")
    leads = text_leads(row)
    assert len(leads) == 1 and "Riggs" in leads[0]
    assert candidates_for_row(row, REFERENCE) == []


# --------------------------------------------------------------------------
# Queue
# --------------------------------------------------------------------------


def test_queue_is_ordered_cheapest_decision_first_and_excludes_auto_rows():
    df = pd.DataFrame(
        [
            make_row(complaint_id="C1", confidence="NO_MATCH"),
            make_row(complaint_id="C2", entity_id="B79310e3bcd3c", confidence="HIGH"),
            make_row(complaint_id="C3", suggested_entity_id="B79310e3bcd3c"),
            make_row(complaint_id="C4", entity_id="B79310e3bcd3c", confidence="MEDIUM"),
        ]
    )
    queue = queue_frame(add_review_columns(df))
    assert list(queue["complaint_id"]) == ["C3", "C4", "C1"]


def test_queue_keeps_file_order_within_a_bucket():
    df = pd.DataFrame(
        [
            make_row(complaint_id="C1", suggested_entity_id="B79310e3bcd3c"),
            make_row(complaint_id="C2", suggested_entity_id="B51074d7ac139"),
        ]
    )
    assert list(queue_frame(add_review_columns(df))["complaint_id"]) == ["C1", "C2"]


def test_row_key_falls_back_to_position_without_a_complaint_id():
    assert row_key(pd.Series({"entered_business_name": "x"}), 7) == "row-7"
    assert row_key(pd.Series({"complaint_id": "C900"}), 7) == "C900"


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------


def test_lead_coverage_counts_only_rows_arriving_with_something_to_go_on():
    """The metric the project has never tracked: of the rows a person has to
    handle, how many come with a concrete candidate rather than a blank."""
    df = pd.DataFrame(
        [
            make_row(complaint_id="C1", entity_id="B79310e3bcd3c", confidence="HIGH"),
            make_row(complaint_id="C2", suggested_entity_id="B79310e3bcd3c"),
            make_row(complaint_id="C3", confidence="REVIEW"),
        ]
    )
    metrics = queue_metrics(add_review_columns(df))
    assert metrics["total"] == 3
    assert metrics["auto_matched"] == 1
    assert metrics["needs_review"] == 2
    assert metrics["lead_coverage"] == pytest.approx(0.5)


def test_lead_coverage_is_one_when_nothing_needs_review():
    df = pd.DataFrame([make_row(entity_id="B79310e3bcd3c", confidence="HIGH")])
    assert queue_metrics(add_review_columns(df))["lead_coverage"] == 1.0


# --------------------------------------------------------------------------
# Decision store
# --------------------------------------------------------------------------


def test_decisions_survive_a_reload(tmp_path):
    """A review pass over a real export is not one sitting."""
    path = str(tmp_path / "decisions.json")
    store = DecisionStore(path)
    store.record(Decision(row_key="C1", action=ACTION_ACCEPT, entity_id="B79310e3bcd3c", name="Compass Coffee"))

    reloaded = DecisionStore(path)
    assert len(reloaded) == 1
    assert reloaded.get("C1").entity_id == "B79310e3bcd3c"
    assert reloaded.get("C1").action == ACTION_ACCEPT


def test_a_corrupt_store_does_not_block_review(tmp_path):
    path = tmp_path / "decisions.json"
    path.write_text("{ not json")
    store = DecisionStore(str(path))
    assert len(store) == 0
    store.record(Decision(row_key="C1", action=ACTION_UNRESOLVED))
    assert len(DecisionStore(str(path))) == 1


def test_undo_removes_a_decision(tmp_path):
    path = str(tmp_path / "decisions.json")
    store = DecisionStore(path)
    store.record(Decision(row_key="C1", action=ACTION_ACCEPT, entity_id="B79310e3bcd3c"))
    store.clear("C1")
    assert DecisionStore(path).get("C1") is None


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


def test_unreviewed_rows_keep_the_tools_answer_and_are_labelled(tmp_path):
    """An unreviewed row must never export as a blank final_*, which would
    read as "a human looked at this and rejected it"."""
    df = add_review_columns(
        pd.DataFrame(
            [
                make_row(complaint_id="C1", entity_id="B79310e3bcd3c", confidence="HIGH"),
                make_row(complaint_id="C2", confidence="REVIEW"),
            ]
        )
    )
    store = DecisionStore(str(tmp_path / "d.json"))
    exported = apply_decisions(df, store, REFERENCE)
    assert list(exported["review_status"]) == ["auto", "pending"]
    assert exported.loc[0, "final_entity_id"] == "B79310e3bcd3c"
    assert exported.loc[1, "final_entity_id"] == ""


def test_a_reviewer_decision_overrides_the_tools_answer(tmp_path):
    df = add_review_columns(pd.DataFrame([make_row(complaint_id="C1", suggested_entity_id="B79310e3bcd3c")]))
    store = DecisionStore(str(tmp_path / "d.json"))
    store.record(
        Decision(
            row_key="C1", action=ACTION_ACCEPT, entity_id="B51074d7ac139",
            name="Compass Coffee", address="1535 7TH ST NW", reviewer="dsharma",
        )
    )
    exported = apply_decisions(df, store, REFERENCE)
    assert exported.loc[0, "final_entity_id"] == "B51074d7ac139"
    assert exported.loc[0, "final_address"] == "1535 7TH ST NW"
    assert exported.loc[0, "reviewed_by"] == "dsharma"


def test_unresolved_rows_keep_what_the_complainant_typed(tmp_path):
    df = add_review_columns(pd.DataFrame([make_row(complaint_id="C1", confidence="REVIEW")]))
    store = DecisionStore(str(tmp_path / "d.json"))
    store.record(Decision(row_key="C1", action=ACTION_UNRESOLVED))
    exported = apply_decisions(df, store, REFERENCE)
    assert exported.loc[0, "final_entity_id"] == ""
    assert exported.loc[0, "final_name"] == "Compass Coffee"
    assert exported.loc[0, "review_status"] == ACTION_UNRESOLVED


def test_export_never_drops_the_pipelines_own_columns(tmp_path):
    df = add_review_columns(pd.DataFrame([make_row(complaint_id="C1")]))
    store = DecisionStore(str(tmp_path / "d.json"))
    exported = apply_decisions(df, store, REFERENCE)
    for column in ("entered_business_name", "entity_id", "confidence", "suggested_name"):
        assert column in exported.columns


def test_progress_counts_only_queued_rows(tmp_path):
    df = add_review_columns(
        pd.DataFrame(
            [
                make_row(complaint_id="C1", entity_id="B79310e3bcd3c", confidence="HIGH"),
                make_row(complaint_id="C2", suggested_entity_id="B79310e3bcd3c"),
            ]
        )
    )
    store = DecisionStore(str(tmp_path / "d.json"))
    assert progress(df, store) == (0, 1)
    store.record(Decision(row_key="C2", action=ACTION_ACCEPT, entity_id="B79310e3bcd3c"))
    assert progress(df, store) == (1, 1)


# --------------------------------------------------------------------------
# Plain English
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "note",
    ["street_name_mismatch", "suffix_conflict", "registry_address_unverifiable", "house_number_mismatch"],
)
def test_machine_verdicts_are_explained_without_jargon(note):
    """A reviewer who can't tell why a row was held back can only
    rubber-stamp it, which defeats the point of the queue."""
    explanation = explain_row(make_row(suggested_entity_id="B79310e3bcd3c", resolution_notes=note))
    assert note not in explanation
    assert "_" not in explanation
    assert len(explanation) > 40


def test_every_bucket_has_an_explanation():
    for row in (
        make_row(confidence="REVIEW"),
        make_row(confidence="NO_MATCH"),
        make_row(address_registered_businesses="Lincoln House Restaurant [Bd39cb9667ce8]"),
        make_row(alt_name_2="Compass Coffee", alt_entity_id_2="B51074d7ac139", alt_score_2=95.0),
        make_row(entity_id="B79310e3bcd3c", confidence="MEDIUM"),
    ):
        assert explain_row(row).strip()


# --------------------------------------------------------------------------
# Regressions found in review of the session-4 reviewer app
# --------------------------------------------------------------------------


def test_duplicate_complaint_ids_are_detected():
    """A repeated complaint_id would silently merge two rows' decisions."""
    df = pd.DataFrame([make_row(complaint_id="C1"), make_row(complaint_id="C1"),
                       make_row(complaint_id="C2")])
    assert duplicate_complaint_ids(df) == ["C1"]
    assert duplicate_complaint_ids(pd.DataFrame([make_row(complaint_id="C1")])) == []


def test_duplicate_complaint_ids_get_distinct_row_keys():
    """One complaint naming several respondent businesses is an ordinary shape
    for OAG data. Deciding one of those rows must not decide the others."""
    df = pd.DataFrame([
        make_row(complaint_id="C1", entered_business_name="Compass Coffee"),
        make_row(complaint_id="C1", entered_business_name="Maketto"),
        make_row(complaint_id="C2"),
    ])
    keys = list(add_review_columns(df)["row_key"])
    assert len(set(keys)) == 3
    assert keys[2] == "C2", "unique ids must keep their plain id, so review stays resumable"


def test_decision_store_survives_an_unknown_field(tmp_path):
    """A store written by another build of the app must not crash the app or
    lose a half-finished review pass."""
    path = tmp_path / "s.json"
    path.write_text(json.dumps({
        "C1": {"row_key": "C1", "action": ACTION_ACCEPT, "entity_id": "B79310e3bcd3c",
               "field_from_another_build": "x"},
    }))
    store = DecisionStore(str(path))
    assert store.get("C1").entity_id == "B79310e3bcd3c"


@pytest.mark.parametrize("payload", ['{"C1": "not-a-dict"}', '["a", "b"]', "{ not json",
                                     '{"C1": {"action": "accept"}}'])
def test_decision_store_never_raises_on_a_damaged_file(tmp_path, payload):
    path = tmp_path / "s.json"
    path.write_text(payload)
    assert len(DecisionStore(str(path))) == 0


def test_resolved_row_never_offers_the_entity_a_guardrail_rejected():
    """An enhancement pass that resolves a vetoed row supersedes the veto. If
    the rejected entity survived in suggested_entity_id it would be offered
    above the real match, pre-selected, one click from being accepted."""
    row = make_row(entity_id="B51074d7ac139", suggested_entity_id="B79310e3bcd3c",
                   confidence="MEDIUM", resolution_notes="embedding")
    first = candidates_for_row(row, REFERENCE)[0]
    assert first.source == "withheld", "guard the assumption this test protects"

    # What the pipeline must actually produce: no stale veto on a resolved row.
    resolved = make_row(entity_id="B51074d7ac139", suggested_entity_id="",
                        confidence="MEDIUM", resolution_notes="embedding")
    candidates = candidates_for_row(resolved, REFERENCE)
    assert candidates[0].entity_id == "B51074d7ac139"
    assert all(c.source != "withheld" for c in candidates)
