"""Deterministic, display-only reviewer suggestions for REVIEW-confidence rows.

For a complaint the resolver could not confidently place, this module scans
the registry for a plausible brand family (exact distinctive-token overlap
only — see _distinctive_overlap) and ranks the branches in that family by how
well their address lines up with the entered one. The result rows are read-only
data for a human reviewer; nothing serialized by this module feeds back into a
resolution. The categorical address-ranking primitives are shared with
disambiguate_by_address's unique-only tie-break so the reviewer and resolver do
not disagree about whether a house number, street/type, or direction is
stronger evidence. The suggestion-only raw-score and entity-id ordering remain
display-only. See src.pipeline.py's insertion point for the data-flow boundary.

Brand-family admission still requires exact evidence: either an exact
distinctive token or the resolver's existing exact multi-word phrase rescue.
The phrase route covers chains such as "Compass Coffee" whose individual words
are generic across the registry but whose combination identifies one brand
family. Typo-only overlap remains excluded (for example, VAKER~MAKER), while
all results remain display-only and require explicit reviewer confirmation.
"""

import re
from dataclasses import dataclass
from typing import Optional

from rapidfuzz import fuzz

from src.clean_names import normalize_name, token_name_index
from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    parse_address,
    standardize_address,
    street_name_with_prefix,
)
from src.disambiguate import (
    _BASE_STREET_RANK,
    _DIRECTION_RANK,
    _HOUSE_NUMBER_RANK,
    _base_street_relation,
    _direction_relation,
    _distinctive_overlap,
    _exact_token_candidate_ids,
    _has_unaccounted_known_distinctive_token,
    _house_number_relation,
    _house_numbers,
    _significant_tokens,
    _street_line,
    _strip_trailing_possessive,
    build_exact_token_entity_index,
    build_phrase_index,
    build_registry_token_index,
)


@dataclass(frozen=True)
class BranchSuggestion:
    entity_id: str
    name: str
    address: str
    reason: str
    rank_evidence: str


_ORDINAL_WORD_RE = re.compile(r"^(\d+)([A-Za-z]*)$")
_ADDRESS_ALTERNATIVE_RE = re.compile(r"\bor\b", re.IGNORECASE)
_EITHER_PREFIX_RE = re.compile(r"^\s*either\b", re.IGNORECASE)


def _parse_address_alternatives(entered_address: str) -> list[dict]:
    """Parse each stated address alternative for reviewer-only ranking.

    Automatic resolution deliberately refuses a standalone ``or`` because it
    must not guess which location the complainant meant. The reviewer picker
    has a different contract: showing both matching branches is useful and no
    branch is selected without confirmation. Invalid fragments are ignored;
    if none names a street, the ordinary no-suggestion behavior remains.
    """
    raw_address = str(entered_address or "")
    fragments = [raw_address]
    if _ADDRESS_ALTERNATIVE_RE.search(raw_address):
        fragments.extend(_ADDRESS_ALTERNATIVE_RE.split(raw_address))

    parsed_alternatives = []
    for fragment in fragments:
        fragment = _EITHER_PREFIX_RE.sub("", fragment).strip()
        parsed = parse_address(fragment.strip())
        if parsed.get("StreetName"):
            parsed_alternatives.append(parsed)
    return parsed_alternatives


def _name_without_address_tokens(lookup_name: str, entered_address: str) -> str:
    """Remove exact address qualifiers before checking full brand support.

    Complaint names sometimes append a location (``Trader Joe's 25th NE``).
    Those tokens are evidence about the branch, not the brand, and requiring a
    registry name to account for them would reject the correct family. Compare
    with the same narrow possessive fold used by exact suggestion retrieval so
    the subtraction cannot introduce a broader name equivalence.

    This helper is suggestion-only. In particular, it does not change
    ``_has_unaccounted_known_distinctive_token`` or its automatic-resolution
    caller in ``disambiguate_by_address``.
    """
    address_tokens = {
        _strip_trailing_possessive(token)
        for token in normalize_name(entered_address).split()
    }
    return " ".join(
        token
        for token in normalize_name(lookup_name).split()
        if _strip_trailing_possessive(token) not in address_tokens
    )


def _fold_known_family_plurals(name: str, doc_freq: dict) -> str:
    """Fold a narrow plural only when its singular exists in the registry.

    The resolver predicate intentionally compares raw tokens, where
    SUPPLIES/SUPPLY scores too low to count as the same word. Reviewer families
    need to retain that ordinary filing variation, but a general stemmer would
    broaden identity semantics. This suggestion-only transform therefore folds
    only -IES/-S forms whose singular is already established by doc_freq;
    apostrophes and short brand tokens such as CVS are untouched.
    """
    folded = []
    for token in normalize_name(name).split():
        singular = token
        if "'" not in token and "’" not in token and len(token) > 4:
            if token.endswith("IES"):
                proposed = token[:-3] + "Y"
                if proposed in doc_freq:
                    singular = proposed
            elif token.endswith("S") and not token.endswith(("SS", "US", "IS")):
                proposed = token[:-1]
                if proposed in doc_freq:
                    singular = proposed
        folded.append(singular)
    return " ".join(folded)


def _display_case(word: str) -> str:
    """Title-case one street-name word, ordinal digits included.

    str.title() capitalizes the first letter of every alphabetic *run*, so a
    digit-led ordinal like "14TH" comes out "14Th" (the run starts at the
    "T", right after the non-letter "4"). Reviewer-facing text should read
    "14th St", not "14Th St" -- a digit-led word's letters stay lowercase
    entirely, same as any ordinary ordinal suffix.
    """
    match = _ORDINAL_WORD_RE.match(word)
    if match:
        digits, letters = match.groups()
        return digits + letters.lower()
    return word.capitalize()


def _reason_text(
    street_relation: str,
    hn_relation: str,
    direction_relation: str,
    entered_parsed: dict,
    ref_parsed: dict,
    entered_numbers: list,
) -> str:
    parts = ["exact brand"]

    if street_relation in ("name_type", "name"):
        street_name = street_name_with_prefix(ref_parsed)
        street_type = abbreviate_street_type(ref_parsed.get("StreetNamePostType", ""))
        words = street_name.split() + ([street_type] if street_type else [])
        parts.append(" ".join(_display_case(w) for w in words))
    else:
        parts.append("different street")

    if hn_relation == "mismatch":
        ref_numbers = _house_numbers(ref_parsed.get("AddressNumber"))
        entered_display = "/".join(str(n) for n in entered_numbers)
        ref_display = "-".join(str(n) for n in sorted(set(ref_numbers)))
        parts.append(f"house number mismatch: entered {entered_display}, registry {ref_display}")
    elif hn_relation == "match":
        parts.append("house number matches")

    if direction_relation == "conflict":
        entered_dir = abbreviate_directional(entered_parsed.get("StreetNamePostDirectional", ""))
        ref_dir = abbreviate_directional(ref_parsed.get("StreetNamePostDirectional", ""))
        parts.append(f"direction conflict: entered {entered_dir}, registry {ref_dir}")
    elif direction_relation == "agree":
        parts.append(f"direction agrees: {abbreviate_directional(ref_parsed.get('StreetNamePostDirectional', ''))}")

    return "; ".join(parts)


def _fuse_unfiled_apostrophes(name: str, doc_freq: dict) -> str:
    """Fuse a possessive's apostrophe when the registry files it fused.

    The registry stores GREGORYS COFFEE; a typed "Gregory's Coffee" keeps
    GREGORY'S, which neither equals GREGORYS nor, once the possessive is
    stripped, GREGORY. The token is fused only when the registry has no token
    spelled with the apostrophe and does have the fused one, so TRADER JOE'S
    and SHAW'S keep their registry-side possessive handling.
    """
    fused = []
    for token in normalize_name(name).split():
        bare = token.replace("'", "").replace("\u2019", "")
        if bare != token and token not in doc_freq and bare in doc_freq:
            token = bare
        fused.append(token)
    return " ".join(fused)


def suggest_for_row(
    lookup_name: str,
    entered_address: str,
    reference_df,
    doc_freq: dict,
    limit: int = 3,
    *,
    registry_tokens: Optional[dict] = None,
    reference_by_id: Optional[dict] = None,
    exact_token_entity_index: Optional[dict] = None,
    name_index: Optional[dict] = None,
    phrase_index: Optional[dict] = None,
) -> list[BranchSuggestion]:
    """Up to `limit` deterministic, address-ranked branch suggestions.

    `lookup_name` must already be alias-expanded by the caller (see
    src/pipeline.py's two call sites) — this module does not import or call
    src.aliases itself, so the same expanded name reaches both the row-level
    and clustered paths.

    `registry_tokens` (build_registry_token_index(), keyed by entity_id),
    `exact_token_entity_index`, `name_index`, `phrase_index`, and
    `reference_by_id` let a caller hand down indexes already built for the
    resolver. Exact-token retrieval produces a small candidate set; the same
    `_distinctive_overlap(..., use_phrase_rescue=True)` predicate used by
    address disambiguation then admits exact distinctive-token or exact phrase
    evidence. The full registry row is fetched only after admission. Results
    retain a total sort key, so set iteration cannot affect output order. All
    indexes retain build-if-None fallbacks for direct callers.

    CONTRACT: supplied indexes must come from the same reference_df and retain
    its entity order. They are not revalidated.
    """
    entered_alternatives = _parse_address_alternatives(entered_address)
    if not entered_alternatives:
        return []

    lookup_name = _fuse_unfiled_apostrophes(lookup_name, doc_freq)
    input_tokens = _significant_tokens(lookup_name)
    if not input_tokens:
        return []
    brand_name = _name_without_address_tokens(lookup_name, entered_address)

    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)
    if reference_by_id is None:
        reference_by_id = {
            row.entity_id: row for row in reference_df.itertuples(index=False)
        }
    if exact_token_entity_index is None:
        exact_token_entity_index = build_exact_token_entity_index(registry_tokens)
    if name_index is None:
        name_index = token_name_index(reference_df)
    if phrase_index is None:
        phrase_index = build_phrase_index(name_index)

    candidate_ids = _exact_token_candidate_ids(
        input_tokens, doc_freq, exact_token_entity_index
    )
    # The ordinary retrieval helper deliberately skips generic tokens. Add
    # their already-indexed postings here so the existing phrase rescue can
    # see combinations such as COMPASS + COFFEE; its exact co-occurrence test
    # remains the admission gate, so a shared generic token alone earns
    # nothing and no registry scan is introduced.
    for token in input_tokens:
        candidate_ids.update(
            exact_token_entity_index.get(_strip_trailing_possessive(token), ())
        )

    admitted = []
    for entity_id in candidate_ids:
        ref_tokens = registry_tokens[entity_id]
        _, is_exact = _distinctive_overlap(
            input_tokens,
            ref_tokens,
            doc_freq,
            name_index,
            use_phrase_rescue=True,
            phrase_index=phrase_index,
        )
        if not is_exact:
            continue
        row = reference_by_id[entity_id]
        admitted.append((entity_id, row))

    # Exact overlap admits a family on one distinctive token. That is
    # intentionally enough for typo tolerance (TATTE + unknown VAKER), but it
    # can also admit a different family that shares only JOE with TRADER JOE'S.
    # Reuse the resolver's existing account-for-every-known-distinctive-token
    # predicate as a display-only narrowing. Address qualifiers were removed
    # from brand_name above, so C122's ``25th NE`` cannot veto the correct
    # Trader Joe's branch.
    #
    # Narrow only when at least one admitted row clears the stronger predicate.
    # If none does (for example, ``Walgreens on the west side``, where WEST
    # and SIDE are location prose rather than registry-name words), retain the
    # original family instead of making the picker disappear. This only drops
    # display rows when a better-supported family exists; it never creates or
    # changes an automatic assignment.
    folded_brand_name = _fold_known_family_plurals(brand_name, doc_freq)
    fully_supported = [
        pair
        for pair in admitted
        if not _has_unaccounted_known_distinctive_token(
            folded_brand_name,
            _fold_known_family_plurals(pair[1].registered_name, doc_freq),
            doc_freq,
        )
    ]
    if fully_supported:
        admitted = fully_supported

    scored = []
    for entity_id, row in admitted:
        ref_parsed = parse_address(row.address_line1)
        ref_numbers = _house_numbers(ref_parsed.get("AddressNumber"))
        ranked_alternatives = []
        for entered_parsed in entered_alternatives:
            entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))
            hn_relation = _house_number_relation(entered_numbers, ref_numbers)
            street_relation = _base_street_relation(entered_parsed, ref_parsed)
            direction_relation = _direction_relation(entered_parsed, ref_parsed)
            addr_score = fuzz.token_set_ratio(
                _street_line(entered_parsed), _street_line(ref_parsed)
            )
            ranked_alternatives.append(
                (
                    _HOUSE_NUMBER_RANK[hn_relation],
                    _BASE_STREET_RANK[street_relation],
                    _DIRECTION_RANK[direction_relation],
                    -addr_score,
                    entered_parsed,
                    entered_numbers,
                    hn_relation,
                    street_relation,
                    direction_relation,
                    addr_score,
                )
            )
        (
            _, _, _, _, entered_parsed, entered_numbers, hn_relation,
            street_relation, direction_relation, addr_score,
        ) = min(ranked_alternatives, key=lambda item: item[:4])

        scored.append(
            (
                row, hn_relation, street_relation, direction_relation,
                addr_score, ref_parsed, entered_parsed, entered_numbers,
            )
        )

    if not scored:
        return []

    scored.sort(
        key=lambda item: (
            _HOUSE_NUMBER_RANK[item[1]],
            _BASE_STREET_RANK[item[2]],
            _DIRECTION_RANK[item[3]],
            -item[4],
            item[0].entity_id,
        )
    )

    suggestions = []
    for (
        row, hn_relation, street_relation, direction_relation, addr_score,
        ref_parsed, entered_parsed, entered_numbers,
    ) in scored[:limit]:
        full_ref_address = f"{row.address_line1}, {row.city}, {row.state} {row.zip}"
        address = standardize_address(parse_address(full_ref_address))
        reason = _reason_text(
            street_relation, hn_relation, direction_relation, entered_parsed, ref_parsed, entered_numbers
        )
        rank_evidence = (
            f"brand:exact|hn:{hn_relation}|street:{street_relation}|"
            f"dir:{direction_relation}|addr:{int(round(addr_score))}"
        )
        suggestions.append(
            BranchSuggestion(
                entity_id=row.entity_id,
                name=row.registered_name,
                address=address,
                reason=reason,
                rank_evidence=rank_evidence,
            )
        )
    return suggestions
