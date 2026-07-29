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


def _build_lookup() -> list[tuple[list[str], str]]:
    """Flatten the table into (normalized-alias-tokens, canonical) pairs, sorted
    longest-alias-first so a multi-token alias is tried before a shorter one
    that shares its leading token."""
    pairs: list[tuple[list[str], str]] = []
    for canonical, aliases in BUSINESS_ALIASES.items():
        for alias in aliases:
            tokens = normalize_name(alias).split()
            if tokens:
                pairs.append((tokens, canonical))
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    return pairs


_ALIAS_LOOKUP = _build_lookup()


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
