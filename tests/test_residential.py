"""Focused tests for the isolated, reviewer-facing residential lookup lane."""

import json

import pandas as pd
import pytest

from src.residential import (
    RELATIONSHIP_COLUMNS,
    ResidentialIndex,
    candidate_from_json,
    candidate_to_json,
    candidates_from_json,
    candidates_to_json,
    is_residential_complaint,
    property_address_key,
    property_address_keys,
)


def _relationship(**changes):
    row = {
        "property_id": "P-100",
        "mar_id": "MAR-100",
        "ssl": "0123 0800",
        "premise_address": "1000 14th Street NW, Apartment 301",
        "city": "Washington",
        "state": "DC",
        "zip": "20005",
        "party_id": "PARTY-ONE",
        "party_name": "Park View Owner LLC",
        "party_role": "owner",
        "party_aliases": "[\"Park View Apartments\", \"Park View\"]",
        "control_group_id": "CONTROL-42",
        "corporate_file_number": "C123456",
        "source": "OTR",
        "source_record_id": "OTR-100",
        "valid_from": "2024-01-01",
        "valid_to": "",
        "retrieved_at": "2026-09-01T12:00:00Z",
        "evidence_tier": "PRIMARY",
        "entity_type": "LLC",
        "registered_agent": "Agent Services Inc.",
        "mailing_address": "PO Box 1, Washington, DC 20001",
    }
    row.update(changes)
    return row


def _index(*rows):
    return ResidentialIndex(pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS))


def test_property_address_key_ignores_unit_but_preserves_quadrant():
    assert property_address_key("1000 14th Street NW, Apt 301") == "1000 14TH ST NW"
    assert property_address_key("1000 14th St SE, Unit 9") == "1000 14TH ST SE"


def test_lookup_by_address_is_unit_insensitive_and_rejects_quadrant_conflict():
    index = _index(_relationship())

    candidates = index.lookup(address="1000 14th St NW #9", name="Park View")

    assert [candidate.party_id for candidate in candidates] == ["PARTY-ONE"]
    assert candidates[0].name_score == 100.0
    assert index.lookup(address="1000 14th St SE #9", name="Park View") == []


def test_name_is_ranked_only_after_a_property_is_identified():
    index = _index(
        _relationship(),
        _relationship(
            property_id="P-200",
            mar_id="MAR-200",
            ssl="0123 0801",
            premise_address="2000 14th Street NW",
            party_id="PARTY-TWO",
            party_name="Unrelated Management Company",
            party_role="manager",
            party_aliases="[]",
            source_record_id="OTR-200",
        ),
    )

    # The entered name exactly identifies the P-200 manager, but the property
    # locator is P-100.  A global party-name search would return PARTY-TWO;
    # property-first lookup exposes only the P-100 owner as a review lead.
    candidates = index.lookup(address="1000 14th St NW", name="Unrelated Management Company")

    assert [candidate.property_id for candidate in candidates] == ["P-100"]
    assert [candidate.party_id for candidate in candidates] == ["PARTY-ONE"]
    assert index.lookup(name="Unrelated Management Company") == []


def test_mar_and_ssl_locators_work_without_a_street_address():
    index = _index(_relationship())

    assert [candidate.party_id for candidate in index.lookup(mar_id="mar-100")] == ["PARTY-ONE"]
    assert [candidate.party_id for candidate in index.lookup(ssl="0123 0800")] == ["PARTY-ONE"]
    # Conflicting stable locators do not broaden to a union of properties.
    assert index.lookup(mar_id="MAR-100", ssl="not-this-property") == []


def test_aliases_are_ranked_as_names_but_do_not_change_legal_party_identity():
    index = _index(_relationship())

    candidate = index.lookup(address="1000 14th St NW", name="Park View Apartments")[0]

    assert candidate.party_id == "PARTY-ONE"
    assert candidate.party_name == "Park View Owner LLC"
    assert candidate.party_aliases == ("Park View Apartments", "Park View")
    assert candidate.name_score == 100.0


@pytest.mark.parametrize(
    "entered_name",
    [
        "Greystar",
        "Graystar",
        "Grey Star",
        "Greystar Property Management",
        "Greystar Management Services LP",
        "GREYSTAR MANAGEMENT SERVICES, L.P.",
    ],
)
def test_greystar_variations_rank_the_manager_without_merging_property_owner(
    entered_name,
):
    index = _index(
        _relationship(
            premise_address="300 Neal Place NE",
            party_id="GREYSTAR-MANAGER",
            party_name="Greystar Management Services, L.P.",
            party_role="property_manager",
            party_aliases='["Greystar", "Greystar Property Management", "Grey Star"]',
            control_group_id="",
            source="RentRegistry",
            source_record_id="RR-THEORY-MANAGER",
        ),
        _relationship(
            premise_address="300 Neal Place NE",
            party_id="THEORY-PROPERTY-LLC",
            party_name="350 Morse CPK Owner, LLC",
            party_role="housing_licensee",
            party_aliases='["Theory"]',
            control_group_id="",
            source="BBL",
            source_record_id="BBL-THEORY-LICENSEE",
        ),
    )

    candidates = index.lookup(address="300 Neal Pl NE", name=entered_name)

    assert [candidate.party_id for candidate in candidates] == [
        "GREYSTAR-MANAGER",
        "THEORY-PROPERTY-LLC",
    ]
    assert candidates[0].party_role == "property_manager"
    assert candidates[0].name_score >= 80.0
    assert candidates[0].control_group_id == ""
    assert candidates[1].control_group_id == ""


def test_temporal_provenance_and_json_round_trip_are_reviewer_safe():
    index = _index(_relationship(valid_to="2025-12-31", evidence_tier="OFFICIAL"))

    candidate = index.lookup(
        address="1000 14th St NW", name="Park View", as_of="2025-06-30"
    )[0]

    assert candidate.valid_from == "2024-01-01"
    assert candidate.valid_to == "2025-12-31"
    assert candidate.retrieved_at == "2026-09-01T12:00:00Z"
    assert candidate.evidence_tier == "OFFICIAL"
    assert candidate.source == "OTR"
    assert candidate.source_record_id == "OTR-100"
    assert candidate.as_of == "2025-06-30"
    assert candidate_from_json(candidate_to_json(candidate)) == candidate
    assert candidates_from_json(candidates_to_json([candidate])) == [candidate]
    assert candidates_from_json("") == []
    assert json.loads(candidate_to_json(candidate))["party_aliases"] == ["Park View Apartments", "Park View"]
    assert index.lookup(address="1000 14th St NW", as_of="2026-01-01") == []


def test_party_roles_are_preserved_and_same_party_role_property_is_deduplicated():
    index = _index(
        _relationship(evidence_tier="WEAK", source_record_id="weak-record"),
        _relationship(evidence_tier="PRIMARY", source_record_id="primary-record"),
        _relationship(
            party_role="manager",
            source="RentRegistry",
            source_record_id="manager-record",
            evidence_tier="PRIMARY",
            # A shared agent/address are attributes only.  They must not merge
            # the manager into the owner or derive a control-group value.
            control_group_id="",
        ),
    )

    candidates = index.lookup(address="1000 14th St NW")

    assert index.relationship_count == 2
    assert [(candidate.party_id, candidate.party_role) for candidate in candidates] == [
        ("PARTY-ONE", "manager"),
        ("PARTY-ONE", "owner"),
    ]
    owner = next(candidate for candidate in candidates if candidate.party_role == "owner")
    manager = next(candidate for candidate in candidates if candidate.party_role == "manager")
    assert owner.source_record_id == "primary-record"
    assert owner.evidence_tier == "PRIMARY"
    assert manager.control_group_id == ""
    assert manager.registered_agent == owner.registered_agent


def test_one_owner_of_two_condo_units_keeps_both_units():
    """OTR keys a unit owner's party_id on name and mailing address alone, so two
    units with one owner share it; each unit must still reach the reviewer.
    A repeated record of the same unit still collapses."""
    unit = dict(party_role="unit_owner", source="OTR")
    index = _index(
        _relationship(**unit, source_record_id="otr:0001 2001", premise_address="1000 14th St NW Unit 203"),
        _relationship(**unit, source_record_id="otr:0001 2002", premise_address="1000 14th St NW Unit 302"),
        _relationship(**unit, source_record_id="otr:0001 2002", premise_address="1000 14th St NW Unit 302"),
    )

    assert index.relationship_count == 2
    assert sorted(c.source_record_id for c in index.lookup(address="1000 14th St NW")) == [
        "otr:0001 2001", "otr:0001 2002",
    ]


def test_residential_routing_uses_declared_categories_then_existing_name_fallback():
    assert is_residential_complaint({"complaint_category": "Residential tenancy"})
    assert is_residential_complaint({"complaint_category": "Rent control"})
    assert is_residential_complaint({"complaint_category": "Rental housing"})
    assert is_residential_complaint({"entered_business_name": "Park View Apartments"})

    assert not is_residential_complaint({"complaint_category": "Car rental"})
    assert not is_residential_complaint({"complaint_category": "Housing advocacy"})
    assert not is_residential_complaint({"entered_business_name": "Rita's Car Rentals"})
    assert not is_residential_complaint({"entered_business_name": "National Fair Housing Alliance"})


def test_residential_routing_survives_edge_punctuation():
    # Both membership tests behind this router compare strings for equality,
    # so punctuation glued to a word used to route a plainly residential row
    # to the general path: "(my landlord)" tokenized to "LANDLORD)", and
    # "(rental housing)" was not the phrase "RENTAL HOUSING".
    assert is_residential_complaint({"entered_business_name": "C.B. Thornton Realty (my landlord)"})
    assert is_residential_complaint({"complaint_category": "(Rental housing)"})
    assert is_residential_complaint({"complaint_category": "Rent control!"})

    # Widening the tokenizer must not widen the vocabulary. Declined words
    # still decline, punctuation or not, and the phrase test stays an equality
    # test: a category that says more than the phrase does not become the
    # phrase just because the extra word sits next to a dash.
    assert not is_residential_complaint({"complaint_category": "(Car rental)"})
    assert not is_residential_complaint({"entered_business_name": "Rita's Car Rentals (Adams Morgan)"})
    assert not is_residential_complaint({"complaint_category": "Rent control -- 2026 backlog"})


# --- glued quadrant/unit (P1) -------------------------------------------------


def test_property_address_key_survives_a_glued_unit_number():
    # Before the split, every one of these keyed to "2835 GAINESVILLE ST" --
    # quadrant gone, and 4 of 3,000 probed real addresses found their building.
    for typed in [
        "2835 Gainesville St SE304",
        "2835 Gainesville St SE-304",
        "2835 Gainesville St SE.304",
        "2835 Gainesville St SE304B",
        "2835 Gainesville St Southeast304",
        "2835 Gainesville St se304",
        "2835 Gainesville St SE304, Washington DC 20020",
    ]:
        assert property_address_key(typed) == "2835 GAINESVILLE ST SE", typed


def test_property_address_key_recovers_a_lettered_street_with_a_glued_unit():
    # "70 N St SE304" keyed to the empty string: the single-letter street name
    # and the glued quadrant defeated the parse together, so the failure was
    # total rather than degraded. The quadrant has to come back with the key.
    key = property_address_key("70 N St SE304")
    assert key, "a glued unit on a lettered street must not empty the key"
    assert key.endswith(" SE"), key


def test_property_address_key_agrees_with_the_separated_twin():
    # A fix that produced a different-but-non-empty key would still miss: the
    # glued form must land on the key the separated form already produces.
    for glued, separated in [
        ("2835 Gainesville St SE304", "2835 Gainesville St SE Apt 304"),
        ("1000 14th Street NW301", "1000 14th Street NW, Apt 301"),
        ("1000 14th St SW9", "1000 14th St SW, Unit 9"),
    ]:
        assert property_address_key(glued) == property_address_key(separated), glued


def test_property_address_key_still_refuses_to_invent_a_quadrant():
    # The split must not become a way to manufacture a directional. An address
    # typed with no quadrant at all still keys without one, which is what keeps
    # an NW complaint from matching a same-name SE street.
    assert property_address_key("2835 Gainesville St") == "2835 GAINESVILLE ST"
    assert property_address_key("2835 Gainesville St Apt 304") == "2835 GAINESVILLE ST"


def test_property_address_key_glued_form_reaches_parity_on_hard_stems():
    # The contract is parity, not perfection. These four stems still key badly
    # with an alphanumeric unit -- a lettered street name (P2) or a doubled
    # street type defeats the parse, and "510 E St SE 304B" keys to "" whether
    # the unit was typed glued or separated. MEASURED 2026-09-12: the split's
    # job is to make the glued form indistinguishable from the separated one,
    # and it does that here too. What remains is a defect in the separated
    # path, and it is not P1's to fix.
    for stem in [
        "510 E St SE",
        "1609 T SE",
        "1020 3RD St St SE",
        "1108 Holbrook St Northeast NE",
    ]:
        assert property_address_key(f"{stem}304B") == property_address_key(f"{stem} 304B"), stem


def test_property_address_key_spelled_street_type_keeps_the_street_name():
    # P2. "70 N Street SE" keyed to '70 STREET SE' until 2026-09-12 -- the
    # street's own name deleted and a street-type word left standing in its
    # place. The two spellings are the same building and must key alike.
    assert property_address_key("70 N Street SE") == "70 N ST SE"
    assert property_address_key("70 N Street SE") == property_address_key("70 N St SE")
    assert property_address_key("3533 W Place NW") == property_address_key("3533 W Pl NW")


def test_property_address_key_separates_north_from_south_carolina():
    # The collision this fix exists to close: two different buildings on two
    # different streets shared one key. MEASURED 2026-09-12 -- 914 and 322 are
    # the only two house numbers where both streets carry the same number, and
    # handing a North Carolina Ave tenant the South Carolina Ave landlord is
    # exactly the harm "a quadrant is never discarded" was written to prevent.
    assert property_address_key("914 NORTH CAROLINA AVE SE") != property_address_key(
        "914 SOUTH CAROLINA AVE SE"
    )
    assert property_address_key("322 NORTH CAROLINA AVE SE") != property_address_key(
        "322 SOUTH CAROLINA AVE SE"
    )


def test_property_address_key_reads_both_spellings_of_a_named_directional():
    # Keeping the prefix is only safe if both spellings converge on one form;
    # otherwise a tenant typing the abbreviation misses 790 stored addresses.
    for spelled, abbreviated in [
        ("1000 South Capitol St SE", "1000 S Capitol St SE"),
        ("1005 North Capitol St NE", "1005 N Capitol St NE"),
        ("4000 West Virginia Ave NE", "4000 W Virginia Ave NE"),
        ("2100 South Dakota Ave NE", "2100 S Dakota Ave NE"),
    ]:
        assert property_address_key(spelled) == property_address_key(abbreviated), spelled


def test_property_address_key_folds_a_directional_artifact_into_the_grid_street():
    # "950 N 25TH ST NW" is 25th St NW written oddly by the source. Splitting
    # it from "950 25TH ST NW" would strand the property it belongs to.
    assert property_address_key("950 N 25TH ST NW") == property_address_key("950 25TH ST NW")
    assert property_address_key("1031 NE 10TH ST NE") == property_address_key("1031 10TH ST NE")
    assert property_address_key("107 NE R ST NE") == property_address_key("107 R ST NE")


def test_property_address_key_keeps_a_half_street_number():
    # The plan folded this shape into P2: 9 1/2 St NW is a real DC street and
    # the 9 was being dropped along with the quadrant P1 restored.
    assert property_address_key("1915 9 1/2 St NW") == "1915 9 1/2 ST NW"
    assert property_address_key("1915 9 1/2 Street NW") == "1915 9 1/2 ST NW"


def test_property_address_key_still_refuses_an_unparseable_source_address():
    # "0 NE" is one of the 35 unparseable source rows (P6). A directional in
    # the pre-directional slot is not a street name, so this stays unkeyable.
    assert property_address_key("0 NE") == ""
    assert property_address_key("3527 NW") == ""


def test_property_address_key_glued_quadrant_survives_the_predirectional_repair():
    # P1 non-regression: the two repairs now run over the same parse.
    assert property_address_key("2835 Gainesville St SE304") == "2835 GAINESVILLE ST SE"
    assert property_address_key("70 N St SE304") == "70 N ST SE"


def test_property_address_keys_registers_a_doubled_address_under_both_endpoints():
    # P4: a stored address naming two house numbers ("2412 2420 Elvans Rd
    # SE") is one property, and a tenant types only one of the two numbers.
    keys = property_address_keys("2412 2420 Elvans Rd SE")
    assert keys == (
        "2412 2420 ELVANS RD SE",
        "2412 ELVANS RD SE",
        "2420 ELVANS RD SE",
    )


def test_property_address_keys_handles_the_hyphenated_doubled_shape():
    assert property_address_keys("5047 - 5049 D ST SE") == (
        "5049 D ST SE",
        "5047 D ST SE",
    )
    assert property_address_keys("5408 -5412 4TH ST NW") == (
        "5412 4TH ST NW",
        "5408 4TH ST NW",
    )


def test_property_address_keys_does_not_treat_a_glued_unit_as_a_doubled_address():
    # P1's glued-quadrant-plus-unit shape ("...SE304") must never be read as
    # a second house number -- this is the exact case the fixed regex must
    # reject: "2835 Gainesville St SE304" backtracks to ("283", "5") under
    # the looser `\s*-{0,2}\s*` separator, which is why the separator
    # between the two digit groups is mandatory, not optional.
    assert property_address_keys("2835 Gainesville St SE304") == (
        "2835 GAINESVILLE ST SE",
    )


def test_property_address_keys_excludes_a_numeric_street_name():
    # "1010 25 ST NW" has two leading numeric tokens, but usaddress reads
    # the second as the street name ("25th St"), not a second house number.
    assert property_address_keys("1010 25 ST NW") == ("1010 25 ST NW",)


def test_property_address_keys_excludes_a_genuine_unit_after_a_comma():
    # SubaddressIdentifier can legitimately hold a real unit number; gating
    # on the raw string's own leading tokens (not on SubaddressIdentifier
    # being numeric) keeps this from being read as an invented second house
    # number.
    assert property_address_keys("4555 MacArthur Blvd NW, 00107") == (
        "4555 MACARTHUR BLVD NW",
    )


def test_property_address_keys_excludes_a_second_number_that_leaked_into_the_street_name():
    # Documented residual (not fixed by design): usaddress sometimes folds
    # the second house number into StreetName instead of AddressNumber or
    # SubaddressIdentifier. Reconstructing the true street name needs a
    # gazetteer, not a regex, so this stays a single key rather than a
    # guessed pair.
    assert property_address_keys("100 104 Irvington St SW") == (
        "100 104 IRVINGTON ST SW",
    )


def test_property_address_keys_dedupes_identical_endpoints():
    # A degenerate doubled address whose two numbers are the same must not
    # produce a redundant duplicate key.
    assert property_address_keys("2412 2412 Elvans Rd SE") == ("2412 ELVANS RD SE",)


def test_a_property_stored_under_a_doubled_address_is_findable_by_either_number():
    # Build-side integration: the property is stored once, under the address
    # exactly as OTR wrote it, but a tenant typing only one of the two house
    # numbers must still reach it. The query side is untouched --
    # property_address_key (singular) still resolves one key in, one key
    # out; the extra findability comes entirely from what the build side
    # registered the property under.
    index = _index(_relationship(premise_address="2412 2420 Elvans Rd SE"))

    for query in ("2412 Elvans Rd SE", "2420 Elvans Rd SE", "2412 2420 Elvans Rd SE"):
        candidates = index.lookup(address=query, name="Park View")
        assert [c.party_id for c in candidates] == ["PARTY-ONE"], query

    assert index.lookup(address="2416 Elvans Rd SE", name="Park View") == []


def test_a_quadrant_less_key_is_suppressed_when_the_property_has_a_quadrant_bearing_one():
    # Two source rows for the same building: one spells out the quadrant, one
    # drops it -- a source data inconsistency, not a parse defect (P5/B2).
    # The quadrant-less key must not become a second, unguarded way in to a
    # property that a correctly-typed address already reaches.
    index = _index(
        _relationship(
            property_id="P-100",
            party_id="PARTY-ONE",
            party_role="owner",
            premise_address="1000 14th Street NW",
        ),
        _relationship(
            property_id="P-100",
            party_id="PARTY-TWO",
            party_role="registered_agent",
            premise_address="1000 14th Street",
        ),
    )
    with_quadrant = index.lookup(address="1000 14th St NW", name="Park View")
    assert {c.party_id for c in with_quadrant} == {"PARTY-ONE", "PARTY-TWO"}
    assert index.lookup(address="1000 14th St", name="Park View") == []


def test_a_quadrant_less_key_survives_when_the_property_has_no_quadrant_anywhere():
    # Suppressing this key would make the property unreachable by address at
    # all -- a real recall loss for a safety gain that cannot apply, since
    # there is no quadrant-bearing key for this property to leak into.
    index = _index(_relationship(premise_address="2000 U Street"))

    candidates = index.lookup(address="2000 U St", name="Park View")

    assert [c.party_id for c in candidates] == ["PARTY-ONE"]


def test_an_ambiguous_quadrant_less_key_returns_no_property_lead():
    # The incomplete address belongs to one source property, while its NW form
    # belongs to another. Returning the incomplete property's party for a
    # tenant who omitted NW would be a wrong-landlord suggestion, so the
    # address-only lookup must fail closed until the quadrant is known.
    index = _index(
        _relationship(
            property_id="P-NW",
            mar_id="MAR-NW",
            ssl="SSL-NW",
            premise_address="1000 14th Street NW",
            party_id="PARTY-NW",
        ),
        _relationship(
            property_id="P-UNSPECIFIED",
            mar_id="MAR-UNSPECIFIED",
            ssl="SSL-UNSPECIFIED",
            premise_address="1000 14th Street",
            party_id="PARTY-UNSPECIFIED",
        ),
    )

    assert index.lookup(address="1000 14th St", name="Park View") == []
    assert [c.party_id for c in index.lookup(address="1000 14th St NW")] == ["PARTY-NW"]


def test_ambiguous_address_does_not_disable_a_stable_locator_used_alone():
    # Staff can still recover either property through a stable source ID. An
    # ambiguous address supplied alongside that ID remains a conflict and
    # therefore returns nothing under property_ids()'s intersection contract.
    index = _index(
        _relationship(
            property_id="P-NW",
            mar_id="MAR-NW",
            ssl="SSL-NW",
            premise_address="1000 14th Street NW",
            party_id="PARTY-NW",
        ),
        _relationship(
            property_id="P-UNSPECIFIED",
            mar_id="MAR-UNSPECIFIED",
            ssl="SSL-UNSPECIFIED",
            premise_address="1000 14th Street",
            party_id="PARTY-UNSPECIFIED",
        ),
    )

    assert index.property_ids(mar_id="MAR-UNSPECIFIED") == frozenset({"P-UNSPECIFIED"})
    assert index.property_ids(mar_id="MAR-UNSPECIFIED", address="1000 14th St") == frozenset()


def test_a_party_named_only_with_punctuation_scores_none_instead_of_crashing():
    # MEASURED 2026-09-13: 27 parties in the combined residential index carry a
    # party_name of "." or "," from the Rent Registry source. normalize_name
    # reduces each to "", so the scoring comprehension in lookup() filtered
    # every candidate name out and max() raised ValueError on an empty
    # sequence. The lane reached this only when a complainant name was typed,
    # which is why no CLI probe had ever hit it and the Streamlit page did --
    # 1000 NEW JERSEY AVE SE, 188 leads, is one of the 27 addresses that reach
    # such a party. The lead must still come back: a party the registry names
    # badly is still on the record, and dropping it would hide it from review.
    index = _index(
        _relationship(
            party_id="PARTY-PUNCT",
            party_name=".",
            party_aliases="[]",
            party_role="registered_agent",
        )
    )

    candidates = index.lookup(address="1000 14th St NW", name="Park View")

    assert [c.party_id for c in candidates] == ["PARTY-PUNCT"]
    # None, not 0.0 -- the same value the field carries when no name was typed,
    # which app.py::render_residential_records reads as "no score to show".
    assert candidates[0].name_score is None


def test_an_unscorable_party_does_not_cost_its_neighbours_their_score():
    # The empty-name guard has to be per party. Computing the maximum across
    # the whole property, or skipping the property once one party is
    # unscorable, would drop the entered-name signal for every other party at
    # the same address -- and these addresses carry hundreds of parties.
    index = _index(
        _relationship(
            party_id="PARTY-PUNCT",
            party_name=",",
            party_aliases="[]",
            party_role="registered_agent",
        ),
        _relationship(
            party_id="PARTY-NAMED",
            party_name="Park View Owner LLC",
            party_aliases="[]",
        ),
    )

    scores = {c.party_id: c.name_score for c in index.lookup(
        address="1000 14th St NW", name="Park View Owner"
    )}

    assert set(scores) == {"PARTY-PUNCT", "PARTY-NAMED"}
    assert scores["PARTY-PUNCT"] is None
    assert scores["PARTY-NAMED"] is not None and scores["PARTY-NAMED"] > 80


# --- telling a refusal apart from absent data (P6) -----------------------------


def test_an_address_typed_without_a_quadrant_names_the_form_the_source_holds():
    # The reviewer's address is under-specified, not unknown. Saying only "no
    # party matched" blames the source for a decision this index made, and
    # hides the single word that would answer the lookup.
    index = _index(_relationship(premise_address="1000 14th Street NW"))

    assert index.lookup(address="1000 14th St") == []
    assert index.quadrant_alternatives("1000 14th St") == ("1000 14TH ST NW",)


def test_an_address_that_already_carries_its_quadrant_is_offered_nothing():
    # Nothing is missing from this address, so an empty result really is an
    # empty result and must keep reading as one.
    index = _index(_relationship(premise_address="1000 14th Street NW"))

    assert index.quadrant_alternatives("1000 14th St NW") == ()


def test_an_address_the_source_never_held_is_offered_nothing():
    index = _index(_relationship(premise_address="1000 14th Street NW"))

    assert index.quadrant_alternatives("77 Nowhere Ave") == ()
    assert index.quadrant_alternatives("") == ()


def test_every_quadrant_of_one_street_number_is_offered_in_sorted_order():
    # Two quadrants of one street number are two different buildings. Offering
    # only the first would make the guess this lane exists to refuse, so the
    # reviewer is shown both and asked which.
    index = _index(
        _relationship(
            property_id="P-NE", party_id="PARTY-NE", premise_address="1000 14th Street NE"
        ),
        _relationship(
            property_id="P-NW", party_id="PARTY-NW", premise_address="1000 14th Street NW"
        ),
    )

    assert index.quadrant_alternatives("1000 14th St") == (
        "1000 14TH ST NE",
        "1000 14TH ST NW",
    )


def test_a_withheld_ambiguous_key_still_names_the_quadrant_that_survived():
    # The fail-closed branch: the quadrant-less key named one property and its
    # NW form names another, so the key was removed outright. The reviewer who
    # typed it is the one person who can resolve it, and until now was the one
    # person told nothing was there.
    index = _index(
        _relationship(
            property_id="P-NW",
            mar_id="MAR-NW",
            ssl="SSL-NW",
            premise_address="1000 14th Street NW",
            party_id="PARTY-NW",
        ),
        _relationship(
            property_id="P-BARE",
            mar_id="MAR-BARE",
            ssl="SSL-BARE",
            premise_address="1000 14th Street",
            party_id="PARTY-BARE",
        ),
    )

    assert index.lookup(address="1000 14th St") == []
    assert "1000 14TH ST" in index._withheld_addresses
    assert index.quadrant_alternatives("1000 14th St") == ("1000 14TH ST NW",)


def test_a_suppressed_form_is_never_offered_back_as_a_suggestion():
    # The suggestion list is built from the surviving map, not the raw one. A
    # form this pass just removed must not reappear as advice to type it.
    index = _index(_relationship(premise_address="2000 U Street"))

    for stem, forms in index._quadrant_forms.items():
        assert all(form in index._by_address for form in forms), stem


def test_the_measured_suppression_figures_still_reproduce():
    """THE COMMENT IS THE ORACLE.

    The figures these docstrings carried before 2026-09-13 did not reproduce
    against the sources they described -- they survived a change to the very
    function they documented. Every figure asserted here is recomputed from a
    live index, so the next divergence fails a test rather than being read
    aloud to the Head of IT.
    """
    from src.residential import _drop_unsafe_quadrantless_keys
    from src.residential_sources import RESIDENTIAL_SOURCE_PATHS, build_index
    from src.residential_sources import sources_version

    if sources_version(RESIDENTIAL_SOURCE_PATHS) == "missing":
        pytest.skip("residential reference sources are absent (gitignored)")

    def flattened(text: str) -> str:
        """Compare against the prose, not against its line breaks."""
        return " ".join(text.split())

    index = build_index(RESIDENTIAL_SOURCE_PATHS)
    suppression_doc = flattened(_drop_unsafe_quadrantless_keys.__doc__)
    alternatives_doc = flattened(ResidentialIndex.quadrant_alternatives.__doc__)

    surviving = len(index._by_address)
    withheld = len(index._withheld_addresses)
    nameable = sum(1 for forms in index._withheld_addresses.values() if forms)
    stems = len(index._quadrant_forms)
    plural = sum(1 for forms in index._quadrant_forms.values() if len(forms) > 1)

    assert f"{surviving:,}" in suppression_doc
    assert f"{surviving + withheld:,}" in suppression_doc
    assert f"**{withheld} keys are withheld**" in suppression_doc

    assert f"{stems:,}" in alternatives_doc
    assert f"{stems - nameable:,}" in alternatives_doc
    assert f"{nameable} of" in alternatives_doc
    assert f"{plural} stems" in alternatives_doc
