"""Bind _DENSE_PREMISE_MIN_BUSINESSES's comment to the registry it describes.

The comment in src/disambiguate.py quotes the premise groups at or above the
floor and the largest group below it. A refresh that moves either should fail
here, not leave the comment stale. Update both together.
"""
import pandas as pd

from src.disambiguate import (
    _DENSE_PREMISE_MIN_BUSINESSES,
    build_address_index,
    find_colocated_businesses,
)

DOCUMENTED_GROUPS_AT_OR_ABOVE = [50, 51, 64, 75, 80, 306]
DOCUMENTED_LARGEST_BELOW = 49


def _premise_group_sizes():
    reference = pd.read_csv("data/reference/dc_businesses.csv", dtype={"zip": str})
    index = build_address_index(reference)
    groups = set()
    for address in reference["address_line1"].dropna().unique():
        ids = frozenset(r.entity_id for r in find_colocated_businesses(address, index))
        if ids:
            groups.add(ids)
    return [len(g) for g in groups]


def test_dense_premise_groups_match_the_comment():
    sizes = _premise_group_sizes()
    assert sorted(s for s in sizes if s >= _DENSE_PREMISE_MIN_BUSINESSES) == DOCUMENTED_GROUPS_AT_OR_ABOVE
    assert max(s for s in sizes if s < _DENSE_PREMISE_MIN_BUSINESSES) == DOCUMENTED_LARGEST_BELOW
