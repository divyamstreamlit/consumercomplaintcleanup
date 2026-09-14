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
"""

import re
import tomllib
from pathlib import Path

import pytest

CONFIG_PATH = Path(".streamlit/config.toml")
DATA_FLOW_PATH = Path("docs/IT_DATA_FLOW.md")
HOOK_PATH = Path(".githooks/pre-push")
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


def test_the_qa_sheet_quotes_the_governed_test_floor():
    """§6's "how do you know it works" answer must quote the enforced floor.

    The COO is told a test count. That count drifted from 629 to 682 once and
    was corrected in place (§11), then drifted again the following day as P4, P5
    and the residential guard landed. Binding it to `PYTEST_BASELINE` -- the
    number the pre-push gate actually enforces -- makes the answer re-derivable
    instead of re-typed.

    Skips when the plan is gone: it is a dated document for one presentation,
    and its removal is not a regression.
    """
    if not PLAN_PATH.exists():
        pytest.skip(f"{PLAN_PATH} is absent; the dated plan has been retired")

    hook = HOOK_PATH.read_text(encoding="utf-8")
    match = re.search(r"^PYTEST_BASELINE=(\d+)$", hook, re.MULTILINE)
    assert match, (
        f"{HOOK_PATH} has no `PYTEST_BASELINE=<n>` assignment. That line is the "
        "governed floor every quoted test count in the docs is derived from."
    )
    floor = int(match.group(1))

    # §6 only. §11 is a revision log and quotes superseded figures on purpose
    # ("629 -> 682"); reading the whole file would make correcting a number
    # impossible without deleting the record that it was corrected.
    plan = PLAN_PATH.read_text(encoding="utf-8")
    section = re.search(
        r"^## 6\..*?(?=^## 7\.)", plan, re.MULTILINE | re.DOTALL
    )
    assert section, (
        f"{PLAN_PATH} has no '## 6.' section ending at '## 7.'. The Q&A sheet "
        "was renumbered or removed -- re-aim this guard at wherever the COO's "
        "test-count answer now lives rather than deleting it."
    )
    quoted = {int(n) for n in re.findall(r"(\d{3,4}) tests", section.group(0))}
    assert quoted, (
        f"{PLAN_PATH} §6 quotes no test count. It answers the COO's 'how do you "
        "know it works' with one; if that answer was rewritten, update this "
        "guard in the same commit rather than deleting it."
    )
    stale = sorted(n for n in quoted if n != floor)
    assert not stale, (
        f"{PLAN_PATH} quotes {stale} tests but {HOOK_PATH} enforces a floor of "
        f"{floor}. The COO is being given a number the gate does not back. "
        "Correct the prose; do not widen this assertion."
    )


def test_the_qa_sheet_quotes_the_real_scoreboard_length():
    """§6's "how do you know it works" answer must quote the real row count.

    The sibling guard above binds the test count to `PYTEST_BASELINE`. The
    scoreboard count beside it was left unbound and has drifted on every
    occasion anyone checked it: 62 -> 66 (§11), 66 -> 75 (rows 67-75), and
    75 -> 76 the next day. It is the last number in §6 that was re-typed
    rather than re-derived.

    `EVAL.md` is the oracle, per Rule 1 -- the highest row number in it is how
    many scoreboard entries exist, and appending a row is what makes the
    previous answer stale.

    Skips when the plan is gone, for the reason the sibling guard gives.
    """
    if not PLAN_PATH.exists():
        pytest.skip(f"{PLAN_PATH} is absent; the dated plan has been retired")

    eval_md = Path("EVAL.md")
    assert eval_md.exists(), (
        "EVAL.md is missing. It is the project's status and measurement "
        "authority and the source of the row count quoted to the COO."
    )

    rows = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", eval_md.read_text(encoding="utf-8"), re.MULTILINE)]
    assert rows, (
        "EVAL.md has no numbered scoreboard rows matching '| <n> |'. The "
        "table format changed -- re-aim this guard rather than deleting it."
    )
    latest = max(rows)

    # §6 only, for the reason the sibling guard documents: §11 and §12 quote
    # superseded figures on purpose as a record of their correction.
    plan = PLAN_PATH.read_text(encoding="utf-8")
    section = re.search(r"^## 6\..*?(?=^## 7\.)", plan, re.MULTILINE | re.DOTALL)
    assert section, (
        f"{PLAN_PATH} has no '## 6.' section ending at '## 7.'. Re-aim this "
        "guard at wherever the COO's answer now lives."
    )
    quoted = {int(n) for n in re.findall(r"(\d{1,4}) scoreboard entries", section.group(0))}
    assert quoted, (
        f"{PLAN_PATH} §6 quotes no scoreboard entry count. If that answer was "
        "rewritten, update this guard in the same commit rather than deleting it."
    )

    stale = sorted(n for n in quoted if n != latest)
    assert not stale, (
        f"{PLAN_PATH} §6 quotes {stale} scoreboard entries but EVAL.md's "
        f"highest row is {latest}. A row was appended without correcting the "
        "answer the COO is given. Correct the prose; do not widen this assertion."
    )


# ---------------------------------------------------------------------------
# The tenant limitation.
#
# 36,999 is the figure §1 of the runway plan requires be said out loud and
# unprompted, and docs/FLUENCY.md says it twice -- once in the opening and
# once with its denominator. It was MEASURED 2026-09-14 and, alone among the
# spoken figures, carried no guard: the test floor is bound to
# `PYTEST_BASELINE` and the scoreboard count to `EVAL.md`'s highest row, but
# this one was re-typed into four documents and checked by eye.
#
# THE RAW EXPORT IS THE ORACLE. Nothing below transcribes 36,999; the filter
# is re-run and the documents are asserted to quote what it returns. A copy of
# the expected value here would reintroduce exactly the drift being guarded.
#
# `data/raw/` is gitignored and the export is 152MB, so the derivation skips
# where it is absent. The consistency guard beside it needs no raw data and
# always runs, so a checkout without the export still cannot let the four
# documents drift apart from each other.
#
# MEASURED 2026-09-14: 268,400 raw -> 70,788 active -> 68,205 also
# `Business License`; Housing: Residential 31,820 + Housing: Transient 5,179
# = 36,999, 54.2%. Re-derivation costs ~1s with `usecols`.
# ---------------------------------------------------------------------------

BBL_EXPORT_PATH = Path("data/raw/DC_Basic_Business_Licenses.csv")
FLUENCY_PATH = Path("docs/FLUENCY.md")
README_PATH = Path("README.md")

_EXCLUDED_SUBTYPES = ("Housing: Residential", "Housing: Transient")


def _derive_tenant_limitation() -> dict[str, int]:
    """Re-run the registry's housing exclusion against the raw licence export."""
    import pandas as pd

    df = pd.read_csv(
        BBL_EXPORT_PATH,
        usecols=["LICENSESTATUS", "LICENSETYPE", "LICENSESUBTYPE"],
        dtype=str,
        low_memory=False,
    )
    active = df[df["LICENSESTATUS"].str.strip().eq("Active")]
    business = active[active["LICENSETYPE"].str.strip().eq("Business License")]
    subtype = business["LICENSESUBTYPE"].str.strip()
    counts = {name: int(subtype.eq(name).sum()) for name in _EXCLUDED_SUBTYPES}
    counts["active_business_licences"] = int(len(business))
    counts["excluded"] = counts["Housing: Residential"] + counts["Housing: Transient"]
    return counts


def _quoted_integers(text: str) -> set[int]:
    """Every comma-grouped integer written in `text`, as ints."""
    return {int(n.replace(",", "")) for n in re.findall(r"\b\d{1,3}(?:,\d{3})+\b", text)}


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
    spoken = _quoted_integers(FLUENCY_PATH.read_text(encoding="utf-8"))

    for label, value in (
        ("excluded housing licences", derived["excluded"]),
        ("active Business Licences", derived["active_business_licences"]),
        ("Housing: Residential", derived["Housing: Residential"]),
        ("Housing: Transient", derived["Housing: Transient"]),
    ):
        assert value in spoken, (
            f"{FLUENCY_PATH} does not quote {value:,} ({label}), which is what "
            f"{BBL_EXPORT_PATH} currently yields under LICENSESTATUS=Active, "
            "LICENSETYPE=Business License. The presenter says this figure out "
            "loud and unprompted; correct the document rather than this guard."
        )

    share = 100.0 * derived["excluded"] / derived["active_business_licences"]
    expected = f"{share:.1f}%"
    page = FLUENCY_PATH.read_text(encoding="utf-8")
    assert expected in page, (
        f"{FLUENCY_PATH} does not quote `{expected}`, the share "
        f"{derived['excluded']:,} of {derived['active_business_licences']:,} "
        "actually comes to. A percentage said out loud with a wrong "
        "denominator is the failure the denominator was added to prevent."
    )


def test_the_tenant_limitation_is_quoted_consistently_across_the_documents():
    """The four documents carrying this figure must not drift apart.

    README.md, docs/IT_DATA_FLOW.md, docs/FLUENCY.md and the runway plan's §6
    each quote the exclusion. Correcting one and missing the others is the
    realistic drift -- it has already happened to the test count and the
    scoreboard count, both of which now have guards.

    Needs no raw data, so unlike its sibling this runs in every checkout.
    """
    assert FLUENCY_PATH.exists(), f"{FLUENCY_PATH} is missing."
    fluency = FLUENCY_PATH.read_text(encoding="utf-8")

    # The spoken document is the reference: it is the one read aloud.
    quoted = _quoted_integers(fluency)
    residential = 31_820 if 31_820 in quoted else None
    transient = 5_179 if 5_179 in quoted else None
    assert residential and transient, (
        f"{FLUENCY_PATH} no longer quotes both excluded subtype counts. If the "
        "export was re-snapshotted, update this guard's components in the same "
        "commit as the documents."
    )
    excluded = residential + transient
    assert excluded in quoted, (
        f"{FLUENCY_PATH} quotes {residential:,} and {transient:,} but not their "
        f"sum {excluded:,}. The total is the number said out loud."
    )

    for path in (README_PATH, DATA_FLOW_PATH):
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        assert excluded in _quoted_integers(text), (
            f"{path} does not quote {excluded:,} while {FLUENCY_PATH} does. "
            "These documents are prepared for the same readers and one of them "
            "has been corrected without the other."
        )


def test_the_spoken_document_quotes_the_governed_figures():
    """docs/FLUENCY.md's test count and scoreboard count must be re-derived.

    Two guards above bind these figures where the runway plan's §6 states them.
    The spoken document restates both -- once in the COO answer, once in its
    own "numbers you may say" table -- and that table tells the presenter each
    row is enforced by the artefact beside it. This is the guard that makes
    that promise true rather than decorative.

    `PYTEST_BASELINE` and `EVAL.md`'s highest row are the oracles, exactly as
    for §6. Skips when the dated document is gone.
    """
    if not FLUENCY_PATH.exists():
        pytest.skip(f"{FLUENCY_PATH} is absent; the spoken document has been retired")

    page = FLUENCY_PATH.read_text(encoding="utf-8")

    match = re.search(r"^PYTEST_BASELINE=(\d+)$", HOOK_PATH.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"{HOOK_PATH} has no `PYTEST_BASELINE=<n>` assignment."
    floor = int(match.group(1))

    quoted_tests = {int(n) for n in re.findall(r"(\d{3,4}) tests", page)}
    assert quoted_tests, (
        f"{FLUENCY_PATH} quotes no test count. It answers the COO's 'how do you "
        "know it works' with one; if that answer was rewritten, update this "
        "guard in the same commit rather than deleting it."
    )
    stale_tests = sorted(n for n in quoted_tests if n != floor)
    assert not stale_tests, (
        f"{FLUENCY_PATH} quotes {stale_tests} tests but {HOOK_PATH} enforces a "
        f"floor of {floor}. The presenter would say a number the gate does not "
        "back. Correct the prose; do not widen this assertion."
    )

    rows = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", Path("EVAL.md").read_text(encoding="utf-8"), re.MULTILINE)]
    assert rows, "EVAL.md has no numbered scoreboard rows matching '| <n> |'."
    latest = max(rows)

    quoted_rows = {int(n) for n in re.findall(r"(\d{1,4}) scoreboard entries", page)}
    assert quoted_rows, (
        f"{FLUENCY_PATH} quotes no scoreboard entry count. If that answer was "
        "rewritten, update this guard in the same commit rather than deleting it."
    )
    stale_rows = sorted(n for n in quoted_rows if n != latest)
    assert not stale_rows, (
        f"{FLUENCY_PATH} quotes {stale_rows} scoreboard entries but EVAL.md's "
        f"highest row is {latest}. A row was appended without correcting the "
        "figure the presenter reads aloud."
    )
