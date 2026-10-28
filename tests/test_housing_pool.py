"""Housing licences in the registry must not move storefront decisions.

docs/research/LARGE_POOL_MATCHING.md: adding the BBL housing lane cost three
Tier A rows, two through word statistics and one through a street-name echo.
"""
import pandas as pd

from src.clean_names import pin_status, token_document_frequency
from src.disambiguate import disambiguate_by_address
from src.registry_lanes import storefront_rows


def _registry(rows):
    return pd.DataFrame(
        [
            {"entity_id": eid, "registered_name": name, "address_line1": line,
             "city": "WASHINGTON", "state": "DC", "zip": "20009", "business_type": kind}
            for eid, name, line, kind in rows
        ]
    )


STOREFRONTS = [
    ("B1", "Safeway #923", "1701 CORCORAN ST NW", "Grocery Store"),
    ("B2", "Union Station Deli", "50 MASSACHUSETTS AVE NE", "Delicatessen"),
]
HOUSING = [
    ("H1", "1339 Corcoran", "1339 CORCORAN ST NW", "Apartment"),
    ("H2", "Sheridan Station South LP", "2516 SHERIDAN RD SE", "Apartment"),
]


def test_storefront_rows_drops_housing_licences():
    reg = _registry(STOREFRONTS + HOUSING)
    assert list(storefront_rows(reg)["entity_id"]) == ["B1", "B2"]


def test_storefront_rows_keeps_registries_without_a_storefront_lane():
    housing_only = _registry(HOUSING)
    assert len(storefront_rows(housing_only)) == 2
    no_type = _registry(STOREFRONTS).drop(columns="business_type")
    assert len(storefront_rows(no_type)) == 2


def test_word_counts_and_pin_hash_ignore_housing_rows():
    storefront = _registry(STOREFRONTS)
    pool = _registry(STOREFRONTS + HOUSING)
    assert dict(token_document_frequency(pool)) == dict(token_document_frequency(storefront))
    assert token_document_frequency(pool).names_hash == token_document_frequency(storefront).names_hash
    assert pin_status(pool)[0] == pin_status(storefront)[0]


def test_street_echo_competitor_does_not_block_the_named_brand():
    reg = _registry(STOREFRONTS + HOUSING)
    result = disambiguate_by_address("Safeway Corcoran", "Corcoran St NW & 17th", reg)
    assert result is not None
    assert result.entity_id == "B1"


def test_name_that_is_only_the_street_still_finds_its_business():
    reg = _registry([("B3", "Corcoran Cafe", "1720 CORCORAN ST NW", "Restaurant")] + HOUSING)
    result = disambiguate_by_address("Corcoran Cafe", "1720 Corcoran St NW", reg)
    assert result is not None
    assert result.entity_id == "B3"
