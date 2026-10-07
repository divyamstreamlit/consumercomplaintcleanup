import pandas as pd

from src.registry_dedup import drop_bbl_duplicates_of_dslbd


def _registry(rows):
    return pd.DataFrame(rows, columns=["entity_id", "registered_name", "address_line1"])


def test_bbl_copy_of_dslbd_row_is_dropped_and_dslbd_survives():
    reg = _registry([
        ("Dabc", "Annie's Hardware, LLC", "3405 8th Street NE"),
        ("BL1", "ANNIE'S HARDWARE", "3405 8TH ST NE"),
    ])
    kept, report = drop_bbl_duplicates_of_dslbd(reg)
    assert list(kept["entity_id"]) == ["Dabc"]
    assert report.loc[0, "dropped_entity_id"] == "BL1"
    assert report.loc[0, "survivor_entity_id"] == "Dabc"


def test_different_quadrant_is_not_a_duplicate():
    reg = _registry([
        ("Dabc", "Annie's Hardware", "3405 8th St NE"),
        ("BL1", "Annie's Hardware", "3405 8th St NW"),
    ])
    kept, report = drop_bbl_duplicates_of_dslbd(reg)
    assert len(kept) == 2 and report.empty


def test_two_bbl_rows_are_never_deduped_against_each_other():
    reg = _registry([
        ("BL1", "Annie's Hardware", "3405 8th St NE"),
        ("BL2", "Annie's Hardware", "3405 8th St NE"),
    ])
    kept, report = drop_bbl_duplicates_of_dslbd(reg)
    assert len(kept) == 2 and report.empty
