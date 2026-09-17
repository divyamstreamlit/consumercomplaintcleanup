"""Re-point `approved_entity_group_mapping.csv` at a rebuilt registry.

WHY THIS EXISTS. `entity_id` is content-derived from
`(registered_name, address_line1)` (src/entity_ids.py), so a registry rebuilt
from a newer BBL export keeps an id only while both fields are byte-stable. The
2026-09-16 export reformatted addresses wholesale -- `STE 700` became `700`,
`1504 1506 21ST ST NW` became `1504 21ST ST NW` -- so 1,093 of the 1,574
disappearing B ids are the SAME BUSINESS under a rewritten address, not a
closure. Fifteen of those ids are referenced by the approved-group mapping.

That matters more than a count suggests, because `load_approved_mapping`
(src/pipeline.py) fails CLOSED: one unresolvable canonical id disables the
entire mapping, address-tie resolution stops running, and every row that
depended on a tie being broken drops to REVIEW. MEASURED 2026-09-16: leaving
the mapping unmigrated against the September candidate costs six Tier A rows
(C002, C003, C036, C037, C107, C131) -- four CVS-on-Connecticut rows and two
CVS-by-Eastern-Market rows, none of which has anything wrong with its label.

WHAT THIS DOES, in two passes with different evidence standards:

1. AUTOMATIC, for ids whose business is unambiguous. A July id is matched to a
   September id when their `registered_name` agrees exactly and their
   `address_line1` agrees after normalizing the two formatting changes the
   publisher made (unit designators, leading address ranges). A candidate is
   accepted ONLY when that normalized key resolves to exactly one September
   row; anything ambiguous falls through to pass 2 rather than guessing.

2. ADJUDICATED, for the remainder. These are transcribed from a written owner
   decision and each carries its evidence in `_ADJUDICATED` below. They are not
   derivable by any rule this script could apply, which is the point: the
   normalized key would have mapped GOLD COAST CAFE & MART to a same-named
   business at a different street, because two unrelated Gold Coast businesses
   exist and the original never moved.

A third effect is structural rather than a lookup. September's builder
deduplicates name variants that July kept apart, so several groups collapse
onto a single surviving row -- `RAFAEL GROCERY DELI` and `RAFAEL GROCERY/DELI`
become one. The mapping then holds two rows with the same `source_entity_id`,
which `load_approved_mapping` rejects exactly as it rejects a missing id. Those
rows are deduplicated here, and the script refuses to do so silently when the
collapsing rows disagree about their canonical id -- that would be a real
conflict needing a decision, not a formatting artifact.

This script is idempotent against an already-migrated file: every id it would
rewrite is already absent from its lookup, so a second run is a no-op.
"""

import argparse
import re
import sys

import pandas as pd

sys.path.insert(0, ".")

DEFAULT_MAPPING = "data/reference/approved_entity_group_mapping.csv"

# The two formatting changes the 2026-09-16 export made to PREMISEADDRESS.
# Deliberately narrow: this normalization exists to recognise the SAME address
# written two ways, not to canonicalize addresses in general. Widening it would
# start fusing genuinely different suites in the same building, and 1231 Marion
# Barry Ave SE alone holds 53 of them.
_UNIT = re.compile(r"\b(STE|SUITE|UNIT|APT|BLDG|RM|FL)\b\.?\s*")
_RANGE = re.compile(r"^(\d+)\s+\d+\s+(.+)$")

# Owner-adjudicated 2026-09-16. Each entry is a business the automatic pass
# could not resolve, with the evidence that decided it.
_ADJUDICATED = {
    # DC renamed Good Hope Rd SE to Marion Barry Ave SE. Both licence records
    # are live in September; the exact-name match (trailing period included)
    # is the Marion Barry row.
    "B13ea9083af71": "B02caf518e57b",
    # Same address, still Active. September's builder kept the "GROCERY/DELI"
    # spelling where July kept "GROCERY DELI"; one business, one storefront.
    "B8ce7997bb841": "Bc908ccca9b09",
    # The BBL row is now deduplicated against the DSLBD row for the same
    # premises, so the business survives under a D##### id. NOTE: this moves a
    # canonical id from the B slice to the D slice.
    "B60670c59971e": "D4a3fae40d507",
    # Same address, same hotel; the name differs only by case and a space
    # after the slash.
    "Bb119bed65122": "Bf713623b295b",
    # NOT a relocation. This business is still Active at 5501 Colorado Ave NW.
    # A separate, unrelated "Gold Coast Cafe & Mart" trades at 4622 14th St NW,
    # and name-only matching maps this id there -- which is why it is decided
    # here by hand rather than by rule.
    "B7599b8d3d8a1": "B31ccfa80f196",
    # Same address; September drops both the "STE" designator and the "LLC".
    "Bfefcf4313064": "Bc939ec36407e",
}


def _norm_name(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).upper()


def _norm_address(value: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip()).upper().replace("#", "")
    text = _UNIT.sub("", text)
    match = _RANGE.match(text)
    if match:
        text = f"{match.group(1)} {match.group(2)}"
    return re.sub(r"\s+", " ", text).strip()


def _key(name: str, address: str) -> tuple[str, str]:
    return (_norm_name(name), _norm_address(address))


def build_remap(old_registry: pd.DataFrame, new_registry: pd.DataFrame, ids: set[str]) -> tuple[dict, list]:
    """Map each absent id to its row in the new registry, or report it."""
    new_ids = set(new_registry["entity_id"])

    by_key: dict[tuple[str, str], list[str]] = {}
    for _, row in new_registry.iterrows():
        by_key.setdefault(_key(row["registered_name"], row["address_line1"]), []).append(row["entity_id"])

    old_key = {
        row["entity_id"]: _key(row["registered_name"], row["address_line1"])
        for _, row in old_registry.iterrows()
    }

    remap: dict[str, str] = {}
    unresolved: list[str] = []
    for entity_id in sorted(ids):
        if entity_id in new_ids:
            continue
        if entity_id in _ADJUDICATED:
            remap[entity_id] = _ADJUDICATED[entity_id]
            continue
        matches = by_key.get(old_key.get(entity_id), [])
        if len(matches) == 1:
            remap[entity_id] = matches[0]
        else:
            unresolved.append(entity_id)
    return remap, unresolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-registry", required=True, help="registry the mapping was approved against")
    parser.add_argument("--new-registry", required=True, help="rebuilt registry to re-point at")
    parser.add_argument("--mapping", default=DEFAULT_MAPPING)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    old_registry = pd.read_csv(args.old_registry, dtype=str)
    new_registry = pd.read_csv(args.new_registry, dtype=str)
    mapping = pd.read_csv(args.mapping, dtype=str)
    new_ids = set(new_registry["entity_id"])

    referenced = set(mapping["canonical_entity_id"].dropna()) | set(mapping["source_entity_id"].dropna())
    remap, unresolved = build_remap(old_registry, new_registry, referenced)

    adjudicated = {k: v for k, v in remap.items() if k in _ADJUDICATED}
    automatic = {k: v for k, v in remap.items() if k not in _ADJUDICATED}
    print(f"mapping ids referenced      : {len(referenced)}")
    print(f"  absent from new registry  : {len(remap) + len(unresolved)}")
    print(f"  resolved automatically    : {len(automatic)}")
    print(f"  resolved by adjudication  : {len(adjudicated)}")

    if unresolved:
        print("\nUNRESOLVED -- refusing to write a mapping that would fail closed:")
        for entity_id in unresolved:
            row = old_registry[old_registry["entity_id"] == entity_id]
            if len(row):
                print(f"  {entity_id}  {row.iloc[0]['registered_name']!r} @ {row.iloc[0]['address_line1']!r}")
            else:
                print(f"  {entity_id}  (not in the old registry either)")
        print("\nAdd each to _ADJUDICATED with its evidence, or explain the drop.")
        return 1

    bad = {k: v for k, v in remap.items() if v not in new_ids}
    if bad:
        print(f"\nBLOCKED -- adjudicated target(s) absent from the new registry: {bad}")
        return 1

    out = mapping.copy()
    for column in ("canonical_entity_id", "source_entity_id"):
        out[column] = out[column].map(lambda value: remap.get(value, value))

    # Groups that collapsed: two July rows now share one September row.
    collapsed = out[out.duplicated("source_entity_id", keep=False)]
    conflicting = [
        source
        for source, group in collapsed.groupby("source_entity_id")
        if group["canonical_entity_id"].nunique() > 1
    ]
    if conflicting:
        print(f"\nBLOCKED -- collapsed rows disagree on their canonical id: {conflicting}")
        print("That is a real grouping conflict, not a formatting artifact. Decide it explicitly.")
        return 1

    before = len(out)
    out = out.drop_duplicates("source_entity_id", keep="first")
    print(f"\nrows: {before} -> {len(out)} ({before - len(out)} collapsed onto a surviving row)")

    still_absent = set(out["canonical_entity_id"]) - new_ids
    if still_absent:
        print(f"BLOCKED -- canonical id(s) still absent: {sorted(still_absent)}")
        return 1

    out.to_csv(args.out, index=False)
    print(f"wrote {args.out}: {len(out)} rows, {out['canonical_entity_id'].nunique()} canonical ids")
    print("every canonical id present in the new registry: True")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
