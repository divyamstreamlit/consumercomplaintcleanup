"""Audit the multi-word-brand phrase rescue (src/clean_names.py:is_distinctive_phrase).

The phrase rescue lets a name built entirely from individually-generic words
("Compass Coffee") still count as brand evidence when those words rarely
co-occur. But rarity alone can't tell a rare *brand* from a rare generic
*category* ("Smoke Shop", "Capitol Hill Cleaners"), so the rescue is used only
in the address-confirmed path (see disambiguate.py). This script makes that
trade-off measurable: it lists every registry name the rescue fires on, so the
false-positive surface can be eyeballed on each registry refresh rather than
assumed away.

A flagged name is one where *every* significant token is individually generic
(so the per-token check would block it) yet the token combination co-occurs in
fewer than GENERIC_TOKEN_MIN_ROWS distinct names (so the rescue treats it as
distinctive). Sorted rarest-combo first, since those are the most confidently
treated as "brands" and thus the most consequential to get wrong.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/diagnose_generic_phrases.py
    PYTHONPATH=. .venv/bin/python scripts/diagnose_generic_phrases.py --all
    PYTHONPATH=. .venv/bin/python scripts/diagnose_generic_phrases.py --limit 100
"""

import argparse

import pandas as pd

from src.clean_names import (
    _strip_numeric_tokens,
    is_sole_brand_phrase,
    is_generic_token,
    normalize_name,
    token_document_frequency,
    token_name_index,
)
from src.config import GENERIC_TOKEN_MIN_ROWS
from src.disambiguate import _significant_tokens


def find_flagged_names(reference_df: pd.DataFrame):
    """Return the distinct registry names the phrase rescue treats as distinctive.

    Each entry is (name, sorted_tokens, cooccurrence_count), where the count is
    how many distinct registry names contain all of the name's significant
    tokens — the exact quantity is_distinctive_phrase thresholds on.
    """
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)

    distinct_names = {
        _strip_numeric_tokens(normalize_name(name)) for name in reference_df["registered_name"]
    }

    flagged = []
    for name in distinct_names:
        tokens = _significant_tokens(name)
        if len(tokens) < 2:
            continue
        # The rescue only ever matters when the per-token check fails, i.e.
        # every shared token is individually generic — mirror that condition.
        if not all(is_generic_token(t, doc_freq) for t in tokens):
            continue
        if not is_sole_brand_phrase(tokens, name_index, doc_freq):
            continue
        name_sets = [name_index[t] for t in tokens]  # all present: they're generic tokens
        cooccurrence = len(frozenset.intersection(*name_sets))
        flagged.append((name, tuple(sorted(tokens)), cooccurrence))

    flagged.sort(key=lambda r: (r[2], r[0]))
    return flagged, len(distinct_names)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reference",
        default="data/reference/dc_businesses.csv",
        help="Path to the reference business-registry CSV",
    )
    parser.add_argument(
        "--limit", type=int, default=40, help="Max flagged names to print (ignored with --all)"
    )
    parser.add_argument("--all", action="store_true", help="Print every flagged name")
    args = parser.parse_args()

    reference_df = pd.read_csv(args.reference)
    flagged, total_distinct = find_flagged_names(reference_df)

    print(f"Reference: {args.reference}")
    print(f"Distinct registry names: {total_distinct}")
    print(
        f"Phrase-rescue fires on: {len(flagged)} names "
        f"({100 * len(flagged) / total_distinct:.1f}%) "
        f"[co-occurrence floor = {GENERIC_TOKEN_MIN_ROWS}]"
    )

    # Distribution across co-occurrence counts: the rarest combos (count 1-2)
    # are the ones treated most confidently as brands.
    dist = {}
    for _, _, count in flagged:
        dist[count] = dist.get(count, 0) + 1
    print("\nBy co-occurrence count (how many distinct names share the whole combo):")
    for count in sorted(dist):
        print(f"  co-occurs in {count:2d} names: {dist[count]} flagged")

    shown = flagged if args.all else flagged[: args.limit]
    print(f"\nFlagged names ({'all' if args.all else f'first {len(shown)} of {len(flagged)}'}):")
    print(f"  {'co-occ':>6}  name")
    for name, _tokens, count in shown:
        print(f"  {count:>6}  {name}")


if __name__ == "__main__":
    main()
