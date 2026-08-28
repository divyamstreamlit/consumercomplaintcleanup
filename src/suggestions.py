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

`is_exact` (not the looser fuzzy-typo overlap `_distinctive_overlap` also
supports) is the only brand-family admission rule in v1: it is what keeps an
unrelated business admitted into a resolver match only via typo tolerance
(e.g. "Magic Maker" fuzzy-matching "Tatte Vaker" on VAKER~MAKER) out of a
suggestion family that a reviewer would read as "same brand." A real brand
built entirely from individually-generic tokens ("Compass Coffee") therefore
has no v1 suggestion family either — a recorded limitation, not an oversight.
"""

import re
from dataclasses import dataclass
from typing import Optional

from rapidfuzz import fuzz

from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    canonicalize_street_name,
    parse_address,
    standardize_address,
)
from src.disambiguate import (
    _BASE_STREET_RANK,
    _DIRECTION_RANK,
    _HOUSE_NUMBER_RANK,
    _base_street_relation,
    _direction_relation,
    _distinctive_overlap,
    _exact_token_candidate_ids,
    _house_number_relation,
    _house_numbers,
    _significant_tokens,
    _street_line,
    build_exact_token_entity_index,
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
        street_name = canonicalize_street_name(ref_parsed.get("StreetName", ""))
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
) -> list[BranchSuggestion]:
    """Up to `limit` deterministic, address-ranked branch suggestions.

    `lookup_name` must already be alias-expanded by the caller (see
    src/pipeline.py's two call sites) — this module does not import or call
    src.aliases itself, so the same expanded name reaches both the row-level
    and clustered paths.

    `registry_tokens` (build_registry_token_index(), keyed by entity_id),
    `exact_token_entity_index`, and `reference_by_id` let a caller hand down
    indexes it already built for the resolver. Exact-token retrieval narrows
    the candidate set before the unchanged exact-brand admission check; the
    full registry row is fetched only after admission. The scored results have
    a total sort key, so indexed set iteration cannot affect output order. All
    three indexes have build-if-None fallbacks for direct callers.

    CONTRACT: supplied indexes must come from the same reference_df and retain
    its entity order. They are not revalidated.
    """
    entered_parsed = parse_address(entered_address)
    if "StreetName" not in entered_parsed:
        return []

    input_tokens = _significant_tokens(lookup_name)
    if not input_tokens:
        return []

    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)
    if reference_by_id is None:
        reference_by_id = {
            row.entity_id: row for row in reference_df.itertuples(index=False)
        }
    if exact_token_entity_index is None:
        exact_token_entity_index = build_exact_token_entity_index(registry_tokens)

    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))

    scored = []
    candidate_ids = _exact_token_candidate_ids(
        input_tokens, doc_freq, exact_token_entity_index
    )
    for entity_id in candidate_ids:
        ref_tokens = registry_tokens[entity_id]
        _, is_exact = _distinctive_overlap(input_tokens, ref_tokens, doc_freq)
        if not is_exact:
            continue

        row = reference_by_id[entity_id]
        ref_parsed = parse_address(row.address_line1)
        ref_numbers = _house_numbers(ref_parsed.get("AddressNumber"))
        hn_relation = _house_number_relation(entered_numbers, ref_numbers)
        street_relation = _base_street_relation(entered_parsed, ref_parsed)
        direction_relation = _direction_relation(entered_parsed, ref_parsed)
        addr_score = fuzz.token_set_ratio(_street_line(entered_parsed), _street_line(ref_parsed))

        scored.append((row, hn_relation, street_relation, direction_relation, addr_score, ref_parsed))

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
    for row, hn_relation, street_relation, direction_relation, addr_score, ref_parsed in scored[:limit]:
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
