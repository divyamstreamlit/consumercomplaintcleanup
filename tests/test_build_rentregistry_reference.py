"""Tests for the RentRegistry relationship adapter (docs/tasks/TASK_RR1)."""

import gzip
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from src.residential import RELATIONSHIP_COLUMNS, ResidentialIndex


_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "build_rentregistry_reference.py"
_SPEC = importlib.util.spec_from_file_location("build_rentregistry_reference", _SCRIPT)
rentregistry_builder = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rentregistry_builder)


def _registration_row(**overrides):
    row = {
        "ID": "1",
        "Status": "3",
        "Registration Expiry Date": "2027-01-01T00:00:00Z",
        "BBL MAR ID": "123456",
        "BBL Site Address": "4212 14TH ST NW",
        "Created On": "2025-11-17T18:33:19Z",
        "Populate Owner in Property Manager": "",
        "Trade name of busines": "",
        "Registration Number": "500522002773_1",
        "Owner of the Property": "John Colameco",
        "Agent Trade Name of Business": "",
        "Populate Owner in Agent": "",
        "Agent Entity Name": "Tulip Management",
        "AgentStreet Address": "1624 Q STREET NW",
        "Number of Residential Units": "4",
        "PMC Street Address": "1624 Q Street Northwest",
        "PMC Entity Name": "Tulip Management",
    }
    row.update(overrides)
    return row


def _write_csv(path: Path, rows):
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_required_column_validation_exits_and_names_missing_columns(tmp_path, capsys):
    rows = [_registration_row()]
    frame = pd.DataFrame(rows).drop(columns=["PMC Entity Name", "Agent Entity Name"])
    path = tmp_path / "registrations.csv"
    frame.to_csv(path, index=False)

    with pytest.raises(SystemExit) as excinfo:
        rentregistry_builder.build_rentregistry_reference(str(path))

    assert excinfo.value.code == 2
    message = capsys.readouterr().err
    assert "PMC Entity Name" in message
    assert "Agent Entity Name" in message


def test_three_roles_emitted_and_blank_name_yields_no_row(tmp_path):
    rows = [
        _registration_row(),
        _registration_row(
            ID="2",
            **{
                "Registration Number": "row-2",
                "Owner of the Property": "",
                "PMC Entity Name": "",
                "Agent Entity Name": "",
                "Agent Trade Name of Business": "",
            },
        ),
    ]
    path = _write_csv(tmp_path / "registrations.csv", rows)

    built, stats = rentregistry_builder.build_rentregistry_reference(str(path))

    assert stats["rows_read"] == 2
    assert stats["rows_written"] == 3
    roles = sorted(built["party_role"].tolist())
    assert roles == ["property_manager", "property_owner", "registered_agent"]


def test_registered_agent_falls_back_to_trade_name_when_entity_blank(tmp_path):
    rows = [
        _registration_row(
            **{"Agent Entity Name": "", "Agent Trade Name of Business": "Tulip Trade Name"}
        )
    ]
    path = _write_csv(tmp_path / "registrations.csv", rows)

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    agent_row = built[built["party_role"] == "registered_agent"].iloc[0]
    assert agent_row["party_name"] == "Tulip Trade Name"


def test_owner_alias_picks_up_registration_trade_name_when_it_differs(tmp_path):
    rows = [
        _registration_row(
            **{
                "Owner of the Property": "John Colameco",
                "Trade name of busines": "Colameco Rentals",
            }
        ),
        _registration_row(
            ID="2",
            **{
                "Registration Number": "reg-2",
                "Owner of the Property": "Jane Doe",
                "Trade name of busines": "Jane Doe",  # same name -> no alias
            },
        ),
    ]
    path = _write_csv(tmp_path / "registrations.csv", rows)

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    owner_rows = built[built["party_role"] == "property_owner"].set_index("party_name")
    assert json.loads(owner_rows.loc["John Colameco", "party_aliases"]) == ["Colameco Rentals"]
    assert json.loads(owner_rows.loc["Jane Doe", "party_aliases"]) == []


def test_registered_agent_column_is_filled_on_every_role_row_for_the_registration(tmp_path):
    rows = [_registration_row(**{"Agent Entity Name": "Tulip Management"})]
    path = _write_csv(tmp_path / "registrations.csv", rows)

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    assert (built["registered_agent"] == "Tulip Management").all()


def test_populate_owner_flags_do_not_change_output(tmp_path):
    # Flag set, PMC populated -> manager row still emitted from the PMC field.
    flagged_populated = _registration_row(
        ID="1",
        **{
            "Registration Number": "reg-1",
            "Populate Owner in Property Manager": "1",
            "Populate Owner in Agent": "1",
            "PMC Entity Name": "Tulip Management",
        },
    )
    # Flag set, PMC blank -> no manager row (the flag itself never populates it).
    flagged_blank = _registration_row(
        ID="2",
        **{
            "Registration Number": "reg-2",
            "Populate Owner in Property Manager": "1",
            "Populate Owner in Agent": "1",
            "PMC Entity Name": "",
            "Agent Entity Name": "",
            "Agent Trade Name of Business": "",
        },
    )
    path = _write_csv(tmp_path / "registrations.csv", [flagged_populated, flagged_blank])

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    reg1 = built[built["source_record_id"].str.startswith("RR-1-")]
    reg2 = built[built["source_record_id"].str.startswith("RR-2-")]
    assert "property_manager" in reg1["party_role"].tolist()
    assert "registered_agent" in reg1["party_role"].tolist()
    assert "property_manager" not in reg2["party_role"].tolist()
    assert "registered_agent" not in reg2["party_role"].tolist()
    # Only the owner row survives for the blank-flagged registration.
    assert reg2["party_role"].tolist() == ["property_owner"]


def test_property_id_falls_back_to_address_hash_when_mar_blank(tmp_path):
    with_mar = _registration_row(ID="1", **{"Registration Number": "reg-1", "BBL MAR ID": "999"})
    without_mar = _registration_row(
        ID="2", **{"Registration Number": "reg-2", "BBL MAR ID": "", "BBL Site Address": "1 X ST NW"}
    )
    path = _write_csv(tmp_path / "registrations.csv", [with_mar, without_mar])

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    prop_with_mar = built[built["source_record_id"].str.startswith("RR-1-")]["property_id"].iloc[0]
    prop_without_mar = built[built["source_record_id"].str.startswith("RR-2-")]["property_id"].iloc[0]
    assert prop_with_mar == "mar:999"
    assert prop_without_mar.startswith("address:")


def test_case_variant_names_collapse_to_the_same_party_id(tmp_path):
    row_one = _registration_row(
        ID="1", **{"Registration Number": "reg-1", "PMC Entity Name": "BMG LAUREL LLC"}
    )
    row_two = _registration_row(
        ID="2", **{"Registration Number": "reg-2", "PMC Entity Name": "BMG Laurel LLC"}
    )
    path = _write_csv(tmp_path / "registrations.csv", [row_one, row_two])

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    managers = built[built["party_role"] == "property_manager"]
    assert managers["party_id"].nunique() == 1


def test_output_has_exactly_relationship_columns_in_order(tmp_path):
    path = _write_csv(tmp_path / "registrations.csv", [_registration_row()])

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    assert list(built.columns) == list(RELATIONSHIP_COLUMNS)


def test_rebuild_twice_is_byte_identical(tmp_path):
    input_path = _write_csv(
        tmp_path / "registrations_2026-09-01T18-00-00-473Z.csv",
        [_registration_row(), _registration_row(ID="2", **{"Registration Number": "reg-2"})],
    )
    output_path = tmp_path / "out.csv.gz"

    built_one, _ = rentregistry_builder.build_rentregistry_reference(str(input_path))
    built_one.to_csv(output_path, index=False, compression={"method": "gzip", "mtime": 0})
    first_bytes = output_path.read_bytes()

    built_two, _ = rentregistry_builder.build_rentregistry_reference(str(input_path))
    built_two.to_csv(output_path, index=False, compression={"method": "gzip", "mtime": 0})
    second_bytes = output_path.read_bytes()

    assert first_bytes == second_bytes


def test_retrieved_at_is_parsed_from_input_filename_deterministically(tmp_path):
    path = _write_csv(
        tmp_path / "registrations_2026-09-01T18-00-00-473Z.csv", [_registration_row()]
    )

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    assert built["retrieved_at"].unique().tolist() == ["2026-09-01"]


def test_emitted_frame_is_accepted_by_residential_index_and_looked_up(tmp_path):
    path = _write_csv(tmp_path / "registrations.csv", [_registration_row()])

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    index = ResidentialIndex.from_dataframe(built)
    candidates = index.lookup(mar_id="123456", name="Tulip Management")
    assert candidates
    assert any(candidate.party_role == "property_manager" for candidate in candidates)


def test_source_record_id_is_unique_when_registrations_share_a_number(tmp_path):
    """One registration number can cover several properties.

    MEASURED on the real export: `Registration Number` collides on 160 of
    19,936 rows while `ID` is unique. Keying `source_record_id` on the
    registration number produced 280 colliding ids, 54 of which spanned more
    than one property -- two different parties sharing one id breaks the
    reviewer's trace back to a single source row. The builder therefore keys
    on `ID` and falls back to the registration number only if `ID` is blank.
    """
    shared_one = _registration_row(
        ID="101",
        **{
            "Registration Number": "shared-1",
            "BBL MAR ID": "81593",
            "Owner of the Property": "Kevin O'Malley",
            "Agent Entity Name": "CIH UPLANDS LIMITED PARTNERSHIP",
        },
    )
    shared_two = _registration_row(
        ID="102",
        **{
            "Registration Number": "shared-1",
            "BBL MAR ID": "81593",
            "Owner of the Property": "Kevin O'Malley",
            "Agent Entity Name": "CORPORATION SERVICE COMPANY",
        },
    )
    path = _write_csv(tmp_path / "registrations.csv", [shared_one, shared_two])

    built, _stats = rentregistry_builder.build_rentregistry_reference(str(path))

    assert built["source_record_id"].is_unique
    agents = built[built["party_role"] == "registered_agent"]
    assert sorted(agents["source_record_id"]) == [
        "RR-101-registered_agent",
        "RR-102-registered_agent",
    ]
    assert agents["party_name"].nunique() == 2
