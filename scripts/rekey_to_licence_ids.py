"""One-shot migration: content-hash `B` ids -> DC licence-number `BL` ids.

Owner decision 2026-09-24 (ARCHITECTURE.md D6), which authorised rewriting
`expected_entity_id` in the protected label files through this crosswalk.
This is a re-keying, not a relabelling: every old id maps to exactly one new
id for the same registry row, matched on the builder's own dedup key
(normalised name + canonical address), so no label changes its meaning.

    # 1. build both registries from the adopted snapshot with the new builder
    PYTHONPATH=. .venv/bin/python scripts/build_reference_from_bbl.py \
        --input <snapshot>/raw.csv.gz --replace-bbl --output NEW_REF.csv
    PYTHONPATH=. .venv/bin/python scripts/build_reference_from_bbl.py \
        --input <snapshot>/raw.csv.gz --output NEW_EXP_FULL.csv \
        --statuses "Expired,Expired - 1st Penalty,Expired - 2nd Penalty,Expired - Enforcement,Expired - Final Penalty"
    # 2. dry run, then apply
    PYTHONPATH=. .venv/bin/python scripts/rekey_to_licence_ids.py --new-reference NEW_REF.csv --new-expired NEW_EXP_FULL.csv
    PYTHONPATH=. .venv/bin/python scripts/rekey_to_licence_ids.py ... --apply [--state-dir output]

The expired build writes the active rows plus the net-new expired rows; only
its `BL` rows are the expired registry. The mapping is built from the
*current* files before anything is written, so run it exactly once.

Historical documents (`docs/`, `EVAL.md`, `ROADMAP.md`) are deliberately not
rewritten: they record the ids that were true when they were written. The
same goes for `scripts/migrate_approved_mapping.py`, whose table is the
July-to-September crosswalk.

`--state-dir` also re-keys the reviewer's runtime state under `output/`
(`reviewer_aliases.json`, `review_decisions/*.json`) so saved decisions keep
pointing at the same businesses.
"""
import argparse
import glob
import os
import re
import sys

import pandas as pd

sys.path.insert(0, ".")
from scripts.build_reference_from_bbl import _address_dedup_key, _name_dedup_key  # noqa: E402

REFERENCE = "data/reference/dc_businesses.csv"
EXPIRED = "data/reference/dc_businesses_expired.csv"
CONTACTS = "data/reference/dc_businesses_contacts.csv"

TEXT_TARGETS = (
    sorted(glob.glob("data/synthetic/*.csv"))
    + sorted(glob.glob("data/synthetic/*_NOTES.md"))
    + sorted(glob.glob("data/eval/*.csv"))
    + [
        "data/reference/approved_entity_group_mapping.csv",
        "data/reference/entity_group_review_queue_20260728.csv",
        "data/reference/brand_merge_review_queue_20260816.csv",
        "scripts/build_approved_entity_group_mapping.py",
        "scripts/build_entity_group_review_queue.py",
        "scripts/build_stress_cases_150.py",
    ]
    + sorted(glob.glob("tests/*.py"))
)

CACHE = [
    "data/cache/registry_embeddings_ids.json",
    "data/cache/registry_embeddings.npy",
    "data/cache/registry_embeddings_fingerprint.json",
]

HEX_ID = re.compile(r"\bB[0-9a-f]{12}(?:-\d+)?\b")
REGISTRY_COLUMNS = ["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"]


def _keys(frame: pd.DataFrame) -> pd.Series:
    return frame["registered_name"].apply(_name_dedup_key) + "|" + frame["address_line1"].apply(_address_dedup_key)


def crosswalk(old: pd.DataFrame, new: pd.DataFrame, label: str) -> dict[str, str]:
    old_b = old[old["entity_id"].str.startswith("B")].copy()
    new_b = new[new["entity_id"].str.startswith("BL")].copy()
    old_b["k"], new_b["k"] = _keys(old_b), _keys(new_b)
    for name, frame in (("old", old_b), ("new", new_b)):
        if frame["k"].duplicated().any():
            raise SystemExit(f"{label}: duplicate dedup keys in {name} registry; crosswalk would be ambiguous")
    merged = old_b.merge(new_b, on="k", how="outer", suffixes=("_old", "_new"), indicator=True)
    unmatched = merged[merged["_merge"] != "both"]
    if len(unmatched):
        raise SystemExit(f"{label}: {len(unmatched)} rows do not map one-to-one; refusing\n"
                         + unmatched[["entity_id_old", "entity_id_new", "k"]].head(10).to_string())
    return dict(zip(merged["entity_id_old"], merged["entity_id_new"]))


def rewrite_text(path: str, mapping: dict[str, str]) -> tuple[str, int, set]:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    count = 0
    leftover = set()

    def swap(match):
        nonlocal count
        token = match.group(0)
        if token in mapping:
            count += 1
            return mapping[token]
        leftover.add(token)
        return token

    return HEX_ID.sub(swap, text), count, leftover


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--new-reference", required=True)
    parser.add_argument("--new-expired", required=True, help="full output of the expired-status build")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--state-dir", help="also re-key reviewer state in this output directory")
    args = parser.parse_args()

    old_ref = pd.read_csv(REFERENCE, dtype=str)
    new_ref = pd.read_csv(args.new_reference, dtype=str)
    old_exp = pd.read_csv(EXPIRED, dtype=str)
    new_exp = pd.read_csv(args.new_expired, dtype=str)
    new_exp = new_exp[new_exp["entity_id"].str.startswith("BL")][REGISTRY_COLUMNS]

    if not old_ref[~old_ref["entity_id"].str.startswith("B")].reset_index(drop=True).equals(
            new_ref[~new_ref["entity_id"].str.startswith("B")].reset_index(drop=True)):
        raise SystemExit("non-B rows differ between old and new registry; this migration only re-keys B rows")

    mapping = crosswalk(old_ref, new_ref, "active")
    expired_mapping = crosswalk(old_exp, new_exp, "expired")
    overlap = set(mapping.values()) & set(expired_mapping.values())
    if overlap:
        raise SystemExit(f"active and expired share new ids: {sorted(overlap)[:5]}")
    # The content hash ignores case, so six businesses listed both active and
    # expired (in different capitalisation) carried the SAME old id in both
    # files. Labels and mappings point at the active registry, so the active
    # crosswalk wins for text rewrites; the expired file is re-keyed wholesale
    # from its own build and needs no text mapping.
    shared_old = set(mapping) & set(expired_mapping)
    active_count = len(mapping)
    for old_id, new_id in expired_mapping.items():
        mapping.setdefault(old_id, new_id)
    print(f"crosswalk: {active_count} active + {len(expired_mapping)} expired ids; "
          f"{len(shared_old)} old ids were shared by both files (active wins)")

    contacts = pd.read_csv(CONTACTS, dtype=str, keep_default_na=False)
    b_contacts = contacts["entity_id"].str.startswith("B")
    unmapped_contacts = contacts.loc[b_contacts & ~contacts["entity_id"].isin(mapping), "entity_id"]
    if len(unmapped_contacts):
        raise SystemExit(f"{len(unmapped_contacts)} contact ids have no mapping: {list(unmapped_contacts[:5])}")
    contacts.loc[b_contacts, "entity_id"] = contacts.loc[b_contacts, "entity_id"].map(mapping)

    rewrites = []
    for path in TEXT_TARGETS:
        if not os.path.isfile(path):
            continue
        text, count, leftover = rewrite_text(path, mapping)
        if count or leftover:
            rewrites.append((path, text, count, leftover))
            note = f"  {len(leftover)} unmapped: {sorted(leftover)[:4]}" if leftover else ""
            print(f"{count:6d}  {path}{note}")

    state_files = []
    if args.state_dir:
        state_files = [os.path.join(args.state_dir, "reviewer_aliases.json")] + sorted(
            glob.glob(os.path.join(args.state_dir, "review_decisions", "*.json")))
        for path in state_files:
            if os.path.isfile(path):
                text, count, leftover = rewrite_text(path, mapping)
                rewrites.append((path, text, count, leftover))
                print(f"{count:6d}  {path}  (state)")

    if not args.apply:
        print("\nDry run. Re-run with --apply to write.")
        return 0

    new_ref.to_csv(REFERENCE, index=False)
    new_exp.to_csv(EXPIRED, index=False)
    contacts.to_csv(CONTACTS, index=False)
    for path, text, _, _ in rewrites:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    for path in CACHE:
        if os.path.exists(path):
            os.remove(path)
    print(f"\nWrote registry, expired registry, contacts and {len(rewrites)} re-keyed files; "
          "embedding cache removed (regenerable).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
