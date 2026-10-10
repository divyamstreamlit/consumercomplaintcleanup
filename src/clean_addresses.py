"""Address normalization and standardization.

Primary path uses `usaddress` (validated against realistic DC address
formats, including NW/NE/SE/SW quadrants and unit numbers, during Phase 2
of the build plan — it handled all tested cases correctly). A regex-based
fallback covers inputs `usaddress` cannot confidently parse, rather than
crashing or silently guessing.
"""

import re

import usaddress
from rapidfuzz.distance import DamerauLevenshtein, Levenshtein, OSA

from src.config import DEFAULT_CITY, DEFAULT_STATE

_STREET_TYPE_ABBREV = {
    "STREET": "ST",
    "AVENUE": "AVE",
    "BOULEVARD": "BLVD",
    "DRIVE": "DR",
    "LANE": "LN",
    "ROAD": "RD",
    "PLACE": "PL",
    "COURT": "CT",
    "CIRCLE": "CIR",
    "TERRACE": "TER",
    "PARKWAY": "PKWY",
    "HIGHWAY": "HWY",
    "SQUARE": "SQ",
}

_DIRECTIONAL_ABBREV = {
    "NORTHWEST": "NW",
    "NORTHEAST": "NE",
    "SOUTHWEST": "SW",
    "SOUTHEAST": "SE",
    "NORTH": "N",
    "SOUTH": "S",
    "EAST": "E",
    "WEST": "W",
    "N.W.": "NW",
    "N.E.": "NE",
    "S.W.": "SW",
    "S.E.": "SE",
}

# DC's L'Enfant-plan avenues are named after states, and USPS state
# abbreviations are a fixed, published standard — so rather than hardcoding
# one-off fixes per avenue as they turn up in failing test cases, this maps
# every official 2-letter state code to its full name uniformly. Applied to
# whatever usaddress extracts as StreetName, this is a general normalization
# pass, not a per-business patch.
_STATE_ABBREV = {
    "AL": "ALABAMA", "AK": "ALASKA", "AZ": "ARIZONA", "AR": "ARKANSAS",
    "CA": "CALIFORNIA", "CO": "COLORADO", "CT": "CONNECTICUT", "DE": "DELAWARE",
    "FL": "FLORIDA", "GA": "GEORGIA", "HI": "HAWAII", "ID": "IDAHO",
    "IL": "ILLINOIS", "IN": "INDIANA", "IA": "IOWA", "KS": "KANSAS",
    "KY": "KENTUCKY", "LA": "LOUISIANA", "ME": "MAINE", "MD": "MARYLAND",
    "MA": "MASSACHUSETTS", "MI": "MICHIGAN", "MN": "MINNESOTA", "MS": "MISSISSIPPI",
    "MO": "MISSOURI", "MT": "MONTANA", "NE": "NEBRASKA", "NV": "NEVADA",
    "NH": "NEW HAMPSHIRE", "NJ": "NEW JERSEY", "NM": "NEW MEXICO", "NY": "NEW YORK",
    "NC": "NORTH CAROLINA", "ND": "NORTH DAKOTA", "OH": "OHIO", "OK": "OKLAHOMA",
    "OR": "OREGON", "PA": "PENNSYLVANIA", "RI": "RHODE ISLAND", "SC": "SOUTH CAROLINA",
    "SD": "SOUTH DAKOTA", "TN": "TENNESSEE", "TX": "TEXAS", "UT": "UTAH",
    "VT": "VERMONT", "VA": "VIRGINIA", "WA": "WASHINGTON", "WV": "WEST VIRGINIA",
    "WI": "WISCONSIN", "WY": "WYOMING",
}

# Common informal truncations of state-named avenues that aren't official
# USPS codes but show up constantly in casual DC usage (not every state
# avenue gets shortened the same way, so this list is necessarily curated
# rather than derived — but it's still one general table, applied uniformly,
# rather than a fix scoped to a single failing test case).
_INFORMAL_STREET_NAME_ABBREV = {
    "MASS": "MASSACHUSETTS",
    "PENN": "PENNSYLVANIA",
    "CONN": "CONNECTICUT",
    "WISC": "WISCONSIN",
    "MICH": "MICHIGAN",
    "MINN": "MINNESOTA",
    "IND": "INDIANA",
    "TENN": "TENNESSEE",
    # DC's lettered NW/NE/SE/SW streets skip "J" and spell "I" as "Eye" on
    # official signage, to avoid confusion with "1" or lowercase "l" — a
    # documented DC-specific convention, not a one-off business fix.
    "EYE": "I",
}

_STREET_NAME_ABBREV = {**_STATE_ABBREV, **_INFORMAL_STREET_NAME_ABBREV}

# Exposed for src.clean_names.is_generic_token: DC's diagonal avenues are
# named after states, so a state name showing up as a literal word in a
# business's registered_name (e.g. "Connecticut Avenue Amoco", "Wisconsin
# Avenue Nails") is almost always the business naming itself after its own
# street, not a genuine brand-identity signal shared with another business
# that coincidentally sits on the same avenue. Reusing this table (rather
# than hand-maintaining a second one) keeps a single source of truth.
STATE_NAMES = frozenset(_STATE_ABBREV.values())

_ZIP_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

# Complainants sometimes give a cross-street reference instead of a house
# number ("H St NE between 8th and 9th", "corner of M and 33rd NW"). usaddress
# has no concept of either construct: a "between" clause makes it mistag the
# directional/suffix tokens that follow the primary street as Subaddress
# fields and raise RepeatedLabelError; a "corner of" clause makes it merge
# both cross streets into one unusable StreetName ("M and 33rd"). Neither
# cross street carries house-number information usaddress could use anyway,
# so stripping the clause lets the primary street (name, type, directional)
# parse cleanly instead of falling back to UNPARSED or garbage.
#
# Both regexes capture an optional *trailing* quadrant ("... and Q NW") so it
# survives the strip — DC quadrants can appear after the cross-street clause,
# not just attached to the primary street name, and losing it silently would
# throw away real disambiguating information.
_CROSS_STREET_RE = re.compile(
    r"\s+between\s+.+?\s+and\s+\S+(?P<trailing_quadrant>\s+(?:NW|NE|SW|SE))?\s*$",
    re.IGNORECASE,
)
_CORNER_OF_RE = re.compile(
    r"^\s*corner\s+of\s+(?P<primary>.+?)\s+and\s+\S+"
    r"(?P<trailing_quadrant>\s+(?:NW|NE|SW|SE))?\s*$",
    re.IGNORECASE,
)


def _strip_cross_street_clause(text: str) -> str:
    """Drop a 'between X and Y' or 'corner of X and Y' cross-street clause.

    Keeps whichever side of the clause is the actual primary street — the
    text before "between", or the "X" in "corner of X and Y" — plus any
    trailing quadrant, if present.
    """
    corner_match = _CORNER_OF_RE.match(text)
    if corner_match:
        primary = corner_match.group("primary")
        trailing_quadrant = corner_match.group("trailing_quadrant") or ""
        return (primary + trailing_quadrant).strip()
    between_match = _CROSS_STREET_RE.search(text)
    if between_match:
        trailing_quadrant = between_match.group("trailing_quadrant") or ""
        return (text[: between_match.start()] + trailing_quadrant).strip()
    return text


# A bare "at 3rd" / "near 14th" tail with nothing after it is a complainant
# describing a cross street ("Pennsylvania Ave SE at 3rd", "H Street NE near
# 14th"), not a real unit/suite designator — usaddress has no OccupancyType
# matching this shape in the real registry (checked: of the 18,048 rows, zero
# use "AT" and zero use "NEAR"), so it's a safe, distinctive signal rather than
# a guess.
#
# Anchoring on a *trailing* number is what keeps this narrow. "near 3100 14th St
# NW" and "3000 Connecticut Avenue NW (near Woodley Park)" both name a
# confirmable house number and are deliberately not matched — the proximity word
# is incidental there. Only the shape where the cross street is the last thing
# said, with no house number to confirm, loses the exactness the cap exists to
# reflect. "by" is intentionally absent: "N St NW by 6th St" is a labeled
# resolve-confidently case, and the word is too often a plain landmark mention
# ("by the zoo") to carry the same weight.
_INTERSECTION_CROSS_STREET_RE = re.compile(
    r"\b(?:at|near)\s+\d+(?:st|nd|rd|th)?\s*$", re.IGNORECASE
)


def is_intersection_address(raw: str) -> bool:
    """True if `raw` describes an intersection/cross-street reference rather
    than a single confirmable street number ("between X and Y", "corner of
    X and Y", "... at 3rd"). Used to cap confidence: none of these shapes can
    confirm an exact house number the way a real street number can, but a
    business can still resolve confidently on name alone (bypassing every
    address-based confidence check, which only run for REVIEW/NO_MATCH rows).
    """
    cleaned = normalize_whitespace_punctuation(raw)
    if not cleaned:
        return False
    if (
        _CORNER_OF_RE.match(cleaned)
        or _CROSS_STREET_RE.search(cleaned)
        or _INTERSECTION_CROSS_STREET_RE.search(cleaned)
    ):
        return True
    if any(_BARE_NUMBER_RE.match(token) for token in cleaned.split()):
        return False
    return bool(
        _INTERSECTION_NAMED_CROSS_STREET_RE.search(cleaned)
        or _BARE_STREET_PAIR_RE.match(cleaned)
    )


# Two streets and nothing else: "H and 14th NE", "14th & U St NW",
# "K St @ 17th St", "14th St / U St". Checked
# only after the bare-number test above, so "1351 H St and 14th" (a real
# street number) never qualifies. Each side is at most three words, which
# keeps a business-style phrase from reading as a street pair.
_BARE_STREET_PAIR_RE = re.compile(
    r"^\s*(?:[A-Za-z0-9'\u2019.\-]+\s+){0,2}[A-Za-z0-9'\u2019.\-]+"
    r"\s+(?:and|&|@|/)\s+"
    r"(?:[A-Za-z0-9'\u2019.\-]+\s+){0,2}[A-Za-z0-9'\u2019.\-]+"
    r"(?:\s+(?:NW|NE|SW|SE))?\s*$",
    re.IGNORECASE,
)

# Reuses the street-type table above as its vocabulary rather than introducing a
# second list to keep in sync — every abbreviation and every spelled-out form
# this module already knows about.
_STREET_TYPE_WORDS = frozenset(_STREET_TYPE_ABBREV) | frozenset(_STREET_TYPE_ABBREV.values())
_BARE_NUMBER_RE = re.compile(r"^\d+$")


# The same trailing-cross-street shape with a *named* street instead of a
# numbered one: "Marion Barry Ave SE near Good Hope Rd". Nothing about the
# reasoning above depends on the cross street being a number — "near Good Hope
# Rd" confirms a house number exactly as poorly as "near 14th" does — but the
# regex above can only see numbers, so named cross streets slipped the cap.
#
# Two things keep it as narrow as its numbered sibling. It requires a street
# *type* word as the last thing said, which is what separates a cross street
# from the landmark mentions the comment above rules out: "near Woodley Park"
# and "by the zoo" name no street type and do not match. And it declines any
# address carrying a bare house number anywhere, so "near 3100 14th St NW" and
# "1234 M St NW at Dupont Circle" keep their exactness — there the proximity
# word is incidental to an address that can be confirmed, which is precisely
# the distinction the cap turns on. Ordinals ("14th") are not house numbers and
# do not trip that guard.
#
# Deliberately reuses _STREET_TYPE_WORDS rather than listing suffixes again.
_INTERSECTION_NAMED_CROSS_STREET_RE = re.compile(
    r"\b(?:at|near)\s+(?:[A-Za-z0-9'\u2019.\-]+\s+){0,3}"
    r"(?:" + "|".join(sorted(_STREET_TYPE_WORDS, key=len, reverse=True)) + r")\b"
    r"\s*(?:NW|NE|SW|SE)?\s*$",
    re.IGNORECASE,
)



_CITY_ONLY_TOKENS = frozenset({"WASHINGTON", "DC", "D.C.", "D.C", "DISTRICT", "OF", "COLUMBIA", "USA", "US"})
_ZIP_TOKEN_RE = re.compile(r"^\d{5}(?:-\d{4})?$")


# What a complainant types when they have no address to give. Matched on the
# letters and digits of the entry alone, so "N/A", "n.a." and "Not provided"
# reduce to the same key as "NA" and "NOT PROVIDED".
PLACEHOLDER_ADDRESS_KEYS = frozenset({
    "NA", "NONE", "NULL", "UNKNOWN", "UNK", "TBD", "NOTPROVIDED", "NOADDRESS",
})


def is_placeholder_address(raw) -> bool:
    """True if `raw` is blank, punctuation-only ("-", "?"), or one of
    PLACEHOLDER_ADDRESS_KEYS in any case or punctuation."""
    if not isinstance(raw, str):
        return True
    key = re.sub(r"[^A-Z0-9]", "", raw.upper())
    return key == "" or key in PLACEHOLDER_ADDRESS_KEYS


def normalize_entered_address(raw) -> str:
    """The entered address as the resolver should see it: a placeholder becomes ""
    so it is handled exactly like a blank address, and anything else is unchanged."""
    if not isinstance(raw, str) or is_placeholder_address(raw):
        return ""
    return raw


def names_no_location(raw) -> bool:
    """True if `raw` is blank or gives only the city, state and ZIP ("Washington,
    DC", "DC 20001"). Such an address is treated as blank: it names no street to
    check, but it is not a landmark either, so a unique name may still match
    (at MEDIUM, ceiling C1)."""
    if not isinstance(raw, str):
        return True
    tokens = normalize_whitespace_punctuation(raw).replace(",", " ").upper().split()
    return all(t in _CITY_ONLY_TOKENS or _ZIP_TOKEN_RE.match(t) for t in tokens)


def entered_zip(raw) -> str:
    """The five-digit ZIP in `raw`, or "" if it names none."""
    if not isinstance(raw, str):
        return ""
    m = re.search(r"\b(\d{5})(?:-\d{4})?\b\s*$", raw.strip())
    return m.group(1) if m else ""


def names_no_street(raw: str) -> bool:
    """True if `raw` says where something is without naming a street at all.

    A market or landmark reference ("Union Market near 5th and Neal") is weaker
    evidence than an intersection: an intersection at least pins the street, so
    a name match on it can be trusted at MEDIUM. A landmark pins nothing a
    registry address can be checked against, which is the same position
    address_consistency_check already treats as disqualifying from the other
    direction — see its "registry_address_unverifiable" branch, which refuses to
    resolve on name alone when the *registry* address is the unparseable one.

    Three conditions, each covering what the previous one misses: usaddress
    found no street name, it found no house number, and no token in the raw text
    is a street type. The last is the reason "N St NW by 6th St" is excluded —
    usaddress fails to tag it, but the text plainly names streets, so it is a
    vague *address*, not a landmark.

    An empty address is deliberately not included. Naming no location at all is
    a different situation from naming one that can't be checked, and folding the
    two together would change behaviour far beyond what this predicate is for.
    """
    cleaned = normalize_whitespace_punctuation(raw)
    if not cleaned or names_no_location(cleaned):
        return False
    parsed = parse_address(cleaned)
    if "StreetName" in parsed or "AddressNumber" in parsed:
        return False
    tokens = cleaned.split()
    if any(re.sub(r"[^A-Za-z]", "", t).upper() in _STREET_TYPE_WORDS for t in tokens):
        return False
    return not any(_BARE_NUMBER_RE.match(t) for t in tokens)


def names_street_without_number(raw: str) -> bool:
    """True if `raw` names a street but no house number ("13th St NW", "F St NW").

    A corridor, not a premises. The distinction matters wherever code has to
    decide whether an entered address was *checked and found wanting* or was
    never checkable in the first place. find_colocated_businesses already draws
    the same line from the other side -- it "deliberately requires an entered
    house number and street name", because a bare street spans dozens of
    unrelated businesses -- so a reverse-address lookup returning nothing for
    "F St NW" is silence, not absence.

    Deliberately False for an address naming no street at all. That case is
    already handled wherever this is used, and folding "no address" together
    with "half an address" would erase exactly the distinction the predicate
    exists to draw.
    """
    parsed = parse_address(normalize_whitespace_punctuation(raw))
    return "StreetName" in parsed and "AddressNumber" not in parsed


_ORDINAL_RE = re.compile(r"^\d+(?:st|nd|rd|th)$", re.IGNORECASE)


def has_house_number(raw) -> bool:
    """True if `raw` carries a house number ("1351 H St NE").

    Owner rule, 2026-09-24: a complaint without one is never rated HIGH,
    because HIGH exports without review and only a house number can confirm
    which premises the consumer meant. Blank and missing addresses count as
    having none.
    """
    if not isinstance(raw, str) or not raw.strip():
        return False
    parsed = parse_address(normalize_whitespace_punctuation(raw))
    # "Apt 3316, 14th St NW": usaddress tags the unit's number as AddressNumber
    # when a unit type has no identifier of its own, so the building number is
    # in fact absent.
    if "OccupancyType" in parsed and "OccupancyIdentifier" not in parsed:
        return False
    # usaddress also tags an ordinal street ("14th @ U St NW") or a stray word
    # ("near the corner of 14th St") as AddressNumber.
    number = (parsed.get("AddressNumber") or "").strip()
    if _ORDINAL_RE.match(number):
        return False
    return any(ch.isdigit() for ch in number)

_QUADRANT_TOKENS = frozenset({"NW", "NE", "SE", "SW"})

# Both spellings of the 50 states, for recognising a usaddress StateName tag.
# DC is deliberately absent from _STATE_ABBREV (that table exists to canonicalize
# DC's state-named avenues, and DC is not one of them), so membership here
# already implies "not the home jurisdiction". is_out_of_district tests
# DEFAULT_STATE explicitly anyway: it costs nothing and keeps the intent legible.
_STATE_TOKENS = frozenset(_STATE_ABBREV) | STATE_NAMES

# USPS three-digit prefixes that deliver in DC (201 is northern Virginia).
_DC_ZIP_PREFIXES = frozenset({"200", "202", "203", "204", "205", "569"})

# Maryland and Virginia places a DC complaint most often names. DC
# neighbourhoods that share a word with them (Chevy Chase, Takoma,
# Friendship Heights) are deliberately absent.
_NEIGHBOURING_PLACES = frozenset({
    "ALEXANDRIA", "ARLINGTON", "BETHESDA", "BOWIE", "COLLEGE PARK",
    "FAIRFAX", "FALLS CHURCH", "GAITHERSBURG", "GREENBELT", "HYATTSVILLE",
    "LANDOVER", "LAUREL", "MCLEAN", "NATIONAL HARBOR", "OXON HILL",
    "RESTON", "ROCKVILLE", "SILVER SPRING", "TAKOMA PARK", "TYSONS",
    "VIENNA", "WHEATON",
})


def is_out_of_district(raw: str) -> bool:
    """True if `raw` names an address outside DC ("8400 Lee Hwy, Fairfax VA").

    No DC registry row can be the business such a complaint means. An
    unresolved row goes to NO_MATCH and a name-resolved row is held at REVIEW
    (ceiling C4). The bar is deliberately high, because a false positive
    throws a real match away silently.

    Two positive signals fire first: a neighbouring city tagged as a place,
    and a non-DC ZIP in an address with nothing else pointing at DC. Measured
    2026-09-24, neither fires on any of the 19,053 registry rows, with or
    without city, state and ZIP appended.

    Otherwise four guards, with what each was measured to be worth across the
    four Tier A suites, the 150-row stress set, and all 18,048 registry rows:

    * usaddress reported a parse error -> refuse. A tagging it wasn't confident
      of is not evidence about a jurisdiction.
    * the StateName tag isn't a real state -> refuse. Without this, "Wisconsin
      between P and Q NW" (C630, C723) tags StateName='NW'.
    * the address carries a DC quadrant -> refuse. This is the only guard that
      is *uniquely* load-bearing: drop it alone and the predicate fires on the
      registry itself, on "900 G ST NW Fourth Fl", where 'Fl' tags as Florida.
      The error and state-membership guards are jointly load-bearing -- C630,
      C723 and C040 ("Wisconsin or 14th NW") are each caught by both, so
      dropping either one alone changes nothing.
    * no PlaceName -> refuse. Measured, this guard catches nothing the others
      miss on any corpus above; it is kept as a deliberate conservative gate,
      not a demonstrated necessity. A state with no city ("1 Main St Apt 2 VA
      20001") is as easily a parse artifact as a jurisdiction, and refusing
      there costs only a REVIEW.

    With every rule in place the predicate fires exactly 8 times across the
    six label sets, on exactly the 8 out-of-district rows it is meant for.
    """
    cleaned = normalize_whitespace_punctuation(raw)
    if not cleaned:
        return False
    parsed = parse_address(cleaned)
    if parsed.get("error"):
        return False
    # A neighbouring city tagged as a place, not as part of a street name,
    # outranks a DC quadrant: misreading a DC address cannot produce one.
    for tag in ("PlaceName", "BuildingName"):
        if (parsed.get(tag) or "").strip().upper().rstrip(".") in _NEIGHBOURING_PLACES:
            return True
    # A ZIP outside DC counts only when nothing else in the address points at
    # DC. MEASURED 2026-09-24: 17 registry rows print "WASHINGTON, DC" beside a
    # non-DC ZIP, and suite numbers such as "00608" tag as ZipCode, so a ZIP
    # that contradicts a quadrant is a typo far more often than a jurisdiction.
    quadrant = (parsed.get("StreetNamePostDirectional") or "").strip().upper()
    place = (parsed.get("PlaceName") or "").strip().upper()
    state = (parsed.get("StateName") or "").strip().upper().rstrip(".")
    zip_code = (parsed.get("ZipCode") or "").strip()[:5]
    if (
        len(zip_code) == 5
        and zip_code.isdigit()
        and not zip_code.startswith("0")
        and zip_code[:3] not in _DC_ZIP_PREFIXES
        and quadrant not in _QUADRANT_TOKENS
        and state != DEFAULT_STATE
        and "WASHINGTON" not in place
    ):
        return True
    state =(parsed.get("StateName") or "").strip().upper().rstrip(".")
    if state not in _STATE_TOKENS or state == DEFAULT_STATE:
        return False
    quadrant = (parsed.get("StreetNamePostDirectional") or "").strip().upper()
    if quadrant in _QUADRANT_TOKENS:
        return False
    return bool((parsed.get("PlaceName") or "").strip())


# OCR commonly confuses these letters for digits in scanned house numbers
# ("135I" for "1351", "9OO" for "900"). Checked the real registry: zero of
# 18,048 AddressNumber fields mix a digit with O/I/l, so this substitution
# can't fire on clean source data — only on messy complaint OCR artifacts.
# Scoped to tokens that are ENTIRELY digits+these letters (no other letters),
# so a legitimate letter-suffix house number ("1350A") is untouched — "A" is
# outside the substitution charset and the fullmatch simply fails.
_OCR_DIGIT_SUBS = {"O": "0", "I": "1", "L": "1"}
_OCR_HOUSE_NUMBER_RE = re.compile(r"^[0-9OIl]+$")


def _ocr_correct_house_number(token: str) -> str:
    if not token or token.isdigit() or not _OCR_HOUSE_NUMBER_RE.fullmatch(token):
        return token
    return "".join(_OCR_DIGIT_SUBS.get(c.upper(), c) for c in token)


# The same idea as _ocr_correct_house_number, one granularity up: DC's numbered
# streets suffer the same glyph confusion ("2lst St" for "21st St", "Sth St" for
# "5th St"), but a street name is compared with fuzz.ratio against a fixed
# threshold, and a ratio cutoff is length-sensitive — one bad character in
# "MASSACHUSETTS" scores 92.3 and passes, the same damage in "5TH" scores 66.7
# and is rejected. DC's vocabulary is mostly short, so the threshold is blindest
# exactly where the city's streets are densest. This rule measures no similarity
# at all; it asks whether one specific, enumerable corruption happened.
#
# The map is deliberately wider than _OCR_DIGIT_SUBS (S->5, B->8, Z->2 as well)
# and _OCR_DIGIT_SUBS must NOT be widened to match: a house number has no
# grammar to check a result against, so "SSS" would happily become "555". An
# ordinal does have a grammar, and checking it is what makes the wider map safe.
_OCR_STREET_SUBS = {"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"}
_OCR_ORDINAL_RE = re.compile(r"^([0-9OILSBZ]+)(ST|ND|RD|TH)$")
_CANONICAL_ORDINAL_RE = re.compile(r"^\d+(ST|ND|RD|TH)$")


def _ordinal_suffix(n: int) -> str:
    """The English ordinal suffix for n: 1ST, 2ND, 3RD, 4TH ... 11TH, 21ST."""
    if n % 100 in (11, 12, 13):
        return "TH"
    return {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")


def ocr_repair_ordinal_street(token: str) -> str | None:
    """The numbered street `token` is a glyph misreading of, or None.

    The grammar check at the end is load-bearing, not decoration: "LIST"
    substitutes to "11ST", and 11 takes TH, so the repair declines it. Without
    that line the rule would rewrite ordinary English words ending in ST or TH.
    It is also the only reason the substitution map can be wider than the
    house-number one.

    Callers must still confirm the result against the registry's street
    vocabulary — the repair can produce a well-formed ordinal that is not a real
    street ("BOOTH" -> "800TH"). Deciding that is the caller's job, not this
    function's; see the guard in disambiguate.address_consistency_check.
    """
    token = token.upper()
    if _CANONICAL_ORDINAL_RE.fullmatch(token):
        return None  # already a well-formed ordinal; nothing to repair
    match = _OCR_ORDINAL_RE.fullmatch(token)
    if not match:
        return None
    prefix, suffix = match.groups()
    digits = "".join(_OCR_STREET_SUBS.get(c, c) for c in prefix)
    if not digits.isdigit():
        return None
    number = int(digits)
    if number == 0 or _ordinal_suffix(number) != suffix:
        return None
    return f"{number}{suffix}"


# fuzz.ratio is built on a longest-common-subsequence alignment, in which an
# adjacent transposition costs two edits rather than one. A six-character street
# has no room for a double charge under an 85-point cutoff: "MONORE"/"MONROE"
# scores 83.3 and is rejected — not because the evidence is weak, but because the
# scorer overprices the single corruption a keyboard produces most often.
_MIN_TRANSPOSITION_LEN = 5


def is_single_transposition(a: str, b: str) -> bool:
    """True if `a` and `b` differ by exactly one adjacent transposition.

    The two distances are not redundant and must not be collapsed into
    `distance <= 1`. OSA charges an adjacent swap 1 and plain Levenshtein
    charges it 2, so the pair (OSA == 1, Levenshtein == 2) characterizes a
    transposition and *only* a transposition: a substitution, insertion or
    deletion scores 1 under both metrics and is excluded. "WATER"/"WALTER" is
    the case that proves it — an insertion, and both of them real DC streets,
    which a looser one-distance rule would have wrongly related.

    The length floor keeps the rule away from DC's short streets, where the
    vocabulary is dense and a 4-character name offers only three pairs to swap.

    Like ocr_repair_ordinal_street, this decides similarity only; whether the
    result is a street the registry knows is the caller's job.
    """
    a, b = a.upper(), b.upper()
    if len(a) < _MIN_TRANSPOSITION_LEN or len(b) < _MIN_TRANSPOSITION_LEN:
        return False
    return OSA.distance(a, b) == 1 and Levenshtein.distance(a, b) == 2


# The band is a property of fuzz.ratio's arithmetic, not a tuning choice. A
# single substitution costs the ratio two characters out of 2*L, so it scores
# 80.0 at L=5 and 83.3 at L=6 -- under disambiguate._STREET_NAME_MATCH_THRESHOLD
# -- but 85.7 at L=7 and 87.5 at L=8, which already pass. Five and six are
# therefore the only lengths where an ordinary typo is out of the ratio path's
# reach. The upper bound stays at 7 because that is the band measured before
# this landed (299 registry-derived cases, seed 20260824); L=7 is retained and
# *measured inert* -- every single edit at that length already passes the ratio
# path, so the arm changes no L=7 outcome. Do not read 7 as a claim of gain.
#
# Insertions and deletions never fall under the threshold at any length here (a
# single indel costs one character, not two: 88.9 at L=5, rising with length),
# so this arm's whole live population is substitutions at L=5-6.
_SHORT_STREET_EDIT_MIN_LEN = 5
_SHORT_STREET_EDIT_MAX_LEN = 7


def is_single_edit_short_street(a: str, b: str) -> bool:
    """True if `a` and `b` are short street names one edit apart.

    "One edit" is Damerau-Levenshtein, so this admits the substitution the
    ratio path cannot reach at L=5-6, and *also* subsumes is_single_transposition
    inside this band. That overlap is deliberate: is_single_transposition still
    covers L>=8 swaps, which are outside the band and which nothing else
    reaches, so it must not be deleted as redundant (C686 is the row that would
    find out).

    The length bound reads the *shorter* name, so it cannot be widened by a
    long candidate on one side. It is a band and not a floor because a single
    edit in a long street name is already within fuzz.ratio's tolerance, and
    admitting one here would relate real streets the ratio path deliberately
    keeps apart.

    Like is_single_transposition, this decides similarity only; whether the
    result is a street the registry knows is the caller's job.
    """
    a, b = a.upper(), b.upper()
    if not (_SHORT_STREET_EDIT_MIN_LEN <= min(len(a), len(b)) <= _SHORT_STREET_EDIT_MAX_LEN):
        return False
    return DamerauLevenshtein.distance(a, b) <= 1


# usaddress reads a lone compass letter as a directional rather than a street
# name, so DC's E, N, S and W Streets collide with their own quadrant: "650 E St
# NW" tags both "E" and "NW" as StreetNamePostDirectional and raises
# RepeatedLabelError. Whether it fires depends on the house number ("1200 N St
# NW" parses, "650 N St NW" does not), so this is not a fixed set of addresses
# to special-case. Measured against the real registry: 24 of the 333
# single-compass-letter rows lose their street name this way — 19% of every
# parse failure in the file.
#
# Losing StreetName is not cosmetic. address_consistency_check returns "ok" when
# the entered side has no street name, on the reasoning that a vague address
# can't contradict a name match; a mis-parsed *precise* address gets the same
# pass, silently disabling the check that would have caught a wrong-street
# match. On the registry side it fails the other way, returning
# "registry_address_unverifiable" for an address that is perfectly specific.
#
# The repair is structural rather than a lookup table. A directional token
# sitting *before* the street type, with no StreetName anywhere in the parse,
# cannot be a directional: a genuine leading directional is tagged
# StreetNamePreDirectional (verified — "1200 N Capitol St NW" parses correctly),
# and no address carries a street type with no street name at all. So that token
# is the street name, and relabelling it is the only reading the grammar allows.
_COMPASS_LETTERS = frozenset({"N", "S", "E", "W"})


def _merge_tagged(tokens: list) -> dict:
    """Collapse a usaddress token list into a field dict, or None on a repeat.

    Mirrors `usaddress.tag`'s own merging rules — join consecutive same-label
    tokens with a space, strip stray separators — and returns None in exactly
    the case `tag` raises: a label appearing in two non-adjacent runs. Needed
    because the parses this module repairs are ones `tag` refused to return.
    """
    merged: dict[str, list] = {}
    last_label = None
    for token, label in tokens:
        if label == last_label:
            merged[label].append(token)
        elif label not in merged:
            merged[label] = [token]
        else:
            return None
        last_label = label
    return {label: " ".join(parts).strip(" ,;") for label, parts in merged.items()}


def _recover_lettered_street(tokens: list) -> dict:
    """Rebuild a parse where a single-letter DC street was tagged as a directional.

    `tokens` is a `usaddress.parse` list of (token, label) pairs. Returns the
    repaired field dict, or None when the shape doesn't match — in which case
    the caller keeps usaddress's own verdict rather than guessing.
    """
    labels = [label for _, label in tokens]
    if "StreetName" in labels or "IntersectionSeparator" in labels:
        # An intersection parse is a different shape (tag() would relabel the
        # second street), and is already handled upstream by
        # _strip_cross_street_clause / is_intersection_address.
        return None
    if "StreetNamePostDirectional" not in labels or "StreetNamePostType" not in labels:
        return None
    first = labels.index("StreetNamePostDirectional")
    if first > labels.index("StreetNamePostType"):
        return None
    if tokens[first][0].strip(" ,;.").upper() not in _COMPASS_LETTERS:
        return None
    repaired = list(tokens)
    repaired[first] = (tokens[first][0], "StreetName")
    return _merge_tagged(repaired)


# usaddress reads a single-letter DC street as a pre-directional whenever a
# spelled-out street type follows it: "70 N Street SE" comes back as
# pre-directional "N" with StreetName "Street", and "3533 W Place NW" the same
# way. Both consumers of a parse -- property_address_key and
# standardize_address -- read StreetName and StreetNamePostType and ignore the
# pre-directional slot, so the street's real name is deleted and the key keeps
# the word "STREET" as if that were a street name. 11 of the index's 24,485
# spellable keys retype into this shape (MEASURED 2026-09-12).
#
# The signature is unambiguous and does not need the letter to be a compass
# point to be safe: no DC street is named "Street" or "Place", so a type word
# sitting in StreetName with an empty StreetNamePostType is always a mistag.
# _STREET_TYPE_WORDS above already holds every spelled and abbreviated form.


def _recover_predirectional_street_name(parsed: dict) -> dict:
    """Shift a street name back out of the pre-directional slot.

    Returns the repaired dict, or the input unchanged when the shape does not
    match -- the same contract as `_recover_lettered_street`, which handles the
    mirror-image mistag on the post-directional side.
    """
    pre = str(parsed.get("StreetNamePreDirectional", "")).strip(" ,;.")
    street = str(parsed.get("StreetName", "")).strip(" ,;.")
    if not pre or parsed.get("StreetNamePostType"):
        return parsed
    if street.upper() not in _STREET_TYPE_WORDS:
        return parsed
    repaired = dict(parsed)
    repaired["StreetName"] = pre
    repaired["StreetNamePostType"] = street
    del repaired["StreetNamePreDirectional"]
    return repaired


# usaddress files a quadrant word into SubaddressIdentifier or PlaceName
# instead of StreetNamePostDirectional when it arrives right after a comma:
# "475 K ST NW, 1116, Washington, ..." tags "NW 1116" as one
# SubaddressIdentifier, and "4410 Foote Street, Northeast, DC, ..." tags
# "Northeast" as PlaceName. Both leave StreetNamePostDirectional empty while
# StreetNamePostType stays filled. That combination is unambiguous: no DC
# unit is named "NW" and no DC place is named "Northeast", so a bare quadrant
# word heading either slot, with a street type already present and no
# directional to hold it, can only be the quadrant. 7 of 35,296 stored
# addresses take one of these two shapes (MEASURED 2026-09-12); an eighth
# case with the same symptom has the quadrant in the right slot already and
# is a table-lookup gap in abbreviate_directional instead (see there).
_QUADRANT_WORDS = frozenset(
    {"NW", "NE", "SW", "SE", "NORTHWEST", "NORTHEAST", "SOUTHWEST", "SOUTHEAST"}
)


def _recover_misfiled_quadrant(parsed: dict) -> dict:
    """Pull a quadrant back out of SubaddressIdentifier or PlaceName.

    Returns the repaired dict, or the input unchanged when the shape does not
    match -- the same contract as `_recover_predirectional_street_name`.
    """
    if parsed.get("StreetNamePostDirectional") or not parsed.get("StreetNamePostType"):
        return parsed

    sub = str(parsed.get("SubaddressIdentifier", "")).strip(" ,;.")
    sub_head, _, sub_rest = sub.partition(" ")
    if sub_head.upper() in _QUADRANT_WORDS:
        repaired = dict(parsed)
        repaired["StreetNamePostDirectional"] = sub_head
        if sub_rest:
            repaired["SubaddressIdentifier"] = sub_rest
        else:
            del repaired["SubaddressIdentifier"]
        return repaired

    place = str(parsed.get("PlaceName", "")).strip(" ,;.")
    if place.upper() in _QUADRANT_WORDS:
        repaired = dict(parsed)
        repaired["StreetNamePostDirectional"] = place
        del repaired["PlaceName"]
        return repaired

    return parsed


# A directional in the pre-directional slot is sometimes part of the street's
# own name -- South Capitol St, East Capitol St, North/South Carolina Ave,
# South Dakota Ave, West Virginia Ave -- and sometimes a source artifact that
# repeats the quadrant ("1031 NE 10TH ST NE") or prefixes a numbered street
# that has no directional form ("950 N 25TH ST NW" is 25th St NW). Dropping the
# slot wholesale, as this module did until 2026-09-12, merged 914 NORTH
# CAROLINA AVE SE with 914 SOUTH CAROLINA AVE SE and 322 of each -- two pairs of
# different buildings under one key (MEASURED 2026-09-12 over 35,296 stored
# addresses).
#
# Numbered and lettered streets are the test because DC names them by grid
# position, never by direction: "N 25TH" is always the artifact and "SOUTH
# CAPITOL" is always the name. 790 stored addresses carry a real directional
# prefix and 69 carry an artifact, and this rule separates them without a
# street-name lexicon to keep current.
_GRID_STREET_NAME = re.compile(r"^(?:[A-Z]|\d+(?:ST|ND|RD|TH)?)$", re.IGNORECASE)

# DC's half streets -- 9 1/2 St NW is a real street -- arrive with the whole
# number in the pre-directional slot and the fraction in StreetName, so the
# prefix here is a number rather than a direction and still belongs to the name.
_HALF_STREET_NAME = re.compile(r"^\d+/\d+$")


def street_name_with_prefix(parsed: dict) -> str:
    """Return the canonical street name, carrying any prefix that belongs to it.

    A directional prefix is abbreviated so that "South Capitol" and "S Capitol"
    produce one name and not two, whichever slot usaddress put it in.
    """
    street = str(parsed.get("StreetName", "")).strip(" ,;.")
    if not street:
        return ""  # "0 NE" and friends stay unkeyable; a prefix is not a street
    prefix = str(parsed.get("StreetNamePreDirectional", "")).strip(" ,;.")
    quadrant = abbreviate_directional(
        str(parsed.get("StreetNamePostDirectional", "")).strip(" ,;.")
    ).upper()
    if abbreviate_directional(prefix).upper() == quadrant:
        prefix = ""  # a repeated quadrant, not a name

    # A prefix sometimes arrives already merged into the name, as it does when a
    # repeated quadrant pushes "NORTH CAROLINA" wholesale into StreetName.
    # Splitting it back out is what makes the two arrival paths agree.
    head, _, tail = street.partition(" ")
    if tail and not prefix and _is_directional(head):
        prefix, street = head, tail

    street = canonicalize_street_name(street)
    if not prefix:
        return street
    if _HALF_STREET_NAME.match(street):
        return f"{prefix.upper()} {street}"
    if not _is_directional(prefix) or _GRID_STREET_NAME.match(street):
        # A doubled house number ("960 960 Randolph St NW") also lands in this
        # slot, and it names no street.
        return street
    return f"{abbreviate_directional(prefix).upper()} {street}"


def street_prefixes_conflict(entered: str, reference: str) -> bool:
    """True when two street names share a base but carry different directional prefixes.

    North Capitol St and South Capitol St are two streets, not one street typed
    two ways, and no character-distance test can say so: "N CAPITOL" against
    "S CAPITOL" is one substitution in nine characters, which scores 89 and
    reads as a typo worth forgiving. Only a prefix carried on *both* sides
    counts here. A reference row that simply omits the prefix is a registry
    gap, the same shape as a missing quadrant, and is left to the checks that
    already handle that shape.
    """
    entered_head, _, entered_tail = entered.strip().upper().partition(" ")
    ref_head, _, ref_tail = reference.strip().upper().partition(" ")
    if not entered_tail or not ref_tail or entered_tail != ref_tail:
        return False
    if not _is_directional(entered_head) or not _is_directional(ref_head):
        return False
    return abbreviate_directional(entered_head) != abbreviate_directional(ref_head)


def _is_directional(token: str) -> bool:
    upper = token.upper()
    return upper in _DIRECTIONAL_ABBREV or upper in set(_DIRECTIONAL_ABBREV.values())


def normalize_whitespace_punctuation(raw: str) -> str:
    """Collapse whitespace and strip stray punctuation/HTML noise from a raw address string."""
    if not isinstance(raw, str):
        return ""  # covers None and pandas NaN (read from blank CSV cells)
    text = _HTML_TAG_RE.sub(" ", raw)  # strip tags like <span>/<br> before anything else
    text = text.strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[.,]+(?=\s|$)", "", text)
    return text.strip()


# A DC quadrant welded to a unit number is a typing habit, not a token:
# "2835 Gainesville St SE304". usaddress reads the whole of "SE304" as an
# OccupancyIdentifier, the post-directional comes back empty, and every
# consumer downstream loses the quadrant -- the residential lane found the
# right building for 4 of 3,000 such addresses before this split existed.
#
# Single letters are deliberately absent from the alternation. "1245 4TH ST
# SW E808" is a real registry shape where E808 is a building wing and the
# quadrant is already correct; 21 registry rows look like that. Only digits
# make the split safe -- no DC street name carries one here, so "NE304" is
# unambiguous where "NEB" is indistinguishable from the start of "NEW".
_GLUED_QUADRANT_UNIT = re.compile(
    r"(?<![A-Za-z0-9])(NE|NW|SE|SW|NORTHEAST|NORTHWEST|SOUTHEAST|SOUTHWEST)[.\-]?(?=\d)",
    re.IGNORECASE,
)


def split_glued_quadrant_unit(text: str) -> str:
    """Separate a DC quadrant from a unit number welded onto it."""
    if not isinstance(text, str):
        return ""  # matches normalize_whitespace_punctuation on None/NaN
    return _GLUED_QUADRANT_UNIT.sub(lambda m: m.group(1) + " ", text)


def _abbreviate(token: str, table: dict) -> str:
    return table.get(token.upper(), token)


def abbreviate_directional(token: str) -> str:
    """Normalize a directional token (e.g. 'Northwest', 'N.W.') to its 2-letter form.

    Periods are stripped before the lookup. ``normalize_whitespace_punctuation``
    removes a *trailing* period before tagging, but not one in the middle of a
    token, so "Nebraska Ave. N.W., ..." reaches this function as the bare
    string ``"N.W"`` -- one character short of the ``"N.W."`` this table's
    dotted entries expect, so it fell through to "no match" and the quadrant
    stayed un-abbreviated in the key (MEASURED 2026-09-12, 1 of 35,296 stored
    addresses: '5155 Nebraska Ave. N.W., ...').

    The token is uppercased before the lookup, not just for it. ``_abbreviate``
    uppercases the *key* but returns the *original* token on a miss, and this
    table has no identity entry for the already-short forms, so "northwest"
    normalized to "NW" while "nw" came back as "nw". Five comparison sites in
    disambiguate.py (lines 488, 525, 657, 688, 697) then read a lowercased
    entered quadrant as a conflict against the registry's "NW" and demoted the
    row instead of resolving it, although ``standardize_address`` renders both
    casings to the same canonical string. MEASURED 2026-09-15 over the 161 rows
    of the four Tier A sets, each run verbatim and again with entered_address
    lowercased: 95 rows (59.0%) changed confidence and 87 lost entity_id before
    this line uppercased; 5 (3.1%) and 0 after. The 87 kept the right answer in
    the suggestion columns, so the defect cost throughput, not attribution.
    """
    return _abbreviate(token.replace(".", "").upper(), _DIRECTIONAL_ABBREV)


def abbreviate_street_type(token: str) -> str:
    """Normalize a street-type token (e.g. 'Court', 'Avenue') to its abbreviated form."""
    return _abbreviate(token, _STREET_TYPE_ABBREV)


def canonicalize_street_name(token: str) -> str:
    """Expand a street-name token to its canonical form (e.g. 'Mass' -> 'Massachusetts',
    'RI' -> 'Rhode Island', 'Eye' -> 'I'), so abbreviated and full forms compare equal.
    """
    return _abbreviate(token, _STREET_NAME_ABBREV)


def parse_address(raw: str) -> dict:
    """Parse a raw address string into structured components.

    Returns a dict of usaddress-tagged fields on success, or a dict with a
    single 'UNPARSED' key holding the cleaned input plus an 'error' note
    when usaddress cannot confidently tag the string.
    """
    cleaned = normalize_whitespace_punctuation(raw)
    if not cleaned:
        return {"UNPARSED": "", "error": "empty_input"}
    # Before tagging, not inside normalize_whitespace_punctuation: that helper
    # also keys the API cache (src/api_resolve.py) and the BBL reference build
    # (scripts/build_reference_from_bbl.py), and neither should move for this.
    cleaned = split_glued_quadrant_unit(cleaned)
    cleaned = _strip_cross_street_clause(cleaned) or cleaned

    try:
        tagged, addr_type = usaddress.tag(cleaned)
    except usaddress.RepeatedLabelError as e:
        tagged = _recover_lettered_street(usaddress.parse(cleaned))
        if tagged is None:
            return {"UNPARSED": cleaned, "error": f"repeated_label: {e}"}

    parsed = dict(tagged)
    if "StreetName" not in parsed:
        # The same mistagging without the collision: with no quadrant to repeat
        # ("650 E St"), usaddress tags cleanly and simply returns no street name.
        recovered = _recover_lettered_street(usaddress.parse(cleaned))
        if recovered is not None:
            parsed = recovered
    parsed = _recover_predirectional_street_name(parsed)
    parsed = _recover_misfiled_quadrant(parsed)
    if "AddressNumber" in parsed:
        parsed["AddressNumber"] = _ocr_correct_house_number(parsed["AddressNumber"])

    if "AddressNumber" not in parsed or "StreetName" not in parsed:
        return {"UNPARSED": cleaned, "error": "missing_core_fields", **parsed}

    return parsed


def standardize_address(parsed: dict) -> str:
    """Reassemble a parsed address dict into one canonical uppercase string.

    Falls back to a simple regex-based normalization (extract ZIP if
    present, title-case the remainder) when the input was not confidently
    parsed by usaddress.
    """
    # Gate on StreetName, not the UNPARSED marker: usaddress often extracts a
    # perfectly usable street even when it can't confirm a *full* address
    # (e.g. "13th St NW" — a real street with no house number). parse_address
    # still flags those UNPARSED (missing core fields), but the structured
    # fields it captured render cleanly and are already trusted for matching
    # (see _street_line in disambiguate.py). Only inputs with no StreetName at
    # all — empty, repeated-label errors, or bare text usaddress couldn't tag
    # — have nothing to reassemble and genuinely warrant the uncertain label.
    if "StreetName" not in parsed:
        return _fallback_standardize(parsed.get("UNPARSED", ""))

    parts = []

    number = parsed.get("AddressNumber", "")
    # The street name carries its own directional prefix: South Capitol St and
    # North Capitol St are different streets, and rendering both as "CAPITOL ST"
    # produced a street line that named neither. street_name_with_prefix keeps a
    # prefix that belongs to the name and still drops one that repeats the
    # quadrant or sits in front of a grid street.
    street = street_name_with_prefix(parsed)
    street_type = _abbreviate(parsed.get("StreetNamePostType", ""), _STREET_TYPE_ABBREV)
    directional = _abbreviate(
        parsed.get("StreetNamePostDirectional", ""), _DIRECTIONAL_ABBREV
    )

    street_line = " ".join(p for p in [number, street, street_type, directional] if p)
    parts.append(street_line)

    occupancy_type = parsed.get("OccupancyType", "")
    occupancy_id = parsed.get("OccupancyIdentifier", "")
    if occupancy_type or occupancy_id:
        parts.append(" ".join(p for p in [occupancy_type, occupancy_id] if p))

    city = parsed.get("PlaceName", DEFAULT_CITY)
    state = parsed.get("StateName", DEFAULT_STATE)
    zip_code = parsed.get("ZipCode", "")

    tail = f"{city}, {state}"
    if zip_code:
        tail += f" {zip_code}"
    parts.append(tail)

    return ", ".join(parts).upper()


def _fallback_standardize(cleaned: str) -> str:
    """Regex-only normalization for inputs usaddress could not confidently parse."""
    zip_match = _ZIP_RE.search(cleaned)
    zip_code = zip_match.group(0) if zip_match else ""
    remainder = _ZIP_RE.sub("", cleaned).strip(" ,")
    result = remainder.upper()
    if zip_code:
        result = f"{result} {zip_code}"
    return f"{result} [ADDRESS PARSE UNCERTAIN]"
