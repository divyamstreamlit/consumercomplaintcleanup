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
reviewer sees always matches a real batch run. This file is the entry point
and nothing else: the page layout and the three modes are the `ui` package
(ui/review_batch.py, ui/single_lookup.py, ui/bulk_clean.py, with shared pieces
in ui/components.py, ui/data.py and ui/styles.py), and the matching, queue and
housing-routing logic is in src/, so the UI can be replaced without touching
the matching.

Lives at the project root (not src/) so Streamlit's automatic sys.path entry
for the script's own directory resolves `from src...` and `from ui...` imports
correctly.
"""

import streamlit as st

from ui.bulk_clean import bulk_clean
from ui.components import render_taught_nicknames_sidebar
from ui.data import load_reference, residential_reference_version
from ui.review_batch import review_batch
from ui.single_lookup import single_lookup
from ui.styles import CUSTOM_CSS

# Names that lived in this file before the split, kept importable from `app`
# for tests/test_app.py, tests/test_app_legibility.py and any script that
# imported them from here.
from src.plain_labels import plain_evidence, plain_role, plain_source  # noqa: F401
from src.review import BUCKET_AUTO, BUCKET_DISCARD, BUCKET_VERIFY, split_auto_review  # noqa: F401
from src.uploads import read_uploaded_csv  # noqa: F401
from ui.bulk_clean import bulk_progress_text  # noqa: F401
from ui.components import _markdown_text, residential_empty_reason  # noqa: F401
from ui.data import (  # noqa: F401
    CONTACT_REFERENCE_PATH,
    REFERENCE_PATH,
    RESIDENTIAL_REFERENCE_PATH,
    SAMPLE_GLOB,
    attach_residential_evidence,
    registry_choices,
    residential_index,
    reviewer_alias_store,
    run_pipeline,
    search_registry,
)
from ui.styles import CONFIDENCE_STYLE  # noqa: F401


def main():
    st.set_page_config(page_title="OAG Entity Cleaner", page_icon=None, layout="wide")
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    st.title("Consumer Complaint Entity Cleaner")

    reference_df = load_reference()

    mode = st.sidebar.radio(
        "What do you want to do?",
        ["Review a batch", "Look up one business", "Clean a large file"],
    )
    # Keyed, so the name lives in st.session_state["reviewer_name"] and
    # survives reruns. Every decision is recorded under this name, and the
    # decision buttons stay disabled until it is non-empty (ui/components.py).
    reviewer = st.sidebar.text_input(
        "Reviewer name", key="reviewer_name", placeholder="required: recorded with each decision"
    ).strip()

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
