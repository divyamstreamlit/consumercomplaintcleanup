"""Loader for the reviewer merge-control table.

`data/reference/approved_entity_group_mapping.csv` holds one reviewed pair per
row: a source entity and the canonical entity it stands in for, with the
decision, the reason (`reviewer_notes`), the reviewer, the date
(`approved_at_build`) and a status. It loads into a
`source_entity_id -> MappingEntry(canonical_entity_id, group_id)` lookup for
`disambiguate_by_address`'s address-tie tie-break (src/disambiguate.py).

    decision  merge       the pair is one business (the only decision the
                          tie-break applies today)
              keep_apart  the pair was reviewed and is two businesses
    status    active                 applied
              retired                kept for the record, never applied
              needs_reconfirmation   not applied until a reviewer re-confirms

Each entry is validated on its own. An entry with a blank id, an unknown
decision or status, an id absent from the loaded registry, or a source id
claimed by more than one active merge is skipped and named in one warning;
every other entry still applies. A registry refresh that removes one business
therefore costs that business's entry, not the table.

Only an unreadable table disables everything: a missing file, an unparseable
CSV or a missing required column. A table without the decision, status or
reviewer columns reads as active merges, which is what every entry was before
those columns existed.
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
CONTROL_COLUMNS = {"decision": "merge", "status": "active", "reviewer": ""}

DECISIONS = frozenset({"merge", "keep_apart"})
STATUSES = frozenset({"active", "retired", "needs_reconfirmation"})


class ApprovedMappingLoadWarning(RuntimeWarning):
    """Emitted once per load that disabled the table or skipped entries."""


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


def read_table(path: str) -> pd.DataFrame:
    """The table as strings, with control columns defaulted. Raises ValueError
    when it cannot be read."""
    if not os.path.exists(path):
        raise ValueError(f"file not found at {path!r}.")
    try:
        table = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        raise ValueError(f"{path!r} could not be parsed as CSV ({exc}).") from exc
    missing = [c for c in REQUIRED_COLUMNS if c not in table.columns]
    if missing:
        raise ValueError(f"{path!r} is missing required column(s) {missing}.")
    for column, default in CONTROL_COLUMNS.items():
        if column not in table.columns:
            table[column] = default
    for column in ("source_entity_id", "canonical_entity_id", "decision", "status"):
        table[column] = table[column].str.strip()
    return table


def validate_entries(table: pd.DataFrame, known_entity_ids) -> pd.DataFrame:
    """One `problem` per row: "" for an entry that applies, else why it does not."""
    known = set(known_entity_ids)
    problems = []
    for row in table.itertuples(index=False):
        if row.status not in STATUSES:
            problems.append(f"unknown status {row.status!r}")
        elif row.decision not in DECISIONS:
            problems.append(f"unknown decision {row.decision!r}")
        elif row.status != "active":
            problems.append(row.status)
        elif not row.source_entity_id:
            problems.append("blank source_entity_id")
        elif not row.canonical_entity_id:
            problems.append("blank canonical_entity_id")
        elif row.canonical_entity_id not in known:
            problems.append(f"canonical_entity_id {row.canonical_entity_id} absent from the registry")
        elif row.source_entity_id not in known:
            problems.append(f"source_entity_id {row.source_entity_id} absent from the registry")
        else:
            problems.append("")
    result = table.assign(problem=problems)
    live_merge = result["problem"].eq("") & result["decision"].eq("merge")
    claimed = result.loc[live_merge, "source_entity_id"]
    conflicted = live_merge & result["source_entity_id"].isin(claimed[claimed.duplicated()])
    result.loc[conflicted, "problem"] = (
        "source_entity_id " + result.loc[conflicted, "source_entity_id"] + " claimed by more than one active merge"
    )
    # A live keep_apart on the same pair, in either order, vetoes the merge.
    live_apart = result["problem"].eq("") & result["decision"].eq("keep_apart")
    apart_pairs = {
        frozenset((r.source_entity_id, r.canonical_entity_id))
        for r in result.loc[live_apart].itertuples(index=False)
    }
    vetoed = live_merge & ~conflicted & pd.Series(
        [frozenset((r.source_entity_id, r.canonical_entity_id)) in apart_pairs for r in result.itertuples(index=False)],
        index=result.index,
    )
    result.loc[vetoed, "problem"] = "merge contradicted by an active keep_apart on the same pair"
    return result


def load_approved_mapping(path: str, reference_df) -> dict:
    """Load `source_entity_id -> MappingEntry` for every applicable active merge.

    Retired and needs-reconfirmation entries are skipped silently; every other
    skipped entry is named in one `ApprovedMappingLoadWarning`.
    """
    try:
        table = read_table(path)
    except ValueError as exc:
        return _disabled(str(exc))
    if table.empty:
        return {}

    checked = validate_entries(table, reference_df["entity_id"])
    quiet = checked["status"].isin({"retired", "needs_reconfirmation"}) & checked["problem"].eq(checked["status"])
    skipped = checked[checked["problem"].ne("") & ~quiet]
    if len(skipped):
        details = "; ".join(
            f"{r.source_entity_id or '(blank)'}->{r.canonical_entity_id or '(blank)'}: {r.problem}"
            for r in skipped.itertuples(index=False)
        )
        warnings.warn(
            f"Approved entity-group mapping: skipped {len(skipped)} of {len(checked)} entries "
            f"in {path!r} ({details}). Every other entry applies.",
            ApprovedMappingLoadWarning,
            stacklevel=2,
        )

    applied = checked[checked["problem"].eq("") & checked["decision"].eq("merge")]
    return {
        row.source_entity_id: MappingEntry(canonical_entity_id=row.canonical_entity_id, group_id=row.group_id)
        for row in applied.itertuples(index=False)
    }
