"""Tests for the bounded, non-resolver residential BBL builder."""

import importlib.util
import json
from pathlib import Path

import pandas as pd


_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "build_residential_reference.py"
_SPEC = importlib.util.spec_from_file_location("build_residential_reference", _SCRIPT)
residential_builder = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(residential_builder)


def _bbl_row(**overrides):
    row = {
        "CUSTOMERNUMBER": "CUST-1",
        "GLOBALID": "{license-1}",
        "LICENSESTATUS": "Active",
        "LICENSETYPE": "Business License",
        "LICENSESUBTYPE": "Housing: Residential",
        "PREMISEADDRESS": "101 Main St NW, Apt 2, Washington, DC, 20001-1234",
        "ENTITYNAME": "Acme Property LLC",
        "ENTITYTRADENAME": "Acme Homes",
        "ENTITYTYPE": "Limited Liability Company",
        "BUSINESSOWNERFIRSTNAME": "Ada",
        "BUSINESSOWNERMIDDLENAME": "M.",
        "BUSINESSOWNERLASTNAME": "Owner",
        "BUSINESSOWNERADDRESS": "PO Box 1, Washington, DC 20001",
        "BILLINGENTITY": "Acme Billing LLC",
        "BILLINGADDRESS": "PO Box 2, Washington, DC 20002",
        "AGENTENTITY": "Registered Agent LLC",
        "AGENTFIRSTNAME": "Ignored",
        "AGENTLASTNAME": "Person",
        "MAR_ID": "123456",
        "SSL": "0001 0002 0003",
        "LICENSESTARTDATE": "2025/01/01",
        "LICENSEENDDATE": "2027/01/01",
        "DATAREFRESHEDON": "2026/07/22",
    }
    row.update(overrides)
    # Activity now drives selection; keep these existing scenarios equivalent.
    row["BUSINESSACTIVITY"] = overrides.get("BUSINESSACTIVITY", {
        "Housing: Residential": "Apartment", "Housing: Transient": "Hotel",
    }.get(row["LICENSESUBTYPE"], "General Business"))
    return row


def _write_csv(path: Path, rows):
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_filters_to_active_business_housing_licenses_and_parses_structured_premise(tmp_path):
    """source_record_id is keyed on the licence number, not GLOBALID: DC GIS
    remints GLOBALID on every publication, so a GLOBALID-keyed record could not
    be traced across refreshes. Both surviving rows share CUST-1 here, so each
    also carries a digest that tells them apart."""
    bbl = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(),
            _bbl_row(GLOBALID="{inactive}", LICENSESTATUS="Inactive"),
            _bbl_row(GLOBALID="{retail}", LICENSESUBTYPE="General Business"),
            _bbl_row(GLOBALID="{personal}", LICENSETYPE="Individual License"),
            _bbl_row(GLOBALID="{transient}", LICENSESUBTYPE="Housing: Transient"),
        ],
    )

    built, stats = residential_builder.build_residential_reference(bbl)

    assert list(built.columns) == residential_builder.OUTPUT_COLUMNS
    assert len(built) == 2
    first = built.iloc[0]
    assert first["premise_address"] == "101 Main St NW, Apt 2"
    assert first["city"] == "Washington"
    assert first["state"] == "DC"
    assert first["zip"] == "20001"
    assert first["source_record_id"].startswith("bbl:CUST-1:")
    assert "{license-1}" not in set(built["source_record_id"])
    assert built["source_record_id"].is_unique
    assert stats["active_housing_license_rows"] == 2


def test_name_fallback_order_and_aliases_are_conservative_json(tmp_path):
    bbl = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(ENTITYNAME="", BILLINGENTITY="Billing First LLC"),
            _bbl_row(
                GLOBALID="{owner-fallback}",
                ENTITYNAME="",
                BILLINGENTITY="",
                BUSINESSOWNERFIRSTNAME="Ada",
                BUSINESSOWNERMIDDLENAME="M.",
                BUSINESSOWNERLASTNAME="Owner",
            ),
            _bbl_row(
                GLOBALID="{trade-fallback}",
                ENTITYNAME="",
                BILLINGENTITY="",
                BUSINESSOWNERFIRSTNAME="",
                BUSINESSOWNERMIDDLENAME="",
                BUSINESSOWNERLASTNAME="",
                ENTITYTRADENAME="Last Resort Trade Name",
            ),
            _bbl_row(
                GLOBALID="{no-party}",
                ENTITYNAME="",
                BILLINGENTITY="",
                BUSINESSOWNERFIRSTNAME="",
                BUSINESSOWNERMIDDLENAME="",
                BUSINESSOWNERLASTNAME="",
                ENTITYTRADENAME="",
            ),
        ],
    )

    built, stats = residential_builder.build_residential_reference(bbl)

    assert built["party_name"].tolist() == ["Billing First LLC", "Ada M. Owner", "Last Resort Trade Name"]
    assert json.loads(built.iloc[0]["party_aliases"]) == ["Acme Homes", "Ada M. Owner"]
    assert json.loads(built.iloc[1]["party_aliases"]) == ["Acme Homes"]
    assert json.loads(built.iloc[2]["party_aliases"]) == []
    assert stats["missing_published_party_names"] == 1


def test_only_unique_exact_corporate_legal_name_match_sets_corporate_party_id(tmp_path):
    bbl = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(ENTITYNAME="Unique Company, LLC"),
            _bbl_row(GLOBALID="{ambiguous}", ENTITYNAME="Ambiguous Company LLC"),
            _bbl_row(GLOBALID="{no-fuzzy}", ENTITYNAME="Near Match Company LLC"),
        ],
    )
    corporate = _write_csv(
        tmp_path / "corporate.csv",
        [
            {"BUSINESS_NAME": "UNIQUE COMPANY LLC", "FILE_NUMBER": "C-1"},
            {"BUSINESS_NAME": "Ambiguous Company LLC", "FILE_NUMBER": "C-2"},
            {"BUSINESS_NAME": "Ambiguous Company LLC", "FILE_NUMBER": "C-3"},
            {"BUSINESS_NAME": "Near Match Companies LLC", "FILE_NUMBER": "C-4"},
        ],
    )

    built, _stats = residential_builder.build_residential_reference(bbl, corporate)

    assert built["party_id"].tolist()[0] == "dc-corp:C-1"
    assert built["corporate_file_number"].tolist()[0] == "C-1"
    assert built["corporate_file_number"].tolist()[1:] == ["", ""]
    assert all(value.startswith("bbl-party:") for value in built["party_id"].tolist()[1:])


def test_ids_are_stable_and_no_registered_agent_or_address_shell_collapse(tmp_path):
    first = _bbl_row(ENTITYNAME="First Shell LLC", MAR_ID="", SSL="", BILLINGADDRESS="Shared PO Box")
    second = _bbl_row(
        GLOBALID="{license-2}",
        ENTITYNAME="Second Shell LLC",
        PREMISEADDRESS="202 Other St SE, Washington, DC, 20002",
        MAR_ID="",
        SSL="",
        BILLINGADDRESS="Shared PO Box",
    )
    bbl = _write_csv(tmp_path / "bbl.csv", [first, second])

    one, _stats = residential_builder.build_residential_reference(bbl)
    two, _stats = residential_builder.build_residential_reference(bbl)

    assert one[["property_id", "party_id"]].equals(two[["property_id", "party_id"]])
    assert one["property_id"].tolist()[0].startswith("address:")
    assert one["party_id"].nunique() == 2
    assert one["control_group_id"].tolist() == ["", ""]
    assert one["registered_agent"].tolist() == ["Registered Agent LLC", "Registered Agent LLC"]
    assert one["party_role"].tolist() == ["housing_licensee", "housing_licensee"]


def test_property_id_prefers_mar_then_ssl_and_preserves_source_fields(tmp_path):
    bbl = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(MAR_ID="123", SSL="ssl-1"),
            _bbl_row(GLOBALID="{ssl}", MAR_ID="", SSL="ssl-2"),
        ],
    )

    built, _stats = residential_builder.build_residential_reference(bbl)

    assert built["property_id"].tolist() == ["mar:123", "ssl:ssl-2"]
    row = built.iloc[0]
    assert row["valid_from"] == "2025/01/01"
    assert row["valid_to"] == "2027/01/01"
    assert row["retrieved_at"] == "2026/07/22"
    assert row["evidence_tier"] == "strong"
    assert row["mailing_address"] == "PO Box 2, Washington, DC 20002"


def test_trailing_punctuation_after_a_zip_keeps_the_row(tmp_path):
    """A bare trailing hyphen is punctuation, not a malformed zip.

    MEASURED 2026-09-05: the previous strict `^(\\d{5})(?:-\\d{4})?$` dropped 14
    active housing rows on this shape alone, taking 13 properties out of the
    built index -- 8 of them the Columbia Heights Village Apartments buildings
    at 1300-1311 Columbia Rd NW.

    Only the first row is behaviour this change adds. The trailing space is
    stripped before the zip is read and the `-1234` is the rule's own optional
    plus-four, so rows two and three parsed before it too; they are pinned here
    to say that widening the rule did not disturb them.
    """
    bbl = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(PREMISEADDRESS="1311 COLUMBIA RD NW, WASHINGTON, DC, 20009-"),
            _bbl_row(GLOBALID="{spaced}", PREMISEADDRESS="66 Q ST NW, WASHINGTON, DC, 20009 "),
            _bbl_row(GLOBALID="{plus-four}", PREMISEADDRESS="2802 OLIVE ST NW, WASHINGTON, DC, 20007-1234"),
        ],
    )

    built, stats = residential_builder.build_residential_reference(bbl)

    assert built["zip"].tolist() == ["20009", "20009", "20007"]
    assert built["premise_address"].tolist() == [
        "1311 COLUMBIA RD NW",
        "66 Q ST NW",
        "2802 OLIVE ST NW",
    ]
    assert stats["unparseable_premise_addresses"] == 0


def test_a_zip_that_is_not_five_digits_is_still_dropped_not_truncated(tmp_path):
    """Tolerating punctuation must not become tolerating a wrong zip.

    `scripts/build_reference_from_bbl.py` used to match `^\\d{5}` unanchored and
    so read `200019` as `20001`, which is a guess. **Superseded 2026-09-05,
    scoreboard row 57:** that builder now uses this same anchored rule, so the
    divergence this docstring described is closed and the sentence is kept only
    to say what it was. This builder refuses both that string and a second
    number after the zip (`20152 349`, one real row).
    """
    bbl = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(PREMISEADDRESS="3728 FRANKLIN D ROOSEVELT PL NE, WASHINGTON, DC, 200019"),
            _bbl_row(GLOBALID="{second-number}", PREMISEADDRESS="101 Main St NW, Washington, DC, 20152 349"),
            _bbl_row(GLOBALID="{short}", PREMISEADDRESS="101 Main St NW, Washington, DC, 200"),
            _bbl_row(GLOBALID="{empty}", PREMISEADDRESS="101 Main St NW, Washington, DC, "),
        ],
    )

    built, stats = residential_builder.build_residential_reference(bbl)

    assert built.empty
    assert stats["unparseable_premise_addresses"] == 4


def test_missing_contact_columns_report_loss_and_keep_remaining_sources(tmp_path):
    """September lacks two contact sources; never silently discard that fact."""
    import pytest

    rows = [_bbl_row(ENTITYNAME=""), _bbl_row(BILLINGADDRESS="", GLOBALID="{second}")]
    for row in rows:
        del row["BILLINGENTITY"]
        del row["BUSINESSOWNERADDRESS"]
    bbl = _write_csv(tmp_path / "bbl.csv", rows)
    with pytest.warns(UserWarning, match="BILLINGENTITY.*BUSINESSOWNERADDRESS"):
        built, stats = residential_builder.build_residential_reference(bbl)
    assert stats["unavailable_contact_fields"] == ["BILLINGENTITY", "BUSINESSOWNERADDRESS"]
    assert stats["relationships_without_mailing_address"] == 1
    assert built.party_name.tolist() == ["Ada M. Owner", "Acme Property LLC"]
    assert built.mailing_address.tolist() == ["PO Box 2, Washington, DC 20002", ""]
    assert all("Acme Billing LLC" not in aliases for aliases in built.party_aliases)
    assert built.party_role.tolist() == ["housing_licensee", "housing_licensee"]


def test_legacy_contact_fallbacks_remain_available(tmp_path):
    """Old-code passing control: July billing name and owner address survive."""
    bbl = _write_csv(tmp_path / "bbl.csv", [_bbl_row(ENTITYNAME="", BILLINGADDRESS="")])
    built, _ = residential_builder.build_residential_reference(bbl)
    assert built.iloc[0].party_name == "Acme Billing LLC"
    assert built.iloc[0].mailing_address == "PO Box 1, Washington, DC 20001"
