"""Mode: review a batch -- upload complaints, work the queue, export a cleaned file."""

import glob
import os

import pandas as pd
import streamlit as st

from src.aliases import install_reviewer_aliases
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
from ui.components import UPLOAD_TYPES, _safe, render_column_mapping_ui
from ui.data import (
    SAMPLE_GLOB,
    brand_merge_decisions_version,
    held_brand_merges,
    residential_reference_version,
    review_service,
    reviewer_alias_store,
    run_pipeline,
)
from ui.decision_controls import decision_controls


def pick_source():
    """Let the reviewer upload a complaints file or pick a bundled one."""
    uploaded = st.sidebar.file_uploader("Complaints file (CSV, Excel or JSON)", type=UPLOAD_TYPES)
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


HELD_RULE_LABELS = {
    "low_margin": "Name score cleared the match floor by 4 points or less",
    "containment_not_prefix": "One name sits inside the other, not at its start",
    "location_qualifier_only": "Names differ only by a place word, at two single addresses",
    "reviewer_rejected": "A reviewer rejected this merge",
}


def _joined(values: list[str]) -> str:
    return " / ".join(values)


def render_held_merges(payload, source_name):
    """Read-only list of Stage 0a merges the veto holds for this file.

    Nothing here writes a decision: approvals are recorded offline through
    scripts/build_brand_merge_review_queue.py and build_approved_brand_merges.py.
    """
    held = held_brand_merges(payload, source_name, brand_merge_decisions_version())
    with st.expander("Proposed merges held for review"):
        st.caption(
            "Stage 0a keeps these brand pairs apart instead of merging them. "
            "Matching on this page does not use brand clusters, so no match shown "
            "here depends on these holds. This list is read-only."
        )
        if not held:
            st.write("No brand merges were held for this file.")
            return
        st.dataframe(
            pd.DataFrame([
                {
                    "Held by": HELD_RULE_LABELS.get(item["rule"], item["rule"]),
                    "Margin": item["margin"],
                    "Name A": _joined(item["names_a"]),
                    "Address A": _joined(item["addresses_a"]),
                    "Name B": _joined(item["names_b"]),
                    "Address B": _joined(item["addresses_b"]),
                }
                for item in held
            ]),
            hide_index=True,
            width="stretch",
        )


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

    render_held_merges(payload, source_name)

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
