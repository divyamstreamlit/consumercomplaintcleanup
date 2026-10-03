"""Mode: look up one business -- the original single-entry tester."""

import pandas as pd
import streamlit as st

from src.pipeline import process_complaints
from src.review import explain_row
from ui.components import (
    render_address_leads,
    render_ai_suggestion,
    render_alternates,
    render_confidence_badge,
    render_contact_info,
    render_expired_lane,
    render_field,
    render_residential_address_leads,
    render_residential_records,
    render_suggestions,
)
from ui.data import attach_residential_evidence, load_contact_reference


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
