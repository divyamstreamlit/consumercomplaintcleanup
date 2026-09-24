"""Adversarial ceiling cases, written from the policy rather than from output.

Tier A shaped the address detectors, so a detector gap there passes every
invariant test silently: the pipeline and the check share the detector. These
addresses appear in no label set. Each expectation states what the policy in
ARCHITECTURE.md ("Confidence policy") requires, not what the code returned.
"""

import pandas as pd
import pytest

from src.confidence_policy import apply_ceilings, ceiling_for
from src.pipeline import process_complaints

# (address, highest tier the policy allows, ceiling ids that must be among the hits)
CEILING_CASES = [
    # A house number in unusual dress still counts.
    ("1600-1602 Pennsylvania Ave NW", "HIGH", ()),
    ("#1600 Pennsylvania Ave NW", "HIGH", ()),
    ("1600A Pennsylvania Ave NW", "HIGH", ()),
    ("1600 1/2 Pennsylvania Ave NW", "HIGH", ()),
    ("1600   PENNSYLVANIA   AVENUE   NORTHWEST", "HIGH", ()),
    ("1600 Pennsylvania Ave NW<br>", "HIGH", ()),
    ("4000 Wisconsin Ave NW, Washington DC", "HIGH", ()),
    # C1: no building number, whatever else is present.
    ("one-six-hundred Pennsylvania Ave NW", "MEDIUM", ("C1",)),
    ("Apt 4, 14th St NW", "MEDIUM", ("C1",)),
    ("Apt 3316, 14th St NW", "MEDIUM", ("C1",)),
    ("Ste 200, K St NW", "MEDIUM", ("C1",)),
    ("K St NW, Washington DC 20005", "MEDIUM", ("C1",)),
    ("20005", "MEDIUM", ("C1",)),
    ("   ", "MEDIUM", ("C1",)),
    # C1/C2: an intersection never confirms a door, however it is written.
    ("14th & U St NW", "MEDIUM", ("C2",)),
    ("14th @ U St NW", "MEDIUM", ()),
    ("14th/U St NW", "MEDIUM", ()),
    ("K St NW @ 17th St NW", "MEDIUM", ("C2",)),
    ("14th St / U St NW", "MEDIUM", ("C2",)),
    ("1351 H St / 14th St NW", "HIGH", ()),
    ("near the corner of 14th St and U St NW", "MEDIUM", ()),
    ("1400 14th St NW at U St", "MEDIUM", ()),
    # C3: no street at all.
    ("Union Station", "REVIEW", ("C3",)),
    ("Eastern Market", "REVIEW", ("C3",)),
    ("The Wharf", "REVIEW", ("C3",)),
    ("Capitol Hill", "REVIEW", ("C3",)),
    ("N/A", "REVIEW", ("C3",)),
    ("unknown", "REVIEW", ("C3",)),
    ("inside Union Station, Massachusetts Ave NE", "MEDIUM", ("C1",)),
    # C4: outside DC, with or without a state.
    ("8400 Lee Hwy, Fairfax VA", "REVIEW", ("C4",)),
    ("8401 Colesville Rd, Silver Spring", "REVIEW", ("C4",)),
    ("1100 Wilson Blvd, Arlington, Virginia", "REVIEW", ("C4",)),
    ("1100 Wilson Blvd 22209", "REVIEW", ("C4",)),
    ("7000 Wisconsin Ave, Bethesda, MD 20815", "REVIEW", ("C4",)),
    ("301 Massachusetts Ave NE, Arlington VA", "REVIEW", ("C4",)),
    # Not C4: DC avenues named for states, and a DC address with a mistyped
    # ZIP (DC's own registry carries 17 of those).
    ("600 Maryland Ave SW", "HIGH", ()),
    ("2200 Virginia Ave NW", "HIGH", ()),
    ("1300 Maryland Ave NE, Washington, DC 20002", "HIGH", ()),
    ("301 Massachusetts Ave NE 22209", "HIGH", ()),
    ("1228 17th St NW, Washington, DC 22036", "HIGH", ()),
]


@pytest.mark.parametrize("address, tier, required", CEILING_CASES)
def test_adversarial_ceiling(address, tier, required):
    got_tier, got_ids = ceiling_for(address)
    assert got_tier == tier
    assert set(required) <= set(got_ids)


@pytest.mark.parametrize("address", ["14th & U St NW", "K St NW @ 17th St NW", "14th St / U St NW"])
def test_intersection_cap_names_the_intersection(address):
    # Every intersection also lacks a house number; C2's code is the specific one.
    assert apply_ceilings("HIGH", address) == ("MEDIUM", "intersection_address")


def _run(registry_df, registry_indexes, name, address):
    complaints = pd.DataFrame(
        [{"complaint_id": "ADV", "entered_business_name": name, "entered_address": address}]
    )
    return process_complaints(complaints, registry_df, **registry_indexes).iloc[0]


def test_unit_number_is_not_a_house_number(registry_df, registry_indexes):
    """The unit here equals the pharmacy's real building number, which once let
    the row auto-export as HIGH against D10."""
    row = _run(registry_df, registry_indexes, "Columbia Heights Pharmacy", "Apt 3316, 14th St NW")
    assert row.confidence != "HIGH"


@pytest.mark.parametrize(
    "address",
    ["301 Massachusetts Ave, Arlington VA", "301 Massachusetts Ave NE, Arlington VA"],
)
def test_out_of_district_name_match_is_held_for_review(registry_df, registry_indexes, address):
    """C301's business, resolved HIGH at its DC address, must not resolve
    against an Arlington one. The DC match stays visible as a suggestion."""
    row = _run(registry_df, registry_indexes, "Pupatella Pizzaa", address)
    assert row.confidence == "REVIEW"
    assert row.resolution_notes == "out_of_district"
    assert pd.isna(row.entity_id) or not row.entity_id
    assert row.suggested_entity_id == "BL931324000180"


@pytest.mark.parametrize("name", ["Starbucks", "Compass Coffee", "Sweetgreen", "McDonald's",
                                  "Giant Food", "Dunkin"])
@pytest.mark.parametrize("address", ["", "DC 20001", "Washington, DC"])
def test_chain_name_without_a_location_is_held_for_review(registry_df, registry_indexes, name, address):
    """Step 1 policy: a chain with several registry locations and no street
    cannot pick a branch, so it resolves to no entity."""
    row = _run(registry_df, registry_indexes, name, address)
    assert row.confidence == "REVIEW"
    assert pd.isna(row.entity_id) or not row.entity_id


def test_chain_name_with_a_zip_holding_one_branch_matches_it(registry_df, registry_indexes):
    """Giant has one registry branch in 20010 (1345 Park Rd NW); a ZIP-only
    address picks it, at MEDIUM because no house number confirms it."""
    row = _run(registry_df, registry_indexes, "Giant Food", "Washington DC 20010")
    assert (row.confidence, row.resolution_notes, row.entity_id) == (
        "MEDIUM", "chain_branch_by_zip", "BL65003105")


def test_single_location_business_with_city_only_address_still_matches(registry_df, registry_indexes):
    """A city-only address is treated as blank: a unique name still matches, capped by C1."""
    row = _run(registry_df, registry_indexes, "Pupatella", "Washington, DC")
    assert (row.confidence, row.entity_id) == ("MEDIUM", "BL931324000180")
