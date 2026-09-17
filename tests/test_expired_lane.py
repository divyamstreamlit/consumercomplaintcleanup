"""The expired-licence lane: reviewer-triggered, capped, and never displacing pass one."""
import pandas as pd
import pytest

from src.expired_lane import (
    EXPIRED_CAP,
    EXPIRED_MISS_CONFIDENCE,
    load_expired_reference,
    search_expired,
)
from src.pipeline import process_complaints


@pytest.fixture(scope="module")
def expired_df():
    df = load_expired_reference()
    if df is None:
        pytest.skip("expired registry not built")
    return df


@pytest.fixture(scope="module")
def active_df():
    return pd.read_csv("data/reference/dc_businesses.csv", dtype={"zip": str})


def _resolve(name, address, reference):
    frame = pd.DataFrame([{"entered_business_name": name, "entered_address": address}])
    return process_complaints(frame, reference).iloc[0]


def test_the_lane_never_claims_high(expired_df):
    """An expired licence says a business once traded here, never that it does now."""
    for name, address in [
        ("gregorys coffee", "443 7th St NW"),
        ("safeway", "1701 Corcoran St NW"),
        ("CVS", "3601 12th St"),
    ]:
        assert search_expired(name, address, expired_df)["confidence"] != "HIGH"


def test_an_expired_row_cannot_displace_a_live_match(active_df):
    """The regression that killed the merged registry cannot happen here.

    SAFEWAY GRAND RE-OPENING CEREMONY is an expired Special Event licence at
    1701 CORCORAN ST NW, the same address as the trading Safeway #923. Merged
    into one registry the two tie and the row falls to REVIEW. Split, pass one
    resolves and the lane is never consulted.
    """
    resolved = _resolve("safeway", "1701 Corcoran St NW", active_df)
    assert resolved["confidence"] == "HIGH"
    assert str(resolved["confidence"]) not in EXPIRED_MISS_CONFIDENCE


def test_the_address_half_reaches_a_storefront_its_name_cannot(expired_df):
    """443 7th St NW is licensed as `443 7th Coffee and Bakery LLC`.

    No spelling of the brand appears on that row, so name matching cannot reach
    it from "gregorys coffee". The address half is what surfaces it, which is
    the reason this lane searches both.
    """
    found = search_expired("gregorys coffee", "443 7th St NW", expired_df)
    assert any("443 7th Coffee and Bakery" in b for b in found["address_businesses"])


def test_the_name_half_still_finds_the_brands_other_locations(expired_df):
    found = search_expired("gregorys coffee", "443 7th St NW", expired_df)
    assert [s for s in found["suggestions"] if "GREGORYS" in s["name"].upper()]


def test_a_missing_registry_disables_the_lane_rather_than_failing():
    assert load_expired_reference("data/reference/does_not_exist.csv") is None
    found = search_expired("anything", "anywhere", pd.DataFrame())
    assert found["available"] is False


def test_the_cap_is_medium():
    assert EXPIRED_CAP == "MEDIUM"
