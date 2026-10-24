"""Mode: clean a large file -- an unattended run over a big export.

Produces a cleaned file plus a queue of only the rows a person still has to
decide.
"""

import os
import time

import pandas as pd
import streamlit as st

from column_mapping import missing_required_columns
from src.config import demo_mode
from src.pipeline import process_complaints
from src.review import add_review_columns, split_auto_review
from src.uploads import read_uploaded_csv
from ui.components import UPLOAD_TYPES, render_column_mapping_ui
from ui.data import REFERENCE_PATH, attach_residential_evidence, review_context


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


def bulk_clean(reference_df):
    if demo_mode():
        # The sidebar does not offer this mode in demo mode; this keeps an
        # upload from rendering if the page is reached some other way.
        st.info("Cleaning a large file is not available in the demo.")
        return
    st.subheader("Clean a large file")
    st.caption(
        "Upload a full export and this runs the same matching used in "
        "\"Review a batch\", start to finish, without stopping for input. "
        "Budget roughly one minute for every 2,000 rows -- a 30,000-row file "
        "takes about half an hour. When it finishes you get two files: one "
        "that's ready to use, and one holding just the rows a person still "
        "needs to look at."
    )

    uploaded = st.file_uploader("Complaints file (CSV, Excel or JSON)", type=UPLOAD_TYPES, key="bulk_upload")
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
