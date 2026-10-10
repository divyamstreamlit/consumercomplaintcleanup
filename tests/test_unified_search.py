"""The opt-in unified search (src/unified_search.py).

The fixtures are invented: a small registry, a small housing index and an
office name list that maps "XY Realty" to the Delta Pearl Apartments building.
Nothing here reads the office's real list.
"""

import json

import pandas as pd
import pytest
from rapidfuzz import fuzz

import src.unified_search as unified
from src.clean_names import build_name_choices, token_document_frequency
from src.config import UNIFIED_SEARCH_ENV
from src.decision import Context
from src.disambiguate import build_street_suffix_index
from src.llm_review import REDACTED_PARTY_NAME
from src.residential import RELATIONSHIP_COLUMNS, ResidentialIndex
from src.unified_search import (
    ADDR_SAME_BUILDING,
    LANE_HOUSING,
    LANE_STOREFRONT,
    NAME_NONE,
    NICKNAME_CAP,
    OfficeNames,
    UnifiedCandidate,
    apply_unified_search,
    load_business_locations,
    load_office_names,
    parse_office_names,
    rank_candidates,
    search_row,
    unified_search_enabled,
)

FIXTURE_LIST = "tests/fixtures/office_names_example.csv"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _registry() -> pd.DataFrame:
    rows = [
        ("BLFIX1", "Pearl Street Cafe LLC", "100 PEARL STREET NW"),
        ("BLFIX2", "Pearl Street Leasing Office", "100 PEARL STREET NW"),
        ("BLFIX3", "Harbor Dental Group", "500 HARBOR STREET SE"),
        ("BLFIX4", "Pearl Street Parking Office", "100 PEARL STREET NW"),
    ]
    return pd.DataFrame(
        [(i, n, a, "Washington", "DC", "20001", "Retail") for i, n, a in rows],
        columns=["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"],
    )


def _relationship(**values):
    row = {column: "" for column in RELATIONSHIP_COLUMNS}
    row.update(values)
    return row


@pytest.fixture(scope="module")
def registry():
    return _registry()


@pytest.fixture(scope="module")
def ctx(registry):
    return Context(
        reference_by_id={r.entity_id: r for r in registry.itertuples(index=False)},
        doc_freq=token_document_frequency(registry),
        name_index={},
        address_index={},
        suffix_index=build_street_suffix_index(registry),
        name_choices=build_name_choices(registry),
        registry_tokens={},
        overlap_index={},
        exact_token_entity_index={},
    )


@pytest.fixture(scope="module")
def index():
    rows = [
        _relationship(
            property_id="MAR:900", mar_id="900", premise_address="100 PEARL ST NW", party_id="P-DELTA",
            party_name="Delta Pearl Apartments LP", party_role="property_owner",
            source="dc_rentregistry", source_record_id="R1", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:900", mar_id="900", premise_address="100 PEARL ST NW", party_id="P-MGR",
            party_name="Quill Management LLC", party_role="property_manager",
            source="dc_rentregistry", source_record_id="R2", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:901", mar_id="901", premise_address="200 PEARL ST NW", party_id="P-ZED",
            party_name="Zed Holdings LLC", party_role="property_owner",
            source="dc_rentregistry", source_record_id="R3", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:901", mar_id="901", premise_address="200 PEARL ST NW", party_id="P-DELTA",
            party_name="Delta Pearl Apartments LP", party_role="property_owner",
            source="dc_rentregistry", source_record_id="R4", evidence_tier="strong",
        ),
    ]
    return ResidentialIndex(pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS))


LOCATIONS = {"BLFIX1": ("900", "0001    0001"), "BLFIX2": ("900", "0001    0001"), "BLFIX4": ("900", "0001    0001")}


def _names(*lines) -> OfficeNames:
    frame = pd.DataFrame(lines, columns=["nickname", "target_type", "target_id"])
    return parse_office_names(frame)


def _row(name, address, entity_id="", confidence="NO_MATCH", note="", suggested=""):
    return pd.Series({
        "entered_business_name": name, "entered_address": address, "entity_id": entity_id or None,
        "suggested_entity_id": suggested or None, "confidence": confidence, "resolution_notes": note,
        "suggested_name": "", "suggested_address": "",
    })


def _search(row, ctx, registry, index, names):
    return search_row(row, ctx, registry, index=index, office_names=names, locations=LOCATIONS)


def _result(*rows) -> pd.DataFrame:
    return pd.DataFrame(list(rows))


def _apply(rows, ctx, registry, index, names):
    return apply_unified_search(
        _result(*rows), registry, ctx, index=index, office_names=names, locations=LOCATIONS
    )


# ---------------------------------------------------------------------------
# The switch
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value, expected", [
    ("1", True), ("true", True), ("YES", True), ("on", True),
    ("", False), ("0", False), ("off", False), ("no", False),
])
def test_the_environment_switch_reads_the_usual_spellings(monkeypatch, value, expected):
    monkeypatch.setenv(UNIFIED_SEARCH_ENV, value)
    assert unified_search_enabled() is expected


def test_the_switch_is_off_when_the_variable_is_unset(monkeypatch):
    monkeypatch.delenv(UNIFIED_SEARCH_ENV, raising=False)
    assert unified_search_enabled() is False


def test_switch_off_adds_no_column_and_changes_no_cell(registry_df, registry_indexes, monkeypatch):
    from src.pipeline import process_complaints

    monkeypatch.delenv(UNIFIED_SEARCH_ENV, raising=False)
    complaints = pd.DataFrame({
        "entered_business_name": ["Maketto", "my landlord", "Starbucks"],
        "entered_address": ["1351 H St NE", "715 55th St NE", "1501 Connecticut Ave NW"],
    })
    default = process_complaints(complaints, registry_df, **registry_indexes).drop(columns="run_id")
    off = process_complaints(complaints, registry_df, unified_search=False, **registry_indexes).drop(columns="run_id")
    assert not [c for c in default.columns if c.startswith("unified_")]
    pd.testing.assert_frame_equal(default, off)


def test_switch_on_with_no_office_list_leaves_every_decision_alone(registry_df, registry_indexes, monkeypatch):
    from src.pipeline import process_complaints

    monkeypatch.setattr(unified, "load_office_names", lambda path=unified.OFFICE_NAMES_PATH: OfficeNames())
    monkeypatch.setattr(unified, "get_housing_index", lambda: None)
    complaints = pd.DataFrame({
        "entered_business_name": ["Maketto", "my landlord", "Starbucks", "Pupatella Pizza"],
        "entered_address": ["1351 H St NE", "715 55th St NE", "1501 Connecticut Ave NW", "301 Massachusetts Ave NE"],
    })
    off = process_complaints(complaints, registry_df, unified_search=False, **registry_indexes).drop(columns="run_id")
    on = process_complaints(complaints, registry_df, unified_search=True, **registry_indexes).drop(columns="run_id")
    assert set(on.columns) - set(off.columns) == set(unified.OUTPUT_COLUMNS)
    pd.testing.assert_frame_equal(on[off.columns], off)


def test_the_clustered_path_runs_the_pass_once_on_the_final_rows(registry_df, monkeypatch):
    from src.pipeline import process_complaints_clustered

    monkeypatch.setenv(UNIFIED_SEARCH_ENV, "1")
    monkeypatch.setattr(unified, "load_office_names", lambda path=unified.OFFICE_NAMES_PATH: OfficeNames())
    monkeypatch.setattr(unified, "get_housing_index", lambda: None)
    complaints = pd.DataFrame({
        "entered_business_name": ["Maketto", "Maketto DC"],
        "entered_address": ["1351 H St NE", "1351 H St NE"],
    })
    result = process_complaints_clustered(complaints, registry_df)
    assert set(unified.OUTPUT_COLUMNS) <= set(result.columns)
    assert result["unified_top_lane"].tolist() == [LANE_STOREFRONT, LANE_STOREFRONT]


# ---------------------------------------------------------------------------
# The office name list
# ---------------------------------------------------------------------------


def test_the_example_list_loads_with_its_four_rows():
    names = load_office_names(FIXTURE_LIST)
    assert len(names) == 4
    assert names.problems == ()
    assert {e.target_type for e in names.entries} == {"property", "entity", "party"}


def test_a_missing_list_is_an_empty_list(tmp_path):
    names = load_office_names(str(tmp_path / "nope.csv"))
    assert len(names) == 0 and names.find_hits("XY Realty") == []


def test_the_list_needs_its_three_required_columns():
    with pytest.raises(ValueError, match="target_id"):
        parse_office_names(pd.DataFrame({"nickname": ["XY"], "target_type": ["entity"]}))


def test_unusable_rows_are_skipped_and_reported():
    frame = pd.DataFrame(
        [("", "entity", "E1"), ("XY", "building", "E1"), ("XY", "entity", "E1"), ("xy", "entity", "e1"), ("QQ", "entity", "")],
        columns=["nickname", "target_type", "target_id"],
    )
    names = parse_office_names(frame)
    assert len(names) == 1
    assert len(names.problems) == 4


@pytest.mark.parametrize("entered", [
    "XY Realty",
    "my landlord XY Realty",
    "the xy realty (my landlord)",
    "Complaint about XY REALTY, Unit 4",
])
def test_a_nickname_matches_anywhere_in_the_entered_name(entered):
    hits = load_office_names(FIXTURE_LIST).find_hits(entered)
    assert {h.target_id for h in hits} == {"MAR:900", "BLFIX2"}


def test_a_nickname_needs_its_words_whole_and_in_order():
    names = load_office_names(FIXTURE_LIST)
    doc_freq = {"REALTY": 40}  # the pipeline always passes it; "Realty" alone is generic
    assert names.find_hits("XYZ Realty", doc_freq) == []
    assert names.find_hits("Realty XY", doc_freq) == []
    assert names.find_hits("XY Real", doc_freq) == []


def test_the_longest_nickname_claims_its_words():
    names = _names(("XY", "entity", "E1"), ("XY Realty", "entity", "E2"))
    assert [h.target_id for h in names.find_hits("the XY Realty office")] == ["E2"]
    assert [h.target_id for h in names.find_hits("the XY office")] == ["E1"]


def test_a_nickname_of_only_generic_words_is_ignored():
    names = load_office_names(FIXTURE_LIST)
    doc_freq = {"REALTY": 40}
    assert names.find_hits("Realty", doc_freq) == []
    assert {h.target_id for h in names.find_hits("XY Realty", doc_freq)} == {"MAR:900", "BLFIX2"}


def test_stale_targets_are_named(ctx, index):
    names = _names(("A", "entity", "BLFIX1"), ("B", "entity", "GONE"), ("C", "property", "MAR:900"),
                   ("D", "property", "MAR:404"), ("E", "party", "P-DELTA"), ("F", "party", "P-NONE"))
    stale = names.stale_targets(ctx.reference_by_id, index)
    assert sorted(e.nickname for e in stale) == ["B", "D", "F"]
    assert sorted(e.nickname for e in names.stale_targets(ctx.reference_by_id, None)) == ["B", "C", "D", "E", "F"]


def test_a_missing_location_file_is_an_empty_table(tmp_path):
    assert load_business_locations(str(tmp_path / "nope.csv")) == {}


# ---------------------------------------------------------------------------
# The housing index's new keyed lookups
# ---------------------------------------------------------------------------


def test_relationships_at_and_party_properties(index):
    assert len(index.relationships_at("mar:900")) == 2
    assert index.relationships_at("MAR:404") == ()
    assert index.party_properties("p-delta") == frozenset({"MAR:900", "MAR:901"})
    assert index.party_properties("nobody") == frozenset()


def test_lookup_properties_matches_lookup_at_the_same_property(index):
    by_address = index.lookup({"entered_address": "100 Pearl St NW", "entered_business_name": "Delta Pearl"})
    by_key = index.lookup_properties(["MAR:900"], name="Delta Pearl")
    assert [c.to_dict() for c in by_key] == [c.to_dict() for c in by_address]


def test_lookup_properties_can_keep_one_party_and_ignores_unknown_keys(index):
    found = index.lookup_properties(["MAR:900", "MAR:901", "MAR:404"], party_id="P-DELTA")
    assert sorted(c.property_id for c in found) == ["MAR:900", "MAR:901"]
    assert {c.party_id for c in found} == {"P-DELTA"}
    assert index.lookup_properties(["MAR:404"]) == []


# ---------------------------------------------------------------------------
# One list, two lanes
# ---------------------------------------------------------------------------


def test_housing_parties_at_the_address_join_the_storefront_candidates(ctx, registry, index):
    found = _search(_row("Pearl Street Cafe", "100 Pearl St NW", "BLFIX1", "HIGH"), ctx, registry, index, OfficeNames())
    lanes = {c.lane for c in found["ranked"]}
    assert lanes == {LANE_STOREFRONT, LANE_HOUSING}
    assert found["ranked"][0].candidate_id == "BLFIX1" and found["ranked"][0].tier == "HIGH"


def test_routing_is_a_hint_so_a_housing_candidate_can_be_reached_from_a_storefront_looking_row(ctx, registry, index):
    found = _search(_row("Delta", "100 Pearl St NW"), ctx, registry, index, OfficeNames())
    assert found["routed_lane"] == LANE_STOREFRONT
    top = found["ranked"][0]
    assert top.lane == LANE_HOUSING and top.name == "Delta Pearl Apartments LP"
    assert top.name_class >= 1 and top.address_agreement == ADDR_SAME_BUILDING


def test_a_same_building_link_explains_without_merging(ctx, registry, index):
    found = _search(_row("Pearl Street Cafe", "100 Pearl St NW", "BLFIX1", "HIGH"), ctx, registry, index, OfficeNames())
    by_key = {c.key: c for c in found["ranked"]}
    store = by_key["storefront:BLFIX1"]
    housing = [c for c in found["ranked"] if c.lane == LANE_HOUSING]
    assert housing and all(store.key in h.same_building_as for h in housing)
    assert set(store.same_building_as) == {h.key for h in housing}
    assert "not merged" in store.explanation
    # Two lanes, two kinds of id: no candidate carries the other lane's identity.
    assert store.candidate_id == "BLFIX1" and all(h.candidate_id.startswith("MAR:900|") for h in housing)


def test_housing_never_assigns_an_entity(ctx, registry, index):
    out = _apply([_row("Delta", "100 Pearl St NW")], ctx, registry, index, OfficeNames())
    assert pd.isna(out.loc[0, "entity_id"]) and out.loc[0, "confidence"] == "NO_MATCH"
    assert out.loc[0, "unified_top_lane"] == LANE_HOUSING


def test_no_housing_index_leaves_a_storefront_only_list(ctx, registry):
    found = _search(_row("Pearl Street Cafe", "100 Pearl St NW", "BLFIX1", "HIGH"), ctx, registry, None, OfficeNames())
    assert {c.lane for c in found["ranked"]} == {LANE_STOREFRONT}


# ---------------------------------------------------------------------------
# Ranking: evidence classes, never cross-lane scores
# ---------------------------------------------------------------------------


def _cand(lane, ident, score, *, name_class=1, address=ADDR_SAME_BUILDING, eligible=True, decided=False):
    c = UnifiedCandidate(lane=lane, candidate_id=ident, name=ident, address="", lane_score=score,
                         name_class=name_class, address_agreement=address, decided=decided)
    if not eligible:
        c.vetoes.append("street_name_mismatch")
    return c


def test_wratio_gives_any_containment_90_which_is_why_scores_never_cross_lanes():
    assert fuzz.WRatio("MAKETTO", "A") == 90


def test_equal_evidence_in_two_lanes_is_ordered_by_routing_not_by_score():
    storefront = _cand(LANE_STOREFRONT, "s", 10.0)
    housing = _cand(LANE_HOUSING, "h", 90.0)
    assert [c.candidate_id for c in rank_candidates([housing, storefront], routed_housing=False)] == ["s", "h"]
    assert [c.candidate_id for c in rank_candidates([storefront, housing], routed_housing=True)] == ["h", "s"]


def test_evidence_outranks_a_higher_score_in_the_other_lane():
    weak_score_strong_evidence = _cand(LANE_STOREFRONT, "s", 55.0, name_class=2)
    strong_score_no_evidence = _cand(LANE_HOUSING, "h", 90.0, name_class=NAME_NONE)
    ranked = rank_candidates([strong_score_no_evidence, weak_score_strong_evidence], routed_housing=True)
    assert ranked[0].candidate_id == "s"


def test_a_vetoed_candidate_sinks_below_every_eligible_one():
    vetoed = _cand(LANE_STOREFRONT, "v", 99.0, name_class=2, eligible=False)
    plain = _cand(LANE_HOUSING, "p", 1.0, name_class=NAME_NONE, address=0)
    assert rank_candidates([vetoed, plain], routed_housing=False)[0].candidate_id == "p"


def test_the_pipeline_decision_stays_on_top_and_a_stronger_rival_marks_the_row_contested(ctx, registry, index):
    found = _search(_row("Pearl Street Cafe LLC", "100 Pearl St NW", "BLFIX2", "MEDIUM"), ctx, registry, index, OfficeNames())
    assert found["ranked"][0].candidate_id == "BLFIX2"
    assert found["contested"] is True
    rival = next(c for c in found["ranked"] if c.candidate_id == "BLFIX1")
    assert rival.name_class == unified.NAME_EXACT


def test_a_row_is_not_contested_when_no_rival_has_stronger_evidence(ctx, registry, index):
    found = _search(_row("Pearl Street Cafe", "100 Pearl St NW", "BLFIX1", "HIGH"), ctx, registry, index, OfficeNames())
    assert found["contested"] is False


def test_a_named_candidate_outranks_an_address_only_lead_even_at_a_weaker_address():
    named_wrong_number = _cand(LANE_STOREFRONT, "s", 60.0, name_class=1, address=unified.ADDR_WRONG_NUMBER)
    lead = _cand(LANE_HOUSING, "h", 90.0, name_class=NAME_NONE, address=ADDR_SAME_BUILDING)
    assert rank_candidates([lead, named_wrong_number], routed_housing=True)[0].candidate_id == "s"


def test_the_same_building_outranks_an_exact_name_at_the_wrong_number():
    same_building = _cand(LANE_STOREFRONT, "here", 80.0, name_class=1, address=ADDR_SAME_BUILDING)
    exact_elsewhere = _cand(LANE_STOREFRONT, "there", 100.0, name_class=2, address=unified.ADDR_WRONG_NUMBER)
    assert rank_candidates([exact_elsewhere, same_building], routed_housing=False)[0].candidate_id == "here"


def test_a_street_name_in_the_name_field_is_no_evidence_for_a_party_found_by_that_address(ctx, registry):
    ev = unified._RowEvidence(_row("Home Depot 100 Pearl", "100 Pearl St NW"), "Home Depot 100 Pearl", ctx, registry, None)
    assert ev.name_class_for(["100 Pearl LLC"], LANE_HOUSING) == NAME_NONE
    assert ev.name_class_for(["Pearl Cafe LLC"], LANE_STOREFRONT) >= unified.NAME_SUPPORTED


def _generic_ctx(ctx):
    """The same context with every word of the example parties common in the registry."""
    return Context(**{**ctx.__dict__, "doc_freq": {"ENTERPRISE": 50, "INVESTMENT": 60, "PROPERTIES": 90, "REALTY": 80, "VENTURE": 40, "LLC": 5000}})


def test_a_party_named_by_all_its_generic_words_still_counts_as_named_in_the_housing_lane(ctx, registry):
    generic = _generic_ctx(ctx)
    ev = unified._RowEvidence(_row("Adams Investment Properties, my landlord", "5300 5th St NW"),
                              "Adams Investment Properties, my landlord", generic, registry, None)
    assert ev.name_class_for(["ADAMS INVESTMENT PROPERTIES LLC."], LANE_HOUSING) == unified.NAME_SUPPORTED
    assert ev.name_class_for(["ADAMS INVESTMENT PROPERTIES LLC."], LANE_STOREFRONT) == NAME_NONE


def test_shared_generic_words_alone_are_not_a_name(ctx, registry):
    generic = _generic_ctx(ctx)
    ev = unified._RowEvidence(_row("Baked by Yael, LLC", "5300 5th St NW"), "Baked by Yael, LLC", generic, registry, None)
    assert ev.name_class_for(["Columbia Realty Venture LLC."], LANE_HOUSING) == NAME_NONE
    assert not unified._core_in("PROPERTIES LLC", {"PROPERTIES", "MY", "LANDLORD"})
    assert unified._core_in("Adams Investment Properties, Inc.", {"ADAMS", "INVESTMENT", "PROPERTIES"})


def test_a_single_letter_party_name_is_no_name_evidence(ctx, registry):
    ev = unified._RowEvidence(_row("Maketto", "100 Pearl St NW"), "Maketto", ctx, registry, None)
    assert ev.name_class_for(["A"]) == NAME_NONE


# ---------------------------------------------------------------------------
# The nickname path and its cap
# ---------------------------------------------------------------------------


def test_a_nickname_reaches_a_housing_property_and_stays_at_medium(ctx, registry, index):
    names = _names(("XY Realty", "property", "MAR:900"))
    found = _search(_row("XY Realty", "100 Pearl St NW"), ctx, registry, index, names)
    reached = [c for c in found["ranked"] if unified.VIA_NICKNAME in c.via]
    assert {c.name for c in reached} == {"Delta Pearl Apartments LP", "Quill Management LLC"}
    assert all(c.nickname_only and c.tier == NICKNAME_CAP for c in reached)
    assert not any(c.tier == "HIGH" for c in found["ranked"])
    assert [h.nickname for h in found["hits"]] == ["XY Realty"]


def test_a_nickname_reaches_a_party_at_the_complaints_building_first(ctx, registry, index):
    names = _names(("Pearl Pete", "party", "P-DELTA"))
    found = _search(_row("Pearl Pete", "200 Pearl St NW"), ctx, registry, index, names)
    reached = [c for c in found["ranked"] if unified.VIA_NICKNAME in c.via]
    assert [c.candidate_id.split("|")[0] for c in reached[:1]] == ["MAR:901"]
    assert all(c.name == "Delta Pearl Apartments LP" for c in reached)


def test_a_nickname_to_a_storefront_lifts_an_unresolved_row_to_medium_never_high(ctx, registry, index):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    out = _apply([_row("XY Realty", "100 Pearl St NW")], ctx, registry, index, names)
    row = out.iloc[0]
    assert (row.entity_id, row.confidence, row.resolution_notes) == ("BLFIX2", "MEDIUM", "office_nickname")
    assert row.suggested_name == "Pearl Street Leasing Office"
    assert row.unified_nickname_hits == "XY Realty"


def test_a_nickname_never_raises_a_row_that_already_has_an_entity(ctx, registry, index):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    held = _row("XY Realty", "100 Pearl St NW", "BLFIX1", "MEDIUM", "house_number_mismatch")
    out = _apply([held], ctx, registry, index, names).iloc[0]
    assert (out.entity_id, out.confidence, out.resolution_notes) == ("BLFIX1", "MEDIUM", "house_number_mismatch")


def test_a_nickname_replaces_a_vetoed_suggestion(ctx, registry, index):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    vetoed = _row("XY Realty", "100 Pearl St NW", confidence="REVIEW", note="quadrant_conflict", suggested="BLFIX3")
    out = _apply([vetoed], ctx, registry, index, names).iloc[0]
    assert (out.entity_id, out.suggested_entity_id, out.confidence) == ("BLFIX2", None, "MEDIUM")


@pytest.mark.parametrize("address, veto", [
    ("100 Pearl St SW", "quadrant_conflict"),
    ("900 Other Ave NW", "street_name_mismatch"),
    ("100 Pearl Ave NW", "suffix_conflict"),
])
def test_every_address_veto_applies_to_a_nickname_candidate(ctx, registry, index, address, veto):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    found = _search(_row("XY Realty", address), ctx, registry, index, names)
    target = next(c for c in found["ranked"] if c.candidate_id == "BLFIX2")
    assert veto in target.vetoes and not target.eligible and target.tier == "REVIEW"
    out = _apply([_row("XY Realty", address)], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.confidence == "NO_MATCH"


def test_a_wrong_house_number_stays_eligible_and_is_noted(ctx, registry, index):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    found = _search(_row("XY Realty", "104 Pearl St NW"), ctx, registry, index, names)
    target = next(c for c in found["ranked"] if c.candidate_id == "BLFIX2")
    assert target.eligible and "house_number_mismatch" in target.cautions
    assert target.address_agreement == unified.ADDR_WRONG_NUMBER


def test_a_nickname_with_no_address_to_check_is_listed_but_not_promoted(ctx, registry, index):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    found = _search(_row("XY Realty", ""), ctx, registry, index, names)
    target = next(c for c in found["ranked"] if c.candidate_id == "BLFIX2")
    assert target.eligible and target.tier == "REVIEW"
    out = _apply([_row("XY Realty", "")], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.confidence == "NO_MATCH"


@pytest.mark.parametrize("address", ["Union Market near 5th and Neal", "100 Pearl St NW, Arlington, VA 22201"])
def test_ceilings_that_withhold_every_business_block_a_nickname(ctx, registry, index, address):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    out = _apply([_row("XY Realty", address)], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.confidence == "NO_MATCH"


@pytest.mark.parametrize("note", sorted(unified.NO_NICKNAME_PROMOTION_NOTES))
def test_deliberate_holds_are_never_overridden_by_a_nickname(ctx, registry, index, note):
    names = _names(("XY Realty", "entity", "BLFIX2"))
    out = _apply([_row("XY Realty", "100 Pearl St NW", confidence="REVIEW", note=note)], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.resolution_notes == note


def test_two_eligible_nickname_businesses_are_listed_not_chosen(ctx, registry, index):
    names = _names(("XY Realty", "entity", "BLFIX2"), ("XY Realty", "entity", "BLFIX4"))
    out = _apply([_row("XY Realty", "100 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.confidence == "NO_MATCH"
    listed = {c["id"] for c in json.loads(out.unified_candidates) if c["lane"] == LANE_STOREFRONT}
    assert {"BLFIX2", "BLFIX4"} <= listed


def test_a_nickname_found_by_name_too_is_not_nickname_only(ctx, registry, index):
    names = _names(("Pearl Street Leasing", "entity", "BLFIX2"))
    found = _search(_row("Pearl Street Leasing Office", "100 Pearl St NW"), ctx, registry, index, names)
    target = next(c for c in found["ranked"] if c.candidate_id == "BLFIX2")
    assert {unified.VIA_NAME, unified.VIA_NICKNAME} <= target.via and not target.nickname_only


def test_the_pass_leaves_the_input_frame_alone(ctx, registry, index):
    frame = _result(_row("XY Realty", "100 Pearl St NW"))
    before = frame.copy()
    apply_unified_search(frame, registry, ctx, index=index,
                         office_names=_names(("XY Realty", "entity", "BLFIX2")), locations=LOCATIONS)
    pd.testing.assert_frame_equal(frame, before)


# ---------------------------------------------------------------------------
# The housing index cache and the eval switch
# ---------------------------------------------------------------------------


def test_the_housing_index_is_none_when_no_source_is_built(monkeypatch):
    import src.residential_sources as sources

    monkeypatch.setattr(sources, "sources_version", lambda *a, **k: "missing")
    monkeypatch.setitem(unified._HOUSING_INDEX_CACHE, "key", None)
    assert unified.get_housing_index() is None


def test_the_eval_script_refuses_to_record_a_trial_run(monkeypatch):
    from scripts import eval_row

    monkeypatch.setattr("sys.argv", ["eval_row.py", "--unified-search", "--append", "x"])
    with pytest.raises(SystemExit):
        eval_row.main()
    monkeypatch.setattr("sys.argv", ["eval_row.py", "--unified-search", "--update-baseline"])
    with pytest.raises(SystemExit):
        eval_row.main()


# ---------------------------------------------------------------------------
# A nickname to housing (owner ruling 2026-10-07: raise to MEDIUM, never HIGH)
# ---------------------------------------------------------------------------


def test_a_nickname_to_a_housing_property_lifts_the_row_to_medium_without_an_entity(ctx, registry, index):
    names = _names(("XY Realty", "property", "MAR:900"))
    out = _apply([_row("XY Realty", "100 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.suggested_entity_id is None
    assert (out.confidence, out.resolution_notes) == ("MEDIUM", "office_nickname_housing")
    assert out.suggested_name in {"Delta Pearl Apartments LP", "Quill Management LLC"}
    assert out.suggested_address == "100 PEARL ST NW"


def test_a_nickname_to_a_housing_party_lifts_the_row_at_that_partys_building(ctx, registry, index):
    names = _names(("Pearl Pete", "party", "P-DELTA"))
    out = _apply([_row("Pearl Pete", "200 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id)
    assert (out.confidence, out.resolution_notes) == ("MEDIUM", "office_nickname_housing")
    assert (out.suggested_name, out.suggested_address) == ("Delta Pearl Apartments LP", "200 PEARL ST NW")


@pytest.mark.parametrize("address", ["100 Pearl St SW", "900 Other Ave NW", ""])
def test_a_housing_nickname_at_an_address_that_does_not_agree_is_listed_not_promoted(ctx, registry, index, address):
    names = _names(("XY Realty", "property", "MAR:900"))
    out = _apply([_row("XY Realty", address)], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.confidence == "NO_MATCH"


def test_one_nickname_reaching_a_business_and_a_property_is_listed_not_chosen(ctx, registry, index):
    names = _names(("XY Realty", "property", "MAR:900"), ("XY Realty", "entity", "BLFIX2"))
    out = _apply([_row("XY Realty", "100 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert pd.isna(out.entity_id) and out.confidence == "NO_MATCH"
    lanes = {c["lane"] for c in json.loads(out.unified_candidates) if "nickname" in c["via"]}
    assert lanes == {LANE_STOREFRONT, unified.LANE_HOUSING}


def test_a_housing_nickname_never_touches_a_row_that_has_an_entity(ctx, registry, index):
    names = _names(("XY Realty", "property", "MAR:900"))
    held = _row("XY Realty", "100 Pearl St NW", "BLFIX1", "MEDIUM", "house_number_mismatch")
    out = _apply([held], ctx, registry, index, names).iloc[0]
    assert (out.entity_id, out.confidence, out.resolution_notes) == ("BLFIX1", "MEDIUM", "house_number_mismatch")


# ---------------------------------------------------------------------------
# A property nickname never suggests a private person (D7, the withheld label)
# ---------------------------------------------------------------------------


def _individual_index(*parties):
    """One property at 300 Pearl St NW, carrying the given (party_id, name, role) parties."""
    rows = [
        _relationship(
            property_id="MAR:950", mar_id="950", premise_address="300 PEARL ST NW", party_id=party_id,
            party_name=name, party_role=role, source="dc_rentregistry", source_record_id=f"R-{party_id}",
            evidence_tier="strong",
        )
        for party_id, name, role in parties
    ]
    return ResidentialIndex(pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS))


def test_a_property_nickname_suggests_the_companies_name_not_the_individuals(ctx, registry):
    # Both parties tie on evidence. Their lane score (WRatio against the typed nickname) decides,
    # and it puts the individual first (MEASURED: 32.7 against 28.5), so the unfixed code named him.
    index = _individual_index(
        ("P-HECK", "HECKER, DANIEL E", "property_owner"), ("P-QUILL", "Quill Management LLC", "property_manager"),
    )
    names = _names(("XY Realty", "property", "MAR:950"))
    out = _apply([_row("XY Realty", "300 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert (out.confidence, out.resolution_notes) == ("MEDIUM", "office_nickname_housing")
    assert pd.isna(out.entity_id)
    assert (out.suggested_name, out.suggested_address) == ("Quill Management LLC", "300 PEARL ST NW")


def test_a_property_with_only_individuals_is_suggested_by_address_under_the_withheld_label(ctx, registry):
    index = _individual_index(
        ("P-HECK", "HECKER, DANIEL E", "property_owner"), ("P-ANDR", "ANDRADE, JOSE", "property_owner"),
    )
    names = _names(("XY Realty", "property", "MAR:950"))
    out = _apply([_row("XY Realty", "300 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert (out.confidence, out.resolution_notes) == ("MEDIUM", "office_nickname_housing")
    assert (out.suggested_name, out.suggested_address) == ("Individual (name withheld)", "300 PEARL ST NW")


def test_a_nickname_that_names_an_individual_party_directly_keeps_that_name(ctx, registry):
    index = _individual_index(
        ("P-HECK", "HECKER, DANIEL E", "property_owner"), ("P-QUILL", "Quill Management LLC", "property_manager"),
    )
    names = _names(("Pearl Pete", "party", "P-HECK"))
    out = _apply([_row("Pearl Pete", "300 Pearl St NW")], ctx, registry, index, names).iloc[0]
    assert (out.confidence, out.resolution_notes) == ("MEDIUM", "office_nickname_housing")
    assert (out.suggested_name, out.suggested_address) == ("HECKER, DANIEL E", "300 PEARL ST NW")


# ---------------------------------------------------------------------------
# The serialised candidate list withholds individuals' names
# ---------------------------------------------------------------------------


def test_the_candidate_column_withholds_an_individuals_name_and_keeps_the_party_findable(ctx, registry):
    index = _individual_index(
        ("P-HECK", "HECKER, DANIEL E", "property_owner"), ("P-QUILL", "Quill Management LLC", "property_manager"),
    )
    names = _names(("XY Realty", "property", "MAR:950"))
    out = _apply([_row("XY Realty", "300 Pearl St NW")], ctx, registry, index, names).iloc[0]
    listed = [c for c in json.loads(out.unified_candidates) if c["lane"] == LANE_HOUSING]
    heck = next(c for c in listed if "P-HECK" in c["id"])
    quill = next(c for c in listed if "P-QUILL" in c["id"])
    assert heck["name"] == REDACTED_PARTY_NAME
    assert "HECKER" not in out.unified_candidates
    assert (heck["role"], heck["source"]) == ("property_owner", "dc_rentregistry")
    assert heck["id"].startswith("MAR:950|P-HECK|property_owner|")
    assert quill["name"] == "Quill Management LLC"


def test_to_dict_redacts_only_an_individual_candidate():
    person = UnifiedCandidate(
        lane=LANE_HOUSING, candidate_id="MAR:950|P-HECK|property_owner|R-1", name="HECKER, DANIEL E",
        address="300 PEARL ST NW", role="property_owner", source="dc_rentregistry", individual=True,
    )
    company = UnifiedCandidate(
        lane=LANE_HOUSING, candidate_id="MAR:950|P-QUILL|property_manager|R-2", name="Quill Management LLC",
        address="300 PEARL ST NW", role="property_manager", source="dc_rentregistry", individual=False,
    )
    assert person.to_dict()["name"] == REDACTED_PARTY_NAME
    assert company.to_dict()["name"] == "Quill Management LLC"
    assert person.name == "HECKER, DANIEL E"  # the in-memory name is untouched
    assert person.to_dict()["id"] == person.candidate_id


def test_a_missing_office_list_is_reported_once(tmp_path, caplog):
    path = str(tmp_path / "office_names.csv")
    unified._missing_list_reported.discard(path)
    with caplog.at_level("WARNING", logger=unified.__name__):
        assert len(load_office_names(path)) == 0
        assert len(load_office_names(path)) == 0
    messages = [r.getMessage() for r in caplog.records if "no office list found" in r.getMessage()]
    assert len(messages) == 1 and path in messages[0]


def test_the_example_office_list_parses_with_no_problems():
    parsed = load_office_names("data/reference/office_names.example.csv")
    assert len(parsed) == 3 and parsed.problems == ()
