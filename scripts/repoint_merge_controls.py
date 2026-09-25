"""Re-apply the merge-control table to a rebuilt registry.

    PYTHONPATH=. .venv/bin/python scripts/repoint_merge_controls.py \
        --old-reference data/reference/dc_businesses.csv --new-reference NEW_REF.csv [--apply]

A rebuild can absorb a row into another (the builder's dedup). Every entry id
that left the registry is re-pointed to the row that absorbed it, found by the
builder's own dedup key (normalised name + canonical address), exactly as
scripts/rekey_to_licence_ids.py crosswalks ids. An id with no single absorbing
row stays as it is, and the loader then skips its entry on its own.

A group whose members all land on one row is retired: the builder now merges
it without help. Within a surviving group, a second entry for the same source
is retired as a duplicate. The table gains the decision, status and reviewer
columns if it lacks them. Dry run by default; --apply writes the table.
"""

import argparse
import sys

import pandas as pd

sys.path.insert(0, ".")
from scripts.build_reference_from_bbl import _address_dedup_key, _name_dedup_key  # noqa: E402
from src.entity_group_mapping import (  # noqa: E402
    CONTROL_COLUMNS, DEFAULT_MAPPING_PATH, read_table, validate_entries,
)

MIGRATED_REVIEWER = "unrecorded (table predates the reviewer column)"


def _key(frame: pd.DataFrame) -> pd.Series:
    return frame["registered_name"].map(_name_dedup_key) + "|" + frame["address_line1"].map(_address_dedup_key)


def crosswalk(old: pd.DataFrame, new: pd.DataFrame) -> dict[str, str]:
    """Each id in `old` but not `new` -> the one `new` row sharing its dedup key."""
    gone = old[~old["entity_id"].isin(set(new["entity_id"]))]
    targets = new.assign(_key=_key(new)).groupby("_key")["entity_id"].agg(list)
    mapping = {}
    for entity_id, key in zip(gone["entity_id"], _key(gone)):
        found = targets.get(key, [])
        if len(found) == 1:
            mapping[entity_id] = found[0]
    return mapping


def repoint(table: pd.DataFrame, xwalk: dict[str, str], note: str) -> tuple[pd.DataFrame, dict]:
    table = table.copy()
    if (table["reviewer"] == "").all():
        table["reviewer"] = MIGRATED_REVIEWER
    stats = {"repointed_ids": 0, "retired_collapsed": 0, "retired_duplicate": 0}
    for column in ("source_entity_id", "canonical_entity_id"):
        moved = table[column].map(xwalk).fillna(table[column])
        stats["repointed_ids"] += int((moved != table[column]).sum())
        table[column] = moved

    active = table["status"].eq("active")
    for group_id, rows in table[active].groupby("group_id"):
        members = set(rows["source_entity_id"]) | set(rows["canonical_entity_id"])
        if len(members) == 1:
            table.loc[rows.index, "status"] = "retired"
            table.loc[rows.index, "reviewer_notes"] += f" [Retired: {note}]"
            stats["retired_collapsed"] += len(rows)
            continue
        duplicate = rows.index[rows["source_entity_id"].duplicated()]
        table.loc[duplicate, "status"] = "retired"
        table.loc[duplicate, "reviewer_notes"] += " [Retired: duplicate of another entry after re-pointing]"
        stats["retired_duplicate"] += len(duplicate)
    return table, stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--old-reference", required=True)
    parser.add_argument("--new-reference", required=True)
    parser.add_argument("--table", default=DEFAULT_MAPPING_PATH)
    parser.add_argument("--note", default="the rebuilt registry merges this group itself")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    old = pd.read_csv(args.old_reference, dtype=str, keep_default_na=False)
    new = pd.read_csv(args.new_reference, dtype=str, keep_default_na=False)
    table = read_table(args.table)
    xwalk = crosswalk(old, new)
    updated, stats = repoint(table, xwalk, args.note)
    checked = validate_entries(updated, new["entity_id"])
    print(f"crosswalk: {len(xwalk)} ids left the registry with one absorbing row")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    print(f"entries: {len(checked)}; status {checked['status'].value_counts().to_dict()}")
    unusable = checked[checked["problem"].ne("") & checked["status"].eq("active")]
    print(f"active entries the loader would skip against the new registry: {len(unusable)}")
    for row in unusable.itertuples(index=False):
        print(f"  {row.source_entity_id} -> {row.canonical_entity_id}: {row.problem}")
    if args.apply:
        columns = [c for c in table.columns if c not in CONTROL_COLUMNS] + list(CONTROL_COLUMNS)
        updated[columns].to_csv(args.table, index=False)
        print(f"wrote {args.table}")
    else:
        print("dry run; --apply writes the table")
    return 0


if __name__ == "__main__":
    sys.exit(main())
