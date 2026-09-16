"""Column-mapping adapter so a differently-named export can reach the
pipeline without a human renaming headers in Excel first.

The pipeline itself accepts exactly two column names, no aliasing
(scripts/clean_batch.py:65 REQUIRED_COLUMNS, app.py's run_pipeline() and
bulk_clean()). This module sits in front of that boundary, at the app layer
only -- it does not change what the pipeline accepts, it changes what a
reviewer has to do to a file before handing it over.

The fields it maps to are the ones in the adapter contract's "Proposed
adapter contract" table (docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md
§3): entered_business_name, entered_address, and -- for a file that carries
a structured business address instead of one display string -- the
business_street..business_country components that table says to "preserve
separately". Nothing here invents a mapping shape of its own.
"""

from __future__ import annotations

import pandas as pd

REQUIRED_CANONICAL_COLUMNS = ("entered_business_name", "entered_address")

# The adapter contract's "business_street through business_country" row.
# Composed into entered_address, joined in this order, when a file has
# structured address fields instead of one ready-made address column.
ADDRESS_COMPONENT_COLUMNS = (
    "business_street",
    "business_city",
    "business_state",
    "business_postal_code",
    "business_country",
)


def missing_required_columns(columns) -> tuple[str, ...]:
    """The subset of REQUIRED_CANONICAL_COLUMNS absent from `columns`."""
    present = set(columns)
    return tuple(c for c in REQUIRED_CANONICAL_COLUMNS if c not in present)


def compose_address(row: pd.Series, address_columns) -> str:
    """Join structured address components into one display string.

    Blank/NaN components are dropped rather than left as empty segments, so
    a row missing city still reads as "123 Main St, DC" and not "123 Main
    St, , DC".
    """
    parts = []
    for column in address_columns:
        if column not in row.index:
            continue
        value = row[column]
        if pd.isna(value):
            continue
        text = str(value).strip()
        if text:
            parts.append(text)
    return ", ".join(parts)


def apply_mapping(
    df: pd.DataFrame,
    business_name_column: str,
    address_columns,
) -> pd.DataFrame:
    """Return a copy of `df` with the canonical columns present.

    Lossless by construction for the common case: mapping a single source
    column to entered_business_name and a single source column to
    entered_address is a pure header rename, so every cell value -- in the
    mapped columns and every other column -- is byte-identical to the
    input. Only when `address_columns` names more than one source column
    does this add a new entered_address column (composed via
    compose_address) rather than renaming, and it then preserves the
    source columns per the adapter contract's "preserve separately"
    instruction -- it does not delete data a later adapter might need.

    address_columns: one or more source column names, in the order they
    should be joined if there is more than one.
    """
    if not address_columns:
        raise ValueError("apply_mapping requires at least one address column")

    rename_map = {}
    if business_name_column != "entered_business_name":
        rename_map[business_name_column] = "entered_business_name"

    if len(address_columns) == 1:
        address_column = address_columns[0]
        if address_column != "entered_address":
            rename_map[address_column] = "entered_address"
        return df.rename(columns=rename_map)

    out = df.rename(columns=rename_map) if rename_map else df.copy()
    out["entered_address"] = out.apply(
        lambda row: compose_address(row, address_columns), axis=1
    )
    return out
