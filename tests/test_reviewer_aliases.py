"""Reviewer-taught aliases: the adversarial gate first, then the useful cases.

The ordering is the point. Anyone can show a good alias helping; what decides
whether a reviewer may write into the matching path at all is whether a bad
one can do harm. `test_hostile_*` is that gate, and
`test_hostile_alias_resolves_when_both_address_nets_are_ablated` is what keeps
it from passing by accident -- a gate that would pass with the safety nets
removed is testing nothing.
"""

import json
import subprocess
import sys

import pandas as pd
import pytest

import src.aliases as aliases
import src.decision as decision
import src.disambiguate as disambiguate
import src.pipeline as pipeline
from src.pipeline import process_complaints
from src.review import BUCKET_AUTO, BUCKET_VERIFY, add_review_columns, classify_row
from src.reviewer_aliases import ReviewerAliasError, ReviewerAliasStore

# The row every hostile case is run as. Entered address is the real Call Your
# Mother at 1515 15th St NW, so each wrong target below is wrong in a
# *different* address relationship to it.
HOSTILE_NAME = "CYM"
HOSTILE_ADDRESS = "1515 15th St NW"

# (label, registry name to expand to, its address, its entity_id)
WRONG_TARGETS = [
    ("different quadrant", "Achieva Partners Inc", "2235 NEWTON STREET NE", "Dac4012246930"),
    ("same quadrant, different street", "Abunai Poke", "1920 L STREET NW", "Db78fe08176dc"),
    ("same quadrant, same street", "ABH PARTNERS LLC", "1015 15TH STREET NW", "Df828e4336b1e"),
]


@pytest.fixture(autouse=True)
def _no_leaked_aliases():
    """The reviewer overlay is process-global, exactly as BUSINESS_ALIASES is.

    Without this, one test's alias is still installed when the next module
    runs and every downstream expectation silently shifts.
    """
    aliases.clear_reviewer_aliases()
    yield
    aliases.clear_reviewer_aliases()


def resolve(name, address, registry_df, registry_indexes):
    frame = pd.DataFrame(
        [{"complaint_id": "T1", "entered_business_name": name, "entered_address": address}]
    )
    return process_complaints(frame, registry_df, **registry_indexes).iloc[0]


# --------------------------------------------------------------------------
# 1. HOSTILE -- the gate
# --------------------------------------------------------------------------


@pytest.mark.parametrize("label,target_name,target_address,target_id", WRONG_TARGETS)
def test_hostile_wrong_reviewer_alias_never_reaches_auto(
    label, target_name, target_address, target_id, registry_df, registry_indexes
):
    """A reviewer alias that is simply wrong must never be auto-attributed.

    "Never AUTO" is the guarantee, and it is narrower than src/aliases.py's
    original docstring claimed -- the same-street case below resolves at
    MEDIUM rather than staying REVIEW. AUTO is the line that matters, because
    BUCKET_AUTO is the only bucket that takes the row off the reviewer's
    queue entirely (src/review.py:335: HIGH *and* an entity_id).
    """
    # Precondition: the target really is a registry row, and really is not the
    # business the complainant meant. A typo here would make the whole case
    # vacuous by testing an alias that points nowhere.
    target_row = registry_df[registry_df["entity_id"] == target_id]
    assert len(target_row) == 1, f"{target_id} is not in the registry"
    assert target_row.iloc[0]["address_line1"] == target_address
    assert "CALL YOUR MOTHER" not in target_row.iloc[0]["registered_name"].upper()

    aliases.install_reviewer_aliases({target_name: [HOSTILE_NAME]})
    assert aliases.expand_business_alias(HOSTILE_NAME) == target_name, "alias not installed"

    row = resolve(HOSTILE_NAME, HOSTILE_ADDRESS, registry_df, registry_indexes)

    assert row["entity_id"] != target_id or row["confidence"] != "HIGH", (
        f"{label}: a wrong reviewer alias was auto-attributed to {target_id}"
    )
    assert classify_row(row) != BUCKET_AUTO, (
        f"{label}: a wrong reviewer alias took the row off the review queue"
    )


def test_hostile_alias_resolves_when_both_address_nets_are_ablated(
    registry_df, registry_indexes, monkeypatch
):
    """The gate above must fail once the nets it relies on are removed.

    Ablation, one arm at a time and then together, because the protection is a
    disjunction: removing `conflicts_with_entered_address` alone only changes
    *which* net speaks (quadrant_conflict -> street_name_mismatch), which
    would read as "the guardrail is not the lever" and is not a result.
    Removing both is what lets the wrong entity through, and that is what
    proves the gate is exercising address safety rather than passing because
    the name never matched.

    Patched where each name is used as well as where it is defined: pipeline
    imports the quadrant check and src.decision imports the address check,
    so patching the definition alone is a silent no-op.
    """
    target_name, target_id = "Achieva Partners Inc", "Dac4012246930"
    aliases.install_reviewer_aliases({target_name: [HOSTILE_NAME]})

    with_nets = resolve(HOSTILE_NAME, HOSTILE_ADDRESS, registry_df, registry_indexes)
    assert with_nets["entity_id"] is None
    assert with_nets["resolution_notes"] == "quadrant_conflict"

    # Arm 1 off: still held, by the other arm.
    for module in (pipeline, disambiguate):
        monkeypatch.setattr(module, "conflicts_with_entered_address", lambda *a, **k: False)
    assert pipeline.conflicts_with_entered_address("x", None) is False, "ablation not live"
    one_arm = resolve(HOSTILE_NAME, HOSTILE_ADDRESS, registry_df, registry_indexes)
    assert one_arm["entity_id"] is None
    assert one_arm["resolution_notes"] == "street_name_mismatch"

    # Both arms off: the wrong entity is attributed, at HIGH.
    for module in (decision, disambiguate):
        monkeypatch.setattr(module, "address_consistency_check", lambda *a, **k: "ok")
    assert decision.address_consistency_check("a", "b", {}) == "ok", "ablation not live"
    no_nets = resolve(HOSTILE_NAME, HOSTILE_ADDRESS, registry_df, registry_indexes)
    assert no_nets["entity_id"] == target_id
    assert no_nets["confidence"] == "HIGH"
    assert classify_row(no_nets) == BUCKET_AUTO


def test_hostile_same_street_target_resolves_medium_into_verify(
    registry_df, registry_indexes
):
    """The honest limit, asserted rather than left in prose.

    A wrong alias pointing at the same street and quadrant is
    `house_number_mismatch`, which src/pipeline.py demotes HIGH -> MEDIUM by
    design rather than vetoing, on the grounds that the building corroborates
    the name. With a reviewer-invented name it corroborates nothing, so the
    row used to resolve to a wrong entity_id and reach the export as a
    "verify" row. R9d (partial_name_wrong_number) now withholds it. This test
    exists so a change to either treatment is noticed here rather than
    discovered in an export.
    """
    aliases.install_reviewer_aliases({"ABH PARTNERS LLC": [HOSTILE_NAME]})
    row = resolve(HOSTILE_NAME, HOSTILE_ADDRESS, registry_df, registry_indexes)

    # Inverted: partial_name_wrong_number (R9d) now withholds this match.
    # The invented name leaves the registry name ABH PARTNERS LLC with an
    # unexplained distinctive word, so the row stays REVIEW with the entity
    # as a suggestion instead of reaching the export as a wrong "verify" row.
    assert row["entity_id"] is None
    assert row["suggested_entity_id"] == "Df828e4336b1e"
    assert row["confidence"] == "REVIEW"
    assert classify_row(row) != BUCKET_VERIFY


# --------------------------------------------------------------------------
# 2. BENIGN -- the feature actually does something
# --------------------------------------------------------------------------


def test_benign_reviewer_alias_moves_a_review_row_to_resolved(
    registry_df, registry_indexes
):
    """"BB" for Bullfrog Bagels: a business with no entry in the curated seven."""
    assert "BULLFROG BAGELS/BAR BULLFROG" not in aliases.BUSINESS_ALIASES
    assert aliases.expand_business_alias("BB") == "BB", "BB is already a curated alias"

    before = resolve("BB", "1341 H St NE", registry_df, registry_indexes)
    assert before["entity_id"] is None, "precondition: BB does not resolve today"

    aliases.install_reviewer_aliases({"BULLFROG BAGELS/BAR BULLFROG": ["BB"]})
    after = resolve("BB", "1341 H St NE", registry_df, registry_indexes)

    assert after["entity_id"] == "BL931319000125"
    assert after["confidence"] == "HIGH"


def test_reviewer_alias_reaches_every_resolution_path(registry_df):
    """The overlay lives in src.aliases, which ten modules import by name.

    Asserted through the modules that do the importing, because an overlay
    installed where only `src.aliases` can see it would pass every test above
    and still leave the API and embedding paths on the curated seven.
    """
    import src.api_resolve as api_resolve
    import src.clustering as clustering
    import src.embedding_resolve as embedding_resolve
    import src.review as review

    aliases.install_reviewer_aliases({"BULLFROG BAGELS/BAR BULLFROG": ["BB"]})
    for module in (pipeline, api_resolve, embedding_resolve, clustering, review):
        assert module.expand_business_alias("BB") == "BULLFROG BAGELS/BAR BULLFROG", (
            f"{module.__name__} did not see the reviewer overlay"
        )


# --------------------------------------------------------------------------
# 3. ROUND TRIP -- a correction that dies with the session is worse than none
# --------------------------------------------------------------------------


def test_reviewer_alias_survives_a_process_restart(tmp_path):
    """Write in one interpreter, read and apply in a genuinely new one."""
    path = tmp_path / "reviewer_aliases.json"
    ReviewerAliasStore(str(path)).add("BB", "BULLFROG BAGELS/BAR BULLFROG", reviewer="paralegal")

    program = (
        "import sys; sys.path.insert(0, '.')\n"
        "from src.aliases import expand_business_alias, install_reviewer_aliases\n"
        "from src.reviewer_aliases import ReviewerAliasStore\n"
        f"store = ReviewerAliasStore({str(path)!r})\n"
        "install_reviewer_aliases(store.as_table())\n"
        "print(expand_business_alias('BB'))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "BULLFROG BAGELS/BAR BULLFROG"


# --------------------------------------------------------------------------
# 4. EMPTY-STORE CONTROL -- the feature is off the default path
# --------------------------------------------------------------------------


def test_empty_store_leaves_pipeline_output_identical(registry_df, registry_indexes):
    """With no reviewer aliases, output must match the pre-feature behaviour.

    Frame-level equality over a mixed sample, which is the unit-level twin of
    the Tier A run: the overlay is empty, so `_build_lookup` must produce the
    same pairs in the same order it produced before the reviewer half existed.
    """
    frame = pd.DataFrame(
        [
            {"complaint_id": "E1", "entered_business_name": "CYM", "entered_address": "1515 15th St NW"},
            {"complaint_id": "E2", "entered_business_name": "BB", "entered_address": "1341 H St NE"},
            {"complaint_id": "E3", "entered_business_name": "Compass Coffee", "entered_address": "555 13th St NW"},
            {"complaint_id": "E4", "entered_business_name": "TJ's", "entered_address": "1101 25th St NW"},
        ]
    )
    baseline = process_complaints(frame, registry_df, **registry_indexes)

    aliases.install_reviewer_aliases({})
    assert aliases.reviewer_alias_count() == 0
    after_empty_install = process_complaints(frame, registry_df, **registry_indexes)

    # `run_id` is a fresh uuid per call by design (commit 0e11a5a), so it
    # differs between any two runs and says nothing about the alias table.
    # Dropped rather than ignored wholesale, so every other column -- including
    # pipeline_version and reference_version -- still has to match exactly.
    assert "run_id" in baseline.columns, "precondition: run_id is still emitted"
    pd.testing.assert_frame_equal(
        baseline.drop(columns=["run_id"]), after_empty_install.drop(columns=["run_id"])
    )


def test_empty_overlay_preserves_curated_longest_first_order():
    """The curated table's own sort must be untouched by the merge.

    `_build_lookup` gained a second source and a tiebreak key. With an empty
    overlay it must still emit exactly the pairs, in exactly the order, the
    curated-only build did -- longest alias first, insertion order within a
    length.
    """
    from src.clean_names import normalize_name

    expected = []
    for canonical, spellings in aliases.BUSINESS_ALIASES.items():
        for spelling in spellings:
            tokens = normalize_name(spelling).split()
            if tokens:
                expected.append((tokens, canonical))
    expected.sort(key=lambda pair: len(pair[0]), reverse=True)

    assert aliases._build_lookup() == expected


# --------------------------------------------------------------------------
# 5. The store itself
# --------------------------------------------------------------------------


def test_store_round_trips_through_disk(tmp_path):
    path = str(tmp_path / "a.json")
    store = ReviewerAliasStore(path)
    store.add("BB", "Bullfrog Bagels", reviewer="dm", note="seen four times")
    reloaded = ReviewerAliasStore(path)
    assert len(reloaded) == 1
    entry = reloaded.get("bb")
    assert entry.canonical == "Bullfrog Bagels"
    assert entry.reviewer == "dm"


def test_store_keys_on_the_normalized_alias(tmp_path):
    """Case and spacing collapse; punctuation does not.

    MEASURED: normalize_name upper-cases and collapses whitespace but leaves
    punctuation in place, so "TJ's" and "TJs" are two keys. That matches
    BUSINESS_ALIASES, which lists both spellings for Trader Joe's side by
    side, and it is the behaviour a reviewer needs -- the lookup matches on
    the normalized token, so merging the two would leave whichever spelling
    lost the merge unmatched while still showing as taught.
    """
    store = ReviewerAliasStore(str(tmp_path / "a.json"))
    store.add("  bb ", "Bullfrog Bagels")
    store.add("BB", "Bullfrog Bagels Inc")
    assert len(store) == 1, "case and surrounding space must collapse"
    assert store.get("bb").canonical == "Bullfrog Bagels Inc"

    store.add("TJ's", "Trader Joe's")
    store.add("TJs", "Trader Joe's")
    assert len(store) == 3, "punctuation spellings are separate entries"
    assert store.as_table()["Trader Joe's"] == ["TJ's", "TJs"]


def test_store_groups_spellings_by_canonical_for_the_overlay(tmp_path):
    store = ReviewerAliasStore(str(tmp_path / "a.json"))
    store.add("BB", "Bullfrog Bagels")
    store.add("Frog", "Bullfrog Bagels")
    assert store.as_table() == {"Bullfrog Bagels": ["BB", "Frog"]}


def test_store_removes_an_alias(tmp_path):
    path = str(tmp_path / "a.json")
    store = ReviewerAliasStore(path)
    store.add("BB", "Bullfrog Bagels")
    assert store.remove("bb") is True
    assert store.remove("bb") is False
    assert len(ReviewerAliasStore(path)) == 0


@pytest.mark.parametrize(
    "alias,canonical",
    [
        ("", "Bullfrog Bagels"),
        ("   ", "Bullfrog Bagels"),
        ("B", "Bullfrog Bagels"),
        ("BB", ""),
        ("BB", "!!!"),
        ("Bullfrog Bagels", "Bullfrog Bagels"),
    ],
)
def test_store_refuses_an_entry_that_cannot_help(alias, canonical, tmp_path):
    store = ReviewerAliasStore(str(tmp_path / "a.json"))
    with pytest.raises(ReviewerAliasError):
        store.add(alias, canonical)
    assert len(store) == 0


def test_store_survives_a_corrupt_file(tmp_path):
    """An unreadable alias file degrades to "no aliases", never to a crash.

    This file sits in front of the pipeline for every row; failing open on it
    would take the whole review session down over a lesson nobody needs.
    """
    path = tmp_path / "a.json"
    path.write_text("{not json at all")
    assert len(ReviewerAliasStore(str(path))) == 0


def test_store_drops_unknown_and_incomplete_entries(tmp_path):
    """A file written by a different build stays readable, same as DecisionStore."""
    path = tmp_path / "a.json"
    path.write_text(
        json.dumps(
            {
                "bb": {"alias": "BB", "canonical": "Bullfrog Bagels", "retired_field": 1},
                "gone": {"alias": "X"},
                "junk": "not a dict",
            }
        )
    )
    store = ReviewerAliasStore(str(path))
    assert len(store) == 1
    assert store.get("BB").canonical == "Bullfrog Bagels"


def test_fingerprint_changes_with_contents_and_not_with_order(tmp_path):
    """app.py's cache key for run_pipeline. Stable, or a taught alias is invisible."""
    one = ReviewerAliasStore(str(tmp_path / "one.json"))
    two = ReviewerAliasStore(str(tmp_path / "two.json"))
    empty = one.fingerprint()

    one.add("BB", "Bullfrog Bagels")
    one.add("Frog", "Bullfrog Bagels")
    two.add("Frog", "Bullfrog Bagels")
    two.add("BB", "Bullfrog Bagels")

    assert one.fingerprint() != empty
    assert one.fingerprint() == two.fingerprint()
    one.remove("BB")
    assert one.fingerprint() != two.fingerprint()
