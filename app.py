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
  * Batch summary — what the tool did, and how much of the queue is workable.

Uses the same process_complaints() as the CLI and the eval script, so what a
reviewer sees always matches a real batch run. The queue logic lives in
src/review.py where it can be unit-tested; this file is presentation only.

Lives at the project root (not src/) so Streamlit's automatic sys.path entry
for the script's own directory resolves `from src...` imports correctly.
"""

import glob
import os
from html import escape

import pandas as pd
import streamlit as st
from rapidfuzz import fuzz, process

from src.clean_names import normalize_name
from src.pipeline import (
    NUM_ALTERNATES,
    enhance_with_api,
    enhance_with_embeddings,
    process_complaints,
    process_complaints_clustered,
)
from src.residential import (
    ResidentialIndex,
    candidates_from_json,
    candidates_to_json,
    is_residential_complaint,
)
from src.review import (
    ACTION_ACCEPT,
    ACTION_CORRECT,
    ACTION_DISCARD,
    ACTION_LABELS,
    ACTION_UNRESOLVED,
    BUCKET_BLURBS,
    BUCKET_DISCARD,
    BUCKET_LABELS,
    BUCKET_VERIFY,
    QUEUE_ORDER,
    Decision,
    DecisionStore,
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

REFERENCE_PATH = "data/reference/dc_businesses.csv"
RESIDENTIAL_REFERENCE_PATH = "data/reference/dc_residential_relationships.csv.gz"
DECISIONS_DIR = "output/review_decisions"
SAMPLE_GLOB = "data/synthetic/*.csv"

CONFIDENCE_STYLE = {
    "HIGH": ("#1e6b3c", "Strong match — safe to accept in bulk."),
    "MEDIUM": ("#8a6300", "Probable match — quick human glance recommended."),
    "REVIEW": ("#a15c00", "Ambiguous — human should decide before use."),
    "NO_MATCH": ("#9c2626", "No confident candidate found."),
}

CUSTOM_CSS = """
<style>
html, body, [class*="css"] {
    font-family: -apple-system, "Helvetica Neue", Arial, sans-serif;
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
    font-size: 0.92rem;
    opacity: 0.75;
    margin-top: 0.4rem;
    margin-bottom: 1.1rem;
}

.field-label {
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    opacity: 0.6;
    margin-bottom: 0.1rem;
}

.field-value {
    font-size: 1rem;
    font-weight: 500;
    margin-bottom: 0.9rem;
}

/* .alt-row and .sugg-row were identical (0.9rem / 0.8), so the two lists read
   as equal weight. They are not: see the note in single_lookup. Weight is
   carried by size and opacity only, plus a neutral rule -- no fixed colours, so
   both Streamlit themes are unaffected. */
.alt-row {
    font-size: 0.85rem;
    opacity: 0.6;
    margin-bottom: 0.2rem;
}

.sugg-row {
    font-size: 0.95rem;
    opacity: 1;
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
    opacity: 0.8;
}

.bucket-heading {
    font-size: 0.78rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    opacity: 0.65;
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
    opacity: 0.7;
}

.rail-label {
    font-size: 0.68rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    opacity: 0.55;
    margin-bottom: 0.3rem;
}

.rail-name {
    font-size: 1.02rem;
    font-weight: 650;
    line-height: 1.3;
    word-break: break-word;
}

.rail-address {
    font-size: 0.85rem;
    opacity: 0.72;
    margin-top: 0.15rem;
    line-height: 1.35;
    word-break: break-word;
}

.rail-position {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    opacity: 0.5;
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
    font-size: 0.8rem;
    opacity: 0.62;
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


@st.cache_resource
def review_context(reference_path: str) -> ReviewContext:
    """Registry indexes used to judge candidates. Built once per process:
    the token-frequency pass walks all 18,048 registry rows."""
    return ReviewContext.build(load_reference())


@st.cache_resource
def registry_choices(reference_path: str):
    """Normalized name index for the reviewer's manual registry search.

    Built once and held: fuzzy_match() rebuilds this dict on every call,
    which is fine for a batch run but not for a search box a reviewer types
    into.
    """
    reference_df = load_reference()
    return {
        row.entity_id: normalize_name(row.registered_name)
        for row in reference_df.itertuples(index=False)
    }


def residential_reference_version(path: str = RESIDENTIAL_REFERENCE_PATH) -> str:
    """Cheap cache key that changes whenever the generated source is rebuilt."""
    try:
        stat = os.stat(path)
    except OSError:
        return "missing"
    return f"{stat.st_size}:{stat.st_mtime_ns}"


@st.cache_resource
def residential_index(reference_path: str, reference_version: str):
    """Build the separate property/party indexes once per source snapshot."""
    if reference_version == "missing":
        return None
    return ResidentialIndex.from_csv(reference_path)


def attach_residential_evidence(result_df: pd.DataFrame) -> pd.DataFrame:
    """Attach reviewer-only property leads without changing machine decisions."""
    out = result_df.copy()
    index = residential_index(
        RESIDENTIAL_REFERENCE_PATH,
        residential_reference_version(RESIDENTIAL_REFERENCE_PATH),
    )
    routed = []
    candidate_counts = []
    candidate_payloads = []
    for _, row in out.iterrows():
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
    out["residential_routed"] = routed
    out["residential_candidate_count"] = candidate_counts
    out["residential_candidates"] = candidate_payloads
    return out


@st.cache_data(show_spinner=False)
def run_pipeline(
    payload: bytes,
    source_name: str,
    use_embeddings: bool,
    use_api: bool,
    residential_version: str = "",
):
    """Run the pipeline over an uploaded/selected CSV.

    Cached on the file's bytes plus the toggles, so re-running the same file
    with the same options never re-spends Foursquare quota.
    """
    from io import BytesIO

    complaints_df = pd.read_csv(BytesIO(payload))
    missing = {"entered_business_name", "entered_address"} - set(complaints_df.columns)
    if missing:
        raise ValueError(
            f"{source_name} is missing required column(s): {', '.join(sorted(missing))}. "
            "The file needs an 'entered_business_name' and an 'entered_address' column."
        )

    reference_df = load_reference()
    result = process_complaints(complaints_df, reference_df)
    if use_embeddings:
        result = enhance_with_embeddings(result, reference_df)
    if use_api:
        result = enhance_with_api(result, reference_df, os.environ.get("FOURSQUARE_API_KEY"))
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
                    role = candidate.party_role.replace("_", " ").title()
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
                        f"{candidate.source}; record {candidate.source_record_id}; "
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
                st.warning(
                    "This was routed as residential, but no party in the local "
                    "residential source matched the complaint property."
                )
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
                f'<div class="rail-address">{_safe(selected_role.replace("_", " ").title())}</div>'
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


def advance():
    st.session_state.cursor = st.session_state.get("cursor", 0) + 1


def review_batch(reference_df, reviewer, use_embeddings, use_api):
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
        with st.spinner("Matching complaints against the DC business registry…"):
            result_df = run_pipeline(
                payload,
                source_name,
                use_embeddings,
                use_api,
                residential_reference_version(),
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

    store_path = os.path.join(DECISIONS_DIR, f"{os.path.splitext(source_name)[0]}.json")
    if st.session_state.get("store_path") != store_path:
        st.session_state.store = DecisionStore(store_path)
        st.session_state.store_path = store_path
        st.session_state.cursor = 0
    store = st.session_state.store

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
        st.caption(BUCKET_BLURBS[row["review_bucket"]])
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
        st.caption(
            "No party in the local residential source matched this property. "
            "This remains a manual research item."
        )
        return
    for candidate in candidates:
        role = candidate.party_role.replace("_", " ").title()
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
            f"{candidate.source} · record {candidate.source_record_id} · "
            f"{candidate.evidence_tier}{score}"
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
# Mode: batch summary
# --------------------------------------------------------------------------


def batch_summary(use_embeddings, use_api):
    payload, source_name = pick_source()
    if payload is None:
        st.info("Pick or upload a complaints file in the sidebar to see a summary.")
        return
    try:
        with st.spinner("Matching complaints against the DC business registry…"):
            result_df = run_pipeline(
                payload,
                source_name,
                use_embeddings,
                use_api,
                residential_reference_version(),
            )
    except ValueError as error:
        st.error(str(error))
        return

    metrics = queue_metrics(result_df)
    cols = st.columns(4)
    cols[0].metric("Complaints", metrics["total"])
    cols[1].metric("Matched automatically", metrics["auto_matched"])
    cols[2].metric("Need a person", metrics["needs_review"])
    cols[3].metric(
        "Have something to go on",
        f"{metrics['lead_coverage'] * 100:.0f}%",
        help=(
            "Share of the rows needing a person that arrive with a concrete "
            "candidate attached — a held-back match, a close name, or a "
            "business registered at the same address. The rest have to be "
            "searched by hand."
        ),
    )

    st.subheader("What the review queue looks like")
    breakdown = pd.DataFrame(
        [
            {
                "Kind of decision": BUCKET_LABELS[bucket],
                "Rows": metrics["buckets"][bucket],
                "What it means": BUCKET_BLURBS[bucket],
            }
            for bucket in QUEUE_ORDER
            if metrics["buckets"][bucket]
        ]
    )
    if breakdown.empty:
        st.success("Nothing in the queue — every row matched automatically.")
    else:
        st.dataframe(breakdown, hide_index=True, width="stretch")

    if metrics["lead_coverage"] < 0.5 and metrics["needs_review"]:
        st.warning(
            "Fewer than half the rows needing review come with a candidate "
            "attached. Most of this queue is manual searching."
        )

    st.subheader("Confidence as the tool reported it")
    st.dataframe(
        pd.DataFrame(
            sorted(metrics["confidence"].items(), key=lambda kv: -kv[1]),
            columns=["Confidence", "Rows"],
        ),
        hide_index=True,
        width="stretch",
    )


# --------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def cached_process_complaints_clustered(
    payload: bytes,
    source_name: str,
    _reference_df: pd.DataFrame,
) -> pd.DataFrame:
    """Cluster + resolve a complaints CSV against the registry, cached on the
    file's raw bytes and name (same pattern as run_pipeline above).

    Re-picking the same dataset — including every rerun Streamlit triggers
    for an unrelated widget, such as the Entity Inspector selectbox below —
    must not re-spend the ~7 minutes the 1,605-row eval set takes to cluster.
    Keying on bytes instead of the DataFrame avoids Streamlit having to hash
    a full DataFrame on every script rerun.

    `_reference_df` is prefixed with an underscore so Streamlit excludes it
    from the cache key (documented cache_data behavior): the ~18,048-row
    registry never changes mid-session, so it's wasteful to re-hash it on
    every call.

    Deliberately takes no progress_callback. st.cache_data records any
    Streamlit element calls made while the wrapped function runs and replays
    them on a later cache hit; a callback that writes into a progress bar
    created by the *caller* breaks that replay (CacheReplayClosureError) the
    moment there's a hit. So progress reporting lives entirely in the caller,
    via st.spinner around the call — same idiom run_pipeline's callers use
    above — which naturally shows only while a cache miss is genuinely
    computing and is a no-op on a hit.
    """
    from io import BytesIO

    df = pd.read_csv(BytesIO(payload))
    if "entered_name" in df.columns and "entered_business_name" not in df.columns:
        df["entered_business_name"] = df["entered_name"]
    if "entered_address" not in df.columns:
        df["entered_address"] = ""
    return process_complaints_clustered(df, _reference_df)


def entity_aggregation_dashboard(reference_df: pd.DataFrame):
    st.header("Entity Aggregation & Deduplication Dashboard")
    st.markdown(
        "Demonstrates retrospective complaint consolidation: grouping raw, messy "
        "complaint entries into unified business entity clusters to reveal true complaint volume."
    )
    st.caption(
        "This view always uses the tool's default matching (name + address "
        "clustering). The sidebar's \"Also search by meaning\" and \"Also check "
        "an outside business directory\" toggles apply to Review a batch and "
        "Batch summary, not here — keeping this demo view fast and repeatable."
    )

    data_source = st.selectbox(
        "Select dataset to analyze:",
        ["Sample Complaints (Synthetic 40 rows)", "Cluster Evaluation Set (1,605 rows)", "Upload a custom CSV file"],
        help=(
            "Sample Complaints runs in a few seconds. Cluster Evaluation Set "
            "(1,605 rows) takes several minutes to cluster and resolve the "
            "first time it's selected in a session; after that it's cached "
            "and instant."
        ),
    )

    if data_source == "Cluster Evaluation Set (1,605 rows)":
        st.warning(
            "1,605 rows: first run takes several minutes to cluster and "
            "resolve against the registry. Not recommended to select live "
            "mid-demo unless the cache has already been warmed — subsequent "
            "views of this same dataset will be instant.",
            icon="⏳",
        )

    if data_source == "Sample Complaints (Synthetic 40 rows)":
        with open("data/synthetic/sample_complaints.csv", "rb") as f:
            payload = f.read()
        source_name = "sample_complaints.csv"
    elif data_source == "Cluster Evaluation Set (1,605 rows)":
        with open("data/eval/cluster_labels_v1.csv", "rb") as f:
            payload = f.read()
        source_name = "cluster_labels_v1.csv"
    else:
        uploaded_file = st.file_uploader("Upload CSV", type=["csv"])
        if uploaded_file is not None:
            payload = uploaded_file.getvalue()
            source_name = uploaded_file.name
        else:
            st.info("Please upload a CSV file with `entered_business_name` and `entered_address` columns.")
            return

    # Cheap validation pass — a plain CSV parse, not the slow clustering work,
    # so it's fine to run on every rerun regardless of cache state.
    from io import BytesIO as _BytesIO

    preview_df = pd.read_csv(_BytesIO(payload))
    if "entered_name" in preview_df.columns and "entered_business_name" not in preview_df.columns:
        preview_df["entered_business_name"] = preview_df["entered_name"]
    if "entered_business_name" not in preview_df.columns:
        st.error("Input CSV must contain an `entered_business_name` column.")
        return

    with st.spinner("Clustering complaints and matching against the DC business registry…"):
        result_df = cached_process_complaints_clustered(payload, source_name, reference_df)

    st.subheader("Top Complained Business Entities")

    # Group by brand_cluster
    brand_groups = []
    for brand_id, group in result_df.groupby("brand_cluster"):
        raw_names = sorted(set(group["entered_business_name"].astype(str)))
        top_suggested = group["suggested_name"].dropna().iloc[0] if not group["suggested_name"].dropna().empty else brand_id
        entity_id = group["entity_id"].dropna().iloc[0] if not group["entity_id"].dropna().empty else "[Derived / Unregistered]"
        top_conf = group["confidence"].value_counts().index[0] if not group["confidence"].empty else "REVIEW"
        num_locs = group["sub_cluster"].nunique()

        brand_groups.append({
            "brand_cluster": brand_id,
            "display_name": top_suggested,
            "complaint_count": len(group),
            "num_locations": num_locs,
            "entity_id": entity_id,
            "confidence": top_conf,
            "typed_variants": ", ".join(raw_names[:5]) + (f" (+{len(raw_names)-5} more)" if len(raw_names) > 5 else ""),
            "raw_names_list": raw_names,
        })

    summary_df = pd.DataFrame(brand_groups).sort_values("complaint_count", ascending=False)
    summary_df["Rank"] = range(1, len(summary_df) + 1)

    # Compute headline metrics from the same per-cluster data driving the
    # table below, so the numbers on the cards and in the table can never
    # disagree.
    total_complaints = len(result_df)
    unique_brands = result_df["brand_cluster"].nunique()
    # A variant is "unified" only when two rows typed DIFFERENTLY landed in
    # the same cluster — i.e. (distinct raw names in a cluster) - 1, summed
    # over clusters. A 15-store chain with 15 distinct real complaints
    # contributes 0 here, not 14: nothing about those was collapsed.
    variants_unified = int(summary_df["raw_names_list"].apply(lambda names: max(0, len(names) - 1)).sum())
    registry_matched = int((summary_df["entity_id"] != "[Derived / Unregistered]").sum())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Complaints", total_complaints)
    c2.metric(
        "Unique Business Entities",
        unique_brands,
        help="Distinct businesses after clustering — each brand cluster counts once, however many complaints or locations it covers.",
    )
    c3.metric(
        "Name Variants Unified",
        variants_unified,
        help=(
            "Count of distinct raw typed names beyond the first, per business "
            "cluster, summed across clusters — i.e. how many differently-typed "
            "spellings of a business were recognized as the same entity. A "
            "chain with many separate real complaints does not inflate this "
            "number; only different spellings/typings do."
        ),
    )
    c4.metric(
        "Registry-Matched Entities",
        f"{registry_matched} / {unique_brands}",
        help="Business clusters where at least one row was matched to a registered entity in the DC business registry, out of all clusters found.",
    )

    st.divider()
    st.subheader("Entity Breakdown")
    st.caption("Expand a business to see the differently-typed complaints unified into it, grouped by specific registered location.")

    # Render an expander for each of the top brands
    for row in summary_df.head(100).itertuples():
        label = f"#{row.Rank} \u2014 {row.display_name} ({row.complaint_count} complaints across {row.num_locations} locations)"
        with st.expander(label):
            st.markdown(f"**Primary Registry ID:** `{row.entity_id}` | **Confidence:** `{row.confidence}`")
            
            cluster_rows = result_df[result_df["brand_cluster"] == row.brand_cluster]
            
            # Group by sub-cluster to show individual locations
            for sub_id, sub_group in cluster_rows.groupby("sub_cluster"):
                sub_name = sub_group["suggested_name"].dropna().iloc[0] if not sub_group["suggested_name"].dropna().empty else row.display_name
                sub_addr = sub_group["suggested_address"].dropna().iloc[0] if not sub_group["suggested_address"].dropna().empty else "(No standardized address)"
                sub_eid = sub_group["entity_id"].dropna().iloc[0] if not sub_group["entity_id"].dropna().empty else "[Derived]"
                
                st.markdown(f"📍 **{sub_name}** &mdash; {sub_addr} `({sub_eid})` &mdash; {len(sub_group)} entries")
                
                detail_view = sub_group[["entered_business_name", "entered_address", "confidence"]].copy()
                detail_view.columns = ["Typed Name", "Typed Address", "Confidence"]
                st.dataframe(detail_view, hide_index=True, width="stretch")


# --------------------------------------------------------------------------


def main():
    st.set_page_config(page_title="OAG Entity Cleaner", page_icon=None, layout="wide")
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    st.title("Consumer Complaint Entity Cleaner")

    reference_df = load_reference()

    mode = st.sidebar.radio(
        "What do you want to do?",
        ["Entity Aggregation (Demo)", "Review a batch", "Look up one business", "Batch summary"],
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

    st.sidebar.divider()
    st.sidebar.markdown("**Extra searching** (off by default)")
    use_embeddings = st.sidebar.checkbox(
        "Also search by meaning",
        help=(
            "Finds registered businesses whose names mean something similar "
            "rather than being spelled similarly. Free and runs on this "
            "machine; the first run downloads a model and takes a minute. "
            "Today this mostly adds suggestions for the reviewer rather than "
            "resolving rows outright."
        ),
    )
    has_key = bool(os.environ.get("FOURSQUARE_API_KEY"))
    use_api = st.sidebar.checkbox(
        "Also check an outside business directory",
        disabled=not has_key,
        help=(
            "Looks unmatched businesses up in Foursquare, then confirms the "
            "result against the DC registry before using it. Limited to 200 "
            "lookups a day."
        ),
    )
    if not has_key:
        st.sidebar.caption(
            "Outside directory unavailable: no API key found. Add "
            "`FOURSQUARE_API_KEY=…` to the project's `.env` file and start the "
            "app with `set -a && source .env && set +a` to enable it."
        )

    if mode == "Entity Aggregation (Demo)":
        entity_aggregation_dashboard(reference_df)
    elif mode == "Review a batch":
        review_batch(reference_df, reviewer, use_embeddings, use_api)
    elif mode == "Look up one business":
        single_lookup(reference_df)
    else:
        batch_summary(use_embeddings, use_api)


if __name__ == "__main__":
    main()
