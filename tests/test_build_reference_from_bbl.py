"""Regression tests for scripts/build_reference_from_bbl.py.

Covers the 2026-09-05 defect: incoming BBL rows were deduped against existing
D##### (DSLBD) rows only, never against the B##### rows a prior run already
merged in. Because `entity_id` is content-derived (src/entity_ids.py), a
re-run didn't renumber anything -- it silently re-added every storefront
already added, as an exact clone sharing the earlier row's id. MEASURED
against the real registry + BBL export before the fix: final_row_count
34,125, distinct entity_id 18,048, 16,077 exact full-row duplicates.
"""

import importlib.util
from pathlib import Path

import pandas as pd


_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "build_reference_from_bbl.py"
_SPEC = importlib.util.spec_from_file_location("build_reference_from_bbl", _SCRIPT)
bbl_builder = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bbl_builder)


def _bbl_row(**overrides):
    row = {
        "LICENSESTATUS": "Active",
        "LICENSETYPE": "Business License",
        "LICENSESUBTYPE": "General Business",
        "PREMISEADDRESS": "3235 M ST NW, Washington, DC, 20007",
        "ENTITYNAME": "Some Legal Name LLC",
        "ENTITYTRADENAME": "Some Trade Name",
    }
    row.update(overrides)
    return row


def _write_csv(path: Path, rows):
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _write_reference(path: Path, rows):
    pd.DataFrame(
        rows,
        columns=["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"],
    ).to_csv(path, index=False)
    return path


def test_rebuilding_twice_from_the_same_bbl_export_does_not_duplicate_b_rows(tmp_path, monkeypatch):
    """The point of the fix: a second run must be idempotent.

    Before the fix, `bbl_new` was only filtered against D-row dedupe keys, so
    every B row added by run 1 was re-added as an exact clone (sharing its
    content-derived id) on run 2.
    """
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(),
            _bbl_row(ENTITYTRADENAME="Second Storefront", PREMISEADDRESS="100 K ST NW, Washington, DC, 20001"),
        ],
    )
    reference_path = _write_reference(tmp_path / "reference.csv", [])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    first_merged, first_stats = bbl_builder.build_reference(str(bbl_path))
    assert first_stats["new_b_rows"] == 2
    first_merged.to_csv(reference_path, index=False)

    second_merged, second_stats = bbl_builder.build_reference(str(bbl_path))

    assert len(second_merged) == len(first_merged)
    assert second_stats["new_b_rows"] == 0
    assert second_merged["entity_id"].duplicated().sum() == 0


def test_a_genuinely_new_storefront_is_still_added_on_a_second_run(tmp_path, monkeypatch):
    """Anti-inertness guard: the fix must reject duplicates, not everything."""
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [_bbl_row()],
    )
    reference_path = _write_reference(tmp_path / "reference.csv", [])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    first_merged, first_stats = bbl_builder.build_reference(str(bbl_path))
    assert first_stats["new_b_rows"] == 1
    first_merged.to_csv(reference_path, index=False)

    bbl_path_two = _write_csv(
        tmp_path / "bbl_two.csv",
        [
            _bbl_row(),
            _bbl_row(ENTITYTRADENAME="Brand New Shop", PREMISEADDRESS="500 7TH ST NW, Washington, DC, 20004"),
        ],
    )
    second_merged, second_stats = bbl_builder.build_reference(str(bbl_path_two))

    assert second_stats["new_b_rows"] == 1
    assert len(second_merged) == len(first_merged) + 1
    assert "Brand New Shop" in second_merged["registered_name"].tolist()
    assert second_merged["entity_id"].duplicated().sum() == 0


def test_dslbd_and_existing_b_skips_are_counted_separately_and_not_double_counted(tmp_path, monkeypatch):
    """DSLBD near-duplicate skip behaviour must survive the fix untouched.

    A BBL row near-duplicating a D row is skipped and the D row is left
    untouched; a BBL row near-duplicating an existing B row is skipped under a
    separate stat; and a row matching both counts toward exactly one of the
    two stats, never both.
    """
    d_row = (
        "D00001",
        "Annies Hardware, LLC",
        "3405 8TH STREET NE",
        "Washington",
        "DC",
        "20017",
        "Retail",
    )
    reference_path = _write_reference(tmp_path / "reference.csv", [d_row])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [
            # Near-duplicate of the D row above (same normalized name+address).
            _bbl_row(
                ENTITYNAME="Annies Hardware",
                ENTITYTRADENAME="",
                PREMISEADDRESS="3405 8TH ST NE, Washington, DC, 20017",
            ),
            # A genuinely new storefront, unrelated to the D row.
            _bbl_row(ENTITYTRADENAME="Unrelated Shop", PREMISEADDRESS="900 F ST NW, Washington, DC, 20004"),
        ],
    )

    merged, stats = bbl_builder.build_reference(str(bbl_path))

    assert stats["skipped_dslbd_duplicates"] == 1
    assert stats["skipped_existing_b_duplicates"] == 0
    assert stats["new_b_rows"] == 1
    d_rows_after = merged[merged["entity_id"] == "D00001"]
    assert len(d_rows_after) == 1
    assert d_rows_after.iloc[0]["registered_name"] == "Annies Hardware, LLC"

    # Second run against the same reference (now containing the new B row and
    # the untouched D row): the same BBL export should skip both rows, one
    # under each stat, with no double-count.
    merged.to_csv(reference_path, index=False)
    second_merged, second_stats = bbl_builder.build_reference(str(bbl_path))

    assert second_stats["skipped_dslbd_duplicates"] == 1
    assert second_stats["skipped_existing_b_duplicates"] == 1
    assert second_stats["new_b_rows"] == 0
    assert len(second_merged) == len(merged)
