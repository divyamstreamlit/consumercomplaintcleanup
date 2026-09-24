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
    Candidate,
    Decision,
    DecisionStore,
    ReviewContext,
    add_review_columns,
    apply_decisions,
    branch_suggestions,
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
from src.suggestions import BranchSuggestion

REFERENCE = pd.DataFrame(
    [
        {
            "entity_id": "BL400325810469",
            "registered_name": "Compass Coffee",
            "address_line1": "555 13TH ST NW",
            "city": "Washington",
            "state": "DC",
            "zip": "20004",
        },
        {
            "entity_id": "BL400319805936",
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
            "entity_id": "BL930322000018",
            "registered_name": "Maketto, LLC.",
            "address_line1": "1351 H ST NE",
            "city": "Washington",
            "state": "DC",
            "zip": "20002",
        },
        {
            "entity_id": "BL930526000065",
            "registered_name": "M",
            "address_line1": "2210 BLADENSBURG RD NE",
            "city": "Washington",
            "state": "DC",
            "zip": "20018",
        },
        {
            "entity_id": "BL930122000007",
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
    for i in (1, 2, 3):
        base[f"sugg_{i}_entity_id"] = None
        base[f"sugg_{i}_name"] = None
        base[f"sugg_{i}_address"] = None
        base[f"sugg_{i}_reason"] = None
        base[f"sugg_{i}_rank_evidence"] = None
    base.update(overrides)
    return pd.Series(base)


def make_suggestion_slot(n, entity_id, name, address, reason, rank_evidence="brand:exact|hn:match|street:name_type|dir:agree|addr:100"):
    """Overrides for one sugg_{n}_* slot, for make_row(**make_suggestion_slot(...))."""
    return {
        f"sugg_{n}_entity_id": entity_id,
        f"sugg_{n}_name": name,
        f"sugg_{n}_address": address,
        f"sugg_{n}_reason": reason,
        f"sugg_{n}_rank_evidence": rank_evidence,
    }


# --------------------------------------------------------------------------
# Bucketing
# --------------------------------------------------------------------------


def test_high_confidence_row_never_reaches_the_queue():
    row = make_row(entity_id="BL400325810469", confidence="HIGH")
    assert classify_row(row) == BUCKET_AUTO


def test_medium_confidence_row_is_a_quick_check():
    row = make_row(entity_id="BL400325810469", confidence="MEDIUM")
    assert classify_row(row) == BUCKET_VERIFY


def test_withheld_match_becomes_a_confirm_decision():
    """The pipeline's most valuable output for a reviewer.

    suggested_entity_id is set precisely when a guardrail vetoed a match the
    pipeline had already made, so the row arrives with both an answer and a
    stated objection — a yes/no rather than a search.
    """
    row = make_row(suggested_entity_id="BL400325810469", resolution_notes="suffix_conflict")
    assert classify_row(row) == BUCKET_CONFIRM


def test_strong_alternates_become_a_choose_decision():
    row = make_row(
        alt_name_2="Compass Coffee", alt_entity_id_2="BL400319805936", alt_score_2=95.0,
        alt_address_2="1535 7TH ST NW",
    )
    assert classify_row(row) == BUCKET_CHOOSE


def test_no_match_alternates_remain_diagnostics_not_choices():
    """A rejected fuzzy top-N candidate must not reopen a NO_MATCH row.

    The pipeline always writes alt_* diagnostics.  Before this guard, a score
    above the MEDIUM threshold filed NO_MATCH rows under ``choose`` even though
    the pipeline had already ruled that no registry candidate was actionable.
    REVIEW rows retain the normal pick-one route.
    """
    alternate = {
        "alt_name_2": "Compass Coffee",
        "alt_entity_id_2": "BL400319805936",
        "alt_score_2": 95.0,
        "alt_address_2": "1535 7TH ST NW",
    }

    assert classify_row(make_row(confidence="NO_MATCH", **alternate)) == BUCKET_DISCARD
    assert classify_row(make_row(confidence="REVIEW", **alternate)) == BUCKET_CHOOSE


def test_weak_alternates_are_not_offered_as_candidates():
    """fuzzy_match always returns its top N, including junk in the 40s.

    Offering those as options is worse than offering none: it invites a
    plausible-looking wrong pick on legal case data.
    """
    row = make_row(
        alt_name_2="Street Work LLC", alt_entity_id_2="BL400323001608", alt_score_2=44.0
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
        alt_entity_id_2="BL930526000065",
        alt_score_2=86.0,
    )
    assert named_alternates(row, CONTEXT) == []


def test_a_genuine_alternate_survives_the_evidence_filter():
    row = make_row(
        entered_business_name="Compass Coffee",
        alt_name_2="Compass Coffee",
        alt_entity_id_2="BL400319805936",
        alt_score_2=95.0,
    )
    assert [c.entity_id for c in named_alternates(row, CONTEXT)] == ["BL400319805936"]


def test_a_row_whose_only_alternates_are_junk_routes_to_manual_search():
    row = make_row(
        entered_business_name="Maketto",
        alt_name_2="M",
        alt_entity_id_2="BL930526000065",
        alt_score_2=86.0,
    )
    assert classify_row(row) == BUCKET_CHOOSE           # without the registry
    assert classify_row(row, CONTEXT) == BUCKET_SEARCH  # with it


def test_colocated_business_becomes_a_lead():
    row = make_row(address_registered_businesses="Lincoln House Restaurant [Bd39cb9667ce8]")
    assert classify_row(row) == BUCKET_LEAD


def test_a_floored_row_does_not_chase_its_own_colocated_lead():
    """Scoreboard row 28. A NO_MATCH row carrying an address lead is one the
    stage-5 junk floor already ruled on -- it saw the lead and fired anyway --
    so `lead` would send a reviewer against the floor's own finding.

    This shape did not exist before row 28: the reverse-address fallback
    promotes NO_MATCH to REVIEW whenever it sets a lead, and the floor was the
    only later demotion and refused to fire on a lead-carrying row. Measured
    over all 486 corpus rows beforehand, 34 rows carried an address lead and
    all 34 sat at REVIEW. Row 28's residential-rental scope exception creates
    it, on S136 and S138.
    """
    row = make_row(
        confidence="NO_MATCH",
        entered_business_name="Anacostia Residential Housing LLC",
        address_registered_businesses="King's Cafe [B5831e740719d]",
    )
    assert classify_row(row) == BUCKET_DISCARD


def test_an_enhancement_pass_lead_survives_a_no_match():
    """The other half of row 28's asymmetry, and the reason the gate is on the
    address term alone rather than on the whole arm.

    enhance_with_embeddings and enhance_with_api run *after* the junk floor,
    over exactly the REVIEW/NO_MATCH rows, and write their lead only where the
    pass did not resolve the row -- so NO_MATCH is the expected confidence on a
    row carrying one, not a ruling against it. Foursquare's lead is evidence
    from outside the registry entirely; the floor never saw it.
    """
    embedding = make_row(confidence="NO_MATCH", embedding_lead="ACME LLC [B001] (0.81)")
    assert classify_row(embedding) == BUCKET_LEAD

    foursquare = make_row(confidence="NO_MATCH", foursquare_lead="Riggs Washington DC — 900 F St NW")
    assert classify_row(foursquare) == BUCKET_LEAD


def test_a_discarded_row_with_a_lead_does_not_claim_the_address_gave_nothing():
    """Scoreboard row 28. classify_row is not the only channel that renders a
    row, and moving the bucket without moving the prose leaves the paragraph
    contradicting the panel printed under it.

    candidates_for_row still emits the co-located registrations as
    `same_address` and text_leads still counts the overflow -- deliberately,
    because item 3's criterion is withhold the promotion, *keep* the lead. So
    the plain discard sentence ("neither the name nor the address gave the
    tool anything") is false on exactly the rows row 28 created. Same defect
    class as row 26's resolution_note clearing: a claim withdrawn in one
    channel and still rendered in another.
    """
    with_lead = make_row(
        confidence="NO_MATCH",
        entered_business_name="Anacostia Residential Housing LLC",
        address_registered_businesses="King's Cafe [B5831e740719d]",
    )
    assert classify_row(with_lead) == BUCKET_DISCARD
    explanation = explain_row(with_lead)
    assert "not the subject" in explanation
    assert "nor the address" not in explanation

    # The ordinary discard is untouched -- it really does have nothing.
    bare = make_row(confidence="NO_MATCH", entered_business_name="\U0001F355 the best \U0001F355")
    assert classify_row(bare) == BUCKET_DISCARD
    assert "nor the address" in explain_row(bare)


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
    leads = parse_address_leads("Lincoln House Restaurant [Bd39cb9667ce8]; Compass Coffee [BL400325810469]")
    assert leads == [("Lincoln House Restaurant", "Bd39cb9667ce8"), ("Compass Coffee", "BL400325810469")]


def test_parse_address_leads_drops_the_truncation_marker():
    """The pipeline appends "(+N more)" for busy office towers; it names no
    entity, so it must not become a selectable candidate."""
    leads = parse_address_leads("Compass Coffee [BL400325810469]; (+4 more)")
    assert leads == [("Compass Coffee", "BL400325810469")]


def test_candidates_put_the_withheld_match_first():
    row = make_row(
        suggested_entity_id="BL400325810469",
        resolution_notes="suffix_conflict",
        alt_name_2="Compass Coffee", alt_entity_id_2="BL400319805936", alt_score_2=95.0,
    )
    candidates = candidates_for_row(row, REFERENCE)
    assert candidates[0].entity_id == "BL400325810469"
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
    row = make_row(suggested_entity_id="BL400325810469", suggested_name="COMPASS COFEE")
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
            make_row(complaint_id="C2", entity_id="BL400325810469", confidence="HIGH"),
            make_row(complaint_id="C3", suggested_entity_id="BL400325810469"),
            make_row(complaint_id="C4", entity_id="BL400325810469", confidence="MEDIUM"),
        ]
    )
    queue = queue_frame(add_review_columns(df))
    assert list(queue["complaint_id"]) == ["C3", "C4", "C1"]


def test_queue_keeps_file_order_within_a_bucket():
    df = pd.DataFrame(
        [
            make_row(complaint_id="C1", suggested_entity_id="BL400325810469"),
            make_row(complaint_id="C2", suggested_entity_id="BL400319805936"),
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
            make_row(complaint_id="C1", entity_id="BL400325810469", confidence="HIGH"),
            make_row(complaint_id="C2", suggested_entity_id="BL400325810469"),
            make_row(complaint_id="C3", confidence="REVIEW"),
        ]
    )
    metrics = queue_metrics(add_review_columns(df))
    assert metrics["total"] == 3
    assert metrics["auto_matched"] == 1
    assert metrics["needs_review"] == 2
    assert metrics["lead_coverage"] == pytest.approx(0.5)


def test_lead_coverage_is_one_when_nothing_needs_review():
    df = pd.DataFrame([make_row(entity_id="BL400325810469", confidence="HIGH")])
    assert queue_metrics(add_review_columns(df))["lead_coverage"] == 1.0


# --------------------------------------------------------------------------
# Decision store
# --------------------------------------------------------------------------


def test_decisions_survive_a_reload(tmp_path):
    """A review pass over a real export is not one sitting."""
    path = str(tmp_path / "decisions.json")
    store = DecisionStore(path)
    store.record(Decision(row_key="C1", action=ACTION_ACCEPT, entity_id="BL400325810469", name="Compass Coffee"))

    reloaded = DecisionStore(path)
    assert len(reloaded) == 1
    assert reloaded.get("C1").entity_id == "BL400325810469"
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
    store.record(Decision(row_key="C1", action=ACTION_ACCEPT, entity_id="BL400325810469"))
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
                make_row(complaint_id="C1", entity_id="BL400325810469", confidence="HIGH"),
                make_row(complaint_id="C2", confidence="REVIEW"),
            ]
        )
    )
    store = DecisionStore(str(tmp_path / "d.json"))
    exported = apply_decisions(df, store, REFERENCE)
    assert list(exported["review_status"]) == ["auto", "pending"]
    assert exported.loc[0, "final_entity_id"] == "BL400325810469"
    assert exported.loc[1, "final_entity_id"] == ""


def test_unreviewed_medium_rows_export_pending_not_auto(tmp_path):
    """A MEDIUM row is in the verify queue: the pipeline asked for a human.
    Unreviewed, it must not export as `auto` or carry a final_entity_id, or an
    unfinished queue reads as confirmed output. The proposal is still visible
    in the pipeline's own entity_id column."""
    df = add_review_columns(
        pd.DataFrame([make_row(complaint_id="C1", entity_id="BL400325810469", confidence="MEDIUM")])
    )
    store = DecisionStore(str(tmp_path / "d.json"))
    exported = apply_decisions(df, store, REFERENCE)
    assert exported.loc[0, "review_bucket"] == "verify"
    assert exported.loc[0, "review_status"] == "pending"
    assert exported.loc[0, "final_entity_id"] == ""
    assert exported.loc[0, "entity_id"] == "BL400325810469"


def test_a_reviewer_decision_overrides_the_tools_answer(tmp_path):
    df = add_review_columns(pd.DataFrame([make_row(complaint_id="C1", suggested_entity_id="BL400325810469")]))
    store = DecisionStore(str(tmp_path / "d.json"))
    store.record(
        Decision(
            row_key="C1", action=ACTION_ACCEPT, entity_id="BL400319805936",
            name="Compass Coffee", address="1535 7TH ST NW", reviewer="dsharma",
        )
    )
    exported = apply_decisions(df, store, REFERENCE)
    assert exported.loc[0, "final_entity_id"] == "BL400319805936"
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
                make_row(complaint_id="C1", entity_id="BL400325810469", confidence="HIGH"),
                make_row(complaint_id="C2", suggested_entity_id="BL400325810469"),
            ]
        )
    )
    store = DecisionStore(str(tmp_path / "d.json"))
    assert progress(df, store) == (0, 1)
    store.record(Decision(row_key="C2", action=ACTION_ACCEPT, entity_id="BL400325810469"))
    assert progress(df, store) == (1, 1)


# --------------------------------------------------------------------------
# Plain English
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "note",
    ["street_name_mismatch", "suffix_conflict", "registry_address_unverifiable", "house_number_mismatch",
     "suite_conflict"],
)
def test_machine_verdicts_are_explained_without_jargon(note):
    """A reviewer who can't tell why a row was held back can only
    rubber-stamp it, which defeats the point of the queue."""
    explanation = explain_row(make_row(suggested_entity_id="BL400325810469", resolution_notes=note))
    assert note not in explanation
    assert "_" not in explanation
    assert len(explanation) > 40


def test_every_bucket_has_an_explanation():
    for row in (
        make_row(confidence="REVIEW"),
        make_row(confidence="NO_MATCH"),
        make_row(address_registered_businesses="Lincoln House Restaurant [Bd39cb9667ce8]"),
        make_row(alt_name_2="Compass Coffee", alt_entity_id_2="BL400319805936", alt_score_2=95.0),
        make_row(entity_id="BL400325810469", confidence="MEDIUM"),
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
        "C1": {"row_key": "C1", "action": ACTION_ACCEPT, "entity_id": "BL400325810469",
               "field_from_another_build": "x"},
    }))
    store = DecisionStore(str(path))
    assert store.get("C1").entity_id == "BL400325810469"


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
    row = make_row(entity_id="BL400319805936", suggested_entity_id="BL400325810469",
                   confidence="MEDIUM", resolution_notes="embedding")
    first = candidates_for_row(row, REFERENCE)[0]
    assert first.source == "withheld", "guard the assumption this test protects"

    # What the pipeline must actually produce: no stale veto on a resolved row.
    resolved = make_row(entity_id="BL400319805936", suggested_entity_id="",
                        confidence="MEDIUM", resolution_notes="embedding")
    candidates = candidates_for_row(resolved, REFERENCE)
    assert candidates[0].entity_id == "BL400319805936"
    assert all(c.source != "withheld" for c in candidates)


# --------------------------------------------------------------------------
# Branch suggestions (display only) — src/review.py::branch_suggestions,
# reads src/pipeline.py's sugg_* output columns for the accepted reviewer-
# suggestion UI. Pure, Streamlit-free coverage; see tests/test_app.py for the
# optional UI smoke tests.
# --------------------------------------------------------------------------


def test_branch_suggestions_returns_three_slots_in_order():
    row = make_row(
        confidence="REVIEW",
        **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW, WASHINGTON, DC 20001", "exact brand; A St"),
        **make_suggestion_slot(2, "B2", "Branch Two", "200 B ST NW, WASHINGTON, DC 20002", "exact brand; B St"),
        **make_suggestion_slot(3, "B3", "Branch Three", "300 C ST NW, WASHINGTON, DC 20003", "exact brand; C St"),
    )
    suggestions = branch_suggestions(row)
    assert [s.entity_id for s in suggestions] == ["B1", "B2", "B3"]


def test_branch_suggestions_empty_for_high_and_medium_confidence():
    """Bucketing (classify_row) never reaches this row in the queue, but the
    gate must hold even if something calls branch_suggestions directly."""
    for confidence in ("HIGH", "MEDIUM"):
        row = make_row(
            entity_id="BL400325810469",
            confidence=confidence,
            **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
        )
        assert branch_suggestions(row) == []


def test_branch_suggestions_empty_for_no_match():
    row = make_row(
        confidence="NO_MATCH",
        **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
    )
    assert branch_suggestions(row) == []


def test_branch_suggestions_empty_once_the_row_is_resolved():
    """Risk 1: an enhancement pass can set entity_id without clearing sugg_*
    (src/pipeline.py's _merge_updates rewrites entity_id/confidence/
    resolution_notes but not sugg_*). Gating on entity_id alone would still
    show suggestions here if confidence lagged; gating on confidence alone
    would show them here since it's still REVIEW. Both must be checked."""
    row = make_row(
        entity_id="BL400319805936",
        confidence="REVIEW",
        **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
    )
    assert branch_suggestions(row) == []


def test_branch_suggestions_skips_unpopulated_slots():
    row = make_row(
        confidence="REVIEW",
        **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
    )
    suggestions = branch_suggestions(row)
    assert len(suggestions) == 1
    assert suggestions[0].entity_id == "B1"


def test_branch_suggestions_handles_nan_slots_without_raising():
    """Unfilled slots are None from the pipeline but arrive as NaN after a
    CSV round trip."""
    row = make_row(
        confidence="REVIEW",
        **{
            f"sugg_{n}_{field}": np.nan
            for n in (1, 2, 3)
            for field in ("entity_id", "name", "address", "reason", "rank_evidence")
        },
    )
    assert branch_suggestions(row) == []


def test_branch_suggestions_handles_missing_columns_without_raising():
    row = pd.Series({"confidence": "REVIEW", "entity_id": ""})
    assert branch_suggestions(row) == []


def test_branch_suggestions_preserves_direction_conflict_text_verbatim():
    """The helper must not rewrite or truncate reason text — any emphasis
    (e.g. bolding) belongs to app.py's rendering, not this data layer."""
    reason = "exact brand; Wisconsin Ave; direction conflict: entered SE, registry NW"
    row = make_row(
        confidence="REVIEW",
        **make_suggestion_slot(
            1, "BL931324000201", "Tatte Bakery & Café",
            "1545 WISCONSIN AVE NW, WASHINGTON, DC 20007", reason,
        ),
    )
    suggestions = branch_suggestions(row)
    assert suggestions[0].reason == reason


def test_branch_suggestions_return_type_is_not_a_candidate():
    """A BranchSuggestion must never be mistaken for something the radio can
    select — see the module docstring on branch_suggestions."""
    row = make_row(
        confidence="REVIEW",
        **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
    )
    suggestion = branch_suggestions(row)[0]
    assert isinstance(suggestion, BranchSuggestion)
    assert not isinstance(suggestion, Candidate)


def test_classify_row_unaffected_by_sugg_columns():
    """sugg_* is a display-only annex; bucketing must not even glance at it."""
    rows_by_bucket = {
        BUCKET_CONFIRM: make_row(suggested_entity_id="BL400325810469", resolution_notes="suffix_conflict"),
        BUCKET_CHOOSE: make_row(
            alt_name_2="Compass Coffee", alt_entity_id_2="BL400319805936", alt_score_2=95.0,
            alt_address_2="1535 7TH ST NW",
        ),
        BUCKET_VERIFY: make_row(entity_id="BL400325810469", confidence="MEDIUM"),
        BUCKET_LEAD: make_row(address_registered_businesses="Lincoln House Restaurant [Bd39cb9667ce8]"),
        BUCKET_SEARCH: make_row(confidence="REVIEW"),
        BUCKET_DISCARD: make_row(confidence="NO_MATCH"),
    }
    for expected_bucket, row in rows_by_bucket.items():
        assert classify_row(row) == expected_bucket

        populated = row.copy()
        for n in (1, 2, 3):
            populated[f"sugg_{n}_entity_id"] = f"B{n}"
            populated[f"sugg_{n}_name"] = f"Branch {n}"
            populated[f"sugg_{n}_address"] = "100 A ST NW"
            populated[f"sugg_{n}_reason"] = "exact brand"
            populated[f"sugg_{n}_rank_evidence"] = "brand:exact"
        assert classify_row(populated) == expected_bucket


def test_residential_property_evidence_turns_no_match_into_a_lead():
    row = make_row(
        confidence="NO_MATCH",
        residential_routed=True,
        residential_candidate_count=2,
        residential_candidates="[]",
    )

    assert classify_row(row) == BUCKET_LEAD
    assert "property-linked government records" in explain_row(row)


def test_candidates_for_row_unaffected_by_sugg_columns():
    """A suggestion's entity_id must never leak into the selectable list,
    even when it names the same business as the withheld candidate."""
    row = make_row(suggested_entity_id="BL400325810469", resolution_notes="suffix_conflict")
    with_sugg = make_row(
        suggested_entity_id="BL400325810469", resolution_notes="suffix_conflict",
        **make_suggestion_slot(1, "Bd39cb9667ce8", "Lincoln House Restaurant", "504 506 10TH ST NW", "exact brand"),
    )
    candidates_without = candidates_for_row(row, REFERENCE)
    candidates_with = candidates_for_row(with_sugg, REFERENCE)
    assert candidates_without == candidates_with
    assert "Bd39cb9667ce8" not in [c.entity_id for c in candidates_with]


def test_named_alternates_unaffected_by_sugg_columns():
    row = make_row(
        alt_name_2="Compass Coffee", alt_entity_id_2="BL400319805936", alt_score_2=95.0,
        alt_address_2="1535 7TH ST NW",
    )
    with_sugg = make_row(
        alt_name_2="Compass Coffee", alt_entity_id_2="BL400319805936", alt_score_2=95.0,
        alt_address_2="1535 7TH ST NW",
        **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
    )
    assert named_alternates(row) == named_alternates(with_sugg)
    assert named_alternates(row, CONTEXT) == named_alternates(with_sugg, CONTEXT)


def test_apply_decisions_unaffected_by_sugg_columns_and_export_keeps_them(tmp_path):
    without_sugg = add_review_columns(
        pd.DataFrame([make_row(complaint_id="C1", suggested_entity_id="BL400325810469")])
    )
    with_sugg = add_review_columns(
        pd.DataFrame([make_row(
            complaint_id="C1", suggested_entity_id="BL400325810469",
            **make_suggestion_slot(1, "B1", "Branch One", "100 A ST NW", "exact brand"),
        )])
    )
    store = DecisionStore(str(tmp_path / "d.json"))
    store.record(Decision(row_key="C1", action=ACTION_ACCEPT, entity_id="BL400325810469", name="Compass Coffee"))

    exported_without = apply_decisions(without_sugg, store, REFERENCE)
    exported_with = apply_decisions(with_sugg, store, REFERENCE)

    for column in ("final_entity_id", "final_name", "final_address", "review_status"):
        assert exported_without.loc[0, column] == exported_with.loc[0, column]

    for n in (1, 2, 3):
        for field in ("entity_id", "name", "address", "reason", "rank_evidence"):
            assert f"sugg_{n}_{field}" in exported_with.columns


def test_residential_decision_exports_role_and_source_provenance(tmp_path):
    frame = add_review_columns(
        pd.DataFrame([
            make_row(
                complaint_id="R1",
                confidence="NO_MATCH",
                residential_routed=True,
                residential_candidate_count=1,
            )
        ])
    )
    store = DecisionStore(str(tmp_path / "residential.json"))
    store.record(
        Decision(
            row_key="R1",
            action=ACTION_ACCEPT,
            entity_id="dc-corp:C-123",
            name="Park View Owner LLC",
            address="1000 14TH ST NW",
            party_role="housing_licensee",
            evidence_source="DC Basic Business License (BBL)",
            source_record_id="{license-1}",
            control_group_id="",
        )
    )

    exported = apply_decisions(frame, store, REFERENCE)

    assert exported.loc[0, "final_entity_id"] == "dc-corp:C-123"
    assert exported.loc[0, "final_party_role"] == "housing_licensee"
    assert exported.loc[0, "final_evidence_source"] == "DC Basic Business License (BBL)"
    assert exported.loc[0, "final_source_record_id"] == "{license-1}"
    assert exported.loc[0, "final_control_group_id"] == ""


def test_suggestion_sharing_an_id_with_a_candidate_does_not_affect_candidates():
    """§1.5: when a suggestion names the same entity as a candidate, both are
    shown — but the candidate list itself must be identical to what it would
    be with no suggestion data at all."""
    baseline = candidates_for_row(
        make_row(suggested_entity_id="BL400325810469", resolution_notes="suffix_conflict"),
        REFERENCE,
    )
    row = make_row(
        suggested_entity_id="BL400325810469", resolution_notes="suffix_conflict",
        **make_suggestion_slot(1, "BL400325810469", "Compass Coffee", "555 13TH ST NW", "exact brand"),
    )
    candidates = candidates_for_row(row, REFERENCE)
    suggestions = branch_suggestions(row)

    assert candidates == baseline
    assert any(c.entity_id == "BL400325810469" for c in candidates)
    assert any(s.entity_id == "BL400325810469" for s in suggestions)
