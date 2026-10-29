"""Reviewer-only housing evidence for a processed batch.

The storefront pipeline (`process_complaints`) resolves a complaint against the
business registry. This module adds the housing side in two separately
callable steps, so a caller that wants only the evidence can leave the
decision alone:

  attach_residential_routing   routes each row and attaches property parties
                               (`residential_*` columns). It never changes a
                               row's confidence or suggestion.
  promote_residential_matches  lifts a REVIEW row to MEDIUM when the rental
                               registry independently confirms it.

`attach_residential_evidence` runs both, in that order. It is what the
reviewer app shows and what its cached `run_pipeline` stores. The shadow LLM
run (scripts/llm_review_shadow.py) calls the routing step alone, because that
run measures the model against the pipeline's own decisions.

The residential index is a parameter, never a global, so this module needs no
Streamlit and no knowledge of where the index is cached.
"""

import re

import pandas as pd
from rapidfuzz import fuzz

from src.clean_names import name_tokens, normalize_name
from src.config import MEDIUM_SCORE_THRESHOLD
from src.pipeline import NUM_ALTERNATES
from src.registry_dedup import _name_dedup_key
from src.plain_labels import plain_role, plain_source
from src.residential import (
    candidates_from_json,
    candidates_to_json,
    is_individual_party,
    is_residential_complaint,
)

STOREFRONT_MISS_CONFIDENCE = {"REVIEW", "NO_MATCH"}

# A REVIEW row (not NO_MATCH -- see below) gets bumped to MEDIUM only when the
# rental-registry address lookup returns a party whose name plausibly matches
# what was typed, not merely an address that happens to be on file. Reusing
# MEDIUM_SCORE_THRESHOLD (src/config.py, the same WRatio floor the storefront
# matcher itself requires for MEDIUM) keeps "strong match" meaning the same
# thing on both lanes instead of inventing a second bar. NO_MATCH is excluded
# deliberately: an empty storefront result carries no confidence signal for
# `classify_row` to have weighed the address against, so a name/address
# coincidence there is weaker evidence than the same coincidence on a REVIEW
# row the storefront matcher already found *something* worth surfacing for.
# MEASURED 2026-10-27 over 2,077 rows (Tier A, both tenant sets, the stress
# set and 1,698 public DC complaints): 4 unrouted NO_MATCH rows carry address
# leads and none clears both name bars, so the exclusion costs nothing seen.
RESIDENTIAL_RECLASSIFY_NAME_SCORE = MEDIUM_SCORE_THRESHOLD

# `name_score` is WRatio, which scores any substring containment 90 whatever
# the length (MEASURED: fuzz.WRatio("MAKETTO", "A") == 90), so the bar above
# alone lets "Cafe Riggs" ride on a party alias "RIGGS WASHINGTON DC" (WRatio
# 85.5, token_sort_ratio 48). A promotion therefore also needs the same bar
# met by WRatio's whole-string components only: plain ratio and the
# word-order-insensitive ratio at WRatio's 0.95 weight. Partial and
# token-set matching, the two containment components, cannot supply it.
RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE = MEDIUM_SCORE_THRESHOLD

ROUTING_COLUMNS = (
    "residential_routed",
    "residential_candidate_count",
    "residential_candidates",
    "residential_quadrant_alternatives",
    "residential_address_leads",
)
PROMOTION_COLUMNS = (
    "residential_reclassified",
    "residential_registered_businesses",
)
PROPERTY_COLUMNS = (
    "property_id",
    "property_key_kind",
    "residential_party_id",
)

# A comma- or bracket-separated clause made only of these words describes the
# respondent instead of naming it: "C.B. Thornton Realty, my landlord". The
# clause is dropped before a party is scored, so it neither dilutes a real name
# nor earns a party on its own. Interior words are never removed, so
# "Skyline Apartments Management" keeps APARTMENTS.
TENANT_FILLER_WORDS = frozenset({
    "MY", "OUR", "THE", "A", "LANDLORD", "LANDLORDS", "APARTMENT", "APARTMENTS",
    "BUILDING", "MANAGEMENT", "MANAGER", "COMPANY", "PROPERTY", "LEASING",
    "OFFICE", "RENTAL", "OWNER",
})


def _has_resolved_entity(row) -> bool:
    entity_id = row.get("entity_id")
    return entity_id is not None and pd.notna(entity_id) and str(entity_id).strip() != ""


def full_name_score(entered_name, candidate) -> float | None:
    """Best whole-string similarity of the typed name to a party or its aliases.

    This is WRatio with its containment components removed, so a short name
    that merely sits inside a longer one scores low. None when either side
    normalizes to empty.
    """
    typed = normalize_name(str(entered_name or ""))
    if not typed:
        return None
    scores = [
        max(fuzz.ratio(typed, other), 0.95 * fuzz.token_sort_ratio(typed, other))
        for other in (normalize_name(n) for n in (candidate.party_name, *candidate.party_aliases))
        if other
    ]
    return max(scores) if scores else None


def attach_residential_routing(result_df: pd.DataFrame, index) -> pd.DataFrame:
    """Route each row and attach the property parties on file for it.

    Adds the `ROUTING_COLUMNS`; every other column is returned as it came in.
    `index` is a `ResidentialIndex`, or None when no residential source is
    built, in which case every row is still routed but carries no parties.

    A complaint that reads as residential and has no resolved entity is routed
    to the housing lane and gets the parties at its property. A storefront
    REVIEW or NO_MATCH row with no resolved entity keeps its lane but gets the
    parties on file at its address as `residential_address_leads`.
    """
    out = result_df.copy()
    routed = []
    candidate_counts = []
    candidate_payloads = []
    quadrant_alternatives = []
    address_lead_payloads = []
    for _, row in out.iterrows():
        has_resolved_entity = _has_resolved_entity(row)
        # Preserve the established exact-identity escape: this lane fills the
        # registry-excluded gap, it does not replace a match the storefront
        # pipeline has already made.
        is_residential = is_residential_complaint(row) and not has_resolved_entity
        candidates = index.lookup_complaint(row) if is_residential and index is not None else []
        routed.append(is_residential)
        candidate_counts.append(len(candidates))
        candidate_payloads.append(candidates_to_json(candidates))
        # Only an empty result needs explaining, and only the index can explain
        # it: the quadrant-less key it refused, or never held, is gone by the
        # time a renderer sees the row. Asked here, the answer travels with the
        # row into the decision file and the batch reviewer alike.
        alternatives: tuple[str, ...] = ()
        if is_residential and index is not None and not candidates:
            alternatives = index.quadrant_alternatives(
                row.get("entered_address", row.get("premise_address", ""))
            )
        quadrant_alternatives.append("; ".join(alternatives))

        # A storefront REVIEW/NO_MATCH still has an address, and the address
        # alone (mar_id/ssl/street match, in ResidentialIndex.lookup) can hold
        # a residential-source property even when the entered name carries
        # none of the eight trigger words `is_residential_complaint` requires
        # ("The Statesman" names no landlord/tenant/apartment word, but 2020 F
        # St NW is on file as AVALONBAY COMMUNITIES property). This is
        # additional context alongside the storefront candidates already
        # shown, not a replacement lane: `is_residential` above still governs
        # which lane owns the row's decision.
        confidence = str(row.get("confidence", ""))
        address_leads: list = []
        if (
            not is_residential
            and not has_resolved_entity
            and confidence in STOREFRONT_MISS_CONFIDENCE
            and index is not None
        ):
            address_leads = index.lookup_complaint(row)
        address_lead_payloads.append(candidates_to_json(address_leads))
    out["residential_routed"] = routed
    out["residential_candidate_count"] = candidate_counts
    out["residential_candidates"] = candidate_payloads
    out["residential_quadrant_alternatives"] = quadrant_alternatives
    out["residential_address_leads"] = address_lead_payloads
    return out


def promote_residential_matches(result_df: pd.DataFrame) -> pd.DataFrame:
    """Promote a REVIEW storefront row to MEDIUM when the rental registry confirms it.

    Reads the `residential_address_leads` that `attach_residential_routing`
    wrote and adds the `PROMOTION_COLUMNS`. A row is promoted only when its
    confidence is REVIEW and its best lead scores at least
    `RESIDENTIAL_RECLASSIFY_NAME_SCORE` on WRatio and at least
    `RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE` on whole-string similarity
    (`full_name_score`), so mere containment never promotes; every other row's confidence and
    suggestion are left exactly as the storefront pipeline set them.
    """
    out = result_df.copy()
    reclassified_flags = []
    residential_registered_businesses = []
    for idx, row in out.iterrows():
        address_leads = candidates_from_json(row["residential_address_leads"])
        confidence = str(row.get("confidence", ""))
        # address_leads is already sorted best-name_score-first (see
        # ResidentialIndex.lookup); a name_score of None means nothing was
        # typed to compare, which never clears a numeric threshold.
        reclassified = False
        if address_leads and confidence == "REVIEW":
            top = address_leads[0]
            entered = row.get(
                "entered_business_name", row.get("business_name", row.get("respondent_name", ""))
            )
            full_score = full_name_score(entered, top)
            if (
                top.name_score is not None
                and top.name_score >= RESIDENTIAL_RECLASSIFY_NAME_SCORE
                and full_score is not None
                and full_score >= RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE
            ):
                out.at[idx, "confidence"] = "MEDIUM"
                out.at[idx, "suggested_name"] = top.party_name
                out.at[idx, "suggested_address"] = top.premise_address
                out.at[idx, "resolution_notes"] = "residential_address_match"
                reclassified = True
                # The row's storefront-registry leads (BBL/DSLBD neighbors at
                # this address, fuzzy-name runner-ups) are superseded, not
                # merely stale -- they're businesses at this address that are
                # NOT the rental-registry match just accepted, so leaving them
                # in place would show two contradictory "here's who this is"
                # answers side by side. Cleared here rather than left for the
                # renderer to hide, because this same field also feeds
                # candidates_for_row's batch-review picker (src/review.py),
                # which treats every id in address_registered_businesses as a
                # selectable dc_businesses.csv entity -- a reclassified row's
                # true answer lives in residential_address_leads instead,
                # which carries no such contract.
                out.at[idx, "address_registered_businesses"] = None
                for i in range(2, NUM_ALTERNATES + 1):
                    for column in ("alt_name", "alt_score", "alt_address", "alt_entity_id"):
                        # None, not "": alt_score_i is numeric (float64), and
                        # pandas refuses an empty-string set on a float column.
                        out.at[idx, f"{column}_{i}"] = None
        reclassified_flags.append(reclassified)
        # The housing-license BBL rows and rent-registry parties that justify
        # a promotion, recorded here (never in address_registered_businesses)
        # so session history shows what replaced the cleared storefront leads
        # without handing the batch-review picker a non-dc_businesses.csv id
        # to treat as selectable (see the comment above).
        residential_registered_businesses.append(
            "; ".join(
                f"{candidate.party_name} [{plain_role(candidate.party_role)}, "
                f"{plain_source(candidate.source)}]"
                for candidate in address_leads
            )
            if reclassified
            else ""
        )
    out["residential_reclassified"] = reclassified_flags
    out["residential_registered_businesses"] = residential_registered_businesses
    return out


def strip_tenant_filler(entered_name) -> str:
    """Drop clauses that only describe the respondent ("my landlord")."""
    clauses = re.split(r"[,;()\[\]]", str(entered_name or ""))
    kept = [
        c for c in clauses
        if c.strip() and not set(name_tokens(c)) <= TENANT_FILLER_WORDS
    ]
    return ", ".join(c.strip() for c in kept)


def _property_kind(property_id: str) -> str:
    return property_id.split(":", 1)[0] if ":" in property_id else ""


def _named_party(entered_name, candidates) -> object | None:
    """The one corporate party the entered name distinctively names, or None.

    Names are compared with legal suffixes dropped, as the registry dedups
    them, so "Klasco" names "KLASCO LLC" and two spellings of one LLC are one
    party. Both bars the REVIEW promotion uses must clear: WRatio, and its
    whole-string components alone. A natural person never qualifies (D7), and
    two distinct parties that both qualify cancel out.
    """
    typed = _name_dedup_key(strip_tenant_filler(entered_name))
    if not typed:
        return None
    qualifying = {}
    for candidate in candidates:
        if is_individual_party(candidate.entity_type, candidate.party_name):
            continue
        for other in (_name_dedup_key(n) for n in (candidate.party_name, *candidate.party_aliases)):
            if not other:
                continue
            full = max(fuzz.ratio(typed, other), 0.95 * fuzz.token_sort_ratio(typed, other))
            if (fuzz.WRatio(typed, other) >= RESIDENTIAL_RECLASSIFY_NAME_SCORE
                    and full >= RESIDENTIAL_RECLASSIFY_FULL_NAME_SCORE):
                qualifying.setdefault(_name_dedup_key(candidate.party_name), candidate)
                break
    return next(iter(qualifying.values())) if len(qualifying) == 1 else None


def resolve_residential_property(result_df: pd.DataFrame) -> pd.DataFrame:
    """Record the complaint's property key, and its named party at MEDIUM (D7).

    A row whose residential candidates or address leads sit on exactly one
    property gets that `property_id` (MAR, else SSL, else address key) and its
    kind. A routed row with no resolved entity is then raised to MEDIUM, never
    HIGH, when its entered name distinctively names one corporate party at that
    property, and otherwise to REVIEW, with the property to confirm. `entity_id` is never set: the property is the result.
    """
    out = result_df.copy()
    property_ids, kinds, party_ids = [], [], []
    for idx, row in out.iterrows():
        routed = bool(row.get("residential_routed"))
        candidates = candidates_from_json(
            row["residential_candidates"] if routed else row["residential_address_leads"]
        )
        properties = {c.property_id for c in candidates}
        property_id = next(iter(properties)) if len(properties) == 1 else ""
        party = None
        if property_id and routed and not _has_resolved_entity(row) \
                and str(row.get("confidence", "")) in STOREFRONT_MISS_CONFIDENCE:
            entered = row.get("entered_business_name", row.get("business_name", ""))
            party = _named_party(entered, candidates)
        if party is not None:
            out.at[idx, "confidence"] = "MEDIUM"
            out.at[idx, "suggested_name"] = party.party_name
            out.at[idx, "suggested_address"] = party.premise_address
            out.at[idx, "resolution_notes"] = "residential_party_match"
        elif property_id and routed and not _has_resolved_entity(row) \
                and not str(row.get("resolution_notes") or ""):
            # No party is named, but the row names a property, so there is
            # something to confirm: NO_MATCH rises to REVIEW (owner,
            # 2026-10-29). tenant_cases_v1 scores the storefront output before
            # this step, so its NO_MATCH labels still describe that lane.
            out.at[idx, "confidence"] = "REVIEW"
            out.at[idx, "resolution_notes"] = "residential_property_only"
        property_ids.append(property_id)
        kinds.append(_property_kind(property_id))
        party_ids.append(party.party_id if party is not None else "")
    out["property_id"] = property_ids
    out["property_key_kind"] = kinds
    out["residential_party_id"] = party_ids
    return out


def attach_residential_evidence(result_df: pd.DataFrame, index) -> pd.DataFrame:
    """Attach reviewer-only property leads, promote confirmed REVIEW rows, then
    record the property key and any named party.

    Each step reads what the one before it wrote. This is the full behaviour
    the reviewer app applies to every batch.
    """
    return resolve_residential_property(
        promote_residential_matches(attach_residential_routing(result_df, index))
    )
