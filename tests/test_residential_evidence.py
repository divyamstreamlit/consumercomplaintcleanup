"""The housing evidence step (src/residential_evidence.py), apart from any UI.

The routing step attaches property parties and never moves a decision. The
promotion step lifts a REVIEW storefront row to MEDIUM when the rental
registry confirms it. `attach_residential_evidence` is both, in that order,
and must give the reviewer app what its old in-file function gave: PINNED
holds that function's output on the fixture below, captured before it moved.
"""

import pandas as pd
import pytest

from src.config import MEDIUM_SCORE_THRESHOLD
from src.llm_review import HELD_CONFIDENCE
from src.residential import RELATIONSHIP_COLUMNS, ResidentialIndex, candidates_from_json
from src.residential_evidence import (
    PROMOTION_COLUMNS,
    RESIDENTIAL_RECLASSIFY_NAME_SCORE,
    ROUTING_COLUMNS,
    STOREFRONT_MISS_CONFIDENCE,
    attach_residential_evidence,
    attach_residential_routing,
    full_name_score,
    promote_residential_matches,
    resolve_residential_property,
)


def _relationship(**values):
    row = {column: "" for column in RELATIONSHIP_COLUMNS}
    row.update(values)
    return row


@pytest.fixture(scope="module")
def index():
    rows = [
        _relationship(
            property_id="MAR:1", mar_id="1", premise_address="2020 F ST NW", party_id="P1",
            party_name="Avalon Statesman LLC", party_role="property_owner",
            party_aliases='["The Statesman"]', source="dc_otr_itspe", source_record_id="R1",
            evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:2", mar_id="2", premise_address="300 L ST NW", party_id="P2",
            party_name="Zeta Holdings LLC", party_role="housing_licensee",
            source="DC Basic Business License (BBL)", source_record_id="R2", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:3", mar_id="3", premise_address="1000 14TH ST NW", party_id="P3",
            party_name="Park View Owner LLC", party_role="property_manager",
            source="dc_rentregistry", source_record_id="R3", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:4", mar_id="4", premise_address="2000 ELM ST NE", party_id="P4",
            party_name="Elm Northeast LLC", party_role="property_owner",
            source="dc_rentregistry", source_record_id="R4", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:5", mar_id="5", premise_address="2000 ELM ST SE", party_id="P5",
            party_name="Elm Southeast LLC", party_role="property_owner",
            source="dc_rentregistry", source_record_id="R5", evidence_tier="strong",
        ),
    ]
    return ResidentialIndex(pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS))


def _batch() -> pd.DataFrame:
    """Pipeline-shaped rows; every storefront field is set so a change shows."""
    base = {
        "entity_id": None, "confidence": "REVIEW", "suggested_name": "Storefront Pick",
        "suggested_address": "1 Pick St NW", "resolution_notes": "storefront_note",
        "address_registered_businesses": "BL1 Neighbor", "alt_name_2": "Runner Two",
        "alt_score_2": 71.5, "alt_address_2": "2 Alt St", "alt_entity_id_2": "BL2",
        "alt_name_3": "Runner Three", "alt_score_3": 64.0, "alt_address_3": "3 Alt St",
        "alt_entity_id_3": "BL3",
    }
    rows = [
        # name scores 100 against the party's alias, so the lead clears the bar
        ("statesman_review", "The Statesman", "2020 F St NW", {}),
        ("statesman_no_match", "The Statesman", "2020 F St NW", {"confidence": "NO_MATCH"}),
        # 77.7 against the party name: a lead, below the bar
        ("weak_name_review", "Statesman Cafe", "2020 F St NW", {}),
        ("resolved", "The Statesman", "2020 F St NW", {"confidence": "HIGH", "entity_id": "B9"}),
        ("tenant", "my landlord", "1000 14th St NW", {"confidence": "NO_MATCH"}),
        ("tenant_no_property", "my landlord", "1000 Elm St", {"confidence": "NO_MATCH"}),
        ("tenant_no_quadrant", "my landlord", "2000 Elm Street", {"confidence": "NO_MATCH"}),
        ("far_review", "Some Cafe", "300 L St NW", {}),
    ]
    return pd.DataFrame([
        {"complaint_id": cid, "entered_business_name": name, "entered_address": address,
         **{**base, **extra}}
        for cid, name, address, extra in rows
    ])


# Columns, in order: complaint_id, confidence, suggested_name, suggested_address,
# resolution_notes, address_registered_businesses, alt_name_2, alt_score_2,
# alt_name_3, residential_routed, residential_candidate_count,
# residential_quadrant_alternatives, residential_reclassified,
# residential_registered_businesses, candidate party ids, address-lead party ids.
PINNED = [
    ('statesman_review', 'MEDIUM', 'Avalon Statesman LLC', '2020 F ST NW',
      'residential_address_match', None, None, None, None, False, 0, '', True,
      'Avalon Statesman LLC [property owner, DC Office of Tax and Revenue owner of record]', [],
      ['P1']),
    ('statesman_no_match', 'NO_MATCH', 'Storefront Pick', '1 Pick St NW', 'storefront_note',
      'BL1 Neighbor', 'Runner Two', 71.5, 'Runner Three', False, 0, '', False, '', [], ['P1']),
    ('weak_name_review', 'REVIEW', 'Storefront Pick', '1 Pick St NW', 'storefront_note',
      'BL1 Neighbor', 'Runner Two', 71.5, 'Runner Three', False, 0, '', False, '', [], ['P1']),
    ('resolved', 'HIGH', 'Storefront Pick', '1 Pick St NW', 'storefront_note', 'BL1 Neighbor',
      'Runner Two', 71.5, 'Runner Three', False, 0, '', False, '', [], []),
    ('tenant', 'NO_MATCH', 'Storefront Pick', '1 Pick St NW', 'storefront_note', 'BL1 Neighbor',
      'Runner Two', 71.5, 'Runner Three', True, 1, '', False, '', ['P3'], []),
    ('tenant_no_property', 'NO_MATCH', 'Storefront Pick', '1 Pick St NW', 'storefront_note',
      'BL1 Neighbor', 'Runner Two', 71.5, 'Runner Three', True, 0, '', False, '', [], []),
    ('tenant_no_quadrant', 'NO_MATCH', 'Storefront Pick', '1 Pick St NW', 'storefront_note',
      'BL1 Neighbor', 'Runner Two', 71.5, 'Runner Three', True, 0,
      '2000 ELM ST NE; 2000 ELM ST SE', False, '', [], []),
    ('far_review', 'REVIEW', 'Storefront Pick', '1 Pick St NW', 'storefront_note',
      'BL1 Neighbor', 'Runner Two', 71.5, 'Runner Three', False, 0, '', False, '', [], ['P2']),
]


def _pinned_view(frame: pd.DataFrame) -> list:
    view = []
    for _, row in frame.iterrows():
        def cell(name):
            value = row[name]
            if isinstance(value, float) and pd.isna(value):
                return None
            return value.item() if hasattr(value, "item") else value

        view.append((
            row["complaint_id"], cell("confidence"), cell("suggested_name"),
            cell("suggested_address"), cell("resolution_notes"),
            cell("address_registered_businesses"), cell("alt_name_2"), cell("alt_score_2"),
            cell("alt_name_3"), cell("residential_routed"), cell("residential_candidate_count"),
            cell("residential_quadrant_alternatives"), cell("residential_reclassified"),
            cell("residential_registered_businesses"),
            [c.party_id for c in candidates_from_json(row["residential_candidates"])],
            [c.party_id for c in candidates_from_json(row["residential_address_leads"])],
        ))
    return view


def test_the_full_step_gives_what_the_old_app_function_gave(index):
    assert _pinned_view(attach_residential_evidence(_batch(), index)) == PINNED


def test_the_full_step_is_routing_then_promotion_then_property(index):
    """The owner's 2026-10-27 D7 ruling added a third step: the property key
    and any named party. It was routing then promotion alone before that."""
    batch = _batch()
    pd.testing.assert_frame_equal(
        attach_residential_evidence(batch, index),
        resolve_residential_property(
            promote_residential_matches(attach_residential_routing(batch, index))
        ),
    )


def test_routing_adds_its_columns_and_moves_no_decision(index):
    batch = _batch()
    routed = attach_residential_routing(batch, index)
    assert [c for c in routed.columns if c not in batch.columns] == list(ROUTING_COLUMNS)
    pd.testing.assert_frame_equal(routed[list(batch.columns)], batch)
    # The row the promotion would lift is still REVIEW, with its lead attached.
    row = routed.set_index("complaint_id").loc["statesman_review"]
    assert row["confidence"] == "REVIEW"
    assert [c.party_id for c in candidates_from_json(row["residential_address_leads"])] == ["P1"]


def test_routing_leaves_a_resolved_row_alone_and_sends_a_tenant_to_the_housing_lane(index):
    routed = attach_residential_routing(_batch(), index).set_index("complaint_id")
    assert routed.loc["resolved", "residential_routed"] == False  # noqa: E712
    assert candidates_from_json(routed.loc["resolved", "residential_address_leads"]) == []
    assert routed.loc["tenant", "residential_routed"] == True  # noqa: E712
    assert routed.loc["tenant", "residential_candidate_count"] == 1
    assert routed.loc["tenant_no_quadrant", "residential_quadrant_alternatives"] == (
        "2000 ELM ST NE; 2000 ELM ST SE"
    )


def test_routing_without_an_index_routes_and_finds_nothing():
    routed = attach_residential_routing(_batch(), None).set_index("complaint_id")
    assert routed.loc["tenant", "residential_routed"] == True  # noqa: E712
    assert routed["residential_candidate_count"].tolist() == [0] * len(routed)
    assert set(routed["residential_address_leads"]) == {"[]"}


def test_promotion_lifts_a_review_row_and_clears_its_storefront_leads(index):
    routed = attach_residential_routing(_batch(), index)
    promoted = promote_residential_matches(routed).set_index("complaint_id")
    row = promoted.loc["statesman_review"]
    assert row["confidence"] == "MEDIUM"
    assert row["suggested_name"] == "Avalon Statesman LLC"
    assert row["suggested_address"] == "2020 F ST NW"
    assert row["resolution_notes"] == "residential_address_match"
    assert row["residential_reclassified"] == True  # noqa: E712
    for column in (
        "address_registered_businesses", "alt_name_2", "alt_score_2", "alt_address_2",
        "alt_entity_id_2", "alt_name_3", "alt_score_3", "alt_address_3", "alt_entity_id_3",
    ):
        assert pd.isna(row[column]), column
    assert row["residential_registered_businesses"].startswith("Avalon Statesman LLC [property owner")


def test_promotion_adds_only_its_columns_and_touches_only_the_promoted_row(index):
    routed = attach_residential_routing(_batch(), index)
    promoted = promote_residential_matches(routed)
    assert [c for c in promoted.columns if c not in routed.columns] == list(PROMOTION_COLUMNS)
    others = promoted["complaint_id"] != "statesman_review"
    pd.testing.assert_frame_equal(
        promoted.loc[others, list(routed.columns)], routed.loc[others], check_dtype=False
    )


@pytest.mark.parametrize("complaint_id", ["statesman_no_match", "weak_name_review", "far_review"])
def test_promotion_needs_a_review_row_and_a_name_that_clears_the_bar(index, complaint_id):
    """NO_MATCH carries no signal to weigh the address against; a 77.7 name is under 80."""
    routed = attach_residential_routing(_batch(), index)
    promoted = promote_residential_matches(routed).set_index("complaint_id")
    before = routed.set_index("complaint_id").loc[complaint_id]
    assert promoted.loc[complaint_id, "confidence"] == before["confidence"]
    assert promoted.loc[complaint_id, "residential_reclassified"] == False  # noqa: E712
    assert promoted.loc[complaint_id, "residential_registered_businesses"] == ""


def test_the_promotion_bar_is_the_storefront_medium_floor():
    assert RESIDENTIAL_RECLASSIFY_NAME_SCORE == MEDIUM_SCORE_THRESHOLD


def test_the_routing_and_the_shadow_run_agree_on_which_rows_are_held():
    assert STOREFRONT_MISS_CONFIDENCE == set(HELD_CONFIDENCE)


def test_neither_step_changes_the_frame_it_is_given(index):
    batch = _batch()
    snapshot = batch.copy(deep=True)
    attach_residential_evidence(batch, index)
    pd.testing.assert_frame_equal(batch, snapshot)


def test_nothing_under_src_imports_streamlit():
    """ARCHITECTURE.md D2: the UI calls services, so a service never imports the UI toolkit."""
    import ast
    import pathlib

    for path in pathlib.Path("src").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            modules = (
                [alias.name for alias in node.names] if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom)
                else []
            )
            assert not any(m.split(".")[0] == "streamlit" for m in modules), path


@pytest.fixture(scope="module")
def containment_index():
    """One property whose party carries a long alias, one whose party name is short."""
    rows = [
        _relationship(
            property_id="MAR:10", mar_id="10", premise_address="900 F ST NW", party_id="P10",
            party_name="900 F Street Owner LLC", party_role="property_owner",
            party_aliases='["Riggs Washington DC"]', source="dc_otr_itspe",
            source_record_id="R10", evidence_tier="strong",
        ),
        _relationship(
            property_id="MAR:11", mar_id="11", premise_address="500 K ST NW", party_id="P11",
            party_name="Maketto", party_role="property_owner",
            source="dc_otr_itspe", source_record_id="R11", evidence_tier="strong",
        ),
    ]
    return ResidentialIndex(pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS))


def _review_row(name: str, address: str) -> pd.DataFrame:
    return pd.DataFrame([{
        "complaint_id": "x", "entered_business_name": name, "entered_address": address,
        "entity_id": None, "confidence": "REVIEW", "suggested_name": "Storefront Pick",
        "suggested_address": "1 Pick St NW", "resolution_notes": "storefront_note",
        "address_registered_businesses": None,
    }])


@pytest.mark.parametrize(
    "typed, address",
    [
        # WRatio 85.5 from partial matching, token_sort_ratio 48
        # (MEASURED, eval_dirty_cases_3 C312).
        ("Cafe Riggs", "900 F St NW"),
        # The party name sits inside a much longer typed name.
        ("Maketto Coffee Bar and Market Place Restaurant", "500 K St NW"),
    ],
)
def test_containment_alone_does_not_promote(containment_index, typed, address):
    routed = attach_residential_routing(_review_row(typed, address), containment_index)
    top = candidates_from_json(routed.iloc[0]["residential_address_leads"])[0]
    assert top.name_score >= RESIDENTIAL_RECLASSIFY_NAME_SCORE  # WRatio alone would promote
    promoted = promote_residential_matches(routed).iloc[0]
    assert promoted["confidence"] == "REVIEW"
    assert promoted["suggested_name"] == "Storefront Pick"
    assert promoted["residential_reclassified"] == False  # noqa: E712


@pytest.mark.parametrize(
    "typed, address, party",
    [
        ("Riggs Washington DC", "900 F St NW", "900 F Street Owner LLC"),  # alias, exact
        ("Washington DC Riggs", "900 F St NW", "900 F Street Owner LLC"),  # word order
        ("Maketto", "500 K St NW", "Maketto"),
    ],
)
def test_a_genuine_name_match_still_promotes(containment_index, typed, address, party):
    promoted = attach_residential_evidence(_review_row(typed, address), containment_index).iloc[0]
    assert promoted["confidence"] == "MEDIUM"
    assert promoted["suggested_name"] == party
    assert promoted["residential_reclassified"] == True  # noqa: E712


def test_full_name_score_ignores_containment(containment_index):
    lead = containment_index.lookup(
        {"entered_address": "500 K St NW", "entered_business_name": "Maketto"}
    )[0]
    assert full_name_score("Maketto", lead) == 100
    assert full_name_score("Maketto Coffee Bar and Market Place Restaurant", lead) < 50
    assert full_name_score("", lead) is None
