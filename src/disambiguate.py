"""Address-assisted disambiguation for ambiguous/no-match name results.

When name-only fuzzy matching can't confidently resolve a business (a
colloquial reference like "the CVS on 14th", or a tie across multiple
locations of the same chain), the entered address often narrows it to one
specific reference row even without asking an LLM. This module re-scores
candidates using a looser token-based name match (tolerant of extra words
like "the"/"on") combined with a street-level address comparison.
"""

import re
from dataclasses import dataclass
from typing import NamedTuple, Optional

from rapidfuzz import fuzz

from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    canonicalize_street_name,
    is_single_edit_short_street,
    is_single_transposition,
    ocr_repair_ordinal_street,
    parse_address,
    standardize_address,
    street_name_with_prefix,
    street_prefixes_conflict,
)
from src.clean_names import (
    _strip_numeric_tokens,
    is_distinctive_phrase,
    is_generic_token,
    is_sole_brand_phrase,
    normalize_name,
    token_document_frequency,
    token_name_index,
)
from src.config import ADDRESS_MATCH_THRESHOLD, ADDRESS_TIE_GAP

# Filler words stripped before brand-token overlap, so they don't have to
# match on either side ("the CVS on 14th" vs "CVS Pharmacy"). Includes
# colloquial English determiners and adjectives that appear incidentally in
# complaint text but never indicate a specific brand ("some grocery store",
# "best place ever") — same closed linguistic class as the original set.
_NAME_STOPWORDS = {
    "THE", "ON", "AT", "NEAR", "BY", "IN", "OF", "A", "AN", "FROM",
    "SOME", "ANY", "EVERY", "MOST", "MANY",
    "BEST", "GOOD", "GREAT", "OLD", "NEW", "BIG", "LITTLE",
    "EVER", "OVER", "STORE",
}
_MIN_TOKEN_LEN = 3

# Minimum token count for the exact-name identity escape in
# lacks_distinctive_name_evidence. Two tokens, so a registry row literally
# named "Washington" can never be resolved by a complainant typing
# "Washington" -- see _is_exact_name_identity.
_MIN_IDENTITY_TOKENS = 2

# A house number is independent evidence at an ordinary storefront, but at an
# extreme shared premise it identifies only the building.  Measured over the
# 18,965-row registry (2026-10-27), exactly six range-aware premise groups
# carry at least 50 registrations (50, 51, 64, 75, 80, 306); the next group has
# 49, so one more registration at that premise moves it across.
# tests/test_dense_premise_claim.py re-derives these figures.  This is deliberately a guard against applying the stricter name test
# everywhere, not the mechanism that decides whether two names describe the
# same tenant -- _name_leads_candidate does that below.
_DENSE_PREMISE_MIN_BUSINESSES = 50

# Per-token fuzzy-match cutoff used for brand-candidate filtering, tolerant
# of typos in the brand word itself (e.g. "Wallgreens"/"Starbux"). Kept
# fairly low (rather than requiring near-exact) because a false-positive
# brand candidate here only gets a chance to resolve if its address also
# independently clears the separate, stricter address-overlap threshold —
# this step is deliberately permissive since it's just filtering candidates,
# not making the final call.
_TOKEN_TYPO_THRESHOLD = 74

# A standalone "or" in the address text ("Wisconsin Ave or 14th St") is the
# complainant explicitly saying they aren't sure which of two locations they
# mean — that's a stronger uncertainty signal than any score threshold, so
# we refuse to guess rather than silently picking one side of it.
_DISJUNCTIVE_ADDRESS_RE = re.compile(r"\bor\b", re.IGNORECASE)

# Shared with src.suggestions: the reviewer sees these categorical address
# dimensions in rank_evidence, in this order. Automatic resolution deliberately
# stops before the suggestion ranker's final two keys (raw addr_score and
# entity_id): ADDRESS_TIE_GAP would be meaningless if a one-point score edge
# broke the tie, and an entity id is deterministic ordering, not evidence.
_HOUSE_NUMBER_RANK = {"match": 0, "unavailable": 1, "mismatch": 2}
_BASE_STREET_RANK = {"name_type": 0, "name": 1, "none": 2}
_DIRECTION_RANK = {"agree": 0, "unknown": 1, "conflict": 2}


@dataclass
class DisambiguationResult:
    entity_id: str
    suggested_name: str
    suggested_address: str
    confidence: str  # "HIGH" (address confirms exact street number) or "MEDIUM"
    resolution_note: str = ""


_TRAILING_POSSESSIVE_RE = re.compile(r"['’]S$")


def _strip_trailing_possessive(token: str) -> str:
    # "SHAW'S" -> "SHAW", "GRUBB'S" -> "GRUBB": normalize_name deliberately
    # keeps apostrophes intact (see its docstring), so a possessive survives
    # as a literal trailing "'S" on the token. Stripping only that exact
    # suffix here (not in normalize_name, and not a blanket trailing-"S"
    # strip that would also eat plurals like "TAVERNS") lets "Shaw Tavern"
    # match registry rows filed as "Shaw's Tavern" during disambiguation,
    # without touching the shared WRatio fuzzy-matching pipeline. An earlier
    # attempt to strip possessives in normalize_name globally made "JOE'S"
    # collapse to "JOE", which then fuzzy-matched "JOSE" (ratio 85.7) and
    # contaminated Trader Joe's matching — this stays scoped to disambiguation.
    return _TRAILING_POSSESSIVE_RE.sub("", token)


def _possessive_canonical_index(name_index: dict) -> dict:
    """Derive a possessive-folded view of a token->names index.

    Merges each possessive token into its bare base ("SHAW'S" -> "SHAW"), so a
    phrase-rescue lookup on a bare "Shaw Tavern" can reach registry names filed
    as "Shaw's Tavern". normalize_name keeps the apostrophe intact, so the
    literal token "SHAW" never appears in the shared token_name_index for a
    "Shaw's ..." business, and the phrase rescue (is_distinctive_phrase) would
    otherwise treat "SHAW" as absent from the registry and bail out.

    This is a cheap transform of an already-built index — no registry rescan,
    the same _strip_trailing_possessive rule used for exact-overlap above — and
    is scoped to the phrase-rescue path only. The shared token_name_index and
    token_document_frequency keep their exact meaning for is_generic_token and
    every other caller (folding possessives into doc_freq would, measured on the
    real registry, wrongly tip distinctive surnames like DAVID/LEE/MARY/ROSE
    over the generic-token floor).
    """
    merged: dict = {}
    for token, names in name_index.items():
        key = _strip_trailing_possessive(token)
        bucket = merged.get(key)
        if bucket is None:
            merged[key] = set(names)
        else:
            bucket |= names
    return {key: frozenset(names) for key, names in merged.items()}


def build_phrase_index(name_index: dict) -> dict:
    """Public entry point for _possessive_canonical_index, so a caller outside
    this module (src/pipeline.py) can build it once per run and hand it down.

    disambiguate_by_address rebuilt this on every call even though it's a
    cheap transform of the already-hoisted name_index (no registry rescan) --
    measured at 15.2 ms/call, 701 calls, ~10.7s of a 116.9s run. Small next to
    build_registry_token_index's cost but the same defect shape, and hoisting
    it costs nothing extra once the fallback plumbing is in place.
    """
    return _possessive_canonical_index(name_index)


def _all_tokens_generic(tokens: set, doc_freq: dict) -> bool:
    return bool(tokens) and all(is_generic_token(t, doc_freq) for t in tokens)


def _significant_tokens(name: str) -> set:
    # Digit tokens (e.g. "7" in a normalized "7-Eleven") are exempt from the
    # length floor — they're short but highly distinctive, unlike short
    # filler words such as "on"/"in".
    return {
        token
        for token in normalize_name(name).split()
        if token not in _NAME_STOPWORDS and (len(token) >= _MIN_TOKEN_LEN or token.isdigit())
    }


def build_registry_token_index(reference_df) -> dict:
    """Build the registry's significant-token index consumed by disambiguate_by_address.

    Maps entity_id -> _significant_tokens(registered_name), keyed by entity_id
    (not registered_name) because 845 registry rows share a registered_name
    with another row under a different entity_id -- see clean_names.py's
    NameChoices for the same keying reasoning.

    Both this index and _significant_tokens are pure functions of
    reference_df, which never changes during a run. disambiguate_by_address's
    Step 1 candidate scan called _significant_tokens(row.registered_name)
    fresh for every one of the registry's 18,048 rows on every one of its 701
    calls -- 124.9 ms of its ~172.5 ms/call, the dominant cost. Building this
    once and passing it in is the fix, same shape as clean_names.build_name_choices.
    """
    return {
        row.entity_id: _significant_tokens(row.registered_name)
        for row in reference_df.itertuples(index=False)
    }


def build_exact_token_entity_index(registry_tokens: dict) -> dict[str, tuple[str, ...]]:
    """Invert the registry token index for exact-brand candidate retrieval.

    Keys use the same narrow possessive fold as ``_distinctive_overlap`` so
    ``SHAW`` can retrieve a registry ``SHAW'S`` without broad apostrophe or
    plural normalization. Values retain registry order and are immutable;
    callers still re-run ``_distinctive_overlap`` before admitting a row, so
    this index is a retrieval accelerator rather than a new matching rule.
    """
    inverted: dict[str, list[str]] = {}
    for entity_id, tokens in registry_tokens.items():
        for token in tokens:
            key = _strip_trailing_possessive(token)
            inverted.setdefault(key, []).append(entity_id)
    return {token: tuple(entity_ids) for token, entity_ids in inverted.items()}


def _exact_token_candidate_ids(
    input_tokens: set,
    doc_freq: dict,
    exact_token_entity_index: dict[str, tuple[str, ...]],
) -> set[str]:
    """Retrieve every row that could pass exact distinctive-token admission.

    Generic-only input tokens are skipped before lookup. Check both the
    literal token and its possessive-folded form because ``_distinctive_overlap``
    treats either as potential evidence; the definitive admission check still
    happens at the caller.
    """
    candidate_ids: set[str] = set()
    for token in input_tokens:
        folded = _strip_trailing_possessive(token)
        if is_generic_token(token, doc_freq) and is_generic_token(folded, doc_freq):
            continue
        candidate_ids.update(exact_token_entity_index.get(folded, ()))
    return candidate_ids


class OverlapTokens(NamedTuple):
    """A token set plus the two sets _distinctive_overlap derives from it.

    `stripped` is the possessive-folded form (_strip_trailing_possessive) used
    for exact-overlap matching; `distinctive` is the non-generic subset used
    for the fuzzy-typo fallback. Both are pure functions of `tokens` (and, for
    `distinctive`, of doc_freq), so on the REGISTRY side they are invariant for
    a whole run -- see build_overlap_index. On the INPUT side they are
    invariant for one disambiguate_by_address call.
    """

    tokens: set
    stripped: set
    distinctive: set


def precompute_overlap(tokens: set, doc_freq: dict) -> OverlapTokens:
    """Derive the two sets _distinctive_overlap would otherwise rebuild inline."""
    return OverlapTokens(
        tokens=tokens,
        stripped={_strip_trailing_possessive(t) for t in tokens},
        distinctive={t for t in tokens if not is_generic_token(t, doc_freq)},
    )


def build_overlap_index(reference_df, doc_freq: dict, registry_tokens: Optional[dict] = None) -> dict:
    """Build the registry's precomputed overlap sets: entity_id -> OverlapTokens.

    disambiguate_by_address's Step 1 scan rebuilt these for every one of the
    registry's 18,048 rows on every one of its 701 calls -- 11.3M times per run
    for 18,048 distinct values. Same defect shape as build_registry_token_index
    (scoreboard row 10) and build_name_choices (row 9), one level deeper.
    Measured at 12.1s of the Step 1 scan's 68.8s; this index costs 0.10s.

    CONTRACT: iteration order is inherited from `registry_tokens` and is
    load-bearing -- brand_candidates inherits it, and Python's stable sort in
    disambiguate_by_address then lets it decide ties among the 845 duplicate
    registered_name rows. Do not reorder.
    """
    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)
    return {
        entity_id: precompute_overlap(tokens, doc_freq)
        for entity_id, tokens in registry_tokens.items()
    }


def _has_unaccounted_known_distinctive_token(
    entered_name: str, candidate_name: str, doc_freq: dict
) -> bool:
    """True if the winning candidate leaves a known, distinctive entered token unexplained.

    A fuzzy-only winner (see disambiguate_by_address's HIGH-confidence guard)
    can be admitted purely because ONE entered token happens to typo-match
    ONE candidate token (e.g. "VAKER" ~ "MAKER"), while a second, unrelated
    entered token ("TATTE") that the registry actually knows about is never
    accounted for at all. That's not typo tolerance, it's a different brand.

    Only entered tokens with `doc_freq.get(t, 0) >= 1` are considered —
    `doc_freq == 0` means the token is absent from the registry's vocabulary
    entirely, which is exactly what a misspelling of the brand word itself
    looks like (the registry doesn't know "VAKER", but it knows "MAKER"). If
    every registry-known, non-generic entered token can be fuzzy-matched by
    some non-generic candidate token, the candidate accounts for the name and
    this returns False.
    """
    entered_tokens = _significant_tokens(entered_name)
    candidate_tokens = _significant_tokens(candidate_name)
    distinctive_entered = {t for t in entered_tokens if not is_generic_token(t, doc_freq)}
    distinctive_candidate = {t for t in candidate_tokens if not is_generic_token(t, doc_freq)}
    for token in distinctive_entered:
        if doc_freq.get(token, 0) < 1:
            continue
        if any(
            fuzz.ratio(token, cand) >= _TOKEN_TYPO_THRESHOLD for cand in distinctive_candidate
        ):
            continue
        return True
    return False


def _explained_by(token: str, others: set) -> bool:
    """True if some token in `others` accounts for `token`.

    Accounts for means the same word after apostrophe folding, a prefix
    abbreviation (DEPT for DEPARTMENT), or a fuzzy ratio of 80 or more.
    """
    folded = _apostrophe_folded(token)
    for other in others:
        o = _apostrophe_folded(other)
        if folded == o:
            return True
        if min(len(folded), len(o)) >= 3 and (folded.startswith(o) or o.startswith(folded)):
            return True
        if fuzz.ratio(folded, o) >= 80:
            return True
        short, long_ = sorted((folded, o), key=len)
        if len(short) >= 3 and short[0] == long_[0] and _is_subsequence(short, long_):
            return True
    return False


def _is_subsequence(short: str, long_: str) -> bool:
    """True if `short` is `long_` with letters removed (DEPT within DEPARTMENT)."""
    remaining = iter(long_)
    return all(ch in remaining for ch in short)


def has_lone_word_overlap(entered_name: str, registered_name: str, doc_freq: dict) -> bool:
    """True when one rare shared word is the only link between two longer names.

    "US Department of the Treasury" against "Historical Treasury Association"
    share TREASURY and nothing else; each name carries a distinctive word the
    other lacks. A matched house number then identifies the building, not the
    business, so the caller caps HIGH at MEDIUM. The word must occur in at
    most one registry name: a chain brand (frequency 2 or more) with a
    registry remainder is the ordinary shape of a correct HIGH.
    """
    entered = {t for t in _significant_tokens(entered_name) if not is_generic_token(t, doc_freq)}
    registered = {t for t in _significant_tokens(registered_name) if not is_generic_token(t, doc_freq)}
    folded_registered = {_apostrophe_folded(t) for t in registered}
    shared = {t for t in entered if _apostrophe_folded(t) in folded_registered}
    if len(shared) != 1 or doc_freq.get(next(iter(shared)), 0) > 1:
        return False
    entered_left = {t for t in entered if not _explained_by(t, registered)}
    registered_left = {t for t in registered if not _explained_by(t, entered)}
    return bool(entered_left) and bool(registered_left)


_FACILITY_TOKENS = frozenset({"BLDG", "BUILDING", "BLD", "DEPT", "OFFICE", "SUITE", "STE"})
_ALIAS_MARKERS = (" DBA ", " T/A ", " D/B/A ", " TA ")


def _after_alias_marker(registered_name: str) -> str:
    """The trading name after a dba/t/a marker, else the whole name."""
    upper = f" {registered_name.upper()} "
    for marker in _ALIAS_MARKERS:
        if marker in upper:
            return upper.split(marker, 1)[1].strip()
    return registered_name


def partial_name_evidence(entered_name: str, registered_name: str, doc_freq: dict) -> tuple[bool, bool]:
    """Return (registry_leftover, typo_only) for a resolved name match.

    registry_leftover: the registry name holds a distinctive word that the
    entered name does not explain (digits, facility words and anything before
    a dba marker are ignored; prefixes, apostrophe variants and ratio >= 80
    count as explained). typo_only: the only link between the names is a fuzzy
    token pair, with no shared word.
    """
    entered_tokens = _significant_tokens(entered_name)
    registered_tokens = _significant_tokens(_after_alias_marker(registered_name))
    distinctive_registered = {
        t for t in registered_tokens
        if not is_generic_token(t, doc_freq)
        and t not in _FACILITY_TOKENS
        and not any(ch.isdigit() for ch in t)
    }
    distinctive_entered = {t for t in entered_tokens if not is_generic_token(t, doc_freq)}
    leftover = any(not _explained_by(t, entered_tokens) for t in distinctive_registered)
    shared = {t for t in distinctive_entered
              if _apostrophe_folded(t) in {_apostrophe_folded(r) for r in distinctive_registered}}
    return leftover, not shared


def _drop_street_echo_candidates(
    candidates: list, input_tokens: set, entered_parsed: dict, doc_freq: dict, registry_tokens: dict
) -> list:
    """Drop candidates whose only name evidence is the street the complainant typed.

    "Safeway Corcoran" at "Corcoran St NW & 17th" names CORCORAN twice, once as
    the street. A housing licence called "1339 Corcoran" on Corcoran St NW then
    shares a distinctive word and a street with Safeway #923, and the address
    tie leaves the row unresolved. A candidate is dropped only when the entered
    name has a non-street word and some other candidate shares one, so "Corcoran
    Cafe" on Corcoran St still finds the businesses named after the street.
    """
    street_tokens = _significant_tokens(str(entered_parsed.get("StreetName", "")))
    echo = input_tokens & street_tokens
    rest = input_tokens - echo
    if not echo or not rest or len(candidates) < 2:
        return candidates
    kept = [
        candidate for candidate in candidates
        if _distinctive_overlap(rest, registry_tokens[candidate[0].entity_id], doc_freq)[0]
    ]
    return kept or candidates


def _distinctive_overlap(
    input_tokens: set,
    ref_tokens: set,
    doc_freq: dict,
    name_index: Optional[dict] = None,
    use_phrase_rescue: bool = False,
    phrase_index: Optional[dict] = None,
    *,
    input_pre: Optional[OverlapTokens] = None,
    ref_pre: Optional[OverlapTokens] = None,
) -> tuple[bool, bool]:
    """Classify token overlap between an entered name and a candidate's name.

    Returns (has_distinctive_overlap, is_exact). A shared token only counts
    as real brand evidence if it isn't generic (see is_generic_token) —
    "the CVS on 14th" vs "CVS Pharmacy" sharing "CVS" is real evidence;
    "Clyde's Georgetown" vs "Georgetown Piano Bar" sharing only "GEORGETOWN"
    is not, since any business in the neighborhood could mention it. Exact
    matches are distinguished from typo-tolerant fuzzy ones because a fuzzy
    match on a word that merely happens to be non-generic is weaker
    evidence — it shouldn't be enough, on its own, to license HIGH
    confidence later (see disambiguate_by_address).

    `use_phrase_rescue` gates the multi-word-brand rescue below. It is off by
    default and enabled only where address evidence is also evaluated: the
    resolver's address-confirmed disambiguation and the display-only reviewer
    suggestion ranker. See is_distinctive_phrase's caller note for why.

    `input_pre` / `ref_pre` (precompute_overlap / build_overlap_index) supply the
    possessive-stripped and non-generic token sets this function otherwise derives
    inline. Pass them when scanning many registry rows against one entered name --
    disambiguate_by_address's Step 1 does, which is 11.3M calls per run. Omitted,
    they are derived here exactly as before, so all other callers are unaffected.

    CONTRACT: a supplied input_pre/ref_pre MUST have .tokens equal to the
    input_tokens/ref_tokens passed alongside it. Neither is revalidated.
    """
    exact_shared = input_tokens & ref_tokens
    # "SHAW" vs "SHAW'S", "GRUBB" vs "GRUBB'S": normalize_name keeps
    # apostrophes intact, so a bare name and its possessive registry form
    # never share that token literally. Add possessive-stripped overlap
    # alongside the literal one (not a replacement — "GRUBB PHARMACY" vs
    # "GRUBB'S CARE PHARMACY" already shares literal "PHARMACY", which is
    # generic and would otherwise mask the real "GRUBB"/"GRUBB'S" evidence).
    # This is scoped to the exact-overlap check only: distinctive_input/
    # distinctive_ref below (the fuzzy-typo fallback) deliberately keep the
    # original, unstripped tokens — stripping "JOE'S" to "JOE" before that
    # fuzzy step let it typo-match "JOSE" (ratio 85.7), a real regression
    # caught while adding this. See clean_names.normalize_name's docstring
    # for the earlier, broader version of this same mistake.
    stripped_input = (input_pre.stripped if input_pre is not None
                      else {_strip_trailing_possessive(t) for t in input_tokens})
    stripped_ref = (ref_pre.stripped if ref_pre is not None
                    else {_strip_trailing_possessive(t) for t in ref_tokens})
    exact_shared = exact_shared | (stripped_input & stripped_ref)
    if any(not is_generic_token(t, doc_freq) for t in exact_shared):
        return True, True

    # A real brand can be built entirely from individually-common words
    # ("Compass Coffee" — COMPASS and COFFEE each clear the generic floor on
    # their own), which the per-token check above wrongly blocks. But rarity
    # of co-occurrence alone can't tell a rare *brand* apart from a rare
    # generic *category* ("Smoke Shop", "Capitol Hill Cleaners") — that's a
    # semantic distinction. So this rescue is used ONLY where address evidence
    # is evaluated too: disambiguate_by_address requires it to confirm a
    # resolution, while suggest_for_row uses it only to rank display-only
    # branches that a reviewer must explicitly confirm. The name-only safety
    # net (lacks_distinctive_name_evidence) keeps this off, so a bare generic
    # phrase never earns automatic brand credit with no address to back it.
    if use_phrase_rescue:
        # When a possessive-canonical index is supplied, look the phrase tokens
        # up in their possessive-stripped form too, so a bare "Shaw Tavern"
        # ({SHAW, TAVERN}, both individually generic) reaches the same
        # rarity-based rescue as its registry form "Shaw's Tavern" — the
        # combination co-occurs in only one distinct registry name, which is
        # exactly the distinctive-phrase signal. Stripping here is safe: this
        # branch is set-based, not the fuzz.ratio path below where "JOE'S" ->
        # "JOE" collided with "JOSE". Without a canonical index, fall back to
        # the literal exact_shared / name_index behavior (unchanged).
        if phrase_index is not None:
            phrase_tokens = {_strip_trailing_possessive(t) for t in exact_shared}
            phrase_lookup = phrase_index
        else:
            phrase_tokens = exact_shared
            phrase_lookup = name_index
        if is_sole_brand_phrase(phrase_tokens, phrase_lookup, doc_freq):
            return True, True

    distinctive_input = (input_pre.distinctive if input_pre is not None
                         else {t for t in input_tokens if not is_generic_token(t, doc_freq)})
    distinctive_ref = (ref_pre.distinctive if ref_pre is not None
                       else {t for t in ref_tokens if not is_generic_token(t, doc_freq)})
    # A typo is a spelling the registry has never seen. An entered token that
    # is already a registry word (INTELLIGENCE, DEMOCRATIC) is a different
    # word, not a misspelling of its fuzzy neighbour. Apostrophe variants
    # (SCHMIDT'S, SCHMIDTS) are the same word typed two ways.
    unknown_input = {t for t in distinctive_input if doc_freq.get(t, 0) == 0}
    folded_ref = {_apostrophe_folded(t) for t in distinctive_ref}
    if any(_apostrophe_folded(a) in folded_ref for a in distinctive_input):
        return True, False
    if any(
        fuzz.ratio(a, b) >= _TOKEN_TYPO_THRESHOLD
        for a in unknown_input
        for b in distinctive_ref
    ):
        return True, False

    return False, False


def _apostrophe_folded(token: str) -> str:
    """Fold a token for exact comparison across apostrophe styles.

    "GRUBB'S" and "GRUBBS" are the same word typed two ways, and normalize_name
    deliberately keeps apostrophes (see its docstring). Removing the apostrophe
    while keeping the S is narrower than _strip_trailing_possessive and is safe
    for the exact, set-free comparison below: the "JOE'S" -> "JOE" collapse that
    once fuzzy-matched "JOSE" needed both the dropped S and a ratio test, and
    neither happens here ("JOES" != "JOSE").
    """
    return token.replace("'", "").replace("’", "")


def _name_leads_candidate(entered_name: str, candidate_name: str) -> bool:
    """True if the entered name is exactly the leading words of the candidate's name.

    Separates what a complainant typed plus corporate boilerplate from a
    genuinely different business. "Grubb's Pharmacy" leads "Grubb's Pharmacy of
    DC, Inc." but not "Grubb's Care Pharmacy", where a word is wedged inside the
    phrase — and both are registered at 326 East Capitol St NE, so no address
    evidence can tell them apart.

    Anchoring at the start is what makes this trustworthy, and an interior run is
    not enough: "Busboys and Poets" runs uninterrupted through the middle of
    "Teaching for Change's Busboys and Poets Bookstore", which is a different
    organization's bookstore *inside* the restaurant, registered at the same
    address as the restaurant itself. A business's registered name leads with its
    own identity; anything prepended belongs to somebody else.

    Deliberately strict — stopwords are dropped from both sides, but the lead
    must otherwise match exactly and in order. Anything less clean returns False,
    which leaves the caller's existing "still ambiguous" answer standing.
    """
    entered = [
        _apostrophe_folded(t)
        for t in normalize_name(entered_name).split()
        if t not in _NAME_STOPWORDS
    ]
    candidate = [
        _apostrophe_folded(t)
        for t in normalize_name(candidate_name).split()
        if t not in _NAME_STOPWORDS
    ]
    if not entered or len(entered) > len(candidate):
        return False
    return candidate[: len(entered)] == entered


def _street_line(parsed: dict) -> str:
    """Extract just the street-number/name/type/directional portion for comparison.

    Uses whatever structured fields usaddress extracted even if it couldn't
    confirm a full address (e.g. a missing street number still leaves a
    usable StreetName/PostType/Directional) — only falls back to the raw
    text when usaddress found no street name at all, so trailing filler
    words ("by Woodley Park", "near the metro") don't pollute the comparison.
    """
    if "StreetName" not in parsed:
        return normalize_name(parsed.get("UNPARSED", ""))
    # Both halves of this line are now written the way property_address_key
    # writes them, because the two lanes comparing the same address differently
    # is itself the defect. The street name keeps a directional prefix that
    # belongs to it (East Capitol and North Capitol both read "CAPITOL" before,
    # so two different streets at one house number scored a perfect 100 against
    # each other), and the quadrant is abbreviated, so "1351 H Street Northeast"
    # and the registry's "1351 H ST NE" stop scoring 86 and score 100.
    parts = [
        parsed.get("AddressNumber", ""),
        street_name_with_prefix(parsed),
        abbreviate_street_type(parsed.get("StreetNamePostType", "")),
        abbreviate_directional(parsed.get("StreetNamePostDirectional", "")),
    ]
    return normalize_name(" ".join(p for p in parts if p))


def _house_number_relation(entered_numbers: list, ref_numbers: list) -> str:
    """Reviewer-facing house-number relation, also used for resolver ties."""
    if not entered_numbers or not ref_numbers:
        return "unavailable"
    if any(min(ref_numbers) <= n <= max(ref_numbers) for n in entered_numbers):
        return "match"
    return "mismatch"


def _base_street_relation(entered_parsed: dict, ref_parsed: dict) -> str:
    """Reviewer-facing street relation, also used for resolver ties."""
    if "StreetName" not in entered_parsed or "StreetName" not in ref_parsed:
        return "none"
    entered_street = street_name_with_prefix(entered_parsed).upper()
    ref_street = street_name_with_prefix(ref_parsed).upper()
    if entered_street != ref_street:
        return "none"
    entered_type = abbreviate_street_type(
        entered_parsed.get("StreetNamePostType", "")
    ).upper()
    ref_type = abbreviate_street_type(ref_parsed.get("StreetNamePostType", "")).upper()
    if entered_type and ref_type and entered_type == ref_type:
        return "name_type"
    return "name"


def _direction_relation(entered_parsed: dict, ref_parsed: dict) -> str:
    """Reviewer-facing directional relation, also used for resolver ties."""
    entered_dir = entered_parsed.get("StreetNamePostDirectional")
    ref_dir = ref_parsed.get("StreetNamePostDirectional")
    if not entered_dir or not ref_dir:
        return "unknown"
    if abbreviate_directional(entered_dir) == abbreviate_directional(ref_dir):
        return "agree"
    return "conflict"


def _reviewer_categorical_address_rank(
    entered_parsed: dict, ref_parsed: dict
) -> tuple[int, int, int]:
    """Categorical part of reviewer address rank, safe for automatic ties.

    Raw address score and entity id intentionally do not appear; see the rank
    constants above. Lower tuples are stronger evidence.
    """
    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))
    ref_numbers = _house_numbers(ref_parsed.get("AddressNumber"))
    return (
        _HOUSE_NUMBER_RANK[_house_number_relation(entered_numbers, ref_numbers)],
        _BASE_STREET_RANK[_base_street_relation(entered_parsed, ref_parsed)],
        _DIRECTION_RANK[_direction_relation(entered_parsed, ref_parsed)],
    )


def find_stronger_assignment_challenger(
    entered_name: str,
    entered_address: str,
    selected_entity_id: str,
    *,
    doc_freq: dict,
    registry_tokens: dict,
    exact_token_entity_index: dict[str, tuple[str, ...]],
    reference_by_id: dict,
    overlap_index: Optional[dict] = None,
) -> Optional[str]:
    """Return a better-supported competitor that makes an assignment unsafe.

    This is a demotion gate, not an alternate resolver. Both halves must be
    established independently:

    * evidence against the selected entity: its name support is typo-only,
      its house number mismatches, and its base street does not match; and
    * evidence for a competitor: exact distinctive-name overlap plus a matching
      house number and base street (direction may still conflict, which is why
      the caller must REVIEW rather than redirect).

    Candidate discovery uses the once-per-run inverted token index and then
    re-runs the existing exact-overlap predicate. No registry scan and no new
    blended score are involved. When several competitors qualify, the existing
    categorical reviewer rank and entity id make the diagnostic choice stable;
    the chosen id is provenance only and is never assigned automatically.
    """
    input_tokens = _significant_tokens(entered_name)
    selected_tokens = registry_tokens.get(selected_entity_id)
    selected_row = reference_by_id.get(selected_entity_id)
    if not input_tokens or selected_tokens is None or selected_row is None:
        return None

    input_pre = precompute_overlap(input_tokens, doc_freq)
    selected_pre = overlap_index.get(selected_entity_id) if overlap_index else None
    _, selected_is_exact = _distinctive_overlap(
        input_tokens,
        selected_tokens,
        doc_freq,
        input_pre=input_pre,
        ref_pre=selected_pre,
    )
    if selected_is_exact:
        return None

    entered_parsed = parse_address(entered_address)
    selected_parsed = parse_address(selected_row.address_line1)
    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))
    selected_numbers = _house_numbers(selected_parsed.get("AddressNumber"))
    if _house_number_relation(entered_numbers, selected_numbers) != "mismatch":
        return None
    if _base_street_relation(entered_parsed, selected_parsed) != "none":
        return None

    qualifying: list[tuple[tuple[int, int, int], str]] = []
    for entity_id in _exact_token_candidate_ids(
        input_tokens, doc_freq, exact_token_entity_index
    ):
        if entity_id == selected_entity_id:
            continue
        ref_tokens = registry_tokens.get(entity_id)
        row = reference_by_id.get(entity_id)
        if ref_tokens is None or row is None:
            continue
        ref_pre = overlap_index.get(entity_id) if overlap_index else None
        _, is_exact = _distinctive_overlap(
            input_tokens,
            ref_tokens,
            doc_freq,
            input_pre=input_pre,
            ref_pre=ref_pre,
        )
        if not is_exact:
            continue

        ref_parsed = parse_address(row.address_line1)
        ref_numbers = _house_numbers(ref_parsed.get("AddressNumber"))
        if _house_number_relation(entered_numbers, ref_numbers) != "match":
            continue
        if _base_street_relation(entered_parsed, ref_parsed) not in ("name", "name_type"):
            continue
        qualifying.append(
            (_reviewer_categorical_address_rank(entered_parsed, ref_parsed), entity_id)
        )

    if not qualifying:
        return None
    return min(qualifying)[1]


def _directional_conflict(entered_parsed: dict, ref_parsed: dict) -> bool:
    """True if both addresses specify a quadrant and they disagree.

    DC reuses street numbers across quadrants (NW/NE/SE/SW) for unrelated
    locations, so a quadrant mismatch is a strong signal this candidate is
    the wrong location — not just a minor formatting difference to shrug off.

    Deliberately does NOT flag the case where only one side has a quadrant.
    Used inside disambiguate_by_address's own candidate filtering, where a
    registry row missing its quadrant (a real ~3% gap in DC's public data)
    can still be the only real candidate on that street — excluding it there
    would throw away the correct answer, not catch a wrong one. See
    conflicts_with_entered_address for the stricter, one-sided check applied
    as a safety net on an already-resolved match.
    """
    entered_dir = entered_parsed.get("StreetNamePostDirectional")
    ref_dir = ref_parsed.get("StreetNamePostDirectional")
    if not entered_dir or not ref_dir:
        return False
    return abbreviate_directional(entered_dir) != abbreviate_directional(ref_dir)


def conflicts_with_entered_address(address: str, reference_row, reference_df=None) -> bool:
    """True if `address`'s quadrant contradicts or can't be confirmed by reference_row's.

    Used as a safety check on *any* resolved match (not just ones this
    module produced) — see _directional_conflict for the outright-mismatch
    case, which can't be waved off as a formatting detail in DC.

    When the complainant specified a quadrant but this registry row has none
    on file, the outcome depends on whether a same-brand competitor exists
    in the entered quadrant:
    - If `reference_df` is provided and a competing row with the same
      registered_name exists in the entered quadrant → conflict (the missing
      quadrant could be hiding the wrong pick). Real case: "Trader Joe's"
      at 701 Monroe St NW resolved to the quadrant-less Monroe St row while
      a genuine NW Trader Joe's exists elsewhere.
    - If no competitor exists in the entered quadrant → no conflict (the
      missing quadrant is a registry data gap, not a signal of ambiguity).
      Real case: Compass Coffee at "555 13TH ST" (no quadrant on file),
      entered as 555 13th St NW — no other Compass Coffee is in NW, so the
      match is safe.
    - Without `reference_df`, defaults to conflict (conservative).
    """
    entered_parsed = parse_address(address)
    ref_parsed = parse_address(reference_row.address_line1)
    entered_dir = entered_parsed.get("StreetNamePostDirectional")
    ref_dir = ref_parsed.get("StreetNamePostDirectional")
    if entered_dir and not ref_dir:
        if reference_df is not None:
            target_dir = abbreviate_directional(entered_dir)
            brand = _strip_numeric_tokens(normalize_name(reference_row.registered_name))
            for other in reference_df.itertuples(index=False):
                if other.entity_id == reference_row.entity_id:
                    continue
                if _strip_numeric_tokens(normalize_name(other.registered_name)) != brand:
                    continue
                other_parsed = parse_address(other.address_line1)
                other_dir = other_parsed.get("StreetNamePostDirectional")
                if other_dir and abbreviate_directional(other_dir) == target_dir:
                    return True
            return False
        return True
    return _directional_conflict(entered_parsed, ref_parsed)


def _house_numbers(field: Optional[str]) -> list:
    """Extract integer house numbers from an AddressNumber field.

    A registry address line can carry a range ("504 506 10TH ST NW" for a
    double lot or a building that spans two street numbers), so this returns
    every number found; callers treat [min, max] as an inclusive range.
    """
    return [int(n) for n in re.findall(r"\d+", field or "")]


def build_address_index(reference_df) -> dict:
    """Index reference rows by (canonical street name, street type) for reverse lookup.

    Computed once per run (like token_document_frequency / token_name_index)
    so the O(registry) address parse isn't repeated for every complaint that
    reaches the reverse-address fallback. Each value is a list of
    (low_number, high_number, directional, row) tuples. Rows whose address
    line has no usable house number or street name are skipped — they can't
    anchor a co-location lookup.
    """
    index: dict = {}
    for row in reference_df.itertuples(index=False):
        parsed = parse_address(row.address_line1)
        if "AddressNumber" not in parsed or "StreetName" not in parsed:
            continue
        numbers = _house_numbers(parsed.get("AddressNumber"))
        if not numbers:
            continue
        # The prefix is part of the key, so a lookup for East Capitol cannot
        # land on North Capitol. find_colocated_businesses builds its lookup key
        # the same way; the two must move together or every co-location miss.
        street = street_name_with_prefix(parsed).upper()
        street_type = abbreviate_street_type(parsed.get("StreetNamePostType", "")).upper()
        directional = abbreviate_directional(parsed.get("StreetNamePostDirectional", "")).upper()
        index.setdefault((street, street_type), []).append(
            (min(numbers), max(numbers), directional, row)
        )
    return index


def build_street_suffix_index(reference_df) -> dict:
    """Index which street suffixes exist for each base street name in the registry.

    Returns a dict mapping canonical street basename (upper) to the set of
    abbreviated suffixes on file for that street — e.g. {"PENNSYLVANIA": {"AVE", "ST"}}.
    Used by suffix_conflict_shared_basename to decide whether a mismatched
    suffix is a typo (only one variant exists) or a genuine ambiguity (both
    the entered and registry suffix variants exist for the same street name).
    """
    index: dict[str, set[str]] = {}
    for row in reference_df.itertuples(index=False):
        parsed = parse_address(row.address_line1)
        if "StreetName" not in parsed:
            continue
        street = street_name_with_prefix(parsed).upper()
        suffix = abbreviate_street_type(parsed.get("StreetNamePostType", "")).upper()
        if not street or not suffix:
            continue
        index.setdefault(street, set()).add(suffix)
    return index


def suffix_conflict_shared_basename(
    entered_address: str, registry_address: str, suffix_index: dict
) -> bool:
    """True if the entered and registry addresses share a street basename but
    differ in suffix, and the registry contains businesses under both suffix
    variants — meaning the suffix difference is a real ambiguity (e.g.
    Pennsylvania Ave vs Pennsylvania St), not a typo.
    """
    entered_parsed = parse_address(entered_address)
    ref_parsed = parse_address(registry_address)
    if "StreetName" not in entered_parsed or "StreetName" not in ref_parsed:
        return False

    entered_street = street_name_with_prefix(entered_parsed).upper()
    ref_street = street_name_with_prefix(ref_parsed).upper()
    if entered_street != ref_street:
        return False

    entered_suffix = abbreviate_street_type(entered_parsed.get("StreetNamePostType", "")).upper()
    ref_suffix = abbreviate_street_type(ref_parsed.get("StreetNamePostType", "")).upper()
    if not entered_suffix or not ref_suffix or entered_suffix == ref_suffix:
        return False

    known_suffixes = suffix_index.get(entered_street, set())
    return entered_suffix in known_suffixes and ref_suffix in known_suffixes


_STREET_NAME_MATCH_THRESHOLD = 85


# Occupancy identifiers are written every way a human can write them. The
# registry alone holds "# 650", "208A", "2-B", "D & E", "LL1" and "350S" across
# 3,330 of its 18,048 rows (measured 2026-08-24 via parse_address). Comparing
# the raw strings would call "# 208A" and "208A" a conflict -- which is exactly
# what Tier A's C015 is (entered "1818 New York Ave NE #208A" against registry
# "1818 NEW YORK AVENUE NE, Suite 208A"), a row labelled HIGH. Stripping to
# alphanumerics can only merge two identifiers, never split them, so it can
# only make suite_conflict fire *less* -- the safe direction for a net whose
# false positive is demoting a correct HIGH.
_OCCUPANCY_STRIP_RE = re.compile(r"[^A-Z0-9]")

# A floor is not a suite. usaddress tags 83 registry rows FLOOR/FL/FLR, and 85
# more carry a floor-shaped identifier ("3rd", "10th", "LL1") under some other
# type. "Suite 400" against a registry that recorded "4th" is one location
# described two ways, not a contradiction, so a floor on either side takes the
# comparison off the table rather than resolving it wrongly.
_FLOOR_TYPE_RE = re.compile(r"^(FL|FLR|FLOOR|LOWER LEVEL|LL)$")
_FLOOR_ID_RE = re.compile(r"^(\d+(ST|ND|RD|TH)|LL\d*|B\d*|PH\d*)$")


def _occupancy_identity(parsed: dict) -> Optional[str]:
    """Normalized occupancy identifier for conflict comparison, or None.

    None means "do not compare" and is returned for an absent identifier and
    for anything floor-shaped. It is deliberately distinct from a value: an
    absent registry suite is *neutral*, not a conflict. Directory coverage is
    irregular -- only 3,330 of 18,048 registry rows carry an identifier at all,
    and just 37 of the 245 registrations at 1629 K ST NW -- so a rule that
    fired on "entered suite, registry silent" would demote five correct HIGH
    rows at that one address alone (stress set S1007, S1008, S1010, S1011,
    S1012).
    """
    occ_type = (parsed.get("OccupancyType") or "").strip().upper().rstrip(".")
    raw = (parsed.get("OccupancyIdentifier") or "").strip().upper()
    if _FLOOR_TYPE_RE.match(occ_type):
        return None
    normalized = _OCCUPANCY_STRIP_RE.sub("", raw)
    if not normalized or _FLOOR_ID_RE.match(normalized):
        return None
    return normalized


def address_consistency_check(
    entered_address: str, registry_address: str, suffix_index: dict
) -> str:
    """Compare an entered address against a registry address and return a
    consistency verdict: one of "ok", "house_number_mismatch", "suite_conflict",
    "suffix_conflict", "street_name_mismatch", or "registry_address_unverifiable".

    Checks run in order of severity (most severe first), so callers get the
    single most important signal.  The suffix-conflict check defers to
    suffix_conflict_shared_basename (shared-basename rule already in place).
    """
    entered_parsed = parse_address(entered_address)
    ref_parsed = parse_address(registry_address)

    if "StreetName" not in ref_parsed:
        # The registry address itself has no parseable street (junk values like
        # "NW", "0 NW", "P.O. Box ..." — ~0.7% of the registry). There is
        # nothing to corroborate the entered address against, so a name match
        # alone must not resolve on a silent "ok"; surface it for review. This
        # is the deterministic-path twin of the guard in
        # api_resolve.resolve_via_foursquare (both close the same false-positive
        # class, e.g. "CAVA MEZZE GRILL" name-matching "MEZ General Services" @
        # "NW"). Note: a missing street on the *entered* side is fine and still
        # returns "ok" below — a vague entered address (an intersection, a
        # neighborhood) simply can't contradict the name match.
        return "registry_address_unverifiable"

    if "StreetName" not in entered_parsed:
        return "ok"

    entered_street = street_name_with_prefix(entered_parsed).upper()
    ref_street = street_name_with_prefix(ref_parsed).upper()

    # A directional prefix is the whole difference between two streets, so it is
    # settled before the repairs below can forgive it as a typo: every one of
    # them is a character-distance test, and "E CAPITOL" against "N CAPITOL" is
    # a single substitution that scores 89 on a threshold of 85.
    if street_prefixes_conflict(entered_street, ref_street):
        return "street_name_mismatch"

    # OCR glyph damage in a numbered street ("2lst" for "21st", "Sth" for "5th")
    # lands 8-18 points under _STREET_NAME_MATCH_THRESHOLD, so the fuzzy path
    # below cannot reach it and the row is pushed to REVIEW with the right
    # entity already sitting in suggested_entity_id. Two guards keep the
    # repairs below from inventing anything:
    #
    #   1. entered_street not in suffix_index — suffix_index's keys are the
    #      street names the registry actually uses, so a street the registry
    #      knows is never reinterpreted as a typo of another one. This is also
    #      what rejects the repair's one measured misfire: "BOOTH" substitutes
    #      to a well-formed "800TH", which is not a DC street.
    #   2. the repair must land on *this candidate's* street. It can only
    #      confirm the candidate the name path already chose — never redirect a
    #      match onto a business the entered address did not name.
    #
    # A single adjacent transposition ("MONORE" for "MONROE") is the second
    # corruption the ratio cutoff cannot reach, and for a different reason than
    # the OCR case: fuzz.ratio charges a swap two edits, so a six-character
    # street scores 83.3 and misses 85 by a corruption worth one edit.
    #
    # The third is the ordinary substitution typo in a short street ("ZONROE"
    # for "MONROE"), which misses for the same arithmetic reason: two characters
    # out of 2*L, which is 80.0 at L=5 and 83.3 at L=6. It is the largest of the
    # three by population -- 141 of a 299-case registry-derived probe recovered
    # on it, 0 wrong entities asserted -- and it is the reason the transposition
    # rule cannot simply be widened: a transposition is identifiable (OSA 1,
    # Levenshtein 2) where a substitution is not, so the two need different
    # tests. See is_single_edit_short_street for why its band stops at 7.
    #
    # All three repairs sit behind the same two guards, so there is one repair
    # site here rather than three.
    #
    # Deliberately not applied in disambiguate_by_address: that path searches
    # for candidates, where a bad repair would pull a whole different street's
    # businesses into contention. Here the candidate is already fixed.
    if entered_street != ref_street and entered_street not in suffix_index:
        if ocr_repair_ordinal_street(entered_street) == ref_street:
            entered_street = ref_street
        elif is_single_edit_short_street(entered_street, ref_street):
            # Guard 1 is what makes this safe in the direction that matters:
            # WATER and WALTER are both real DC streets, so even a rule that
            # admitted insertions could not relate them here. That guard is
            # also why this arm is a distance test and not a collision test --
            # the gain population is non-street tokens by construction, because
            # anything the registry knows as a street never reaches this line.
            entered_street = ref_street
        elif is_single_transposition(entered_street, ref_street):
            # Retained, and now measured INERT -- read this before citing it as
            # load-bearing. A transposition preserves length, and fuzz.ratio
            # charges it two characters out of 2*L, so it scores 87.5 at L=8 and
            # rises from there: every swap this arm can still see at L>=8
            # already clears the threshold on the ratio path below. Its only
            # live range was L=5-6 (80.0 and 83.3), which the arm above now
            # covers. Measured 2026-08-27 by deleting this branch: 0 of 486
            # corpus rows move and Tier A holds 201/201.
            #
            # Kept anyway, deliberately: it is the only thing that identifies a
            # swap *as* a swap (OSA 1 and Levenshtein 2), it costs nothing, and
            # removing a guard because today's corpora do not exercise it is a
            # separate decision that needs its own measurement and its own
            # scoreboard row -- not a rider on this one.
            entered_street = ref_street

    if entered_street != ref_street:
        ratio = fuzz.ratio(entered_street, ref_street)
        if ratio < _STREET_NAME_MATCH_THRESHOLD:
            # Fallback 1: usaddress sometimes merges a badly-mistyped suffix
            # into StreetName (e.g. "Main Stret" → StreetName="Main Stret"
            # instead of StreetName="Main" + PostType="Stret"). Stripping
            # the trailing token from the longer side can recover the match.
            if " " in entered_street:
                base = " ".join(entered_street.split()[:-1])
                ratio = max(ratio, fuzz.ratio(base, ref_street))
            if " " in ref_street:
                base = " ".join(ref_street.split()[:-1])
                ratio = max(ratio, fuzz.ratio(entered_street, base))
        if ratio < _STREET_NAME_MATCH_THRESHOLD:
            # Fallback 2: usaddress sometimes steals a leading street-name
            # word as AddressNumber when there's no real house number (e.g.
            # "New Jersey Ave" → AddressNumber="New", StreetName="Jersey").
            # Prepending the non-numeric AddressNumber reconstructs the name.
            entered_num = entered_parsed.get("AddressNumber", "")
            if entered_num and not entered_num.isdigit():
                reconstructed = f"{entered_num} {entered_street}".upper()
                ratio = max(ratio, fuzz.ratio(reconstructed, ref_street))
            ref_num = ref_parsed.get("AddressNumber", "")
            if ref_num and not ref_num.isdigit():
                reconstructed = f"{ref_num} {ref_street}".upper()
                ratio = max(ratio, fuzz.ratio(entered_street, reconstructed))
        if ratio < _STREET_NAME_MATCH_THRESHOLD:
            return "street_name_mismatch"

    # Suffix conflict: the base street matched (exactly or fuzzy-close above)
    # but the entered street *type* differs from the registry's — e.g.
    # "Wisconsin St" against a registered "Wisconsin Ave". A complainant who
    # names the wrong street type is asserting a location the registry doesn't
    # back, so treat it as a real discrepancy and force human REVIEW rather
    # than silently "correcting" the suffix. This fires whether or not a second
    # suffix variant of the street exists on file; suffix_index is retained for
    # suffix_conflict_shared_basename, which still distinguishes the
    # both-variants-exist case for callers that want that finer signal.
    entered_suffix = abbreviate_street_type(entered_parsed.get("StreetNamePostType", "")).upper()
    ref_suffix = abbreviate_street_type(ref_parsed.get("StreetNamePostType", "")).upper()
    if entered_suffix and ref_suffix and entered_suffix != ref_suffix:
        return "suffix_conflict"

    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))
    ref_numbers = _house_numbers(ref_parsed.get("AddressNumber"))
    if entered_numbers and ref_numbers:
        if not any(min(ref_numbers) <= n <= max(ref_numbers) for n in entered_numbers):
            return "house_number_mismatch"

    # Suite conflict: right building, contradicted unit. The occupancy
    # identifier is parsed on both sides already (parse_address captures it and
    # standardize_address prints it) and was simply never consulted here, so a
    # complaint naming "Suite 400" kept the HIGH it earned on name alone
    # against a registry "STE 300" (stress set S1009).
    #
    # Ranked below house_number_mismatch deliberately: the wrong building is a
    # bigger error than the wrong door within the right one, and the docstring's
    # most-severe-first contract means the caller sees the building problem when
    # both are true.
    #
    # Both sides must name a unit. _occupancy_identity returns None for an
    # absent or floor-shaped identifier, which is what keeps this off the five
    # sibling rows that enter a suite against a registry row recording none.
    entered_occupancy = _occupancy_identity(entered_parsed)
    ref_occupancy = _occupancy_identity(ref_parsed)
    if entered_occupancy and ref_occupancy and entered_occupancy != ref_occupancy:
        return "suite_conflict"

    return "ok"


def find_colocated_businesses(address: str, address_index: dict) -> list:
    """Return reference rows registered at the entered street address (reverse lookup).

    The sub-tenant gap: a business's public-facing name ("Lincoln's Waffle
    Shop", "Café Riggs") can be entirely absent from the registry because it's
    licensed under a parent establishment ("Lincoln House Restaurant", "Riggs
    Washington DC") — yet that parent is on record at the *same street
    address*. When name matching turns up nothing, the address the complainant
    gave still points at whoever is registered there, which is a far better
    lead for a human reviewer than a coincidental token match against an
    unrelated business.

    Deliberately requires an entered house number and street name: a bare
    street ("F St NW", "10th St NW") spans dozens of unrelated businesses, so
    it's no lead at all. Matches are range-aware (a "504 506" registry lot
    covers an entered 504) and refuse to cross a quadrant boundary (see
    _directional_conflict for why that's not a formatting nit in DC). This
    only ever surfaces a *candidate* for review — it never asserts that the
    entered business and the co-located registration are the same entity,
    because a shared address doesn't prove that (landlord, prior tenant, and
    neighbor all share it too).
    """
    entered = parse_address(address)
    if "AddressNumber" not in entered or "StreetName" not in entered:
        return []
    entered_numbers = _house_numbers(entered.get("AddressNumber"))
    if not entered_numbers:
        return []
    street = street_name_with_prefix(entered).upper()
    street_type = abbreviate_street_type(entered.get("StreetNamePostType", "")).upper()
    entered_dir = abbreviate_directional(entered.get("StreetNamePostDirectional", "")).upper()

    hits = []
    for low, high, ref_dir, row in address_index.get((street, street_type), []):
        if entered_dir and ref_dir and entered_dir != ref_dir:
            continue
        if any(low <= n <= high for n in entered_numbers):
            hits.append(row)
    return hits


def _is_exact_name_identity(entered: str, registered: str) -> bool:
    """True if the entered name normalizes to exactly the registered name.

    Whole normalized strings, not token sets: normalize_name is the same
    function build_name_choices applies to the registry side, so this fires on
    exactly the pairs rapidfuzz scored against an identical string. Token-set
    equality would be materially looser -- _significant_tokens drops tokens
    under _MIN_TOKEN_LEN, so "DC Group LLC" and "BC Group LLC" both reduce to
    {GROUP, LLC}, which is the false positive the generic-token net exists to
    catch.
    """
    entered_norm = normalize_name(entered)
    if not entered_norm or entered_norm != normalize_name(registered):
        return False
    return len(entered_norm.split()) >= _MIN_IDENTITY_TOKENS


def lacks_distinctive_name_evidence(name: str, reference_row, doc_freq: dict) -> bool:
    """True if `name`'s overlap with reference_row's registered_name is only generic vocabulary.

    Safety check on *any* resolved match, including ones from the primary
    WRatio-based fuzzy_match/classify_match in clean_names.py — not just
    this module's own disambiguate_by_address. WRatio scores whole strings,
    so it can hand a candidate a confident, un-tied win purely off a shared
    generic word (a DC neighborhood name, a common business suffix) with no
    REVIEW-triggering tie to catch it — e.g. "Starbucks Dupont" scoring
    higher against a real "Dupont Circle Pharmacy" than against the actual
    Starbucks, since "Dupont" is a big share of the short candidate name.

    Deliberately does NOT enable the phrase-level rescue (see
    _distinctive_overlap): a name-only match has no address to confirm it, so
    a rare-but-generic phrase ("Smoke Shop") must not earn brand credit here.
    A real multi-word brand still resolves via disambiguate_by_address, where
    the address independently confirms it.

    Escapes when the entered name *is* the registered name. The question this
    net asks -- "is the overlap only generic vocabulary?" -- presupposes a
    partial overlap, with part of each name unaccounted for and the match
    resting on the shared remainder. "Starbucks Dupont" vs "Dupont Circle
    Pharmacy" has that shape. An exact whole-name match has no unaccounted
    remainder on either side: the complainant did not type a generic word that
    happened to hit, they typed the business's name. Identity is not overlap.
    Ambiguity between two identically named registry rows is still caught,
    earlier, by classify_match's TIE_SCORE_GAP guard.
    """
    if _is_exact_name_identity(name, reference_row.registered_name):
        return False
    # The whole registered name, led by a brand word, opens the entered name:
    # "WP Company LLC dba Washington Post" starts with the registry's WP
    # COMPANY LLC. _significant_tokens drops a two-letter brand like WP, so
    # the overlap test below cannot see it. A registered name that is only
    # generic words ("Smoke Shop LLC") does not earn this escape.
    registered = reference_row.registered_name
    registered_words = [t for t in normalize_name(registered).split() if t not in _NAME_STOPWORDS]
    if (
        len(registered_words) >= 2
        and any(not is_generic_token(t, doc_freq) for t in registered_words)
        and _name_leads_candidate(registered, name)
    ):
        return False
    input_tokens = _significant_tokens(name)
    ref_tokens = _significant_tokens(reference_row.registered_name)
    has_distinctive, _ = _distinctive_overlap(input_tokens, ref_tokens, doc_freq)
    return not has_distinctive


def references_known_brand(
    name: str,
    doc_freq: dict,
    name_index: Optional[dict] = None,
    candidate_names=None,
) -> bool:
    """True if `name` contains distinctive brand evidence that exists in the registry.

    Three complementary signals, because none alone is enough:

    1. A distinctive (non-generic) token the registry actually uses — catches a
       colloquial reference like "some cvs in dc" whose messy whole-string
       score buries the real CVS rows below unrelated partial matches.
    2. A distinctive multi-word combo present in the registry ("Whole Foods",
       "Compass Coffee") whose words are each individually common.
    3. A fuzzy-distinctive overlap with one of the top fuzzy `candidate_names`
       — catches a *misspelled* brand ("Starbux" → "Starbucks"), which exact
       token membership in signals 1–2 can't see.

    Input that trips none of these ("🍕 the best 🍕", "asdfghjkl") references
    nothing resolvable. Used to split an address-less REVIEW into a genuine
    can't-pin-the-location review (real brand → keep REVIEW) versus junk
    (→ NO_MATCH).
    """
    tokens = _significant_tokens(name)
    if not tokens:
        return False
    for token in tokens:
        if token in doc_freq and not is_generic_token(token, doc_freq):
            return True
    phrase_index = _possessive_canonical_index(name_index) if name_index is not None else None
    if phrase_index is not None:
        registry_tokens = {
            _strip_trailing_possessive(t)
            for t in tokens
            if _strip_trailing_possessive(t) in phrase_index
        }
        if is_distinctive_phrase(registry_tokens, phrase_index):
            return True
    if candidate_names:
        for candidate in candidate_names:
            has_distinctive, _ = _distinctive_overlap(
                tokens,
                _significant_tokens(candidate),
                doc_freq,
                name_index,
                use_phrase_rescue=True,
                phrase_index=phrase_index,
            )
            if has_distinctive:
                return True
    return False


def _resolve_by_unique_colocation(
    input_tokens: set,
    address: str,
    reference_df,
    doc_freq: dict,
    address_index: Optional[dict],
) -> Optional[DisambiguationResult]:
    """Resolve an all-generic business name via address uniqueness.

    A name whose every significant token is generic vocabulary — a neighborhood
    word plus a category word ("Georgetown Cafe", "Dupont Circle Pharmacy") —
    can never clear the distinctive-token bar in disambiguate_by_address's
    Step 1, and an all-neighborhood-word phrase is deliberately excluded from
    the phrase rescue. But when the entered address pins down exactly ONE
    registry business whose name contains every one of the entered name's
    (generic) tokens, the address is doing the identifying work and the generic
    name merely fails to veto it. Capped at MEDIUM: the name evidence is weak by
    construction, the address carries the match.

    Guards against the two ways this could misfire:
    - Requires a *unique* co-located row. A shared address with two businesses
      proves nothing (landlord, neighbor, prior tenant all share it), same
      reasoning as find_colocated_businesses only ever surfacing leads.
    - Only fires when the entered name is entirely generic and its tokens are a
      subset of the co-located row's. If the entered name carries any
      distinctive token the row lacks — the "Clyde's Georgetown" vs "Georgetown
      Piano Bar" shape — the two are different businesses and this declines.
    """
    if not _all_tokens_generic(input_tokens, doc_freq):
        return None
    stripped_input = {_strip_trailing_possessive(t) for t in input_tokens}
    # Require a multi-token generic *phrase* ("Georgetown Cafe", "Dupont Circle
    # Pharmacy"), not a lone generic category word. A single generic token
    # ("Studio", "Pharmacy") is too vague a reference to auto-resolve even when
    # a business by that category sits at the address — it stays REVIEW so a
    # human confirms. This mirrors is_distinctive_phrase's own two-token floor:
    # a rare *combination* of common words is the signal; one common word alone
    # is not.
    if len(stripped_input) < 2:
        return None
    if address_index is None:
        address_index = build_address_index(reference_df)
    colocated = find_colocated_businesses(address, address_index)
    if len(colocated) != 1:
        return None
    row = colocated[0]
    ref_tokens = _significant_tokens(row.registered_name)
    stripped_ref = {_strip_trailing_possessive(t) for t in ref_tokens}
    if not stripped_input <= stripped_ref:
        return None
    full_ref_address = f"{row.address_line1}, {row.city}, {row.state} {row.zip}"
    suggested_address = standardize_address(parse_address(full_ref_address))
    return DisambiguationResult(
        entity_id=row.entity_id,
        suggested_name=row.registered_name,
        suggested_address=suggested_address,
        confidence="MEDIUM",
    )


def _resolve_tied_via_approved_mapping(
    tied: list,
    mapping: Optional[dict],
    entered_parsed: dict,
    entered_has_number: bool,
) -> Optional[DisambiguationResult]:
    """Last-resort tie-break, tried only after _name_leads_candidate has
    already failed to pick exactly one winner among an address-tied set.

    Resolves the tie ONLY when every tied candidate is a reviewer-approved
    alias of the same one canonical entity (data/reference/
    approved_entity_group_mapping.csv, loaded once per run by
    src/entity_group_mapping.py and passed in as `mapping`). This is the
    diagnosed CVS-duplicate-registry-row shape (output/
    cvs_regression_diagnosis_20260728.md, removed in 3c9dbb3, recoverable with
    `git show 3c9dbb3^:output/cvs_regression_diagnosis_20260728.md`; EVAL_ARCHIVE.md
    blocks 3-4 narrate the same finding): two BBL license rows for
    one physical storefront, both scoring an identical address match, that
    _name_leads_candidate cannot separate because neither registered name is
    an exact ordered prefix of the complainant's phrasing.

    Returns None (leaving the tie exactly as ambiguous as it already was) if:
      - no mapping is available (missing/malformed/stale -- see
        src/entity_group_mapping.py, which fails closed to `{}`);
      - any tied candidate's entity_id is absent from the mapping -- it might
        be the complainant's actual, unreviewed business, and one mapped
        neighbor is not evidence about it;
      - the tied candidates' mapped entries don't all collapse to one
        canonical_entity_id/group_id -- coincidentally-tied unrelated
        approved groups, or an inconsistent mapping file;
      - the mapping's own canonical_entity_id isn't among the tied
        candidates themselves -- inconsistent with the group's address/brand
        membership, so this declines rather than resolve to a row this tie
        never actually scored.

    Confidence is decided by the same house-number-match rule
    disambiguate_by_address's own final step uses (see `matched_number`
    below it), evaluated against the canonical row's own parsed address --
    not invented for this path.
    """
    if not mapping:
        return None

    canonical_ids = set()
    group_ids = set()
    for row, _score, _parsed, _is_exact in tied:
        entry = mapping.get(row.entity_id)
        if entry is None:
            return None
        canonical_ids.add(entry.canonical_entity_id)
        group_ids.add(entry.group_id)

    if len(canonical_ids) != 1 or len(group_ids) != 1:
        return None

    canonical_id = next(iter(canonical_ids))
    group_id = next(iter(group_ids))
    canonical_row = next(
        (row for row, *_ in tied if row.entity_id == canonical_id), None
    )
    if canonical_row is None:
        return None

    canonical_parsed = parse_address(canonical_row.address_line1)
    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))
    ref_numbers = _house_numbers(canonical_parsed.get("AddressNumber"))
    matched_number = (
        entered_has_number
        and "AddressNumber" in canonical_parsed
        and bool(entered_numbers)
        and bool(ref_numbers)
        and any(min(ref_numbers) <= n <= max(ref_numbers) for n in entered_numbers)
    )

    full_ref_address = (
        f"{canonical_row.address_line1}, {canonical_row.city}, "
        f"{canonical_row.state} {canonical_row.zip}"
    )
    suggested_address = standardize_address(parse_address(full_ref_address))

    return DisambiguationResult(
        entity_id=canonical_row.entity_id,
        suggested_name=canonical_row.registered_name,
        suggested_address=suggested_address,
        confidence="HIGH" if matched_number else "MEDIUM",
        resolution_note=f"approved_entity_group_tie_break:{group_id}",
    )


def disambiguate_by_address(
    name: str,
    address: str,
    reference_df,
    doc_freq: Optional[dict] = None,
    name_index: Optional[dict] = None,
    address_index: Optional[dict] = None,
    mapping: Optional[dict] = None,
    registry_tokens: Optional[dict] = None,
    phrase_index: Optional[dict] = None,
    overlap_index: Optional[dict] = None,
    reference_by_id: Optional[dict] = None,
) -> Optional[DisambiguationResult]:
    """Attempt to resolve a business using brand-token name matching plus address overlap.

    Returns None if no confident single resolution is found (caller should
    keep the original REVIEW/NO_MATCH classification from clean_names.py).

    `mapping` (optional, default None == disabled) is the reviewer-approved
    entity-group mapping loaded by src/entity_group_mapping.py, consulted
    only as a last-resort tie-break -- see _resolve_tied_via_approved_mapping.

    `registry_tokens` (build_registry_token_index()), `phrase_index`
    (build_phrase_index()), `overlap_index` (build_overlap_index()), and
    `reference_by_id` are the registry-derived indexes Step 1 scans below.
    Pass them when resolving many rows against one registry --
    process_complaints builds them once alongside doc_freq/name_index/
    address_index and hands them down, same as those. Omitted, they are
    built here, so every existing caller keeps working unchanged.

    CONTRACT: a supplied `registry_tokens`/`phrase_index`/`overlap_index`/
    `reference_by_id` MUST have been built from this same
    reference_df/name_index. None of them is revalidated.
    """
    normalized_name = normalize_name(name)
    entered_parsed = parse_address(address)
    entered_street = _street_line(entered_parsed)
    entered_has_number = "AddressNumber" in entered_parsed

    if not normalized_name or not entered_street:
        return None

    if isinstance(address, str) and _DISJUNCTIVE_ADDRESS_RE.search(address):
        return None

    # Step 1: find reference rows that share at least one *distinctive*
    # token with the entered name (e.g. "CVS" in "the CVS on 14th street") —
    # not just any shared token. A ratio-based score like token_set_ratio
    # breaks down here because a category suffix the reference has
    # ("Pharmacy", "Coffee") and a descriptor the input has ("on 14th
    # street", "at the train station") both count against the score even
    # though neither should block a match — but plain token overlap without
    # a distinctiveness check is *too* permissive: two unrelated businesses
    # can share only a generic word (a common business suffix like "Group",
    # or a DC neighborhood name like "Georgetown") and get treated as the
    # same brand. is_generic_token/DC_NEIGHBORHOOD_WORDS in clean_names.py
    # filter those out; the address-overlap step below only ever gets a
    # chance to run on candidates that cleared this bar.
    if doc_freq is None:
        doc_freq = token_document_frequency(reference_df)
    if name_index is None:
        name_index = token_name_index(reference_df)
    if phrase_index is None:
        phrase_index = build_phrase_index(name_index)
    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)
    if overlap_index is None:
        overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    if reference_by_id is None:
        reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    if address_index is None:
        # process_complaints supplies this once-per-run index. Direct callers
        # keep their existing drop-in behavior by building it here only when
        # they did not supply one; the dense-premise guard below must not
        # silently disappear merely because a caller used the simple API.
        address_index = build_address_index(reference_df)
    input_tokens = _significant_tokens(name)
    # Precomputed once per call, not once per registry row: _distinctive_overlap
    # derives these from input_tokens alone, so rebuilding them inside the scan
    # repeated the same work 18,048 times (11.8s/run -- see EVAL_ARCHIVE.md's
    # disambiguate_by_address profile note).
    input_pre = precompute_overlap(input_tokens, doc_freq)
    brand_candidates = []
    # Iterate the token index, not reference_df. The loop needs only entity_id,
    # but reference_df.itertuples() materialises all 7 columns, 6 of them
    # Arrow-backed strings -- 67.9M arrow->Python conversions per run, 35.0s,
    # the single largest cost in this function. reference_by_id supplies the
    # full row for the few candidates that survive. Order is inherited from
    # registry_tokens and is load-bearing (see build_overlap_index's contract).
    for entity_id, ref_pre in overlap_index.items():
        has_distinctive, is_exact = _distinctive_overlap(
            input_tokens,
            ref_pre.tokens,
            doc_freq,
            name_index,
            use_phrase_rescue=True,
            phrase_index=phrase_index,
            input_pre=input_pre,
            ref_pre=ref_pre,
        )
        if has_distinctive:
            brand_candidates.append((reference_by_id[entity_id], is_exact))
    brand_candidates = _drop_street_echo_candidates(
        brand_candidates, input_tokens, entered_parsed, doc_freq, registry_tokens
    )
    if not brand_candidates:
        # No distinctive-name candidate — but an all-generic name ("Georgetown
        # Cafe") whose entered address pins down exactly one registry business
        # can still resolve on address uniqueness alone (capped at MEDIUM).
        return _resolve_by_unique_colocation(
            input_tokens, address, reference_df, doc_freq, address_index
        )

    # Step 2: among same-brand candidates, drop any whose quadrant actively
    # conflicts with the entered address (see _directional_conflict), then
    # score address overlap among what's left.
    scored = []
    for row, is_exact in brand_candidates:
        ref_parsed = parse_address(row.address_line1)
        if _directional_conflict(entered_parsed, ref_parsed):
            continue
        ref_street = _street_line(ref_parsed)
        addr_score = fuzz.token_set_ratio(entered_street, ref_street)
        scored.append((row, addr_score, ref_parsed, is_exact))

    if not scored:
        return None

    scored.sort(key=lambda t: t[1], reverse=True)
    top_row, top_score, top_parsed, top_is_exact = scored[0]

    if top_score < ADDRESS_MATCH_THRESHOLD:
        return None

    if len(scored) > 1 and (top_score - scored[1][1]) < ADDRESS_TIE_GAP:
        # Two same-brand candidates at the same address: no address evidence can
        # separate them, but the *names* still can. "Grubb's Pharmacy" runs
        # uninterrupted through "Grubb's Pharmacy of DC, Inc." and not through
        # "Grubb's Care Pharmacy" — both at 326 East Capitol St NE — so the
        # complainant named the first and not the second. Break the tie only
        # when exactly one tied candidate has that property; two or none and the
        # row is genuinely ambiguous, which is the answer this branch already
        # gives. The rest of the function is unchanged, so the house-number
        # check below still decides HIGH versus MEDIUM on its own evidence.
        tied = [t for t in scored if (top_score - t[1]) < ADDRESS_TIE_GAP]
        preferred = [t for t in tied if _name_leads_candidate(name, t[0].registered_name)]
        if len(preferred) != 1:
            # The reviewer suggestion ranker already distinguishes categorical
            # address evidence that token_set_ratio deliberately collapses.
            # A complete address and the same address with a missing quadrant
            # both score 100 because token_set_ratio treats one as a subset;
            # likewise a missing house number can tie a real number match.
            # Reuse those categorical dimensions only when they identify one
            # winner. If several candidates still share the best tuple, the row
            # remains ambiguous and falls through to the existing exact-overlap
            # and approved-mapping checks below.
            #
            # This is deliberately a duplicate-registry-identity rule, not a
            # general shared-premise ranker. If the pool contains different
            # normalized registered names, categorical address evidence must
            # not turn one tenant into another merely because its filing is
            # more complete. C124 is the measured refusal: direction agreement
            # would otherwise prefer RHODE ISLAND AVE BP over the entered HOME
            # DEPOT after the real Home Depot rows are removed for a quadrant
            # conflict, violating its frozen REVIEW label.
            #
            # If multiple same-name candidates lead the entered name, keep
            # non-leading candidates out of this comparison: the existing
            # name-shape rule remains the stronger first discriminator. With
            # zero leaders, all tied candidates remain eligible, matching the
            # prior behavior.
            reviewer_pool = preferred or tied
            normalized_names = {
                normalize_name(candidate[0].registered_name)
                for candidate in reviewer_pool
            }
            if len(normalized_names) == 1:
                ranked = [
                    (
                        candidate,
                        _reviewer_categorical_address_rank(
                            entered_parsed, candidate[2]
                        ),
                    )
                    for candidate in reviewer_pool
                ]
                best_rank = min(rank for _, rank in ranked)
                reviewer_preferred = [
                    candidate for candidate, rank in ranked if rank == best_rank
                ]
                if len(reviewer_preferred) == 1:
                    preferred = reviewer_preferred

        if len(preferred) != 1:
            # After no unique name lead, exact distinctive-token overlap
            # outranks typo-only overlap at an otherwise equal address score.
            # A tied candidate whose brand-token overlap was exact (see
            # _distinctive_overlap's return value) is stronger evidence than
            # one that only cleared the typo-tolerant fuzzy fallback -- but
            # only when it's the *sole* exact candidate among the tied set.
            # Two exact candidates, none, or more than one is exactly as
            # ambiguous as before: this must not become a general
            # fuzzy-vs-exact ranking preference, just a narrow tie-break for
            # the one-exact-among-fuzzy shape.
            exact_overlap_tied = [candidate for candidate in tied if candidate[3]]
            if len(exact_overlap_tied) == 1:
                preferred = exact_overlap_tied
            else:
                approved_result = _resolve_tied_via_approved_mapping(
                    tied, mapping, entered_parsed, entered_has_number
                )
                if approved_result is not None:
                    return approved_result
                return None  # still ambiguous even after address overlap
        top_row, top_score, top_parsed, top_is_exact = preferred[0]

    # A registry row can store a double-lot/range as raw text ("504 506 10TH
    # ST NW", "512 520 FLORIDA AVE NW"), so a literal string-equality check
    # against a single entered number ("504") never matches even though it's
    # the correct location — confirmed responsible for real matches
    # ("Lincoln House Restaurant", "Shaw's Tavern") wrongly capped at
    # MEDIUM/REVIEW. Reuse the same range-aware comparison find_colocated_
    # businesses already uses: an entered number matches if it falls within
    # [min, max] of the registry row's numbers.
    entered_numbers = _house_numbers(entered_parsed.get("AddressNumber"))
    ref_numbers = _house_numbers(top_parsed.get("AddressNumber"))
    matched_number = (
        entered_has_number
        and "AddressNumber" in top_parsed
        and bool(entered_numbers)
        and bool(ref_numbers)
        and any(min(ref_numbers) <= n <= max(ref_numbers) for n in entered_numbers)
    )

    # At an extreme multi-tenant premise, a matched house number identifies a
    # building rather than a tenant.  Stage 1's permissive distinctive-token
    # overlap is enough to nominate a candidate, but it is not enough to turn
    # the shared address into HIGH-confidence corroboration: "MIK Consulting
    # Group" must not resolve to "MIK Healthcare Solutions" merely because
    # both appear at 1629 K St NW alongside 279 other registrations.
    #
    # Keep the rescue for a name that exactly leads the registered name after
    # the helper's existing stopword/apostrophe normalization ("the xiphos
    # solutions" -> "XIPHOS SOLUTIONS", "Trader Joe's" -> "Trader Joe's
    # #819").  This is stronger than one shared distinctive token and matches
    # the owner's rule: an exact, strong name may still resolve HIGH at a dense
    # building.  Returning None restores the caller's original REVIEW rather
    # than asserting MEDIUM on address evidence that cannot identify a tenant.
    if matched_number:
        premise_density = len(
            find_colocated_businesses(top_row.address_line1, address_index)
        )
        if (
            premise_density >= _DENSE_PREMISE_MIN_BUSINESSES
            and not _name_leads_candidate(name, top_row.registered_name)
        ):
            return None

    # top_is_exact isn't required for every HIGH result: Step 1 already
    # requires every brand_candidate to have genuine distinctive-token
    # evidence (exact or fuzzy/typo-tolerant on a non-generic word) before
    # it's even considered — a candidate that only shared a generic word (the
    # actual "Clyde's Georgetown" failure mode) never reaches this point at
    # all. So a fuzzy-but-distinctive match (e.g. "Wallgreens" vs
    # "Walgreens", ratio 94.7) combined with an exact house-number match is
    # legitimate HIGH-confidence evidence, same as an exact name match would
    # be -- PROVIDED the fuzzy match doesn't leave some other, known entered
    # token unexplained (see the guard below). Approved-mapping resolution
    # (_resolve_tied_via_approved_mapping) already returned above if it fired
    # and is a separate, earlier path -- untouched by either rule here.
    confidence = "HIGH" if matched_number else "MEDIUM"

    if confidence == "HIGH" and not top_is_exact:
        # A fuzzy-only winner (no exact distinctive-token overlap at all) can
        # still leave a *different*, registry-known entered token completely
        # unaccounted for -- e.g. "Tatte Vaker" typo-matching "Magic Maker"
        # on VAKER~MAKER while TATTE (a real, known brand word) explains
        # nothing about this candidate. An exact house-number match can't
        # rescue that; it's evidence for the wrong business. Fall through to
        # REVIEW instead of asserting HIGH on a name the candidate can't
        # actually account for. Tokens the registry has never seen at all
        # (doc_freq == 0) are exempted -- those are the misspellings typo
        # tolerance exists to absorb, not a second brand claim.
        if _has_unaccounted_known_distinctive_token(name, top_row.registered_name, doc_freq):
            return None

    full_ref_address = f"{top_row.address_line1}, {top_row.city}, {top_row.state} {top_row.zip}"
    suggested_address = standardize_address(parse_address(full_ref_address))

    return DisambiguationResult(
        entity_id=top_row.entity_id,
        suggested_name=top_row.registered_name,
        suggested_address=suggested_address,
        confidence=confidence,
    )
