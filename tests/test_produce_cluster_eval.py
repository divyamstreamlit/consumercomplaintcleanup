import csv

import pandas as pd
import pytest

from scripts import produce_cluster_eval


def _write_inputs(tmp_path, rows):
    labels = tmp_path / "labels.csv"
    reference = tmp_path / "reference.csv"
    pd.DataFrame(rows).to_csv(labels, index=False)
    pd.DataFrame(
        [
            {
                "entity_id": "B1",
                "registered_name": "COMPASS COFFEE",
                "address_line1": "1 M ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": "20001",
                "business_type": "Retail",
            }
        ]
    ).to_csv(reference, index=False)
    return labels, reference


def test_producer_preserves_label_ids_and_writes_fixed_schema(tmp_path, monkeypatch):
    labels, reference = _write_inputs(
        tmp_path,
        [
            {"row_id": "R2", "entered_name": "Second", "entered_address": "", "truth": "ignored"},
            {"row_id": "R1", "entered_name": "First", "entered_address": "1 M St NW", "truth": "ignored"},
        ],
    )
    seen = {}

    def fake_clustered(complaints, reference_df, **kwargs):
        seen["index"] = list(complaints.index)
        seen["columns"] = list(complaints.columns)
        seen["kwargs"] = kwargs
        assert list(reference_df["entity_id"]) == ["B1"]
        return complaints.assign(
            brand_cluster=["BRAND_2", "BRAND_1"],
            sub_cluster=["UNKNOWN", "LOCATION_1"],
            entity_id=[None, "B1"],
        )

    monkeypatch.setattr(produce_cluster_eval, "process_complaints_clustered", fake_clustered)
    output = tmp_path / "nested" / "clusters.csv"
    count = produce_cluster_eval.produce(
        labels,
        reference,
        output,
        mapping_path="mapping.csv",
        brand_merge_decisions_path="decisions.csv",
    )

    assert count == 2
    assert seen == {
        "index": ["R2", "R1"],
        "columns": ["entered_business_name", "entered_address"],
        "kwargs": {
            "mapping_path": "mapping.csv",
            "brand_merge_decisions_path": "decisions.csv",
        },
    }
    with output.open(newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == produce_cluster_eval.OUTPUT_COLUMNS
        assert list(reader) == [
            {"row_id": "R2", "brand_cluster": "BRAND_2", "sub_cluster": "UNKNOWN", "entity_id": ""},
            {"row_id": "R1", "brand_cluster": "BRAND_1", "sub_cluster": "LOCATION_1", "entity_id": "B1"},
        ]
    assert output.read_bytes().endswith(b"\n")


@pytest.mark.parametrize(
    "rows, message",
    [
        ([{"row_id": "", "entered_name": "A", "entered_address": ""}], "blank row_id"),
        (
            [
                {"row_id": "R1", "entered_name": "A", "entered_address": ""},
                {"row_id": "R1", "entered_name": "B", "entered_address": ""},
            ],
            "duplicate row_id",
        ),
    ],
)
def test_producer_rejects_invalid_row_ids(tmp_path, rows, message):
    labels, reference = _write_inputs(tmp_path, rows)
    with pytest.raises(ValueError, match=message):
        produce_cluster_eval.produce(labels, reference, tmp_path / "out.csv")
