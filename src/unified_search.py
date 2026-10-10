"""One ranked candidate list across storefronts and housing (opt-in trial).

Off by default. With `OAG_UNIFIED_SEARCH` unset, nothing in this module runs
and every output is byte-identical to the storefront-only pipeline. With it
set to 1, `process_complaints` calls `apply_unified_search` after the row's
decision is final.

What the pass does, per row
---------------------------
1. Gathers candidates from two lanes that stay separate. The storefront lane
   is the pipeline's own answer (the decided entity, a vetoed suggestion, and
   the name-ranked runners-up). The housing lane is `ResidentialIndex`, which
   is property-first: it needs an address, and it returns the parties on file
   at that property. A third source, the office name list, adds candidates
   from a nickname found anywhere in the entered name.
2. Runs every candidate through the same address vetoes the pipeline applies
   (quadrant, street, street type, house number, suite) and the same name
   evidence test, whichever lane it came from.
3. Ranks them on evidence classes, never on fuzzy scores (see "Ranking").
4. Shows which candidates sit in the same building, by MAR ID or SSL parcel.
   That link explains a connection; it never merges two records (D7).
5. Writes the list to `unified_*` columns. It changes the row's decision in
   one case only: see "What can change a decision".

Ranking
-------
INHERITED (ROADMAP.md item 3, EVAL_ARCHIVE.md rows 5-6; not re-run here): on
2026-07-28 the registry was rebuilt with 36,999 housing licences, and Tier A
fell from 44/45 45/45 21/21 84/90 46/50 to 29/45 25/45 14/21 60/90 32/50.
ROADMAP traces it to WRatio ranking short or generic names above the right
one in a larger, mixed pool, and calls it not housing-specific.

MEASURED here (`fuzz.WRatio("MAKETTO", "A") == 90`): WRatio scores any
containment at 90, and 75 registry names have three letters or fewer. A score
from one lane therefore says nothing about a score from another.

So this module never puts housing rows into the storefront pool and never
compares scores across lanes. The sort key, most important first:

  decided     the pipeline's own entity, when it has one, stays on top
  eligible    no blocking veto
  named       any name evidence at all: an address-only lead never outranks it
  address     3 same building, 2 same street, 1 wrong number, 0 unknown
  name_class  2 exact name, 1 distinctive overlap or office nickname
  routing     the lane `is_residential_complaint` points to (a tie-break)
  lane score  the lane's own WRatio, reached only between candidates of the
              same lane, because `routing` already separates the two lanes

Address agreement comes before name class because the address is what picks a
branch among identical or near-identical names, as it does throughout the
pipeline. A housing party's name evidence ignores words the entered name
shares with the entered address: that lane is chosen by the address, so a
street name in the name field would otherwise vouch for it.

A row is flagged `unified_contested` when some other candidate has strictly
stronger evidence (eligible, named, address, name class) than the one the
pipeline decided, whatever `decided` says. Routing and scores never count.

What can change a decision
--------------------------
Only a row with no entity and a confidence of REVIEW or NO_MATCH can change,
and only when its top candidate was reached through an office nickname alone.
The safeguards are the embedding pass's: positive address corroboration,
exactly one nickname target that clears them, and no REVIEW-level ceiling
(C3, C4) on the address. One housing property counts as one target, however
many owners and managers it brings. MEDIUM is the cap, so an unreviewed row
exports as pending (D9).

- A storefront target sets `entity_id`; the note is `office_nickname`.
- A housing target sets only `suggested_name` and `suggested_address`, as
  the app's residential promotion does, and never `entity_id` (D7); the note
  is `office_nickname_housing`. Housing reached any other way never changes
  `confidence`.
- A nickname that names a property never suggests a likely natural person
  (`is_individual_party`). It suggests the property's first non-individual
  party, or else the property address under the withheld label
  "Individual (name withheld)". A nickname that names a party keeps that
  party's name.

The office name list
--------------------
A CSV at `data/reference/office_names.csv`, one row per nickname-to-target
link. CSV because the office maintains it in a spreadsheet, a diff of it reads
in git, and it needs no code to edit. It sits beside
`approved_entity_group_mapping.csv`, the other owner-authored table. A missing
file is an empty list. Columns:

  nickname      what the office calls it ("XY Realty")
  target_type   entity (a registry entity_id), property (a housing property
                key such as MAR:1234), or party (a housing party_id)
  target_id     the id for that type, read as text
  target_label  a name for a human reading the row
  note          free text

A nickname matches when its words appear, in order, anywhere in the entered
name. A nickname made only of generic registry words is ignored.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import types
from dataclasses import dataclass, field
from typing import Any, Optional

import pandas as pd
from rapidfuzz import fuzz

from src.aliases import expand_business_alias
from src.clean_addresses import parse_address
from src.clean_names import fuzzy_match, is_generic_token, name_tokens, normalize_name
from src.config import UNIFIED_SEARCH_ENV
from src.confidence_policy import ceiling_for, tier_rank
from src.disambiguate import (
    _is_exact_name_identity,
    address_consistency_check,
    conflicts_with_entered_address,
    lacks_distinctive_name_evidence,
)
from src.llm_review import REDACTED_PARTY_NAME
from src.residential import (
    ResidentialCandidate,
    ResidentialIndex,
    is_individual_party,
    is_residential_complaint,
    property_address_key,
)

LANE_STOREFRONT = "storefront"
LANE_HOUSING = "housing"

VIA_NAME = "name"
VIA_ADDRESS = "address"
VIA_NICKNAME = "nickname"

# The most a candidate reached only through an office nickname may claim.
# Owner ruling 2026-10-07: a nickname match never earns HIGH.
NICKNAME_CAP = "MEDIUM"
# Housing never resolves on its own (D7): its best tier is a lead worth a look.
HOUSING_CAP = "MEDIUM"

NAME_NONE, NAME_SUPPORTED, NAME_EXACT = 0, 1, 2
ADDR_UNKNOWN, ADDR_WRONG_NUMBER, ADDR_SAME_STREET, ADDR_SAME_BUILDING = 0, 1, 2, 3

# Mirrors NUM_ALTERNATES in src/pipeline.py, which this module cannot import.
STOREFRONT_TOP_N = 3
MAX_HOUSING_NAMED = 3
MAX_HOUSING_LEADS = 3
MAX_CANDIDATES = 8

OFFICE_NAMES_PATH = "data/reference/office_names.csv"
LOCATIONS_PATH = "data/reference/dc_business_locations.csv"

TARGET_ENTITY = "entity"
TARGET_PROPERTY = "property"
TARGET_PARTY = "party"
TARGET_TYPES = (TARGET_ENTITY, TARGET_PROPERTY, TARGET_PARTY)
OFFICE_NAME_COLUMNS = ("nickname", "target_type", "target_id", "target_label", "note")

# A veto here removes the candidate from contention. House-number and suite
# differences stay eligible: the building still corroborates the name.
BLOCKING_VERDICTS = ("street_name_mismatch", "suffix_conflict", "registry_address_unverifiable")
CAUTION_VERDICTS = ("house_number_mismatch", "suite_conflict")

# Notes that mean the row's emptiness is deliberate: several respondents, junk,
# a sub-cluster that disagreed, or a ceiling that withholds every business.
# A nickname never overrides them.
NO_NICKNAME_PROMOTION_NOTES = frozenset({
    "multiple_businesses_named", "non_business_name", "subcluster_disagreement",
    "out_of_district", "address_names_no_street", "stronger_exact_challenger",
})

OUTPUT_COLUMNS = (
    "unified_candidates",
    "unified_top_lane",
    "unified_top_id",
    "unified_routed_lane",
    "unified_contested",
    "unified_nickname_hits",
)


def unified_search_enabled() -> bool:
    """True when the environment switch asks for the unified pass."""
    return os.environ.get(UNIFIED_SEARCH_ENV, "").strip().lower() in ("1", "true", "yes", "on")


_HOUSING_INDEX_CACHE: dict = {"key": None, "index": None}


def get_housing_index():
    """The housing index over the built sources, or None when none is built.

    Loading takes about half a minute, so the index is held for the process
    and rebuilt only when `sources_version` says a source file changed. The
    reviewer app holds its own cached index; this one serves the CLI and the
    evals, which have no app to hold it.
    """
    from src.residential_sources import build_index, sources_version

    key = sources_version()
    if key != _HOUSING_INDEX_CACHE["key"]:
        _HOUSING_INDEX_CACHE["index"] = None if key == "missing" else build_index()
        _HOUSING_INDEX_CACHE["key"] = key
    return _HOUSING_INDEX_CACHE["index"]


# ---------------------------------------------------------------------------
# The office name list
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OfficeNameEntry:
    nickname: str
    tokens: tuple[str, ...]
    target_type: str
    target_id: str
    target_label: str = ""
    note: str = ""


@dataclass(frozen=True)
class OfficeNames:
    """The parsed list, plus a note on every row that could not be used."""

    entries: tuple[OfficeNameEntry, ...] = ()
    problems: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.entries)

    def find_hits(self, entered_name: str, doc_freq: Optional[dict] = None) -> list[OfficeNameEntry]:
        """Entries whose nickname appears, word for word, anywhere in the name.

        The longest nickname claims its words first, so "XY" does not also
        fire inside "XY Realty" when "XY Realty" is listed. With `doc_freq`, a
        nickname made only of generic registry words ("Realty") is ignored,
        because it would match half the complaints.
        """
        tokens = name_tokens(entered_name)
        if not tokens or not self.entries:
            return []
        spans = []
        for entry in self.entries:
            n = len(entry.tokens)
            if doc_freq is not None and all(is_generic_token(t, doc_freq) for t in entry.tokens):
                continue
            for start in range(len(tokens) - n + 1):
                if tuple(tokens[start:start + n]) == entry.tokens:
                    spans.append((start, start + n, entry))
        spans.sort(key=lambda s: (-(s[1] - s[0]), s[0], s[2].nickname, s[2].target_type, s[2].target_id))
        claimed: list[tuple[int, int]] = []
        hits = []
        for start, end, entry in spans:
            if any(start >= c0 and end <= c1 and (c0, c1) != (start, end) for c0, c1 in claimed):
                continue
            claimed.append((start, end))
            hits.append(entry)
        return hits

    def stale_targets(self, reference_by_id: dict, index: Optional[ResidentialIndex]) -> list[OfficeNameEntry]:
        """Entries whose target is not in the registry or housing index now."""
        stale = []
        for entry in self.entries:
            if entry.target_type == TARGET_ENTITY:
                found = entry.target_id in reference_by_id
            elif index is None:
                found = False
            elif entry.target_type == TARGET_PROPERTY:
                found = bool(index.relationships_at(entry.target_id))
            else:
                found = bool(index.party_properties(entry.target_id))
            if not found:
                stale.append(entry)
        return stale


def parse_office_names(frame: pd.DataFrame) -> OfficeNames:
    """Build the list from a frame read as text; skip and report unusable rows."""
    missing = [c for c in OFFICE_NAME_COLUMNS[:3] if c not in frame.columns]
    if missing:
        raise ValueError("office name list is missing required columns: " + ", ".join(missing))
    entries, problems, seen = [], [], set()
    for number, row in enumerate(frame.to_dict("records"), start=2):  # row 1 is the header
        nickname = str(row.get("nickname") or "").strip()
        target_type = str(row.get("target_type") or "").strip().lower()
        target_id = str(row.get("target_id") or "").strip()
        tokens = tuple(name_tokens(nickname))
        if not tokens or not target_id:
            problems.append(f"row {number}: nickname or target_id is blank")
        elif target_type not in TARGET_TYPES:
            problems.append(f"row {number}: target_type {target_type!r} is not one of {', '.join(TARGET_TYPES)}")
        elif (tokens, target_type, target_id.upper()) in seen:
            problems.append(f"row {number}: duplicate of an earlier row")
        else:
            seen.add((tokens, target_type, target_id.upper()))
            if target_type == TARGET_PROPERTY:
                target_id = target_id.upper()
            entries.append(OfficeNameEntry(
                nickname=nickname, tokens=tokens, target_type=target_type, target_id=target_id,
                target_label=str(row.get("target_label") or "").strip(),
                note=str(row.get("note") or "").strip(),
            ))
    return OfficeNames(tuple(entries), tuple(problems))


_LOG = logging.getLogger(__name__)
_missing_list_reported: set = set()


def load_office_names(path: str = OFFICE_NAMES_PATH) -> OfficeNames:
    """Read the office list; a missing file is an empty list, logged once per path."""
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except FileNotFoundError:
        if path not in _missing_list_reported:
            _missing_list_reported.add(path)
            _LOG.warning(
                "no office list found at %s; unified search runs without office nicknames. "
                "Copy data/reference/office_names.example.csv to start one.", path,
            )
        return OfficeNames()
    return parse_office_names(frame)


# ---------------------------------------------------------------------------
# Location keys
# ---------------------------------------------------------------------------


def load_business_locations(path: str = LOCATIONS_PATH) -> dict[str, tuple[str, str]]:
    """entity_id -> (mar_id, ssl) from the registry's location side file."""
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except FileNotFoundError:
        return {}
    return {
        row.entity_id: (row.mar_id.strip(), row.ssl.strip())
        for row in frame.itertuples(index=False)
    }


@functools.lru_cache(maxsize=None)
def _address_key(address: str) -> str:
    return property_address_key(address) if address.strip() else ""


def _building_keys(mar_id: str = "", ssl: str = "", address: str = "", property_id: str = "") -> frozenset:
    """The durable keys that say two records sit in one building."""
    keys = set()
    if str(mar_id or "").strip():
        keys.add(f"MAR:{str(mar_id).strip().upper()}")
    if str(ssl or "").strip():
        keys.add(f"SSL:{str(ssl).strip().upper()}")
    if str(property_id or "").strip().upper().startswith(("MAR:", "SSL:")):
        keys.add(str(property_id).strip().upper())
    address_key = _address_key(str(address or ""))
    if address_key:
        keys.add(f"ADDR:{address_key}")
    return frozenset(keys)


# ---------------------------------------------------------------------------
# Candidates
# ---------------------------------------------------------------------------


@dataclass
class UnifiedCandidate:
    lane: str
    candidate_id: str
    name: str
    address: str
    via: set = field(default_factory=set)
    decided: bool = False
    decided_tier: str = ""
    role: str = ""
    source: str = ""
    lane_score: Optional[float] = None
    name_class: int = NAME_NONE
    # The name class the candidate earns from its own name, before an office
    # nickname lends it any. Zero means the nickname is the only name evidence.
    independent_name_class: int = NAME_NONE
    address_agreement: int = ADDR_UNKNOWN
    vetoes: list = field(default_factory=list)
    cautions: list = field(default_factory=list)
    mar_id: str = ""
    ssl: str = ""
    nicknames: list = field(default_factory=list)
    names: list = field(default_factory=list)
    # A housing party that is likely a natural person (see is_individual_party).
    individual: bool = False
    # Reached by a nickname that names the property, not a party (D7).
    property_targeted: bool = False
    keys: frozenset = frozenset()
    same_building_as: list = field(default_factory=list)
    explanation: str = ""

    @property
    def eligible(self) -> bool:
        return not self.vetoes

    @property
    def nickname_only(self) -> bool:
        return VIA_NICKNAME in self.via and self.independent_name_class == NAME_NONE

    @property
    def tier(self) -> str:
        if self.decided and self.decided_tier:
            return self.decided_tier
        if not self.eligible:
            return "REVIEW"
        if self.nickname_only:
            ok = self.address_agreement >= ADDR_SAME_STREET
            return NICKNAME_CAP if ok else "REVIEW"
        if self.lane == LANE_HOUSING:
            ok = self.name_class >= NAME_SUPPORTED and self.address_agreement == ADDR_SAME_BUILDING
            return HOUSING_CAP if ok else "REVIEW"
        return "REVIEW"

    @property
    def key(self) -> str:
        return f"{self.lane}:{self.candidate_id}"

    def to_dict(self) -> dict:
        # The serialised name withholds a likely natural person (D7). The in-memory
        # name still drives ranking and matching; role, source and id stay so a
        # reviewer can find the party.
        return {
            "lane": self.lane,
            "id": self.candidate_id,
            "name": REDACTED_PARTY_NAME if self.individual else self.name,
            "address": self.address,
            "role": self.role,
            "source": self.source,
            "tier": self.tier,
            "via": sorted(self.via),
            "decided": self.decided,
            "eligible": self.eligible,
            "vetoes": list(self.vetoes),
            "cautions": list(self.cautions),
            "name_class": self.name_class,
            "address_agreement": self.address_agreement,
            "lane_score": None if self.lane_score is None else round(float(self.lane_score), 1),
            "mar_id": self.mar_id,
            "ssl": self.ssl,
            "nicknames": list(self.nicknames),
            "same_building_as": list(self.same_building_as),
            "explanation": self.explanation,
        }


def _ref_like(entity_id: str, name: str, address: str):
    return types.SimpleNamespace(entity_id=entity_id, registered_name=name, address_line1=address)


def _cell(row, column: str) -> str:
    value = row.get(column)
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


class _RowEvidence:
    """What one complaint contributes to every candidate's checks."""

    def __init__(self, row, lookup_name: str, ctx, reference_df, index):
        self.name = _cell(row, "entered_business_name")
        self.address = _cell(row, "entered_address")
        self.lookup_name = lookup_name
        self.ctx = ctx
        self.reference_df = reference_df
        parsed = parse_address(self.address) if self.address else {}
        self.has_street = isinstance(parsed, dict) and "StreetName" in parsed
        point = None
        geocoder = getattr(index, "geocoder", None)
        if geocoder is not None and self.address:
            point = geocoder.geocode(self.address).point
        self.keys = _building_keys(
            mar_id=point.mar_id if point is not None else "",
            ssl=point.ssl if point is not None else "",
            address=self.address,
        )

    def check(self, cand: UnifiedCandidate, reference_df_for_quadrant) -> None:
        """Apply the pipeline's address vetoes and set the agreement level."""
        verdict = address_consistency_check(self.address, cand.address, self.ctx.suffix_index)
        if verdict in BLOCKING_VERDICTS:
            cand.vetoes.append(verdict)
        elif verdict in CAUTION_VERDICTS:
            cand.cautions.append(verdict)
        if conflicts_with_entered_address(
            self.address, _ref_like(cand.candidate_id, cand.name, cand.address), reference_df_for_quadrant
        ):
            cand.vetoes.append("quadrant_conflict")
        if self.keys & cand.keys:
            cand.address_agreement = ADDR_SAME_BUILDING
        elif not self.has_street or cand.vetoes:
            cand.address_agreement = ADDR_UNKNOWN
        elif verdict in CAUTION_VERDICTS:
            cand.address_agreement = ADDR_WRONG_NUMBER
        else:
            cand.address_agreement = ADDR_SAME_STREET

    @functools.cached_property
    def name_without_address(self) -> str:
        """The lookup name minus every word the entered address also uses."""
        in_address = set(normalize_name(self.address).split())
        return " ".join(t for t in normalize_name(self.lookup_name).split() if t not in in_address)

    def name_class_for(self, candidate_names: list[str], lane: str = LANE_STOREFRONT) -> int:
        """Exact name beats distinctive overlap beats nothing, over every name the candidate carries.

        The housing lane is selected by address, so for it the name is read
        without the words it shares with the address. It also accepts a
        candidate whose whole name, less its legal suffix, appears in what was
        typed ("Adams Investment Properties" for "ADAMS INVESTMENT PROPERTIES
        LLC"). Every word of such a name is generic to the registry, so the
        distinctive-overlap test alone would call it no evidence at all.
        """
        housing = lane == LANE_HOUSING
        query = self.name_without_address if housing else self.lookup_name
        query_tokens = set(normalize_name(query).split())
        best = NAME_NONE
        for candidate_name in candidate_names:
            if not normalize_name(candidate_name) or not query_tokens:
                continue
            if _is_exact_name_identity(query, candidate_name):
                return NAME_EXACT
            if not lacks_distinctive_name_evidence(
                query, _ref_like("", candidate_name, ""), self.ctx.doc_freq
            ):
                best = NAME_SUPPORTED
            elif housing and _core_in(candidate_name, query_tokens):
                best = NAME_SUPPORTED
        return best


# Words that make a name legal, not distinctive.
_LEGAL_TOKENS = frozenset({
    "LLC", "INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LLP", "LP", "PLLC", "PC", "THE",
})


def _core_in(candidate_name: str, query_tokens: set) -> bool:
    """True when two or more words of the candidate's name, less legal suffixes, all appear in the query."""
    core = [t for t in normalize_name(candidate_name).replace(".", "").replace(",", "").split()
            if t not in _LEGAL_TOKENS and (len(t) >= 2 or t.isdigit())]
    return len(core) >= 2 and set(core) <= query_tokens


def _storefront_candidate(entity_id: str, ref, locations: dict) -> UnifiedCandidate:
    mar_id, ssl = locations.get(entity_id, ("", ""))
    return UnifiedCandidate(
        lane=LANE_STOREFRONT,
        candidate_id=entity_id,
        name=str(ref.registered_name),
        names=[str(ref.registered_name)],
        address=str(ref.address_line1),
        mar_id=mar_id,
        ssl=ssl,
        keys=_building_keys(mar_id=mar_id, ssl=ssl, address=str(ref.address_line1)),
    )


def _housing_candidate(c: ResidentialCandidate) -> UnifiedCandidate:
    return UnifiedCandidate(
        lane=LANE_HOUSING,
        candidate_id=f"{c.property_id}|{c.party_id}|{c.party_role}|{c.source_record_id}",
        name=c.party_name,
        names=[c.party_name, *c.party_aliases],
        address=c.premise_address,
        role=c.party_role,
        source=c.source,
        lane_score=c.name_score,
        mar_id=c.mar_id,
        ssl=c.ssl,
        individual=is_individual_party(c.entity_type, c.party_name),
        keys=_building_keys(mar_id=c.mar_id, ssl=c.ssl, address=c.premise_address, property_id=c.property_id),
    )


def _add(pool: dict, cand: UnifiedCandidate, via: str, nickname: str = "") -> UnifiedCandidate:
    """Merge a candidate into the pool by lane and id, keeping every route to it."""
    existing = pool.get(cand.key)
    if existing is None:
        pool[cand.key] = existing = cand
    existing.via.add(via)
    if nickname and nickname not in existing.nicknames:
        existing.nicknames.append(nickname)
    return existing


def _gather_storefront(row, ev: _RowEvidence, reference_by_id: dict, locations: dict, pool: dict) -> None:
    entity_id = _cell(row, "entity_id")
    suggested = _cell(row, "suggested_entity_id")
    confidence = _cell(row, "confidence")
    ordered = [i for i in (entity_id, suggested) if i]
    runners = fuzzy_match(ev.lookup_name, ev.reference_df, top_n=STOREFRONT_TOP_N, name_choices=ev.ctx.name_choices)
    scores = {m.entity_id: float(m.score) for m in runners}
    ordered += [m.entity_id for m in runners]
    seen = set()
    for eid in ordered:
        if eid in seen or eid not in reference_by_id:
            continue
        seen.add(eid)
        ref = reference_by_id[eid]
        cand = _add(pool, _storefront_candidate(eid, ref, locations), VIA_NAME)
        cand.lane_score = scores.get(eid)
        if cand.lane_score is None:
            cand.lane_score = float(fuzz.WRatio(normalize_name(ev.lookup_name), normalize_name(str(ref.registered_name))))
        if eid == entity_id:
            cand.decided = True
            cand.decided_tier = confidence


def _gather_housing(row, ev: _RowEvidence, index, pool: dict) -> None:
    """The parties on file at the complaint's property: named ones first, then address-only leads."""
    if index is None:
        return
    found = index.lookup_complaint({"entered_address": ev.address, "entered_business_name": ev.name})
    named, leads = [], []
    for c in found:
        cand = _housing_candidate(c)
        named_by_name = ev.name_class_for(cand.names, LANE_HOUSING) >= NAME_SUPPORTED
        (named if named_by_name else leads).append(cand)
    for cand in named[:MAX_HOUSING_NAMED]:
        _add(pool, cand, VIA_NAME).via.add(VIA_ADDRESS)
    for cand in leads[:MAX_HOUSING_LEADS]:
        _add(pool, cand, VIA_ADDRESS)


def _gather_nicknames(hits: list[OfficeNameEntry], ev: _RowEvidence, reference_by_id: dict,
                      locations: dict, index, pool: dict) -> None:
    for entry in hits:
        if entry.target_type == TARGET_ENTITY:
            ref = reference_by_id.get(entry.target_id)
            if ref is not None:
                _add(pool, _storefront_candidate(entry.target_id, ref, locations), VIA_NICKNAME, entry.nickname)
        elif index is not None:
            if entry.target_type == TARGET_PROPERTY:
                property_ids, party_id = [entry.target_id], None
            else:
                property_ids = sorted(
                    index.party_properties(entry.target_id),
                    key=lambda p: (not (ev.keys & _building_keys(property_id=p)), p),
                )
                party_id = entry.target_id
            found = index.lookup_properties(
                property_ids[:MAX_HOUSING_NAMED], name=ev.name, party_id=party_id
            )
            for c in found[:MAX_HOUSING_NAMED]:
                cand = _add(pool, _housing_candidate(c), VIA_NICKNAME, entry.nickname)
                cand.property_targeted = cand.property_targeted or entry.target_type == TARGET_PROPERTY


def _finish(pool: dict, ev: _RowEvidence) -> list[UnifiedCandidate]:
    """Score the evidence on every candidate: name class, vetoes, address agreement."""
    cands = list(pool.values())
    for cand in cands:
        cand.independent_name_class = ev.name_class_for(cand.names, cand.lane)
        cand.name_class = cand.independent_name_class
        if VIA_NICKNAME in cand.via:
            cand.name_class = max(cand.name_class, NAME_SUPPORTED)
        quadrant_frame = ev.reference_df if cand.lane == LANE_STOREFRONT else None
        ev.check(cand, quadrant_frame)
    _link_buildings(cands)
    return cands


def _link_buildings(cands: list[UnifiedCandidate]) -> None:
    """Note every cross-lane pair that shares a MAR ID, SSL or street address key."""
    for a in cands:
        others = [b for b in cands if b.lane != a.lane and a.keys & b.keys]
        a.same_building_as = [b.key for b in others]
        if others:
            shared = sorted(k for k in a.keys if any(k in b.keys for b in others) and not k.startswith("ADDR:"))
            via = shared[0] if shared else "address"
            a.explanation = (
                f"Same building as {', '.join(sorted({b.name for b in others})[:2])} ({via}). "
                "Listed side by side; the records are not merged."
            )


def _evidence(c: UnifiedCandidate) -> tuple:
    """What a candidate's evidence is worth; larger is stronger."""
    return (int(c.eligible), int(c.name_class >= NAME_SUPPORTED), c.address_agreement, c.name_class)


def _sort_key(routed_housing: bool, include_decided: bool):
    def key(c: UnifiedCandidate):
        route = int((c.lane == LANE_HOUSING) == routed_housing)
        return (
            -int(c.decided) if include_decided else 0,
            tuple(-v for v in _evidence(c)),
            -route,
            -(c.lane_score if c.lane_score is not None else -1.0),
            c.lane,
            c.candidate_id,
        )
    return key


def rank_candidates(cands: list[UnifiedCandidate], routed_housing: bool) -> list[UnifiedCandidate]:
    return sorted(cands, key=_sort_key(routed_housing, include_decided=True))


def _contested(cands: list[UnifiedCandidate]) -> bool:
    decided = [c for c in cands if c.decided]
    if not decided:
        return False
    return any(_evidence(c) > _evidence(decided[0]) for c in cands if not c.decided)


def search_row(row, ctx, reference_df, *, index, office_names, locations) -> dict:
    """The ranked list for one complaint, and the facts a caller needs from it."""
    reference_by_id = ctx.reference_by_id
    name = _cell(row, "entered_business_name")
    lookup_name = expand_business_alias(name)
    ev = _RowEvidence(row, lookup_name, ctx, reference_df, index)
    has_entity = bool(_cell(row, "entity_id"))
    routed_housing = bool(is_residential_complaint(row)) and not has_entity

    pool: dict = {}
    _gather_storefront(row, ev, reference_by_id, locations, pool)
    _gather_housing(row, ev, index, pool)
    hits = office_names.find_hits(name, ctx.doc_freq) if office_names is not None else []
    _gather_nicknames(hits, ev, reference_by_id, locations, index, pool)
    cands = _finish(pool, ev)
    ranked = rank_candidates(cands, routed_housing)[:MAX_CANDIDATES]
    contested = _contested(cands)
    return {
        "ranked": ranked,
        "routed_lane": LANE_HOUSING if routed_housing else LANE_STOREFRONT,
        "contested": contested,
        "hits": hits,
        "evidence": ev,
    }


def _promotion(row, found: dict) -> Optional[UnifiedCandidate]:
    """The nickname-only candidate that may lift an unresolved row, or None."""
    if _cell(row, "entity_id") or _cell(row, "confidence") not in ("REVIEW", "NO_MATCH"):
        return None
    if _cell(row, "resolution_notes") in NO_NICKNAME_PROMOTION_NOTES:
        return None
    if tier_rank(ceiling_for(found["evidence"].address)[0]) < tier_rank("MEDIUM"):
        return None
    ranked = found["ranked"]
    if not ranked:
        return None
    top = ranked[0]
    promotable = [c for c in ranked if c.nickname_only and c.eligible and c.tier == NICKNAME_CAP]
    if top in promotable and len({_target(c) for c in promotable}) == 1:
        return top
    return None


def _target(c: UnifiedCandidate) -> tuple:
    """What a reviewer would record: a business, or a housing property whatever party it lists."""
    if c.lane == LANE_HOUSING:
        return (c.lane, c.candidate_id.split("|")[0])
    return (c.lane, c.candidate_id)


def _housing_suggestion(winner: UnifiedCandidate, found: dict, index) -> tuple[str, str]:
    """The name and address a housing promotion suggests.

    A property-targeted nickname never names a likely natural person (D7).
    Its suggestion is the property's first non-individual party, or else the
    property address under the withheld label the LLM path uses. A nickname
    that targets a party by id keeps the party's own name.
    """
    if not (winner.individual and winner.property_targeted):
        return winner.name, winner.address
    property_key = winner.candidate_id.split("|")[0]
    for party in index.lookup_properties([property_key], name=found["evidence"].name):
        if not is_individual_party(party.entity_type, party.party_name):
            return party.party_name, party.premise_address
    return REDACTED_PARTY_NAME, winner.address


def apply_unified_search(result_df: pd.DataFrame, reference_df: pd.DataFrame, ctx, *,
                         index=None, office_names: Optional[OfficeNames] = None,
                         locations: Optional[dict] = None) -> pd.DataFrame:
    """Add the `OUTPUT_COLUMNS` to a finished result and apply the one allowed promotion.

    `ctx` is the pipeline's `decision.Context`. `index` is a
    `ResidentialIndex` or None. Every other column is returned as it came in,
    except the cells of a promoted row (see the module docstring).
    """
    out = result_df.copy()
    office_names = office_names if office_names is not None else load_office_names()
    locations = locations if locations is not None else load_business_locations()
    columns: dict[str, list] = {c: [] for c in OUTPUT_COLUMNS}
    promotions: dict = {}
    for idx, row in out.iterrows():
        found = search_row(row, ctx, reference_df, index=index, office_names=office_names, locations=locations)
        ranked = found["ranked"]
        columns["unified_candidates"].append(json.dumps([c.to_dict() for c in ranked], sort_keys=True))
        columns["unified_top_lane"].append(ranked[0].lane if ranked else "")
        columns["unified_top_id"].append(ranked[0].candidate_id if ranked else "")
        columns["unified_routed_lane"].append(found["routed_lane"])
        columns["unified_contested"].append(found["contested"])
        columns["unified_nickname_hits"].append("; ".join(dict.fromkeys(h.nickname for h in found["hits"])))
        winner = _promotion(row, found)
        if winner is not None:
            promotions[idx] = (winner, _housing_suggestion(winner, found, index)
                               if winner.lane == LANE_HOUSING else None)
    for column, values in columns.items():
        out[column] = values
    if promotions:
        # An all-empty column can arrive as float64, which refuses text.
        for column in ("entity_id", "suggested_entity_id", "suggested_name", "suggested_address",
                       "confidence", "resolution_notes"):
            out[column] = out[column].astype(object)
    for idx, (winner, housing_name) in promotions.items():
        out.at[idx, "suggested_entity_id"] = None
        out.at[idx, "confidence"] = NICKNAME_CAP
        if winner.lane == LANE_HOUSING:
            out.at[idx, "suggested_name"] = housing_name[0]
            out.at[idx, "suggested_address"] = housing_name[1]
            out.at[idx, "resolution_notes"] = "office_nickname_housing"
            continue
        ref = ctx.reference_by_id[winner.candidate_id]
        out.at[idx, "entity_id"] = winner.candidate_id
        out.at[idx, "suggested_name"] = str(ref.registered_name)
        out.at[idx, "suggested_address"] = str(ref.address_line1)
        out.at[idx, "resolution_notes"] = "office_nickname"
    return out
