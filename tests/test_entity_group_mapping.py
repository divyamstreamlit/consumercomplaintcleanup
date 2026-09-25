import pandas as pd
import pytest

from src.entity_group_mapping import (
    ApprovedMappingLoadWarning,
    MappingEntry,
    load_approved_mapping,
)

MAPPING_COLUMNS = [
    "source_entity_id", "canonical_entity_id", "group_id",
    "standardized_address", "source_entity_ids", "registered_names",
    "grouping_evidence", "reviewer_notes", "approved_at_build",
]


def _row(source_id, canonical_id, group_id="GRP1"):
    return {
        "source_entity_id": source_id,
        "canonical_entity_id": canonical_id,
        "group_id": group_id,
        "standardized_address": "123 MAIN ST NW, WASHINGTON, DC",
        "source_entity_ids": f"{source_id} | {canonical_id}",
        "registered_names": "Some Brand #1 | Some Brand",
        "grouping_evidence": "ordered_prefix",
        "reviewer_notes": "Same storefront",
        "approved_at_build": "2026-07-28T00:00:00",
    }


def _write_csv(path, rows, columns=MAPPING_COLUMNS):
    if not rows:
        pd.DataFrame(columns=columns).to_csv(path, index=False)
        return
    pd.DataFrame(rows)[columns].to_csv(path, index=False)


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {"entity_id": "E001", "registered_name": "Some Brand #1", "address_line1": "123 Main St NW"},
            {"entity_id": "E002", "registered_name": "Some Brand", "address_line1": "123 Main St NW"},
        ]
    )


def test_missing_file_disables_and_warns(tmp_path, reference_df):
    missing_path = str(tmp_path / "does_not_exist.csv")
    with pytest.warns(ApprovedMappingLoadWarning, match="file not found"):
        mapping = load_approved_mapping(missing_path, reference_df)
    assert mapping == {}


def test_malformed_csv_disables_and_warns(tmp_path, reference_df):
    path = tmp_path / "malformed.csv"
    # An unterminated quoted field is a genuine CSV tokenizing failure (unlike
    # a mismatched column count, which pandas' C parser tolerantly reinterprets
    # rather than rejecting) -- this reliably raises pandas.errors.ParserError.
    path.write_text(
        "source_entity_id,canonical_entity_id,group_id\n"
        'E001,"E002,GRP1\n'
        "E003,E004,GRP2\n"
    )
    with pytest.warns(ApprovedMappingLoadWarning, match="could not be parsed"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}


def test_missing_required_column_disables_and_warns(tmp_path, reference_df):
    path = tmp_path / "missing_column.csv"
    # Omit standardized_address entirely.
    columns = [c for c in MAPPING_COLUMNS if c != "standardized_address"]
    rows = [{k: v for k, v in _row("E001", "E002").items() if k in columns}]
    _write_csv(path, rows, columns=columns)
    with pytest.warns(ApprovedMappingLoadWarning, match="missing required column"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}


# The four tests below once asserted that one bad entry disabled the whole
# table. The table is now validated per entry (Step 6): a bad entry is skipped
# and named, and the good entry beside it still applies. A registry refresh
# that removed one business switched every approved group off, which is what
# cost the live feed its Iconic Plumbing rows.
GOOD = _row("E002", "E002", "GRPOK")


def test_blank_source_id_skips_only_that_entry(tmp_path, reference_df):
    path = tmp_path / "blank_source.csv"
    _write_csv(path, [_row("", "E002"), GOOD])
    with pytest.warns(ApprovedMappingLoadWarning, match="blank source_entity_id"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {"E002": MappingEntry("E002", "GRPOK")}


def test_blank_canonical_id_skips_only_that_entry(tmp_path, reference_df):
    path = tmp_path / "blank_canonical.csv"
    _write_csv(path, [_row("E001", ""), GOOD])
    with pytest.warns(ApprovedMappingLoadWarning, match="blank canonical_entity_id"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {"E002": MappingEntry("E002", "GRPOK")}


def test_duplicate_source_mapping_skips_every_conflicting_entry(tmp_path, reference_df):
    path = tmp_path / "duplicate_source.csv"
    # E001 claimed by two different rows -- ambiguous which canonical id it is
    # an alias of, so neither claim applies.
    _write_csv(path, [_row("E001", "E002", "GRP1"), _row("E001", "E001", "GRP2"), GOOD])
    with pytest.warns(ApprovedMappingLoadWarning, match="claimed by more than one active merge"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {"E002": MappingEntry("E002", "GRPOK")}


def test_canonical_id_absent_from_registry_skips_only_that_entry(tmp_path, reference_df):
    path = tmp_path / "stale_canonical.csv"
    _write_csv(path, [_row("E001", "E999"), GOOD])  # E999 not in reference_df
    with pytest.warns(ApprovedMappingLoadWarning, match="E999 absent from the registry"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {"E002": MappingEntry("E002", "GRPOK")}


def test_source_id_absent_from_registry_skips_only_that_entry(tmp_path, reference_df):
    path = tmp_path / "stale_source.csv"
    _write_csv(path, [_row("E998", "E002"), GOOD])
    with pytest.warns(ApprovedMappingLoadWarning, match="E998 absent from the registry"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {"E002": MappingEntry("E002", "GRPOK")}


@pytest.mark.parametrize("status", ["retired", "needs_reconfirmation"])
def test_an_inactive_entry_is_skipped_without_a_warning(tmp_path, reference_df, recwarn, status):
    path = tmp_path / "inactive.csv"
    columns = MAPPING_COLUMNS + ["decision", "status", "reviewer"]
    rows = [{**_row("E001", "E002"), "decision": "merge", "status": status, "reviewer": "r"},
            {**GOOD, "decision": "merge", "status": "active", "reviewer": "r"}]
    _write_csv(path, rows, columns=columns)
    assert load_approved_mapping(str(path), reference_df) == {"E002": MappingEntry("E002", "GRPOK")}
    assert len(recwarn) == 0


def test_keep_apart_is_recorded_but_never_merges(tmp_path, reference_df, recwarn):
    path = tmp_path / "keep_apart.csv"
    columns = MAPPING_COLUMNS + ["decision", "status", "reviewer"]
    _write_csv(path, [{**_row("E001", "E002"), "decision": "keep_apart", "status": "active", "reviewer": "r"}],
               columns=columns)
    assert load_approved_mapping(str(path), reference_df) == {}
    assert len(recwarn) == 0


@pytest.mark.parametrize("apart", [("E001", "E002"), ("E002", "E001")])
def test_an_active_keep_apart_vetoes_a_merge_on_the_same_pair(tmp_path, reference_df, apart):
    """A reviewer's keep_apart must win over a merge on the same pair, in either
    order; the merge is skipped and named rather than silently applied."""
    path = tmp_path / "contradiction.csv"
    columns = MAPPING_COLUMNS + ["decision", "status", "reviewer"]
    _write_csv(path, [
        {**_row("E001", "E002"), "decision": "merge", "status": "active", "reviewer": "r"},
        {**_row(*apart), "decision": "keep_apart", "status": "active", "reviewer": "r"},
    ], columns=columns)
    with pytest.warns(ApprovedMappingLoadWarning, match="contradicted by an active keep_apart"):
        assert load_approved_mapping(str(path), reference_df) == {}


def test_an_unknown_status_is_skipped_and_named(tmp_path, reference_df):
    path = tmp_path / "bad_status.csv"
    columns = MAPPING_COLUMNS + ["decision", "status", "reviewer"]
    _write_csv(path, [{**_row("E001", "E002"), "decision": "merge", "status": "maybe", "reviewer": "r"}],
               columns=columns)
    with pytest.warns(ApprovedMappingLoadWarning, match="unknown status 'maybe'"):
        assert load_approved_mapping(str(path), reference_df) == {}


def test_empty_but_well_formed_mapping_is_valid_no_warning(tmp_path, reference_df, recwarn):
    path = tmp_path / "empty.csv"
    _write_csv(path, [])
    mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}
    assert len(recwarn) == 0


def test_valid_mapping_loads_successfully(tmp_path, reference_df, recwarn):
    path = tmp_path / "valid.csv"
    rows = [
        _row("E001", "E002", "GRP1"),
        _row("E002", "E002", "GRP1"),  # canonical self-mapping row, as in the real file
    ]
    _write_csv(path, rows)
    mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {
        "E001": MappingEntry(canonical_entity_id="E002", group_id="GRP1"),
        "E002": MappingEntry(canonical_entity_id="E002", group_id="GRP1"),
    }
    assert len(recwarn) == 0


def test_real_mapping_file_loads_against_real_registry():
    """End-to-end sanity check against the actual tracked files (read-only)."""
    from src.entity_group_mapping import DEFAULT_MAPPING_PATH

    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    mapping = load_approved_mapping(DEFAULT_MAPPING_PATH, reference_df)
    assert mapping["BL70100306"] == MappingEntry(
        canonical_entity_id="BL70100309", group_id="GRP277a8c7a15ae"
    )
    assert mapping["BL910121804319"] == MappingEntry(
        canonical_entity_id="BL70101483", group_id="GRPd7bc1ae40808"
    )
