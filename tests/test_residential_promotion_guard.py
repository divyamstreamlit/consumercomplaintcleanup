"""Promotion guard on the real residential index.

Tier A and Tier B never call `promote_residential_matches`, so their green
status says nothing about it (docs/tasks/TASK_RESIDENTIAL_wratio_exposure.md,
"What 801827a already covers", MEASURED 2026-10-10). These tests close that gap
with pytest, on the real reference data, and pin current behaviour:

- containment alone (WRatio >= 80, whole-string < 80) never promotes;
- a whole-name match does, whatever the word order.

They skip when the gitignored residential sources are absent. They pin the
guard as it is; the single-token veto the measurement doc calls guard Q is not
built and is not tested here.
"""

import pandas as pd
import pytest

from src.pipeline import process_complaints
from src.residential import candidates_from_json
from src.residential_evidence import (
    RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE,
    RESIDENTIAL_RECLASSIFY_NAME_SCORE,
    attach_residential_routing,
    full_name_score,
    promote_residential_matches,
)
from src.residential_sources import RESIDENTIAL_SOURCE_PATHS, build_index, sources_version


@pytest.fixture(scope="module")
def real_index():
    if sources_version(RESIDENTIAL_SOURCE_PATHS) == "missing":
        pytest.skip("residential reference sources are absent (gitignored)")
    return build_index(RESIDENTIAL_SOURCE_PATHS)


def _review_row(name: str, address: str) -> pd.DataFrame:
    return pd.DataFrame([{
        "complaint_id": "x", "entered_business_name": name, "entered_address": address,
        "entity_id": None, "confidence": "REVIEW", "suggested_name": "Storefront Pick",
        "suggested_address": "1 Pick St NW", "resolution_notes": "storefront_note",
        "address_registered_businesses": None,
    }])


def _top_lead(routed: pd.DataFrame):
    return candidates_from_json(routed.iloc[0]["residential_address_leads"])[0]


def test_c312_cafe_riggs_is_not_promoted(real_index):
    """C312 (eval_dirty_cases_3), "Cafe Riggs" at 900 F St NW, stays REVIEW.

    WRatio 85.5 against 900 F STREET OWNER LLC comes from partial matching;
    the whole-string score is 45.9 (MEASURED, docs/tasks/TASK_RESIDENTIAL_wratio_exposure.md,
    table of the two blocked rows). The pre-801827a rule promoted this row.
    """
    routed = attach_residential_routing(_review_row("Cafe Riggs", "900 F St NW"), real_index)
    lead = _top_lead(routed)
    assert lead.party_name == "900 F STREET OWNER LLC"
    assert lead.name_score >= RESIDENTIAL_RECLASSIFY_NAME_SCORE
    assert full_name_score("Cafe Riggs", lead) < RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE
    promoted = promote_residential_matches(routed).iloc[0]
    assert promoted["confidence"] == "REVIEW"
    assert promoted["suggested_name"] == "Storefront Pick"
    assert promoted["residential_reclassified"] == False  # noqa: E712


@pytest.mark.xfail(
    strict=True,
    reason="INFERRED: R00619 is probably a missed promotion. Every token of the owner "
    "on file (first name, surname, middle initial aside) appears in the typed "
    "name, and the label set ties the row to a sole practitioner (R00618 and "
    "R00620 are the same brand). Current code keeps REVIEW; the owner has not ruled.",
)
def test_r00619_strict_containment_should_promote(real_index):
    """R00619 (cluster_labels_v1) documents the intended outcome: MEDIUM.

    "Melissa Sellevaag LICSW LLC" at 1226 Duncan Pl NE against party
    SELLEVAAG, MELISSA M scores WRatio 89.7 and whole-string 74.3 (MEASURED
    2026-10-11 by calling attach_residential_routing and
    promote_residential_matches; also in
    docs/tasks/TASK_RESIDENTIAL_wratio_exposure.md). The guard keeps REVIEW
    (MEASURED). That the owner at the address is the practitioner is INFERRED
    from name tokens and the sibling rows R00618 and R00620; no label states a
    housing match. The same measurement doc rejects token-set rescue because it
    adds 326 strict sub-name promotions, so a fix needs a narrower rule.
    Inverts the former pin that REVIEW is right.
    """
    typed = "Melissa Sellevaag LICSW LLC"
    routed = attach_residential_routing(_review_row(typed, "1226 Duncan Pl NE"), real_index)
    lead = _top_lead(routed)
    # Preconditions, so the xfail cannot be satisfied by a changed lead.
    assert lead.party_name == "SELLEVAAG, MELISSA M"
    assert lead.name_score >= RESIDENTIAL_RECLASSIFY_NAME_SCORE
    assert full_name_score(typed, lead) < RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE
    promoted = promote_residential_matches(routed).iloc[0]
    assert promoted["confidence"] == "MEDIUM"


@pytest.mark.parametrize(
    "typed, address, party",
    [
        ("900 F Street Owner LLC", "900 F St NW", "900 F STREET OWNER LLC"),
        ("Sellevaag, Melissa M", "1226 Duncan Pl NE", "SELLEVAAG, MELISSA M"),
        ("Melissa M Sellevaag", "1226 Duncan Pl NE", "SELLEVAAG, MELISSA M"),  # word order
    ],
)
def test_whole_name_match_is_promoted(real_index, typed, address, party):
    """A whole-name match to the party on file lifts REVIEW to MEDIUM.

    Both bars clear: WRatio and whole-string similarity at 80 or more. The
    passing rows are the other half of the guard in
    docs/tasks/TASK_RESIDENTIAL_wratio_exposure.md ("What 801827a already
    covers"): it blocks containment without blocking a real match.
    """
    routed = attach_residential_routing(_review_row(typed, address), real_index)
    lead = _top_lead(routed)
    assert lead.party_name == party
    assert lead.name_score >= RESIDENTIAL_RECLASSIFY_NAME_SCORE
    assert full_name_score(typed, lead) >= RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE
    promoted = promote_residential_matches(routed).iloc[0]
    assert promoted["confidence"] == "MEDIUM"
    assert promoted["suggested_name"] == party
    assert promoted["resolution_notes"] == "residential_address_match"
    assert promoted["residential_reclassified"] == True  # noqa: E712


def test_end_to_end_promotes_only_the_whole_name_match(real_index, registry_df, registry_indexes):
    """process_complaints -> attach_residential_routing -> promote_residential_matches.

    The storefront pass leaves all three rows at REVIEW, which is the input the
    promotion step acts on. Only the row that types the party's own name is
    lifted; the containment row keeps its storefront suggestion
    (docs/tasks/TASK_RESIDENTIAL_wratio_exposure.md, "What 801827a already
    covers"; MEASURED by running these rows through the three calls).
    """
    complaints = pd.DataFrame([
        {"complaint_id": "containment", "entered_business_name": "Cafe Riggs",
         "entered_address": "900 F St NW"},
        {"complaint_id": "whole_name", "entered_business_name": "900 F Street Owner LLC",
         "entered_address": "900 F St NW"},
        {"complaint_id": "person_reordered", "entered_business_name": "Melissa M Sellevaag",
         "entered_address": "1226 Duncan Pl NE"},
    ])
    storefront = process_complaints(complaints, registry_df, **registry_indexes)
    assert set(storefront["confidence"]) == {"REVIEW"}

    out = promote_residential_matches(
        attach_residential_routing(storefront, real_index)
    ).set_index("complaint_id")

    assert out.loc["containment", "confidence"] == "REVIEW"
    assert out.loc["containment", "suggested_name"] == storefront.set_index("complaint_id").loc[
        "containment", "suggested_name"
    ]
    assert out.loc["containment", "residential_reclassified"] == False  # noqa: E712

    assert out.loc["whole_name", "confidence"] == "MEDIUM"
    assert out.loc["whole_name", "suggested_name"] == "900 F STREET OWNER LLC"
    assert out.loc["whole_name", "residential_reclassified"] == True  # noqa: E712

    assert out.loc["person_reordered", "confidence"] == "MEDIUM"
    assert out.loc["person_reordered", "suggested_name"] == "SELLEVAAG, MELISSA M"
