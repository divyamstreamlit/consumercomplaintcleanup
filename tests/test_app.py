"""Tests for app.py's manual-search fallback (Review a batch -> "None of
these — let me search"). Regression coverage for a NameError: app.py called
normalize_name() without importing it, invisible until a reviewer actually
used this control since no test exercised it."""

from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

import app
import ui.data
from src.residential import RELATIONSHIP_COLUMNS, ResidentialIndex, candidates_from_json
from src.residential_sources import sources_version


def test_registry_choices_runs_without_nameerror():
    choices = app.registry_choices(app.REFERENCE_PATH)
    assert choices
    assert all(isinstance(v, str) for v in choices.values())


def test_search_registry_runs_without_nameerror():
    hits = app.search_registry("CVS", limit=5)
    assert hits
    entity_id, registered_name, address_line1, score = hits[0]
    assert entity_id
    assert score > 0


def test_search_registry_blank_query_returns_empty():
    assert app.search_registry("") == []


def test_residential_reference_version_delegates_to_shared_module(tmp_path):
    """app.py must never build its own cache key -- it has to go through
    src/residential_sources.py so it can never diverge from the CLI on which
    sources it loads or when the cache invalidates."""
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"
    first.write_bytes(b"")
    second.write_bytes(b"")
    paths = (str(first), str(second))
    assert app.residential_reference_version(paths) == sources_version(paths)


def test_residential_reference_version_missing_only_when_all_sources_absent(tmp_path):
    absent_paths = (str(tmp_path / "no_such_a.csv.gz"), str(tmp_path / "no_such_b.csv.gz"))
    assert app.residential_reference_version(absent_paths) == "missing"


def test_residential_index_returns_none_for_missing_version():
    assert app.residential_index("missing") is None


def test_attach_residential_evidence_is_property_first_and_reviewer_only(monkeypatch):
    """The entered name is the licensee's alias, so under the owner's
    2026-10-27 D7 ruling the routed row rises to MEDIUM with the party. It
    stayed NO_MATCH before that ruling. entity_id is still never set."""
    relationship = {column: "" for column in RELATIONSHIP_COLUMNS}
    relationship.update(
        {
            "property_id": "MAR:123",
            "mar_id": "123",
            "premise_address": "1000 14TH ST NW",
            "party_id": "dc-corp:C-123",
            "party_name": "Park View Owner LLC",
            "party_role": "housing_licensee",
            "party_aliases": '["Park View Apartments"]',
            "source": "DC Basic Business License (BBL)",
            "source_record_id": "{license-1}",
            "evidence_tier": "strong",
        }
    )
    index = ResidentialIndex(pd.DataFrame([relationship]))
    # attach_residential_evidence looks the index up in ui.data, where it is defined.
    monkeypatch.setattr(ui.data, "residential_index", lambda *_args: index)
    result = pd.DataFrame([
        {
            "entered_business_name": "Park View Apartments",
            "entered_address": "1000 14TH ST NW APT 4",
            "entity_id": "",
            "confidence": "NO_MATCH",
        },
        {
            "entered_business_name": "Park View Apartments",
            "entered_address": "1000 14TH ST NW",
            "entity_id": "B1",
            "confidence": "HIGH",
        },
    ])

    enriched = app.attach_residential_evidence(result)

    assert enriched["residential_routed"].tolist() == [True, False]
    assert enriched["residential_candidate_count"].tolist() == [1, 0]
    candidate = candidates_from_json(enriched.loc[0, "residential_candidates"])[0]
    assert candidate.party_id == "dc-corp:C-123"
    assert enriched.loc[0, "entity_id"] == ""
    assert enriched.loc[0, "confidence"] == "MEDIUM"
    assert enriched.loc[0, "property_id"] == "MAR:123"


# --------------------------------------------------------------------------
# Reviewer-suggestion UI smoke tests (AppTest)
#
# Optional per the reviewer-suggestions-ui task: these boot the real
# 18,048-row registry and the pipeline. Module-scoped so the file pays the
# first boot once rather than once per test.
#
# CORRECTED 2026-09-04, MEASURED with `pytest --durations=0`. This comment used
# to claim "~35-40s per AppTest session" and blamed the app's default view,
# "Entity Aggregation (Demo)", for running a clustering pass on first render.
# Both halves are now wrong:
#   * That mode no longer exists. Scoreboard row 51 removed it on 2026-09-01;
#     app.py:1431 now offers only Review a batch / Look up one business /
#     Clean a large file.
#   * The real cost is 7.4s for the first boot's setup and ~2.4s for each of
#     the other two, not 35-40s. Streamlit's @st.cache_resource is
#     process-global, so the second and third AppTest boots reuse the registry,
#     the review context and the residential index rather than rebuilding them.
# The whole file measures 15.3s of a 53s suite. Consolidating the three boots
# was considered and dropped: it would save a few seconds and risk state
# bleeding between tests, which is a bad trade at this size.
#
# "Tatte Vaker" @ "Wisconsin Ave SE" is the same real-registry diagnostic
# used across tests/test_suggestions.py and tests/test_disambiguate.py: an
# exact brand-token match across many Tatte Bakery branches, with a genuine
# entered-vs-registry quadrant conflict on the top-ranked one.
# --------------------------------------------------------------------------

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None


@pytest.fixture(autouse=True)
def _clear_reviewer_alias_overlay():
    """app.py installs reviewer aliases into a PROCESS-GLOBAL overlay.

    Caught by a real failure: the teach-a-nickname AppTest below taught
    "Tatte Vaker", app.py installed it, and the entry was still installed when
    `tests/test_pipeline.py::test_tatte_vaker_wrong_house_number_never_resolves_to_tatte`
    ran later in the same session -- a test in another module failing on a
    lesson this module taught. The overlay is global for the same reason
    BUSINESS_ALIASES is (ten modules import `expand_business_alias` by name),
    so any test that runs app.py has to hand it back.
    """
    import src.aliases as _aliases

    _aliases.clear_reviewer_aliases()
    yield
    _aliases.clear_reviewer_aliases()

_FIXTURE_CSV = b"""complaint_id,entered_business_name,entered_address
C1,Tatte Vaker,Wisconsin Ave SE
C2,CVS Pharmacy,1403 14th St NW
"""
# C1 lands on REVIEW with three sugg_* suggestions (see test_review.py's
# direction-conflict test for the same complaint). C2 is a real MEDIUM/
# BUCKET_VERIFY row from data/synthetic/sample_complaints.csv (row 1 of the
# Tier A baseline) reused here to get an already-resolved row without adding
# a new fixture file under data/.


@pytest.fixture(scope="module")
def batch_app():
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("fixture.csv", _FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


def test_batch_review_records_the_batch_and_its_result_in_the_store(batch_app):
    import os

    from src.store import Store

    batch_id = batch_app.session_state["batch_id"]
    store = Store(os.environ["OAG_STORE_PATH"])
    assert store.get_batch(batch_id)["dataset"] == "fixture"
    assert store.complaint_count(batch_id) == 2
    assert store.get_result(batch_id) is not None


def test_batch_review_offers_the_expired_search_on_a_held_storefront_row(batch_app):
    """D8: batch review offers the same reviewer-triggered expired-licence
    search single lookup does. C1 is a REVIEW storefront row, so the button
    is there; pressing it reports a lead and records no decision. C2 is
    MEDIUM, so it gets no button."""
    import os

    from src.expired_lane import EXPIRED_REFERENCE_PATH
    from src.store import Store

    if not os.path.exists(EXPIRED_REFERENCE_PATH):
        pytest.skip("expired-licence reference is not built in this checkout")
    store = Store(os.environ["OAG_STORE_PATH"])
    before = store.decisions("fixture")
    batch_app.session_state["cursor"] = 0
    batch_app.run()
    buttons = [b for b in batch_app.button if b.label == "Search expired licences"]
    assert len(buttons) == 1
    buttons[0].click().run()
    assert not batch_app.exception, [str(e) for e in batch_app.exception]
    assert store.decisions("fixture") == before

    batch_app.session_state["cursor"] = 1
    batch_app.run()
    assert [b for b in batch_app.button if b.label == "Search expired licences"] == []


def test_review_row_shows_suggestion_name_in_separate_picker(batch_app):
    """Test 15: address-aware branches reach their dedicated REVIEW picker."""
    batch_app.session_state["cursor"] = 0
    batch_app.run()
    suggestion_radios = [r for r in batch_app.radio if r.label == "Address-aware suggestion"]
    assert len(suggestion_radios) == 1
    assert any("Tatte Bakery" in option for option in suggestion_radios[0].options)
    assert suggestion_radios[0].value is None


def test_review_row_pickers_are_separate_and_neither_is_preselected(batch_app):
    """Test 16: suggestions may be picked only by an explicit reviewer action.

    Name matches and address-aware suggestions occupy separate radios; neither
    may acquire a default answer merely because it appears first in its list.
    """
    from src.pipeline import process_complaints
    from src.review import ReviewContext, add_review_columns, branch_suggestions, candidates_for_row

    batch_app.session_state["cursor"] = 0
    batch_app.run()

    reference_df = app.load_reference()
    complaints = pd.DataFrame([
        {"complaint_id": "C1", "entered_business_name": "Tatte Vaker", "entered_address": "Wisconsin Ave SE"},
    ])
    context = ReviewContext.build(reference_df)
    row = add_review_columns(process_complaints(complaints, reference_df), context).iloc[0]
    candidates = candidates_for_row(row, reference_df, context)
    suggestions = branch_suggestions(row)
    suggestion_only_ids = {s.entity_id for s in suggestions} - {c.entity_id for c in candidates}
    assert suggestion_only_ids, "fixture must exercise at least one suggestion absent from candidates"

    name_radios = [r for r in batch_app.radio if r.label == "Name match"]
    suggestion_radios = [r for r in batch_app.radio if r.label == "Address-aware suggestion"]
    assert len(name_radios) == 1
    assert len(suggestion_radios) == 1
    assert len(name_radios[0].options) == len(candidates) + 1
    assert len(suggestion_radios[0].options) == len(suggestions)
    assert name_radios[0].value is None
    assert suggestion_radios[0].value is None


def test_verify_bucket_row_has_no_suggestion_section(batch_app):
    """Test 17: a resolved (BUCKET_VERIFY) row must never show suggestions,
    even though it sits in the same queue — this is the Risk 1 staleness
    guard, exercised through the actual UI rather than the helper directly.
    """
    batch_app.session_state["cursor"] = 1
    batch_app.run()
    assert not batch_app.exception, [str(e) for e in batch_app.exception]

    # The complaint's name is drawn with st.html (the h2 and the decision
    # pane's card), so the row is found there as well as in Markdown.
    shown = [m.value for m in batch_app.markdown] + [h.proto.body for h in batch_app.get("html")]
    entered = [text for text in shown if "CVS Pharmacy" in text]
    assert entered, "must actually be viewing the CVS Pharmacy (BUCKET_VERIFY) row"

    sugg_rows = [m.value for m in batch_app.markdown if 'class="sugg-row"' in m.value]
    assert sugg_rows == []
    heading_hits = [
        m.value for m in batch_app.markdown if "Address-aware reviewer suggestions" in m.value
    ]
    assert heading_hits == []


def _document_order(block, out=None):
    """(element type, label or text) for every element under `block`, in the
    order the page draws them."""
    from streamlit.testing.v1.element_tree import Block

    out = [] if out is None else out
    for child in block.children.values():
        if isinstance(child, Block):
            _document_order(child, out)
        else:
            out.append((child.type, getattr(child, "label", None) or str(getattr(child, "value", ""))))
    return out


def _canned_ai_answer(row, reference_df, **_):
    from src import llm_review as lr

    record = {column: "" for column in lr.OUTPUT_COLUMNS}
    record.update(
        llm_status=lr.STATUS_OK, llm_lane=lr.LANE_STOREFRONT, llm_model=lr.DEFAULT_MODEL,
        llm_prompt_version=lr.PROMPT_VERSION, llm_triage="ambiguous_branch",
        llm_choice_name="TATTE BAKERY", llm_choice_entity_id="BL1",
        llm_evidence_for="The name fits.", llm_evidence_against="The branch is unclear.",
        llm_settle="A phone call.",
    )
    return record


def test_ai_box_follows_the_pickers_and_its_feedback_is_stored_without_a_decision(monkeypatch):
    """The AI box reads after the evidence and the options. For, Against and
    What-would-settle-it are one list. Helpful / Wrong store a verdict that the
    second press replaces, and no decision appears."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    import os

    from src import llm_review as lr
    from src.store import Store

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OAG_ALLOW_EXTERNAL_AI", "1")
    monkeypatch.setattr(lr, "suggest_for_row", _canned_ai_answer)
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("fixture.csv", _FIXTURE_CSV, "text/csv"))
    at.run()
    batch_id = at.session_state["batch_id"]
    assert [b.label for b in at.button if b.label in ("Helpful", "Wrong")] == []

    next(b for b in at.button if b.label == "Ask AI for a suggestion").click().run()
    assert not at.exception, [str(e) for e in at.exception]
    page = _document_order(at.main)
    position = {item: i for i, item in enumerate(page)}
    ai_box = next(i for i, (kind, text) in enumerate(page) if "AI suggestion" in text and kind == "markdown")
    assert position[("radio", "Name match")] < ai_box
    assert position[("radio", "Address-aware suggestion")] < ai_box

    kinds_from_box = [kind for kind, _ in page[ai_box:]]
    assert kinds_from_box[:3] == ["markdown", "button", "warning"]  # label, ask button, "leans toward" headline
    track = [text for kind, text in page if kind == "caption" and text.startswith("On ")]
    assert track == [lr.track_record_text(lr.load_shadow_summary(), lr.DEFAULT_MODEL, lr.PROMPT_VERSION)]
    lists = [text for kind, text in page if kind == "markdown" and "settle it" in text]
    assert len(lists) == 1
    assert lists[0].replace("\\", "").splitlines() == [
        "- For: The name fits.", "- Against: The branch is unclear.", "- What would settle it: A phone call.",
    ]
    assert not [1 for kind, text in page if kind == "caption" and text.startswith(("For", "Against"))]
    assert {"Helpful", "Wrong"} <= {text for kind, text in page if kind == "button"}

    store = Store(os.environ["OAG_STORE_PATH"])
    next(b for b in at.button if b.label == "Helpful").click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert store.get_ai_feedback("fixture", "C1", "")["verdict"] == "helpful"
    assert any(c.value == "Recorded: you marked this suggestion Helpful." for c in at.caption)

    next(b for b in at.button if b.label == "Wrong").click().run()
    row = store.get_ai_feedback("fixture", "C1", "")
    assert row["verdict"] == "wrong" and row["batch_id"] == batch_id and row["model"] == lr.DEFAULT_MODEL
    assert [r["verdict"] for r in store.ai_feedback("fixture") if r["row_key"] == "C1"] == ["wrong"]
    assert any(c.value == "Recorded: you marked this suggestion Wrong." for c in at.caption)
    assert store.get_decision("fixture", "C1") is None


def test_markdown_text_escapes_what_markdown_acts_on():
    assert app._markdown_text("costs $5 and $10\n*bold* [x](y) :tada:") == (
        "costs \\$5 and \\$10 \\*bold\\* \\[x\\](y) \\:tada\\:"
    )


def test_single_lookup_shows_the_ai_suggestion_without_feedback_buttons(monkeypatch):
    """A single lookup has no batch in the store, so nothing could hold a verdict."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    from src import llm_review as lr

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OAG_ALLOW_EXTERNAL_AI", "1")
    monkeypatch.setattr(lr, "suggest_for_row", _canned_ai_answer)
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Look up one business")
    at.run()
    next(t for t in at.text_input if t.label == "Entered business name").set_value("Tatte Vaker")
    next(t for t in at.text_input if t.label == "Entered address").set_value("Wisconsin Ave SE")
    next(b for b in at.button if b.label == "Resolve").click().run()
    next(b for b in at.button if b.label == "Ask AI for a suggestion").click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert [w.value for w in at.warning if w.value.startswith("AI leans toward")]
    assert [b.label for b in at.button if b.label in ("Helpful", "Wrong")] == []


def test_single_lookup_shows_legacy_alternates_and_suggestions_in_order():
    """Test 18: single_lookup must show BOTH lists, address-aware first.

    **This assertion was inverted on 2026-08-23; it previously required
    `alt_index < sugg_index`.** The original order came from the
    reviewer-suggestions-ui task's design doc, which is not in the repo — this
    test was its only surviving record, so the reversal is recorded here rather
    than deleted. What reversed it: on the 78 held-back Tier B rows carrying a
    truth id (scripts/diagnose_suggestion_sources.py), the address-aware source
    is right top-1 on 22 against name-fuzzy's 7, and on the 29 rows where both
    fire it is right 22 times to name-fuzzy's 0. The pin stays a pin — the
    ordering is still asserted, now in the direction the measurement supports.

    Both lists must still render. This is a layout change only: suggestions are
    still never wired into the candidate radio (see Test 15, unchanged).
    """
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Look up one business")
    at.run()

    name_input = next(t for t in at.text_input if t.label == "Entered business name")
    address_input = next(t for t in at.text_input if t.label == "Entered address")
    name_input.set_value("Tatte Vaker")
    address_input.set_value("Wisconsin Ave SE")
    submit = next(b for b in at.button if b.label == "Resolve")
    submit.click().run()
    assert not at.exception, [str(e) for e in at.exception]

    texts = [m.value for m in at.markdown]
    alt_index = next(i for i, t in enumerate(texts) if "Other possible matches" in t)
    sugg_index = next(i for i, t in enumerate(texts) if "Address-aware reviewer suggestions" in t)
    assert sugg_index < alt_index, (
        "the address-aware suggestions block must precede the alt_* block"
    )
    assert any('class="sugg-row"' in t for t in texts)
    assert any('class="alt-row"' in t for t in texts), (
        "the alt_* block must still render, only lower"
    )


# --------------------------------------------------------------------------
# Mode: clean a large file
# --------------------------------------------------------------------------


def test_bulk_progress_text_reports_plain_english_eta():
    """The ETA branch a 2-row AppTest fixture can never reach (1 chunk, so
    remaining_rows is always 0) -- pin the arithmetic and the wording here
    instead. No "minute(s)" -- plain English for a non-developer reader."""
    # 1000 of 30000 done in 30s -> 29000 remain at 30s/1000-rows -> 870s left = 14.5 -> round to 14 or 15
    text = app.bulk_progress_text(done=1000, total=30000, elapsed=30.0)
    assert text.startswith("1000 of 30000 rows done — about ")
    assert text.endswith(" minutes left")
    assert "minute(s)" not in text

    # 1000 done of 2000 in 60s -> 0.06s/row -> 1000 remaining -> 60s = 1 minute left.
    text_one_minute = app.bulk_progress_text(done=1000, total=2000, elapsed=60.0)
    assert "about 1 minute left" in text_one_minute
    assert "minutes" not in text_one_minute

    text_almost_done = app.bulk_progress_text(done=29990, total=30000, elapsed=900.0)
    assert "less than a minute left" in text_almost_done

    text_done = app.bulk_progress_text(done=30000, total=30000, elapsed=900.0)
    assert text_done == "30000 of 30000 rows done"


def test_split_auto_review_keeps_only_auto_bucket_in_cleaned():
    """The cleaned file must be exactly BUCKET_AUTO rows; every other bucket
    -- verify, review, and discard -- must land in the queue. Discard is the
    easy one to get wrong since it isn't "review" in the reviewer-facing
    sense, but the spec is "everything but auto", not "everything but auto
    and discard"."""
    result_df = pd.DataFrame(
        {
            "complaint_id": ["C1", "C2", "C3", "C4"],
            "review_bucket": [
                app.BUCKET_AUTO,
                app.BUCKET_VERIFY,
                app.BUCKET_DISCARD,
                "review",
            ],
        }
    )

    cleaned, queue = app.split_auto_review(result_df)

    assert cleaned["complaint_id"].tolist() == ["C1"]
    assert queue["complaint_id"].tolist() == ["C2", "C3", "C4"]


def test_clean_a_large_file_mode_renders_without_exception():
    """Selecting the third mode, uploading a file, and letting it run through
    the chunk loop must not raise -- this is the test the split-only test
    above cannot cover, since it never drives process_complaints(),
    attach_residential_evidence(), or add_review_columns() through the UI."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Clean a large file")
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    # The uploader lives in the main body for this mode, not the sidebar.
    at.file_uploader[0].set_value(("fixture.csv", _FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    assert at.success, "should report a done summary once the chunk loop finishes"
    assert len(at.download_button) == 2


# --------------------------------------------------------------------------
# Column-mapping UI (docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md §3)
#
# A differently-named export (Salesforce-ish headers, everything else
# byte-identical) must not be rejected outright: the reviewer maps its
# columns to entered_business_name/entered_address instead of renaming them
# in a spreadsheet first. Losslessness itself is checked at the
# column_mapping.apply_mapping() level and via a scripts/clean_batch.py
# --input diff against a Tier A corpus (not repeated here, since an AppTest
# fixture this small can't exercise the same registry-scale diff); this
# guards only that the UI path renders a result and raises no exception.
# --------------------------------------------------------------------------

_SALESFORCE_FIXTURE_CSV = b"""complaint_id,Business_Name__c,Street__c
C1,Tatte Vaker,Wisconsin Ave SE
C2,CVS Pharmacy,1403 14th St NW
"""


@pytest.fixture
def own_store(monkeypatch, tmp_path):
    """A store for this test alone. review_service is st.cache_resource, so it
    is cleared on the way in and out: otherwise one test's store, and the
    mappings remembered in it, would carry into the next."""
    from ui.data import review_service

    monkeypatch.setenv("OAG_STORE_PATH", str(tmp_path / "oag.sqlite"))
    review_service.clear()
    yield
    review_service.clear()


def test_column_mapping_ui_lets_a_renamed_file_reach_review_a_batch(own_store):
    """Ablation companion: scripts/clean_batch.py still rejects this same
    renamed file outright (require_columns() is untouched -- see the CHECK
    section's step 3). Only the app-layer mapping UI lets it through.

    Each of these two tests opens its own store: a mapping confirmed in one
    is remembered for the same headers (src/intake.py MappingProfiles), which
    would skip the other's warning."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("salesforce.csv", _SALESFORCE_FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.warning, "should tell the reviewer the required columns are missing"

    at.selectbox(key="batch_name_col").set_value("Business_Name__c")
    at.selectbox(key="batch_address_col_single").set_value("Street__c")
    at.button(key="batch_apply").click()
    at.run()
    assert not at.exception, [str(e) for e in at.exception]


def test_column_mapping_ui_lets_a_renamed_file_reach_clean_a_large_file(own_store):
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Clean a large file")
    at.run()
    at.file_uploader[0].set_value(("salesforce.csv", _SALESFORCE_FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.warning, "should tell the reviewer the required columns are missing"

    at.selectbox(key="bulk_name_col").set_value("Business_Name__c")
    at.selectbox(key="bulk_address_col_single").set_value("Street__c")
    at.button(key="bulk_apply").click()
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.success, "should report a done summary once mapping lets the run finish"


# --------------------------------------------------------------------------
# Residential lane through the UI (AppTest, real sources)
#
# WHY THIS EXISTS. Every other residential test in this repo builds a small
# in-memory index, and the CLI probes read the index directly. Neither shape
# drives app.py, so the residential lane had never once been rendered against
# the real `data/reference/*.csv.gz` snapshots -- a gap
# `docs/IT_DATA_FLOW.md` stated about itself ("the residential UI were not
# exercised"). Exercising it on 2026-09-13 found an unhandled ValueError from
# `src/residential.py`'s name scoring that put a traceback on the page for 27
# real DC addresses; see tests/test_residential.py for the unit-level guards.
#
# These tests skip rather than fail when the sources are absent: both files are
# gitignored, so a fresh clone and a bare worktree legitimately lack them.
# Skipping keeps the suite honest about what it did not check instead of
# pretending a missing source is a pass.
#
# Single-lookup mode only, deliberately. "Review a batch" writes a decision
# file under output/ when a row is confirmed; single lookup writes nothing to
# disk, so this file never touches real reviewer records.
# --------------------------------------------------------------------------

_RESIDENTIAL_TEST_NAME = "my landlord"


def _residential_sources_present() -> bool:
    return app.residential_reference_version() != "missing"


@pytest.fixture(scope="module")
def residential_app():
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    if not _residential_sources_present():
        pytest.skip("residential reference sources are absent (gitignored)")
    at = AppTest.from_file("app.py", default_timeout=300)
    at.run()
    at.sidebar.radio[0].set_value("Look up one business")
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


def _resolve(at, name: str, address: str):
    next(t for t in at.text_input if t.label == "Entered business name").set_value(name)
    next(t for t in at.text_input if t.label == "Entered address").set_value(address)
    next(b for b in at.button if b.label == "Resolve").click().run()
    return at


def _high_lead_address() -> str:
    """An address the real index answers with many parties.

    Derived from the index rather than hard-coded so a source rebuild moves the
    fixture instead of silently testing an address that no longer resolves.
    """
    index = app.residential_index(app.residential_reference_version())
    best, best_count = "", 0
    for key in index._by_address:
        count = len(index.lookup(address=key))
        if count > best_count:
            best, best_count = key, count
    return best


def _unscorable_party_address() -> str | None:
    """An address reaching a party whose every name and alias normalizes away.

    MEASURED 2026-09-13: 27 such parties exist, all `.` or `,` registered-agent
    rows from the Rent Registry. Returns None once the source stops carrying
    them, which is a reason to skip rather than to fail -- the unit guards in
    tests/test_residential.py hold the behaviour regardless of the snapshot.
    """
    from src.clean_names import normalize_name

    index = app.residential_index(app.residential_reference_version())
    unscorable = {
        property_id
        for property_id, relationships in index._by_property.items()
        for rel in relationships
        if not any(normalize_name(v) for v in (rel.values["party_name"], *rel.aliases))
    }
    for key, properties in index._by_address.items():
        if properties & unscorable:
            return key
    return None


def test_residential_lane_renders_property_parties_through_the_ui(residential_app):
    """The lane a tenant complaint lands in actually renders, end to end.

    Routing is worth stating because it is not what a reader assumes: the
    address never routes a complaint residential on its own. Only a declared
    category or a residential-sounding *name* does
    (`src/residential.py::is_residential_complaint`), and a name that resolves
    to a storefront entity suppresses the lane by design. So "my landlord"
    routes and "Park View Apartments" does not -- the latter matches a real
    registry business at MEDIUM.
    """
    address = _high_lead_address()
    at = _resolve(residential_app, _RESIDENTIAL_TEST_NAME, address)
    assert not at.exception, [str(e) for e in at.exception]

    texts = [m.value for m in at.markdown]
    assert any("Residential property records" in t for t in texts), (
        f"{_RESIDENTIAL_TEST_NAME!r} at {address!r} did not route to the "
        "residential lane. Either is_residential_complaint stopped reading the "
        "name, or the storefront pipeline now resolves an entity for it and the "
        "escape in app.py::attach_residential_evidence suppressed the lane."
    )
    assert [t for t in texts if 'class="sugg-row"' in t], (
        f"the residential block rendered for {address!r} but listed no party"
    )


def test_an_unscorable_party_does_not_put_a_traceback_on_the_page(residential_app):
    """Regression: the ValueError that reached the Streamlit page on 2026-09-13.

    `1000 NEW JERSEY AVE SE` -- 188 leads, the third-highest in the index -- was
    one of the 27 addresses that raised. The unit guards cover the scoring rule;
    this one covers the thing that was actually broken, which is that the
    exception escaped `attach_residential_evidence` into the render.
    """
    address = _unscorable_party_address()
    if address is None:
        pytest.skip("no unscorable party in the current residential snapshot")

    at = _resolve(residential_app, _RESIDENTIAL_TEST_NAME, address)
    assert not at.exception, (
        f"resolving {_RESIDENTIAL_TEST_NAME!r} at {address!r} raised on the page: "
        + str([str(e) for e in at.exception])
    )
    texts = [m.value for m in at.markdown]
    assert any("Residential property records" in t for t in texts)


def test_residential_picker_appttest_on_real_reference_files(residential_app):
    """Live AppTest picker check against both real reference files.

    The picker tests above monkeypatch `ui.data.residential_index`. This one
    leaves the index alone: app.py builds it from the gitignored
    `dc_residential_relationships.csv.gz` and `dc_rentregistry_relationships.csv.gz`
    snapshots, resolves a real high-lead address, and checks the picker renders
    the parties the index returned. Skips when either file is absent, since a
    fresh clone legitimately lacks both.
    """
    required = (
        "data/reference/dc_residential_relationships.csv.gz",
        "data/reference/dc_rentregistry_relationships.csv.gz",
    )
    root = Path(__file__).resolve().parents[1]
    missing = [path for path in required if not (root / path).exists()]
    if missing:
        pytest.skip(f"real reference files absent (gitignored): {missing}")

    address = _high_lead_address()
    assert address, "the real residential index has no addresses to resolve"
    at = _resolve(residential_app, _RESIDENTIAL_TEST_NAME, address)
    assert not at.exception, (
        f"resolving {_RESIDENTIAL_TEST_NAME!r} at {address!r} raised on the page: "
        + str([str(e) for e in at.exception])
    )
    texts = [m.value for m in at.markdown]
    assert any("Residential property records" in t for t in texts)


# --- an empty residential result now says which empty it is (P6) ---------------


def test_residential_empty_reason_separates_the_three_empty_results():
    """The helper is pure, so its wording is pinned without a browser.

    One message for all three causes was the defect: a refusal, an
    under-specified address and genuinely absent data read identically, and
    the two the reviewer could act on read like the one they could not.
    """
    absent = app.residential_empty_reason({"residential_quadrant_alternatives": ""})
    assert "manual research item" in absent
    assert "quadrant" not in absent

    single = app.residential_empty_reason(
        {"residential_quadrant_alternatives": "1000 14TH ST NW"}
    )
    assert "**1000 14TH ST NW**" in single
    assert "Add the quadrant" in single
    assert "manual research item" not in single

    several = app.residential_empty_reason(
        {"residential_quadrant_alternatives": "1000 14TH ST NE; 1000 14TH ST NW"}
    )
    assert "**1000 14TH ST NE**" in several
    assert "**1000 14TH ST NW**" in several
    assert "different buildings" in several
    assert "manual research item" not in several


def _ambiguous_quadrantless_address() -> str | None:
    """A real address whose quadrant-less form resolves to two quadrants.

    Derived from the live index rather than hard-coded, so a source rebuild
    moves the fixture instead of quietly testing an address that no longer has
    the shape under test. MEASURED 2026-09-13: 297 stems carry more than one
    quadrant.
    """
    index = app.residential_index(app.residential_reference_version())
    for stem, forms in index._quadrant_forms.items():
        if len(forms) > 1 and not index.lookup(address=stem):
            return stem
    return None


def test_an_address_missing_its_quadrant_is_told_which_quadrants_exist(residential_app):
    """The message a reviewer sees must name the word they left out.

    Before this, the page said the property was a manual research item -- a
    claim about the source data, made about an address the source holds under
    every quadrant it was asked about.
    """
    address = _ambiguous_quadrantless_address()
    if address is None:
        pytest.skip("no multi-quadrant ambiguous address in the current snapshot")

    at = _resolve(residential_app, _RESIDENTIAL_TEST_NAME, address)

    assert not at.exception, [str(e) for e in at.exception]
    captions = [c.value for c in at.caption]
    prompt = next((c for c in captions if "No quadrant was given" in c), None)
    assert prompt is not None, captions
    assert "manual research item" not in prompt
    assert "different buildings" in prompt

    index = app.residential_index(app.residential_reference_version())
    for form in index.quadrant_alternatives(address):
        assert f"**{form}**" in prompt


def test_a_complete_address_still_returns_leads_and_no_quadrant_prompt(residential_app):
    """The guard against fixing the empty state by emptying the full one."""
    address = _high_lead_address()

    at = _resolve(residential_app, _RESIDENTIAL_TEST_NAME, address)

    assert not at.exception, [str(e) for e in at.exception]
    rows = [m.value for m in at.markdown if 'class="sugg-row"' in m.value]
    assert rows, "a high-lead address must still render parties"
    assert not [c for c in at.caption if "No quadrant was given" in c.value]


def test_a_genuinely_absent_address_still_reads_as_a_manual_research_item(
    residential_app,
):
    """The guard against trading one blanket message for another.

    This address carries no quadrant either, so it reaches the same branch as
    the case above and separates on evidence rather than on shape.
    """
    at = _resolve(residential_app, _RESIDENTIAL_TEST_NAME, "99999 Nonexistent Ave")

    assert not at.exception, [str(e) for e in at.exception]
    captions = [c.value for c in at.caption]
    assert any("manual research item" in c for c in captions), captions
    assert not [c for c in captions if "No quadrant was given" in c]


# --------------------------------------------------------------------------
# Windows/Excel cp1252 CSV exports (read_uploaded_csv)
#
# Regression: an uploaded CSV saved from Excel on Windows with a curly
# apostrophe or an accented character (cp1252, not utf-8) raised
# UnicodeDecodeError out of the bare pd.read_csv(BytesIO(payload)) calls,
# putting a raw traceback on the page instead of a legible error.
# --------------------------------------------------------------------------

_CP1252_NAME = "Ben’s Chili Bowl"  # curly apostrophe, U+2019
_UTF8_ROWS = (
    "complaint_id,entered_business_name,entered_address\n"
    "C1,Ben’s Chili Bowl,1213 U St NW\n"
    "C2,Café Milano,3251 Prospect St NW\n"
)


def _cp1252_fixture() -> bytes:
    payload = _UTF8_ROWS.encode("cp1252")
    assert b"\x92" in payload, "fixture must actually contain a cp1252-only byte"
    return payload


def test_cp1252_fixture_reproduces_the_original_bug():
    """Ablation: prove the fixture is what broke pd.read_csv before this fix,
    not merely well-formed utf-8 in disguise."""
    with pytest.raises(UnicodeDecodeError):
        pd.read_csv(BytesIO(_cp1252_fixture()))


def test_read_uploaded_csv_falls_back_to_cp1252_with_identical_result():
    """The fallback must not just load -- it must load to the SAME content as
    the utf-8 twin. A fallback that decodes to mojibake would load without
    raising and still be wrong."""
    utf8_df = app.read_uploaded_csv(_UTF8_ROWS.encode("utf-8"), "utf8.csv")
    cp1252_df = app.read_uploaded_csv(_cp1252_fixture(), "cp1252.csv")

    assert list(cp1252_df["entered_business_name"]) == list(utf8_df["entered_business_name"])
    assert cp1252_df["entered_business_name"].iloc[0] == _CP1252_NAME
    assert list(cp1252_df["entered_address"]) == list(utf8_df["entered_address"])


def test_read_uploaded_csv_raises_legible_error_for_undecodable_bytes():
    """Bytes valid in neither utf-8 nor cp1252 (0x81 is undefined in
    cp1252) must produce a message naming the file, not a raw
    UnicodeDecodeError."""
    bad = b"entered_business_name,entered_address\n\x81bad,123 Main St\n"
    with pytest.raises(ValueError) as excinfo:
        app.read_uploaded_csv(bad, "bad_encoding.csv")
    assert "bad_encoding.csv" in str(excinfo.value)
    assert not isinstance(excinfo.value, UnicodeDecodeError)


def test_uploaded_cp1252_file_reaches_review_a_batch_without_a_traceback():
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("excel_export.csv", _cp1252_fixture(), "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]


def test_undecodable_upload_shows_an_error_not_a_traceback():
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    bad = b"entered_business_name,entered_address\n\x81bad,123 Main St\n"
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("bad_encoding.csv", bad, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.error, "should tell the reviewer the file couldn't be read"
    assert any("bad_encoding.csv" in e.value for e in at.error)


# --------------------------------------------------------------------------
# Reviewer-taught aliases: the app wiring
# --------------------------------------------------------------------------


def test_teaching_an_alias_busts_the_run_pipeline_cache(tmp_path, monkeypatch):
    """`run_pipeline` is @st.cache_data'd on the uploaded bytes.

    Without the alias table in its cache key, a reviewer teaches a nickname,
    the file re-runs, and the cache hands back the result computed before the
    alias existed -- the feature appears to do nothing, which is the failure
    this parameter exists to prevent. Asserted by running the same bytes
    twice across an install and requiring the answer to change.
    """
    import src.aliases as aliases
    from src.reviewer_aliases import ReviewerAliasStore

    payload = (
        b"complaint_id,entered_business_name,entered_address\n"
        b"A1,BB,1341 H St NE\n"
    )
    store = ReviewerAliasStore(str(tmp_path / "aliases.json"))

    aliases.clear_reviewer_aliases()
    try:
        before = app.run_pipeline(payload, "cache_probe.csv", "", store.fingerprint())
        assert before.iloc[0]["entity_id"] is None, "precondition: BB is unresolved today"

        store.add("BB", "BULLFROG BAGELS/BAR BULLFROG")
        aliases.install_reviewer_aliases(store.as_table())
        after = app.run_pipeline(payload, "cache_probe.csv", "", store.fingerprint())

        assert after.iloc[0]["entity_id"] == "BL931319000125"
    finally:
        aliases.clear_reviewer_aliases()


def test_run_pipeline_with_an_unchanged_alias_table_still_hits_the_cache(tmp_path):
    """The cache key must not churn on its own.

    A fingerprint that changed per call would re-run the whole file on every
    rerun of the script, which for a real export is the difference between an
    instant redraw and a minute of spinner per click.
    """
    from src.reviewer_aliases import ReviewerAliasStore

    store = ReviewerAliasStore(str(tmp_path / "aliases.json"))
    store.add("BB", "BULLFROG BAGELS/BAR BULLFROG")
    assert store.fingerprint() == store.fingerprint()
    assert ReviewerAliasStore(str(tmp_path / "aliases.json")).fingerprint() == store.fingerprint()


def test_reviewer_alias_store_is_reused_within_a_session(monkeypatch, tmp_path):
    """app.reviewer_alias_store() caches in session_state, not per call."""
    monkeypatch.setenv("OAG_REVIEWER_ALIASES_PATH", str(tmp_path / "aliases.json"))
    app.st.session_state.pop("alias_store", None)
    first = app.reviewer_alias_store()
    assert app.reviewer_alias_store() is first
    app.st.session_state.pop("alias_store", None)


def test_teach_this_nickname_writes_the_alias_the_reviewer_typed(tmp_path, monkeypatch):
    """The reviewer-facing half of the loop, driven through the real UI.

    Everything below the button is covered elsewhere; what this asserts is
    that the button is reachable and wired -- the failure mode being a control
    that renders, accepts a click, and writes nothing.
    """
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    from src.reviewer_aliases import ReviewerAliasStore

    alias_path = tmp_path / "reviewer_aliases.json"
    monkeypatch.setenv("OAG_REVIEWER_ALIASES_PATH", str(alias_path))

    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("fixture.csv", _FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    # Pick a candidate so the row has an answer; the control is offered only
    # once the reviewer has one.
    suggestion_radios = [r for r in at.radio if r.label == "Address-aware suggestion"]
    assert suggestion_radios, "precondition: the REVIEW row offers a suggestion to pick"
    suggestion_radios[0].set_value(suggestion_radios[0].options[0])
    at.run()

    alias_inputs = [t for t in at.text_input if t.label == "When a complaint says"]
    assert alias_inputs, "the teach-a-nickname control did not render for a picked row"
    alias_inputs[0].set_value("Tatte Vaker")
    at.run()

    save = [b for b in at.button if b.label == "Save nickname"]
    assert save, "the teach-a-nickname control rendered without its save button"
    save[0].click()
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    stored = ReviewerAliasStore(str(alias_path))
    assert len(stored) == 1
    assert stored.get("Tatte Vaker").canonical


def test_a_decision_is_blocked_until_the_reviewer_names_themselves(tmp_path, own_store):
    """Regression. The sidebar name box started empty and nothing required it,
    so every decision in output/oag.sqlite (40 of 40) was saved with a blank
    reviewer. While the name is empty the decision buttons stay disabled and
    say why; once a name is typed, Confirm records that name on the row.

    The reason is a line directly under Confirm plus an error under the name
    field, as docs/design/OPTION_B_HANDOFF.md specifies, rather than the
    warning box that used to sit above the button."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    import sqlite3

    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("fixture.csv", _FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    suggestion_radios = [r for r in at.radio if r.label == "Address-aware suggestion"]
    assert suggestion_radios, "precondition: the REVIEW row offers a suggestion to pick"
    suggestion_radios[0].set_value(suggestion_radios[0].options[0])
    at.run()

    name_box = next(t for t in at.sidebar.text_input if t.label == "Reviewer name")
    assert name_box.value == "", "the name box starts empty, so nothing is pre-filled for the reviewer"
    decision_buttons = [b for b in at.button if b.label.startswith(("Confirm", "No match", "Dismiss"))]
    assert decision_buttons and all(b.disabled for b in decision_buttons)
    assert any(
        "Add your reviewer name to enable Confirm." in m.value for m in at.markdown
    ), "the block must say why, next to Confirm"
    assert any(
        "Required before you can decide" in m.value for m in at.sidebar.markdown
    ), "the name field must show its error state"

    name_box.set_value("Ana")
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    confirm = next(b for b in at.button if b.label == "Confirm")
    assert not confirm.disabled
    confirm.click()
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    rows = sqlite3.connect(tmp_path / "oag.sqlite").execute("SELECT row_key, reviewer FROM decisions").fetchall()
    assert ("C1", "Ana") in rows


# --------------------------------------------------------------------------
# Expired-licence lane: the result belongs to the entry it was searched for
# --------------------------------------------------------------------------


def _single_lookup(at, name, address):
    next(t for t in at.text_input if t.label == "Entered business name").set_value(name)
    next(t for t in at.text_input if t.label == "Entered address").set_value(address)
    next(b for b in at.button if b.label == "Resolve").click().run()
    assert not at.exception, [str(e) for e in at.exception]


def test_expired_result_never_carries_over_to_the_next_lookup():
    """Step 4 (Gregory's Coffee demo): one input must give one answer.

    The expired search result was held under one session key per panel, so
    after a reviewer searched expired licences for one entry, the next entry
    showed that stale result without being searched. The same input then
    showed different answers depending on what was looked up before it.
    """
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Look up one business")
    at.run()

    _single_lookup(at, "Gregory's Coffee", "443 7th st nw")
    next(b for b in at.button if b.label == "Search expired licences").click().run()
    # The expired lane once resolved this entry to the wrong business (Gregg's
    # Barber Shop, MEDIUM). The partial-name rules now withhold that match, so
    # the precondition reads the suggested GREGORYS COFFEE rows instead of the
    # "expired licence, capped" line.
    assert any("GREGORYS COFFEE" in m.value for m in at.markdown), (
        "precondition: the expired search returned a result for the first entry"
    )

    _single_lookup(at, "Zzqx Widgetry", "12 Nowhere Pl NE")
    shown = [m.value for m in at.markdown
             if "expired licence" in m.value or "GREGORYS COFFEE" in m.value]
    assert shown == [], shown


def test_a_messy_excel_workbook_reaches_the_review_queue_without_mapping(own_store):
    """Title rows, a cover sheet, a split address and office-style headers:
    src/intake.py reads all of it, so the reviewer clicks nothing to map."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    from tests.test_intake import _xlsx

    workbook = _xlsx({
        "Read me": [["Exported from the complaint system"]],
        "Complaints": [["OAG consumer complaints"], [], ["Case #", "Name of Business", "Street", "City", "Zip"],
                       ["00123", "Ben’s Chili Bowl", "1213 U St NW", "Washington", "20009"],
                       ["00124", "CVS Pharmacy", "N/A", "", ""], [], ["Total: 2", "", "", "", ""]],
    })
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("complaints.xlsx", workbook,
                                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not at.warning or all("doesn't name" not in w.value for w in at.warning)
    captions = " ".join(c.value for c in at.caption)
    assert "2 complaint(s) read" in captions and "placeholder" in captions



# ---------------------------------------------------------------------------
# "Other places this could be": the read-only unified-search list
# ---------------------------------------------------------------------------


class _Recorder:
    """Stands in for `st` and records every call the renderer makes."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args))
            return self
        return call

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _unified_row():
    import json

    cand = {"lane": "housing", "id": "MAR:1", "name": "Delta Pearl Apartments LP",
            "address": "10 Pearl St NW", "explanation": "same building", "vetoes": [], "cautions": ["old record"]}
    return pd.Series({"unified_candidates": json.dumps([cand])})


def test_unified_list_draws_nothing_when_the_switch_is_off(monkeypatch):
    import ui.components as components

    monkeypatch.delenv("OAG_UNIFIED_SEARCH", raising=False)
    recorder = _Recorder()
    monkeypatch.setattr(components, "st", recorder)
    components.render_unified_candidates(_unified_row())
    assert recorder.calls == []


def test_unified_list_is_a_read_only_expander_when_the_switch_is_on(monkeypatch):
    import ui.components as components

    monkeypatch.setenv("OAG_UNIFIED_SEARCH", "1")
    recorder = _Recorder()
    monkeypatch.setattr(components, "st", recorder)
    components.render_unified_candidates(_unified_row())
    names = [name for name, _ in recorder.calls]
    assert recorder.calls[0] == ("expander", ("Other places this could be",))
    assert "button" not in names and "radio" not in names
    shown = " ".join(str(a) for _, args in recorder.calls for a in args)
    assert "Delta Pearl Apartments LP" in shown and "10 Pearl St NW" in shown
    assert "same building" in shown and "housing" in shown


def test_batch_review_has_no_unified_expander_with_the_switch_off(batch_app):
    assert not [e for e in batch_app.expander if e.label == "Other places this could be"]


def _html_bodies(at):
    return [element.proto.body for element in at.get("html")]


def _batch_session(reviewer=""):
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.sidebar.text_input(key="reviewer_name").set_value(reviewer)
    at.run()
    at.sidebar.file_uploader[0].set_value(("fixture.csv", _FIXTURE_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


def test_a_decided_row_shows_its_decision_and_undo_at_the_top_of_the_rail():
    """Coming back to a decided row, the rail's first card names the decision
    and Undo sits under it, in place of the empty "Will record" card that
    read as though the row were undecided.

    The decision is recorded in one session and read back in a second one:
    after a decision button's st.rerun, AppTest keeps the previous row's
    radio in its tree and every later run fails on that radio's missing key.
    A browser drops it (checked by hand with Prev in the running app)."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    first = _batch_session("Test Reviewer")
    assert any("Nothing picked yet." in body for body in _html_bodies(first))
    next(b for b in first.button if b.label == "No match in registry").click().run()

    at = _batch_session("Test Reviewer")
    bodies = _html_bodies(at)
    assert any("rail-card--recorded" in body and "No match found" in body for body in bodies)
    assert not any("Nothing picked yet." in body for body in bodies)

    next(b for b in at.button if b.label == "Undo this decision").click().run()
    bodies = _html_bodies(at)
    assert not any("rail-card--recorded" in body for body in bodies)
    assert any("Nothing picked yet." in body for body in bodies)


def test_example_file_choice_survives_a_trip_to_another_mode():
    """Streamlit drops a widget's state while another mode is drawn; the
    example file the reviewer picked comes back with the batch mode."""
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.selectbox(key="example_file_widget").set_value("eval_dirty_cases_3.csv")
    at.run()
    at.sidebar.radio[0].set_value("Look up one business")
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.sidebar.selectbox(key="example_file_widget").value == "eval_dirty_cases_3.csv"
