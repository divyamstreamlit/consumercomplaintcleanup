"""Curated nickname/abbreviation → canonical-name table for well-known DC
businesses.

The deterministic fuzzy matcher can't place very terse local shorthand ("CYM",
"BP", "Mickey D's") against the registry, and the Foursquare Places API returns
the *wrong* venue for those queries ("BP" → the BP gas station, "GC" → The
Georgetown Inn). This table expands a recognized alias to the business's full
name so both the deterministic match and the Foursquare query have something
real to work with.

Expansion is deliberately narrow and always feeds back into the *same* matching
+ address-guardrail machinery: an expanded name still has to fuzzy-match the
registry and clear the entered-vs-registry address check before it can resolve.
So a wrong expansion (e.g. a "BP" that really was the gas station) is caught by
the address guardrail and stays REVIEW rather than resolving — the alias only
adds a candidate, it never overrides the safety nets.

CORRECTION 2026-09-16 (MEASURED; the paragraph above is left as written so the
claim this replaces stays readable). The last sentence holds. The one before it
is too strong in one case, and it names one guardrail where there are two.

  * Two nets, in a disjunction, not one. A wrong expansion to a different
    quadrant is vetoed by `conflicts_with_entered_address`; ablating that
    function alone does not free the row, because `address_consistency_check`
    then vetoes the same row as `street_name_mismatch`. Only ablating both
    lets a deliberately-wrong "CYM" resolve HIGH to the wrong entity. Either
    net alone is sufficient there; neither is necessary; the pair is what
    holds. A single-net ablation is therefore not evidence about this claim.
  * "stays REVIEW" is false when the wrong target sits on the SAME street and
    quadrant as the entered address. That is `house_number_mismatch`, which
    src/pipeline.py demotes HIGH -> MEDIUM by design (the building still
    corroborates the name) rather than vetoing. Measured: a "CYM" forced to
    "ABH PARTNERS LLC" @ 1015 15TH ST NW against an entered 1515 15th St NW
    resolves, at MEDIUM, into the "verify" review bucket.

  The guarantee this table actually carries is **never AUTO** — BUCKET_AUTO
  needs HIGH *and* an entity_id (src/review.py:335), and no wrong expansion
  measured reaches both. Population: one CYM row against the real 18,048-row
  registry, three wrong targets chosen to sit in each address relationship.
  Not a sweep of the curated seven.

Because these are short, potentially-ambiguous strings, only add entries that
are unmistakable DC institutions and keep the alias specific enough that a
word-boundary prefix match won't sweep in unrelated names.
"""

from src.clean_names import normalize_name

# canonical registry-facing name -> list of raw alias spellings a complainant
# might type. Both sides are normalized (upper-cased, punctuation-fused) before
# comparison, so list the natural spelling variants (with/without apostrophe,
# "&" vs "and") rather than pre-normalizing here.
BUSINESS_ALIASES: dict[str, list[str]] = {
    "Call Your Mother Deli": ["CYM"],
    "Trader Joe's": ["TJ's", "TJs"],
    "McDonald's": ["Mickey D's", "Mickey Ds"],
    "Le Diplomate": ["Le Dip"],
    "Politics and Prose": ["P&P", "P and P"],
    "Busboys and Poets": ["BP"],
    "Georgetown Cupcake": ["GC"],
}


# Reviewer-authored aliases, installed at runtime by the app (see
# src/reviewer_aliases.py). EMPTY BY DEFAULT and empty in every context that
# does not call install_reviewer_aliases -- the CLI, the eval scripts, the
# test suite and the offline probes all resolve exactly the curated seven, so
# this feature is off the default path and cannot move a scoreboard number
# that was measured without it.
_REVIEWER_ALIASES: dict[str, list[str]] = {}


def _build_lookup() -> list[tuple[list[str], str]]:
    """Flatten the table into (normalized-alias-tokens, canonical) pairs, sorted
    longest-alias-first so a multi-token alias is tried before a shorter one
    that shares its leading token.

    Reviewer-authored entries are merged in here rather than consulted in a
    second pass, so both halves obey one sort and one spelling normalization.
    A reviewer entry wins a tie against a curated entry of the same length:
    correcting a shipped expansion is the point of letting a reviewer write
    one, and precedence costs nothing in safety because both halves feed the
    identical downstream nets.
    """
    pairs: list[tuple[list[str], str]] = []
    for source_rank, table in ((0, _REVIEWER_ALIASES), (1, BUSINESS_ALIASES)):
        for canonical, aliases in table.items():
            for alias in aliases:
                tokens = normalize_name(alias).split()
                if tokens:
                    pairs.append((tokens, canonical, source_rank))
    pairs.sort(key=lambda p: (-len(p[0]), p[2]))
    return [(tokens, canonical) for tokens, canonical, _ in pairs]


_ALIAS_LOOKUP = _build_lookup()


def install_reviewer_aliases(table: dict[str, list[str]]) -> None:
    """Replace the reviewer-authored overlay and rebuild the lookup.

    `table` is in BUSINESS_ALIASES' shape (canonical -> [raw spellings]);
    ReviewerAliasStore.as_table() produces it. Replaces rather than merges, so
    an alias a reviewer deleted actually stops applying.

    Process-global, like the curated table it extends, because
    expand_business_alias is imported by name into ten modules and threading a
    table through all of them would put the reviewer's entries on some paths
    and not others. A caller that installs aliases owns clearing them.
    """
    global _REVIEWER_ALIASES, _ALIAS_LOOKUP
    _REVIEWER_ALIASES = {
        canonical: list(aliases) for canonical, aliases in (table or {}).items()
    }
    _ALIAS_LOOKUP = _build_lookup()


def clear_reviewer_aliases() -> None:
    """Drop the reviewer overlay, restoring the curated-only table."""
    install_reviewer_aliases({})


def reviewer_alias_count() -> int:
    """How many reviewer-authored spellings are currently installed."""
    return sum(len(v) for v in _REVIEWER_ALIASES.values())


def expand_business_alias(raw_name: str) -> str:
    """Return the canonical business name if `raw_name` starts with a known
    alias (on a word boundary), otherwise return `raw_name` unchanged.

    A location qualifier after the alias ("CYM 15th Street", "BP Takoma") is
    intentionally dropped — the entered address, not the qualifier, is what
    disambiguates *which* branch, and the registry match is on the brand name.
    """
    tokens = normalize_name(raw_name).split()
    if not tokens:
        return raw_name
    for alias_tokens, canonical in _ALIAS_LOOKUP:
        n = len(alias_tokens)
        if tokens[:n] == alias_tokens:
            return canonical
    return raw_name
