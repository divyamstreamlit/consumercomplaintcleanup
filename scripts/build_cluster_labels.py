"""Derive candidate brand groups from the DC registry, for human review.

Task A (docs/tasks/TASK_A_cluster_eval_harness.md) builds the *ruler* for
clustering, so this script deliberately does not use TASK_B's mechanisms.
No trigram blocking, no centroid admission, no corpus document frequency, and
no fuzzy similarity of any kind. The rule here is exact token-prefix
containment:

    a distinct registry name R is a brand root when R's token sequence is a
    strict prefix of at least one other distinct registry name, and each name
    joins the *longest* such root

    SUBWAY             root
    SUBWAY 116         joins it
    SUBWAY 23678       joins it

Longest rather than shortest because brands are split by legal entity (decided
2026-07-26): T-MOBILE FINANCIAL is registered several ways in its own right, so
it is a brand and not part of T-MOBILE. See _PROPOSED_MERGES for where that
proxy over-splits and _PROPOSED_SPLITS for where it under-splits.

That is a different kind of rule from "these two strings look alike", which is
the point: a label set derived by the same rule the clusterer uses proves only
that the rule equals itself.

Prefix containment alone requires the root to exist in the registry under its
own bare name, and many chains do not: the registry holds SAFEWAY 1177 and
SAFEWAY 1276 but no row reading just "SAFEWAY". Measured, that gap silently
loses SAFEWAY (16 rows), CVS (47), 7-ELEVEN (23), TARGET, WALGREENS, GIANT
FOOD and TRADER JOE'S — the store-numbered national chains, which is most of
what a complaint register is about. So a prefix that is *not* itself a
registry name is also admitted as a root when everything the member names add
beyond it is non-identifying: a store number, or a corporate/outlet word
(see _NON_IDENTIFYING). Still exact prefix containment, still no similarity
scoring.

Prefix containment alone over-fires on short generic roots — WASHINGTON pulls
in 98 unrelated names, CAPITOL HILL 24, HOUSE 17. Two coarse prefilters
(see _admit_root) drop the worst of them so the human review list stays
readable. They are a convenience, not a correctness argument: the gate is the
human pass, and a shared lead token is still not a shared brand.

Two stages, because TASK_B step 2 makes human confirmation a hard requirement:

    PYTHONPATH=. .venv/bin/python scripts/build_cluster_labels.py --stage candidates
    # author edits data/eval/cluster_label_candidates.csv: `verdict` to keep or
    # drop a row, `brand_root` to move it to a different brand
    PYTHONPATH=. .venv/bin/python scripts/build_cluster_labels.py --stage freeze

The candidates file ships pre-filled with the proposals in the review block
below, so the author confirms a proposal rather than adjudicating 1,200 blanks.
--stage freeze reads that file and nothing else, so what was confirmed is what
gets frozen, and the file stays as the audit record of it.
"""

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd

from src.clean_names import normalize_name

REGISTRY = Path("data/reference/dc_businesses.csv")
REVIEW_FILE = Path("data/eval/cluster_label_candidates.csv")
LABEL_FILE = Path("data/eval/cluster_labels_v1.csv")

# A root this short is a stem, not a brand ("A", "M"). Held at 3 rather than 4
# because CVS is a real three-letter brand with 47 registry rows, and it is the
# README's headline example.
MIN_ROOT_CHARS = 3

# A real multi-location chain repeats: few distinct spellings, many rows.
# A generic lead token produces the opposite shape — ~one row per name.
MIN_ROWS_PER_NAME = 2.0

# ...unless the variation is store numbers, which is the other real chain
# shape (SUBWAY: 21 names, 33 rows, but 20 of the names are "SUBWAY <number>").
MIN_NUMBERED_SHARE = 0.5

_LEADING_THE = re.compile(r"^THE ")

# Words that identify an outlet or a legal wrapper rather than a business.
# A prefix whose members add only these (plus store numbers) is a brand root
# even when the registry never files that brand under its bare name.
_NON_IDENTIFYING = {
    "STORE", "STORES", "PHARMACY",
    "INC", "LLC", "LLP", "LP", "CO", "CORP", "CORPORATION", "COMPANY",
    "INCORPORATED", "LTD", "PC", "PLLC", "USA",
}
_HAS_DIGIT = re.compile(r"\d")

# ---------------------------------------------------------------------------
# Review pass. Everything below this line is a *proposal* for the project
# author to confirm, not a derived fact — see TASK_A step 2. It is expressed as
# data rather than prose so the frozen label file can be regenerated from the
# same inputs and audited against what was actually confirmed.
# ---------------------------------------------------------------------------

# Groups where a shared lead token is not a shared brand. Each was inspected by
# eye; the reason is recorded because "why was this dropped" is exactly the kind
# of thing this project has lost to prose before.
_PROPOSED_DROPS = {
    "CAFE": "CAFE ALICE / CAFE BERLIN / CAFE CIELO — unrelated businesses, shared category word",
    "PHO": "PHO 14 / PHO 79 / PHO HOUSE — unrelated restaurants, shared dish name",
    "SQUARE": "SQUARE 452 LLC etc — real-estate shells named for the DC lot square, not one brand",
    "LUCKY": "LUCKY BAR / LUCKY BUNS / LUCKY DANGER — unrelated, shared adjective",
    "STERLING": "STERLING CLEANERS / STERLING PHARMACY — unrelated, shared name word",
    "SMOKE SHOP": "generic category, two unrelated businesses",
    "DDC": "DDC G-1210 / DDC NJ-1739 — per-property shells; one owner is plausible but unverified",
    "CONCESSIONS": "numbered stands under a generic word; operator not identifiable from the name",
    "ROUND": "ROUND vs ROUND 3 LLC — no evidence they are related",
    "DREAMS": "DREAMS 2 vs DREAMS LLC — no evidence they are related",
    "AURA": "AURA vs AURA SPA — no evidence they are related",
    "MAMAN": "MAMAN (bakery) vs MAMAN JOON — different businesses sharing a common word",
    "BRYANT PHASE": "BRYANT PHASE 1-A&C / 1-B — construction phases, not a consumer-facing brand",
    "UNIZO REAL ESTATE DC": "per-property shells; one owner is plausible but unverified",
}

# Individual names that do not belong to an otherwise-good group.
_PROPOSED_EXCLUSIONS = {
    "GIANT LIQUORS": "GIANT",  # liquor store, not Giant Food
}

# Groups that are the same brand split by punctuation or spelling. The value is
# the brand root they merge into. This is the single largest thing the
# derivation rule cannot see, because prefix containment is exact.
_PROPOSED_MERGES = {
    "MCDONALDS": "MCDONALD'S",
    "CVS/PHARMACY": "CVS",
    "CVS PHARMACY": "CVS",
    "WALGREEN": "WALGREENS",
    "MY OWN PIZZA & Z BURGER": "Z BURGER",
    # The split-by-legal-entity rule over-splits here: "Starbucks Coffee" and
    # "Starbucks Coffee Company" are longer spellings of the same registrant,
    # not a second line of business the way T-Mobile Leasing is.
    "STARBUCKS COFFEE": "STARBUCKS",
    "STARBUCKS COFFEE COMPANY": "STARBUCKS",
}

# The converse: a name that is a separate legal entity but is not registered
# several ways, so the sub-root rule cannot see it. A franchisee operating
# under the franchisor's name is the case that matters.
_PROPOSED_SPLITS = {
    "CHIPOTLE MEXICAN GRILL OF COLORADO LLC": "CHIPOTLE MEXICAN GRILL OF COLORADO",
}

# Calls a reader should check rather than take on trust. Written into the review
# file's `flag` column so they are visible at the point of confirmation.
_FLAGS = {
    "STARBUCKS": "re-merged from three sub-roots; see _PROPOSED_MERGES for why this is not a legal-entity split",
    "TARGET": "TARGET CORPORATION and TARGET STORE T-3320 kept as one brand — an outlet and a corporate suffix, not a separate business line",
    "1 PARKING": "normalized from 'One Parking'; the per-address INC/LLC rows are read as one operator",
    "Q NAILS": "Q NAILS 1 / Q NAILS 2 read as one owner's two shops",
    "GIANT": "GIANT FOOD and bare GIANT nnnn kept together; GIANT LIQUORS excluded",
    "Z BURGER": "absorbs MY OWN PIZZA & Z BURGER — same business, tokens in a different order",
}


def _key(raw: str) -> str:
    """Normalized comparison key. Leading 'THE' is formatting, not identity."""
    return _LEADING_THE.sub("", normalize_name(raw)).strip()


def _brand_id(root: str) -> str:
    """BRAND_SAFEWAY from 'SAFEWAY'. Stable, readable, derived from the root."""
    slug = re.sub(r"[^A-Z0-9]+", "_", root.upper()).strip("_")
    return f"BRAND_{slug}"


def load_registry() -> pd.DataFrame:
    df = pd.read_csv(REGISTRY)
    df["name_key"] = df["registered_name"].map(_key)
    return df[df["name_key"] != ""].copy()


def _admit_root(root: str, descendants: set[str], rows_per_name: dict[str, int]) -> bool:
    """Coarse prefilter: does this root look like a chain rather than a stem?"""
    if len(root) < MIN_ROOT_CHARS:
        return False

    names = len(descendants)
    rows = sum(rows_per_name[n] for n in descendants)
    if rows / names >= MIN_ROWS_PER_NAME:
        return True

    depth = len(root.split())
    numbered = sum(
        1
        for n in descendants
        if n != root and _non_identifying(tuple(n.split()[depth:]))
    )
    return numbered / names >= MIN_NUMBERED_SHARE


def _non_identifying(tokens: tuple[str, ...]) -> bool:
    """True if `tokens` add an outlet number or corporate wrapper and nothing else."""
    return all(t in _NON_IDENTIFYING or _HAS_DIGIT.search(t) for t in tokens)


def derive_groups(df: pd.DataFrame) -> dict[str, set[str]]:
    """Map brand root -> set of distinct name keys, by token-prefix containment."""
    rows_per_name = df["name_key"].value_counts().to_dict()
    names = sorted(rows_per_name)
    by_tokens = {tuple(n.split()): n for n in names}

    descendants: dict[str, set[str]] = defaultdict(set)
    unnamed: dict[tuple[str, ...], set[str]] = defaultdict(set)
    for name in names:
        tokens = tuple(name.split())
        for k in range(1, len(tokens)):
            prefix = tokens[:k]
            if prefix in by_tokens:
                descendants[by_tokens[prefix]].add(name)
            elif _non_identifying(tokens[k:]):
                # SAFEWAY, from SAFEWAY 1177 / SAFEWAY 1276 / ...
                unnamed[prefix].add(name)

    admitted = {
        root
        for root, kids in descendants.items()
        if _admit_root(root, kids | {root}, rows_per_name)
    }

    for prefix, kids in unnamed.items():
        root = " ".join(prefix)
        if len(kids) < 2 or root in admitted:
            continue
        # A synthetic root must not sit inside a real one, or SAFEWAY-style
        # groups would fragment brands that already have a bare-name root.
        if any(" ".join(prefix[:k]) in admitted for k in range(1, len(prefix))):
            continue
        if _admit_root(root, kids, rows_per_name):
            by_tokens.setdefault(prefix, root)
            admitted.add(root)

    # Longest admitted prefix wins, so T-MOBILE FINANCIAL keeps its own brand
    # rather than being absorbed into T-MOBILE. Decided 2026-07-26: brands are
    # split by legal entity, and a name that is itself registered several ways
    # is the best signal available from names alone that a separate entity
    # exists. The cost is over-splitting a company that files under two
    # spellings of one name — STARBUCKS / STARBUCKS COFFEE — which is a
    # spelling variant rather than a second business, and is re-merged by hand
    # in _PROPOSED_MERGES.
    groups: dict[str, set[str]] = defaultdict(set)
    for name in names:
        tokens = tuple(name.split())
        for k in range(len(tokens), 0, -1):
            prefix = by_tokens.get(tokens[:k])
            if prefix in admitted:
                groups[prefix].add(name)
                break

    return {root: members for root, members in groups.items() if len(members) > 1}


REVIEW_COLUMNS = [
    "verdict", "brand_root", "name_key", "entity_id", "registered_name",
    "address_line1", "reason", "flag",
]


def write_candidates(df: pd.DataFrame, groups: dict[str, set[str]]) -> None:
    """Write the review file: every candidate row, with a proposed verdict on each.

    The verdict column is pre-filled with a recommendation so the author is
    confirming a proposal rather than adjudicating 1,200 blanks. Editing
    `verdict` to drop/keep, or `brand_root` to merge two groups, is the whole
    interface; --stage freeze reads this file back and nothing else.
    """
    rows_per_name = df["name_key"].value_counts().to_dict()
    by_name = defaultdict(list)
    for r in df.itertuples(index=False):
        by_name[r.name_key].append(r)

    ordered = sorted(
        groups.items(),
        key=lambda kv: (-sum(rows_per_name[n] for n in kv[1]), kv[0]),
    )

    REVIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
    with REVIEW_FILE.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(REVIEW_COLUMNS)
        for root, members in ordered:
            merged_into = _PROPOSED_MERGES.get(root, root)
            drop_reason = _PROPOSED_DROPS.get(root, "")
            for name in sorted(members):
                brand, verdict, reason = merged_into, "keep", ""
                if drop_reason:
                    verdict, reason = "drop", drop_reason
                elif _PROPOSED_EXCLUSIONS.get(name) == root:
                    verdict, reason = "drop", "does not belong to this brand"
                elif name in _PROPOSED_SPLITS:
                    brand = _PROPOSED_SPLITS[name]
                    reason = f"separate legal entity, split out of {merged_into}"
                elif merged_into != root:
                    reason = f"merged into {merged_into}"
                for r in by_name[name]:
                    w.writerow(
                        [verdict, brand, name, r.entity_id, r.registered_name,
                         r.address_line1, reason, _FLAGS.get(brand, "")]
                    )


def read_reviewed() -> dict[str, list[dict]]:
    """brand_root -> kept rows, from the reviewed candidates file."""
    kept: dict[str, list[dict]] = defaultdict(list)
    with REVIEW_FILE.open() as fh:
        for row in csv.DictReader(fh):
            if (row["verdict"] or "").strip().lower() == "keep":
                kept[row["brand_root"]].append(row)
    return kept


# How many un-grouped registry rows to carry as one-row brands. They contribute
# no true pairs, only opportunities to merge wrongly — without them the
# wrong-merge rate can only see over-merging *between* the labelled brands, and
# a clusterer that sweeps half the registry into one bucket would still score
# well. 400 is ~a third of the grouped rows: enough mass to matter, small enough
# that the four headline metrics still describe the brands and not the padding.
SINGLETON_TARGET = 400

# Brands needing at least this many locations before a brand-only row is added.
# TASK_B's UNKNOWN rule fires at more than one location, so 2 is the
# spec-faithful floor; held at 3 (decided 2026-07-26) to keep constructed rows
# to ~6% of a frozen set rather than 14.5%. The cost is recorded rather than
# hidden: the exactly-two-locations case is not covered by a brand-only row.
MIN_LOCATIONS_FOR_BLANK = 3


def freeze(df: pd.DataFrame) -> None:
    """Write the frozen label file from the reviewed candidates."""
    if not REVIEW_FILE.exists():
        raise SystemExit(f"{REVIEW_FILE} not found — run --stage candidates first")

    kept = read_reviewed()
    labelled_ids = {r["entity_id"] for rows in kept.values() for r in rows}
    claimed_leads = {root.split()[0] for root in kept}

    out: list[dict] = []

    # 1. The reviewed brand groups, verbatim registry rows.
    # Ordered by content, never by entity_id. Ids are derived from name and
    # address (src/entity_ids.py) and a registry rebuild can change the set of
    # rows they cover; ordering on them made the label file depend on the
    # registry's keying, which is exactly the coupling the re-key removed.
    for root in sorted(kept):
        brand = _brand_id(root)
        for r in sorted(kept[root], key=lambda r: (r["registered_name"], r["address_line1"])):
            out.append(
                {
                    "entered_name": r["registered_name"],
                    "entered_address": r["address_line1"],
                    "true_brand_id": brand,
                    "true_location_entity_id": r["entity_id"],
                    "source": "registry_derived",
                }
            )

    # 2. One-row brands, as distractors. A row whose lead token is claimed by a
    # kept brand is skipped rather than labelled a separate brand — SAFEWAYCOM
    # is arguably Safeway, and penalising a clusterer for merging it would be
    # scoring a judgment call the label set never made.
    pool = [
        r
        for r in df.sort_values(["registered_name", "address_line1"]).itertuples(index=False)
        if r.entity_id not in labelled_ids and r.name_key.split()[0] not in claimed_leads
    ]
    stride = max(1, len(pool) // SINGLETON_TARGET)
    for r in pool[::stride][:SINGLETON_TARGET]:
        out.append(
            {
                "entered_name": r.registered_name,
                "entered_address": r.address_line1,
                "true_brand_id": _brand_id(r.name_key),
                "true_location_entity_id": r.entity_id,
                "source": "registry_derived",
            }
        )

    # 3. Brand-only rows: the right brand, no determinable location. TASK_B
    # routes these to an UNKNOWN sub-cluster expecting REVIEW, and that path is
    # untested unless the labels contain rows that genuinely have no answer.
    # Constructed rather than found, so they are tagged synthetic and the
    # scorer breaks them out.
    for root in sorted(kept):
        if len({r["entity_id"] for r in kept[root]}) < MIN_LOCATIONS_FOR_BLANK:
            continue  # too few locations for the row to be genuinely ambiguous
        out.append(
            {
                "entered_name": root,
                "entered_address": "",
                "true_brand_id": _brand_id(root),
                "true_location_entity_id": "",
                "source": "synthetic",
            }
        )

    LABEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LABEL_FILE.open("w", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["row_id", "entered_name", "entered_address",
                        "true_brand_id", "true_location_entity_id", "source"],
        )
        w.writeheader()
        for i, row in enumerate(out, start=1):
            w.writerow({"row_id": f"R{i:05d}", **row})

    brands = {r["true_brand_id"] for r in out}
    blank = sum(1 for r in out if not r["true_location_entity_id"])
    print(f"rows:             {len(out)}")
    print(f"brands:           {len(brands)}  ({len(kept)} reviewed + {SINGLETON_TARGET} one-row distractors)")
    print(f"blank location:   {blank}  ({blank / len(out):.1%} of rows)")
    print(f"by source:        registry_derived={sum(1 for r in out if r['source'] == 'registry_derived')}, "
          f"synthetic={sum(1 for r in out if r['source'] == 'synthetic')}")
    print(f"written to:       {LABEL_FILE}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", choices=["candidates", "freeze"], required=True)
    args = ap.parse_args()

    df = load_registry()

    if args.stage == "candidates":
        groups = derive_groups(df)
        write_candidates(df, groups)
        rows_per_name = df["name_key"].value_counts().to_dict()
        total = sum(sum(rows_per_name[n] for n in m) for m in groups.values())
        dropped = sum(1 for r in groups if r in _PROPOSED_DROPS)
        print(f"candidate brand groups: {len(groups)}  ({dropped} proposed for drop)")
        print(f"registry rows covered:  {total}")
        print(f"written to:             {REVIEW_FILE}")
        return

    freeze(df)


if __name__ == "__main__":
    main()
