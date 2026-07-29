"""One-shot migration: positional `entity_id`s -> content-derived ones.

Run once. After it, `scripts/build_reference_from_bbl.py` and
`build_reference_from_dslbd.py` assign ids the same way, so a registry rebuild
preserves the id of every row whose name and address did not change.

This edits eval CSVs, which `EVAL.md` rule 2 forbids a build session from doing
on its own. It is a re-keying, not a relabelling: no row's *meaning* changes,
only the string used to point at it. Every scoreboard row above stays valid,
which is the whole reason to do it before more of them exist.

    PYTHONPATH=. .venv/bin/python scripts/rekey_entity_ids.py            # dry run
    PYTHONPATH=. .venv/bin/python scripts/rekey_entity_ids.py --apply

The mapping is built from the *current* reference file before anything is
written, so the reference must not be rebuilt first — that would destroy the
old ids the mapping is keyed on.
"""

import argparse
import re
from pathlib import Path

import pandas as pd

from src.entity_ids import assign_entity_ids

REFERENCE = Path("data/reference/dc_businesses.csv")

# Everything that points at an entity_id. Docs under docs/archive/ are
# deliberately absent: they are a superseded historical record, and rewriting
# ids inside them would make them disagree with the sessions they describe.
TARGETS = [
    Path("data/synthetic/eval_dirty_cases_1.csv"),
    Path("data/synthetic/eval_dirty_cases_2.csv"),
    Path("data/synthetic/eval_dirty_cases_3.csv"),
    Path("data/synthetic/adversarial_cases_codex_3_address_alternates.csv"),
    Path("data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv"),
    Path("data/synthetic/api_test_cases.csv"),
    Path("data/eval/cluster_labels_v1.csv"),
    Path("data/eval/cluster_label_candidates.csv"),
    Path("tests/test_disambiguate.py"),
    Path("tests/test_pipeline.py"),
    Path("tests/test_review.py"),
]

# The embedding cache stores a parallel list of ids, and its staleness check is
# a hash of *names* — which a re-key does not change. So it would keep serving
# ids that no longer exist while believing itself fresh. Deleted, not rewritten:
# it is regenerable and the layer is off by default.
CACHE = [
    Path("data/cache/registry_embeddings_ids.json"),
    Path("data/cache/registry_embeddings.npy"),
    Path("data/cache/registry_embeddings_fingerprint.json"),
]

LEGACY_ID = re.compile(r"\b([BD])(\d{5})\b")


def build_mapping() -> dict[str, str]:
    df = pd.read_csv(REFERENCE, dtype={"zip": str})
    mapping: dict[str, str] = {}
    for prefix in ("B", "D"):
        rows = df[df["entity_id"].str.startswith(prefix)]
        if rows.empty:
            continue
        for old, new in zip(rows["entity_id"], assign_entity_ids(rows, prefix)):
            mapping[old] = new

    unmapped = set(df["entity_id"]) - set(mapping)
    if unmapped:
        raise SystemExit(f"{len(unmapped)} ids have no B/D prefix: {sorted(unmapped)[:5]}")
    if len(set(mapping.values())) != len(mapping):
        raise SystemExit("new ids are not unique — refusing to write")
    return mapping


def rewrite(path: Path, mapping: dict[str, str], apply: bool) -> tuple[int, set[str]]:
    text = path.read_text()
    dangling: set[str] = set()
    hits = 0

    def swap(match: re.Match) -> str:
        nonlocal hits
        old = match.group(0)
        if old not in mapping:
            dangling.add(old)
            return old
        hits += 1
        return mapping[old]

    updated = LEGACY_ID.sub(swap, text)
    if apply and hits:
        path.write_text(updated)
    return hits, dangling


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write changes (default is a dry run)")
    args = ap.parse_args()

    mapping = build_mapping()
    print(f"mapping: {len(mapping)} ids\n")
    for old in list(mapping)[:3]:
        print(f"  {old} -> {mapping[old]}")

    print("\nfiles:")
    total = 0
    all_dangling: set[str] = set()
    for path in TARGETS:
        if not path.exists():
            print(f"  {'MISSING':>8}  {path}")
            continue
        hits, dangling = rewrite(path, mapping, args.apply)
        total += hits
        all_dangling |= dangling
        note = f"  ({len(dangling)} dangling)" if dangling else ""
        print(f"  {hits:>8}  {path}{note}")

    # The reference file is rewritten wholesale rather than by regex, so its
    # ids come from the same assign_entity_ids call the build scripts will use.
    df = pd.read_csv(REFERENCE, dtype={"zip": str})
    df["entity_id"] = df["entity_id"].map(mapping)
    if args.apply:
        df.to_csv(REFERENCE, index=False)
    print(f"  {len(df):>8}  {REFERENCE}")

    if all_dangling:
        print(f"\nDANGLING — referenced but not in the registry: {sorted(all_dangling)}")
        print("These pointed at nothing before this migration and still do.")

    if args.apply:
        for path in CACHE:
            if path.exists():
                path.unlink()
                print(f"\ndeleted stale cache: {path}")
        print(f"\napplied. {total} id references rewritten across {len(TARGETS)} files.")
    else:
        print(f"\nDRY RUN. {total} references would be rewritten. Re-run with --apply.")


if __name__ == "__main__":
    main()
