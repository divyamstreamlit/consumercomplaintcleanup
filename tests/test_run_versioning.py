"""Tests for the run_id/pipeline_version/reference_version columns added to
process_complaints() output per docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md
§3's return contract.

A version column earns its place only if it moves when the thing it versions
moves and stays put when it doesn't -- both directions are tested here, per
that task's CHECK section. reference_version in particular must react to
registry *content*, not file mtime, so those two tests work on a tmp_path
scratch copy rather than data/reference/dc_businesses.csv itself.
"""

import time

import pandas as pd
import pytest

from src.pipeline import pipeline_version, process_complaints, reference_version

REGISTRY_PATH = "data/reference/dc_businesses.csv"


@pytest.fixture
def complaints_df():
    return pd.DataFrame(
        [{"complaint_id": "C1", "entered_business_name": "Starbucks", "entered_address": "1501 Connecticut Ave NW"}]
    )


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "E006",
                "registered_name": "Starbucks Coffee",
                "address_line1": "1801 Connecticut Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            }
        ]
    )


def test_output_has_36_columns_including_the_three_run_columns(complaints_df, reference_df):
    result = process_complaints(complaints_df, reference_df)

    assert len(result.columns) == 36, (
        f"process_complaints returned {len(result.columns)} columns, not 36. "
        "The three run-identifying columns (run_id, pipeline_version, "
        "reference_version) were added to the prior 33 -- a change to this "
        "count means a column was silently added or dropped elsewhere."
    )
    for col in ("run_id", "pipeline_version", "reference_version"):
        assert col in result.columns, f"process_complaints output is missing {col!r}"


def test_run_id_differs_but_versions_are_stable_across_repeated_calls(complaints_df, reference_df):
    """Same input processed twice: run_id must differ, the two version columns must not.

    A constant string would pass a one-directional test; this checks both
    columns move (run_id) and both stay (pipeline_version, reference_version)
    in the same pair of calls.
    """
    first = process_complaints(complaints_df, reference_df)
    second = process_complaints(complaints_df, reference_df)

    assert first["run_id"].iloc[0] != second["run_id"].iloc[0], (
        "run_id was identical across two separate calls -- it is supposed to "
        "be a per-run identifier, not a constant."
    )
    assert first["pipeline_version"].iloc[0] == second["pipeline_version"].iloc[0], (
        "pipeline_version differed across two calls with no code change in "
        "between -- something non-deterministic leaked into it."
    )
    assert first["reference_version"].iloc[0] == second["reference_version"].iloc[0], (
        "reference_version differed across two calls against the identical "
        "reference_df -- something non-deterministic leaked into it."
    )


def test_pipeline_version_is_a_short_git_sha_or_the_documented_fallback():
    version = pipeline_version()
    assert version == "unknown" or (len(version) == 12 and all(c in "0123456789abcdef" for c in version))


def test_reference_version_is_unchanged_by_a_file_touch_with_no_content_change(tmp_path):
    """CHECK step 2: `touch` the registry file and reload -- the hash must not move.

    Works on a tmp_path scratch copy, never on data/reference/ itself.
    """
    scratch = tmp_path / "dc_businesses.csv"
    scratch.write_bytes(open(REGISTRY_PATH, "rb").read())

    before = reference_version(pd.read_csv(scratch))

    time.sleep(0.01)
    scratch.touch()  # mtime moves; bytes do not

    after = reference_version(pd.read_csv(scratch))

    assert before == after, (
        "reference_version moved after a bare `touch` with no content change -- "
        "it is reading mtime rather than content, which is exactly the mistake "
        "src/residential_sources.py::sources_version() makes on purpose for a "
        "different job (cache invalidation, not run provenance)."
    )


def test_reference_version_changes_when_registry_content_changes(tmp_path):
    """CHECK step 3: edit one character of one registered_name -- the hash must move.

    Works on a tmp_path scratch copy of the registry, never in place.
    """
    original_df = pd.read_csv(REGISTRY_PATH)
    before = reference_version(original_df)

    edited_df = original_df.copy()
    original_name = edited_df.loc[0, "registered_name"]
    edited_df.loc[0, "registered_name"] = original_name + "X"

    scratch = tmp_path / "dc_businesses_edited.csv"
    edited_df.to_csv(scratch, index=False)
    after = reference_version(pd.read_csv(scratch))

    assert before != after, (
        "reference_version did not change after editing one registered_name -- "
        "it is not actually reading registry content."
    )


def test_reference_version_is_identical_for_byte_identical_content_at_different_paths(tmp_path):
    """A copy of the registry with identical bytes at a different path must
    hash the same -- reference_version is a function of content, not location.
    """
    original_df = pd.read_csv(REGISTRY_PATH)

    scratch = tmp_path / "dc_businesses_copy.csv"
    original_df.to_csv(scratch, index=False)
    copied_df = pd.read_csv(scratch)

    assert reference_version(original_df) == reference_version(copied_df)
