"""Build a source-to-canonical mapping from manually approved review rows.

Read-only proposal artifact. Reads only
`data/reference/entity_group_review_queue_20260728.csv` (the human-reviewed
queue)
and `data/reference/dc_businesses.csv` (for validation), and reuses (never
edits) `parse_address`/`standardize_address` from `src/clean_addresses.py`.
Writes exactly one new CSV; refuses to overwrite it if it already exists.
Never touches the resolver, the registry, or the review queue itself --
this is a downstream artifact, not a decision.

Only rows with review_status exactly "APPROVED" are considered. Every other
value -- blank, REJECTED, lowercase, or anything else -- is excluded and
reported, never mapped.

An approved group's source IDs must share one *street-level* standardized
address. Two weaker disagreements below that line do not fail the build
outright, but neither passes silently: each needs a reviewer token in the
row's risk_flag column.

  - A differing unit/suite rendering within one street address needs
    "UNIT_VARIANT_ACKNOWLEDGED" -- a reviewer saying they looked at both
    renderings.
  - A differing `zip` between two rows on one street line needs
    "ZIP_VARIANT_ACKNOWLEDGED" -- a reviewer saying which of the two zips is
    the registry defect, in reviewer_notes.

A differing street line is still a hard refusal, token or no token. See
split_address_key for why the old identical-full-address rule was stricter
than the resolver it feeds.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_approved_entity_group_mapping.py
"""

import csv
import hashlib
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

from src.clean_addresses import parse_address, standardize_address

QUEUE_PATH = os.path.join(
    _ROOT, "data", "reference", "entity_group_review_queue_20260728.csv"
)
REGISTRY_PATH = os.path.join(_ROOT, "data", "reference", "dc_businesses.csv")
OUTPUT_PATH = os.path.join(
    _ROOT, "data", "reference", "approved_entity_group_mapping.csv"
)

OCCUPANCY_FIELDS = ("OccupancyType", "OccupancyIdentifier")

# Reviewer acknowledgement token for a within-building unit discrepancy; see
# split_address_key and validate_approved_rows.
UNIT_VARIANT_FLAG = "UNIT_VARIANT_ACKNOWLEDGED"

# Reviewer acknowledgement token for a `zip` column discrepancy between two
# rows that share a street line. Unlike the unit token this one does not mean
# "both readings are tenable" -- one of the two zips is wrong, and the note
# has to say which. See validate_approved_rows.
ZIP_VARIANT_FLAG = "ZIP_VARIANT_ACKNOWLEDGED"

MAPPING_COLUMNS = [
    "source_entity_id", "canonical_entity_id", "group_id",
    "standardized_address", "source_entity_ids", "registered_names",
    "grouping_evidence", "reviewer_notes", "approved_at_build",
]


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _split_pipe(value: str) -> list:
    return [v.strip() for v in str(value or "").split("|") if v.strip()]


def split_address_key(address_line1: str) -> tuple:
    """Split one registry address into (street-level standardized, unit).

    `standardize_address` emits the occupancy as its own comma-separated part
    (src/clean_addresses.py:644-647), so dropping the two occupancy fields
    before reassembly yields exactly that same string minus the unit. No new
    normalisation is invented here -- the existing function is called on a
    reduced dict.

    This exists because the equality this script used to demand -- one
    identical `standardize_address` across a group -- is *stricter than the
    runtime contract it feeds*. `standardized_address` is provenance only:
    neither `load_approved_mapping` (src/entity_group_mapping.py) nor
    `_resolve_tied_via_approved_mapping` (src/disambiguate.py:1212) reads it,
    and the resolver's tie set is already unit-insensitive (MEASURED
    2026-08-28: `SUITE 200`, `STE 107` and bare no-suite rows tie with one
    another, and the tie set is narrower than the building -- 4 of the 21
    registry rows at 1227 Marion Barry Ave SE). The old guard refused pairs
    that are demonstrably at one place -- `SUITE 107` vs `STE 107`, `# 816`
    vs `UNIT 816` -- while the street line is the part the resolver ties on.
    """
    parsed = dict(parse_address(address_line1))
    unit = " ".join(
        str(parsed.pop(field, "") or "").strip() for field in OCCUPANCY_FIELDS
    ).strip().upper()
    return standardize_address(parsed), unit


def load_queue_rows() -> list:
    with open(QUEUE_PATH, newline="") as f:
        return list(csv.DictReader(f))


def load_registry_index() -> tuple:
    with open(REGISTRY_PATH, newline="") as f:
        rows = list(csv.DictReader(f))
    id_counts = Counter(r["entity_id"] for r in rows)
    by_id = {r["entity_id"]: r for r in rows}
    return id_counts, by_id


def select_approved(queue_rows: list) -> tuple:
    approved, rejected, blank, unexpected = [], [], [], []
    for row in queue_rows:
        status = row.get("review_status", "")
        if status == "APPROVED":
            approved.append(row)
        elif status == "REJECTED":
            rejected.append(row)
        elif status == "":
            blank.append(row)
        else:
            unexpected.append(row)
    return approved, rejected, blank, unexpected


def validate_approved_rows(approved: list, id_counts: Counter, by_id: dict) -> None:
    seen_group_ids = set()
    seen_source_ids = {}

    for row in approved:
        group_id = row["group_id"]

        notes = (row.get("reviewer_notes") or "").strip()
        if not notes:
            raise SystemExit(
                f"Refusing to build mapping: approved group {group_id} has a "
                "blank reviewer_notes. An approved entity consolidation must "
                "carry a reviewer rationale."
            )

        if group_id in seen_group_ids:
            raise SystemExit(
                f"Refusing to build mapping: group_id {group_id} appears "
                "more than once among APPROVED rows."
            )
        seen_group_ids.add(group_id)

        source_ids = _split_pipe(row["source_entity_ids"])
        if len(source_ids) < 2:
            raise SystemExit(
                f"Refusing to build mapping: group {group_id} has fewer than "
                f"two source_entity_ids ({source_ids!r})."
            )

        for sid in source_ids:
            count = id_counts.get(sid, 0)
            if count != 1:
                raise SystemExit(
                    f"Refusing to build mapping: source_entity_id {sid} in "
                    f"group {group_id} appears {count} times in "
                    "dc_businesses.csv (expected exactly 1)."
                )
            if sid in seen_source_ids:
                raise SystemExit(
                    f"Refusing to build mapping: source_entity_id {sid} "
                    f"appears in more than one approved group "
                    f"({seen_source_ids[sid]} and {group_id})."
                )
            seen_source_ids[sid] = group_id

        # Three tiers, checked coarsest first so the message names the
        # biggest disagreement: street line (hard), `zip` (token), unit
        # (token). The zip comes from its own registry column, never from
        # `split_address_key` -- `address_line1` here carries no zip, so
        # `standardize_address` emits none from it.
        #
        # A hard zip gate was written and reverted on 2026-08-28 (scoreboard
        # row 48) because it refuses GRPd7bc1ae40808, the CVS#1338 /
        # CVS/pharmacy #1338 pair this mechanism was built for. That pair has
        # since been adjudicated (docs/tasks/ADJUDICATION_zip_column_CVS1338.md,
        # scoreboard row 49) and the answer was not "zips are noisy": one cell
        # is wrong. MEASURED on the registry's own corpus -- of the 204 rows on
        # the 200-1500 blocks of Pennsylvania Ave SE, 203 are filed 20003 and
        # the single exception is `Bfcc0473e7b66`, whose own twin at the
        # identical address is 20003. So the gate is a token gate, not a hard
        # one, and the token means "the reviewer has identified the bad cell",
        # not "either zip might be right".
        #
        # Blast radius, MEASURED the same day: exactly 1 of the 199 queue rows
        # (1 of 27 APPROVED, 0 of 4 REJECTED, 0 of 168 blank) has a zip
        # disagreement, so this gate can refuse one group and no part of the
        # unreviewed backlog. Registry-wide the phenomenon is real but not
        # dominant: 110 of the 2,435 street-level groups with more than one
        # row disagree on zip.
        street_keys, zips, units = set(), set(), set()
        for sid in source_ids:
            street, unit = split_address_key(by_id[sid]["address_line1"])
            street_keys.add(street)
            zips.add((by_id[sid].get("zip") or "").strip())
            units.add(unit)

        if len(street_keys) != 1:
            raise SystemExit(
                f"Refusing to build mapping: group {group_id}'s source IDs "
                f"do not share one street-level standardized address "
                f"({sorted(street_keys)})."
            )

        if len(zips) != 1 and ZIP_VARIANT_FLAG not in (row.get("risk_flag") or ""):
            raise SystemExit(
                f"Refusing to build mapping: group {group_id}'s source IDs "
                f"share one street-level address but are filed under "
                f"different zips ({sorted(zips)}). Two rows at one street "
                f"line cannot both be right, so this is a registry defect in "
                f"one of them, not an ambiguity. Identify which cell is wrong "
                f"-- the other rows on the same block are the evidence -- say "
                f"so in reviewer_notes naming the entity_id and the correct "
                f"value, and put {ZIP_VARIANT_FLAG!r} in the row's risk_flag "
                f"column."
            )

        if len(units) != 1 and UNIT_VARIANT_FLAG not in (row.get("risk_flag") or ""):
            raise SystemExit(
                f"Refusing to build mapping: group {group_id}'s source IDs "
                f"share a street-level address but render the unit "
                f"differently ({sorted(units)}). If the reviewer has looked at "
                f"both renderings and vouches for the merge anyway, put "
                f"{UNIT_VARIANT_FLAG!r} in the row's risk_flag column and say "
                f"in reviewer_notes which reading it is -- the same suite "
                f"written two ways, or two different suites."
            )

        canonical = row["proposed_canonical_entity_id"]
        if canonical not in source_ids:
            raise SystemExit(
                f"Refusing to build mapping: group {group_id}'s "
                f"proposed_canonical_entity_id {canonical!r} is not one of "
                f"its source_entity_ids."
            )


def build_mapping_rows(approved: list, approved_at_build: str) -> list:
    mapping_rows = []
    for row in approved:
        source_ids = _split_pipe(row["source_entity_ids"])
        for sid in source_ids:
            mapping_rows.append({
                "source_entity_id": sid,
                "canonical_entity_id": row["proposed_canonical_entity_id"],
                "group_id": row["group_id"],
                "standardized_address": row["standardized_address"],
                "source_entity_ids": row["source_entity_ids"],
                "registered_names": row["registered_names"],
                "grouping_evidence": row["grouping_evidence"],
                "reviewer_notes": row["reviewer_notes"],
                "approved_at_build": approved_at_build,
            })
    mapping_rows.sort(key=lambda r: r["source_entity_id"])
    return mapping_rows


def main():
    if os.path.exists(OUTPUT_PATH):
        raise SystemExit(
            f"Refusing to overwrite existing output: {OUTPUT_PATH}\n"
            "Move or remove it first if you intend to regenerate the mapping."
        )

    hash_before = sha256_file(REGISTRY_PATH)

    queue_rows = load_queue_rows()
    id_counts, by_id = load_registry_index()

    approved, rejected, blank, unexpected = select_approved(queue_rows)
    validate_approved_rows(approved, id_counts, by_id)

    approved_at_build = datetime.now().isoformat(timespec="seconds")
    mapping_rows = build_mapping_rows(approved, approved_at_build)

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=MAPPING_COLUMNS)
        writer.writeheader()
        for r in mapping_rows:
            writer.writerow(r)

    hash_after = sha256_file(REGISTRY_PATH)
    if hash_before != hash_after:
        raise SystemExit(
            "FATAL: dc_businesses.csv changed during this run "
            f"({hash_before} -> {hash_after}). This should be impossible; "
            "the registry is only ever opened for reading."
        )

    self_count = sum(
        1 for r in mapping_rows
        if r["source_entity_id"] == r["canonical_entity_id"]
    )
    non_self_count = len(mapping_rows) - self_count

    print(f"dc_businesses.csv sha256 (before): {hash_before}")
    print(f"dc_businesses.csv sha256 (after):  {hash_after}")
    print(f"Queue rows: {len(queue_rows)} total "
          f"(APPROVED {len(approved)}, REJECTED {len(rejected)}, "
          f"blank {len(blank)}, unexpected {len(unexpected)})")
    if rejected:
        print("REJECTED group_ids (excluded):",
              ", ".join(r["group_id"] for r in rejected))
    if unexpected:
        print("Unexpected review_status values (excluded):")
        for r in unexpected:
            print(f"  group_id={r['group_id']} review_status={r['review_status']!r}")
    print(f"Wrote {len(mapping_rows)} mapping rows to {OUTPUT_PATH}")
    print(f"Self-mappings: {self_count}, non-self mappings: {non_self_count}")
    print("source_entity_id -> canonical_entity_id:")
    for r in mapping_rows:
        print(f"  {r['source_entity_id']} -> {r['canonical_entity_id']} "
              f"(group {r['group_id']}, {r['standardized_address']})")


if __name__ == "__main__":
    main()
