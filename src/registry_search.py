"""A reviewer's manual search of the business registry by name."""

import pandas as pd
from rapidfuzz import fuzz, process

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
