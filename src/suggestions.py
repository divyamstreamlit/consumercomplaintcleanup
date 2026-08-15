"""Deterministic, display-only reviewer suggestions for REVIEW-confidence rows.

For a complaint the resolver could not confidently place, this module scans
the registry for a plausible brand family (exact distinctive-token overlap
only — see _distinctive_overlap) and ranks the branches in that family by how
well their address lines up with the entered one. The result is read-only
data for a human reviewer; nothing here calls a resolver function, mutates
resolver state, or is consulted by one. See src/pipeline.py's insertion point
for where that boundary is enforced.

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
    _distinctive_overlap,
    _house_numbers,
    _significant_tokens,
    _street_line,
    build_registry_token_index,
)

_HOUSE_NUMBER_RANK = {"match": 0, "unavailable": 1, "mismatch": 2}
_BASE_STREET_RANK = {"name_type": 0, "name": 1, "none": 2}
_DIRECTION_RANK = {"agree": 0, "unknown": 1, "conflict": 2}


@dataclass(frozen=True)
class BranchSuggestion:
    entity_id: str
    name: str
    address: str
    reason: str
    rank_evidence: str


def _house_number_relation(entered_numbers: list, ref_numbers: list) -> str:
    if not entered_numbers or not ref_numbers:
        return "unavailable"
    if any(min(ref_numbers) <= n <= max(ref_numbers) for n in entered_numbers):
        return "match"
    return "mismatch"


def _base_street_relation(entered_parsed: dict, ref_parsed: dict) -> str:
    if "StreetName" not in entered_parsed or "StreetName" not in ref_parsed:
        return "none"
    entered_street = canonicalize_street_name(entered_parsed.get("StreetName", "")).upper()
    ref_street = canonicalize_street_name(ref_parsed.get("StreetName", "")).upper()
    if entered_street != ref_street:
        return "none"
    entered_type = abbreviate_street_type(entered_parsed.get("StreetNamePostType", "")).upper()
    ref_type = abbreviate_street_type(ref_parsed.get("StreetNamePostType", "")).upper()
    if entered_type and ref_type and entered_type == ref_type:
        return "name_type"
    return "name"


def _direction_relation(entered_parsed: dict, ref_parsed: dict) -> str:
    # Deliberately not _directional_conflict: that helper collapses a
    # missing-direction side to "no conflict" for resolver-veto purposes.
    # A reviewer must never read that as agreement, so this is a genuine
    # tri-state instead of the resolver's binary one.
    entered_dir = entered_parsed.get("StreetNamePostDirectional")
    ref_dir = ref_parsed.get("StreetNamePostDirectional")
    if not entered_dir or not ref_dir:
        return "unknown"
    if abbreviate_directional(entered_dir) == abbreviate_directional(ref_dir):
        return "agree"
    return "conflict"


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
) -> list[BranchSuggestion]:
    """Up to `limit` deterministic, address-ranked branch suggestions.

    `lookup_name` must already be alias-expanded by the caller (see
    src/pipeline.py's two call sites) — this module does not import or call
    src.aliases itself, so the same expanded name reaches both the row-level
    and clustered paths.

    `registry_tokens` (build_registry_token_index(), keyed by entity_id) lets
    a caller that already built it for disambiguate_by_address hand it down
    here instead of it being rebuilt: this loop used to call
    _significant_tokens(row.registered_name) fresh for every one of the
    registry's rows on every call -- 124.9 ms of it, same defect shape (and
    same fix) as disambiguate_by_address's Step 1 scan. Falls back to
    building it here if not supplied, so this stays a drop-in for any
    existing caller.
    """
    entered_parsed = parse_address(entered_address)
    if "StreetName" not in entered_parsed:
        return []

    input_tokens = _significant_tokens(lookup_name)
    if not input_tokens:
        return []

    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)

    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))

    scored = []
    for row in reference_df.itertuples(index=False):
        ref_tokens = registry_tokens[row.entity_id]
        _, is_exact = _distinctive_overlap(input_tokens, ref_tokens, doc_freq)
        if not is_exact:
            continue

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
