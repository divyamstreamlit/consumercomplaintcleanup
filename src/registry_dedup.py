"""Cross-source duplicate check for the merged registry.

A business can appear as a DSLBD row (D#####) and as a BBL storefront (B#####).
The two tie at match time and the complaint resolves blank. Both builders call
``drop_bbl_duplicates_of_dslbd`` so the check runs whichever source is
refreshed. The survivor rule is the BBL builder's: the DSLBD row stays, the
BBL row goes. Two rows are duplicates when their legal-suffix-stripped names
and their canonical street addresses (unit ignored) agree.
"""

from __future__ import annotations

import pandas as pd

from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    canonicalize_street_name,
    parse_address,
)
from src.clean_names import normalize_name

# Stripped when building a dedup key so "Annie's Hardware, LLC" (DSLBD) and
# "ANNIE'S HARDWARE" (BBL) are recognized as the same business — these are
# near-universal legal-entity suffixes, not part of a business's identity.
_LEGAL_SUFFIX_TOKENS = {"LLC", "INC", "CORP", "CORPORATION", "CO", "LTD", "PLLC", "LP", "LLP", "THE"}


def _name_dedup_key(name: str) -> str:
    tokens = [t for t in normalize_name(name).split() if t not in _LEGAL_SUFFIX_TOKENS]
    return " ".join(tokens)


def _address_dedup_key(address_line1: str) -> str:
    """Canonicalized (number, street name, street type, directional) tuple.

    Reuses the same address-normalization functions applied at match time
    (src.clean_addresses) so "3405 8TH STREET NE" and "3405 8TH ST NE"
    dedup-match, while genuinely different addresses (different quadrant,
    different number) don't get incorrectly merged.

    The key is upper-cased: DC publishes "1919 11th ST NW" and "1919 11TH
    STREET NW" for one storefront, and a case-kept key let the BBL copy of a
    DSLBD row escape the near-duplicate check. MEASURED 2026-09-24: this
    drops 47 more BBL rows as DSLBD duplicates. 21 of them are source rows in
    approved_entity_group_mapping.csv, where reviewers had merged by hand what
    the case-kept key missed; the mapping loader skips such an entry on its
    own rather than disabling the table (src/entity_group_mapping.py).
    """
    parsed = parse_address(address_line1)
    if "StreetName" not in parsed:
        return normalize_name(address_line1)
    return " ".join(
        [
            parsed.get("AddressNumber", ""),
            canonicalize_street_name(parsed.get("StreetName", "")),
            abbreviate_street_type(parsed.get("StreetNamePostType", "")),
            abbreviate_directional(parsed.get("StreetNamePostDirectional", "")),
        ]
    ).strip().upper()


def dedup_keys(df: pd.DataFrame) -> pd.Series:
    return df["registered_name"].apply(_name_dedup_key) + "|" + df["address_line1"].apply(_address_dedup_key)


def drop_bbl_duplicates_of_dslbd(registry: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The registry without BBL rows that duplicate a DSLBD row, and a report
    of each dropped row beside the DSLBD row that survives."""
    ids = registry["entity_id"]
    d_rows = registry[ids.str.startswith("D")]
    d_keys = dedup_keys(d_rows)
    survivor = dict(zip(d_keys, d_rows["entity_id"]))
    is_b = ids.str.startswith("B")
    keys = dedup_keys(registry)
    dup = is_b & keys.isin(survivor)
    dropped = registry[dup]
    report = dropped[["entity_id", "registered_name", "address_line1"]].rename(
        columns={"entity_id": "dropped_entity_id"}
    )
    report["survivor_entity_id"] = keys[dup].map(survivor)
    return registry[~dup].reset_index(drop=True), report.reset_index(drop=True)
