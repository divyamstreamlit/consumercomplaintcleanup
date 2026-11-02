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

from src.config import demo_mode
from ui.bulk_clean import bulk_clean
from ui.components import _safe, render_taught_nicknames_sidebar
from ui.data import load_reference, residential_reference_version
from ui.review_batch import review_batch
from ui.single_lookup import single_lookup
from ui.styles import CUSTOM_CSS, ICON_ARIA_SCRIPT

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


def render_masthead(reviewer: str):
    """The navy header from the Option B design, pinned across the full
    window by CUSTOM_CSS. The title is the page's only h1."""
    shown = _safe(reviewer) if reviewer else "not set"
    st.html(
        '<div class="oag-masthead">'
        '<header class="oag-header">'
        '<h1 class="oag-title">Consumer Complaint Entity Cleaner</h1>'
        f'<div class="oag-reviewer">Reviewer: {shown}</div>'
        "</header></div>"
    )


MODE_REVIEW = "Review a batch"
MODE_LOOKUP = "Look up one business"
MODE_BULK = "Clean a large file"

DEMO_BANNER = "Demo on synthetic data. Not connected to real complaints."
DEMO_REVIEWER = "Demo visitor"


def sidebar_modes() -> list[str]:
    """The modes the sidebar offers. The large-file mode takes an upload, so
    demo mode leaves it out."""
    modes = [MODE_REVIEW, MODE_LOOKUP, MODE_BULK]
    return [m for m in modes if not (demo_mode() and m == MODE_BULK)]


def main():
    st.set_page_config(page_title="OAG Entity Cleaner", page_icon=None, layout="wide")
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    st.html(ICON_ARIA_SCRIPT, unsafe_allow_javascript=True)

    reference_df = load_reference()

    # Above the masthead, so a visitor reads it before any result.
    if demo_mode():
        st.info(DEMO_BANNER)
    mode = st.sidebar.radio("What do you want to do?", sidebar_modes())
    # Keyed, so the name lives in st.session_state["reviewer_name"] and
    # survives reruns. Every decision is recorded under this name, and the
    # decision buttons stay disabled until it is non-empty (ui/components.py).
    # The demo records decisions in a throwaway per-visitor store, so it asks
    # for no name and records them under a fixed one.
    if demo_mode():
        st.session_state.reviewer_name = DEMO_REVIEWER
        reviewer = DEMO_REVIEWER
    else:
        reviewer = st.sidebar.text_input(
            "Reviewer name", key="reviewer_name", placeholder="Recorded with each decision"
        ).strip()
    # Filled by review_batch with the field's error message while a queue is
    # open and the name is blank; CUSTOM_CSS then draws the field in red.
    name_error_slot = st.sidebar.empty()
    render_masthead(reviewer)

    st.sidebar.divider()
    # The complaints-file picker goes here, between the rule and the source
    # note, in the mode that uses it. The source note closes the sidebar.
    source_slot = st.sidebar.container()
    render_taught_nicknames_sidebar()
    if residential_reference_version() == "missing":
        st.sidebar.warning(
            "Residential property source not built. Housing complaints can be "
            "routed, but property-party leads will be empty."
        )
    else:
        st.sidebar.caption("Housing records loaded. They suggest leads; they never decide a match.")

    if mode == MODE_REVIEW:
        review_batch(reference_df, reviewer, source_slot=source_slot, name_error_slot=name_error_slot)
    elif mode == MODE_LOOKUP:
        single_lookup(reference_df)
    else:
        bulk_clean(reference_df)

if __name__ == "__main__":
    main()
