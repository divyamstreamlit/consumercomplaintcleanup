"""Precision gates for detecting several businesses in one respondent field."""

import pandas as pd

from src.clean_names import names_multiple_businesses
from src.pipeline import process_complaints
from src.review import explain_row


MULTIPLE_BUSINESSES = (
    "Starbucks and CVS",
    "CVS and Walgreens",
    "Starbucks, Chipotle and Sweetgreen",
)

# Exact registry spellings, not invented controls. The shorter display forms
# in the task (Busboys and Poets, Barnes & Noble, Johnson & Johnson) are also
# checked below because a complainant will naturally omit location/legal text.
ONE_REGISTERED_BUSINESS = (
    "BUSBOYS AND POETS-TAKOMA",
    "Politics and Prose",
    "BEN'S CHILI BOWL",
    "BARNES & NOBLE BOOKSELLERS(USA) INC",
    "Johnson and Johnson Innovations",
    "Dean Enterprises LLC",
)


def test_two_armed_fixture_scores_genuine_multiples_separately(registry_indexes):
    detector = lambda name: names_multiple_businesses(name, registry_indexes["name_choices"])
    flagged = [name for name in MULTIPLE_BUSINESSES if detector(name)]
    assert flagged == list(MULTIPLE_BUSINESSES)


def test_two_armed_fixture_has_zero_conjunction_name_false_positives(registry_indexes):
    detector = lambda name: names_multiple_businesses(name, registry_indexes["name_choices"])
    traps = ONE_REGISTERED_BUSINESS + (
        "Busboys and Poets",
        "Dean & DeLuca",  # requested external control; absent from this registry snapshot
        "Barnes & Noble",
        "Johnson & Johnson",
    )
    flagged = [name for name in traps if detector(name)]
    assert flagged == []


def test_whole_registry_false_positive_sweep_is_empty(registry_df, registry_indexes):
    detector = lambda name: names_multiple_businesses(name, registry_indexes["name_choices"])
    flagged = registry_df.loc[registry_df["registered_name"].map(detector), "registered_name"].tolist()
    assert flagged == []


def test_pipeline_routes_each_multiple_to_review_with_an_explanation(
    registry_df, registry_indexes
):
    complaints = pd.DataFrame(
        {
            "entered_business_name": MULTIPLE_BUSINESSES,
            "entered_address": ("1000 H St NW",) * len(MULTIPLE_BUSINESSES),
        }
    )
    result = process_complaints(complaints, registry_df, **registry_indexes)

    assert result["confidence"].tolist() == ["REVIEW"] * len(MULTIPLE_BUSINESSES)
    assert result["entity_id"].isna().all()
    assert result["resolution_notes"].tolist() == [
        "multiple_businesses_named"
    ] * len(MULTIPLE_BUSINESSES)
    assert "more than one business" in explain_row(result.iloc[0])
