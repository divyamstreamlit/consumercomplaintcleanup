"""Reviewer app for the entity cleaner.

Run with (from the project root):
    .venv/bin/streamlit run app.py

The pipeline resolves what it can and deliberately leaves the rest to a
person — for legal case data a wrong auto-match is far more costly than an
extra ten seconds of review. This app is where that review happens, so it is
written for the reviewer (an OAG staffer), not for the developer: no jargon
on screen, every held-back match explained in English, and the queue ordered
so the cheapest decisions come first.

Three modes:
  * Review a batch — upload complaints, work the queue, export a cleaned file.
  * Look up one business — the original single-entry tester.
  * Clean a large file — unattended run over a big export, producing a cleaned
    file plus a queue of only the rows a person still has to decide.

Uses the same process_complaints() as the CLI and the eval script, so what a
reviewer sees always matches a real batch run. The queue logic lives in
src/review.py where it can be unit-tested; this file is presentation only.

Lives at the project root (not src/) so Streamlit's automatic sys.path entry
for the script's own directory resolves `from src...` imports correctly.
"""

import glob
import os
import re
import time
from datetime import datetime, timezone
from html import escape
from io import BytesIO

import pandas as pd
import streamlit as st
from rapidfuzz import fuzz, process

from column_mapping import apply_mapping, missing_required_columns
from src.clean_names import normalize_name
from src.config import MEDIUM_SCORE_THRESHOLD
from src.pipeline import (
    NUM_ALTERNATES,
    process_complaints,
)
from src.residential import (
    candidates_from_json,
    candidates_to_json,
    is_residential_complaint,
)
from src.expired_lane import (
    EXPIRED_MISS_CONFIDENCE,
    EXPIRED_REFERENCE_PATH,
    load_expired_reference,
    search_expired,
)
from src import llm_review
from src.residential_sources import RESIDENTIAL_SOURCE_PATHS
from src.residential_sources import build_index as build_residential_index
from src.residential_sources import sources_version as residential_sources_version
from src.service import Service, open_service
from src.review import (
    ACTION_ACCEPT,
    ACTION_CORRECT,
    ACTION_DISCARD,
    ACTION_LABELS,
    ACTION_UNRESOLVED,
    BUCKET_AUTO,
    BUCKET_BLURBS,
    BUCKET_DISCARD,
    BUCKET_LABELS,
    BUCKET_VERIFY,
    QUEUE_ORDER,
    Decision,
    ReviewContext,
    add_review_columns,
    apply_decisions,
    branch_suggestions,
    candidates_for_row,
    duplicate_complaint_ids,
    explain_row,
    progress,
    queue_frame,
    queue_metrics,
    text_leads,
)
from src.aliases import expand_business_alias, install_reviewer_aliases
from src.reviewer_aliases import ReviewerAliasError, ReviewerAliasStore

REFERENCE_PATH = "data/reference/dc_businesses.csv"
# Registered-agent / point-of-contact side table (scripts/build_contact_reference.py).
# Kept separate from REFERENCE_PATH rather than merged into it -- see that
# script's module docstring for why. Covers 16,583 of 19,053 registry rows;
# a row missing here just has nothing to show, not a lookup failure.
CONTACT_REFERENCE_PATH = "data/reference/dc_businesses_contacts.csv"
# Kept for back-compat/display; the sources actually loaded live in
# src/residential_sources.RESIDENTIAL_SOURCE_PATHS.
RESIDENTIAL_REFERENCE_PATH = RESIDENTIAL_SOURCE_PATHS[0]
# Reviewer-taught nickname expansions. One file for the deployment, not one per
# uploaded batch: a nickname a reviewer expanded while working last month's
# complaints is the same nickname in this month's, and scoping it to the batch
# would throw the lesson away exactly when it starts paying off.
# Overridable so a test (and a deployment that keeps state elsewhere) can point
# this somewhere other than the working tree. Read at import, like the module's
# other path constants.
REVIEWER_ALIASES_PATH = os.environ.get(
    "OAG_REVIEWER_ALIASES_PATH", "output/reviewer_aliases.json"
)
SAMPLE_GLOB = "data/synthetic/*.csv"

CONFIDENCE_STYLE = {
    "HIGH": ("#1e6b3c", "Strong match — safe to accept in bulk."),
    "MEDIUM": ("#8a6300", "Probable match — quick human glance recommended."),
    "REVIEW": ("#a15c00", "Ambiguous — human should decide before use."),
    "NO_MATCH": ("#9c2626", "No confident candidate found."),
}

CUSTOM_CSS = """
<style>
/* Secondary text is a solid colour, never an opacity. Streamlit draws every
   caption at opacity 0.6 of the text colour, which lands at 4.32:1 on the page
   and 4.15:1 on the sidebar; WCAG 1.4.3 asks for 4.5:1. This grey holds above
   5.9:1 on both grounds and stays visibly lighter than the body text.
   tests/test_app_legibility.py composites these values and fails below 4.5:1. */
:root {
    --oag-text-secondary: #555B62;
}

html, body, [class*="css"] {
    font-family: -apple-system, "Helvetica Neue", Arial, sans-serif;
}

/* --- Reading text -------------------------------------------------------
   Paragraphs, captions and alerts: 1.5 line height, and a measure capped at
   75 characters so a wide evidence pane does not stretch a sentence across
   ~95. Radio options and widget labels are Streamlit "labels" and so render
   at 0.875rem; they carry the content the reviewer chooses between, so they
   are raised to body size. */
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li {
    line-height: 1.5;
    max-width: 75ch;
}

div[data-testid="stCaptionContainer"] {
    opacity: 1;
    color: var(--oag-text-secondary);
    font-size: 0.875rem;
    line-height: 1.5;
    max-width: 75ch;
}

div[data-testid="stAlertContainer"] {
    line-height: 1.5;
    max-width: 75ch;
}

/* The one-line hint above the two panes. A caption would take the 75ch cap
   and wrap onto a second line, which on a 720px viewport pushes Confirm 22px
   under the fold (measured at 1280x720); this spans the full width instead. */
.bucket-blurb {
    color: var(--oag-text-secondary);
    font-size: 0.875rem;
    line-height: 1.5;
}

[data-testid="stRadioOption"] [data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"] {
    font-size: 1rem;
}

.muted {
    color: var(--oag-text-secondary);
}

.confidence-badge {
    display: inline-block;
    padding: 0.3rem 0.85rem;
    border-radius: 6px;
    font-size: 1.3rem;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: 0.02em;
}

.confidence-description {
    font-size: 0.9375rem;
    line-height: 1.5;
    max-width: 75ch;
    color: var(--oag-text-secondary);
    margin-top: 0.4rem;
    margin-bottom: 1.1rem;
}

.field-label {
    font-size: 0.875rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--oag-text-secondary);
    margin-bottom: 0.1rem;
}

.field-value {
    font-size: 1rem;
    font-weight: 500;
    margin-bottom: 0.9rem;
}

/* .alt-row and .sugg-row were identical, so the two lists read as equal
   weight. They are not: see the note in single_lookup. Weight is carried by
   size and by the secondary text colour, plus a neutral rule. */
.alt-row {
    font-size: 0.9375rem;
    line-height: 1.5;
    max-width: 75ch;
    color: var(--oag-text-secondary);
    margin-bottom: 0.2rem;
}

.sugg-row {
    font-size: 1rem;
    line-height: 1.5;
    max-width: 75ch;
    margin-bottom: 0.5rem;
    border-left: 2px solid rgba(128, 128, 128, 0.35);
    padding-left: 0.6rem;
}

.entered-card {
    border-left: 3px solid rgba(128, 128, 128, 0.45);
    padding: 0.15rem 0 0.15rem 0.9rem;
    margin-bottom: 1rem;
}

.entered-name {
    font-size: 1.45rem;
    font-weight: 700;
    line-height: 1.25;
}

.entered-address {
    font-size: 1.05rem;
    line-height: 1.5;
    color: var(--oag-text-secondary);
}

.bucket-heading {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--oag-text-secondary);
}

/* --- Two-pane review layout -------------------------------------------
   The decision rail is the right-hand column of the review pane. It carries
   an empty marker div so this rule can find that one column without styling
   every other st.columns block on the page (metrics, nav, search results).

   align-self keeps the column at its own content height instead of being
   stretched to match the evidence column; a stretched flex item is exactly
   as tall as its containing block and so has nowhere to travel, which is
   the usual reason position:sticky silently does nothing inside Streamlit. */
[data-testid="stColumn"]:has(.decision-rail-marker) {
    position: sticky;
    top: 0.75rem;
    align-self: flex-start;
}

/* --- Side-by-side pickers ---------------------------------------------
   Name matches on the left, the address-aware branches on the right -- but
   only where the pane can hold both. Measured at a 1121px viewport: the
   evidence pane is 409px, so each half lands at 188px, narrower than a single
   option label renders. Under the breakpoint the two groups stack, branches
   first, which is where they sat before they became selectable.

   Keyed off an empty marker emitted immediately before the columns and
   matched as an adjacent sibling. The obvious rule -- :has(.picker-split-marker)
   on the block itself -- also matches the outer evidence/rail row, which
   contains the marker several levels deeper, and wrapping that row drops the
   sticky decision rail below the evidence.

   The query reads the viewport, so a collapsed sidebar buys ~300px that this
   rule cannot see: it stacks a little earlier than it strictly has to. */
@media (max-width: 1280px) {
    [data-testid="stElementContainer"]:has(.picker-split-marker) + * [data-testid="stHorizontalBlock"],
    [data-testid="stElementContainer"]:has(.picker-split-marker) + [data-testid="stHorizontalBlock"] {
        flex-wrap: wrap;
    }

    [data-testid="stElementContainer"]:has(.picker-split-marker) + * [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
    [data-testid="stElementContainer"]:has(.picker-split-marker) + [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 100%;
    }

    [data-testid="stElementContainer"]:has(.picker-split-marker) + * [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child,
    [data-testid="stElementContainer"]:has(.picker-split-marker) + [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child {
        order: -1;
    }
}

.rail-card {
    border: 1px solid rgba(128, 128, 128, 0.28);
    border-radius: 10px;
    padding: 0.7rem 0.85rem;
    margin-bottom: 0.5rem;
}

/* Streamlit's default rule spends ~2rem above and below each divider. Two of
   them sit above the decision, which was enough on a 720px viewport to push
   Confirm under the fold at the top of the page. */
[data-testid="stMain"] hr {
    margin-top: 0.7rem;
    margin-bottom: 0.7rem;
}

/* The pick the reviewer is about to commit. Given a heavier border than the
   complaint card above it because it is the one thing on screen that a
   mis-click would get wrong. */
.rail-card--active {
    /* Tracks primaryColor in .streamlit/config.toml. Stated at an opacity
       that carries on both grounds: the earlier pale blue vanished against a
       light background, and this card is the one the reviewer checks before
       committing. */
    border-color: rgba(31, 111, 178, 0.7);
    border-left-width: 3px;
}

.rail-card--empty {
    border-style: dashed;
}

.rail-label {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--oag-text-secondary);
    margin-bottom: 0.3rem;
}

.rail-name {
    font-size: 1.02rem;
    font-weight: 650;
    line-height: 1.3;
    word-break: break-word;
}

.rail-address {
    font-size: 0.9375rem;
    color: var(--oag-text-secondary);
    margin-top: 0.15rem;
    line-height: 1.5;
    word-break: break-word;
}

.rail-position {
    font-size: 0.875rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--oag-text-secondary);
    margin-bottom: 0.35rem;
}

/* --- Compact metric strip ---------------------------------------------
   Three st.metric blocks cost ~100px of vertical space near the top of a
   page whose real problem is height. Same three numbers, one line. */
.metric-strip {
    display: flex;
    gap: 2.1rem;
    align-items: baseline;
    flex-wrap: wrap;
    margin-bottom: 0.55rem;
}

.metric-item {
    display: flex;
    align-items: baseline;
    gap: 0.4rem;
}

.metric-value {
    font-size: 1.45rem;
    font-weight: 700;
    line-height: 1;
}

.metric-label {
    font-size: 0.9375rem;
    color: var(--oag-text-secondary);
}

/* Header chrome is trimmed so the decision clears the fold on a 720px
   viewport. Streamlit's default h1 and container padding together cost about
   100px at the top of a page whose whole problem is vertical budget. */
/* Streamlit's header is 60px and absolutely positioned, so it overlays the
   block container rather than displacing it: padding below ~3.75rem slides
   the page title underneath the toolbar. This clears it and no more --
   the default 6rem spends 96px on a page whose problem is vertical budget. */
[data-testid="stMainBlockContainer"] {
    padding-top: 4.2rem;
}

[data-testid="stMain"] h1 {
    font-size: 1.95rem;
    padding-top: 0;
    padding-bottom: 0.3rem;
    line-height: 1.2;
}
</style>
"""


# --------------------------------------------------------------------------
# Data loading — cached so working the queue doesn't re-run the pipeline on
# every click. Streamlit reruns the whole script per interaction.
# --------------------------------------------------------------------------


@st.cache_data
def load_reference():
    return pd.read_csv(REFERENCE_PATH)


@st.cache_data
def load_contact_reference():
    if not os.path.exists(CONTACT_REFERENCE_PATH):
        return pd.DataFrame(columns=["entity_id"])
    return pd.read_csv(CONTACT_REFERENCE_PATH, dtype=str).fillna("")


@st.cache_resource
def review_service() -> Service:
    """The decision and evidence store (src/service.py), opened once per
    process. The first open imports the JSON decisions in
    output/review_decisions/; a corrupt store stops the app with an error
    rather than opening empty."""
    return open_service(load_reference(), REFERENCE_PATH)


@st.cache_data
def llm_shadow_summary() -> dict:
    """The shadow run's measured results, read once per process; {} when the
    file is missing, which hides the track-record line."""
    return llm_review.load_shadow_summary()


@st.cache_resource
def review_context(reference_path: str) -> ReviewContext:
    """Registry indexes used to judge candidates. Built once per process:
    the token-frequency pass walks all 18,048 registry rows."""
    return ReviewContext.build(load_reference())


@st.cache_resource
def registry_choices(reference_path: str):
    """Normalized name index for the reviewer's manual registry search.

    Built once and held: it is a full pass over all 18,048 registry rows, and
    the search box below would otherwise rebuild it on every keystroke.

    This docstring used to justify the cache by saying fuzzy_match() rebuilds
    the dict on every call. That was wrong on both counts, corrected 2026-09-05.
    Since the PERF-1 hoist fuzzy_match() takes `name_choices` and rebuilds only
    when it is omitted; and this dict never reaches fuzzy_match() anyway --
    search_registry() hands it straight to process.extract(). The cache is
    still right, for the reason stated above.
    """
    reference_df = load_reference()
    return {
        row.entity_id: normalize_name(row.registered_name)
        for row in reference_df.itertuples(index=False)
    }


def residential_reference_version(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS) -> str:
    """Cheap cache key that changes whenever ANY residential source is rebuilt.

    Delegates to src/residential_sources.py so the app and the CLI can never
    diverge on which sources they load or when their caches invalidate.
    """
    return residential_sources_version(paths)


@st.cache_resource
def residential_index(reference_version: str):
    """Build the combined property/party index once per source snapshot.

    Still takes the version string as a parameter (not just the paths) so
    Streamlit's cache_resource invalidates when either source's stat changes,
    even though the paths themselves are fixed by RESIDENTIAL_SOURCE_PATHS.
    """
    if reference_version == "missing":
        return None
    return build_residential_index(RESIDENTIAL_SOURCE_PATHS)


_STOREFRONT_MISS_CONFIDENCE = {"REVIEW", "NO_MATCH"}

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
_RESIDENTIAL_RECLASSIFY_NAME_SCORE = MEDIUM_SCORE_THRESHOLD


def attach_residential_evidence(result_df: pd.DataFrame) -> pd.DataFrame:
    """Attach reviewer-only property leads; also promotes a REVIEW storefront
    row to MEDIUM when the rental registry independently confirms it (see
    _RESIDENTIAL_RECLASSIFY_NAME_SCORE). Every other row's confidence and
    suggestion are left exactly as the storefront pipeline set them.
    """
    out = result_df.copy()
    index = residential_index(residential_reference_version())
    routed = []
    candidate_counts = []
    candidate_payloads = []
    quadrant_alternatives = []
    address_lead_payloads = []
    reclassified_flags = []
    residential_registered_businesses = []
    for idx, row in out.iterrows():
        entity_id = row.get("entity_id")
        has_resolved_entity = (
            entity_id is not None
            and pd.notna(entity_id)
            and str(entity_id).strip() != ""
        )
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
        # which lane owns the row's decision (see the residential_routed
        # branch in single_lookup/render_review_row).
        confidence = str(row.get("confidence", ""))
        address_leads: list = []
        if (
            not is_residential
            and not has_resolved_entity
            and confidence in _STOREFRONT_MISS_CONFIDENCE
            and index is not None
        ):
            address_leads = index.lookup_complaint(row)
        address_lead_payloads.append(candidates_to_json(address_leads))

        # address_leads is already sorted best-name_score-first (see
        # ResidentialIndex.lookup); a name_score of None means nothing was
        # typed to compare, which never clears a numeric threshold.
        reclassified = False
        if address_leads and confidence == "REVIEW":
            top = address_leads[0]
            if (
                top.name_score is not None
                and top.name_score >= _RESIDENTIAL_RECLASSIFY_NAME_SCORE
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
    out["residential_routed"] = routed
    out["residential_candidate_count"] = candidate_counts
    out["residential_candidates"] = candidate_payloads
    out["residential_quadrant_alternatives"] = quadrant_alternatives
    out["residential_address_leads"] = address_lead_payloads
    out["residential_reclassified"] = reclassified_flags
    out["residential_registered_businesses"] = residential_registered_businesses
    return out


def read_uploaded_csv(payload: bytes, source_name: str, **kwargs) -> pd.DataFrame:
    """Read an uploaded CSV, tolerating the cp1252 export habit of Excel on
    Windows (curly quotes, accented Latin-1 characters) that plain utf-8
    can't decode. Raises a ValueError naming the file instead of letting a
    UnicodeDecodeError reach the Streamlit page.
    """
    try:
        return pd.read_csv(BytesIO(payload), encoding="utf-8", **kwargs)
    except UnicodeDecodeError:
        try:
            return pd.read_csv(BytesIO(payload), encoding="cp1252", **kwargs)
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"{source_name} isn't in a text encoding this tool can read "
                "(tried UTF-8 and Windows-1252). Re-save it as a UTF-8 CSV "
                "and upload it again."
            ) from exc


def reviewer_alias_store() -> ReviewerAliasStore:
    """The deployment's reviewer-taught alias table, loaded once per session.

    Held in session_state rather than a cache_resource so a write is visible
    to the very next rerun without a cache invalidation dance -- the store
    flushes to disk on every write and is re-read on the next fresh session.
    """
    store = st.session_state.get("alias_store")
    if store is None:
        store = ReviewerAliasStore(REVIEWER_ALIASES_PATH)
        st.session_state.alias_store = store
    return store


@st.cache_data(show_spinner=False)
def run_pipeline(
    payload: bytes,
    source_name: str,
    residential_version: str = "",
    reviewer_alias_version: str = "",
):
    """Run the pipeline over an uploaded/selected CSV.

    Cached on the file's bytes, so re-running the same file is free.

    `reviewer_alias_version` is a digest of the installed reviewer alias table
    (ReviewerAliasStore.fingerprint()). It is unread inside this function and
    exists only as part of the cache key: teaching or deleting an alias changes
    the digest, which is what makes the file re-run instead of returning the
    result computed before the alias existed. Its default of "" is the digest
    a caller passes when no aliases are installed, so an unchanged store keeps
    hitting the same cache entry as before this parameter was added.
    """
    complaints_df = read_uploaded_csv(payload, source_name)
    missing = {"entered_business_name", "entered_address"} - set(complaints_df.columns)
    if missing:
        raise ValueError(
            f"{source_name} is missing required column(s): {', '.join(sorted(missing))}. "
            "The file needs an 'entered_business_name' and an 'entered_address' column."
        )

    reference_df = load_reference()
    result = process_complaints(complaints_df, reference_df)
    result = attach_residential_evidence(result)
    return add_review_columns(result, review_context(REFERENCE_PATH))


def search_registry(query: str, limit: int = 8):
    """Top registry rows by name for a reviewer's manual search."""
    normalized = normalize_name(query)
    if not normalized:
        return []
    reference_df = load_reference()
    hits = process.extract(
        normalized, registry_choices(REFERENCE_PATH), scorer=fuzz.WRatio, limit=limit
    )
    by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    out = []
    for _choice, score, entity_id in hits:
        row = by_id.get(entity_id)
        if row is not None:
            out.append((entity_id, row.registered_name, row.address_line1, score))
    return out


# --------------------------------------------------------------------------
# Small render helpers
# --------------------------------------------------------------------------


# Every helper below styles its output with unsafe_allow_html, so each value
# interpolated into that markup goes through _safe() first. Complaint text is
# whatever a member of the public typed into a form: a name holding "<" or "&"
# would otherwise render wrong or disappear, and a name holding a tag would be
# interpreted as markup. Registry values get the same treatment — the reviewer
# needs to see the string as it actually is, not as a browser reinterprets it.
def _safe(value) -> str:
    return escape(str(value))


def _plain(value) -> str:
    """A cell's text, with pandas' missing values read as empty rather than "nan".

    src/review.py's `_text` does this for the review module; app.py needs the
    same coercion and should not import a private helper across the boundary.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


_ROLE_LABELS = {
    "property_owner": "property owner",
    "property_manager": "property manager",
    "registered_agent": "registered agent",
    "housing_licensee": "housing business licensee",
    "owner": "owner of record",
    "unit_owner": "condominium unit owner",
}

# Source tags that reach the reviewer as stored in the contact reference
# (data/reference/dc_businesses_contacts.csv). The residential tags are glossed
# by llm_review.SOURCE_GLOSS, so the app and the AI prompt name them alike.
_CONTACT_SOURCE_LABELS = {
    "BBL": "DC business licence record",
    "DSLBD": "DC Department of Small and Local Business Development record",
}


def plain_role(role, capitalize: bool = False) -> str:
    """A housing party's role in words: "property_owner" reads "property owner".

    Roles outside the known set fall back to the stored tag with underscores
    read as spaces, so a new role still reads as words rather than as a code.
    """
    text = _plain(role)
    label = _ROLE_LABELS.get(text, text.replace("_", " "))
    return label[:1].upper() + label[1:] if capitalize else label


def plain_source(source) -> str:
    """The record source in words: "dc_otr_itspe" reads "DC Office of Tax and
    Revenue owner of record". An unknown tag is shown as stored."""
    text = _plain(source)
    return llm_review.SOURCE_GLOSS.get(text) or _CONTACT_SOURCE_LABELS.get(text, text)


def plain_evidence(tier) -> str:
    """An evidence tier as a phrase: "strong" reads "strong evidence"."""
    text = _plain(tier).lower()
    return f"{text} evidence" if text else ""


def render_confidence_badge(confidence: str):
    color, description = CONFIDENCE_STYLE.get(confidence, ("#555555", ""))
    st.markdown(
        f'<span class="confidence-badge" style="background-color:{color}">{_safe(confidence)}</span>'
        f'<div class="confidence-description">{_safe(description)}</div>',
        unsafe_allow_html=True,
    )


def render_field(label: str, value):
    shown = value if value is not None and pd.notna(value) and str(value).strip() else "—"
    st.markdown(
        f'<div class="field-label">{_safe(label)}</div>'
        f'<div class="field-value">{_safe(shown)}</div>',
        unsafe_allow_html=True,
    )


def render_entered(row):
    name = row.get("entered_business_name") or "(no name given)"
    address = row.get("entered_address") or "(no address given)"
    st.markdown(
        f'<div class="entered-card"><div class="entered-name">{_safe(name)}</div>'
        f'<div class="entered-address">{_safe(address)}</div></div>',
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------
# Mode: review a batch
# --------------------------------------------------------------------------


def pick_source():
    """Let the reviewer upload a complaints file or pick a bundled one."""
    uploaded = st.sidebar.file_uploader("Complaints file (CSV)", type=["csv"])
    if uploaded is not None:
        return uploaded.getvalue(), uploaded.name

    samples = sorted(glob.glob(SAMPLE_GLOB))
    if not samples:
        return None, None
    st.sidebar.caption("…or try one of the example files:")
    choice = st.sidebar.selectbox(
        "Example file",
        ["(none)"] + [os.path.basename(path) for path in samples],
        label_visibility="collapsed",
    )
    if choice == "(none)":
        return None, None
    path = next(p for p in samples if os.path.basename(p) == choice)
    with open(path, "rb") as handle:
        return handle.read(), choice


def render_column_mapping_ui(payload: bytes, source_name: str, key_prefix: str):
    """Let the reviewer map a file's own columns to entered_business_name /
    entered_address instead of renaming them in Excel first.

    Mirrors the adapter contract's business-name and business-address
    fields (docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md §3) -- it does
    not invent a mapping shape of its own. `column_mapping.apply_mapping()`
    does the actual (lossless) rename/compose; this function is presentation
    only, same division as the rest of this file.

    Returns the file's bytes unchanged when the required columns are
    already present. Otherwise returns the remapped CSV bytes once the
    reviewer confirms a mapping, or None while the mapping form is still
    being filled in -- callers should stop rendering for this upload until
    they get bytes back.
    """
    columns = list(read_uploaded_csv(payload, source_name, nrows=0).columns)
    if not missing_required_columns(columns):
        return payload

    cache_key = (source_name, hash(payload))
    mapped_key = f"{key_prefix}_mapped_bytes"
    mapped_key_id = f"{key_prefix}_mapped_key"
    if st.session_state.get(mapped_key_id) == cache_key:
        return st.session_state[mapped_key]

    st.warning(
        f"**{source_name}** doesn't have the columns this tool expects "
        "(**entered_business_name** and **entered_address**). Map its own "
        "columns below instead of renaming them in a spreadsheet first."
    )
    name_col = st.selectbox(
        "Which column holds the business name?",
        columns,
        key=f"{key_prefix}_name_col",
    )
    compose = st.checkbox(
        "The address is split across more than one column",
        key=f"{key_prefix}_compose",
    )
    if compose:
        address_cols = st.multiselect(
            "Which columns make up the address, in the order they should "
            "be joined?",
            columns,
            key=f"{key_prefix}_address_cols_multi",
        )
    else:
        single = st.selectbox(
            "Which column holds the address?",
            columns,
            key=f"{key_prefix}_address_col_single",
        )
        address_cols = [single] if single else []

    if not st.button("Use this mapping", key=f"{key_prefix}_apply"):
        return None
    if not address_cols:
        st.error("Pick at least one address column.")
        return None

    mapped_df = apply_mapping(
        read_uploaded_csv(payload, source_name), name_col, tuple(address_cols)
    )
    mapped_bytes = mapped_df.to_csv(index=False).encode("utf-8")
    st.session_state[mapped_key] = mapped_bytes
    st.session_state[mapped_key_id] = cache_key
    return mapped_bytes


def decision_controls(row, reference_df, store, reviewer, cursor=0, queue_len=1):
    """The decision panel for one queued row, as two panes.

    The left pane carries the evidence, the right pane carries the decision,
    and the right pane is sticky (see CUSTOM_CSS). Before this split the page
    ran to roughly 2100px for a single row: the reviewer scrolled past the
    complaint to reach Confirm, so the decision was made from memory of a
    business name that had left the screen. Everything needed to commit --
    what the complaint said, what will be recorded, and the buttons -- now
    stays in view while the candidate list scrolls beside it.
    """
    key = row["row_key"]
    existing = store.get(key)
    context = review_context(REFERENCE_PATH)
    candidates = candidates_for_row(row, reference_df, context)
    residential_routed = str(row.get("residential_routed", "")).lower() == "true"
    try:
        residential_candidates = candidates_from_json(row.get("residential_candidates", ""))
    except (TypeError, ValueError):
        residential_candidates = []
    if residential_routed:
        # Housing relationships never enter the storefront candidate space.
        # A co-located shop cannot become the respondent to a tenant complaint.
        candidates = []
    # The decision log records what the reviewer was shown (step 3 labels).
    store.show(key, residential_candidates if residential_routed else candidates)

    evidence, rail = st.columns([2, 1], gap="large")

    with evidence:
        st.markdown(f'<div class="bucket-heading">{BUCKET_LABELS[row["review_bucket"]]}</div>', unsafe_allow_html=True)
        render_entered(row)
        st.info(explain_row(row, context))

        for lead in text_leads(row):
            st.caption(lead)

        NONE_LABEL = "None of these — let me search"
        options = [c.entity_id for c in candidates] + ["__none__"]
        by_id = {c.entity_id: c for c in candidates}
        restored = existing.entity_id if existing is not None else ""

        # Address-aware branches were display-only until now: the reviewer read
        # them in an expander and then re-picked the same business by hand from
        # the name list. They are the strongest signal these rows carry, so they
        # get their own picker beside the name matches instead of a paragraph
        # above them. A branch with no registry ID cannot be recorded as a
        # resolution, so it stays text rather than becoming a dead option.
        branches = branch_suggestions(row)
        suggestions = [s for s in branches if s.entity_id]
        unpickable = [s for s in branches if not s.entity_id]

        def label_for(option):
            if option == "__none__":
                return NONE_LABEL
            candidate = by_id[option]
            return f"{candidate.name} — {candidate.address or 'no address on file'}"

        # Match score moves out of the option label and under it: side by side
        # each list gets half the pane, and the old one-line label ran 520px
        # against a 190px column.
        def caption_for(option):
            return "" if option == "__none__" else by_id[option].detail

        sugg_options = [f"sugg-{i}" for i in range(1, len(suggestions) + 1)]
        sugg_by_option = dict(zip(sugg_options, suggestions))

        def sugg_label_for(option):
            suggestion = sugg_by_option[option]
            return f"{suggestion.name} — {suggestion.address or 'no address on file'}"

        name_key = f"choice-{key}"
        sugg_key = f"suggpick-{key}"

        # One decision, two radio groups: whichever the reviewer touches last
        # wins and the other empties on the same rerun. A sibling widget's key
        # written inside an on_change callback is applied before that rerun
        # renders the sibling, so the two groups cannot disagree about the pick.
        def clear_suggestion_pick():
            if st.session_state.get(name_key) is not None:
                st.session_state[sugg_key] = None

        def clear_name_pick():
            if st.session_state.get(sugg_key) is not None:
                st.session_state[name_key] = None

        residential_pick = None
        residential_by_option = {}
        if residential_routed:
            chosen = None
            sugg_pick = None
            if residential_candidates:
                residential_options = [
                    f"residential-{position}"
                    for position in range(len(residential_candidates))
                ]
                residential_by_option = dict(
                    zip(residential_options, residential_candidates)
                )

                def residential_label(option):
                    candidate = residential_by_option[option]
                    role = plain_role(candidate.party_role)
                    return f"{candidate.party_name} — {role}"

                def residential_caption(option):
                    candidate = residential_by_option[option]
                    validity = " to ".join(
                        value or "open"
                        for value in (candidate.valid_from, candidate.valid_to)
                    )
                    score = (
                        f"; entered-name score {candidate.name_score:.0f}"
                        if candidate.name_score is not None
                        else ""
                    )
                    return (
                        f"{plain_source(candidate.source)}; record {candidate.source_record_id}; "
                        f"valid {validity}{score}"
                    )

                restored_option = next(
                    (
                        option
                        for option, candidate in residential_by_option.items()
                        if candidate.party_id == restored
                        and candidate.party_role == getattr(existing, "party_role", "")
                    ),
                    None,
                )
                residential_pick = st.radio(
                    "Residential property records",
                    residential_options,
                    index=(
                        residential_options.index(restored_option)
                        if restored_option is not None
                        else None
                    ),
                    format_func=residential_label,
                    captions=[
                        residential_caption(option)
                        for option in residential_options
                    ],
                    key=f"residential-pick-{key}",
                )
                st.caption(
                    "These records are scoped to this property. Roles are kept "
                    "separate, and nothing is selected automatically."
                )
            else:
                st.warning(residential_empty_reason(row))
        elif suggestions:
            # Nothing is pre-selected while both groups are on screen: a default
            # pick in either one reads as an answer the tool already has, and the
            # reason this row is queued is that it does not. A pick the reviewer
            # made earlier is still restored -- that is their answer, not ours.
            name_index = options.index(restored) if restored in by_id else None
            sugg_index = next(
                (i for i, s in enumerate(suggestions) if s.entity_id == restored), None
            )
            # Empty marker for the responsive rule in CUSTOM_CSS, which finds
            # the split by adjacent sibling; see the note there for why it is
            # emitted beside the columns rather than inside one.
            st.markdown('<div class="picker-split-marker"></div>', unsafe_allow_html=True)
            names_pane, sugg_pane = st.columns(2, gap="medium")
            with names_pane:
                chosen = st.radio(
                    "Name match" if candidates else "No name matches found",
                    options,
                    index=name_index,
                    format_func=label_for,
                    captions=[caption_for(option) for option in options],
                    key=name_key,
                    on_change=clear_suggestion_pick,
                )
            with sugg_pane:
                sugg_pick = st.radio(
                    "Address-aware suggestion",
                    sugg_options,
                    index=sugg_index,
                    format_func=sugg_label_for,
                    captions=[sugg_by_option[option].reason for option in sugg_options],
                    key=sugg_key,
                    on_change=clear_name_pick,
                )
                for suggestion in unpickable:
                    st.caption(
                        f"{suggestion.name} — {suggestion.address or 'no address on file'} "
                        "(no registry ID on file, so it cannot be recorded here)"
                    )
        else:
            sugg_pick = None
            default_index = 0
            if restored in by_id:
                default_index = options.index(restored)
            elif not candidates:
                default_index = len(options) - 1

            if candidates:
                chosen = st.radio(
                    "Which business is this?",
                    options,
                    index=default_index,
                    format_func=label_for,
                    captions=[caption_for(option) for option in options],
                    key=name_key,
                )
            else:
                st.write("The tool found no candidates for this complaint.")
                chosen = "__none__"

        searched_id = ""
        searched_name = ""
        searched_address = ""
        if chosen == "__none__":
            query = st.text_input(
                "Search the business registry by name", key=f"search-{key}",
                placeholder="e.g. Compass Coffee",
            )
            if query:
                hits = search_registry(query)
                if hits:
                    labels = {
                        entity_id: f"{name} — {address or 'no address on file'}"
                        for entity_id, name, address, _score in hits
                    }
                    picked = st.radio(
                        "Search results",
                        ["__skip__"] + list(labels),
                        format_func=lambda o: "None of these either" if o == "__skip__" else labels[o],
                        key=f"searchpick-{key}",
                    )
                    if picked != "__skip__":
                        searched_id = picked
                        match = next(h for h in hits if h[0] == picked)
                        searched_name, searched_address = match[1], match[2]
                else:
                    st.caption("No registry entries came close to that name.")

        # After the evidence and the options, so the reviewer has read both
        # before the AI's answer.
        render_ai_suggestion(
            row, reference_df, key=f"queue-{key}",
            batch_id=getattr(store, "batch_id", None), reviewer=reviewer,
        )

        with st.expander("What the tool wrote for this row"):
            st.dataframe(row.to_frame().T, hide_index=True, width="stretch")

    # Four ways in, one answer out. Residential parties retain their role and
    # provenance rather than being flattened into a storefront registry row.
    selected_role = ""
    selected_source = ""
    selected_source_record_id = ""
    selected_control_group_id = ""
    if residential_pick is not None:
        picked_residential = residential_by_option[residential_pick]
        selected_id = picked_residential.party_id
        selected_name = picked_residential.party_name
        selected_address = picked_residential.premise_address
        selected_role = picked_residential.party_role
        selected_source = picked_residential.source
        selected_source_record_id = picked_residential.source_record_id
        selected_control_group_id = picked_residential.control_group_id
    elif sugg_pick is not None:
        picked_suggestion = sugg_by_option[sugg_pick]
        selected_id = picked_suggestion.entity_id
        selected_name = picked_suggestion.name
        selected_address = picked_suggestion.address
    elif chosen == "__none__":
        selected_id, selected_name, selected_address = searched_id, searched_name, searched_address
    elif chosen is None:
        selected_id, selected_name, selected_address = "", "", ""
    else:
        selected_id = chosen
        selected_name = by_id[chosen].name
        selected_address = by_id[chosen].address

    with rail:
        # Empty by design: the sticky rule keys on this marker to find the
        # decision column and leave every other column alone.
        st.markdown('<div class="decision-rail-marker"></div>', unsafe_allow_html=True)

        st.markdown(
            f'<div class="rail-position">Row {cursor + 1} of {queue_len}</div>',
            unsafe_allow_html=True,
        )
        nav_prev, nav_next = st.columns(2)
        with nav_prev:
            if st.button("← Prev", disabled=cursor == 0, key=f"prev-{key}", width="stretch"):
                st.session_state.cursor = cursor - 1
                st.rerun()
        with nav_next:
            if st.button("Next →", disabled=cursor >= queue_len - 1, key=f"next-{key}", width="stretch"):
                st.session_state.cursor = cursor + 1
                st.rerun()

        # The complaint, repeated here. This is the point of the whole pane:
        # the evidence column is long enough to scroll the complaint off the
        # top, and it is what the decision is about.
        st.markdown(
            '<div class="rail-card">'
            '<div class="rail-label">Complaint says</div>'
            f'<div class="rail-name">{_safe(row.get("entered_business_name") or "(no name given)")}</div>'
            f'<div class="rail-address">{_safe(row.get("entered_address") or "(no address given)")}</div>'
            "</div>",
            unsafe_allow_html=True,
        )

        # What Confirm would write, spelled out next to the button. The old
        # layout carried this by naming the business in the button label; the
        # rail is too narrow for a long name to survive that, so the card does
        # the same job with room to render the address as well.
        if selected_id:
            role_line = (
                f'<div class="rail-address">{_safe(plain_role(selected_role, capitalize=True))}</div>'
                if selected_role
                else ""
            )
            st.markdown(
                '<div class="rail-card rail-card--active">'
                '<div class="rail-label">Will record</div>'
                f'<div class="rail-name">{_safe(selected_name)}</div>'
                f"{role_line}"
                f'<div class="rail-address">{_safe(selected_address or "no address on file")}</div>'
                "</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="rail-card rail-card--empty">'
                '<div class="rail-label">Will record</div>'
                '<div class="rail-address">Nothing picked yet.</div>'
                "</div>",
                unsafe_allow_html=True,
            )

        note = st.text_input(
            "Note (optional)",
            value=existing.note if existing else "",
            key=f"note-{key}",
            placeholder="Anything the next person should know",
        )

        disabled = not selected_id
        label = "Confirm" if selected_id else "Confirm (pick one first)"
        if st.button(label, type="primary", disabled=disabled, key=f"confirm-{key}", width="stretch"):
            # A branch pick is the reviewer supplying the answer on a row the
            # tool left blank -- same standing as a search hit, so: correct.
            action = ACTION_CORRECT if residential_pick is not None or sugg_pick is not None or chosen == "__none__" or (
                candidates and by_id.get(chosen) and by_id[chosen].source not in ("withheld", "matched")
            ) else ACTION_ACCEPT
            store.record(
                Decision(
                    row_key=key,
                    action=action,
                    entity_id=selected_id,
                    name=selected_name,
                    address=selected_address,
                    party_role=selected_role,
                    evidence_source=selected_source,
                    source_record_id=selected_source_record_id,
                    control_group_id=selected_control_group_id,
                    note=note,
                    reviewer=reviewer,
                )
            )
            advance()
            st.rerun()

        # Teach the nickname. Offered only where it can pay: the reviewer has
        # named an entity, and the tool did not already get there from what
        # was typed. An alias records a *name*, never the entity_id -- an
        # entity_id override would skip the fuzzy match and both address nets
        # that make a wrong alias safe to accept (src/reviewer_aliases.py).
        entered_name = _plain(row.get("entered_business_name"))
        already_expanded = (
            expand_business_alias(entered_name) != entered_name if entered_name else False
        )
        if selected_id and entered_name and selected_name and not already_expanded:
            if normalize_name(entered_name) != normalize_name(selected_name):
                with st.expander("Teach this nickname", expanded=False):
                    st.caption(
                        "Next time someone types this nickname the tool will look "
                        "up the full name instead. It still has to match the "
                        "registry and agree with the address, so a wrong entry "
                        "here sends the row to review rather than resolving it."
                    )
                    alias_text = st.text_input(
                        "When a complaint says",
                        value=entered_name,
                        key=f"alias-from-{key}",
                        help="Matched on the opening words, so trim this to just "
                        "the nickname — a branch or street left on the end "
                        "narrows it to complaints that spell it the same way.",
                    )
                    canonical_text = st.text_input(
                        "look up",
                        value=selected_name,
                        key=f"alias-to-{key}",
                    )
                    if st.button("Save nickname", key=f"alias-save-{key}", width="stretch"):
                        try:
                            alias_store = reviewer_alias_store()
                            alias_store.add(
                                alias_text,
                                canonical_text,
                                reviewer=reviewer,
                                note=note,
                                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                source_row_key=key,
                            )
                        except ReviewerAliasError as error:
                            st.warning(str(error))
                        else:
                            # Install before the rerun so the re-run pipeline
                            # (whose cache key just changed with the store's
                            # fingerprint) sees the new entry on this pass.
                            install_reviewer_aliases(alias_store.as_table())
                            st.session_state.alias_toast = (
                                f"Saved: “{alias_text}” now looks up “{canonical_text}”."
                            )
                            st.rerun()

        none_action = (
            ACTION_UNRESOLVED
            if residential_routed
            else (
                ACTION_DISCARD
                if row["review_bucket"] == BUCKET_DISCARD
                else ACTION_UNRESOLVED
            )
        )
        if residential_routed:
            none_label = "No responsible party found"
        else:
            none_label = "Dismiss — not a business" if none_action == ACTION_DISCARD else "No match in registry"
        if st.button(none_label, key=f"nomatch-{key}", width="stretch"):
            store.record(
                Decision(row_key=key, action=none_action, note=note, reviewer=reviewer)
            )
            advance()
            st.rerun()

        if st.button("Skip", key=f"skip-{key}", width="stretch"):
            advance()
            st.rerun()

        if existing is not None:
            st.success(
                f"Recorded: {ACTION_LABELS[existing.action]}"
                + (f" — {existing.name}" if existing.name else "")
            )
            if st.button("Undo this decision", key=f"undo-{key}", width="stretch"):
                store.clear(key)
                st.rerun()


def render_taught_nicknames_sidebar() -> None:
    """List the reviewer-taught nicknames, with a way to take one back.

    A feedback loop a reviewer cannot inspect or undo is one they have to
    trust blind. Deleting an entry here removes it from the store and from the
    installed overlay, which changes the store's fingerprint and so re-runs the
    open batch without it -- the same path teaching one takes, in reverse.
    """
    store = reviewer_alias_store()
    toast = st.session_state.pop("alias_toast", None)
    if toast:
        st.sidebar.success(toast)
    if not len(store):
        return
    st.sidebar.divider()
    with st.sidebar.expander(f"Nicknames you taught ({len(store)})", expanded=False):
        for entry in sorted(store.entries(), key=lambda e: e.alias.lower()):
            st.markdown(f"**{_safe(entry.alias)}** → {_safe(entry.canonical)}")
            byline = " · ".join(
                part for part in (entry.reviewer, entry.created_at[:10]) if part
            )
            if byline:
                st.caption(byline)
            if st.button("Remove", key=f"alias-rm-{entry.alias}", width="stretch"):
                store.remove(entry.alias)
                install_reviewer_aliases(store.as_table())
                st.session_state.alias_toast = f"Removed “{entry.alias}”."
                st.rerun()


def advance():
    st.session_state.cursor = st.session_state.get("cursor", 0) + 1


def review_batch(reference_df, reviewer):
    payload, source_name = pick_source()
    if payload is None:
        st.info(
            "Upload a complaints CSV in the sidebar to begin. It needs an "
            "**entered_business_name** column and an **entered_address** column; "
            "a **complaint_id** column is recommended so your review can be "
            "resumed later."
        )
        return

    try:
        payload = render_column_mapping_ui(payload, source_name, key_prefix="batch")
    except ValueError as error:
        st.error(str(error))
        return
    if payload is None:
        return

    # Install the reviewer-taught aliases before the pipeline runs, not after:
    # expand_business_alias is consulted per row inside process_complaints, so
    # an install that lands later in the script has no effect until the next
    # rerun. src/aliases.py holds the overlay process-globally (it is imported
    # by name into ten modules), so this call is what puts the reviewer's
    # entries on every resolution path at once.
    alias_store = reviewer_alias_store()
    install_reviewer_aliases(alias_store.as_table())

    try:
        with st.spinner("Matching complaints against the DC business registry…"):
            result_df = run_pipeline(
                payload,
                source_name,
                residential_reference_version(),
                alias_store.fingerprint(),
            )
    except ValueError as error:
        st.error(str(error))
        return

    repeated = duplicate_complaint_ids(result_df)
    if repeated:
        shown = ", ".join(repeated[:5]) + (f" (+{len(repeated) - 5} more)" if len(repeated) > 5 else "")
        st.warning(
            f"This file reuses the same complaint ID on more than one row: {shown}. "
            "Each row is still reviewed separately, but a resumed review can only "
            "match those rows back by their position in the file — so keep the row "
            "order unchanged, or give each row its own ID."
        )

    service = review_service()
    batch_id = service.intake(read_uploaded_csv(payload, source_name), source_name)
    # The match result is stored once per batch and alias state, not on every
    # rerun: it is the evidence record of what the tool proposed.
    result_version = (batch_id, alias_store.fingerprint())
    if st.session_state.get("stored_result") != result_version:
        service.match(batch_id, result_df)
        st.session_state.stored_result = result_version
    if st.session_state.get("batch_id") != batch_id:
        st.session_state.batch_id = batch_id
        st.session_state.cursor = 0
    store = service.decisions(batch_id)

    queue = queue_frame(result_df)
    metrics = queue_metrics(result_df)
    decided, total = progress(result_df, store)

    # One line rather than three st.metric blocks. The page's problem is
    # height, and these three numbers are orientation, not the work.
    st.markdown(
        '<div class="metric-strip">'
        f'<div class="metric-item"><span class="metric-value">{metrics["total"]}</span>'
        '<span class="metric-label">complaints</span></div>'
        f'<div class="metric-item"><span class="metric-value">{metrics["auto_matched"]}</span>'
        '<span class="metric-label">matched automatically</span></div>'
        f'<div class="metric-item"><span class="metric-value">{metrics["needs_review"]}</span>'
        '<span class="metric-label">need a person</span></div>'
        "</div>",
        unsafe_allow_html=True,
    )

    if total:
        st.progress(decided / total, text=f"{decided} of {total} reviewed")

    if queue.empty:
        st.success("Every complaint in this file was matched automatically. Nothing to review.")
    else:
        pending = [i for i, key in enumerate(queue["row_key"]) if store.get(key) is None]
        cursor = st.session_state.get("cursor", 0)
        if cursor >= len(queue):
            cursor = pending[0] if pending else len(queue) - 1
            st.session_state.cursor = cursor

        if not pending:
            st.success("You've made a decision on every row in this queue.")

        row = queue.iloc[cursor]
        st.markdown(
            f'<div class="bucket-blurb">{_safe(BUCKET_BLURBS[row["review_bucket"]])}</div>',
            unsafe_allow_html=True,
        )
        st.divider()
        # Row position, movement, and the raw-row dump all live inside the
        # two panes now: navigation belongs beside the decision, not above a
        # screen of evidence the reviewer has to scroll back up through.
        decision_controls(row, reference_df, store, reviewer, cursor, len(queue))

        # Bulk sweep for the cheapest bucket. Gated behind an explicit
        # checkbox because it writes many decisions at once.
        quick = queue[
            (queue["review_bucket"] == BUCKET_VERIFY)
            & (~queue["row_key"].isin(store.decisions))
        ]
        if not quick.empty:
            st.divider()
            st.markdown(f"**Shortcut:** {len(quick)} rows are already matched and only need a glance.")
            if st.checkbox(f"I've reviewed these {len(quick)} rows and they look right"):
                if st.button(f"Confirm all {len(quick)}"):
                    for _, quick_row in quick.iterrows():
                        store.record(
                            Decision(
                                row_key=quick_row["row_key"],
                                action=ACTION_ACCEPT,
                                entity_id=str(quick_row.get("entity_id") or ""),
                                name=str(quick_row.get("suggested_name") or ""),
                                address=str(quick_row.get("suggested_address") or ""),
                                note="bulk confirmed",
                                reviewer=reviewer,
                            )
                        )
                    st.rerun()

    st.divider()
    # Collapsed: export is a once-per-session action, but it was rendering at
    # full height underneath every row the reviewer worked, adding a screen of
    # scroll to each decision. One click away, and out of the way.
    with st.expander("Export the cleaned file"):
        exported = apply_decisions(result_df, store, reference_df)
        st.caption(
            "The cleaned file keeps every original column, adds what the tool "
            "suggested, and adds your decisions as `final_name`, `final_address`, "
            "`final_entity_id` and `review_status`. Residential selections also "
            "retain the party role and evidence source in dedicated final columns."
        )
        st.download_button(
            "Download cleaned CSV",
            exported.to_csv(index=False),
            file_name=f"{os.path.splitext(source_name)[0]}_cleaned.csv",
            mime="text/csv",
            type="primary",
        )
        st.dataframe(exported, hide_index=True, width="stretch")


# --------------------------------------------------------------------------
# Mode: single lookup (the original tester)
# --------------------------------------------------------------------------


def render_alternates(latest: dict):
    rows = []
    for i in range(2, NUM_ALTERNATES + 1):
        name = latest.get(f"alt_name_{i}")
        score = latest.get(f"alt_score_{i}")
        address = latest.get(f"alt_address_{i}")
        if name and pd.notna(name):
            rows.append((name, score, address))

    if not rows:
        return

    st.markdown('<div class="field-label">Other possible matches</div>', unsafe_allow_html=True)
    for name, score, address in rows:
        address_text = address if address and pd.notna(address) else "no address on file"
        st.markdown(
            f'<div class="alt-row">{_safe(name)} ({_safe(address_text)}) — '
            f'match score {_safe(score)}</div>',
            unsafe_allow_html=True,
        )


def _format_suggestion_reason(reason: str) -> str:
    """Escape a suggestion's reason text, bolding the direction-conflict clause.

    The audit didn't justify red or an icon for a direction conflict — just
    enough visual weight that a reviewer notices it. `reason` is built by
    src/suggestions.py's `_reason_text` as "; "-joined clauses, so splitting
    on that separator reliably isolates the "direction conflict: ..." clause
    without touching the rest of the sentence.
    """
    segments = reason.split("; ")
    formatted = []
    for segment in segments:
        safe = _safe(segment)
        if segment.startswith("direction conflict:"):
            formatted.append(f"<strong>{safe}</strong>")
        else:
            formatted.append(safe)
    return "; ".join(formatted)


def render_suggestions(row, show_heading: bool = True):
    """Address-aware brand-family branches (src/suggestions.py via
    src.review.branch_suggestions), for REVIEW rows only.

    Deliberately separate from render_alternates: these are address-ranked
    branches of the same brand, not name-similarity runner-ups, so they keep
    their own list rather than joining the candidate ranking.

    This is the single-lookup rendering. The review queue no longer calls it:
    there the same branches are a picker of their own beside the name matches
    (decision_controls), so the reviewer commits one by clicking it instead of
    reading it here and re-finding it in the other list.
    """
    suggestions = branch_suggestions(row)
    if not suggestions:
        return

    if show_heading:
        st.markdown(
            '<div class="field-label">Address-aware reviewer suggestions</div>',
            unsafe_allow_html=True,
        )
    for i, suggestion in enumerate(suggestions, start=1):
        address = suggestion.address or "no address on file"
        reason_html = _format_suggestion_reason(suggestion.reason)
        st.markdown(
            f'<div class="sugg-row">#{i}: {_safe(suggestion.name)} — {_safe(address)}'
            f'<br>{reason_html}</div>',
            unsafe_allow_html=True,
        )
        if suggestion.entity_id:
            st.caption(f"Registry ID: {suggestion.entity_id}")


def render_address_leads(latest: dict):
    """Show businesses on record at the entered address when name matching found none.

    This is the reverse-address (sub-tenant) fallback surfacing: a shop
    licensed under its parent's name ("Café Riggs" → "Riggs Washington DC")
    is absent by its public name but present at its address.
    """
    lead = latest.get("address_registered_businesses")
    if not lead or not pd.notna(lead):
        return
    st.markdown(
        '<div class="field-label">Registered at this address</div>', unsafe_allow_html=True
    )
    st.markdown(
        f'<div class="alt-row">{_safe(lead)} — possible parent/sub-tenant; '
        f'confirm before use</div>',
        unsafe_allow_html=True,
    )


@st.cache_resource(show_spinner=False)
def load_expired_reference_cached(path: str = EXPIRED_REFERENCE_PATH):
    """Load the expired registry once per session; None when it is not built."""
    return load_expired_reference(path)


def render_expired_lane(latest: dict, key: str = "single"):
    """Offer a reviewer-triggered search of expired licences.

    Deliberately a button rather than an automatic cascade. Pass one searches
    active licences and its result stands on its own; widening the search is a
    decision the reviewer makes and can see they made. Nothing here rewrites the
    row -- the lane reports, exactly like the residential leads below it.

    Placed between the active-lane evidence and the rental-registry evidence so
    the screen reads in the order the search widens: trading businesses, then
    businesses that have closed, then the housing sources.
    """
    if str(latest.get("confidence", "")) not in EXPIRED_MISS_CONFIDENCE:
        return
    expired_df = load_expired_reference_cached()
    if expired_df is None:
        return

    # The result is stored with the entry it was searched for and shown only
    # for that entry, so a search never leaks onto the next lookup in the panel.
    state_key = f"expired_result_{key}"
    entry = (latest.get("entered_business_name", ""), latest.get("entered_address", ""))
    st.markdown(
        '<div class="field-label">Expired licences</div>', unsafe_allow_html=True
    )
    if st.button("Search expired licences", key=f"expired-btn-{key}"):
        with st.spinner("Searching expired licences…"):
            st.session_state[state_key] = (entry, search_expired(*entry, expired_df))

    stored = st.session_state.get(state_key)
    found = stored[1] if stored is not None and stored[0] == entry else None
    if found is None:
        st.caption(
            f"{len(expired_df):,} closed or lapsed licences from the same DC export. "
            "Not searched unless you ask."
        )
        return

    if found["name"]:
        st.markdown(
            f'<div class="alt-row"><b>{_safe(found["name"])}</b> — '
            f'{_safe(found["address"] or "")} · {found["confidence"]} '
            f'(expired licence, capped)</div>',
            unsafe_allow_html=True,
        )
    for sugg in found["suggestions"]:
        st.markdown(
            f'<div class="alt-row">{_safe(sugg["name"])} — {_safe(sugg["address"] or "")}'
            f'<br><span class="muted">{_safe(sugg["reason"] or "")}</span></div>',
            unsafe_allow_html=True,
        )
    for business in found["address_businesses"]:
        st.markdown(
            f'<div class="alt-row">{_safe(business)} — expired licence recorded at '
            f'this address</div>',
            unsafe_allow_html=True,
        )
    if not found["name"] and not found["suggestions"] and not found["address_businesses"]:
        st.caption("No expired licence matched this name or address either.")
    else:
        st.caption(
            "An expired licence shows a business once traded here, not that it trades "
            "here now. Confirm before use."
        )


def _markdown_text(text: str) -> str:
    """`text` on one line with the characters Streamlit's markdown acts on
    escaped, so model-written text shows as typed."""
    return re.sub(r"([\\`*_\[\]<>#|~$:])", r"\\\1", " ".join(text.split()))


def render_ai_suggestion(row, reference_df, key: str, batch_id=None, reviewer=""):
    """Offer a reviewer-requested AI suggestion for one row.

    A button, like the expired-licence search: nothing leaves the machine
    unless the reviewer asks, the answer never selects a candidate, and nothing
    is recorded from it (ARCHITECTURE.md D9). Shown only when an OpenRouter key
    is configured and the row is not HIGH. A pick the model is unsure of reads
    as "leans toward" rather than being hidden: on the shadow run's rows with a
    known answer, every such pick was correct (docs/llm_shadow/FINDINGS.md).

    Given a `batch_id` (batch review; a single lookup has none), an answered
    suggestion carries Helpful / Wrong buttons whose verdict the service
    stores. The verdict is evidence about the AI and changes no decision.
    """
    if not llm_review.api_key_configured():
        return
    if str(row.get("confidence", "")).upper() == "HIGH":
        return

    # Stored with the entry it was asked for, so an answer never leaks onto
    # the next row or the next lookup.
    state_key = f"ai_suggestion_{key}"
    entry = (str(row.get("entered_business_name", "")), str(row.get("entered_address", "")))
    st.markdown('<div class="field-label">AI suggestion</div>', unsafe_allow_html=True)
    if st.button("Ask AI for a suggestion", key=f"ai-btn-{key}"):
        with st.spinner("Asking the AI…"):
            record = llm_review.suggest_for_row(
                row,
                reference_df,
                context=review_context(REFERENCE_PATH),
                snapshot=llm_review.snapshot_id(REFERENCE_PATH),
            )
        st.session_state[state_key] = (entry, record)

    stored = st.session_state.get(state_key)
    record = stored[1] if stored is not None and stored[0] == entry else None
    if record is None:
        st.caption(
            "Sends the entered business name and address, and the candidates "
            "shown here, to an outside AI model. Private individuals' names "
            "are withheld. Not sent unless you ask."
        )
        return

    shown = llm_review.suggestion_display(record)
    if shown["kind"] == "suggests":
        st.success(shown["headline"])
    elif shown["kind"] == "leans":
        st.warning(shown["headline"])
    elif shown["kind"] == "none":
        st.info(shown["headline"])
    else:
        st.caption(shown["headline"])
        return
    track_record = llm_review.track_record_text(
        llm_shadow_summary(),
        str(record.get("llm_model", "")),
        str(record.get("llm_prompt_version", "")),
        str(record.get("llm_lane", "")),
    )
    if track_record:
        st.caption(track_record)
    # One list, so Against reads at the weight of For.
    if shown["details"]:
        st.markdown("\n".join(f"- {_markdown_text(line)}" for line in shown["details"]))
    st.caption(
        f"A suggestion from {record.get('llm_model', 'the AI')}. It selects "
        "nothing; check it against the evidence before you decide."
    )
    if batch_id is not None:
        render_ai_feedback(batch_id, str(row["row_key"]), record, reviewer, key)


def render_ai_feedback(batch_id: str, row_key: str, record: dict, reviewer: str, key: str):
    """Helpful / Wrong buttons under an answered AI suggestion. A press stores
    the verdict through the service and replaces this reviewer's earlier one;
    the line below the buttons names the stored verdict."""
    service = review_service()
    verdicts = (("helpful", "Helpful"), ("wrong", "Wrong"))
    st.caption("Was this suggestion useful? Your answer is kept to judge the AI; it changes no decision.")
    columns = st.columns(len(verdicts))
    pressed = None
    for column, (verdict, label) in zip(columns, verdicts):
        with column:
            if st.button(label, key=f"ai-fb-{verdict}-{key}", width="stretch"):
                pressed = verdict
    try:
        if pressed is not None:
            service.record_ai_feedback(batch_id, row_key, pressed, record, reviewer)
        stored = service.ai_feedback(batch_id, row_key, reviewer)
    except (KeyError, ValueError) as error:
        st.error(f"Could not record that: {error}")
        return
    if stored is not None:
        st.caption(f"Recorded: you marked this suggestion {dict(verdicts)[stored['verdict']]}.")


def render_residential_address_leads(latest: dict):
    """Show residential-source parties at this address for a storefront miss.

    Same treatment as render_address_leads above for the common case: the
    storefront lane still owns the row's decision (it did not resolve to a
    landlord/tenant name, so it was never handed to the residential lane),
    this just surfaces what the address itself holds in the rent registry so
    the reviewer isn't blind to it. See attach_residential_evidence's
    address_leads comment for why the entered name can miss this and the
    address still finds it.

    One exception: when attach_residential_evidence found a top candidate
    whose name plausibly matched what was typed, it already bumped this row
    to MEDIUM and swapped in that candidate's name/address as the suggestion
    (residential_reclassified True). The caption below says so instead of
    the generic "confirm before use" framing, since here the tool is
    asserting a match, not just listing what's on file.
    """
    try:
        candidates = candidates_from_json(latest.get("residential_address_leads", ""))
    except (TypeError, ValueError):
        candidates = []
    if not candidates:
        return
    reclassified = str(latest.get("residential_reclassified", "")).lower() == "true"
    st.markdown(
        '<div class="field-label">Rental registry records at this address</div>',
        unsafe_allow_html=True,
    )
    if reclassified:
        st.caption(
            "The top record's name matched closely enough to promote this to "
            "MEDIUM and suggest it above. The others listed here did not."
        )
    else:
        st.caption(
            "The entered name didn't route this to the residential lane, but the "
            "address is on file there. Confirm before use."
        )
    for candidate in candidates:
        role = plain_role(candidate.party_role, capitalize=True)
        st.markdown(
            f'<div class="sugg-row">{_safe(candidate.party_name)} — {_safe(role)}'
            f'<br>{_safe(candidate.premise_address)}</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"{plain_source(candidate.source)} · record {candidate.source_record_id} · "
            f"{plain_evidence(candidate.evidence_tier)}"
        )


_CONTACT_FIELD_LABELS = [
    ("registered_agent", "Registered agent"),
    ("business_owner", "Business owner / principal"),
    ("contact_name", "Contact name"),
    ("contact_phone", "Contact phone"),
    ("contact_email", "Contact email"),
    ("billing_entity", "Billing entity"),
    ("billing_address", "Billing address"),
]


def render_contact_info(entity_id: str, contact_df):
    """Registered-agent / point-of-contact fields for a HIGH or MEDIUM match.

    Sourced from data/reference/dc_businesses_contacts.csv
    (scripts/build_contact_reference.py), not the main reference file --
    some of these fields are a real person's name (a sole proprietor's
    BUSINESSOWNERFIRSTNAME/LASTNAME or DSLBD's CONTACTNAME), the same
    category of exposure the residential lane already flags for property
    owners. Shown only for entity ids the reviewer already has a confident
    match on, and only the fields that source actually had.
    """
    if not entity_id or not pd.notna(entity_id):
        return
    match = contact_df[contact_df["entity_id"] == entity_id]
    if match.empty:
        return
    record = match.iloc[0]
    present = [(label, record[key]) for key, label in _CONTACT_FIELD_LABELS if record.get(key)]
    if not present:
        return
    st.markdown(
        '<div class="field-label">Registered agent / point of contact</div>',
        unsafe_allow_html=True,
    )
    for label, value in present:
        st.markdown(
            f'<div class="sugg-row">{_safe(label)}: {_safe(value)}</div>',
            unsafe_allow_html=True,
        )
    st.caption(f"{plain_source(record['source'])} · record for entity {entity_id}")


def residential_empty_reason(row) -> str:
    """Explain an empty residential result instead of blaming the source.

    Three different causes produce no parties, and the reviewer used to be
    told the same thing for all three: that nothing matched and the property
    is a manual research item. For an address typed without its quadrant that
    is false twice over -- the source does hold the building, and the reason
    it was not returned is a decision this tool made, not a gap in the data.
    Naming the quadrant-bearing forms turns a dead end into one more word to
    type. MEASURED 2026-09-13: 24,857 quadrant-less address forms reach a
    quadrant-bearing key this way, against the 33 that
    ``src/residential.py::_drop_unsafe_quadrantless_keys`` withheld.

    The forms are offered as an address to re-type, never as a lead. Two
    quadrants of one street number are two different buildings, which is the
    whole reason the lookup declined to pick one.
    """
    raw = row.get("residential_quadrant_alternatives", "")
    alternatives = [form for form in str(raw or "").split("; ") if form]
    if not alternatives:
        return (
            "No party in the local residential source matched this property. "
            "This remains a manual research item."
        )
    if len(alternatives) == 1:
        return (
            f"No quadrant was given. The residential source holds this address "
            f"only as **{alternatives[0]}**. Add the quadrant and search again "
            f"— without one, a street number can name two different buildings, "
            f"so this tool returns nothing rather than guess."
        )
    listed = ", ".join(f"**{form}**" for form in alternatives[:-1])
    return (
        f"No quadrant was given. The residential source holds this address as "
        f"{listed} and **{alternatives[-1]}** — different buildings. Add the "
        f"quadrant and search again; this tool returns nothing rather than "
        f"guess between them."
    )


def render_residential_records(latest: dict):
    """Render property-scoped parties and their distinct legal roles."""
    if str(latest.get("residential_routed", "")).lower() != "true":
        return
    try:
        candidates = candidates_from_json(latest.get("residential_candidates", ""))
    except (TypeError, ValueError):
        candidates = []
    st.markdown(
        '<div class="field-label">Residential property records</div>',
        unsafe_allow_html=True,
    )
    if not candidates:
        st.caption(residential_empty_reason(latest))
        return
    for candidate in candidates:
        role = plain_role(candidate.party_role, capitalize=True)
        score = (
            f" · entered-name score {candidate.name_score:.0f}"
            if candidate.name_score is not None
            else ""
        )
        st.markdown(
            f'<div class="sugg-row">{_safe(candidate.party_name)} — {_safe(role)}'
            f'<br>{_safe(candidate.premise_address)}</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"{plain_source(candidate.source)} · record {candidate.source_record_id} · "
            f"{plain_evidence(candidate.evidence_tier)}{score}"
        )


def single_lookup(reference_df):
    st.caption(
        "Type one messy business name/address as a consumer might have entered it, "
        "and see the tool's suggested standardization plus confidence flag."
    )

    if "history" not in st.session_state:
        st.session_state.history = []

    with st.form("single_entry_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Entered business name", placeholder="e.g. the CVS on 14th")
        with col2:
            address = st.text_input("Entered address", placeholder="e.g. 1403 14th St NW")
        submitted = st.form_submit_button("Resolve", type="primary")

    if submitted:
        if not name.strip() and not address.strip():
            st.warning("Enter a business name and/or address first.")
        else:
            complaint_df = pd.DataFrame(
                [{"entered_business_name": name, "entered_address": address}]
            )
            result = attach_residential_evidence(
                process_complaints(complaint_df, reference_df)
            ).iloc[0]
            st.session_state.history.insert(0, result.to_dict())

    if not st.session_state.history:
        st.info("Submit an entry above to see a result here.")
        return

    latest = st.session_state.history[0]

    st.subheader("Result")
    render_confidence_badge(latest["confidence"])

    field_cols = st.columns(2)
    with field_cols[0]:
        render_field("Suggested name", latest["suggested_name"])
        render_field("Matched entity ID", latest["entity_id"])
    with field_cols[1]:
        render_field("Suggested address", latest["suggested_address"])

    # The entity the pipeline picked and then withheld. Without this the
    # reviewer sees "REVIEW" with no candidate, when in fact the tool had an
    # answer and a stated objection to it.
    withheld = latest.get("suggested_entity_id")
    if withheld and pd.notna(withheld):
        render_field("Held-back match", f"{withheld} — see the reason below")

    note = latest.get("resolution_notes")
    if note and pd.notna(note) and note:
        st.info(explain_row(latest))

    if latest["confidence"] in ("HIGH", "MEDIUM"):
        render_contact_info(latest["entity_id"], load_contact_reference())

    # Address-derived evidence first, name-similarity runner-ups last. Measured
    # on the 78 held-back Tier B rows that carry a truth id
    # (scripts/diagnose_suggestion_sources.py): the address-aware source picks
    # the right branch top-1 on 22 of them against name-fuzzy's 7, and on the 29
    # rows where both fire it is right 22 times to name-fuzzy's 0. Reading order
    # is a claim about which source to trust; it now matches the measurement.
    if str(latest.get("residential_routed", "")).lower() == "true":
        render_residential_records(latest)
    else:
        render_suggestions(latest)
        render_address_leads(latest)
        render_alternates(latest)
        render_expired_lane(latest)
        render_residential_address_leads(latest)
    render_ai_suggestion(latest, reference_df, key="single")

    if latest["entity_id"]:
        matched_row = reference_df[reference_df["entity_id"] == latest["entity_id"]]
        if not matched_row.empty:
            with st.expander("Matched registry entry"):
                st.dataframe(matched_row, hide_index=True)

    st.divider()
    st.subheader(f"Session history ({len(st.session_state.history)})")
    history_df = pd.DataFrame(st.session_state.history)
    st.dataframe(history_df, hide_index=True, width="stretch")

    col_a, col_b = st.columns(2)
    with col_a:
        st.download_button(
            "Download session as CSV",
            history_df.to_csv(index=False),
            file_name="session_results.csv",
            mime="text/csv",
        )
    with col_b:
        if st.button("Clear history"):
            st.session_state.history = []
            st.rerun()


# --------------------------------------------------------------------------
# Mode: clean a large file (unattended)
# --------------------------------------------------------------------------


def bulk_progress_text(done: int, total: int, elapsed: float) -> str:
    """The progress-bar caption for one finished chunk of bulk_clean.

    Kept as a pure function so the ETA arithmetic and the plain-English
    wording can be unit-tested directly -- the fixture used by the AppTest
    smoke test is too small to ever take the "rows remaining" branch.
    """
    remaining_rows = total - done
    if remaining_rows <= 0 or done <= 0:
        return f"{done} of {total} rows done"
    seconds_left = (elapsed / done) * remaining_rows
    minutes_left = round(seconds_left / 60)
    if minutes_left < 1:
        eta = "less than a minute left"
    else:
        eta = f"about {minutes_left} minute{'s' if minutes_left != 1 else ''} left"
    return f"{done} of {total} rows done — {eta}"


def split_auto_review(result_df: pd.DataFrame):
    """Split a processed batch into the auto-cleaned rows and the review queue.

    Only BUCKET_AUTO needed no human judgment call. Everything else -- verify,
    review, and even discard rows -- goes to the queue, same as "Review a
    batch"'s queue_frame(): "cleaned" means "nobody needs to look at this."
    """
    is_auto = result_df["review_bucket"] == BUCKET_AUTO
    return result_df[is_auto], result_df[~is_auto]


def bulk_clean(reference_df):
    st.subheader("Clean a large file")
    st.caption(
        "Upload a full export and this runs the same matching used in "
        "\"Review a batch\", start to finish, without stopping for input. "
        "Budget roughly one minute for every 2,000 rows -- a 30,000-row file "
        "takes about half an hour. When it finishes you get two files: one "
        "that's ready to use, and one holding just the rows a person still "
        "needs to look at."
    )

    uploaded = st.file_uploader("Complaints file (CSV)", type=["csv"], key="bulk_upload")
    if uploaded is None:
        st.info(
            "Upload a complaints CSV to begin. It needs an "
            "**entered_business_name** column and an **entered_address** column; "
            "a **complaint_id** column is recommended so rows can be traced back "
            "to the original file."
        )
        return

    payload = uploaded.getvalue()
    try:
        payload = render_column_mapping_ui(payload, uploaded.name, key_prefix="bulk")
    except ValueError as error:
        st.error(str(error))
        return
    if payload is None:
        return

    cache_key = (uploaded.name, hash(payload))

    # Guard against re-grinding the whole file: st.download_button below
    # triggers a rerun on click, and this run can take half an hour on a big
    # export. Once a given upload has been processed, hold the result in
    # session_state rather than recomputing it just because a button was hit.
    if st.session_state.get("bulk_clean_key") != cache_key:
        try:
            complaints_df = read_uploaded_csv(payload, uploaded.name)
        except ValueError as error:
            st.error(str(error))
            return
        missing = missing_required_columns(complaints_df.columns)
        if missing:
            st.error(
                f"{uploaded.name} is missing required column(s): {', '.join(sorted(missing))}. "
                "The file needs an 'entered_business_name' and an 'entered_address' column."
            )
            return

        total = len(complaints_df)
        if total == 0:
            st.warning(f"{uploaded.name} has no rows to process.")
            return

        chunk_size = 1000
        processed = []
        start_time = time.time()
        with st.status(f"Processing {total} rows…", expanded=True) as status:
            progress_bar = st.progress(0.0)
            for start in range(0, total, chunk_size):
                chunk = complaints_df.iloc[start : start + chunk_size]
                processed.append(process_complaints(chunk, reference_df))
                done = min(start + chunk_size, total)
                elapsed = time.time() - start_time
                progress_bar.progress(done / total, text=bulk_progress_text(done, total, elapsed))
            status.update(label=f"Processed all {total} rows.", state="complete")

        result = pd.concat(processed, ignore_index=True)
        result = attach_residential_evidence(result)
        result = add_review_columns(result, review_context(REFERENCE_PATH))

        st.session_state["bulk_clean_key"] = cache_key
        st.session_state["bulk_clean_name"] = uploaded.name
        st.session_state["bulk_clean_result"] = result

    result = st.session_state["bulk_clean_result"]
    stem = os.path.splitext(st.session_state["bulk_clean_name"])[0]
    cleaned, queue = split_auto_review(result)

    total = len(result)
    pct_auto = (len(cleaned) / total * 100) if total else 0
    st.success(
        f"Done. {total} rows in: {len(cleaned)} matched automatically "
        f"({pct_auto:.0f}%), {len(queue)} need a person to look at them."
    )

    col_a, col_b = st.columns(2)
    with col_a:
        st.download_button(
            "Download cleaned CSV",
            cleaned.to_csv(index=False),
            file_name=f"{stem}_cleaned.csv",
            mime="text/csv",
            type="primary",
        )
    with col_b:
        st.download_button(
            "Download review queue CSV",
            queue.to_csv(index=False),
            file_name=f"{stem}_review_queue.csv",
            mime="text/csv",
        )

    st.caption(
        "You can load the review queue file back into \"Review a batch\" to work "
        "through it row by row."
    )


def main():
    st.set_page_config(page_title="OAG Entity Cleaner", page_icon=None, layout="wide")
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    st.title("Consumer Complaint Entity Cleaner")

    reference_df = load_reference()

    mode = st.sidebar.radio(
        "What do you want to do?",
        ["Review a batch", "Look up one business", "Clean a large file"],
    )
    reviewer = st.sidebar.text_input("Your name", value="", placeholder="for the record")

    st.sidebar.divider()
    if residential_reference_version() == "missing":
        st.sidebar.warning(
            "Residential property source not built. Housing complaints can be "
            "routed, but property-party leads will be empty."
        )
    else:
        st.sidebar.caption("Residential property source loaded (reviewer leads only).")

    render_taught_nicknames_sidebar()

    if mode == "Review a batch":
        review_batch(reference_df, reviewer)
    elif mode == "Look up one business":
        single_lookup(reference_df)
    else:
        bulk_clean(reference_df)


if __name__ == "__main__":
    main()
