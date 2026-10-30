"""OAG_DEMO_MODE: the public deployment on synthetic complaints.

Demo mode must be off by default, must refuse every outside service in code
(not merely for want of a key), must take no upload, and must keep each
visitor's decisions in a private temporary directory away from output/.
"""

import os
import tempfile

import pandas as pd
import pytest

import app
from src import llm_review, pipeline, salesforce_client, service
from src.config import DEMO_MODE_ENV, demo_mode
from ui.review_batch import DEMO_SAMPLES

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None

REPO_OUTPUT = os.path.abspath("output")


@pytest.fixture(autouse=True)
def _clear_reviewer_alias_overlay():
    """app.py installs reviewer aliases into a process-global overlay; hand it
    back so the AppTest runs below leak nothing into other modules."""
    import src.aliases as _aliases

    _aliases.clear_reviewer_aliases()
    yield
    _aliases.clear_reviewer_aliases()


@pytest.fixture
def demo_on(monkeypatch, tmp_path):
    """Demo mode on, with its temporary directories made under tmp_path."""
    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return tmp_path


# -- the flag ------------------------------------------------------------------


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", " 1 "])
def test_demo_mode_reads_the_truthy_spellings(monkeypatch, value):
    monkeypatch.setenv(DEMO_MODE_ENV, value)
    assert demo_mode() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "2"])
def test_demo_mode_is_off_for_everything_else(monkeypatch, value):
    monkeypatch.setenv(DEMO_MODE_ENV, value)
    assert demo_mode() is False


def test_demo_mode_is_off_when_unset(monkeypatch):
    monkeypatch.delenv(DEMO_MODE_ENV, raising=False)
    assert demo_mode() is False


# -- outside services ----------------------------------------------------------


def test_external_ai_is_refused_in_demo_mode_even_when_allowed_and_keyed(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv(llm_review.ALLOW_EXTERNAL_AI_ENV, "1")
    monkeypatch.delenv(DEMO_MODE_ENV, raising=False)
    assert llm_review.external_ai_allowed() is True
    assert llm_review.ai_button_enabled() is True

    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    assert llm_review.external_ai_allowed() is False
    assert llm_review.ai_button_enabled() is False


def test_salesforce_credentials_are_refused_in_demo_mode(monkeypatch):
    env = {"SF_LOGIN_URL": "https://login.example.com", "SF_CLIENT_ID": "id", "SF_CLIENT_SECRET": "s"}
    monkeypatch.delenv(DEMO_MODE_ENV, raising=False)
    assert salesforce_client.Credentials.from_env(env).client_id == "id"

    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    with pytest.raises(salesforce_client.SalesforceError, match="demo mode"):
        salesforce_client.Credentials.from_env(env)


def test_foursquare_pass_is_skipped_in_demo_mode(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("Foursquare was called in demo mode")

    monkeypatch.setattr("src.api_resolve.resolve_via_foursquare", _boom)
    result = pd.DataFrame({"confidence": ["NO_MATCH"], "entered_business_name": ["x"]})
    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    out = pipeline.enhance_with_api(result, pd.DataFrame(), api_key="live-key")
    assert out is result

    monkeypatch.delenv(DEMO_MODE_ENV)
    with pytest.raises(AssertionError, match="Foursquare was called"):
        pipeline.enhance_with_api(result, pd.DataFrame(), api_key="live-key")


# -- storage -------------------------------------------------------------------


def test_the_shared_store_path_is_unavailable_in_demo_mode(monkeypatch):
    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    with pytest.raises(RuntimeError, match="per-session"):
        service.store_path()


def test_open_service_does_not_import_the_json_decisions_in_demo_mode(monkeypatch, tmp_path):
    def _boom(*args, **kwargs):
        raise AssertionError("legacy decisions were read in demo mode")

    monkeypatch.setattr(service, "import_legacy_decisions", _boom)
    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    reference = pd.read_csv("data/reference/dc_businesses.csv", nrows=5)
    opened = service.open_service(reference, "data/reference/dc_businesses.csv", path=str(tmp_path / "s.sqlite"))
    assert os.path.exists(tmp_path / "s.sqlite")
    opened.store.conn.close()


# -- the app -------------------------------------------------------------------


def test_sidebar_modes_drop_the_large_file_mode_only_in_demo_mode(monkeypatch):
    monkeypatch.delenv(DEMO_MODE_ENV, raising=False)
    assert app.sidebar_modes() == ["Review a batch", "Look up one business", "Clean a large file"]
    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    assert app.sidebar_modes() == ["Review a batch", "Look up one business"]


def test_nickname_teaching_is_off_only_in_demo_mode(monkeypatch):
    """Taught nicknames are process-global (src/aliases.py), so the public
    demo must not offer teaching at all."""
    from ui.decision_controls import nickname_teaching_enabled

    monkeypatch.delenv(DEMO_MODE_ENV, raising=False)
    assert nickname_teaching_enabled() is True
    monkeypatch.setenv(DEMO_MODE_ENV, "1")
    assert nickname_teaching_enabled() is False


def _under(path: str, directory: str) -> bool:
    return os.path.commonpath([os.path.realpath(path), os.path.realpath(directory)]) == os.path.realpath(directory)


def test_demo_app_serves_synthetic_files_with_no_uploader_and_a_private_store(demo_on):
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    assert [o for o in at.sidebar.radio[0].options] == ["Review a batch", "Look up one business"]
    assert any(i.value == app.DEMO_BANNER for i in at.main.info)
    assert not at.sidebar.file_uploader and not at.main.file_uploader

    picker = next(s for s in at.sidebar.selectbox if s.label == "Complaints file")
    assert picker.value == "demo_complaints.csv"
    assert list(picker.options) == list(DEMO_SAMPLES) == ["demo_complaints.csv"]
    assert len(at.main.dataframe) >= 1  # the default file was run and reviewed
    # The shortcut's rows sit name beside name, address beside address.
    glance = ["Complaint says", "Matched to", "Complaint address", "Registry address"]
    assert any(list(frame.value.columns) == glance for frame in at.main.dataframe)

    # Decisions go to this session's temporary directory, never to output/.
    session_dir = at.session_state["demo_dir"]
    assert _under(session_dir, str(demo_on))
    assert not _under(session_dir, REPO_OUTPUT)
    assert os.path.exists(os.path.join(session_dir, "oag.sqlite"))


def test_every_demo_sample_exists_and_maps_its_columns_automatically():
    """A demo file whose headers need the column-mapping screen would greet a
    visitor with a form that guesses wrong (eval_stress_cases_v1_150.csv did)."""
    for name in DEMO_SAMPLES:
        header = pd.read_csv(os.path.join("data", "demo", name), nrows=0).columns
        assert {"complaint_id", "entered_business_name", "entered_address"} <= set(header), name


def test_the_demo_file_carries_business_and_housing_complaints():
    """The demo shows the housing lane too, so its file mixes tenant rows
    (from tenant_cases_v1.csv) with the business sample."""
    df = pd.read_csv(os.path.join("data", "demo", "demo_complaints.csv"), dtype=str)
    assert len(df) == 40
    assert df["complaint_id"].is_unique
    assert df["complaint_id"].str.startswith("T").sum() == 10
    assert df["complaint_id"].str.startswith("C").sum() == 30


def test_two_demo_sessions_do_not_share_a_directory(demo_on):
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    first = AppTest.from_file("app.py", default_timeout=180)
    first.run()
    second = AppTest.from_file("app.py", default_timeout=180)
    second.run()
    assert not first.exception and not second.exception
    assert first.session_state["demo_dir"] != second.session_state["demo_dir"]


def test_demo_alias_store_path_is_temporary(demo_on, monkeypatch):
    if AppTest is None:
        pytest.skip("streamlit.testing.v1.AppTest is not available")
    monkeypatch.setenv("OAG_REVIEWER_ALIASES_PATH", "output/should_be_ignored.json")
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    from ui.data import reviewer_aliases_path

    # Outside a session the path helper still resolves to a temporary file.
    path = reviewer_aliases_path()
    assert _under(path, str(demo_on))
    assert not _under(path, REPO_OUTPUT)
    assert os.path.basename(path) == "reviewer_aliases.json"
