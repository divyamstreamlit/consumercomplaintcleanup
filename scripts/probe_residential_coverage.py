"""How often does the residential lane find the building a tenant means?

**A probe, not a scorer.** It writes nothing, reads no label file, and produces
no number that belongs on the Tier A line. Tier A is the four storefront suites
`.githooks/pre-push` names; this measures a different lane against a different
kind of truth and the two must never be added together.

The truth it measures against is the residential index itself, which is why no
answer key had to be authored for it. Every probe address is a real DC property
address lifted straight out of `data/reference/dc_residential_relationships.csv.gz`
and `dc_rentregistry_relationships.csv.gz` (DLCP Basic Business Licenses and the
DHCD Rent Registry). The probe then retypes that address the way a tenant
plausibly would -- unit number glued to the quadrant, street type spelled out,
ZIP appended -- and asks whether `property_ids()` still returns the property the
address came from. A sampled address cannot be mislabelled: it is the index's
own record of itself.

Two directions, reported apart and never blended (EVAL.md Rule 3):

  RECALL   the retyped address must still find its own property. A miss here
           costs a reviewer the leads for a real building.
  SAFETY   a corrupted locator -- dropped quadrant, wrong quadrant, wrong house
           number -- must NOT return the original property. The probe also
           reports when it returns a different property; that second direction
           used to be invisible even though it can hand a reviewer another
           resident's landlord.

The safety variants encode a decision already made in `property_address_key`:
"a quadrant is never discarded, so an NW complaint cannot match a same-name SE
street by address alone." DC has 297 address stems that exist at more than one
quadrant (MEASURED 2026-09-11 over the combined index), so this is a live
hazard, not a hypothetical.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/probe_residential_coverage.py
    PYTHONPATH=. .venv/bin/python scripts/probe_residential_coverage.py --sample 4000 --seed 7
"""
from __future__ import annotations

import argparse
import random
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, ".")
from src.residential import ResidentialIndex, property_address_key
from src.residential_sources import RESIDENTIAL_SOURCE_PATHS

# A key that ends in a quadrant is the only shape every variant below is
# well-defined on: "spell the quadrant out" and "drop the quadrant" both need
# one to be there. Keys without a quadrant are counted and skipped, never
# silently folded into the denominator.
_QUADRANT_TAIL = re.compile(r"^(?P<stem>.+?) (?P<quadrant>NW|NE|SW|SE)$")

_SPELLED_QUADRANT = {"NW": "Northwest", "NE": "Northeast", "SW": "Southwest", "SE": "Southeast"}
_SPELLED_TYPE = {
    "ST": "Street", "AVE": "Avenue", "RD": "Road", "PL": "Place", "DR": "Drive",
    "CT": "Court", "TER": "Terrace", "CIR": "Circle", "BLVD": "Boulevard", "LN": "Lane",
}
_OTHER_QUADRANT = {"NW": "SE", "NE": "SW", "SW": "NE", "SE": "NW"}


def _titled(key: str) -> str:
    """Render an index key the way a tenant would type it, not as SHOUTING.

    Purely cosmetic -- `property_address_key` upper-cases everything anyway, so
    this changes no outcome. It exists so a failing variant printed in the
    report reads like a complaint field instead of a database row.
    """
    parts = []
    for part in key.split():
        if part in _SPELLED_QUADRANT or part.isdigit() or re.match(r"^\d+(ST|ND|RD|TH)$", part):
            parts.append(part)
        else:
            parts.append(part.title())
    return " ".join(parts)


def build_variants(key: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return (recall_variants, safety_variants) for one quadrant-ended key."""
    match = _QUADRANT_TAIL.match(key)
    if not match:
        return {}, {}
    stem, quadrant = match.group("stem"), match.group("quadrant")
    base = _titled(key)
    stem_titled = _titled(stem)

    tokens = stem.split()
    street_type = tokens[-1] if len(tokens) > 2 else ""
    spelled_type = _SPELLED_TYPE.get(street_type)

    recall = {
        "as_typed_clean": base,
        "lowercased": base.lower(),
        "unit_comma_apt": f"{base}, Apt 304",
        "unit_hash": f"{base} #304",
        "unit_word": f"{base} Unit 304",
        # One typing habit, seven shapes. The probe measured only the first of
        # them until 2026-09-12 and so under-reported the defect: the bare
        # form, the two punctuated forms, the spelled-out quadrant and the
        # lettered unit all lose the quadrant the same way. They are separate
        # rows because a fix can reach some and miss others -- the letter
        # suffix in particular is a different rule from the digits.
        "unit_glued_to_quadrant": f"{base}304",
        "unit_glued_hyphen": f"{base}-304",
        "unit_glued_period": f"{base}.304",
        "unit_glued_spelled_quadrant": f"{stem_titled} {_SPELLED_QUADRANT[quadrant]}304",
        "unit_glued_letter_suffix": f"{base}304B",
        "quadrant_spelled_out": f"{stem_titled} {_SPELLED_QUADRANT[quadrant]}",
        "city_state_zip_appended": f"{base}, Washington, DC 20020",
        "trailing_period": f"{base}.",
        "double_spaced": base.replace(" ", "  "),
    }
    if spelled_type:
        recall["street_type_spelled_out"] = _titled(
            " ".join(tokens[:-1])
        ) + f" {spelled_type} {quadrant}"

    safety = {
        "quadrant_dropped": stem_titled,
        "quadrant_wrong": f"{stem_titled} {_OTHER_QUADRANT[quadrant]}",
        "house_number_wrong": _titled(
            " ".join([str(int(tokens[0]) + 1) if tokens[0].isdigit() else tokens[0], *tokens[1:]])
        ) + f" {quadrant}",
    }
    return recall, safety


def load_index(paths: tuple[str, ...]) -> ResidentialIndex:
    frames = []
    for path in paths:
        if Path(path).exists():
            frames.append(pd.read_csv(path, dtype=str, keep_default_na=False))
    if not frames:
        raise SystemExit(
            "no residential source found. Expected one of:\n  "
            + "\n  ".join(paths)
            + "\nBuild it with scripts/build_residential_reference.py, or pass --sources."
        )
    return ResidentialIndex.from_dataframe(pd.concat(frames, ignore_index=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=2000, help="properties to probe (default 2000)")
    parser.add_argument("--seed", type=int, default=11, help="sampling seed (default 11)")
    parser.add_argument("--sources", nargs="+", default=list(RESIDENTIAL_SOURCE_PATHS))
    parser.add_argument("--show", type=int, default=4, help="example misses to print per variant")
    args = parser.parse_args()

    index = load_index(tuple(args.sources))
    print(f"index: {index.property_count:,} properties, {index.relationship_count:,} relationships")

    # Probe the address key space, not the property space: one key may serve
    # several properties, and it is the key a tenant actually types.
    keyed: list[tuple[str, frozenset[str]]] = sorted(index._by_address.items())
    with_quadrant = [(k, p) for k, p in keyed if _QUADRANT_TAIL.match(k)]
    print(
        f"address keys: {len(keyed):,} total, {len(with_quadrant):,} end in a quadrant "
        f"({len(keyed) - len(with_quadrant):,} skipped -- no quadrant to vary)"
    )

    rng = random.Random(args.seed)
    sample = rng.sample(with_quadrant, min(args.sample, len(with_quadrant)))
    print(f"probing {len(sample):,} sampled address keys, seed {args.seed}\n")
    if len(sample) < len(with_quadrant):
        # A fix that changes property_address_key changes the key space, so the
        # same seed draws a DIFFERENT sample from a list that is no longer the
        # same list. A small before/after delta then measures the redraw, not
        # the fix. Measured 2026-09-12: a 4 -> 3 "improvement" in
        # quadrant_dropped at n=3,000 was entirely the redraw, and the whole
        # key space showed 18 -> 18. Sampling is for one-off coverage; a
        # before/after comparison needs --sample above the key-space size.
        print(
            f"  NOTE: this is a {len(sample):,}-of-{len(with_quadrant):,} sample. Do not compare\n"
            f"  two runs across a change to property_address_key at this size -- the key space\n"
            f"  moves under the seed. Use --sample {len(with_quadrant) + 1:,} for a before/after.\n"
        )

    recall_hits: dict[str, int] = {}
    recall_misses: dict[str, list[str]] = {}
    safety_leaks: dict[str, int] = {}
    safety_wrong_property: dict[str, int] = {}
    safety_examples: dict[str, list[str]] = {}
    safety_wrong_examples: dict[str, list[str]] = {}
    trials = 0
    safety_trials = 0
    safety_control_misses = 0

    for key, expected in sample:
        recall, safety = build_variants(key)
        if not recall:
            continue
        trials += 1
        clean_source_found = False
        for name, typed in recall.items():
            found = index.property_ids(address=typed)
            if found & expected:
                recall_hits[name] = recall_hits.get(name, 0) + 1
                if name == "as_typed_clean":
                    clean_source_found = True
            else:
                recall_misses.setdefault(name, []).append(f"{typed!r} -> {property_address_key(typed)!r}")
        # A corruption experiment has no valid source-property control when
        # the clean rendering already misses that source key. Three malformed
        # doubled-directional keys currently have this shape. Counting their
        # variants as wrong-property returns would attribute the stored parse
        # defect to the corruption the probe introduced.
        if not clean_source_found:
            safety_control_misses += 1
            continue
        safety_trials += 1
        for name, typed in safety.items():
            found = index.property_ids(address=typed)
            if found & expected:
                safety_leaks[name] = safety_leaks.get(name, 0) + 1
                safety_examples.setdefault(name, []).append(
                    f"{typed!r} -> {property_address_key(typed)!r} still returned the source property"
                )
            wrong = found - expected
            if wrong:
                safety_wrong_property[name] = safety_wrong_property.get(name, 0) + 1
                safety_wrong_examples.setdefault(name, []).append(
                    f"{typed!r} -> {property_address_key(typed)!r} returned different properties "
                    + ", ".join(sorted(wrong))
                )

    # Each variant carries its own denominator. street_type_spelled_out is only
    # built for a street type with a spelled form, so dividing it by the sample
    # size counted 25 never-generated trials as misses and reported 99.1% where
    # the true rate over generated trials was 99.9% (MEASURED 2026-09-12, seed
    # 11, n=3,000). A rate is only honest against the trials it actually ran.
    print(f"RECALL -- retyped address must still find its own property")
    print(f"  {'variant':<28} {'found':>7} {'of':>7} {'rate':>8}")
    for name in sorted(recall_hits | {k: 0 for k in recall_misses}, key=lambda n: -recall_hits.get(n, 0)):
        hits = recall_hits.get(name, 0)
        attempts = hits + len(recall_misses.get(name, ()))
        print(f"  {name:<28} {hits:>7,} {attempts:>7,} {100 * hits / attempts:>7.2f}%")

    print(
        "\nSAFETY -- corrupted locator must NOT return the source property  "
        f"(n={safety_trials:,} each; {safety_control_misses:,} clean-control misses skipped)"
    )
    print(
        f"  {'variant':<28} {'source':>7} {'source %':>9} "
        f"{'different':>10} {'different %':>11}"
    )
    for name in ("quadrant_dropped", "quadrant_wrong", "house_number_wrong"):
        leaks = safety_leaks.get(name, 0)
        wrong = safety_wrong_property.get(name, 0)
        print(
            f"  {name:<28} {leaks:>7,} {100 * leaks / safety_trials:>8.2f}% "
            f"{wrong:>10,} {100 * wrong / safety_trials:>10.2f}%"
        )

    if args.show:
        shown = [(n, m) for n, m in sorted(recall_misses.items()) if m]
        if shown:
            print("\nexample recall misses:")
            for name, misses in shown:
                print(f"  {name}  ({len(misses):,} misses)")
                for line in misses[:args.show]:
                    print(f"      {line}")
        for name, examples in sorted(safety_examples.items()):
            print(f"\nexample SAFETY leaks -- {name} ({len(examples):,}):")
            for line in examples[:args.show]:
                print(f"      {line}")
        for name, examples in sorted(safety_wrong_examples.items()):
            print(f"\nexample WRONG-PROPERTY returns -- {name} ({len(examples):,}):")
            for line in examples[:args.show]:
                print(f"      {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
