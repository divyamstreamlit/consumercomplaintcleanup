"""The property the whole re-key exists for: adding rows must not renumber rows."""

import pandas as pd
import pytest

from src.entity_ids import assign_entity_ids, content_entity_id


@pytest.fixture
def registry():
    return pd.DataFrame(
        {
            "registered_name": ["Alpha LLC", "Beta Inc", "Gamma Co"],
            "address_line1": ["1 A ST NW", "2 B ST NE", "3 C ST SE"],
        }
    )


def _ids(df):
    return dict(zip(df["registered_name"], assign_entity_ids(df, "B")))


def test_id_is_stable_when_rows_are_added(registry):
    before = _ids(registry)
    grown = pd.concat(
        [
            registry,
            pd.DataFrame(
                {
                    "registered_name": [f"Housing {i}" for i in range(500)],
                    "address_line1": [f"{i} NEW ST NW" for i in range(500)],
                }
            ),
        ],
        ignore_index=True,
    )
    after = _ids(grown)
    assert all(after[name] == old for name, old in before.items())


def test_id_is_stable_when_rows_are_reordered(registry):
    before = _ids(registry)
    after = _ids(registry.iloc[::-1].reset_index(drop=True))
    assert after == before


def test_id_is_stable_when_an_earlier_row_is_removed(registry):
    before = _ids(registry)
    after = _ids(registry.iloc[1:].reset_index(drop=True))
    assert all(after[name] == before[name] for name in after)


def test_bulk_assignment_agrees_with_the_single_row_function(registry):
    """assign_entity_ids must not drift from content_entity_id for uncollided rows."""
    assigned = _ids(registry)
    for row in registry.itertuples(index=False):
        expected = content_entity_id("B", row.registered_name, row.address_line1)
        assert assigned[row.registered_name] == expected


def test_case_and_whitespace_drift_keeps_the_same_id():
    """Registry refreshes re-case and re-space the same record; ids must survive it."""
    assert content_entity_id("B", "Alpha LLC", "1 A ST NW") == content_entity_id(
        "B", "  alpha   llc ", "1 a  st nw"
    )


def test_different_businesses_get_different_ids():
    assert content_entity_id("B", "Alpha LLC", "1 A ST NW") != content_entity_id(
        "B", "Alpha LLC", "2 A ST NW"
    )
    assert content_entity_id("B", "Alpha LLC", "1 A ST NW") != content_entity_id(
        "B", "Alpha LLP", "1 A ST NW"
    )


def test_rows_identical_after_normalization_still_get_distinct_ids():
    """The registry really contains these — ALL-STAR TOWING "Inc." and "INC.".

    They must stay two rows with two ids: re-keying is not deduplication, and
    silently merging them would change what the eval sets measure.
    """
    df = pd.DataFrame(
        {
            "registered_name": ["ALL-STAR TOWING Inc.", "ALL-STAR TOWING INC."],
            "address_line1": ["2405 22ND ST NE", "2405 22nd ST NE"],
        }
    )
    ids = assign_entity_ids(df, "B")
    assert len(set(ids)) == 2

    # ...and the assignment must not flip when the file is reordered.
    flipped = assign_entity_ids(df.iloc[::-1].reset_index(drop=True), "B")
    assert dict(zip(df["registered_name"][::-1], flipped)) == dict(
        zip(df["registered_name"], ids)
    )


def test_prefix_is_preserved():
    """Both build scripts select rows by prefix (entity_id.str.startswith("D"))."""
    assert content_entity_id("D", "Alpha LLC", "1 A ST NW").startswith("D")
    assert content_entity_id("B", "Alpha LLC", "1 A ST NW").startswith("B")


def test_licence_ids_are_prefixed_licence_numbers():
    from src.entity_ids import licence_entity_ids
    df = pd.DataFrame({"CUSTOMERNUMBER": ["930322000018", " 400317001490 "], "_dedupe_key": ["a", "b"]})
    assert licence_entity_ids(df) == ["BL930322000018", "BL400317001490"]


def test_one_licence_at_two_premises_keeps_two_ids_whatever_the_order():
    from src.entity_ids import licence_entity_ids
    df = pd.DataFrame({"CUSTOMERNUMBER": ["7", "7"], "_dedupe_key": ["Z|2 B ST", "A|1 A ST"]})
    assert licence_entity_ids(df) == ["BL7-2", "BL7"]
    assert licence_entity_ids(df.iloc[::-1].reset_index(drop=True)) == ["BL7", "BL7-2"]
