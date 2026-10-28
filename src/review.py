"""Review-queue logic for the reviewer app (`app.py`).

The pipeline leaves 30-60% of rows at REVIEW/NO_MATCH by design — a
deliberate posture for legal case data, where a false resolution corrupts a
case permanently and an unnecessary REVIEW costs a reviewer ten seconds.
That means the review queue is not an error list, it is the product, and
this module is the part of it that can be unit-tested: bucketing rows by how
they should be decided, assembling the candidate set for a row, turning the
pipeline's machine verdicts into English, and storing decisions on disk so a
half-finished review survives a closed browser tab.

Nothing here re-decides anything. Every candidate offered to a reviewer
comes from the pipeline's own output columns or from a name search against
the registry; this module never sets a confidence or mints an entity_id.

Kept out of app.py because Streamlit scripts can't be imported under pytest
without executing their UI.
"""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone

import pandas as pd

from src.aliases import expand_business_alias
from src.clean_names import token_document_frequency
from src.config import MEDIUM_SCORE_THRESHOLD
from src.disambiguate import lacks_distinctive_name_evidence
from src.suggestions import BranchSuggestion

# --------------------------------------------------------------------------
# Buckets
#
# Ordered by decidability: how much reviewer attention a row costs, cheapest
# first. The queue is sorted by this order rather than by CSV row order so a
# reviewer spends a finite hour on the rows where their judgement is worth
# the most, and so the identically-shaped decisions arrive together instead
# of interleaved (deciding twenty "which branch?" rows in a row is much
# faster than twenty unrelated ones).
# --------------------------------------------------------------------------

BUCKET_CONFIRM = "confirm"
BUCKET_CHOOSE = "choose"
BUCKET_VERIFY = "verify"
BUCKET_LEAD = "lead"
BUCKET_SEARCH = "search"
BUCKET_DISCARD = "discard"
BUCKET_AUTO = "auto"

QUEUE_ORDER = [
    BUCKET_CONFIRM,
    BUCKET_CHOOSE,
    BUCKET_VERIFY,
    BUCKET_LEAD,
    BUCKET_SEARCH,
    BUCKET_DISCARD,
]

BUCKET_LABELS = {
    BUCKET_CONFIRM: "Confirm or reject one match",
    BUCKET_CHOOSE: "Choose between locations",
    BUCKET_VERIFY: "Quick check",
    BUCKET_LEAD: "Follow up a lead",
    BUCKET_SEARCH: "Search needed",
    BUCKET_DISCARD: "Nothing to match",
    BUCKET_AUTO: "Matched automatically",
}

BUCKET_BLURBS = {
    BUCKET_CONFIRM: (
        "The tool found a likely business but held it back because something "
        "about the address didn't line up. Confirm it or reject it."
    ),
    BUCKET_CHOOSE: (
        "Several registered businesses fit the name. Pick the one whose "
        "address matches the complaint."
    ),
    BUCKET_VERIFY: (
        "Already matched, but worth a glance — usually the street is right "
        "and the building number isn't."
    ),
    BUCKET_LEAD: (
        "The tool found source-backed information worth checking — either a "
        "business at the address or a residential party linked to the property."
    ),
    BUCKET_SEARCH: (
        "The tool found nothing usable. Search the registry by hand, or mark "
        "it unresolved."
    ),
    BUCKET_DISCARD: (
        "No usable business name and no usable address. Normally these are "
        "just dismissed."
    ),
    BUCKET_AUTO: "Matched with high confidence. No action needed.",
}

# What a reviewer can do with a row. "unresolved" is deliberately a
# first-class outcome and not a failure state: a complaint that genuinely
# names no identifiable business should end up marked as such, not forced
# onto the nearest registry row.
ACTION_ACCEPT = "accept"
ACTION_CORRECT = "correct"
ACTION_UNRESOLVED = "unresolved"
ACTION_DISCARD = "discard"

ACTION_LABELS = {
    ACTION_ACCEPT: "Confirmed",
    ACTION_CORRECT: "Corrected by reviewer",
    ACTION_UNRESOLVED: "No match found",
    ACTION_DISCARD: "Dismissed",
}

# --------------------------------------------------------------------------
# Plain English
#
# The pipeline writes machine verdicts into resolution_notes. A paralegal
# has no reason to know what "registry_address_unverifiable" means, and a
# reviewer who can't tell why a row was held back can only rubber-stamp it.
# --------------------------------------------------------------------------

NOTE_EXPLANATIONS = {
    "multiple_businesses_named": (
        "The business-name field appears to name more than one business. "
        "The tool cannot safely choose one and discard the others, so a "
        "reviewer must separate or resolve the respondents before using a match."
    ),
    "quadrant_conflict": (
        "The name matches a registered business, but the quadrant doesn't — "
        "the complaint says one of NW / NE / SE / SW and the registry says "
        "another. DC reuses the same street numbers across all four "
        "quadrants for completely unrelated addresses, so this is either a "
        "typo or a different business entirely."
    ),
    "street_name_mismatch": (
        "The complaint's street doesn't match the street this business is "
        "registered on. Same-sounding DC street names (Maryland vs "
        "Massachusetts, I St vs H St) are a common mix-up, but so is a "
        "genuinely different business."
    ),
    "suffix_conflict": (
        "The street name matches but the street type doesn't — the complaint "
        "says one of St / Ave / Rd / Pl where the registry says another. "
        "This is often a typo, but DC does have streets that exist in more "
        "than one form."
    ),
    "registry_address_unverifiable": (
        "This business's own registry record has no usable address, so there "
        "was no way to confirm the match against the address on the "
        "complaint. The name alone was not enough to accept it."
    ),
    "house_number_mismatch": (
        "Right street, different building number. Usually a typo or an "
        "approximate address, occasionally a different branch."
    ),
    "lone_word_overlap": (
        "The building number matches, but the only thing the two names share "
        "is one uncommon word, and each name has other distinctive words the "
        "other lacks. The match may be a neighbouring business, so confirm "
        "the tenant before accepting it."
    ),
    "partial_name_no_address": (
        "The complaint gives no street address, and the name matches only "
        "part of the registered business name. Without an address nothing "
        "else supports the match, so it is held as a suggestion for review."
    ),
    "partial_name_wrong_number": (
        "The street agrees but the building number does not, and the "
        "registered name contains words the complaint never mentions. "
        "The match is held as a suggestion for review."
    ),
    "out_of_district": (
        "The address is in another jurisdiction — a Virginia or Maryland "
        "city or ZIP code, not DC. The DC registry only records businesses "
        "registered here. If a DC business with this name is suggested, "
        "check whether the consumer meant its DC location or a different "
        "business outside DC."
    ),
    "chain_branch_by_zip": (
        "The name belongs to a chain with several DC locations. The complaint "
        "gives no street, but its ZIP holds only one of them, so that branch "
        "is suggested. Confirm it is the location the consumer meant."
    ),
    "chain_without_location": (
        "The name belongs to a chain with several DC locations, and the "
        "complaint gives no street to tell them apart. Find which location "
        "the consumer meant before assigning one."
    ),
    "no_house_number": (
        "The complaint gives no house number. "
        "Without one the tool cannot confirm which location the consumer "
        "meant, so the match needs a reviewer to confirm it."
    ),
    "intersection_address": (
        "The complaint gives an intersection rather than "
        "a street address. That narrows the location without confirming it, "
        "so the match needs a reviewer to confirm it."
    ),
    "suite_conflict": (
        "Right building, different unit. The complaint and the registry both "
        "name a suite and they disagree, which in a shared building can mean "
        "a neighbouring tenant rather than the business named here."
    ),
    "foursquare": (
        "Identified with help from an outside business directory "
        "(Foursquare), then confirmed against the registry address."
    ),
    "embedding": (
        "Identified by meaning rather than spelling, then confirmed against "
        "the registry address."
    ),
    "office_nickname": (
        "The name typed matches a nickname the office keeps for one "
        "registered business, and that business's address agrees with the "
        "complaint's. A nickname is the office's shorthand, not the "
        "business's registered name, so confirm it names the business the "
        "consumer meant before using it."
    ),
    "office_nickname_housing": (
        "The name typed matches a nickname the office keeps for one housing "
        "property, and the property's address agrees with the complaint's. "
        "The suggestion is a party on record for that property, not a "
        "registered business; confirm it is who the consumer meant."
    ),
    "residential_address_match": (
        "No business registry match, but the address is on file in the "
        "DC rental registry under a party name that closely matches what "
        "was typed. Promoted to MEDIUM on that agreement — the suggested "
        "name/address come from the rental registry, not the business "
        "registry, so confirm the party's role before using it."
    ),
    "residential_property_only": (
        "A tenant complaint. No business or company was named, but the "
        "address resolves to one property, shown below with its MAR ID or "
        "parcel. The parties on file there are listed for you to choose from."
    ),
    "residential_party_match": (
        "A tenant complaint. Its address resolves to one property, and the "
        "name typed names one company on file there. Promoted to MEDIUM on "
        "that agreement; the property is the result and the company is a "
        "party to it, so confirm the party's role before using it."
    ),
}


@dataclass(frozen=True)
class Candidate:
    """One registry row a reviewer may pick for a complaint."""

    entity_id: str
    name: str
    address: str
    source: str
    detail: str


@dataclass
class Decision:
    """One reviewer's verdict on one complaint row."""

    row_key: str
    action: str
    entity_id: str = ""
    name: str = ""
    address: str = ""
    party_role: str = ""
    evidence_source: str = ""
    source_record_id: str = ""
    control_group_id: str = ""
    note: str = ""
    reviewer: str = ""
    decided_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))


def _text(value) -> str:
    """Normalize a cell to a stripped string, treating NaN/None as empty.

    Pipeline output mixes "" and NaN in the same column depending on whether
    a value came from process_complaints or from a merged enhancement pass,
    so every read of an optional column goes through here.
    """
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    if value is pd.NaT:
        return ""
    text = str(value).strip()
    return "" if text.lower() in ("nan", "none", "<na>") else text


def row_key(row, index) -> str:
    """Stable per-row identity, so decisions survive a re-run of the pipeline.

    Prefers the complaint's own ID; falls back to position for ad-hoc CSVs
    that don't carry one.
    """
    complaint_id = _text(row.get("complaint_id"))
    return complaint_id or f"row-{index}"


# --------------------------------------------------------------------------
# Bucketing
# --------------------------------------------------------------------------


@dataclass
class ReviewContext:
    """Registry-derived indexes needed to judge a candidate, built once.

    token_document_frequency() walks all 18,048 registry rows, so it must not
    be recomputed per complaint.
    """

    reference_df: pd.DataFrame
    doc_freq: dict
    by_id: dict

    @classmethod
    def build(cls, reference_df: pd.DataFrame) -> "ReviewContext":
        return cls(
            reference_df=reference_df,
            doc_freq=token_document_frequency(reference_df),
            by_id={row.entity_id: row for row in reference_df.itertuples(index=False)},
        )


def named_alternates(row, context: "ReviewContext" = None) -> list[Candidate]:
    """Runner-up name matches from the pipeline output, real ones only.

    Two filters, because a high WRatio score alone is not evidence:

    1. Score at or above the pipeline's own MEDIUM cutoff. fuzzy_match always
       returns its top N, so a row with no real match still carries
       alternates in the 40s.
    2. The pipeline's own `lacks_distinctive_name_evidence` guard. WRatio
       scores whole strings, so partial-word overlap alone clears 80 — the
       real registry hands "Maketto" an alternate literally named "M",
       "Pupatella Pizza" gets "Manny and Olgas Pizza" (shared token: PIZZA),
       and "Georgetown Cupcake" gets "Georgetown Public Affairs" (shared
       token: a neighborhood name). Offering those to a reviewer is worse
       than offering nothing: it invites a confident wrong pick on legal case
       data. If the pipeline would not trust a name match, the queue does not
       propose it.

    Without a context the score filter still applies and the evidence filter
    is skipped, so callers that only need bucketing stay cheap.
    """
    out = []
    for i in (2, 3, 4):
        name = _text(row.get(f"alt_name_{i}"))
        entity_id = _text(row.get(f"alt_entity_id_{i}"))
        if not name or not entity_id:
            continue
        raw_score = row.get(f"alt_score_{i}")
        try:
            score = float(raw_score)
        except (TypeError, ValueError):
            continue
        if score < MEDIUM_SCORE_THRESHOLD:
            continue
        if context is not None:
            reference_row = context.by_id.get(entity_id)
            if reference_row is None:
                continue
            lookup_name = expand_business_alias(_text(row.get("entered_business_name")))
            if lacks_distinctive_name_evidence(lookup_name, reference_row, context.doc_freq):
                continue
        out.append(
            Candidate(
                entity_id=entity_id,
                name=name,
                address=_text(row.get(f"alt_address_{i}")),
                source="name_match",
                detail=f"Similar name (match score {score:.0f})",
            )
        )
    return out


def parse_address_leads(text: str) -> list[tuple[str, str]]:
    """Split the `address_registered_businesses` column into (name, entity_id).

    The pipeline writes "NAME [ID]; NAME [ID]" and appends "(+N more)" when
    it truncates a busy office tower; that tail carries no entity to offer,
    so it's dropped here and surfaced separately in the UI.
    """
    leads = []
    for chunk in _text(text).split(";"):
        chunk = chunk.strip()
        if not chunk or chunk.startswith("(+"):
            continue
        if chunk.endswith("]") and "[" in chunk:
            name, _, tail = chunk.rpartition("[")
            leads.append((name.strip(), tail[:-1].strip()))
        else:
            leads.append((chunk, ""))
    return leads


def classify_row(row, context: "ReviewContext" = None) -> str:
    """Assign a row to the bucket describing how a human should decide it."""
    confidence = _text(row.get("confidence"))
    entity_id = _text(row.get("entity_id"))

    if entity_id and confidence == "HIGH":
        return BUCKET_AUTO
    if entity_id:
        # MEDIUM, or an enhancement pass's hard-capped result: resolved, but
        # the pipeline itself asked for a human glance.
        return BUCKET_VERIFY

    # Everything below is unresolved (REVIEW / NO_MATCH).
    # Residential evidence is produced by a separate, property-first index in
    # the app. It never enters the storefront fuzzy-search space, but it does
    # turn an otherwise empty residential NO_MATCH into a useful human-review
    # lead. Keep this as an explicit count rather than testing the serialized
    # JSON column: the valid empty payload [] is a non-empty string.
    try:
        residential_candidate_count = int(float(row.get("residential_candidate_count", 0) or 0))
    except (TypeError, ValueError):
        residential_candidate_count = 0
    if residential_candidate_count > 0:
        return BUCKET_LEAD
    if _text(row.get("suggested_entity_id")):
        # The pipeline named an entity and a guardrail vetoed it. The reason
        # is in resolution_notes, so this is a yes/no with the answer and the
        # objection both on screen — the cheapest decision in the queue.
        return BUCKET_CONFIRM
    # NO_MATCH is the pipeline's decision that no registry candidate is safe
    # to act on.  The fuzzy matcher still emits its top-N rows for diagnostics,
    # so alt_* can be populated even when every candidate was rejected.  Those
    # diagnostics must not turn a discard into a pick-one decision.
    if confidence != "NO_MATCH" and named_alternates(row, context):
        return BUCKET_CHOOSE
    # The three lead channels are deliberately not symmetric here, and the
    # asymmetry is the whole point (scoreboard row 28).
    #
    # `address_registered_businesses` is written by process_complaints itself,
    # upstream of the stage-5 junk floor. Until row 28 a populated one implied
    # REVIEW -- the reverse-address fallback promotes NO_MATCH to REVIEW
    # whenever it sets a lead, and the floor, the only later demotion, used to
    # refuse to fire on any row carrying one. Measured across all 486 corpus
    # rows before row 28: 34 rows carry an address lead, all 34 at REVIEW, none
    # at NO_MATCH. Row 28's residential-rental scope exception creates that
    # shape for the first time, so a NO_MATCH row with an address lead is, by
    # construction, one the floor has *already ruled on* -- it saw the lead and
    # decided there is nothing here a human should chase. Sending it to `lead`
    # ("No name match, but there is something registered at that address")
    # would dispatch a reviewer against the floor's own finding, and under the
    # governing principle the co-located business cannot be the subject at all,
    # so the chase is not merely unpromising but guaranteed wrong. It goes to
    # `discard`, which is what NO_MATCH already means.
    #
    # `foursquare_lead` and `embedding_lead` are the opposite case and must
    # stay ungated. Both are written by optional enhancement passes that run
    # *after* the floor (pipeline.enhance_with_embeddings / enhance_with_api),
    # over exactly the REVIEW/NO_MATCH rows, and populate the lead only where
    # the pass did *not* resolve the row -- so the confidence stays NO_MATCH by
    # design. That lead is new evidence the floor never saw, from outside the
    # registry entirely in Foursquare's case. NO_MATCH is not a ruling on it.
    #
    # This is the same instinct as row 26's clearing of `suggested_entity_id`
    # in the floor: when the floor decides there is nothing to review, the row
    # must not keep filing into an actionable queue. Row 26 could clear the
    # field; here the field must survive (the lead is a true fact about the
    # address and item 3's acceptance criterion keeps it on the row), so the
    # bucketing carries the decision instead.
    if (
        (_text(row.get("address_registered_businesses")) and confidence != "NO_MATCH")
        or _text(row.get("foursquare_lead"))
        or _text(row.get("embedding_lead"))
    ):
        return BUCKET_LEAD
    if confidence == "NO_MATCH":
        return BUCKET_DISCARD
    return BUCKET_SEARCH


def duplicate_complaint_ids(result_df: pd.DataFrame) -> list[str]:
    """complaint_ids that appear on more than one row, in first-seen order.

    Decisions are stored under the complaint's own ID, so a repeated ID would
    make one row's verdict silently overwrite another's. This is not a
    hypothetical for OAG data — one complaint naming several respondent
    businesses is an ordinary shape for it — and on legal case data a
    silently mis-attributed decision is exactly the failure this project
    spends its guardrails avoiding. So it is detected, not assumed away.
    """
    if "complaint_id" not in result_df.columns:
        return []
    seen, repeated = set(), []
    for value in result_df["complaint_id"]:
        key = _text(value)
        if not key:
            continue
        if key in seen and key not in repeated:
            repeated.append(key)
        seen.add(key)
    return repeated


def add_review_columns(result_df: pd.DataFrame, context: "ReviewContext" = None) -> pd.DataFrame:
    """Attach `row_key` and `review_bucket` to a pipeline result frame."""
    out = result_df.copy()
    repeated = set(duplicate_complaint_ids(out))
    keys, buckets = [], []
    for position, (_, row) in enumerate(out.iterrows()):
        key = row_key(row, position)
        if key in repeated:
            # Keep the two rows' decisions apart. Suffixing by position costs
            # resumability only for the rows whose ID was never unique to
            # begin with, and relies on the same stable-row-order assumption
            # that row_key()'s own positional fallback already makes.
            key = f"{key}#{position}"
        keys.append(key)
        buckets.append(classify_row(row, context))
    out["row_key"] = keys
    out["review_bucket"] = buckets
    return out


def queue_frame(result_df: pd.DataFrame, context: "ReviewContext" = None) -> pd.DataFrame:
    """The rows needing a human, ordered cheapest-decision-first.

    Ties inside a bucket keep the file's own order so a reviewer working
    alongside the source spreadsheet isn't jumping around it at random.

    `context` is forwarded to the bucketing pass for callers that hand over a
    raw pipeline frame; without it, named_alternates skips its evidence
    filter and a row can bucket differently here than in the app.
    """
    df = result_df if "review_bucket" in result_df.columns else add_review_columns(result_df, context)
    queue = df[df["review_bucket"] != BUCKET_AUTO].copy()
    if queue.empty:
        return queue
    rank = {bucket: i for i, bucket in enumerate(QUEUE_ORDER)}
    queue["_rank"] = queue["review_bucket"].map(lambda b: rank.get(b, len(QUEUE_ORDER)))
    queue["_pos"] = range(len(queue))
    queue = queue.sort_values(["_rank", "_pos"]).drop(columns=["_rank", "_pos"])
    return queue


# --------------------------------------------------------------------------
# Candidates
# --------------------------------------------------------------------------


def _registry_lookup(reference_df: pd.DataFrame, entity_id: str):
    if not entity_id:
        return None
    hit = reference_df[reference_df["entity_id"] == entity_id]
    return None if hit.empty else hit.iloc[0]


def registry_address(reference_df: pd.DataFrame, entity_id: str) -> str:
    row = _registry_lookup(reference_df, entity_id)
    return "" if row is None else _text(row.get("address_line1"))


def registry_name(reference_df: pd.DataFrame, entity_id: str) -> str:
    row = _registry_lookup(reference_df, entity_id)
    return "" if row is None else _text(row.get("registered_name"))


def candidates_for_row(
    row, reference_df: pd.DataFrame, context: "ReviewContext" = None
) -> list[Candidate]:
    """Every registry row worth offering for this complaint, best first.

    Sources are merged in priority order and de-duplicated by entity_id, so a
    business that is both the withheld match and a co-located registration
    appears once, labelled with the stronger reason.
    """
    candidates: list[Candidate] = []

    withheld = _text(row.get("suggested_entity_id"))
    if withheld:
        candidates.append(
            Candidate(
                entity_id=withheld,
                name=registry_name(reference_df, withheld) or _text(row.get("suggested_name")),
                address=registry_address(reference_df, withheld),
                source="withheld",
                detail="The tool's own best match, held back for the reason above",
            )
        )

    matched = _text(row.get("entity_id"))
    if matched:
        candidates.append(
            Candidate(
                entity_id=matched,
                name=registry_name(reference_df, matched) or _text(row.get("suggested_name")),
                address=registry_address(reference_df, matched),
                source="matched",
                detail="The match the tool made",
            )
        )

    candidates.extend(named_alternates(row, context))

    for name, entity_id in parse_address_leads(row.get("address_registered_businesses")):
        if not entity_id:
            continue
        candidates.append(
            Candidate(
                entity_id=entity_id,
                name=name or registry_name(reference_df, entity_id),
                address=registry_address(reference_df, entity_id),
                source="same_address",
                detail="Registered at the address on the complaint",
            )
        )

    seen, unique = set(), []
    for candidate in candidates:
        if candidate.entity_id in seen:
            continue
        seen.add(candidate.entity_id)
        unique.append(candidate)
    return unique


def text_leads(row) -> list[str]:
    """Free-text leads that name no registry row, for display only.

    The Foursquare and embedding passes surface these when they found
    something suggestive but could not corroborate it against the registry.
    They are reading material for a reviewer, never a selectable answer —
    neither carries an entity_id, and inventing one is the exact failure the
    whole pipeline is built to avoid.
    """
    leads = []
    foursquare = _text(row.get("foursquare_lead"))
    if foursquare:
        leads.append(f"Outside directory suggests: {foursquare}")
    embedding = _text(row.get("embedding_lead"))
    if embedding:
        leads.append(f"Similar registered names: {embedding}")
    overflow = _text(row.get("address_registered_businesses"))
    if "(+" in overflow:
        tail = overflow[overflow.index("(+"):]
        leads.append(f"More businesses are registered at this address {tail}")
    return leads


def branch_suggestions(row) -> list[BranchSuggestion]:
    """Address-aware brand-family branches from src/suggestions.py.

    Kept out of candidates_for_row on purpose: these are address-ranked
    branches of one brand, not name-similarity runner-ups, so they stay a
    separate list with its own picker in the reviewer app rather than being
    folded into the candidate ranking. They became selectable there on
    2026-08-27 (EVAL_ARCHIVE.md row 42); nothing about the ranking boundary changed.

    Gated on REVIEW-at-render-time rather than on the presence of sugg_*
    data: an enhancement pass can resolve a row after its suggestions were
    computed (src/pipeline.py's _merge_updates rewrites entity_id/confidence
    but never clears sugg_*), so a populated slot on a HIGH/MEDIUM row is
    stale and must not render.
    """
    if _text(row.get("confidence")) != "REVIEW" or _text(row.get("entity_id")) != "":
        return []

    suggestions = []
    for n in (1, 2, 3):
        entity_id = _text(row.get(f"sugg_{n}_entity_id"))
        name = _text(row.get(f"sugg_{n}_name"))
        if not entity_id and not name:
            continue
        suggestions.append(
            BranchSuggestion(
                entity_id=entity_id,
                name=name,
                address=_text(row.get(f"sugg_{n}_address")),
                reason=_text(row.get(f"sugg_{n}_reason")),
                rank_evidence=_text(row.get(f"sugg_{n}_rank_evidence")),
            )
        )
    return suggestions


def explain_row(row, context: "ReviewContext" = None) -> str:
    """One paragraph telling the reviewer why this row is in front of them."""
    note = _text(row.get("resolution_notes"))
    if note in NOTE_EXPLANATIONS:
        return NOTE_EXPLANATIONS[note]

    bucket = classify_row(row, context)
    try:
        residential_candidate_count = int(float(row.get("residential_candidate_count", 0) or 0))
    except (TypeError, ValueError):
        residential_candidate_count = 0
    if residential_candidate_count > 0:
        return (
            "This appears to concern residential housing. The storefront "
            "matcher did not resolve it, but property-linked government "
            "records identify one or more parties for a reviewer to check. "
            "Their roles remain separate and no party is selected automatically."
        )
    if bucket == BUCKET_CHOOSE:
        return (
            "More than one registered business fits this name and nothing in "
            "the address singles one out. The tool does not guess between "
            "them."
        )
    if bucket == BUCKET_LEAD:
        return (
            "No registered business matches this name. A business being "
            "registered at the same address is a lead, not proof — many DC "
            "addresses host several businesses."
        )
    if bucket == BUCKET_DISCARD:
        # Two different discards, and saying the wrong one to a reviewer is a
        # lie the panel below immediately contradicts. The ordinary discard
        # really has nothing: no name match, no address registrations. But
        # scoreboard row 28 created a second shape — a floored row that *does*
        # carry address registrations, kept deliberately (item 3's criterion
        # is withhold the promotion, keep the lead), so candidates_for_row
        # still lists them as `same_address` and text_leads still counts the
        # overflow. Telling that reviewer "the address gave nothing" while six
        # businesses are listed under it is the row-26 defect in a new
        # channel: withdrawing a claim in one place and still rendering it in
        # another. Measured before row 28, no row in the 486 was discard with
        # a populated address lead (all 34 lead-carrying rows sat at REVIEW),
        # so this branch is reachable only by rows this change created.
        if _text(row.get("address_registered_businesses")):
            return (
                "No registered business matches this name. Businesses are on "
                "record at this address, but the tool ruled they are not the "
                "subject of this complaint rather than leaving them "
                "unchecked. They are listed below as background only."
            )
        return (
            "Neither the name nor the address gave the tool anything to work "
            "with."
        )
    if bucket == BUCKET_SEARCH:
        return (
            "Nothing in the registry came close enough to this name to be "
            "worth offering, and no business is on record at this address."
        )
    return "This row was matched, but at less than full confidence."


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------


def queue_metrics(result_df: pd.DataFrame, context: "ReviewContext" = None) -> dict:
    """Batch-level numbers, including the one nobody has been tracking.

    `lead_coverage` is the share of rows needing a human that arrive with
    something concrete attached — a withheld match, a strong alternate, a
    co-located business, an outside lead. The project has measured resolution
    accuracy obsessively and this not at all, yet it is what decides whether
    an hour in the queue is productive or is 37 rows of staring at "the CVS
    on 14th" with nothing to go on.
    """
    df = result_df if "review_bucket" in result_df.columns else add_review_columns(result_df, context)
    total = len(df)
    buckets = df["review_bucket"].value_counts().to_dict()
    needing_review = total - buckets.get(BUCKET_AUTO, 0)
    actionable = sum(
        buckets.get(b, 0) for b in (BUCKET_CONFIRM, BUCKET_CHOOSE, BUCKET_VERIFY, BUCKET_LEAD)
    )
    return {
        "total": total,
        "auto_matched": buckets.get(BUCKET_AUTO, 0),
        "needs_review": needing_review,
        "buckets": {bucket: buckets.get(bucket, 0) for bucket in QUEUE_ORDER},
        "actionable": actionable,
        "lead_coverage": (actionable / needing_review) if needing_review else 1.0,
        "confidence": df["confidence"].value_counts().to_dict() if "confidence" in df else {},
    }


# --------------------------------------------------------------------------
# Decision store
# --------------------------------------------------------------------------


class DecisionStore:
    """Reviewer decisions for one dataset, persisted as JSON.

    A review pass over a real complaint export is not a single sitting, so
    decisions are flushed to disk on every write and reloaded by row_key.
    Keyed on the complaint's own ID where it has one, which means re-running
    the pipeline after a code change does not throw away completed review
    work.
    """

    def __init__(self, path: str):
        self.path = path
        self.decisions: dict[str, Decision] = {}
        self.load()

    def load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as handle:
                raw = json.load(handle)
        except (json.JSONDecodeError, OSError):
            # A corrupt store must not block review; start clean rather than
            # crash the app on load.
            return
        if not isinstance(raw, dict):
            return
        known = {f.name for f in fields(Decision)}
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            # A store written by a different build of this app carries fields
            # this Decision no longer has (or is missing ones it gained).
            # Dropping the unknown fields keeps every decision still readable:
            # a half-finished pass over real complaints is hours of a
            # paralegal's work, and losing it — or crashing on open — is a
            # worse outcome than losing one stale attribute.
            usable = {k: v for k, v in value.items() if k in known}
            if not usable.get("row_key") or not usable.get("action"):
                continue
            self.decisions[key] = Decision(**usable)

    def save(self) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        payload = {key: asdict(value) for key, value in self.decisions.items()}
        # Written via a temp file so an interrupted save can't truncate a
        # session's completed work.
        temp_path = f"{self.path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
        os.replace(temp_path, self.path)

    def record(self, decision: Decision) -> None:
        self.decisions[decision.row_key] = decision
        self.save()

    def clear(self, key: str) -> None:
        if key in self.decisions:
            del self.decisions[key]
            self.save()

    def get(self, key: str):
        return self.decisions.get(key)

    def __len__(self) -> int:
        return len(self.decisions)


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

EXPORT_COLUMNS = [
    "final_entity_id",
    "final_name",
    "final_address",
    "final_party_role",
    "final_evidence_source",
    "final_source_record_id",
    "final_control_group_id",
    "review_status",
    "review_note",
    "reviewed_by",
    "reviewed_at",
]


def apply_decisions(
    result_df: pd.DataFrame,
    store: DecisionStore,
    reference_df: pd.DataFrame,
    context: "ReviewContext" = None,
) -> pd.DataFrame:
    """Merge reviewer decisions into the pipeline output as `final_*` columns.

    The pipeline's own columns are left untouched, so the export always shows
    what the tool proposed next to what a human concluded. Rows nobody has
    reviewed are marked `auto` or `pending` — never silently blank, which
    would read as "reviewed and rejected".

    Only the `auto` bucket (HIGH confidence) carries its answer into
    `final_*` unreviewed. A MEDIUM row sits in the verify queue because the
    pipeline asked for a human glance; until one happens it exports as
    `pending` with blank finals, and its proposal stays visible in the
    pipeline's own `entity_id`/`suggested_*` columns. Before 2026-09-24 such a
    row exported as `auto` with a filled `final_entity_id`, which let an
    unfinished queue read as confirmed output (audit release blocker 1).
    """
    out = result_df if "review_bucket" in result_df.columns else add_review_columns(result_df, context)
    out = out.copy()

    finals = {column: [] for column in EXPORT_COLUMNS}
    for _, row in out.iterrows():
        decision = store.get(row["row_key"])
        if decision is None:
            automatic = row.get("review_bucket") == BUCKET_AUTO and bool(_text(row.get("entity_id")))
            resolved = _text(row.get("entity_id")) if automatic else ""
            finals["final_entity_id"].append(resolved)
            finals["final_name"].append(_text(row.get("suggested_name")) if automatic else "")
            finals["final_address"].append(_text(row.get("suggested_address")) if automatic else "")
            finals["final_party_role"].append("")
            finals["final_evidence_source"].append("")
            finals["final_source_record_id"].append("")
            finals["final_control_group_id"].append("")
            finals["review_status"].append("auto" if resolved else "pending")
            finals["review_note"].append("")
            finals["reviewed_by"].append("")
            finals["reviewed_at"].append("")
            continue

        entity_id = _text(decision.entity_id)
        name = _text(decision.name) or registry_name(reference_df, entity_id)
        address = _text(decision.address) or registry_address(reference_df, entity_id)
        if not entity_id:
            # Reviewer found nothing: keep what the complainant typed rather
            # than leaving the row nameless in the cleaned file.
            name = _text(row.get("entered_business_name"))
            address = _text(row.get("entered_address"))
        finals["final_entity_id"].append(entity_id)
        finals["final_name"].append(name)
        finals["final_address"].append(address)
        finals["final_party_role"].append(_text(decision.party_role))
        finals["final_evidence_source"].append(_text(decision.evidence_source))
        finals["final_source_record_id"].append(_text(decision.source_record_id))
        finals["final_control_group_id"].append(_text(decision.control_group_id))
        finals["review_status"].append(decision.action)
        finals["review_note"].append(decision.note)
        finals["reviewed_by"].append(decision.reviewer)
        finals["reviewed_at"].append(decision.decided_at)

    for column, values in finals.items():
        out[column] = values
    return out


def progress(
    result_df: pd.DataFrame, store: DecisionStore, context: "ReviewContext" = None
) -> tuple[int, int]:
    """(decided, total) over the rows that need a human."""
    queue = queue_frame(result_df, context)
    if queue.empty:
        return (0, 0)
    decided = sum(1 for key in queue["row_key"] if store.get(key) is not None)
    return (decided, len(queue))


def split_auto_review(result_df: pd.DataFrame):
    """Split a processed batch into the auto-cleaned rows and the review queue.

    Only BUCKET_AUTO needed no human judgment call. Everything else -- verify,
    review, and even discard rows -- goes to the queue, same as "Review a
    batch"'s queue_frame(): "cleaned" means "nobody needs to look at this."
    """
    is_auto = result_df["review_bucket"] == BUCKET_AUTO
    return result_df[is_auto], result_df[~is_auto]
