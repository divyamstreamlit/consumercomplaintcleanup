"""Business-name normalization and fuzzy matching against the DC business registry."""

import re
import string
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import NamedTuple

from rapidfuzz import fuzz, process

from src.clean_addresses import STATE_NAMES
from src.config import (
    COMMON_NONBRAND_WORDS,
    DC_NEIGHBORHOOD_WORDS,
    GENERIC_TOKEN_MIN_ROWS,
    RESIDENTIAL_RENTAL_WORDS,
    HIGH_SCORE_THRESHOLD,
    MEDIUM_SCORE_THRESHOLD,
    TIE_SCORE_GAP,
)


_HTML_TAG_RE = re.compile(r"<[^>]+>")

# Spelled-out and digit forms of a number share no characters ("ELEVEN" vs
# "11"), so no fuzzy-match score can bridge them — this is a general
# normalization pass (covers any business name that mixes digit/word
# numbers, e.g. "7-Eleven", "Twenty4 Cleaners"), not a fix scoped to one
# brand. Applied as whole-word substitutions, converging both forms on
# digits.
_NUMBER_WORDS = {
    "ZERO": "0", "ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4",
    "FIVE": "5", "SIX": "6", "SEVEN": "7", "EIGHT": "8", "NINE": "9",
    "TEN": "10", "ELEVEN": "11", "TWELVE": "12", "THIRTEEN": "13",
    "FOURTEEN": "14", "FIFTEEN": "15", "SIXTEEN": "16", "SEVENTEEN": "17",
    "EIGHTEEN": "18", "NINETEEN": "19", "TWENTY": "20",
}
_NUMBER_WORD_RE = re.compile(
    r"\b(" + "|".join(_NUMBER_WORDS) + r")\b"
)
# A hyphen/slash directly between two digit groups ("7-11", "7/11") is a
# separator, not meaningful punctuation — collapse it to a space so it
# matches the plain-digit form regardless of which separator was typed.
_DIGIT_SEPARATOR_RE = re.compile(r"(?<=\d)[-/](?=\d)")

# Whole-field contact values are not business names. Keep these anchored: an
# ordinary name may legitimately contain digits or a domain-like token, while
# the owner ruling applies only when the field itself is contact information.
_PHONE_NAME_RE = re.compile(
    r"\s*(?:\+?1[\s.()-]*)?(?:\(?\d{3}\)?[\s.-]*)\d{3}[\s.-]*\d{4}"
    r"(?:\s*(?:x|ext\.?)\s*\d+)?\s*",
    re.IGNORECASE,
)
_EMAIL_NAME_RE = re.compile(
    r"\s*[^@\s]+@(?:[A-Z0-9](?:[A-Z0-9-]{0,62}[A-Z0-9])?\.)+[A-Z]{2,63}\s*",
    re.IGNORECASE,
)
_URL_NAME_RE = re.compile(
    r"\s*(?:(?:https?://)|(?:www\.))?"
    r"(?:[A-Z0-9](?:[A-Z0-9-]{0,62}[A-Z0-9])?\.)+[A-Z]{2,63}"
    r"(?::\d{1,5})?(?:[/?#]\S*)?\s*",
    re.IGNORECASE,
)

# A narrow description of an unlocated web transaction, not a general
# stop-word list. Requiring three or more words and requiring every word to be
# in this set catches stress row S149 without turning one word such as ONLINE,
# SELLER or MERCHANT into a veto on its own.
_GENERIC_WEB_SELLER_WORDS = {
    "ANONYMOUS", "FAKE", "INTERNET", "MERCHANT", "ONLINE", "RANDOM",
    "SELLER", "TRANSACTION", "WEB", "WEBSITE",
}

# Horizontal QWERTY runs distinguish the supplied keyboard mash from unknown
# and non-English names without trying to decide whether a pronounceable word
# belongs to a language. The corpus gate below is the primary precision check;
# these constants only describe the deliberately narrow signal.
_KEYBOARD_ROWS = ("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")
_KEYBOARD_NEIGHBOUR_PAIRS = frozenset(
    pair
    for row in _KEYBOARD_ROWS
    for left, right in zip(row, row[1:])
    for pair in (left + right, right + left)
)
_ALPHA_TOKEN_RE = re.compile(r"[A-Z]+")

@dataclass
class MatchCandidate:
    entity_id: str
    registered_name: str
    score: float


class NameChoices(NamedTuple):
    """The registry's name index, built once per run.

    `choices` maps entity_id -> normalized registered_name, and is what
    rapidfuzz scans. `lookup` maps entity_id -> the *original* registered_name,
    needed only for the <= top_n rows that survive scoring.

    `registered_names` and `prefix_counts` hold the same registry's exact-name
    and leading-name evidence for multi-business detection. All four are pure
    functions of reference_df, which never changes during a run. fuzzy_match
    rebuilt the original two on every call -- 152 ms of the 177.7 ms it spent
    per call, against 25.4 ms of actual scoring, and it is called once per
    location sub-cluster (1,605 times on the 1,605-row eval set: 286.6s of a
    450.8s run). Building this once and passing it in is the whole of that fix.
    """

    choices: dict
    lookup: dict
    registered_names: frozenset[str]
    prefix_counts: dict[str, int]


def build_name_choices(reference_df) -> NameChoices:
    """Build the registry name index consumed by fuzzy_match.

    Single pass over the registry, mirroring the two dict comprehensions this
    replaces exactly: same key (entity_id), same insertion order (reference_df
    row order), same normalize_name() call. Insertion order is load-bearing --
    rapidfuzz breaks score ties by iteration order, and the registry holds 845
    duplicate registered_name values whose relative order decides whether
    classify_match sees a franchise tie.
    """
    choices: dict = {}
    lookup: dict = {}
    registered_names: set[str] = set()
    for row in reference_df.itertuples(index=False):
        choices[row.entity_id] = normalize_name(row.registered_name)
        lookup[row.entity_id] = row.registered_name
        registered_names.add(_canonical_detection_name(row.registered_name))

    # Built from the distinct names collected in the same registry pass as
    # the fuzzy choices above. The multi-business detector therefore reuses
    # this index rather than adding a second scan of the 18,048-row registry.
    prefix_counts: Counter[str] = Counter()
    for name in registered_names:
        tokens = name.split()
        for end in range(1, len(tokens) + 1):
            prefix_counts[" ".join(tokens[:end])] += 1

    return NameChoices(
        choices=choices,
        lookup=lookup,
        registered_names=frozenset(registered_names),
        prefix_counts=dict(prefix_counts),
    )


def normalize_name(raw: str) -> str:
    """Strip punctuation/HTML noise, collapse whitespace, and upper-case a raw business name."""
    if not isinstance(raw, str):
        return ""  # covers None and pandas NaN (read from blank CSV cells)
    text = _HTML_TAG_RE.sub(" ", raw)  # strip tags like <div>/<b> before anything else
    text = text.strip().upper()
    # Diacritics ("Café", "Tatté") don't reliably round-trip through .upper()
    # to the same ASCII base letter as an unaccented entry, so left alone
    # they silently drag down WRatio between two spellings of the same real
    # name (measured: "Tatté...Cafe" vs "Tatte...Café" scored 80, below even
    # a coincidental unrelated tie, letting garbage outrank the real match in
    # fuzzy_match's raw ranking). NFKD-decompose and drop combining marks so
    # both spellings collapse to the same plain-ASCII form before scoring.
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = text.replace(".", "")  # fuse abbreviations like "C.V.S." -> "CVS"
    text = _NUMBER_WORD_RE.sub(lambda m: _NUMBER_WORDS[m.group(1)], text)
    text = _DIGIT_SEPARATOR_RE.sub(" ", text)
    # A slash between non-digit tokens ("CVS/PHARMACY") is a run-together
    # separator, not meaningful punctuation — collapse it like the other
    # punctuation below so downstream .split() tokenization (
    # token_document_frequency, clustering, disambiguate, aliases) sees
    # "CVS" and "PHARMACY" as distinct tokens instead of one fused token
    # that varies with the source data's inconsistent spacing around "/".
    text = re.sub(r"[,#/]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


_MULTI_BUSINESS_SEPARATOR_RE = re.compile(r"\s*(?:,|\bAND\b|&)\s*", re.IGNORECASE)
_DETECTION_PUNCTUATION_RE = re.compile(r"[^A-Z0-9']+")
_MIN_DISTINCT_PREFIX_NAMES = 3


def _canonical_detection_name(raw: str) -> str:
    """Normalize conjunction spellings and punctuation for prefix evidence."""
    normalized = normalize_name(raw).replace("&", " AND ")
    return " ".join(_DETECTION_PUNCTUATION_RE.sub(" ", normalized).split())


def names_multiple_businesses(raw: str, name_choices: NameChoices) -> bool:
    """Whether a name field appears to name two or more registry businesses.

    Precision is deliberately the gate. A conjunction is not evidence by
    itself: the full name may be a real registered business ("Busboys and
    Poets"), and each side must independently look like a registry business.
    A side qualifies when it is a complete registered name or begins at least
    three distinct registered names, which covers multi-location brands while
    refusing one-off word collisions such as "Dean" in "Dean & DeLuca".

    A full-name registry prefix vetoes the flag. This preserves shortened
    forms of real conjunctive names whose registry rows add a location or legal
    suffix, including "Barnes & Noble" and "Politics and Prose".
    """
    if not isinstance(raw, str):
        return False

    parts = [
        _canonical_detection_name(part)
        for part in _MULTI_BUSINESS_SEPARATOR_RE.split(raw)
        if _canonical_detection_name(part)
    ]
    if len(set(parts)) < 2:
        return False

    whole = _canonical_detection_name(raw)
    if name_choices.prefix_counts.get(whole, 0):
        return False

    return all(
        part in name_choices.registered_names
        or name_choices.prefix_counts.get(part, 0) >= _MIN_DISTINCT_PREFIX_NAMES
        for part in parts
    )


# Punctuation that means nothing at a token's edge. normalize_name fuses "."
# and collapses "," "#" "/", but leaves brackets, quotes and dashes in place,
# so a word written as an aside keeps its bracket glued on. Interior
# punctuation is deliberately absent from the stripping below: "T-MOBILE" has
# to survive as one token, not become "T" and "MOBILE".
_EDGE_PUNCTUATION = string.punctuation + "\u2018\u2019\u201c\u201d\u2013\u2014\u2026\u00ab\u00bb"


def name_tokens(raw: str) -> list[str]:
    """Tokenize `raw` for exact set-membership tests against a fixed vocabulary.

    A vocabulary test asks whether a name contains one of a handful of listed
    words, and it asks that by string equality against `.split()` output. Edge
    punctuation defeats that equality silently. Measured: "C.B. Thornton Realty
    (my landlord)" normalizes to "CB THORNTON REALTY (MY LANDLORD)", whose last
    token is "LANDLORD)" -- not "LANDLORD", so the intersection with
    RESIDENTIAL_RENTAL_WORDS comes back empty and the guard reports False. The
    same complaint written "C.B. Thornton Realty, my landlord" reports True,
    because normalize_name does collapse the comma. A parenthesized aside is a
    natural way to write "my landlord", so the two spellings must not disagree.

    Tokens that are punctuation and nothing else drop out entirely; they can
    never equal a vocabulary word, and keeping them would only pad the set.

    Not a replacement for `normalize_name(...).split()` everywhere. The
    registry token index (token_document_frequency, token_name_index) and the
    query side that joins against it must tokenize identically or the join
    stops meeting, and those callers count and intersect tokens rather than
    testing them against a curated list. This function serves the vocabulary
    tests only.
    """
    tokens = []
    for token in normalize_name(raw).split():
        token = token.strip(_EDGE_PUNCTUATION)
        if token:
            tokens.append(token)
    return tokens


def names_non_business_content(
    raw: str, registered_names: "frozenset[str] | None" = None
) -> bool:
    """True when the entire name field has a narrow non-business structure.

    This predicate does not decide a verdict. The pipeline uses it only after
    every resolution path has run and only when neither a co-located business
    nor contradictory address evidence gives a reviewer something concrete to
    inspect. That separation is load-bearing: ``www.starbucks.com`` at a
    Starbucks address may resolve, while the same value with no supporting
    evidence is not itself a business name. ``registered_names`` is the exact
    identity set already carried by ``NameChoices``; it protects real legal
    names that happen to be domains (16 current rows, including READY.NET and
    MYWIRELESS.ORG) without another registry scan.

    The keyboard-mash arm deliberately avoids vowel ratios and other
    language-shaped rules. A probe of a consonant-run rule falsely selected 13
    legitimate registry names (including Armstrong Custom Signs and
    Dehandschutter & Associates) plus the Tier A typo ``Distrct Electrcal
    Servces``. Horizontal keyboard adjacency is narrower: it selects the
    supplied ``asdkjhasd kjhasd`` example while selecting zero of the 18,048
    registry names and zero of the 201 Tier A inputs.
    """
    if not isinstance(raw, str):
        return False
    text = raw.strip()
    if not text:
        return False
    if (
        registered_names is not None
        and _canonical_detection_name(text) in registered_names
    ):
        return False
    if _PHONE_NAME_RE.fullmatch(text):
        return True
    if _EMAIL_NAME_RE.fullmatch(text):
        return True
    if _URL_NAME_RE.fullmatch(text):
        return True

    alpha_tokens = _ALPHA_TOKEN_RE.findall(text.upper())
    if len(alpha_tokens) >= 3 and set(alpha_tokens) <= _GENERIC_WEB_SELLER_WORDS:
        return True

    if len(alpha_tokens) < 2:
        return False
    transitions = [
        token[index:index + 2]
        for token in alpha_tokens
        for index in range(len(token) - 1)
    ]
    if len(transitions) < 10:
        return False
    keyboard_neighbours = sum(
        pair in _KEYBOARD_NEIGHBOUR_PAIRS for pair in transitions
    )
    return keyboard_neighbours >= 8 and keyboard_neighbours / len(transitions) >= 0.70


# WRatio scores any string contained in another 90, however short
# (MEASURED: fuzz.WRatio("MAKETTO", "M") == 90). A registry name that is only
# a substring of the entered name must therefore be a near-exact match, or a
# run of whole tokens at least _MIN_CONTAINED_NAME_LEN characters long.
_MIN_CONTAINED_NAME_LEN = 3
# An unaligned fragment ("STARBUCKS" inside "WWWSTARBUCKSCOM") needs this many
# characters to count; "ETTO" inside "MAKETTO" does not.
_MIN_EMBEDDED_NAME_LEN = 5
_NEAR_EXACT_RATIO = 85
# Candidates dropped by the guard are replaced from further down the ranking.
_CONTAINMENT_OVERFETCH = 20


def _is_containment_only_match(entered_norm: str, candidate_norm: str) -> bool:
    """True if `candidate_norm` is a bare fragment of `entered_norm`.

    Applies to a candidate shorter than the entered name that occurs inside it
    as a substring, or that has at most _MIN_CONTAINED_NAME_LEN characters and
    under half the entered length ("AMA" against "MAKETTO"). Three kinds of
    fragment are kept: a near-exact match by fuzz.ratio (a dropped trailing
    letter), a run of whole tokens of at least _MIN_CONTAINED_NAME_LEN
    characters ("MCDONALDS" in "MCDONALDS RESTAURANT"), and an embedded
    fragment of at least _MIN_EMBEDDED_NAME_LEN characters ("STARBUCKS" in
    "WWWSTARBUCKSCOM"). "M" and "ETTO" in "MAKETTO", and "AURA" in "MCDONALDS
    RESTAURANT", are dropped. Other shorter candidates are untouched, because
    WRatio's non-containment branches score those.
    """
    if len(candidate_norm) >= len(entered_norm):
        return False
    if fuzz.ratio(entered_norm, candidate_norm) >= _NEAR_EXACT_RATIO:
        return False
    if len(candidate_norm) >= _MIN_CONTAINED_NAME_LEN and (
        f" {candidate_norm} " in f" {entered_norm} "
    ):
        return False
    tiny_fraction = (
        len(candidate_norm) <= _MIN_CONTAINED_NAME_LEN
        and 2 * len(candidate_norm) < len(entered_norm)
    )
    if candidate_norm in entered_norm:
        return len(candidate_norm) < _MIN_EMBEDDED_NAME_LEN
    return tiny_fraction


def fuzzy_match(
    name: str,
    reference_df,
    top_n: int = 3,
    *,
    name_choices: "NameChoices | None" = None,
) -> list[MatchCandidate]:
    """Return the top-N reference rows whose registered_name best matches `name`.

    `name_choices` is the registry index from build_name_choices(). Pass it
    when resolving many rows against one registry -- process_complaints builds
    it once alongside doc_freq/name_index/address_index and hands it down, the
    same way disambiguate_by_address already takes its indexes. When omitted it
    is built here, so every existing caller keeps working unchanged.

    CONTRACT: a supplied `name_choices` MUST have been built from this same
    reference_df. It is not revalidated -- fingerprinting the DataFrame costs
    19.1 ms/call, which is most of what this change saves.
    """
    normalized = normalize_name(name)
    if not normalized:
        return []

    if name_choices is None:
        name_choices = build_name_choices(reference_df)

    results = process.extract(
        normalized,
        name_choices.choices,
        scorer=fuzz.WRatio,
        limit=top_n + _CONTAINMENT_OVERFETCH,
    )
    results = [
        result
        for result in results
        if not _is_containment_only_match(normalized, result[0])
    ][:top_n]

    return [
        MatchCandidate(
            entity_id=entity_id,
            registered_name=name_choices.lookup[entity_id],
            score=score,
        )
        for _normalized_choice, score, entity_id in results
    ]


def _strip_numeric_tokens(name: str) -> str:
    """Drop purely-numeric tokens (store numbers) from an already-normalized name."""
    return " ".join(t for t in name.split() if not t.isdigit())


def _distinct_names(reference_df) -> set:
    # Housing licences are mostly LLC and building names. Counting them would
    # push words like STATION past the generic floor and re-key the pin, so
    # word statistics describe the storefront rows only.
    from src.registry_lanes import storefront_rows

    reference_df = storefront_rows(reference_df)
    return {_strip_numeric_tokens(normalize_name(name)) for name in reference_df["registered_name"]}


def token_document_frequency(reference_df) -> dict[str, int]:
    """Count, per normalized name token, how many *distinct* registered names contain it.

    Counted over distinct names, not raw rows, so a franchise with many
    locations under one identical registered_name (e.g. 17 "7-Eleven" rows)
    doesn't inflate its own brand token's frequency — that would otherwise
    make a real, distinctive brand word look "generic" purely because it
    has many locations, which is the opposite of what document frequency
    should mean here.

    Store numbers are stripped before dedup for the same reason: real
    multi-location chains commonly format each location's name with an
    embedded store number ("CVS#1842", "CVS/PHARMACY #10415"), which would
    otherwise make every location count as a genuinely distinct name (a DC
    registry check found ~47 real CVS locations this way, enough to push
    "CVS" over the generic-token floor purely from store-number variation,
    not from the word being genuinely common vocabulary).

    Used to tell a genuine recurring brand apart from ordinary vocabulary
    that recurs across many *unrelated* businesses ("LLC", "GROUP",
    "CONSULTING") — see is_generic_token.
    """
    distinct_names = _distinct_names(reference_df)
    counts = DocFreq()
    for name in distinct_names:
        for token in set(name.split()):
            counts[token] = counts.get(token, 0) + 1
    counts.names_hash = names_hash(distinct_names)
    counts.pinned = load_generic_pin(counts.names_hash)
    return counts


GENERIC_PIN_PATH = "data/reference/generic_tokens.json"


class DocFreq(dict):
    """Token -> distinct-name count, plus the registry's pinned generic words.

    ``pinned`` is None unless data/reference/generic_tokens.json was written
    for exactly these names (scripts/pin_generic_tokens.py). When present it
    decides is_generic_token for every word it knows, so a refresh that moves
    a word across GENERIC_TOKEN_MIN_ROWS changes nothing until the pin is
    re-adopted. C030 flipped on one unrelated "TAX" licence without it.
    """

    names_hash: str = ""
    pinned = None


def names_hash(distinct_names) -> str:
    """Digest of the distinct normalized names, the only input word counts read."""
    import hashlib

    return hashlib.sha256("\n".join(sorted(distinct_names)).encode("utf-8")).hexdigest()[:16]


def pin_status(reference_df, path: str | None = None) -> tuple[str, bool]:
    """(names_hash of this registry, whether the pin file was written for it).

    Reads the pin file directly and never warns, so preflights can report the
    status without the stale-pin warning that token_document_frequency emits.
    """
    import json

    digest = names_hash(_distinct_names(reference_df))
    try:
        with open(path or GENERIC_PIN_PATH, encoding="utf-8") as handle:
            pinned = json.load(handle).get("names_hash")
    except FileNotFoundError:
        return digest, False
    return digest, pinned == digest


_PIN_CACHE: dict = {}


class GenericPinStaleWarning(UserWarning):
    """The generic-word pin was written for a different registry, so it is off."""


def load_generic_pin(digest: str, path: str = GENERIC_PIN_PATH):
    """{"known": frozenset, "generic": frozenset} for the registry `digest`, or None.

    On a digest mismatch this returns None and warns. The pinned set is not
    applied to other registries: on a 5-row test fixture it would change 10 of
    15 token statuses, and every fixture registry in the suite would inherit it.
    """
    import json
    import os
    import warnings

    try:
        stamp = os.stat(path).st_mtime_ns
    except FileNotFoundError:
        return None
    if _PIN_CACHE.get("key") != (path, stamp):
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        _PIN_CACHE.update(key=(path, stamp), data=data,
                          pin={"known": frozenset(data["counts"]), "generic": frozenset(data["generic"])})
    pinned_digest = _PIN_CACHE["data"].get("names_hash")
    if pinned_digest == digest:
        return _PIN_CACHE["pin"]
    warnings.warn(
        f"{path} was pinned for names_hash {pinned_digest}, but this registry hashes to "
        f"{digest}, so the generic-word pin is off and the count rule decides generic words. "
        "Re-pin with: PYTHONPATH=. .venv/bin/python scripts/pin_generic_tokens.py "
        "--reference data/reference/dc_businesses.csv --write",
        GenericPinStaleWarning,
        stacklevel=2,
    )
    return None


def token_name_index(reference_df) -> dict[str, frozenset[str]]:
    """Map each normalized name token to the set of distinct registry names containing it.

    Companion to token_document_frequency, built over the exact same distinct,
    numeric-stripped normalized names — so token_document_frequency[token]
    equals len(token_name_index[token]). The per-token counts alone can't tell
    a real multi-word brand made of individually-common words apart from noise:
    "COMPASS" (used by ~18 unrelated businesses) and "COFFEE" (~60+) each clear
    the generic-token floor, so a name match on "Compass Coffee" gets blocked
    even though the pair co-occurs in only a couple of distinct names. This
    index lets is_distinctive_phrase check that *co-occurrence* cheaply, by
    intersecting the per-token name sets, without a fresh registry scan per row.
    """
    distinct_names = {
        _strip_numeric_tokens(normalize_name(name)) for name in reference_df["registered_name"]
    }
    index: dict[str, set[str]] = {}
    for name in distinct_names:
        for token in set(name.split()):
            index.setdefault(token, set()).add(name)
    return {token: frozenset(names) for token, names in index.items()}


def _qualifying_brand_count(
    cooccurrence: frozenset[str], tokens: set[str], doc_freq: dict[str, int]
) -> int:
    """How many distinct brands qualify `tokens` with a word of their own.

    For each registry name containing the whole phrase, take what the name adds
    beyond the phrase and beyond generic vocabulary, then count the distinct
    non-empty results. "Compass Coffee" and "Compass Coffee LLC" add nothing
    (LLC is generic), so they count 0 — one brand, spelled two ways. The nine
    names sharing MEDICAL + SUPPLY add BRIGHTSTAR, LENOX, HAMPSHIRE and
    UNIFORMS, so they count 4 — four different businesses, each staking out its
    own identity in front of a phrase none of them owns.
    """
    qualifiers = set()
    for name in cooccurrence:
        added = {
            token
            for token in name.split()
            if token not in tokens and not is_generic_token(token, doc_freq)
        }
        if added:
            qualifiers.add(frozenset(added))
    return len(qualifiers)


def is_sole_brand_phrase(
    tokens: set[str], name_index: dict[str, frozenset[str]], doc_freq: dict[str, int]
) -> bool:
    """True if `tokens` are a rare combination that belongs to one brand.

    The stricter of this module's two phrase tests, and the one that licenses a
    *resolution*. is_distinctive_phrase asks only whether the combination is
    rare; rarity cannot separate a rare brand from a rare generic category
    ("Smoke Shop", "Escape Room"), which its own docstring has always noted. So
    this adds a structural second test: how many distinct brands qualify the
    phrase with a distinguishing word of their own (see _qualifying_brand_count).
    A brand's registry variants add nothing but corporate boilerplate — "Compass
    Coffee" and "Compass Coffee LLC" are one business — while a category is a
    phrase several businesses each put their own name in front of. Two or more
    such qualifiers means the phrase belongs to none of them, and a complainant
    who typed only the category has not identified a business.

    This is a registry-derived count, not a judgment about what the words mean.
    Measured on the real registry it separates the two kinds cleanly: MEDICAL
    SUPPLY 4, SMOKE SHOP 2, AUTO REPAIR 4, MARKET DELI 11, CONSULTING GROUP 42,
    against 0 for COMPASS COFFEE, GEORGETOWN CUPCAKE and SHAW'S TAVERN.

    Known limitation, measured: an institution whose own affiliates file under
    its name is diluted by them, because a bookstore or a teaching hospital
    looks like a qualifier ("Howard University Bookstore", "MedStar Georgetown
    University Hospital"). Those names lose the rescue here. That is tolerable
    for resolution — the registry really does hold several distinct Howard
    University entities, so which one a complaint means is a human's call — but
    it is why the junk filter in references_known_brand deliberately uses the
    looser is_distinctive_phrase instead.
    """
    if not is_distinctive_phrase(tokens, name_index):
        return False
    name_sets = [name_index[t] for t in tokens]  # all present: is_distinctive_phrase checked
    cooccurrence = frozenset.intersection(*name_sets)
    return _qualifying_brand_count(cooccurrence, tokens, doc_freq) < 2


def is_distinctive_phrase(tokens: set[str], name_index: dict[str, frozenset[str]]) -> bool:
    """True if `tokens` co-occur in few enough distinct registry names to be a distinctive combo.

    Rescues real multi-word brands whose every word is individually generic
    ("Compass Coffee") but whose *combination* is rare. Requires at least two
    tokens — a single token's co-occurrence count is just its own document
    frequency, already handled by is_generic_token — and uses the same
    GENERIC_TOKEN_MIN_ROWS floor: if the tokens appear together in fewer than
    that many distinct names, the combination is treated as brand evidence.
    A truly generic pair ("CONSULTING GROUP") co-occurs widely and stays
    below the bar, so it's correctly still not treated as distinctive.

    A phrase composed entirely of DC neighborhood words ("Ivy City", "Capitol
    Hill") is geographic vocabulary, not brand evidence — any business in
    that area could use the phrase, so rare co-occurrence doesn't make it
    distinctive the way it does for a brand like "Compass Coffee".

    Rarity alone cannot separate a rare *brand* from a rare generic *category*
    ("Smoke Shop", "Escape Room") — that is what is_sole_brand_phrase adds, and
    resolution goes through that one. This looser test survives for the question
    it does answer well: whether the input references *anything* real. A
    complainant who typed a bare category named no single business, but they did
    not type junk either, and references_known_brand uses exactly that
    distinction to keep such a row in REVIEW rather than dropping it to
    NO_MATCH.

    scripts/diagnose_generic_phrases.py enumerates the registry names the
    resolution path's rescue fires on, so the false-positive surface stays
    measurable as the registry refreshes.
    """
    if len(tokens) < 2:
        return False
    if all(t in DC_NEIGHBORHOOD_WORDS for t in tokens):
        return False
    name_sets = [name_index.get(t) for t in tokens]
    if any(s is None for s in name_sets):
        return False  # a token absent from the registry can't co-occur with anything
    cooccurrence = frozenset.intersection(*name_sets)
    return 0 < len(cooccurrence) < GENERIC_TOKEN_MIN_ROWS


def is_generic_token(token: str, doc_freq: dict[str, int]) -> bool:
    """True if `token` is common business vocabulary or a DC place/street name.

    Three signals, because no single one catches everything: legal/business
    suffixes ("LLC", "GROUP") are frequent enough to clear a document-
    frequency floor; a neighborhood name like "GEORGETOWN" is not (it
    recurs about as often as a real 2-3-location brand) — needs the
    explicit DC_NEIGHBORHOOD_WORDS list; and a DC avenue's namesake state
    ("CONNECTICUT", "WISCONSIN") is a real, if less common, case of a real
    business (e.g. "Connecticut Avenue Amoco") naming itself after its own
    street, which can otherwise coincidentally out-rank the actual intended
    business at a nearby address on the same avenue. A generic token isn't
    treated as evidence that two businesses are related.
    """
    if token in DC_NEIGHBORHOOD_WORDS or token in COMMON_NONBRAND_WORDS or token in STATE_NAMES:
        return True
    pinned = getattr(doc_freq, "pinned", None)
    if pinned is not None and token in pinned["known"]:
        return token in pinned["generic"]
    return doc_freq.get(token, 0) >= GENERIC_TOKEN_MIN_ROWS


def classify_match(candidates: list[MatchCandidate], name: str):
    """Classify fuzzy-match candidates into (entity_id, suggested_name, confidence).

    entity_id is None for NO_MATCH/REVIEW-by-tie cases; suggested_name falls
    back to the normalized input when no confident registry match exists, so
    even unmatched rows still get a consistent grouping key downstream.
    """
    if not candidates:
        return None, normalize_name(name), "NO_MATCH"

    top = candidates[0]

    if len(candidates) > 1 and (top.score - candidates[1].score) < TIE_SCORE_GAP and top.score >= MEDIUM_SCORE_THRESHOLD:
        return None, normalize_name(name), "REVIEW"

    if top.score >= HIGH_SCORE_THRESHOLD:
        return top.entity_id, top.registered_name, "HIGH"

    if top.score >= MEDIUM_SCORE_THRESHOLD:
        return top.entity_id, top.registered_name, "MEDIUM"

    return None, normalize_name(name), "NO_MATCH"


def names_residential_rental(name: str) -> bool:
    """True if `name` names a residential rental premises — the category the registry excludes.

    The registry is built by dropping every `Housing: Residential` /
    `Housing: Transient` licence (see `RESIDENTIAL_RENTAL_WORDS` in
    src/config.py and `data/reference/SOURCE.md`), so a complaint about an
    apartment, a tenancy or a landlord has no registry row *by construction*.
    That is a different fact from "the fuzzy scorer found nothing", and this
    predicate is the only thing that tells the two apart.

    A predicate on the entered name alone. It deliberately does **not** consult
    the address: `APT`/`UNIT` designators are refuted as a scope signal —
    758 of the 18,048 registry rows (4.2%) are businesses registered at an
    `APT` address, home-based business being a large legitimate category
    (measured for scoreboard row 26, route (d)).

    Says nothing on its own about the outcome. It reports what the *name*
    claims; whether the registry's silence about that name should be read as
    "excluded by scope" depends on the row having exhausted every resolution
    path, which is the caller's business. src/pipeline.py consumes it only at
    the stage-5 junk floor, where the row is already unresolved and already
    not an exact registry identity.

    Amended at scoreboard row 28: this paragraph used to say the caller had
    also established the row was "without a co-located lead". That is no
    longer true, and the change is the whole point of row 28 -- under
    principle (b) a co-located lead is *not* a reason to hold the floor off
    when this predicate fires, because a registry-excluded subject has no
    correct registry answer, so the neighbour is guaranteed wrong rather than
    merely unproven. The floor now reads `not address_lead OR
    names_residential_rental(...)`. Nothing about this predicate changed.

    Tokenized by `name_tokens`, not by `normalize_name(...).split()`. The
    vocabulary is matched by string equality, and edge punctuation used to
    break that equality without leaving a trace: "(my landlord)" produced the
    token "LANDLORD)" and the predicate answered False, while the same phrase
    written with a comma answered True. The word list is unchanged; only the
    tokenization the list is matched against is.
    """
    return bool(RESIDENTIAL_RENTAL_WORDS & set(name_tokens(name)))
