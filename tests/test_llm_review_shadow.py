"""Tests for the pure parts of scripts/llm_review_shadow.py.

The script's full run needs the real registry, the residential index and a
key, so the done gate runs it with --dry-run. These tests cover the routing
copy and the measurement functions, which decide what the report claims.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd

from src.residential import RELATIONSHIP_COLUMNS, ResidentialIndex, candidates_from_json

_ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("llm_review_shadow", _ROOT / "scripts" / "llm_review_shadow.py")
shadow = importlib.util.module_from_spec(_SPEC)
sys.path.insert(0, str(_ROOT))
_SPEC.loader.exec_module(shadow)


def _relationship(**changes):
    row = {column: "" for column in RELATIONSHIP_COLUMNS}
    row.update(
        property_id="P-100", mar_id="MAR-100", ssl="0123 0800", premise_address="1000 14th Street NW",
        city="Washington", state="DC", zip="20005", party_id="PARTY-ONE", party_name="Park View Owner LLC",
        party_role="property_owner", party_aliases="[]", source="RENTREGISTRY", source_record_id="R-1",
        evidence_tier="PRIMARY", entity_type="",
    )
    row.update(changes)
    return row


def _index():
    rows = [
        _relationship(),
        _relationship(property_id="P-200", mar_id="MAR-200", premise_address="2000 Elm Street NE",
                      party_id="PARTY-TWO", party_name="Elm Holdings LLC"),
        _relationship(property_id="P-201", mar_id="MAR-201", premise_address="2000 Elm Street SE",
                      party_id="PARTY-THREE", party_name="Other Elm LLC"),
    ]
    return ResidentialIndex(pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS))


def _result(**rows):
    base = {"entity_id": None, "confidence": "NO_MATCH", "entered_business_name": "", "entered_address": ""}
    return pd.DataFrame([{**base, **row} for row in rows.values()])


def test_housing_evidence_follows_the_app_routing():
    result = _result(
        tenant={"entered_business_name": "my landlord", "entered_address": "1000 14th Street NW"},
        storefront_at_building={"entered_business_name": "Some Cafe", "entered_address": "1000 14th Street NW"},
        resolved={"entered_business_name": "my landlord", "entered_address": "1000 14th Street NW",
                  "entity_id": "B1", "confidence": "HIGH"},
        no_quadrant={"entered_business_name": "my landlord", "entered_address": "2000 Elm Street"},
    )
    out = shadow.attach_housing_evidence(result, _index())
    assert list(out["residential_routed"]) == [True, False, False, True]
    tenant, storefront, resolved, no_quadrant = (candidates_from_json(v) for v in out["residential_candidates"])
    assert [c.party_id for c in tenant] == ["PARTY-ONE"]
    assert storefront == [] and resolved == []
    # A held storefront row gets the building's parties as leads; a resolved row and a routed row do not.
    leads = [candidates_from_json(v) for v in out["residential_address_leads"]]
    assert [c.party_id for c in leads[1]] == ["PARTY-ONE"]
    assert leads[0] == [] and leads[2] == [] and leads[3] == []
    assert no_quadrant == []
    assert "2000 ELM ST NE" in out.loc[3, "residential_quadrant_alternatives"]
    assert "2000 ELM ST SE" in out.loc[3, "residential_quadrant_alternatives"]
    # Only residential_* columns are added; nothing about the decision moves.
    assert [c for c in out.columns if c not in result.columns] == [
        "residential_routed", "residential_candidates", "residential_quadrant_alternatives",
        "residential_address_leads",
    ]
    pd.testing.assert_frame_equal(out[list(result.columns)], result)


def test_housing_evidence_without_an_index_is_empty():
    out = shadow.attach_housing_evidence(_result(a={"entered_business_name": "my landlord", "entered_address": "1 A St NW"}), None)
    assert list(out["residential_routed"]) == [True]
    assert json.loads(out.loc[0, "residential_candidates"]) == []


def _rec(status="ok", entity="", party="", triage="needs_research", expected="", on_list=False, bucket="", cid="X"):
    return {"llm_status": status, "llm_choice_entity_id": entity, "llm_choice_party_id": party,
            "llm_triage": triage, "expected_entity_id": expected, "expected_on_shortlist": on_list,
            "expected_q2_bucket": bucket, "complaint_id": cid}


def test_held_summary_counts_every_pick_as_unsupported_when_no_entity_is_expected():
    rows = [_rec(entity="B1"), _rec(), _rec(), _rec(status="http_error", triage="")]
    summary = shadow.summarise_held(rows)
    assert summary["answered"] == 3 and summary["picks"] == 1 and summary["none"] == 2
    assert summary["unsupported_picks"] == 1
    assert summary["pick_rate"] == round(1 / 3, 3)
    assert summary["status"] == {"ok": 3, "http_error": 1}


def test_control_summary_keeps_wrong_picks_and_missed_picks_apart():
    rows = [
        _rec(entity="B1", expected="B1", on_list=True),   # correct
        _rec(entity="B9", expected="B1", on_list=True),   # wrong pick
        _rec(expected="B1", on_list=True),                # missed pick
        _rec(expected="B1", on_list=False),               # none, expected never offered
        _rec(entity="B9", expected="B1", on_list=False),  # wrong pick, expected never offered
    ]
    summary = shadow.summarise_control(rows)
    assert summary["correct_pick"] == 1 and summary["wrong_pick"] == 2
    assert summary["missed_pick"] == 1 and summary["none_expected_not_on_shortlist"] == 1
    assert summary["expected_on_shortlist"] == 3 and summary["answered"] == 5


def test_tenant_summary_groups_by_bucket_and_counts_party_picks():
    rows = [
        _rec(party="P1", triage="likely_accept", bucket="correct_useful", cid="T001"),
        _rec(triage="needs_research", bucket="correct_useful", cid="T002"),
        _rec(triage="wrong_property", bucket="wrong_property", cid="T014"),
        _rec(status="no_candidates", triage="", bucket="empty_absent", cid="T012"),
    ]
    summary = shadow.summarise_tenant(rows)
    assert summary["correct_useful"]["picks"] == 1 and summary["correct_useful"]["none"] == 1
    assert summary["wrong_property"]["complaints"] == {"T014": "wrong_property"}
    assert summary["empty_absent"]["status"] == {"no_candidates": 1}


def test_decisions_summary():
    rows = [_rec(entity="B1", expected="B1", on_list=True), _rec(entity="B2", expected="B1"), _rec(expected="B1")]
    summary = shadow.summarise_decisions(rows)
    assert (summary["agree_with_reviewer"], summary["picked_a_different_entity"], summary["answered_none"]) == (1, 1, 1)
