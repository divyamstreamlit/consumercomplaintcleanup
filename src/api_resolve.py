"""Foursquare Places API fallback for rows the deterministic pipeline leaves
at REVIEW/NO_MATCH.

Opt-in, additive net: called only from `pipeline.enhance_with_api()` on rows
already resolved to REVIEW/NO_MATCH by the deterministic pipeline, and never
mints a synthetic entity_id — a Foursquare hit only becomes an `entity_id` if
it independently re-matches a real `dc_businesses.csv` row through the same
fuzzy-match/classify_match machinery already trusted elsewhere, with an
address-consistent location. Anything short of that is surfaced as a
`foursquare_lead` string for a human reviewer, exactly like the existing
`address_registered_businesses` column. Confidence from this path is always
capped at MEDIUM, since an external API result can't be validated the way an
internal registry match can.
"""

import csv
import json
import os
from datetime import datetime, timezone

import pandas as pd
import requests

from src.aliases import expand_business_alias
from src.clean_addresses import normalize_whitespace_punctuation
from src.clean_names import classify_match, fuzzy_match, normalize_name
from src.disambiguate import (
    address_consistency_check,
    build_street_suffix_index,
    conflicts_with_entered_address,
)

# The old v3 endpoint (api.foursquare.com/v3/places/search) returns 410 Gone
# as of this project's build — Foursquare migrated Places Search to this new
# host/auth scheme (Bearer token + a required API-version header) in 2025.
FOURSQUARE_SEARCH_URL = "https://places-api.foursquare.com/places/search"
FOURSQUARE_API_VERSION = "2025-06-17"
CACHE_PATH = "data/cache/foursquare_cache.json"
LOG_PATH = "output/api_log.csv"
REQUEST_TIMEOUT_SECONDS = 5


def _cache_key(name: str, address: str) -> str:
    return f"{normalize_name(name)}|{normalize_whitespace_punctuation(address)}"


def _load_cache(path: str = None) -> dict:
    # `path` defaults are resolved from the module-level globals inside the
    # function body (not as a parameter default) so tests can monkeypatch
    # CACHE_PATH/LOG_PATH after import and have it actually take effect.
    path = path or CACHE_PATH
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict, path: str = None) -> None:
    path = path or CACHE_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f)


def _log_call(name: str, address: str, cache_hit: bool, status, entity_id, path: str = None) -> None:
    path = path or LOG_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    is_new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["timestamp", "entered_name", "entered_address", "cache_hit", "status", "resolved_entity_id"])
        writer.writerow([datetime.now(timezone.utc).isoformat(), name, address, cache_hit, status, entity_id or ""])


def _http_get(url: str, params: dict, headers: dict, timeout: int = REQUEST_TIMEOUT_SECONDS):
    """Single seam for all outbound HTTP — every test mocks this function
    instead of touching the network. Any failure mode (timeout, connection
    error, non-200, malformed JSON) collapses to None; callers treat that as
    "no result," never as something to raise up and crash a batch run."""
    try:
        response = requests.get(url, params=params, headers=headers, timeout=timeout)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None
    try:
        return response.json()
    except ValueError:
        return None


def foursquare_search(name: str, address: str, api_key: str) -> list[dict]:
    """Query Foursquare Places for businesses matching `name` near `address`
    in Washington, DC. Returns [] on any failure — never raises."""
    params = {
        "query": name,
        "near": f"{address}, Washington, DC",
        "limit": 5,
        "fields": "name,location,chains,categories",
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "X-Places-Api-Version": FOURSQUARE_API_VERSION,
        "Accept": "application/json",
    }
    payload = _http_get(FOURSQUARE_SEARCH_URL, params, headers)
    if not payload:
        return []
    return payload.get("results", [])


def _place_address(place: dict) -> str:
    location = place.get("location", {}) or {}
    return location.get("formatted_address") or location.get("address") or ""


def resolve_via_foursquare(unresolved_rows: pd.DataFrame, reference_df: pd.DataFrame, api_key: str) -> pd.DataFrame:
    """For each REVIEW/NO_MATCH row, try to resolve it via Foursquare.

    Returns a DataFrame indexed like `unresolved_rows` with columns
    entity_id, suggested_name, suggested_address, confidence,
    resolution_notes, foursquare_lead — only populated where Foursquare
    changed the outcome. Callers merge this back onto the full result set;
    an index with no changes for a row means "leave it as the deterministic
    pipeline left it."
    """
    cache = _load_cache()
    suffix_index = build_street_suffix_index(reference_df)
    updates = {
        "entity_id": {},
        "suggested_name": {},
        "suggested_address": {},
        "confidence": {},
        "resolution_notes": {},
        "foursquare_lead": {},
    }

    for idx, row in unresolved_rows.iterrows():
        name = row["entered_business_name"]
        address = row["entered_address"]
        key = _cache_key(name, address)

        # Expand a terse local alias ("BP", "CYM") to the full business name
        # before querying — Foursquare returns the wrong venue for the bare
        # shorthand (see src/aliases.py). Falls back to the entered name when
        # there's no alias. The re-match/guardrail logic below is unchanged, so
        # a wrong expansion still can't resolve past the address check.
        query_name = expand_business_alias(name)

        if key in cache:
            places = cache[key]
            cache_hit = True
        else:
            places = foursquare_search(query_name, address, api_key)
            cache[key] = places
            cache_hit = False

        _log_call(name, address, cache_hit, "cached" if cache_hit else "live", None)

        if not places:
            continue

        # Only Foursquare's own top-ranked result is eligible to resolve —
        # it already ran its own name/location relevance ranking for this
        # exact query, so a lower-ranked result (e.g. an unrelated hotel or
        # park that happened to be near the entered address) has no bearing
        # on what the complainant meant, even if it coincidentally re-
        # matches some other real registry business by name. Cascading into
        # those would substitute a coincidence for a decision.
        resolved = False
        top_place = places[0]
        place_name = top_place.get("name", "")
        if place_name:
            candidates = fuzzy_match(place_name, reference_df, top_n=3)
            entity_id, suggested_name, confidence = classify_match(candidates, place_name)
            ref_row = None
            if entity_id is not None and confidence in ("HIGH", "MEDIUM"):
                ref_row = next(
                    (r for r in reference_df.itertuples(index=False) if r.entity_id == entity_id), None
                )

            if ref_row is not None:
                # Guardrail: check the *entered* address (what the
                # complainant typed) against the matched entity's real
                # registry address — not Foursquare's own returned address,
                # which is nearly always internally consistent with the
                # registry by construction (it found the real place) and so
                # proves nothing. A name match alone on a flatly wrong
                # street is exactly the case several adversarial test
                # categories (wrong_adjacent_street, wrong_state_named_street,
                # quadrant_swap_ambiguous) expect to stay REVIEW rather than
                # being resolved via any signal — this mirrors the same
                # street_name_mismatch/quadrant check the deterministic
                # pipeline itself already applies to its own name-only
                # matches (see pipeline.process_complaints).
                # Require positive address corroboration, not just the absence
                # of a conflict. address_consistency_check flags a junk/
                # unparseable registry address as "registry_address_unverifiable"
                # (e.g. the ambiguous query "CYM Deli" returned "Greek Deli",
                # which re-matched the registry's "GREEK DELI" @ "0 NW"); a
                # MEDIUM resolution off thin API evidence must have a real street
                # to stand on, so exclude that verdict alongside the mismatch
                # ones and surface a lead instead.
                verdict = address_consistency_check(address, ref_row.address_line1, suffix_index)
                if verdict not in (
                    "street_name_mismatch",
                    "suffix_conflict",
                    "registry_address_unverifiable",
                ) and not conflicts_with_entered_address(address, ref_row, reference_df):
                    updates["entity_id"][idx] = entity_id
                    updates["suggested_name"][idx] = suggested_name
                    updates["suggested_address"][idx] = ref_row.address_line1
                    updates["confidence"][idx] = "MEDIUM"
                    updates["resolution_notes"][idx] = "foursquare"
                    resolved = True

        if resolved:
            _log_call(name, address, cache_hit, "resolved", updates["entity_id"][idx])
        else:
            updates["foursquare_lead"][idx] = f"{top_place.get('name', '')} — {_place_address(top_place)}"

    _save_cache(cache)
    return pd.DataFrame(updates)
