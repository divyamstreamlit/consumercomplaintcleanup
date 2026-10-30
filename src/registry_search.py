"""A reviewer's manual search of the business registry by name, address or both."""

import pandas as pd
from rapidfuzz import fuzz, process

from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    canonicalize_street_name,
    normalize_whitespace_punctuation,
)
from src.clean_names import normalize_name


def normalized_name_index(reference_df: pd.DataFrame) -> dict:
    """entity_id -> normalized registered name, for every registry row.

    A full pass over the registry (18,048 rows), so a caller that searches on
    every keystroke builds it once and holds it.
    """
    return {
        row.entity_id: normalize_name(row.registered_name)
        for row in reference_df.itertuples(index=False)
    }


def search_registry_names(
    query: str, reference_df: pd.DataFrame, name_index: dict, limit: int = 8
) -> list[tuple]:
    """Top registry rows by name: (entity_id, registered_name, address_line1, score).

    `name_index` is `normalized_name_index(reference_df)`; it goes straight to
    rapidfuzz's process.extract, not through the pipeline's fuzzy_match().
    """
    normalized = normalize_name(query)
    if not normalized:
        return []
    hits = process.extract(normalized, name_index, scorer=fuzz.WRatio, limit=limit)
    by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    out = []
    for _choice, score, entity_id in hits:
        row = by_id.get(entity_id)
        if row is not None:
            out.append((entity_id, row.registered_name, row.address_line1, score))
    return out


def address_key(raw) -> str:
    """An address as comparable tokens: upper case, punctuation dropped, and
    each word in the short form the registry uses ("Avenue" -> "AVE",
    "Northwest" -> "NW", "Mass" -> "MASSACHUSETTS")."""
    text = normalize_whitespace_punctuation(raw).upper().replace(",", " ")
    tokens = []
    for token in text.split():
        token = abbreviate_directional(token)
        token = abbreviate_street_type(token).upper()
        tokens.append(canonicalize_street_name(token).upper())
    return " ".join(tokens)


def normalized_address_index(reference_df: pd.DataFrame) -> dict:
    """entity_id -> address_key(address_line1), for rows with an address."""
    index = {}
    for row in reference_df.itertuples(index=False):
        key = address_key(row.address_line1)
        if key:
            index[row.entity_id] = key
    return index


def _house_number(key: str) -> str:
    first = key.split(" ", 1)[0] if key else ""
    return first if first[:1].isdigit() else ""


def search_registry(
    name: str,
    address: str,
    reference_df: pd.DataFrame,
    name_index: dict,
    address_index: dict,
    limit: int = 8,
) -> list[tuple]:
    """Top registry rows for a name, an address, or both:
    (entity_id, registered_name, address_line1, score).

    A name alone ranks by name, as search_registry_names does. An address alone
    ranks by token_sort_ratio on address_key, with a lift for rows at the
    query's house number. Both together take the 50 best
    name hits and re-rank them on the mean of the name and address scores.
    """
    name_query = normalize_name(name or "")
    address_query = address_key(address or "")
    if not address_query:
        return search_registry_names(name or "", reference_df, name_index, limit=limit)
    by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    if name_query:
        pool = process.extract(name_query, name_index, scorer=fuzz.WRatio, limit=50)
        scored = [
            (entity_id, (score + fuzz.token_sort_ratio(address_query, address_index.get(entity_id, ""))) / 2)
            for _choice, score, entity_id in pool
        ]
    else:
        # Rows at the same house number get a 10-point lift, enough to beat a
        # neighbour on the same street only when the street also matches.
        number = _house_number(address_query)
        same_number = {
            entity_id: key for entity_id, key in address_index.items()
            if number and _house_number(key) == number
        }
        best = {}
        for pool, lift in ((address_index, 0), (same_number, 10)):
            for _choice, score, entity_id in process.extract(
                address_query, pool, scorer=fuzz.token_sort_ratio, limit=limit * 2
            ):
                best[entity_id] = max(best.get(entity_id, 0), min(100, score + lift))
        scored = sorted(best.items(), key=lambda hit: -hit[1])
    if name_query:
        scored.sort(key=lambda hit: -hit[1])
    out = []
    for entity_id, score in scored[:limit]:
        row = by_id.get(entity_id)
        if row is not None:
            out.append((entity_id, row.registered_name, row.address_line1, score))
    return out
