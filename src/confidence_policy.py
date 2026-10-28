"""The confidence policy: ceilings the owner signs, and the rule table the code must follow.

The policy has two layers (ARCHITECTURE.md, "Confidence policy").

Ceilings (layer A) state the highest tier a complaint may earn, judged from
the complaint's own text alone. They never consult the registry or the path
the pipeline took, so a registry refresh cannot move them. A row's ceiling is
the lowest ceiling among those that apply.

The rule table (layer B) lists every reason code the pipeline writes to
``resolution_notes``, in the order the code applies them, with the tiers each
code may produce and the function that sets it. It is the specification that
``tests/test_confidence_policy.py`` holds the pipeline to.

The invariant joining them: no pipeline output and no Tier A label may sit
above its ceiling.
"""

from dataclasses import dataclass
from typing import Callable, Optional

from src.clean_addresses import (
    has_house_number,
    is_intersection_address,
    is_out_of_district,
    names_no_street,
)

TIERS = ("NO_MATCH", "REVIEW", "MEDIUM", "HIGH")
_RANK = {tier: rank for rank, tier in enumerate(TIERS)}


def tier_rank(tier: str) -> int:
    return _RANK[tier]


def lower_tier(a: str, b: str) -> str:
    return a if _RANK[a] <= _RANK[b] else b


# ---------------------------------------------------------------------------
# Layer A: ceilings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Ceiling:
    id: str
    rule: str
    max_tier: str
    applies: Callable[[Optional[str]], bool]
    # "signed" means an owner decision stands behind it; "proposed" means it
    # restates current behaviour and awaits the owner's signature.
    status: str
    authority: str
    # Written to resolution_notes when this ceiling lowers a row's tier and no
    # earlier rule has named a reason.
    reason_code: str


def _addr(value) -> str:
    return value if isinstance(value, str) else ""


CEILINGS: tuple[Ceiling, ...] = (
    Ceiling(
        id="C1",
        rule="A complaint without a house number, or with a blank address, never earns HIGH.",
        max_tier="MEDIUM",
        applies=lambda address: not has_house_number(_addr(address)),
        status="signed",
        authority="D10, owner ruling 2026-09-24",
        reason_code="no_house_number",
    ),
    Ceiling(
        id="C2",
        rule="An intersection or cross-street address never earns HIGH.",
        max_tier="MEDIUM",
        applies=lambda address: is_intersection_address(_addr(address)),
        status="signed",
        authority="owner signed 2026-09-24",
        reason_code="intersection_address",
    ),
    Ceiling(
        id="C3",
        rule="An address that names no street (a landmark or market) never resolves to a business.",
        max_tier="REVIEW",
        applies=lambda address: bool(_addr(address).strip()) and names_no_street(_addr(address)),
        status="signed",
        authority="owner signed 2026-09-24",
        reason_code="address_names_no_street",
    ),
    Ceiling(
        id="C4",
        rule="An address outside DC never resolves to a business.",
        max_tier="REVIEW",
        applies=lambda address: is_out_of_district(_addr(address)),
        status="signed",
        authority="owner signed 2026-09-24",
        reason_code="out_of_district",
    ),
)


def ceiling_for(address) -> tuple[str, tuple[str, ...]]:
    """The highest tier ``address`` permits, and the ids of the ceilings that set it."""
    tier = "HIGH"
    hits = []
    for c in CEILINGS:
        if c.applies(address):
            hits.append(c.id)
            tier = lower_tier(tier, c.max_tier)
    return tier, tuple(hits)


def apply_ceilings(confidence: str, address) -> tuple[str, str]:
    """Lower a resolved row's tier to its MEDIUM-level ceilings.

    Returns the new tier and the reason code of the ceiling that lowered it,
    or the tier unchanged and "".

    Only ceilings at MEDIUM are enforced here, because lowering HIGH to MEDIUM
    keeps the entity and needs no other column to change. A ceiling at REVIEW
    or below must also withdraw the entity and rewrite the note, which the
    pipeline's own nets do; the invariant test guards those.
    """
    if confidence != "HIGH":
        return confidence, ""
    # C2 is checked before C1: an intersection also lacks a house number, and
    # "intersection_address" is the more specific reason.
    for c in sorted(CEILINGS, key=lambda c: c.id != "C2"):
        if c.max_tier == "MEDIUM" and c.applies(address):
            return "MEDIUM", c.reason_code
    return confidence, ""


# ---------------------------------------------------------------------------
# Layer B: the rule table
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    id: str
    reason_code: str
    tiers: frozenset
    when: str
    site: str


def _t(*tiers: str) -> frozenset:
    return frozenset(tiers)


# In the order the code applies them: R3 during resolution in
# src/pipeline.py, then the stages of src/decision.py in STAGES order. Each
# stage sees what earlier ones did, so when two fire, the later one's code
# and tier stand. A code ending in ':' matches by prefix.
RULES: tuple[Rule, ...] = (
    Rule("R1", "", _t("HIGH", "MEDIUM", "REVIEW", "NO_MATCH"),
         "No named rule fired. HIGH needs a distinctive name and an exact house "
         "number, otherwise MEDIUM. Unresolved rows are REVIEW, or NO_MATCH when "
         "the junk floor clears them; a co-located business lifts NO_MATCH to REVIEW.",
         "disambiguate.py disambiguate_by_address; decision.py colocated_lead, junk_floor"),
    Rule("R2", "approved_entity_group_tie_break:", _t("HIGH", "MEDIUM"),
         "An owner-approved entity group broke a tie. HIGH only with an exact house number.",
         "disambiguate.py _resolve_tied_via_approved_mapping"),
    Rule("R3", "quadrant_conflict", _t("REVIEW"),
         "The name matched, but the entered quadrant contradicts the registry's.",
         "pipeline.py resolution (name-only and address-assisted paths)"),
    Rule("R4", "street_name_mismatch", _t("REVIEW"),
         "The name matched a business registered on a different street.",
         "decision.py address_consistency"),
    Rule("R5", "suffix_conflict", _t("REVIEW"),
         "Same street name, different street type (St vs Ave).",
         "decision.py address_consistency"),
    Rule("R6", "registry_address_unverifiable", _t("REVIEW"),
         "The registry's own address cannot be parsed, so nothing corroborates the name.",
         "decision.py address_consistency"),
    Rule("R7", "house_number_mismatch", _t("MEDIUM"),
         "Right street, different house number.",
         "decision.py address_consistency"),
    Rule("R8", "suite_conflict", _t("MEDIUM"),
         "Right building, different suite.",
         "decision.py address_consistency"),
    Rule("R8a", "lone_word_overlap", _t("MEDIUM"),
         "One rare word shared with the registry name is the only name link, "
         "and both names carry other distinctive words, so a matching house "
         "number cannot make the row HIGH.",
         "decision.py lone_word_overlap"),
    Rule("R9", "stronger_exact_challenger", _t("REVIEW"),
         "Another registry entity is independently better supported.",
         "decision.py stronger_challenger"),
    Rule("R9a", "chain_branch_by_zip", _t("MEDIUM"),
         "A chain name with only a ZIP, and exactly one branch in that ZIP.",
         "decision.py chain_location"),
    Rule("R9b", "chain_without_location", _t("REVIEW"),
         "A chain name with no street, and no ZIP that picks a single branch.",
         "decision.py chain_location"),
    Rule("R9c", "partial_name_no_address", _t("REVIEW"),
         "Owner-approved extension of C1: no address and a partial name (the "
         "registry name holds an unexplained distinctive word, or only a fuzzy "
         "token pair links the names) is withheld as a suggestion.",
         "decision.py partial_name_no_address"),
    Rule("R9d", "partial_name_wrong_number", _t("REVIEW"),
         "Right street, different house number, and the registry name holds an "
         "unexplained distinctive word: withheld as a suggestion.",
         "decision.py partial_name_wrong_number"),
    Rule("R10", "no_house_number", _t("MEDIUM"),
         "Ceiling C1 (D10): no house number, so the row cannot be HIGH.",
         "decision.py ceilings"),
    Rule("R11", "intersection_address", _t("MEDIUM"),
         "Ceiling C2: an intersection address, so the row cannot be HIGH.",
         "decision.py ceilings"),
    Rule("R12", "address_names_no_street", _t("REVIEW"),
         "The address gives a landmark and no street (C3).",
         "decision.py no_street"),
    Rule("R13", "out_of_district", _t("REVIEW", "NO_MATCH"),
         "The address is outside DC (C4). REVIEW when the name matched a DC "
         "business, which stays as a suggestion; NO_MATCH otherwise.",
         "decision.py out_of_district"),
    Rule("R14", "non_business_name", _t("NO_MATCH"),
         "The name field is contact details, a URL or keyboard mash, and nothing corroborates it.",
         "decision.py non_business_name"),
    Rule("R14a", "rental_vocabulary_only", _t("NO_MATCH"),
         "A residential-rental name matched a registry row only on rental words "
         "(\"landlord\", \"apartments\"); the registry excludes housing, so the match "
         "is a coincidence of vocabulary.",
         "decision.py rental_vocabulary_only"),
    Rule("R15", "multiple_businesses_named", _t("REVIEW"),
         "One respondent field names several matchable businesses.",
         "decision.py multiple_businesses"),
    # Clustered path and post-pipeline passes.
    Rule("R16", "subcluster_disagreement", _t("REVIEW"),
         "Clustered path: a member disagreed with its sub-cluster's representative.",
         "pipeline.py process_complaints_clustered"),
    Rule("R17", "derived_brand", _t("REVIEW", "NO_MATCH"),
         "Clustered path: an unresolved member inherits only a brand.",
         "pipeline.py process_complaints_clustered"),
    Rule("R18", "embedding", _t("MEDIUM"),
         "Optional embedding pass, hard-capped at MEDIUM.",
         "embedding_resolve.py"),
    Rule("R19", "foursquare", _t("MEDIUM"),
         "Optional Foursquare pass, hard-capped at MEDIUM.",
         "api_resolve.py enhance_with_api"),
    Rule("R20", "residential_address_match", _t("MEDIUM"),
         "App pass: a REVIEW row whose name the rental registry confirms rises to MEDIUM.",
         "residential_evidence.py promote_residential_matches"),
    Rule("R23", "residential_party_match", _t("MEDIUM"),
         "App pass (D7): a routed tenant row whose address resolves to one property and "
         "whose name names one corporate party there rises to MEDIUM. Never sets an entity.",
         "residential_evidence.py resolve_residential_property"),
    Rule("R24", "residential_property_only", _t("NO_MATCH", "REVIEW"),
         "App pass (D7): a routed tenant row whose address resolves to one property but "
         "whose name names no corporate party there. The tier is unchanged; the note "
         "says the property is identified.",
         "residential_evidence.py resolve_residential_property"),
    Rule("R21", "office_nickname", _t("MEDIUM"),
         "Opt-in unified search: an office nickname found in the entered name points "
         "to one storefront business that clears the address vetoes. Capped at MEDIUM.",
         "unified_search.py apply_unified_search"),
    Rule("R22", "office_nickname_housing", _t("MEDIUM"),
         "Opt-in unified search: an office nickname points to one housing property "
         "that clears the address vetoes. Suggests the party; never sets an entity. "
         "Capped at MEDIUM.",
         "unified_search.py apply_unified_search"),
)


def rule_for(reason_code) -> Optional[Rule]:
    code = reason_code if isinstance(reason_code, str) else ""
    for rule in RULES:
        if rule.reason_code.endswith(":"):
            if code.startswith(rule.reason_code):
                return rule
        elif code == rule.reason_code:
            return rule
    return None
