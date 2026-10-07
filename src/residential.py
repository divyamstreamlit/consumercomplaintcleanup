"""Property-first lookup support for DC residential complaints.

This module intentionally does *not* add rental-housing records to the
storefront registry.  Residential responsibility is a relationship between a
property and parties in distinct roles (owner, housing provider, manager,
etc.).  A lookup therefore establishes the property from a stable identifier
or street address before it scores an entered name.  In particular, a party
name can never retrieve a relationship at an unrelated property.

The relationship source is expected to be a normalized, periodically
refreshed export assembled from authoritative DC sources.  It is deliberately
kept separate from the existing business registry so that this early lane can
remain reviewer-facing until it has a residential evaluation set.
"""

from __future__ import annotations

import functools
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

import pandas as pd
from rapidfuzz import fuzz

from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    parse_address,
    street_name_with_prefix,
)
from src.clean_names import name_tokens, names_residential_rental, normalize_name


# These are the contract for an assembled residential relationship export.  A
# deliberately explicit schema avoids silently treating a one-off source field
# as proof of ownership or common control.
UNIT_OWNER_ROLE = "unit_owner"

RELATIONSHIP_COLUMNS = (
    "property_id",
    "mar_id",
    "ssl",
    "premise_address",
    "city",
    "state",
    "zip",
    "party_id",
    "party_name",
    "party_role",
    "party_aliases",
    "control_group_id",
    "corporate_file_number",
    "source",
    "source_record_id",
    "valid_from",
    "valid_to",
    "retrieved_at",
    "evidence_tier",
    "entity_type",
    "registered_agent",
    "mailing_address",
)

# Kept finite and explicit: a narrative field mentioning a tenant should not
# accidentally route a storefront complaint to this new lane.
RESIDENTIAL_CATEGORY_FIELDS = (
    "residential_category",
    "complaint_category",
    "category",
    "complaint_type",
    "issue_category",
    "issue",
    "product_category",
    "service_category",
    "business_category",
)
_COMPLAINT_NAME_FIELDS = (
    "entered_business_name",
    "business_name",
    "respondent_name",
    "company_name",
    "name",
)
_RESIDENTIAL_CATEGORY_PHRASES = {
    "RENT CONTROL",
    "RENTAL HOUSING",
    "HOUSING PROVIDER",
    "RESIDENTIAL RENTAL",
}

_EVIDENCE_ORDER = {
    "EXACT": 5,
    "OFFICIAL": 5,
    "PRIMARY": 5,
    "STRONG": 4,
    "SUPPORTED": 3,
    "SUPPORTING": 3,
    "LEAD": 2,
    "WEAK": 1,
}


def _text(value: Any) -> str:
    """Return a safe, trimmed string for values from pandas/CSV sources."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


def _id_key(value: Any) -> str:
    return _text(value).upper()


def _parse_aliases(value: Any) -> tuple[str, ...]:
    """Parse a CSV/JSON alias field without treating commas in names as splits."""
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        text = _text(value)
        if not text:
            return ()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            values = parsed
        elif isinstance(parsed, str):
            values = [parsed]
        else:
            # Semicolon and pipe are conventional multi-value delimiters; a
            # comma is legal inside a party name and intentionally untouched.
            values = text.replace("|", ";").split(";")

    aliases: list[str] = []
    seen: set[str] = set()
    for value in values:
        alias = _text(value)
        key = normalize_name(alias)
        if alias and key and key not in seen:
            aliases.append(alias)
            seen.add(key)
    return tuple(aliases)


def property_address_key(address: Any) -> str:
    """Return a unit-insensitive DC property key, or ``""`` when unparseable.

    The key contains the house number, street name, street type, and quadrant.
    It intentionally drops apartment/unit information, city, state, and ZIP;
    those describe a location less precisely than the property street line.
    A quadrant is never discarded, so an NW complaint cannot match a same-name
    SE street by address alone.
    """
    parsed = parse_address(_text(address))
    number = _text(parsed.get("AddressNumber"))
    # South Capitol St and North Capitol St are different streets, so the name
    # carries its directional prefix when the prefix is part of the name rather
    # than a repeat of the quadrant.  See street_name_with_prefix.
    street = _text(street_name_with_prefix(parsed))
    if not number or not street:
        return ""

    # ``parse_address`` supplies the same structured fields across its normal
    # and recoverable paths.  Keep empty type/quadrant slots out of the text
    # but never substitute a missing quadrant with another one.
    street = street.upper()
    street_type = abbreviate_street_type(_text(parsed.get("StreetNamePostType"))).upper()
    quadrant = abbreviate_directional(
        _text(parsed.get("StreetNamePostDirectional"))
    ).upper()
    return " ".join(part for part in (number.upper(), street, street_type, quadrant) if part)


# A DC building spanning several addresses is sometimes written with both its
# leading house numbers, e.g. "2412 2420 Elvans Rd SE" -- a tenant types one
# of the two, not both, and today's single key (built from whatever usaddress
# calls AddressNumber) can miss it.  Matched against the *raw* string, before
# any parse, so it never depends on which usaddress field the second number
# lands in.  `[\s-]+` -- one or more of a space or a hyphen -- is mandatory
# between the two digit groups, not optional: an ordinary single house number
# like "2835" has no such separator inside it, so nothing here can split one
# real number into two by choosing where the groups stop. (A first attempt
# used `\s*-{0,2}\s*`, letting both groups touch with nothing between them;
# `re.match(r"^\s*(\d+)\s*-{0,2}\s*(\d+)\b", "2835 Gainesville St SE304")`
# backtracks to `("283", "5")` -- caught only because the second gate below
# independently disagreed, not because the regex was sound.) A hyphen with
# surrounding spaces is tolerated ("5047 - 5049 D ST SE", "5408 -5412 4TH ST
# NW") alongside a bare space.
_LEADING_TWO_NUMBERS_RE = re.compile(r"^\s*(\d+)[\s-]+(\d+)\b")


def _double_house_number_endpoints(
    raw_address: str, parsed: Mapping[str, str]
) -> tuple[str, str] | None:
    """Return the (first, second) house numbers of a doubled address, or None.

    Fires only when two independent signals agree: the raw string's own first
    two whitespace/hyphen-separated tokens are both pure digits, AND
    usaddress's own ``AddressNumber`` field -- split on whitespace -- is
    either exactly ``[second]`` alone (its usual home for the second number
    in this corpus, with the first landing in ``SubaddressIdentifier``
    instead) or exactly ``[first, second]`` together (the other shape
    usaddress produces here). MEASURED against both residential relationship
    exports: those two shapes cover 482 of 578 addresses whose raw string
    starts with two leading numbers.

    Anything else returns None rather than guess, which is a deliberate scope
    narrowing, not an oversight:

    * A single-number address whose street name happens to start with a
      digit ("1010 25 ST NW") also has two leading numeric tokens, but
      usaddress reads it as house number 1010 on "25th" Street --
      ``parsed["StreetName"]`` comes back as the bare second token ("25"),
      which this function checks for and excludes explicitly.
    * A second number that leaks into ``StreetName`` instead of
      ``AddressNumber`` or ``SubaddressIdentifier`` ("100 104 Irvington St
      SW" -> StreetName "104 IRVINGTON") is excluded because reconstructing
      the true street name needs the name checked against a gazetteer, not a
      regex -- see docs/tasks/PLAN_2026-09-11_presentation_runway.md P4. It
      stays a documented, unfixed residual rather than a guessed one.
    * ``SubaddressIdentifier`` also legitimately holds a genuine unit number
      appended after a comma ("4555 MacArthur Blvd NW, 00107" ->
      SubaddressIdentifier "00107") -- unrelated to a second house number.
      Gating on the raw string's *own* leading two tokens, rather than on
      SubaddressIdentifier being numeric, is what keeps this function from
      treating a real apartment number as an invented second address.
    """
    match = _LEADING_TWO_NUMBERS_RE.match(_text(raw_address))
    if not match:
        return None
    first, second = match.group(1), match.group(2)
    if _text(parsed.get("StreetName")) == second:
        return None
    number_tokens = _text(parsed.get("AddressNumber")).split()
    if number_tokens in ([second], [first, second]):
        return first, second
    return None


def property_address_keys(address: Any) -> tuple[str, ...]:
    """Return every unit-insensitive key a *stored* property address should
    be found under.

    Usually the single key :func:`property_address_key` already returns. When
    the stored address plainly names two house numbers (see
    :func:`_double_house_number_endpoints`), a tenant types only one of them,
    so the property is additionally registered under each endpoint's own key
    -- in addition to, never instead of, the original key, so a query typed
    exactly as stored (both numbers) still finds it. Only for the build side:
    :func:`property_address_key` (singular) is unchanged and is what a query
    address still resolves through, one key in, one key out.

    Deliberately does not claim any number between the two endpoints: "100
    104" may mean "100 and 104", and inventing 102 is the inference this lane
    exists to refuse.
    """
    return _property_address_keys(_text(address))


# Keys depend on the text alone, and an index build parses every stored
# address -- 250k across the three sources -- so a rebuild in the same
# process (the app's cache busting, the test suite) reuses the parses.
@functools.lru_cache(maxsize=None)
def _property_address_keys(text: str) -> tuple[str, ...]:
    base_key = property_address_key(text)
    if not base_key:
        return ()
    parsed = parse_address(text)
    endpoints = _double_house_number_endpoints(text, parsed)
    if endpoints is None:
        return (base_key,)

    street = _text(street_name_with_prefix(parsed)).upper()
    street_type = abbreviate_street_type(_text(parsed.get("StreetNamePostType"))).upper()
    quadrant = abbreviate_directional(
        _text(parsed.get("StreetNamePostDirectional"))
    ).upper()
    tail = (street, street_type, quadrant)
    endpoint_keys = tuple(
        " ".join(part for part in (number.upper(), *tail) if part) for number in endpoints
    )
    # De-duplicate without reordering (a degenerate "1 1 River Rock Ct SE" has
    # identical endpoints, and either endpoint can equal the base key).
    keys: list[str] = []
    for key in (base_key, *endpoint_keys):
        if key not in keys:
            keys.append(key)
    return tuple(keys)


_QUADRANTS = frozenset({"NW", "NE", "SW", "SE"})


def _ends_in_quadrant(key: str) -> bool:
    _, _, last = key.rpartition(" ")
    return last in _QUADRANTS


def _drop_unsafe_quadrantless_keys(
    address: dict[str, set[str]],
) -> tuple[dict[str, set[str]], dict[str, tuple[str, ...]]]:
    """Suppress quadrant-less keys that can return an unsafe property lead.

    Returns the surviving address map and, beside it, a record of what was
    withheld: each withheld key mapped to the quadrant-bearing forms that
    share its stem. The second value exists so a reviewer can be told which
    of the two empty results they are looking at. Deleting the key alone
    makes a deliberate refusal indistinguishable from absent data, and the
    reviewer-facing message then blames the source for a decision this
    function made -- see ``ResidentialIndex.quadrant_alternatives``, which
    answers the reviewer's question from the surviving map rather than from
    this record, and ``ui/components.py::residential_empty_reason``, which words it.

    Some properties in the source data carry two premise-address rows for the
    same building, one with the quadrant and one without -- a source data
    inconsistency, not a usaddress parse failure. The quadrant-less key then
    finds the property exactly the way a dropped quadrant would, which is what
    ``quadrant_dropped`` in ``scripts/probe_residential_coverage.py`` measures:
    it was **18** on the full key space and stayed there across three
    unrelated fixes (rows 62, 64-66) because none of them touched this. Only
    13 of the 18 are this shape; the other 5 were a real parse defect, fixed
    separately in ``src/clean_addresses.py`` (see the comment above
    ``_recover_misfiled_quadrant``).

    A second unsafe shape remains after that same-property cleanup: a
    quadrant-less key can name one property while its quadrant-bearing form
    names another. Returning the quadrant-less property's parties for an
    under-specified complaint can hand a reviewer the wrong landlord or
    manager. Such a key is irreducibly ambiguous, so it is removed rather than
    returning either property.

    A quadrant-less key with neither relationship stays searchable.

    MEASURED 2026-10-06 over the three residential sources (BBL licensees,
    Rent Registry, OTR owners of record): 121,890 address keys go in and
    121,738 come out. **152 keys are withheld** and no key is kept with a
    reduced property set, because the stem test runs before the
    same-property test and absorbs every case the second would catch. 139 of
    the 152 name exactly one quadrant-bearing form, 7 name two and 2 name
    three, so the guidance a reviewer gets is usually specific. **148 of the
    152 are nameable**; the other 4 (``1713 TRINIDAD``, ``4281 6TH`` and two
    whose every property also carries a quadrant-bearing key) share a stem
    with nothing and fall back to the general under-specified wording.

    The withheld keys are the deliberate recall cost: the index has no
    evidence that can safely select those parties from an incomplete address.
    ``tests/test_residential.py::test_the_measured_suppression_figures_still_reproduce``
    recomputes these key counts -- 121,890 in, 121,738 out, 152 withheld, 148
    nameable -- from a live index, so the next divergence fails a test
    instead of surviving as prose.
    """
    quadrant_bearing_properties: set[str] = set()
    quadrant_bearing_stems: dict[str, set[str]] = {}
    for key, properties in address.items():
        if _ends_in_quadrant(key):
            quadrant_bearing_properties |= properties
            quadrant_bearing_stems.setdefault(key.rpartition(" ")[0], set()).add(key)

    result: dict[str, set[str]] = {}
    withheld: dict[str, tuple[str, ...]] = {}
    for key, properties in address.items():
        if _ends_in_quadrant(key):
            result[key] = properties
            continue
        # Recorded for both refusal branches, not just the stem collision. A
        # reviewer cannot see which branch fired, and both leave them looking
        # at an empty result that the source data did not cause.
        if key in quadrant_bearing_stems:
            withheld[key] = tuple(sorted(quadrant_bearing_stems[key]))
            continue
        kept = properties - quadrant_bearing_properties
        if kept:
            result[key] = kept
        else:
            withheld[key] = tuple(sorted(quadrant_bearing_stems.get(key, ())))
    return result, withheld


def _date_value(value: Any) -> date | None:
    text = _text(value)
    if not text:
        return None
    try:
        return pd.Timestamp(text).date()
    except (TypeError, ValueError):
        return None


def _as_of_text(value: Any) -> str | None:
    if value is None or _text(value) == "":
        return None
    parsed = _date_value(value)
    if parsed is None:
        raise ValueError("as_of must be an ISO-like date")
    return parsed.isoformat()


@dataclass(frozen=True)
class ResidentialCandidate:
    """One relationship at the already-identified complaint property.

    ``control_group_id`` is imported evidence, never inferred here.  In
    particular, a common registered agent or mailing address does not create a
    candidate, a merge, or a control group.
    """

    property_id: str
    mar_id: str
    ssl: str
    premise_address: str
    party_id: str
    party_name: str
    party_role: str
    party_aliases: tuple[str, ...]
    source: str
    source_record_id: str
    evidence_tier: str
    valid_from: str
    valid_to: str
    retrieved_at: str
    as_of: str | None
    control_group_id: str
    corporate_file_number: str
    entity_type: str
    registered_agent: str
    mailing_address: str
    name_score: float | None

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-ready data for a reviewer/API boundary."""
        data = asdict(self)
        data["party_aliases"] = list(self.party_aliases)
        return data


def candidate_to_json(candidate: ResidentialCandidate) -> str:
    """Serialize a candidate without custom encoder state."""
    return json.dumps(candidate.to_dict(), sort_keys=True)


def candidate_from_dict(data: Mapping[str, Any]) -> ResidentialCandidate:
    """Parse reviewer/API data into the frozen candidate contract."""
    fields = {field: data.get(field) for field in ResidentialCandidate.__dataclass_fields__}
    fields["party_aliases"] = _parse_aliases(fields.get("party_aliases"))
    fields["name_score"] = (
        None if fields.get("name_score") in (None, "") else float(fields["name_score"])
    )
    for field in fields:
        if field not in ("party_aliases", "name_score", "as_of"):
            fields[field] = _text(fields[field])
    if fields["as_of"] is not None:
        fields["as_of"] = _text(fields["as_of"]) or None
    return ResidentialCandidate(**fields)


def candidate_from_json(payload: str) -> ResidentialCandidate:
    """Safely deserialize the candidate representation produced above."""
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("residential candidate JSON must be an object")
    return candidate_from_dict(data)


def candidates_to_json(candidates: list[ResidentialCandidate]) -> str:
    """Serialize an ordered property candidate list for a CSV/app boundary."""
    return json.dumps([candidate.to_dict() for candidate in candidates], sort_keys=True)


def candidates_from_json(payload: Any) -> list[ResidentialCandidate]:
    """Parse a candidate list, treating a blank CSV cell as no evidence."""
    text = _text(payload)
    if not text:
        return []
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("residential candidates JSON must be an array")
    if not all(isinstance(item, dict) for item in data):
        raise ValueError("every residential candidate must be an object")
    return [candidate_from_dict(item) for item in data]


@dataclass(frozen=True)
class _Relationship:
    values: Mapping[str, str]
    aliases: tuple[str, ...]


class ResidentialIndex:
    """A one-time set of property and relationship indexes.

    Construct this once for an assembled DataFrame/export, then call
    :meth:`lookup` for each complaint.  The method only scores party names
    after exact MAR/SSL/address lookup selects a property, avoiding a global
    search over all owners and management companies.
    """

    def __init__(self, source: pd.DataFrame | str | Path, geocoder: Any = None):
        # An offline MAR geocoder (src/mar_geocode.py). When an address has no
        # exact key here, its MAR point locates the property instead.
        self.geocoder = geocoder
        if isinstance(source, pd.DataFrame):
            frame = source.copy(deep=False)
        else:
            frame = pd.read_csv(Path(source), dtype=str, keep_default_na=False)

        missing = [column for column in RELATIONSHIP_COLUMNS if column not in frame.columns]
        if missing:
            raise ValueError(
                "residential relationship source is missing required columns: "
                + ", ".join(missing)
            )

        self._by_property: dict[str, tuple[_Relationship, ...]] = {}
        self._by_mar: dict[str, frozenset[str]] = {}
        self._by_ssl: dict[str, frozenset[str]] = {}
        self._by_address: dict[str, frozenset[str]] = {}
        self._withheld_addresses: dict[str, tuple[str, ...]] = {}
        self._quadrant_forms: dict[str, tuple[str, ...]] = {}
        self._build(frame)

    @classmethod
    def from_dataframe(cls, frame: pd.DataFrame) -> "ResidentialIndex":
        return cls(frame)

    @property
    def property_count(self) -> int:
        return len(self._by_property)

    @property
    def relationship_count(self) -> int:
        return sum(len(relationships) for relationships in self._by_property.values())

    def _build(self, frame: pd.DataFrame) -> None:
        by_property: dict[str, list[_Relationship]] = {}
        mar: dict[str, set[str]] = {}
        ssl: dict[str, set[str]] = {}
        address: dict[str, set[str]] = {}

        # This is the only pass over the source.  Duplicate records describe
        # the same property-party-role relationship and are collapsed here;
        # rows sharing only a registered agent/address are never considered.
        dedup: dict[tuple[str, str, str, str], _Relationship] = {}
        for raw in frame.loc[:, RELATIONSHIP_COLUMNS].itertuples(index=False, name=None):
            values = {column: _text(value) for column, value in zip(RELATIONSHIP_COLUMNS, raw)}
            property_key = _id_key(values["property_id"])
            party_key = _id_key(values["party_id"])
            role_key = normalize_name(values["party_role"])
            if not property_key or not party_key or not role_key:
                raise ValueError("property_id, party_id, and party_role must be non-empty")

            relationship = _Relationship(values=values, aliases=_parse_aliases(values["party_aliases"]))
            # One owner of several condo units in a building holds each unit
            # separately; the unit's own record keeps the second unit visible.
            unit = _id_key(values["source_record_id"]) if role_key == "UNIT_OWNER" else ""
            key = (property_key, party_key, role_key, unit)
            prior = dedup.get(key)
            if prior is None or self._prefer(relationship, prior):
                dedup[key] = relationship

        for (property_key, *_rest), relationship in dedup.items():
            by_property.setdefault(property_key, []).append(relationship)
            values = relationship.values
            if values["mar_id"]:
                mar.setdefault(_id_key(values["mar_id"]), set()).add(property_key)
            if values["ssl"]:
                ssl.setdefault(_id_key(values["ssl"]), set()).add(property_key)
            for key in property_address_keys(values["premise_address"]):
                address.setdefault(key, set()).add(property_key)

        address, withheld = _drop_unsafe_quadrantless_keys(address)

        self._by_property = {key: tuple(value) for key, value in by_property.items()}
        self._by_mar = {key: frozenset(value) for key, value in mar.items()}
        self._by_ssl = {key: frozenset(value) for key, value in ssl.items()}
        self._by_address = {key: frozenset(value) for key, value in address.items()}
        self._withheld_addresses = withheld

        # Stem -> the quadrant-bearing keys that survived, so an empty result
        # for an under-specified address can name what to type instead. Built
        # from the final map, not the raw one: a form suppressed above must
        # not be offered back as a suggestion.
        forms: dict[str, set[str]] = {}
        for key in self._by_address:
            if _ends_in_quadrant(key):
                forms.setdefault(key.rpartition(" ")[0], set()).add(key)
        self._quadrant_forms = {
            stem: tuple(sorted(value)) for stem, value in forms.items()
        }

    @staticmethod
    def _prefer(candidate: _Relationship, incumbent: _Relationship) -> bool:
        """Pick the stronger duplicate without inventing a relationship merge."""
        score = _EVIDENCE_ORDER.get(_id_key(candidate.values["evidence_tier"]), 0)
        incumbent_score = _EVIDENCE_ORDER.get(_id_key(incumbent.values["evidence_tier"]), 0)
        return score > incumbent_score

    def property_ids(
        self,
        *,
        mar_id: Any = None,
        ssl: Any = None,
        address: Any = None,
    ) -> frozenset[str]:
        """Return only properties satisfying every supplied stable locator.

        Using an intersection is intentional: a conflicting quadrant/MAR/SSL
        is evidence to review, not permission to fall back to an unrelated
        property.  With no usable locator, this returns no properties rather
        than searching party names globally.
        """
        matches: list[frozenset[str]] = []
        if _text(mar_id):
            matches.append(self._by_mar.get(_id_key(mar_id), frozenset()))
        if _text(ssl):
            matches.append(self._by_ssl.get(_id_key(ssl), frozenset()))
        if _text(address):
            key = property_address_key(address)
            matches.append(self._by_address.get(key, frozenset()))
        if not matches:
            return frozenset()
        return frozenset.intersection(*matches)

    def quadrant_alternatives(self, address: Any) -> tuple[str, ...]:
        """Quadrant-bearing forms this index holds for an address typed without one.

        An empty residential result has three causes and a reviewer cannot
        tell them apart: this index withheld an ambiguous key, or the
        quadrant-less form was never a key while quadrant-bearing forms of it
        exist, or the address is genuinely absent. Only the third is the
        "manual research item" the UI used to report for all three. This
        method separates them by the one question whose answer a reviewer can
        act on -- is there a quadrant to add? -- and both empty-state messages
        in ``ui/components.py`` branch on it.

        MEASURED 2026-10-06 over the three residential sources: 116,585
        quadrant-less forms have at least one quadrant-bearing key here. 148
        of them were withheld by ``_drop_unsafe_quadrantless_keys`` and the
        other 116,437 were never keys at all -- so the withheld map alone
        would explain 0.13% of the empty results this method explains, which
        is why it is not the thing being consulted. The 4 other withheld keys
        share a stem with nothing and correctly get no suggestion. 5066 stems
        carry more than one quadrant, so a caller must handle a plural answer;
        ``1010 MASSACHUSETTS AVE`` resolves to both ``NE`` and ``NW``.

        The forms returned are the shapes the source recognises, **not** a
        promise that any of them holds the complaint's property. A
        quadrant-less key naming one building while its quadrant-bearing form
        names another is exactly the ambiguity this module refuses, so a
        caller must offer these as an address to re-type, never as a lead to
        act on. Returns an empty tuple for an address that already carries a
        quadrant, and for one nothing in the index shares a stem with.
        """
        if not _text(address):
            return ()
        key = property_address_key(address)
        if _ends_in_quadrant(key):
            return ()
        return self._quadrant_forms.get(key, ())

    def lookup(
        self,
        complaint: Mapping[str, Any] | pd.Series | None = None,
        *,
        mar_id: Any = None,
        ssl: Any = None,
        address: Any = None,
        name: Any = None,
        as_of: Any = None,
    ) -> list[ResidentialCandidate]:
        """Look up a complaint's candidates, property first and name second.

        ``complaint`` may be a mapping/Series with the conventional
        ``mar_id``, ``ssl``, ``entered_address``/``premise_address`` and
        ``entered_business_name`` fields.  Explicit keyword values override
        it, which keeps this module independent from any one intake schema.
        """
        row = complaint if complaint is not None else {}
        if not isinstance(row, Mapping):
            row = row.to_dict()
        mar_id = mar_id if mar_id is not None else row.get("mar_id", row.get("MAR_ID"))
        ssl = ssl if ssl is not None else row.get("ssl", row.get("SSL"))
        address = address if address is not None else row.get(
            "entered_address", row.get("premise_address", row.get("address"))
        )
        name = name if name is not None else row.get(
            "entered_business_name", row.get("business_name", row.get("respondent_name", ""))
        )
        as_of_text = _as_of_text(as_of)
        as_of_date = _date_value(as_of_text)

        property_ids = self.property_ids(mar_id=mar_id, ssl=ssl, address=address)
        if not property_ids and self.geocoder is not None and _text(address) \
                and not _text(mar_id) and not _text(ssl):
            point = self.geocoder.geocode(_text(address)).point
            if point is not None:
                property_ids = self.property_ids(mar_id=point.mar_id)
        if not property_ids:
            return []
        return self._candidates_at(property_ids, name, as_of_text, as_of_date)

    def relationships_at(self, property_id: Any) -> tuple[_Relationship, ...]:
        """Every relationship on file at one property key, or none."""
        return self._by_property.get(_id_key(property_id), ())

    def party_properties(self, party_id: Any) -> frozenset[str]:
        """The property keys where one party holds a relationship.

        Built on first use. A reviewer-curated link may start from a party, and
        this answers where that party appears. It selects nothing by itself: a
        party reached this way is a candidate beside others, never a merge of
        the properties it appears at.
        """
        if not hasattr(self, "_by_party"):
            by_party: dict[str, set[str]] = {}
            for property_key, relationships in self._by_property.items():
                for relationship in relationships:
                    by_party.setdefault(_id_key(relationship.values["party_id"]), set()).add(property_key)
            self._by_party = {key: frozenset(value) for key, value in by_party.items()}
        return self._by_party.get(_id_key(party_id), frozenset())

    def lookup_properties(
        self,
        property_ids: Any,
        *,
        name: Any = None,
        party_id: Any = None,
        as_of: Any = None,
    ) -> list[ResidentialCandidate]:
        """Candidates at properties already chosen by key, ordered as `lookup` orders them.

        With `party_id`, only that party's relationships. Unknown keys add
        nothing. This is `lookup` without the locator step, for a caller that
        was handed the property rather than an address.
        """
        as_of_text = _as_of_text(as_of)
        keys = frozenset(_id_key(p) for p in property_ids) & self._by_property.keys()
        found = self._candidates_at(keys, name, as_of_text, _date_value(as_of_text))
        if _text(party_id):
            found = [c for c in found if _id_key(c.party_id) == _id_key(party_id)]
        return found

    def _candidates_at(
        self, property_ids: Any, name: Any, as_of_text: str | None, as_of_date: date | None
    ) -> list[ResidentialCandidate]:
        """Score and order the relationships at the given property keys."""
        normalized_name = normalize_name(_text(name))
        candidates: list[ResidentialCandidate] = []
        for property_id in sorted(property_ids):
            for relationship in self._by_property[property_id]:
                values = relationship.values
                if not self._active_on(relationship, as_of_date):
                    continue
                names = (values["party_name"], *relationship.aliases)
                # A party whose every name and alias normalizes to empty scores
                # None rather than crashing this lookup. MEASURED 2026-09-13 over
                # the combined residential index: 27 parties carry a party_name
                # of "." or "," -- all of them registered_agent rows from the
                # Rent Registry source -- and normalize_name reduces each to "".
                # The comprehension below then filtered every name out and max()
                # raised ValueError on an empty sequence, which surfaced as an
                # unhandled traceback on the Streamlit page. 27 properties are
                # reachable this way, among them 1000 NEW JERSEY AVE SE, the
                # third-highest-lead address in the index at 188 leads. Latent
                # since 66a5d8d (scoreboard row 49): the branch runs only when a
                # complainant name was typed, and until 2026-09-13 nothing had
                # driven the residential lane through the UI against the real
                # sources. See tests/test_residential.py and tests/test_app.py.
                #
                # None rather than 0.0, deliberately. None is already what this
                # field carries when no name was typed, and
                # ui/components.py::render_residential_records reads it as "no score to
                # show" and omits the suffix. A 0.0 would render as a measured
                # worst-possible match against a party whose name cannot be
                # compared at all -- a claim about the party rather than about
                # the source record. The candidate is still returned: a party
                # the registry names badly is still a party on the record, and
                # dropping it would hide a lead a reviewer is entitled to see.
                scores = (
                    [
                        float(fuzz.WRatio(normalized_name, normalize_name(value)))
                        for value in names
                        if normalize_name(value)
                    ]
                    if normalized_name
                    else []
                )
                score = max(scores) if scores else None
                candidates.append(
                    ResidentialCandidate(
                        property_id=values["property_id"],
                        mar_id=values["mar_id"],
                        ssl=values["ssl"],
                        premise_address=values["premise_address"],
                        party_id=values["party_id"],
                        party_name=values["party_name"],
                        party_role=values["party_role"],
                        party_aliases=relationship.aliases,
                        source=values["source"],
                        source_record_id=values["source_record_id"],
                        evidence_tier=values["evidence_tier"],
                        valid_from=values["valid_from"],
                        valid_to=values["valid_to"],
                        retrieved_at=values["retrieved_at"],
                        as_of=as_of_text,
                        control_group_id=values["control_group_id"],
                        corporate_file_number=values["corporate_file_number"],
                        entity_type=values["entity_type"],
                        registered_agent=values["registered_agent"],
                        mailing_address=values["mailing_address"],
                        name_score=score,
                    )
                )
        # A condo building lists its building-level parties first and its unit
        # owners beneath them, whatever the name scores.
        return sorted(
            candidates,
            key=lambda candidate: (
                candidate.party_role == UNIT_OWNER_ROLE,
                -(candidate.name_score if candidate.name_score is not None else -1),
                candidate.party_name.upper(),
                candidate.party_role.upper(),
                candidate.source_record_id,
            ),
        )

    @staticmethod
    def _active_on(relationship: _Relationship, as_of: date | None) -> bool:
        if as_of is None:
            return True
        valid_from = _date_value(relationship.values["valid_from"])
        valid_to = _date_value(relationship.values["valid_to"])
        return (valid_from is None or valid_from <= as_of) and (valid_to is None or as_of <= valid_to)

    def lookup_complaint(
        self, complaint: Mapping[str, Any] | pd.Series, *, as_of: Any = None
    ) -> list[ResidentialCandidate]:
        """Named convenience wrapper for reviewers processing intake rows."""
        return self.lookup(complaint, as_of=as_of)


def is_residential_complaint(row: Mapping[str, Any] | pd.Series) -> bool:
    """Route declared residential categories, with the existing name fallback.

    ``HOUSING`` and ``RENTAL`` alone deliberately do not route: that would
    sweep in housing advocates and car/party rentals.  The fallback delegates
    to the existing declared residential-premises vocabulary, preserving the
    project-wide boundary rather than creating a second, broader classifier.

    The declared-phrase test compares whole strings, so it is defeated by the
    same edge punctuation that used to defeat the vocabulary test: a category
    filed as "(rental housing)" or "Rent Control --" is not the string
    ``normalize_name`` returns.  Rebuilding the string from ``name_tokens``
    drops the punctuation the phrase set never carried, and leaves every
    interior word and its order exactly as typed -- a category that genuinely
    says something more than the phrase still does not match it.
    """
    if not isinstance(row, Mapping):
        row = row.to_dict()
    for field in RESIDENTIAL_CATEGORY_FIELDS:
        category = _text(row.get(field))
        normalized_category = " ".join(name_tokens(category))
        if (
            names_residential_rental(category)
            or normalized_category in _RESIDENTIAL_CATEGORY_PHRASES
        ):
            return True
    for field in _COMPLAINT_NAME_FIELDS:
        value = row.get(field)
        if _text(value):
            return names_residential_rental(_text(value))
    return False


# The BBL source's `entity_type` field is authoritative when present
# ("Sole Proprietorship"/"General Partnership" name a natural person; every
# other populated value names a registered organizational form). RentRegistry
# leaves this field blank for 100% of its 45,831 rows (measured directly
# against data/reference/dc_rentregistry_relationships.csv.gz), and 3,241 of
# BBL's own rows leave it blank too ("Unknown" is a further 20) -- so roughly
# 18% of BBL and *all* of RentRegistry need a fallback.
#
# The fallback is a corporate-suffix name-shape check: redact unless the name
# contains a token this list recognizes as an organizational marker. Measured
# against the 14,837 unique RentRegistry `property_owner` names, this flags
# 96.1% as individual/redact -- consistent with (very slightly more
# conservative than) the brief's independently-cited 95.4% natural-person
# figure, which is the calibration check for "conservative enough, not wildly
# over- or under-redacting."
_CORPORATE_SUFFIX_TOKENS = {
    "LLC", "L.L.C", "L.L.C.", "LLC.", "INC", "INC.", "CORP", "CORP.",
    "CORPORATION", "CO", "CO.", "COMPANY", "LTD", "LTD.", "LIMITED", "LP",
    "L.P", "L.P.", "GP", "G.P.", "PARTNERSHIP", "TRUST", "GROUP",
    "ASSOCIATES", "ENTERPRISE", "ENTERPRISES", "PROPERTIES", "PROPERTY",
    "INVESTOR", "INVESTORS", "HOLDINGS", "REALTY", "MANAGEMENT", "MGMT",
    "SERVICES", "SYSTEM", "SYSTEMS", "COMMUNITIES", "GLOBAL", "MANAGER",
    "MANAGERS", "REALTORS", "AGENCY", "SOLUTIONS", "REALESTATE", "REAL",
    "ESTATE", "BANK", "FUND", "CAPITAL", "VENTURES", "VENTURE", "APARTMENTS",
    "APARTMENT", "RESIDENTIAL", "HOMES", "DEVELOPMENT", "DEVELOPERS",
    "CONDOMINIUM", "COOPERATIVE", "AUTHORITY", "FOUNDATION", "ORGANIZATION",
    "INSTITUTE", "P.C", "PC", "PLLC", "P.L.L.C",
}
_INDIVIDUAL_ENTITY_TYPES = {"Sole Proprietorship", "General Partnership"}


def looks_corporate(name: str) -> bool:
    """True if `name` contains a recognized organizational-form token."""
    tokens = set(re.split(r"[\s,./&-]+", (name or "").upper()))
    tokens.discard("")
    return bool(tokens & _CORPORATE_SUFFIX_TOKENS)


def is_individual_party(entity_type: str, party_name: str) -> bool:
    """Should this candidate's name be redacted as a likely natural person?

    `entity_type` is BBL's field; blank for every RentRegistry row.
    """
    entity_type = (entity_type or "").strip()
    if entity_type in _INDIVIDUAL_ENTITY_TYPES:
        return True
    if entity_type and entity_type != "Unknown":
        return False
    return not looks_corporate(party_name)
