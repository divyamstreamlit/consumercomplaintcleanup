"""The expired-licence lane: reviewer-triggered, capped, and never displacing pass one."""
import os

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


CACHE_QUERIES = [
    ("gregorys coffee", "443 7th St NW"),
    ("safeway", "1701 Corcoran St NW"),
    ("CVS", "3601 12th St"),
]


def test_two_consecutive_searches_return_identical_results():
    """The reviewer app calls search_expired once per click on the same entry."""
    for name, address in CACHE_QUERIES:
        first = search_expired(name, address)
        second = search_expired(name, address)
        assert first == second


def test_the_cached_path_matches_a_fresh_build(expired_df):
    """A search that reuses the cached indexes returns what a fresh build returns."""
    for name, address in CACHE_QUERIES:
        assert search_expired(name, address) == search_expired(name, address, expired_df)


def test_the_cache_is_invalidated_when_the_registry_file_changes(tmp_path):
    expired = pd.read_csv("data/reference/dc_businesses_expired.csv", dtype={"zip": str})
    path = tmp_path / "expired.csv"
    no_lapsed = str(tmp_path / "no_lapsed.csv")
    injected = expired.iloc[[0]].copy()
    injected["registered_name"] = "QUZZLE HARBOR TEA ROOM LLC"
    injected["address_line1"] = "9 QUZZLE PLACE NW"
    injected["entity_id"] = "BLTEST-QUZZLE"

    expired.to_csv(path, index=False)
    before = search_expired("quzzle harbor tea room", "9 quzzle place nw",
                            path=str(path), lapsed_path=no_lapsed)
    assert before["entity_id"] is None

    pd.concat([expired, injected], ignore_index=True).to_csv(path, index=False)
    # Pin the mtime forward so the invalidation does not depend on filesystem timestamp granularity.
    os.utime(path, ns=(os.stat(path).st_atime_ns, os.stat(path).st_mtime_ns + 2_000_000_000))
    after = search_expired("quzzle harbor tea room", "9 quzzle place nw",
                           path=str(path), lapsed_path=no_lapsed)
    assert after["entity_id"] == "BLTEST-QUZZLE"
    assert after == search_expired("quzzle harbor tea room", "9 quzzle place nw",
                                   load_expired_reference(str(path), no_lapsed))


def test_the_expired_lane_does_not_load_the_approved_mapping():
    """The mapping's ids live in the active registry, so the expired lane skips it.

    Loading it against the expired table skipped six healthy entries and
    emitted an ApprovedMappingLoadWarning on every cold build.
    """
    import warnings

    from src import expired_lane
    from src.entity_group_mapping import ApprovedMappingLoadWarning

    expired_lane._PREPARED.clear()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        registry, indexes = expired_lane._prepared_expired(
            expired_lane.EXPIRED_REFERENCE_PATH, expired_lane.LAPSED_DSLBD_PATH)
    if registry is None:
        pytest.skip("expired registry not built")
    assert not [w for w in caught if issubclass(w.category, ApprovedMappingLoadWarning)]
    assert indexes["approved_mapping"] == {}
