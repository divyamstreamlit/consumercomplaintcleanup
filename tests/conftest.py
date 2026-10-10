"""Session-scoped registry indexes, shared across the tests that need the real
18,048-row registry.

Why this exists (MEASURED 2026-09-04, `pytest -q --durations=25`): the suite ran
112.88s, and it had no single dominant test -- it had a flat tail of ~2.3s tests
in tests/test_pipeline.py. Timing the pieces showed where that 2.3s goes:

    read_csv, 18,048 rows              0.024s
    build_address_index                0.740s
    build_street_suffix_index          0.716s
    build_registry_token_index         0.116s
    build_name_choices                 0.107s
    build_phrase_index                 0.043s
    (plus overlap/exact-token indexes) -------
    one full index set                 ~2.05s

So the CSV read is noise and index construction is the entire cost. Roughly 30
tests each built a full set for themselves. `process_complaints` has accepted
precomputed indexes since the PERF track (see its keyword-only parameters and
`test_process_complaints_accepts_precomputed_indexes`), so the fix is to build
one set per session and hand it to the tests that only ever read it.

EQUIVALENCE, measured before this was wired in: passing these shared indexes
produces byte-identical output to letting `process_complaints` build its own.
Verified with `pd.testing.assert_frame_equal` on six diagnostics the suite
already relies on (CVS Pharmacy, Tatte Vaker, Starbcuks, Compass Coffee,
Trader Joe's, Grubbs Pharmacy), each with a *separately read* reference frame,
which is exactly the shape the call sites use. Three consecutive calls sharing
one index set also matched three fresh-index calls, so nothing here is mutated
in flight. Per-call cost went 2.13s -> 0.06s.

WHAT MUST NOT USE THIS FIXTURE, and why -- these are not oversights:

  * `test_process_complaints_accepts_precomputed_indexes` builds its own set on
    purpose; it is the test that proves this fixture's premise.
  * `test_process_complaints_clustered_builds_each_index_exactly_once` counts
    builder calls, so handing it prebuilt indexes would delete what it checks.
  * `test_compass_coffee_review_row_gets_address_aware_branch_without_rebuilding_indexes`
    monkeypatches `token_name_index` to fail if the reviewer rescue rebuilds it.
    It would still pass with prebuilt indexes, but it would no longer exercise
    the path it was written for.
  * Anything calling `process_complaints_clustered`, which does not take these
    keyword arguments.

Treat every value here as READ-ONLY. They are shared for the whole session, so
a test that mutates one corrupts every test that runs after it.
"""

import pandas as pd
import pytest

from src.clean_names import build_name_choices
from src.pipeline import (
    DEFAULT_MAPPING_PATH,
    build_address_index,
    build_exact_token_entity_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    build_street_suffix_index,
    load_approved_mapping,
    token_document_frequency,
    token_name_index,
)

REGISTRY_PATH = "data/reference/dc_businesses.csv"


@pytest.fixture(autouse=True, scope="session")
def _isolated_decision_store(tmp_path_factory):
    """Point the app's SQLite store at a temporary file, so no test writes the
    real store under output/."""
    import os

    path = str(tmp_path_factory.mktemp("store") / "oag.sqlite")
    previous = os.environ.get("OAG_STORE_PATH")
    os.environ["OAG_STORE_PATH"] = path
    yield path
    if previous is None:
        os.environ.pop("OAG_STORE_PATH", None)
    else:
        os.environ["OAG_STORE_PATH"] = previous


@pytest.fixture(scope="session")
def registry_df():
    """The real 18,048-row registry, read once per session.

    Read-only. A test that needs to modify the registry must read its own copy
    -- the cost of doing so is 0.024s, so there is no reason to share a mutable
    frame.
    """
    return pd.read_csv(REGISTRY_PATH)


@pytest.fixture(scope="session")
def registry_indexes(registry_df):
    """Every precomputed index `process_complaints` accepts, built once.

    Spread into a call: ``process_complaints(complaints, reference, **registry_indexes)``.
    Read-only, session-shared. See this module's docstring for the equivalence
    evidence and for the four categories of test that must not use it.
    """
    doc_freq = token_document_frequency(registry_df)
    name_index = token_name_index(registry_df)
    registry_tokens = build_registry_token_index(registry_df)
    return {
        "reference_by_id": {
            row.entity_id: row for row in registry_df.itertuples(index=False)
        },
        "doc_freq": doc_freq,
        "name_index": name_index,
        "address_index": build_address_index(registry_df),
        "suffix_index": build_street_suffix_index(registry_df),
        "name_choices": build_name_choices(registry_df),
        "registry_tokens": registry_tokens,
        "phrase_index": build_phrase_index(name_index),
        "overlap_index": build_overlap_index(registry_df, doc_freq, registry_tokens),
        "exact_token_entity_index": build_exact_token_entity_index(registry_tokens),
        "approved_mapping": load_approved_mapping(DEFAULT_MAPPING_PATH, registry_df),
    }


@pytest.fixture(autouse=True)
def _default_llm_provider(monkeypatch):
    """Every test starts on the default LLM provider (OpenRouter), whatever the
    shell exports; tests of the Claude provider set OAG_LLM_PROVIDER themselves."""
    monkeypatch.delenv("OAG_LLM_PROVIDER", raising=False)
