"""Decide a complaint's outcome from its resolved proposal and the evidence.

``process_complaints`` works in two phases. Resolution (name match, the two
name-only vetoes, address-assisted disambiguation) produces a *proposal*: an
entity, a first tier and a provenance note. This module is the second phase:
``decide`` passes that proposal through ``STAGES``, an ordered chain of pure
functions, and returns the outcome.

Each stage reads the decision so far and the complaint's ``Evidence`` and
returns a new decision, recording the rule it applied in ``fired``. Order is
policy: a stage sees what earlier stages did, and the last stage to act
decides. ``STAGES`` is the one place that order lives, and
``tests/test_decision.py`` checks it against ``RULES`` in
``src/confidence_policy.py``.

Evidence is computed lazily, so a stage that never runs costs nothing.
"""

import dataclasses
import functools
from dataclasses import dataclass
from typing import Any, Callable, Optional

from src.clean_addresses import (
    entered_zip,
    is_intersection_address,
    is_out_of_district,
    names_no_location,
    names_no_street,
    names_street_without_number,
    parse_address,
    standardize_address,
)
from src.clean_names import (
    name_tokens,
    names_multiple_businesses,
    names_non_business_content,
    names_residential_rental,
    normalize_name,
)
from src.config import RESIDENTIAL_RENTAL_WORDS
from src.confidence_policy import apply_ceilings
from src.disambiguate import (
    _is_exact_name_identity,
    address_consistency_check,
    find_colocated_businesses,
    find_stronger_assignment_challenger,
    has_lone_word_overlap,
    partial_name_evidence,
    references_known_brand,
)

MAX_ADDRESS_LEADS = 6  # cap co-located businesses listed for one address (busy office towers)

_ADDRESS_VETOES = ("street_name_mismatch", "suffix_conflict", "registry_address_unverifiable")
_ADDRESS_DEMOTIONS = ("house_number_mismatch", "suite_conflict")

# Words in a registered name that say nothing about the brand.
_NON_BRAND_TOKENS = frozenset({
    "LLC", "INC", "CO", "CORP", "CORPORATION", "COMPANY", "THE", "LTD", "LLP",
    "STORE", "STORES", "LOC", "DOS",
})


def _brand_tokens(name) -> frozenset:
    tokens = normalize_name(name if isinstance(name, str) else "").replace("'", "").split()
    return frozenset(t for t in tokens if not any(ch.isdigit() for ch in t) and t not in _NON_BRAND_TOKENS)


# The registry's brand-token index, built once per reference_by_id.
_BRAND_INDEX: dict = {}


def _brand_index(reference_by_id) -> dict:
    key = id(reference_by_id)
    if key not in _BRAND_INDEX:
        index: dict = {}
        for entity_id, r in reference_by_id.items():
            for t in _brand_tokens(r.registered_name):
                index.setdefault(t, set()).add(entity_id)
        _BRAND_INDEX.clear()
        _BRAND_INDEX[key] = index
    return _BRAND_INDEX[key]


@dataclass(frozen=True)
class Decision:
    entity_id: Optional[str]
    suggested_entity_id: Optional[str]
    suggested_name: Any
    suggested_address: Any
    confidence: str
    resolution_note: str
    address_lead: str = ""
    fired: tuple = ()

    def apply(self, rule: str, **changes) -> "Decision":
        return dataclasses.replace(self, fired=self.fired + (rule,), **changes)


@dataclass(frozen=True)
class Context:
    """The run's once-built registry indexes."""

    reference_by_id: dict
    doc_freq: dict
    name_index: dict
    address_index: dict
    suffix_index: dict
    name_choices: Any
    registry_tokens: dict
    overlap_index: dict
    exact_token_entity_index: dict


class Evidence:
    """Facts about one complaint, each computed on first use."""

    def __init__(self, row, lookup_name: str, candidates: list, ctx: Context):
        self.row = row
        self.lookup_name = lookup_name
        self.candidates = candidates
        self.ctx = ctx

    @functools.cached_property
    def entered_address(self):
        return standardize_address(parse_address(self.row.entered_address))

    @functools.cached_property
    def entered_name(self):
        return normalize_name(self.row.entered_business_name)

    def registry_address(self, entity_id):
        """The registry's canonical address, keeping a unit the complainant
        entered when the registry names none. A registry unit wins, because a
        different entered unit is a suite_conflict the reviewer resolves."""
        r = self.ctx.reference_by_id[entity_id]
        parsed = parse_address(f"{r.address_line1}, {r.city}, {r.state} {r.zip}")
        entered = self.entered_parsed
        if (
            isinstance(parsed, dict)
            and not parsed.get("OccupancyIdentifier")
            and entered.get("OccupancyIdentifier")
        ):
            parsed = dict(parsed)
            parsed["OccupancyIdentifier"] = entered["OccupancyIdentifier"]
            if entered.get("OccupancyType"):
                parsed["OccupancyType"] = entered["OccupancyType"]
        return standardize_address(parsed)

    @functools.cached_property
    def entered_parsed(self) -> dict:
        address = self.row.entered_address
        # An intersection's cross street is sometimes tagged as a unit.
        if not isinstance(address, str) or not address.strip() or is_intersection_address(address):
            return {}
        parsed = parse_address(address)
        if not isinstance(parsed, dict):
            return {}
        # A street-only entry ("Apt 719, Wynton Pl NE") fails the core-field
        # check yet still tags its unit reliably when type and number agree.
        if "error" in parsed and not (parsed.get("OccupancyType") and parsed.get("OccupancyIdentifier")):
            return {}
        return parsed

    def chain_branches(self, entity_id) -> dict:
        """Registry premises sharing ``entity_id``'s brand: every entity whose
        name carries all of its brand words, one per street address, keyed by
        address. Store numbers and legal words are ignored, so "GIANT FOOD #378"
        and "GIANT FOOD STORE #375" are branches of one brand."""
        refs = self.ctx.reference_by_id
        brand = _brand_tokens(refs[entity_id].registered_name)
        if not brand:
            return {}
        index = _brand_index(refs)
        ids = set.intersection(*(index.get(t, set()) for t in brand))
        branches: dict = {}
        for eid in sorted(ids):
            line = str(refs[eid].address_line1 or "").strip().upper()
            if line:
                branches.setdefault(line, eid)
        return branches

    def address_verdict(self, entity_id) -> str:
        return address_consistency_check(
            self.row.entered_address,
            self.ctx.reference_by_id[entity_id].address_line1,
            self.ctx.suffix_index,
        )

    def lone_word_overlap(self, entity_id) -> bool:
        return has_lone_word_overlap(
            self.row.entered_business_name,
            self.ctx.reference_by_id[entity_id].registered_name,
            self.ctx.doc_freq,
        )

    def partial_name(self, entity_id) -> tuple[bool, bool]:
        return partial_name_evidence(
            self.row.entered_business_name,
            self.ctx.reference_by_id[entity_id].registered_name,
            self.ctx.doc_freq,
        )

    def exact_identity_with(self, entity_id) -> bool:
        return _is_exact_name_identity(
            self.row.entered_business_name,
            self.ctx.reference_by_id[entity_id].registered_name,
        )

    def challenger(self, entity_id):
        c = self.ctx
        return find_stronger_assignment_challenger(
            self.lookup_name,
            self.row.entered_address,
            entity_id,
            doc_freq=c.doc_freq,
            registry_tokens=c.registry_tokens,
            exact_token_entity_index=c.exact_token_entity_index,
            reference_by_id=c.reference_by_id,
            overlap_index=c.overlap_index,
        )

    @functools.cached_property
    def names_no_street(self) -> bool:
        return names_no_street(self.row.entered_address)

    @functools.cached_property
    def out_of_district(self) -> bool:
        return is_out_of_district(self.row.entered_address)

    @functools.cached_property
    def colocated_lead(self) -> str:
        colocated = find_colocated_businesses(self.row.entered_address, self.ctx.address_index)
        names = [f"{r.registered_name} [{r.entity_id}]" for r in colocated]
        if len(names) > MAX_ADDRESS_LEADS:
            hidden = len(names) - MAX_ADDRESS_LEADS
            names = names[:MAX_ADDRESS_LEADS] + [f"(+{hidden} more)"]
        return "; ".join(names)

    @functools.cached_property
    def non_business_name(self) -> bool:
        return names_non_business_content(
            self.row.entered_business_name, self.ctx.name_choices.registered_names
        )

    @functools.cached_property
    def residential_rental(self) -> bool:
        return names_residential_rental(self.row.entered_business_name)

    @functools.cached_property
    def street_without_number(self) -> bool:
        return names_street_without_number(self.row.entered_address)

    @functools.cached_property
    def exact_name_identity(self) -> bool:
        return any(
            _is_exact_name_identity(self.row.entered_business_name, c.registered_name)
            for c in self.candidates
        )

    @functools.cached_property
    def references_known_brand(self) -> bool:
        return references_known_brand(
            self.row.entered_business_name,
            self.ctx.doc_freq,
            self.ctx.name_index,
            candidate_names=[c.registered_name for c in self.candidates],
        )

    @functools.cached_property
    def multiple_businesses(self) -> bool:
        return names_multiple_businesses(self.row.entered_business_name, self.ctx.name_choices)


def _withhold(d: Decision, ev: Evidence, rule: str, note: str) -> Decision:
    """Hold a resolved entity back as a reviewer suggestion."""
    return d.apply(
        rule,
        suggested_entity_id=d.entity_id,
        entity_id=None,
        resolution_note=note,
        suggested_name=ev.entered_name,
        suggested_address=ev.entered_address,
        confidence="REVIEW",
    )


# ---------------------------------------------------------------------------
# Stages, in order
# ---------------------------------------------------------------------------


def address_consistency(d: Decision, ev: Evidence) -> Decision:
    """R4-R8. Check a resolved match against the registry's address.

    A different street, a conflicting street type, or an unparseable registry
    address withholds the match: nothing corroborates the name. A wrong house
    number or suite on the right street caps HIGH at MEDIUM, because the
    building still corroborates the name and a human only confirms the door.
    A consistent address is replaced by the registry's canonical one, which
    corrects typos and keeps any unit the complainant entered.
    """
    if d.entity_id is None:
        return d
    verdict = ev.address_verdict(d.entity_id)
    if verdict in _ADDRESS_VETOES:
        return _withhold(d, ev, verdict, verdict)
    registry_address = ev.registry_address(d.entity_id)
    if verdict in _ADDRESS_DEMOTIONS:
        return d.apply(
            verdict,
            suggested_address=registry_address,
            confidence="MEDIUM" if d.confidence == "HIGH" else d.confidence,
            resolution_note=d.resolution_note or verdict,
        )
    return dataclasses.replace(d, suggested_address=registry_address)


def lone_word_overlap(d: Decision, ev: Evidence) -> Decision:
    """R8a. Cap HIGH at MEDIUM when one rare shared word is the only name link.

    Resolution grants HIGH for any distinctive-word overlap plus a matching
    house number. When that word occurs in a single registry name and both
    names carry other distinctive words, the number identifies a building and
    the name may belong to a neighbour. A reviewer confirms the tenant."""
    if d.entity_id is None or d.confidence != "HIGH":
        return d
    if not ev.lone_word_overlap(d.entity_id):
        return d
    return d.apply("lone_word_overlap", confidence="MEDIUM",
                   resolution_note=d.resolution_note or "lone_word_overlap")


def chain_location(d: Decision, ev: Evidence) -> Decision:
    """Step 1 policy: a chain name without a location is REVIEW. When the
    matched business has two or more registry premises and the complaint gives
    no street (blank, or only city, state and ZIP), the name cannot pick a
    branch. A ZIP that holds exactly one branch picks it, at MEDIUM because no
    house number confirms it (C1); otherwise the row goes to a reviewer with no
    branch suggested, since any one would be a guess."""
    address = ev.row.entered_address
    if d.entity_id is None or not names_no_location(address):
        return d
    branches = ev.chain_branches(d.entity_id)
    if len(branches) < 2:
        return d
    zip5 = entered_zip(address)
    in_zip = [eid for eid in branches.values()
              if zip5 and str(ev.ctx.reference_by_id[eid].zip).strip()[:5] == zip5]
    if len(in_zip) == 1:
        eid = in_zip[0]
        return d.apply(
            "chain_branch_by_zip",
            entity_id=eid,
            suggested_name=ev.ctx.reference_by_id[eid].registered_name,
            suggested_address=ev.registry_address(eid),
            confidence="MEDIUM",
            resolution_note="chain_branch_by_zip",
        )
    return d.apply(
        "chain_without_location",
        entity_id=None,
        suggested_entity_id=None,
        suggested_name=ev.entered_name,
        suggested_address=ev.entered_address,
        confidence="REVIEW",
        resolution_note="chain_without_location",
    )


def partial_name_no_address(d: Decision, ev: Evidence) -> Decision:
    """R9c (owner-approved 2026-10-18, extends C1/D10). A partial name with no
    address never reaches MEDIUM. When the complaint gives no street, only the
    name can identify the business, so a match whose registry name holds an
    unexplained distinctive word, or rests on a fuzzy token pair alone, is
    withheld as a suggestion. An exact name identity is exempt."""
    if d.entity_id is None or d.confidence not in ("HIGH", "MEDIUM"):
        return d
    if not names_no_location(ev.row.entered_address) or ev.exact_identity_with(d.entity_id):
        return d
    leftover, typo_only = ev.partial_name(d.entity_id)
    if not (leftover or typo_only):
        return d
    return _withhold(d, ev, "partial_name_no_address", "partial_name_no_address")


def partial_name_wrong_number(d: Decision, ev: Evidence) -> Decision:
    """R9d. A MEDIUM that survived only because the house number differs is
    withheld when the registry name holds an unexplained distinctive word: the
    street is the only agreement, and nothing else says this is the business."""
    if d.entity_id is None or d.confidence != "MEDIUM" or d.resolution_note != "house_number_mismatch":
        return d
    if ev.exact_identity_with(d.entity_id):
        return d
    leftover, _ = ev.partial_name(d.entity_id)
    if not leftover:
        return d
    return _withhold(d, ev, "partial_name_wrong_number", "partial_name_wrong_number")


def stronger_challenger(d: Decision, ev: Evidence) -> Decision:
    """R9. Withhold when a different registry entity is independently better
    supported. The challenger may itself carry a quadrant conflict, so it is
    never assigned automatically."""
    if d.entity_id is None or d.confidence not in ("HIGH", "MEDIUM"):
        return d
    if ev.challenger(d.entity_id) is None:
        return d
    return _withhold(d, ev, "stronger_exact_challenger", "stronger_exact_challenger")


def ceilings(d: Decision, ev: Evidence) -> Decision:
    """R10-R11. Ceilings C1 (no house number, D10) and C2 (intersection). A
    unique name match can reach HIGH without any address check, so the cap
    runs after every resolution path. A row that resolution already left at
    MEDIUM without a reason is given the ceiling's code, since the ceiling
    alone rules out HIGH."""
    if d.confidence == "MEDIUM" and not d.resolution_note:
        _, code = apply_ceilings("HIGH", ev.row.entered_address)
        return d.apply(code, resolution_note=code) if code else d
    confidence, code = apply_ceilings(d.confidence, ev.row.entered_address)
    if not code:
        return d
    return d.apply(code, confidence=confidence, resolution_note=d.resolution_note or code)


def no_street(d: Decision, ev: Evidence) -> Decision:
    """R12 (ceiling C3). An address naming no street ("Union Market near 5th
    and Neal") cannot contradict a name match, but it cannot corroborate one
    either, so the match rests on the name alone. Applied to MEDIUM as well as
    HIGH: the deficiency is in the evidence, not its degree. The suggestion
    keeps the complaint's own address, never the candidate's, because on
    export it becomes the final address of an undecided row."""
    if d.entity_id is None or d.confidence not in ("HIGH", "MEDIUM"):
        return d
    if not ev.names_no_street:
        return d
    return _withhold(d, ev, "address_names_no_street", "address_names_no_street")


def out_of_district(d: Decision, ev: Evidence) -> Decision:
    """R13 (ceiling C4). An address in another jurisdiction.

    A resolved row is held at REVIEW: the name match is evidence, but the
    address contradicts it. An unresolved row goes to NO_MATCH with its
    vetoed candidate cleared, because a NO_MATCH reaches no reviewer and a DC
    candidate beside a Virginia address would assert what this rule denies.
    """
    if not ev.out_of_district:
        return d
    if d.entity_id is not None:
        return _withhold(d, ev, "out_of_district", "out_of_district")
    if d.confidence not in ("REVIEW", "NO_MATCH"):
        return d
    return d.apply(
        "out_of_district",
        suggested_entity_id=None,
        resolution_note="out_of_district",
        suggested_name=ev.entered_name,
        suggested_address=ev.entered_address,
        confidence="NO_MATCH",
    )


def colocated_lead(d: Decision, ev: Evidence) -> Decision:
    """R1 (lead). If nothing resolved, list whoever is registered at the
    entered street number, often the parent establishment a shop is licensed
    under ("Lincoln's Waffle Shop" at 504 10th St NW). It never sets an
    entity: a shared address does not prove identity. A NO_MATCH with a
    business on record there becomes REVIEW, since a human now has something
    concrete to weigh. Skipped outside DC, where a shared street number is a
    coincidence of two jurisdictions."""
    if d.entity_id is not None or d.confidence not in ("REVIEW", "NO_MATCH"):
        return d
    if ev.out_of_district:
        return d
    lead = ev.colocated_lead
    if not lead:
        return d
    if d.confidence == "NO_MATCH":
        return d.apply("colocated_lead", address_lead=lead, confidence="REVIEW")
    return dataclasses.replace(d, address_lead=lead)


def non_business_name(d: Decision, ev: Evidence) -> Decision:
    """R14. Owner ruling 2026-09-16: a name field holding contact details, a
    URL, keyboard mash or a wholly generic web-seller description, with
    nothing corroborating or contradicting it, leaves nothing to decide. A
    co-located lead is corroboration. Only the two neutral REVIEW notes
    qualify; every other note names a concrete contradiction."""
    if not (
        d.entity_id is None
        and d.confidence == "REVIEW"
        and not d.address_lead
        and d.resolution_note in ("", "address_names_no_street")
        and ev.non_business_name
    ):
        return d
    return d.apply(
        "non_business_name",
        suggested_entity_id=None,
        resolution_note="non_business_name",
        confidence="NO_MATCH",
    )


def rental_vocabulary_only(d: Decision, ev: Evidence) -> Decision:
    """R14a. A residential-rental complaint cannot match a registry row on
    rental vocabulary alone. The registry excludes housing licences, so a
    word like "landlord" is rare in it only by construction. When it is the
    one thing the entered name shares with the matched registered name, the
    match is a coincidence of vocabulary, and a same-street address cannot
    redeem it. A shared brand word or an exact name identity does.

    The resolution phase never reaches ``junk_floor``'s residential test for
    such a row, because address-assisted disambiguation had already assigned
    an entity (TENANT-1, T015).
    """
    if d.entity_id is None or not ev.residential_rental or ev.exact_name_identity:
        return d
    registered = ev.ctx.reference_by_id[d.entity_id].registered_name
    shared = set(name_tokens(ev.row.entered_business_name)) & set(name_tokens(registered))
    shared -= _NON_BRAND_TOKENS
    if not shared or not shared <= RESIDENTIAL_RENTAL_WORDS:
        return d
    return d.apply(
        "rental_vocabulary_only",
        suggested_entity_id=None,
        entity_id=None,
        suggested_name=ev.entered_name,
        suggested_address=ev.entered_address,
        resolution_note="rental_vocabulary_only",
        confidence="NO_MATCH",
    )


def junk_floor(d: Decision, ev: Evidence) -> Decision:
    """R1 (floor). A REVIEW that survived every path can still be a
    coincidental tie on generic vocabulary ("the best" grazing unrelated
    "...BEST..." names). With the address exhausted, no co-located lead, and
    no distinctive brand evidence, there is nothing to review.

    Four exceptions keep a row at REVIEW:
    - a partial address ("13th St NW") was never checkable, so its silence
      is not evidence (scoreboard row 26);
    - an exact name identity is the strongest name evidence there is
      (C668/C670);
    - brand evidence, except for a residential rental name, whose words are
      rare in the storefront registry because housing licences are kept out
      of it (D7; scoreboard row 27);
    - a co-located lead, except for a residential rental complaint, whose
      subject is a housing property the storefront registry does not hold
      (scoreboard row 28). Dropping the lead conjunct outright moves 30 of
      486 rows and costs about 13 Tier A rows.

    A rental row's NO_MATCH here is the storefront lane's answer only. The
    residential step that runs after the pipeline still resolves its property
    and may name a party (src/residential_evidence.py, D7).

    The brand check runs last and only for rows that reach it: it builds a
    possessive-canonical index and is expensive (PERF track, EVAL_ARCHIVE.md).
    The cleared note and suggestion go together: a "quadrant_conflict" note
    claims a name match that this floor has just withdrawn.
    """
    if d.entity_id is not None or d.confidence != "REVIEW":
        return d
    if d.address_lead and not ev.residential_rental:
        return d
    if ev.street_without_number or ev.exact_name_identity:
        return d
    has_brand_evidence = (
        not d.address_lead and ev.references_known_brand and not ev.residential_rental
    )
    if has_brand_evidence:
        return d
    return d.apply(
        "junk_floor", suggested_entity_id=None, resolution_note="", confidence="NO_MATCH"
    )


def multiple_businesses(d: Decision, ev: Evidence) -> Decision:
    """R15. A respondent field naming several independently matchable
    businesses cannot honestly resolve to one of them. Splitting waits for
    the Salesforce respondent_id, so the best candidate stays a suggestion."""
    if not ev.multiple_businesses:
        return d
    return d.apply(
        "multiple_businesses_named",
        suggested_entity_id=d.entity_id if d.entity_id is not None else d.suggested_entity_id,
        entity_id=None,
        suggested_name=ev.entered_name,
        suggested_address=ev.entered_address,
        confidence="REVIEW",
        resolution_note="multiple_businesses_named",
    )


STAGES: tuple[Callable[[Decision, Evidence], Decision], ...] = (
    address_consistency,
    lone_word_overlap,
    stronger_challenger,
    chain_location,
    partial_name_no_address,
    partial_name_wrong_number,
    ceilings,
    no_street,
    out_of_district,
    colocated_lead,
    non_business_name,
    rental_vocabulary_only,
    junk_floor,
    multiple_businesses,
)


def decide(proposal: Decision, ev: Evidence) -> Decision:
    d = proposal
    for stage in STAGES:
        d = stage(d, ev)
    return d
