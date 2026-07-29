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


def test_blank_source_id_disables_and_warns(tmp_path, reference_df):
    path = tmp_path / "blank_source.csv"
    rows = [_row("", "E002")]
    _write_csv(path, rows)
    with pytest.warns(ApprovedMappingLoadWarning, match="blank source_entity_id"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}


def test_blank_canonical_id_disables_and_warns(tmp_path, reference_df):
    path = tmp_path / "blank_canonical.csv"
    rows = [_row("E001", "")]
    _write_csv(path, rows)
    with pytest.warns(ApprovedMappingLoadWarning, match="blank canonical_entity_id"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}


def test_duplicate_source_mapping_disables_and_warns(tmp_path, reference_df):
    path = tmp_path / "duplicate_source.csv"
    # E001 claimed by two different rows -- ambiguous which canonical id it is an alias of.
    rows = [_row("E001", "E002", "GRP1"), _row("E001", "E001", "GRP2")]
    _write_csv(path, rows)
    with pytest.warns(ApprovedMappingLoadWarning, match="duplicate source_entity_id"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}


def test_canonical_id_absent_from_registry_disables_and_warns(tmp_path, reference_df):
    path = tmp_path / "stale_canonical.csv"
    rows = [_row("E001", "E999")]  # E999 not in reference_df
    _write_csv(path, rows)
    with pytest.warns(ApprovedMappingLoadWarning, match="absent from the supplied reference registry"):
        mapping = load_approved_mapping(str(path), reference_df)
    assert mapping == {}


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
    assert mapping["Bc21643d5557e"] == MappingEntry(
        canonical_entity_id="Bd2eda04e9525", group_id="GRP277a8c7a15ae"
    )
    assert mapping["Baf6d3e21d9a7"] == MappingEntry(
        canonical_entity_id="Bfcc0473e7b66", group_id="GRPd7bc1ae40808"
    )
