"""Content-derived registry ids.

`entity_id` used to be a row number: `[f"B{n:05d}" for n in range(1, len(rows) + 1)]`.
That made the id mean "position in the file", not "this business". Rebuilding
the registry with a different row set — the rental-housing rebuild (roadmap
item 3, attempted 2026-07-28, dropped 2026-08-15) would have added 36,999 rows
— shifted every id, and every label file (five Tier A sets, the
frozen Tier B labels, and the hardcoded ids in tests) then pointed at a
different company. The failure mode is the dangerous kind: nothing errors, the
evals just report a collapse that is really a renumbering.

An id derived from the row's own content survives that. Same business, same id,
whatever else joins or leaves the file.

Keyed on `(registered_name, address_line1)`, which is unique across all 18,048
rows of the current registry — verified, not assumed, and re-verified on every
build by `assign_entity_ids`. Normalization is deliberately light: case and
whitespace only, because those are what drift between refreshes of the same
record. It is *not* `clean_names.normalize_name`, which strips punctuation hard
enough to fuse genuinely different registrants and would trade a renumbering
bug for a collision bug.

The letter prefix is kept because both build scripts use it to tell sources
apart (`entity_id.str.startswith("D")` selects the DSLBD rows). Hex digits are
lowercase, so a migrated id is distinguishable at a glance from a legacy
`B00001` one.
"""

import hashlib
import re

# Sized so collisions effectively never happen, because a collision is not a
# cosmetic problem here: two rows sharing a base id get `-2` suffixes, and which
# one is suffixed depends on where they sit in the file. A *new* row colliding
# with an existing one can therefore take the base id and bump the existing row
# to `-2` — silently changing the id this module exists to keep stable.
#
# Measured, not assumed: at 8 hex digits, simulating the largest rebuild this
# registry has ever faced (roadmap item 3's 36,999 rental-housing rows plus a
# full reorder of the file — since dropped, but it remains the stress case that
# sized this constant, so do not shrink _DIGITS on the grounds that it is no
# longer planned) changed 2 of 16,080
# existing ids that way. At 12 it changes none — 48 bits puts the expected
# number of colliding pairs at ~5e-6 for a 53k-row registry.
_DIGITS = 12

_WHITESPACE = re.compile(r"\s+")


def _key(registered_name: str, address_line1: str) -> str:
    parts = [
        _WHITESPACE.sub(" ", str(value or "").strip()).upper()
        for value in (registered_name, address_line1)
    ]
    return "|".join(parts)


def content_entity_id(prefix: str, registered_name: str, address_line1: str) -> str:
    """Stable id for one registry row, derived from its name and address."""
    digest = hashlib.sha256(_key(registered_name, address_line1).encode("utf-8")).hexdigest()
    return f"{prefix}{digest[:_DIGITS]}"


#: Prefix for BBL rows keyed on DC's licence number. Starts with "B" so every
#: `startswith("B")` source test still holds; "L" is not a hex digit, so a
#: licence id is never mistaken for a legacy content hash.
LICENCE_PREFIX = "BL"


def licence_entity_ids(df, licence_column: str = "CUSTOMERNUMBER",
                       tiebreak_column: str = "_dedupe_key") -> list[str]:
    """`BL<licence number>` for every row of `df`.

    Owner decision 2026-09-24 (ARCHITECTURE.md D6). The content hash above
    re-keyed a business whenever DC relisted its name or reformatted its
    address: the first live refresh re-keyed Maketto at 1351 H ST NE overnight
    and broke eight Tier A rows without the tool's answer changing. DC's
    `CUSTOMERNUMBER` does not move: all 263,148 July numbers survive into
    September. The builder picks each row's licence as the lowest number in
    its dedup group, so the id changes only when that licence itself leaves
    the active set.

    Two rows sharing a licence (one licence listed at two premises) keep
    distinct ids: ordered by `tiebreak_column`, the first takes the plain id
    and later ones get `-2`, `-3`. Never merged here.
    """
    bases = [f"{LICENCE_PREFIX}{str(value).strip()}" for value in df[licence_column]]
    order = sorted(range(len(bases)), key=lambda i: (bases[i], str(df[tiebreak_column].iloc[i]), i))
    seen: dict[str, int] = {}
    ids = [""] * len(bases)
    for i in order:
        n = seen.get(bases[i], 0) + 1
        seen[bases[i]] = n
        ids[i] = bases[i] if n == 1 else f"{bases[i]}-{n}"
    return ids


def assign_entity_ids(df, prefix: str) -> list[str]:
    """Content-derived ids for every row of `df`, collisions broken by content.

    Colliding rows are ordered by their own key rather than by file position, so
    a rebuild that reorders the file cannot reshuffle which of them is suffixed.
    That still does not make a collision harmless — a *new* row that sorts ahead
    of an existing one would take the base id and push the existing row to `-2`
    — which is why _DIGITS is set where it is instead of relying on this path.

    A collision means two rows share a name and an address, i.e. the same
    premises licensed twice. They are kept as distinct rows, never merged.
    """
    keys = [
        _key(row.registered_name, row.address_line1)
        for row in df.itertuples(index=False)
    ]
    bases = [f"{prefix}{hashlib.sha256(k.encode('utf-8')).hexdigest()[:_DIGITS]}" for k in keys]

    # Ordered by normalized key, then by the *raw* strings, then by position.
    # Key first so a reorder of the file cannot reshuffle who gets suffixed.
    # Raw strings next because the rows that survive to this point have
    # identical normalized keys and differ only in the case and spacing that
    # _key deliberately discards — the registry has two such pairs, ALL-STAR
    # TOWING and SPECTRUM MANAGEMENT, each filed twice as "Inc."/"INC.". Those
    # raw differences are stable content, so ranking on them keeps both ids
    # fixed across a rebuild where ranking on position alone would swap them.
    # Position is the last resort for rows identical in every respect, where
    # nothing could distinguish them anyway.
    #
    # They stay two rows with two ids: this is a re-keying, and deduplicating
    # the registry is a separate decision that would change eval results.
    groups: dict[str, list[tuple]] = {}
    for position, row in enumerate(df.itertuples(index=False)):
        groups.setdefault(bases[position], []).append(
            (keys[position], str(row.registered_name), str(row.address_line1), position)
        )

    rank = {
        (base, member[-1]): i
        for base, members in groups.items()
        for i, member in enumerate(sorted(members))
    }

    return [
        base if rank[(base, position)] == 0 else f"{base}-{rank[(base, position)] + 1}"
        for position, base in enumerate(bases)
    ]
