"""Read-only loader for the reviewer-approved entity-group mapping.

Loads `data/reference/approved_entity_group_mapping.csv` into a
`source_entity_id -> MappingEntry(canonical_entity_id, group_id)` lookup for
`disambiguate_by_address`'s address-tie tie-break (src/disambiguate.py).

Fails closed, on purpose, and never partially: a missing file, an unparseable
CSV, a missing/blank required column, a source_entity_id claimed by more than
one row, or a canonical_entity_id absent from the supplied reference registry
each produce an *empty*, unusable mapping plus exactly one warning explaining
which check failed -- never a mapping with only the bad rows dropped. A
mapping consumer (src/pipeline.py) that gets `{}` back behaves identically to
one that never had a mapping at all, which is what keeps every row this
module can't vouch for at its current REVIEW/NO_MATCH classification rather
than resolving on unreviewed or stale data.

An empty-but-well-formed file (header row, zero data rows -- no approved
groups yet) is a valid, non-error state and returns `{}` without a warning:
nothing here is broken, there simply isn't anything to apply yet.
"""

import os
import warnings

import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MAPPING_PATH = os.path.join(
    _ROOT, "data", "reference", "approved_entity_group_mapping.csv"
)

REQUIRED_COLUMNS = (
    "source_entity_id", "canonical_entity_id", "group_id",
    "standardized_address", "source_entity_ids", "registered_names",
    "grouping_evidence", "reviewer_notes", "approved_at_build",
)


class ApprovedMappingLoadWarning(RuntimeWarning):
    """Emitted exactly once per failed load, explaining why approved-group
    tie resolution is disabled for this run."""


class MappingEntry:
    """One resolved mapping lookup result: the canonical id a source id
    stands in for, plus the reviewed group_id it came from (retained for the
    resolution_notes provenance marker -- see disambiguate.py).
    """

    __slots__ = ("canonical_entity_id", "group_id")

    def __init__(self, canonical_entity_id: str, group_id: str):
        self.canonical_entity_id = canonical_entity_id
        self.group_id = group_id

    def __eq__(self, other):
        return (
            isinstance(other, MappingEntry)
            and self.canonical_entity_id == other.canonical_entity_id
            and self.group_id == other.group_id
        )

    def __repr__(self):
        return f"MappingEntry(canonical_entity_id={self.canonical_entity_id!r}, group_id={self.group_id!r})"


def _disabled(message: str) -> dict:
    warnings.warn(
        f"Approved entity-group mapping disabled: {message} "
        "Approved-group address-tie resolution will not run for this call; "
        "affected rows keep their current REVIEW/NO_MATCH classification.",
        ApprovedMappingLoadWarning,
        stacklevel=3,
    )
    return {}


def load_approved_mapping(path: str, reference_df) -> dict:
    """Load `source_entity_id -> MappingEntry` from an approved entity-group
    mapping CSV, validated against `reference_df`.

    Returns `{}` (a mapping that resolves nothing) on any of the following,
    each reported via exactly one `ApprovedMappingLoadWarning`:
      - the file does not exist;
      - the file cannot be parsed as CSV;
      - a required column is missing;
      - `source_entity_id` or `canonical_entity_id` is blank on any row;
      - a `source_entity_id` appears on more than one row (an entity cannot
        be a reviewed alias of two different canonical ids at once);
      - a `canonical_entity_id` is absent from `reference_df["entity_id"]`
        (the mapping is stale relative to whatever registry is actually
        loaded for this run).

    Never returns a partially-built mapping: every row present is used, or
    none of them are.
    """
    if not os.path.exists(path):
        return _disabled(f"file not found at {path!r}.")

    try:
        mapping_df = pd.read_csv(path)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        return _disabled(f"{path!r} could not be parsed as CSV ({exc}).")

    missing_columns = [c for c in REQUIRED_COLUMNS if c not in mapping_df.columns]
    if missing_columns:
        return _disabled(f"{path!r} is missing required column(s) {missing_columns}.")

    if mapping_df.empty:
        return {}

    if (
        mapping_df["source_entity_id"].isna().any()
        or (mapping_df["source_entity_id"].astype(str).str.strip() == "").any()
    ):
        return _disabled(f"{path!r} has a blank source_entity_id value.")

    if (
        mapping_df["canonical_entity_id"].isna().any()
        or (mapping_df["canonical_entity_id"].astype(str).str.strip() == "").any()
    ):
        return _disabled(f"{path!r} has a blank canonical_entity_id value.")

    duplicate_mask = mapping_df["source_entity_id"].duplicated(keep=False)
    if duplicate_mask.any():
        duplicates = sorted(mapping_df.loc[duplicate_mask, "source_entity_id"].unique())
        return _disabled(
            f"{path!r} has duplicate source_entity_id value(s) {duplicates} "
            "(each source_entity_id must map to exactly one canonical id)."
        )

    known_entity_ids = set(reference_df["entity_id"])
    stale_canonical_ids = sorted(
        set(mapping_df["canonical_entity_id"]) - known_entity_ids
    )
    if stale_canonical_ids:
        return _disabled(
            f"{path!r} references canonical_entity_id(s) {stale_canonical_ids} "
            "absent from the supplied reference registry -- the mapping is "
            "stale relative to this run's registry."
        )

    return {
        row.source_entity_id: MappingEntry(
            canonical_entity_id=row.canonical_entity_id, group_id=row.group_id
        )
        for row in mapping_df.itertuples(index=False)
    }
