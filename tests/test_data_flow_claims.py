"""Bind the data-flow claims made to the Head of IT to the files they describe.

WHY THIS FILE EXISTS. Two documents are prepared for the same reader and they
disagreed. `docs/tasks/PLAN_2026-09-11_presentation_runway.md` §6 answers "where
does our data go?" with "Nowhere. The default mode is fully local and offline",
while `docs/IT_DATA_FLOW.md` recorded that the checked-in Streamlit
configuration "does not disable usage statistics" -- which was true, because
`.streamlit/config.toml` set only the theme and Streamlit collects usage
statistics by default. The weaker answer was the one that would be said out
loud, and the plan's own §1 argues that a limit the reader discovers for
themselves "retroactively discredits everything shown beside it".

THE ARTIFACT IS THE ORACLE, not a value transcribed into this file. Each test
re-reads `.streamlit/config.toml` and asserts the prose quotes what the config
actually holds. A copy of the expected setting here would introduce exactly the
drift this file exists to catch: the copy and the config could diverge and the
test would still pass. This is the idiom `tests/test_config_claims.py` already
uses for `src/config.py`'s document-frequency comments.

WHY A TEST AND NOT A PROOFREAD. §11 of the runway plan records these figures
being corrected in place once already (629->682 tests, 62->66 scoreboard rows),
and they had drifted again within a day. A claim nobody re-derives is a claim
that goes stale between the writing and the reading.

MEASURED 2026-09-13.

RETIRED 2026-09-24 by owner decision (governance reset, AGENTS.md): the three
guards that bound the presentation documents' test count and scoreboard count
to the pre-push hook and EVAL.md. The presentation is over, and those figures
now live only in eval/targets.json.
"""

import re
import tomllib
from pathlib import Path

import pytest

CONFIG_PATH = Path(".streamlit/config.toml")
DATA_FLOW_PATH = Path("docs/IT_DATA_FLOW.md")
PLAN_PATH = Path("docs/tasks/PLAN_2026-09-11_presentation_runway.md")

# The phrasing the page carried while the config left telemetry at its default.
# Kept here so the guard fails loudly if the correction is ever reverted rather
# than quietly passing on a page that contradicts the config.
_SUPERSEDED_TELEMETRY_PHRASE = "does not disable usage statistics"


@pytest.fixture(scope="module")
def streamlit_config() -> dict:
    assert CONFIG_PATH.exists(), (
        f"{CONFIG_PATH} is missing. The theme and the telemetry setting both "
        "live there, and docs/IT_DATA_FLOW.md quotes it to the Head of IT."
    )
    return tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def test_streamlit_usage_statistics_are_disabled_explicitly(streamlit_config):
    """Telemetry must be off in the file, not merely assumed to be off.

    Streamlit's `gatherUsageStats` defaults to true, so an absent key is not a
    neutral state -- it is the collecting state. The distinction is the whole
    reason this assertion checks for the key rather than for a falsy lookup.
    """
    browser = streamlit_config.get("browser")
    assert browser is not None and "gatherUsageStats" in browser, (
        f"{CONFIG_PATH} sets no [browser] gatherUsageStats. Streamlit defaults "
        "it to true, so leaving it unset means usage statistics are collected "
        "-- and docs/IT_DATA_FLOW.md plus the §6 Q&A both tell the Head of IT "
        "otherwise. Set `gatherUsageStats = false` rather than removing the "
        "claim, or correct both documents in the same commit."
    )
    assert browser["gatherUsageStats"] is False, (
        f"{CONFIG_PATH} sets gatherUsageStats = {browser['gatherUsageStats']!r}. "
        "Usage statistics are being collected while the documents prepared for "
        "the Head of IT say they are not."
    )


def test_the_it_data_flow_page_quotes_the_config_it_describes(streamlit_config):
    """The page must quote the setting as the config actually holds it."""
    page = DATA_FLOW_PATH.read_text(encoding="utf-8")
    value = streamlit_config["browser"]["gatherUsageStats"]
    expected = f"gatherUsageStats = {str(value).lower()}"

    assert expected in page, (
        f"{DATA_FLOW_PATH} does not quote `{expected}`, which is what "
        f"{CONFIG_PATH} currently holds. This page is read by the Head of IT as "
        "the authority on what the tool sends; it has to name the setting and "
        "its value, so a reader can check the file rather than trust the prose."
    )
    assert _SUPERSEDED_TELEMETRY_PHRASE not in page, (
        f"{DATA_FLOW_PATH} still says the configuration "
        f"{_SUPERSEDED_TELEMETRY_PHRASE!r}, but {CONFIG_PATH} now disables them. "
        "That sentence was correct before the setting was added and is now the "
        "drift this file exists to catch."
    )


def test_the_bundled_font_is_served_by_the_app_itself(streamlit_config):
    """docs/IT_DATA_FLOW.md says the app makes no outside requests. The
    design's typeface, Public Sans, would most easily come from a font host;
    it is bundled under static/ instead, and this keeps it that way."""
    faces = streamlit_config["theme"].get("fontFaces", [])
    assert faces, "the theme loads no font faces; Public Sans is the design's type"
    assert streamlit_config["server"].get("enableStaticServing") is True
    for face in faces:
        url = face["url"]
        assert url.startswith("app/static/"), f"{url} is not served by this app"
        assert (Path("static") / url.removeprefix("app/static/")).is_file(), url


def test_the_stylesheet_fetches_nothing_from_outside():
    """No @import or url() in CUSTOM_CSS reaches another host."""
    from ui.styles import CUSTOM_CSS

    assert "@import" not in CUSTOM_CSS
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", CUSTOM_CSS)


def test_the_inline_script_loads_nothing_from_outside():
    """The accessibility script in ui/styles.py runs inline; it has no src
    and names no other host."""
    from ui.styles import ICON_ARIA_SCRIPT

    assert "src=" not in ICON_ARIA_SCRIPT
    assert not re.search(r"https?://", ICON_ARIA_SCRIPT)


BBL_EXPORT_PATH = Path("data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv")
FLUENCY_PATH = Path("docs/FLUENCY.md")
README_PATH = Path("README.md")


def _derive_tenant_limitation() -> dict[str, int]:
    """Re-run the production activity rule on the named September snapshot."""
    import pandas as pd
    from scripts.bbl_activity import active_business_lanes

    df = pd.read_csv(
        BBL_EXPORT_PATH,
        usecols=["LICENSESTATUS", "LICENSETYPE", "BUSINESSACTIVITY"],
        dtype=str,
        low_memory=False,
    )
    lanes = active_business_lanes(df)
    return {
        "active_business_licences": int(lanes.ne("ineligible").sum()),
        "excluded": int(lanes.eq("housing").sum()),
        "quarantined": int(lanes.eq("quarantine").sum()),
    }


def _quoted_tenant_limitation(path: Path) -> tuple[int, int, str]:
    """Read the explicitly labelled figure, not unrelated historical numbers."""
    page = path.read_text(encoding="utf-8")
    rows = re.findall(
        r"^\| September housing exclusion \| \*\*([\d,]+)\*\* \| "
        r"\*\*([\d,]+)\*\* \| \*\*([\d.]+%)\*\* \|$",
        page, re.MULTILINE,
    )
    assert len(rows) == 1, f"{path} must contain one September housing exclusion row"
    excluded, active, share = rows[0]
    excluded, active = int(excluded.replace(",", "")), int(active.replace(",", ""))
    assert 0 < excluded <= active, f"{path} has an invalid exclusion denominator"
    assert share == f"{100 * excluded / active:.1f}%", f"{path} has a stale percentage"
    return excluded, active, share


def test_the_tenant_limitation_matches_the_raw_licence_export():
    """docs/FLUENCY.md must quote the exclusion the export actually contains.

    This is the figure the presenter says unprompted in the opening minute.
    §1 of the runway plan argues that a limit the audience discovers for
    themselves "retroactively discredits everything shown beside it" -- a
    limit quoted wrongly is the same failure with an extra step.

    Skips where the gitignored 152MB export is absent; the consistency guard
    below still runs there.
    """
    if not BBL_EXPORT_PATH.exists():
        pytest.skip(f"{BBL_EXPORT_PATH} is absent (gitignored); cannot re-derive")
    assert FLUENCY_PATH.exists(), (
        f"{FLUENCY_PATH} is missing. It is the document the presentation is "
        "spoken from and the reason this guard exists."
    )

    derived = _derive_tenant_limitation()
    expected = (
        derived["excluded"],
        derived["active_business_licences"],
        f"{100 * derived['excluded'] / derived['active_business_licences']:.1f}%",
    )
    for path in (FLUENCY_PATH, README_PATH, DATA_FLOW_PATH, PLAN_PATH):
        assert _quoted_tenant_limitation(path) == expected, (
            f"{path} must quote {expected} from {BBL_EXPORT_PATH} under the "
            "production BUSINESSACTIVITY housing rule. Correct the prose, not the oracle."
        )


def test_the_tenant_limitation_is_quoted_consistently_across_the_documents():
    """All four September figures must agree even without the local raw export.

    The old assertion pinned July subtype counts. September removes subtypes;
    compare labelled count/denominator/share triples without embedding a total.
    The sibling raw-data guard remains the independent numerical oracle.
    """
    expected = _quoted_tenant_limitation(FLUENCY_PATH)
    for path in (README_PATH, DATA_FLOW_PATH, PLAN_PATH):
        assert _quoted_tenant_limitation(path) == expected, (
            f"{path} and {FLUENCY_PATH} disagree about September housing exclusion"
        )


def test_the_app_listens_on_this_machine_only(streamlit_config):
    """Streamlit's server.address is unset by default, which listens on every
    interface; the app has no login, so the review queue must not be reachable
    from the network."""
    assert streamlit_config.get("server", {}).get("address") == "127.0.0.1"
