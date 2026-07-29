import os

import pandas as pd
import pytest

from src.api_resolve import foursquare_search, resolve_via_foursquare


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "B001",
                "registered_name": "COMPASS COFFEE",
                "address_line1": "1535 7TH ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": "20001",
                "business_type": "Retail",
            },
            {
                "entity_id": "B002",
                "registered_name": "UNRELATED BUSINESS LLC",
                "address_line1": "900 F ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": "20004",
                "business_type": "Retail",
            },
        ]
    )


@pytest.fixture(autouse=True)
def isolated_cache_and_log(tmp_path, monkeypatch):
    monkeypatch.setattr("src.api_resolve.CACHE_PATH", str(tmp_path / "cache.json"))
    monkeypatch.setattr("src.api_resolve.LOG_PATH", str(tmp_path / "log.csv"))
    monkeypatch.chdir(tmp_path)


def _place(name, address):
    return {"name": name, "location": {"formatted_address": address}}


def test_foursquare_search_parses_results(monkeypatch):
    monkeypatch.setattr(
        "src.api_resolve._http_get",
        lambda *a, **k: {"results": [_place("Compass Coffee", "1535 7th St NW")]},
    )
    results = foursquare_search("Compass Coffee", "7th St NW", "fake-key")
    assert results == [_place("Compass Coffee", "1535 7th St NW")]


def test_foursquare_search_returns_empty_on_failure(monkeypatch):
    monkeypatch.setattr("src.api_resolve._http_get", lambda *a, **k: None)
    assert foursquare_search("Anything", "Anywhere", "fake-key") == []


def test_resolve_via_foursquare_resolves_to_medium_never_high(reference_df, monkeypatch):
    # An exact-name Foursquare hit would classify HIGH via classify_match on
    # its own; resolve_via_foursquare must still cap the result at MEDIUM.
    monkeypatch.setattr(
        "src.api_resolve._http_get",
        lambda *a, **k: {"results": [_place("Compass Coffee", "1535 7th St NW")]},
    )
    unresolved = pd.DataFrame(
        [{"entered_business_name": "Compass Coffee Shop", "entered_address": "7th St NW"}]
    )
    updates = resolve_via_foursquare(unresolved, reference_df, "fake-key")
    assert updates.loc[0, "entity_id"] == "B001"
    assert updates.loc[0, "confidence"] == "MEDIUM"
    assert updates.loc[0, "resolution_notes"] == "foursquare"


def test_resolve_via_foursquare_leaves_lead_when_no_registry_match(reference_df, monkeypatch):
    monkeypatch.setattr(
        "src.api_resolve._http_get",
        lambda *a, **k: {"results": [_place("Some Random Pop-Up", "1 Random Pl NW")]},
    )
    unresolved = pd.DataFrame(
        [{"entered_business_name": "Some Random Pop-Up", "entered_address": "1 Random Pl NW"}]
    )
    updates = resolve_via_foursquare(unresolved, reference_df, "fake-key")
    assert pd.isna(updates.loc[0, "entity_id"])
    assert "Some Random Pop-Up" in updates.loc[0, "foursquare_lead"]


def test_resolve_via_foursquare_leaves_lead_when_registry_address_unparseable(monkeypatch):
    # Regression for the C801 false positive: the ambiguous query "CYM Deli"
    # returned Foursquare's "Greek Deli", which name-matches a registry entry
    # whose address is junk ("0 NW"). With no parseable street to corroborate
    # against, the API must surface a lead rather than resolve at MEDIUM.
    ref = pd.DataFrame(
        [
            {
                "entity_id": "B999",
                "registered_name": "GREEK DELI",
                "address_line1": "0 NW",
                "city": "Washington",
                "state": "DC",
                "zip": "20001",
                "business_type": "Retail",
            },
        ]
    )
    monkeypatch.setattr(
        "src.api_resolve._http_get",
        lambda *a, **k: {"results": [_place("Greek Deli", "1120 19th St NW")]},
    )
    unresolved = pd.DataFrame(
        [{"entered_business_name": "CYM Deli", "entered_address": "1143 New Hampshire Ave NW"}]
    )
    updates = resolve_via_foursquare(unresolved, ref, "fake-key")
    assert pd.isna(updates.loc[0, "entity_id"])
    assert updates.loc[0, "resolution_notes"] != "foursquare"
    assert "Greek Deli" in updates.loc[0, "foursquare_lead"]


def test_resolve_via_foursquare_caches_second_call(reference_df, monkeypatch):
    calls = []

    def fake_http_get(*args, **kwargs):
        calls.append(1)
        return {"results": [_place("Compass Coffee", "1535 7th St NW")]}

    monkeypatch.setattr("src.api_resolve._http_get", fake_http_get)
    unresolved = pd.DataFrame(
        [{"entered_business_name": "Compass Coffee Shop", "entered_address": "7th St NW"}]
    )
    resolve_via_foursquare(unresolved, reference_df, "fake-key")
    resolve_via_foursquare(unresolved, reference_df, "fake-key")
    assert len(calls) == 1
