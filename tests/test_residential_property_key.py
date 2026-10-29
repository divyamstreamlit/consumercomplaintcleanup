"""D7 halfway: a tenant complaint resolves to its property, a named party at MEDIUM."""
import pandas as pd

from src.residential import ResidentialCandidate, candidates_to_json
from src.residential_evidence import (
    _named_party,
    resolve_residential_property,
    strip_tenant_filler,
)


def _candidate(name, *, property_id="mar:77271", entity_type="Limited Liability Company (LLC)",
               party_id=None, role="housing_licensee"):
    return ResidentialCandidate(
        property_id=property_id, mar_id=property_id.split(":")[-1], ssl="",
        premise_address="715 55TH ST NE", party_id=party_id or f"p:{name}", party_name=name,
        party_role=role, party_aliases=(), source="bbl", source_record_id="1",
        evidence_tier="licence", valid_from="", valid_to="", retrieved_at="", as_of=None,
        control_group_id="", corporate_file_number="", entity_type=entity_type,
        registered_agent="", mailing_address="", name_score=None,
    )


def _row(name, candidates, *, routed=True, confidence="NO_MATCH"):
    payload = candidates_to_json(candidates)
    return {
        "complaint_id": "T1", "entered_business_name": name, "entered_address": "715 55th St NE",
        "entity_id": None, "confidence": confidence, "suggested_name": name.upper(),
        "suggested_address": "", "resolution_notes": "", "residential_routed": routed,
        "residential_candidates": payload if routed else "[]",
        "residential_address_leads": "[]" if routed else payload,
    }


def test_filler_clause_is_dropped_but_interior_words_stay():
    assert strip_tenant_filler("C.B. Thornton Realty, my landlord") == "C.B. Thornton Realty"
    assert strip_tenant_filler("Klasco (my landlord)") == "Klasco"
    assert strip_tenant_filler("Skyline Apartments Management") == "Skyline Apartments Management"
    assert strip_tenant_filler("my landlord") == ""


def test_legal_suffix_does_not_block_a_named_party():
    party = _named_party("Klasco, my landlord", [_candidate("KLASCO LLC")])
    assert party is not None and party.party_name == "KLASCO LLC"


def test_two_spellings_of_one_company_are_one_party():
    candidates = [_candidate("Adams Investment Properties"), _candidate("ADAMS INVESTMENT PROPERTIES LLC.")]
    assert _named_party("Adams Investment Properties", candidates) is not None


def test_two_distinct_companies_cancel_out():
    candidates = [_candidate("EASTGATE FAMILY GP, L.L.C."), _candidate("EastGate Family Rental LP")]
    assert _named_party("Eastgate Family", candidates) is None


def test_a_natural_person_never_becomes_the_party():
    person = _candidate("Laura Orwe", entity_type="Sole Proprietorship")
    assert _named_party("Laura Orwe", [person]) is None


def test_routed_row_gets_property_key_and_medium_party():
    out = resolve_residential_property(pd.DataFrame([_row("C.B. Thornton Realty, my landlord",
                                                          [_candidate("C.B. THORNTON REALTY")])]))
    row = out.iloc[0]
    assert (row.property_id, row.property_key_kind) == ("mar:77271", "mar")
    assert row.confidence == "MEDIUM"
    assert row.resolution_notes == "residential_party_match"
    assert row.entity_id is None


def test_generic_phrase_keeps_property_but_no_party():
    out = resolve_residential_property(pd.DataFrame([_row("my landlord", [_candidate("KLASCO LLC")])]))
    row = out.iloc[0]
    assert row.property_id == "mar:77271"
    assert row.confidence == "REVIEW"
    assert row.residential_party_id == ""


def test_two_properties_leave_the_key_blank():
    candidates = [_candidate("KLASCO LLC"), _candidate("KLASCO LLC", property_id="mar:1")]
    out = resolve_residential_property(pd.DataFrame([_row("Klasco", candidates)]))
    assert out.iloc[0].property_id == ""
    assert out.iloc[0].confidence == "NO_MATCH"


def test_unrouted_row_gets_a_key_but_never_a_party():
    out = resolve_residential_property(pd.DataFrame([_row("Klasco", [_candidate("KLASCO LLC")],
                                                          routed=False, confidence="REVIEW")]))
    assert out.iloc[0].property_id == "mar:77271"
    assert out.iloc[0].confidence == "REVIEW"


def test_property_without_a_party_rises_to_review():
    """Owner, 2026-10-29: a property to confirm is something to review. This
    row kept NO_MATCH before that ruling."""
    out = resolve_residential_property(pd.DataFrame([_row("my landlord", [_candidate("KLASCO LLC")])]))
    row = out.iloc[0]
    assert row.resolution_notes == "residential_property_only"
    assert row.confidence == "REVIEW"
    assert row.entity_id is None
