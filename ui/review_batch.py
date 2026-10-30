"""Mode: review a batch -- upload complaints, work the queue, export a cleaned file."""

import glob
import os

import streamlit as st

from src.aliases import install_reviewer_aliases
from src.config import demo_mode
from src.review import (
    ACTION_ACCEPT,
    BUCKET_BLURBS,
    BUCKET_VERIFY,
    Decision,
    apply_decisions,
    duplicate_complaint_ids,
    progress,
    queue_frame,
    queue_metrics,
)
from src.uploads import read_uploaded_csv
from ui.components import UPLOAD_TYPES, _safe, render_column_mapping_ui, require_reviewer
from ui.data import (
    SAMPLE_GLOB,
    brand_merge_decisions_version,
    brand_groups,
    held_brand_merges,
    residential_reference_version,
    review_service,
    reviewer_alias_store,
    run_pipeline,
)
from ui.decision_controls import decision_controls

EXAMPLE_CHOICE_KEY = "example_file_choice"
DEMO_DIR = "data/demo"
DEMO_DEFAULT_SAMPLE = "demo_complaints.csv"
# The files demo mode offers, from DEMO_DIR rather than data/synthetic/ (whose
# CSVs are protected label sets). demo_complaints.csv is 30 business rows from
# sample_complaints.csv and 10 tenant rows from tenant_cases_v1.csv, so a
# visitor sees every tier and the housing lane's property leads. Its headers
# map automatically, so no column-mapping screen appears.
DEMO_SAMPLES = (DEMO_DEFAULT_SAMPLE,)


def pick_demo_source(slot):
    """Demo mode's picker: the curated DEMO_SAMPLES files, with no upload.
    The default is demo_complaints.csv; the choice is kept under
    EXAMPLE_CHOICE_KEY so it survives a switch of mode."""
    samples = [
        os.path.join(DEMO_DIR, name) for name in DEMO_SAMPLES
        if os.path.exists(os.path.join(DEMO_DIR, name))
    ]
    if not samples:
        return None, None
    names = [os.path.basename(path) for path in samples]
    kept = st.session_state.get(EXAMPLE_CHOICE_KEY, DEMO_DEFAULT_SAMPLE)
    if kept not in names:
        kept = DEMO_DEFAULT_SAMPLE if DEMO_DEFAULT_SAMPLE in names else names[0]
    with slot:
        st.markdown(
            '<div class="field-heading">Complaints file</div>'
            '<div class="field-hint">Synthetic example complaints</div>',
            unsafe_allow_html=True,
        )
        choice = st.selectbox(
            "Complaints file",
            names,
            index=names.index(kept),
            label_visibility="collapsed",
            key="example_file_widget",
            on_change=_keep_example_choice,
        )
    with open(samples[names.index(choice)], "rb") as handle:
        return handle.read(), choice


def pick_source(slot=None):
    """Let the reviewer upload a complaints file or pick a bundled one. Demo
    mode offers only the bundled synthetic files (pick_demo_source).

    Drawn into `slot`, a sidebar container app.py places under the rule, or
    at the end of the sidebar when no slot is given. The label and hint are
    drawn above the uploader, whose own label is hidden, so the hint sits
    between the label and the Upload button.
    """
    slot = slot if slot is not None else st.sidebar
    if demo_mode():
        return pick_demo_source(slot)
    with slot:
        st.markdown(
            '<div class="field-heading">Complaints file</div>'
            '<div class="field-hint">CSV, Excel or JSON · up to 200MB</div>',
            unsafe_allow_html=True,
        )
        uploaded = st.file_uploader(
            "Complaints file", type=UPLOAD_TYPES, label_visibility="collapsed"
        )
    if uploaded is not None:
        return uploaded.getvalue(), uploaded.name

    samples = sorted(glob.glob(SAMPLE_GLOB))
    if not samples:
        return None, None
    slot.caption("…or try one of the example files:")
    # Streamlit drops a widget's state while it is not drawn, so switching to
    # another mode would reset this to "(none)". The choice is kept under a
    # key of its own and handed back as the index when the widget returns.
    options = ["(none)"] + [os.path.basename(path) for path in samples]
    kept = st.session_state.get(EXAMPLE_CHOICE_KEY, "(none)")
    choice = slot.selectbox(
        "Example file",
        options,
        index=options.index(kept) if kept in options else 0,
        label_visibility="collapsed",
        key="example_file_widget",
        on_change=_keep_example_choice,
    )
    if choice == "(none)":
        return None, None
    path = next(p for p in samples if os.path.basename(p) == choice)
    with open(path, "rb") as handle:
        return handle.read(), choice


def _keep_example_choice():
    st.session_state[EXAMPLE_CHOICE_KEY] = st.session_state["example_file_widget"]


HELD_RULE_LABELS = {
    "low_margin": "Name score cleared the match floor by 4 points or less",
    "containment_not_prefix": "One name sits inside the other, not at its start",
    "location_qualifier_only": "Names differ only by a place word, at two single addresses",
    "reviewer_rejected": "A reviewer rejected this merge",
}


def _joined(values: list[str]) -> str:
    return " / ".join(values)


def current_reviewer(sidebar_name: str) -> str:
    """The reviewer's name for a recorded decision: the session's
    reviewer_name when the app sets one, else the sidebar's "Your name"."""
    return str(st.session_state.get("reviewer_name") or sidebar_name or "").strip()


def render_brand_groups(result_df):
    """Compact per-brand counts from the clustered run. Reviewers still act on
    rows; this only shows how the file's complaints group by brand."""
    groups = brand_groups(result_df)
    with st.expander(f"Brand groups ({len(groups)})"):
        st.caption(
            "Complaints grouped by brand. Locations are the distinct addresses "
            "within the brand. Matching and review below are per complaint row."
        )
        st.dataframe(groups, hide_index=True, width="stretch")


def render_held_merges(payload, source_name, reviewer, alias_fingerprint=""):
    """Stage 0a merges the veto holds for this file, each with Approve / Reject.

    A decision is recorded through the service (the SQLite store) with the
    reviewer's name. Approve merges the pair on the next run, which this
    click triggers; Reject keeps the pair apart and stops proposing it.
    """
    service = review_service()
    held = held_brand_merges(
        payload,
        source_name,
        residential_reference_version(),
        alias_fingerprint,
        brand_merge_decisions_version(),
    )
    with st.expander(f"Proposed merges held for review ({len(held)})"):
        st.caption(
            "Stage 0a keeps these brand pairs apart instead of merging them. "
            "Approve joins the two brands in this file and in later files; "
            "Reject keeps them apart and stops proposing the pair. "
            "Per-row matches do not change either way."
        )
        if not held:
            st.write("No brand merges are waiting for a decision in this file.")
            return
        who = current_reviewer(reviewer)
        for i, item in enumerate(held):
            text, approve_col, reject_col = st.columns([6, 1, 1])
            with text:
                st.markdown(
                    f"**{_joined(item['names_a'])}** ({_joined(item['addresses_a'])})  \n"
                    f"**{_joined(item['names_b'])}** ({_joined(item['addresses_b'])})"
                )
                st.caption(
                    f"{HELD_RULE_LABELS.get(item['rule'], item['rule'])} "
                    f"(margin {item['margin']:.2f})"
                )
            for column, verdict, label in (
                (approve_col, "APPROVED", "Approve"),
                (reject_col, "REJECTED", "Reject"),
            ):
                key = f"held_{verdict}_{i}_{item['stem_a']}|{item['stem_b']}"
                if column.button(label, key=key):
                    service.record_brand_merge_decision(
                        item["stem_a"], item["stem_b"], verdict, reviewer=who
                    )
                    st.rerun()


def review_batch(reference_df, reviewer, source_slot=None, name_error_slot=None):
    payload, source_name = pick_source(source_slot)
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
                brand_merge_decisions_version(),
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

    # Three equal boxes. The last count is the work left for a person, so it
    # is the one drawn in red.
    st.markdown(
        '<div class="metric-strip">'
        f'<div class="metric-item"><span class="metric-value">{metrics["total"]}</span>'
        '<span class="metric-label">complaints</span></div>'
        f'<div class="metric-item"><span class="metric-value">{metrics["auto_matched"]}</span>'
        '<span class="metric-label">matched automatically</span></div>'
        f'<div class="metric-item metric-item--alert"><span class="metric-value">{metrics["needs_review"]}</span>'
        '<span class="metric-label">need a person</span></div>'
        "</div>",
        unsafe_allow_html=True,
    )

    if total:
        st.progress(decided / total, text=f"{decided} of {total} reviewed")

    # Keyed so CUSTOM_CSS can set the 8px gap between the two expanders.
    with st.container(key="queue-panels"):
        render_brand_groups(result_df)
        render_held_merges(payload, source_name, reviewer, alias_store.fingerprint())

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

        if not reviewer and name_error_slot is not None:
            name_error_slot.markdown(
                '<div class="field-error">✕ Required before you can decide</div>',
                unsafe_allow_html=True,
            )

        row = queue.iloc[cursor]
        st.markdown(
            f'<div class="bucket-blurb">{_safe(BUCKET_BLURBS[row["review_bucket"]])}</div>',
            unsafe_allow_html=True,
        )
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
            shortcut = st.container(key="shortcut")
            shortcut.markdown(f"**Shortcut:** {len(quick)} rows matched on their own. They need only a glance.")
            # Side by side, so each match can be checked by eye before the
            # checkbox below confirms them all.
            shortcut.dataframe(
                quick[["entered_business_name", "suggested_name", "entered_address", "suggested_address"]]
                .rename(columns={
                    "entered_business_name": "Complaint says",
                    "suggested_name": "Matched to",
                    "entered_address": "Complaint address",
                    "suggested_address": "Registry address",
                }),
                hide_index=True,
                width="stretch",
            )
            if shortcut.checkbox(f"I've reviewed these {len(quick)} rows and they look right"):
                named = bool(reviewer)
                confirm_all = st.button(f"Confirm all {len(quick)}", disabled=not named)
                require_reviewer(reviewer, f"Confirm all {len(quick)}")
                if confirm_all:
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
