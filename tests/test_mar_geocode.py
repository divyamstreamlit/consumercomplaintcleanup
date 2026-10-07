"""Step 7: offline MAR geocoding, the generic layer snapshot, OTR owners and
condo buildings. No test touches the network or data/raw."""

import dataclasses

import pandas as pd
import pytest

from scripts.build_otr_owner_reference import build_otr_owner_reference
from scripts.build_residential_reference import _source_record_id
from src import registry_snapshot as rs
from src.mar_geocode import MarGeocoder, fill_property_ids
from src.residential import RELATIONSHIP_COLUMNS, ResidentialIndex
from tests.test_registry_snapshot import LAYER, FakeLayer, _client

MAR_COLUMNS = ["MAR_ID", "ADDRESS", "ADDRESS_NUMBER", "ADDRESS_NUMBER_SUFFIX", "STREET_NAME",
               "STREET_TYPE", "QUADRANT", "ZIPCODE", "SSL", "HAS_CONDO", "STATUS"]


def _point(mar_id, number, street, street_type, quadrant, ssl="", condo="N", status="ACTIVE", suffix=""):
    return {"MAR_ID": f"{mar_id}.0", "ADDRESS": f"{number}{suffix} {street} {street_type} {quadrant}",
            "ADDRESS_NUMBER": f"{number}.0", "ADDRESS_NUMBER_SUFFIX": suffix, "STREET_NAME": street,
            "STREET_TYPE": street_type, "QUADRANT": quadrant, "ZIPCODE": "20020.0", "SSL": ssl,
            "HAS_CONDO": condo, "STATUS": status}


MAR = pd.DataFrame([
    _point(289471, 2835, "GAINESVILLE", "STREET", "SE", ssl="5729    0069", condo="Y"),
    _point(42192, 301, "MASSACHUSETTS", "AVENUE", "NE", ssl="0782    0020"),
    _point(100, 1010, "MASSACHUSETTS", "AVENUE", "NW"),
    _point(101, 1010, "MASSACHUSETTS", "AVENUE", "NE"),
    _point(200, 1708, "T", "STREET", "SE", ssl="5800    0001"),
    _point(300, 50, "NORTH CAPITOL", "STREET", "NW"),
    _point(301, 50, "NORTH CAPITOL", "STREET", "NW", status="RETIRED"),
], columns=MAR_COLUMNS)


@pytest.fixture(scope="module")
def geocoder():
    return MarGeocoder(MAR, "snap-mar")


@pytest.mark.parametrize("address, mar_id, method", [
    ("2835 Gainesville St SE", "289471", "exact"),
    ("2835 Gainesville St SE, Unit 304", "289471", "exact"),   # the unit is dropped
    ("2835 Gainesville St SE304", "289471", "exact"),          # glued unit
    ("2835 GAINESVILLE STREET SE", "289471", "exact"),
    ("301 Mass Ave NE", "42192", "exact"),                     # abbreviated street name
    ("2835 Gainesville SE", "289471", "no_type"),
    ("301 Massachusetts Ave", "42192", "no_quadrant"),         # one MAR point fits
    ("1708 1710 T St SE", "200", "range"),
    ("1706-1708 T St SE", "200", "range"),
    ("50 N Capitol St NW", "300", "exact"),                    # ACTIVE preferred
])
def test_geocode_hits(geocoder, address, mar_id, method):
    result = geocoder.geocode(address)
    assert (result.point.mar_id if result.point else None, result.method) == (mar_id, method)


@pytest.mark.parametrize("address, method", [
    ("1010 Massachusetts Ave", "ambiguous"),  # NE and NW both exist: never guess
    ("2309 Gainesville St SE", "not_found"),
    ("", "unparsed"),
    ("Giant Food", "unparsed"),
])
def test_geocode_misses_are_reported_not_guessed(geocoder, address, method):
    result = geocoder.geocode(address)
    assert result.point is None and result.method == method


def test_ssl_keeps_otrs_twelve_character_layout(geocoder):
    assert geocoder.geocode("2835 Gainesville St SE").point.ssl == "5729    0069"


def _relationship(**values):
    row = {column: "" for column in RELATIONSHIP_COLUMNS}
    row.update({"party_id": "p", "party_name": "P", "party_role": "housing_licensee", "source": "t"})
    row.update(values)
    return row


def test_fill_property_ids_fills_only_rows_without_a_source_mar_id(geocoder):
    frame = pd.DataFrame([
        _relationship(property_id="address:abc", premise_address="2835 GAINESVILLE ST SE, UNIT 2"),
        _relationship(property_id="mar:999", mar_id="999", ssl="X", premise_address="301 MASSACHUSETTS AVE NE"),
        _relationship(property_id="address:def", premise_address="9999 NOWHERE AVE SE"),
    ])
    filled, stats = fill_property_ids(frame, geocoder)
    assert list(filled.property_id) == ["mar:289471", "mar:999", "address:def"]
    assert list(filled.ssl) == ["5729    0069", "X", ""]
    assert (stats["rows_without_mar_id_before"], stats["rows_without_mar_id_after"]) == (2, 1)


# ------------------------------------------------------------ generic snapshot

def test_generic_layer_snapshot_validates_expected_fields_and_count(tmp_path):
    source = rs.LayerSource(name="points", layer_url=LAYER, expected_fields=("OBJECTID", "MAR_ID"),
                            key="MAR_ID", agency="test", dataset="points")
    fields = [{"name": n, "type": "esriFieldTypeString"} for n in ("OBJECTID", "MAR_ID")]
    layer = FakeLayer([{"OBJECTID": i, "MAR_ID": str(i % 4)} for i in range(1, 8)], fields=fields)
    snapshot_id, manifest = rs.fetch_layer_candidate(_client(layer), source, str(tmp_path))
    assert manifest["validation"]["passed"] and manifest["validation"]["row_count"] == 7
    assert any("duplicate MAR_ID" in w for w in manifest["validation"]["warnings"])
    rs.adopt(str(tmp_path), "points", snapshot_id, actor="test")
    assert rs.current_snapshot(str(tmp_path), "points") == snapshot_id


def test_generic_layer_snapshot_blocks_schema_drift(tmp_path):
    source = rs.LayerSource(name="points", layer_url=LAYER, expected_fields=("OBJECTID", "MAR_ID", "SSL"),
                            key="MAR_ID", agency="test", dataset="points")
    fields = [{"name": n, "type": "esriFieldTypeString"} for n in ("OBJECTID", "MAR_ID")]
    layer = FakeLayer([{"OBJECTID": 1, "MAR_ID": "1"}], fields=fields)
    snapshot_id, manifest = rs.fetch_layer_candidate(_client(layer), source, str(tmp_path))
    assert not manifest["validation"]["passed"]
    with pytest.raises(rs.SnapshotError):
        rs.adopt(str(tmp_path), "points", snapshot_id, actor="test")


# ------------------------------------------------------------ OTR owners, condos

ITSPE = pd.DataFrame([
    # Two condo units and a parking space in the Gainesville building.
    {"SSL": "5729    2076", "PREMISEADD": "2835 GAINESVILLE ST SE # 304 WASHINGTON DC 20020", "UNITNUMBER": "304",
     "OWNERNAME": "ADAMS, EARL R", "SALEDATE": "2014/08/06 04:00:00+00", "USECODE": "016"},
    {"SSL": "5729    2065", "PREMISEADD": "2835 GAINESVILLE ST SE # 101 WASHINGTON DC 20020", "UNITNUMBER": "101",
     "OWNERNAME": "NIJJAR, PARMJIT", "SALEDATE": "2018/10/23 04:00:00+00", "USECODE": "016"},
    {"SSL": "5729    2090", "PREMISEADD": "2835 GAINESVILLE ST SE # P-1 WASHINGTON DC 20020", "UNITNUMBER": "P-1",
     "OWNERNAME": "PARKER, PAT", "SALEDATE": "", "USECODE": "018"},
    # A row house on a lot with one MAR point, and a store.
    {"SSL": "5800    0001", "PREMISEADD": "1708 T ST SE WASHINGTON DC 20020-1234", "UNITNUMBER": "",
     "OWNERNAME": "HOMEOWNER, H", "SALEDATE": "", "DEEDDATE": "2001/07/30 04:00:00+00", "USECODE": "011"},
    {"SSL": "0782    0020", "PREMISEADD": "301 MASSACHUSETTS AVE NE WASHINGTON DC 20002", "UNITNUMBER": "",
     "OWNERNAME": "NUR INTERNATIONAL INC", "SALEDATE": "", "USECODE": "042"},
]).reindex(columns=["SSL", "PREMISEADD", "UNITNUMBER", "OWNERNAME", "OWNNAME2", "CAREOFNAME", "ADDRESS1",
                    "ADDRESS2", "CITYSTZIP", "SALEDATE", "DEEDDATE", "EXTRACTDAT", "USECODE"]).fillna("")
CONDO = pd.DataFrame([
    {"SSL": "5729    2076", "UNITNUM": "304", "MARUNITNUM": "304", "MAR_ID": "289471.0"},
    {"SSL": "5729    2065", "UNITNUM": "101", "MARUNITNUM": "101", "MAR_ID": "289471.0"},
    {"SSL": "5729    2090", "UNITNUM": "P-1", "MARUNITNUM": "", "MAR_ID": "289471.0"},
])


@pytest.fixture(scope="module")
def owners():
    return build_otr_owner_reference(ITSPE, CONDO, MAR.astype(str))


def test_condo_units_hang_on_the_building_and_stores_are_left_out(owners):
    frame, stats = owners
    by_ssl = frame.set_index("ssl")
    assert set(by_ssl.index) == {"5729    2076", "5729    2065", "5800    0001"}
    assert by_ssl.loc["5729    2076", ["property_id", "party_role", "premise_address", "valid_from"]].tolist() == [
        "mar:289471", "unit_owner", "2835 GAINESVILLE ST SE # 304", "2014-08-06"]
    assert by_ssl.loc["5800    0001", ["property_id", "party_role", "valid_from", "zip"]].tolist() == [
        "mar:200", "owner", "2001-07-30", "20020"]
    assert stats["not_housing"] == 2  # the store and the parking space


def test_a_condo_building_lists_its_parties_first_and_unit_owners_beneath(owners, geocoder):
    frame, _ = owners
    licensee = _relationship(property_id="mar:289471", mar_id="289471", premise_address="2835 GAINESVILLE ST SE",
                             party_id="bbl-1", party_name="ZZZ Management", party_role="housing_licensee")
    index = ResidentialIndex(pd.concat([frame, pd.DataFrame([licensee])], ignore_index=True), geocoder=geocoder)
    found = index.lookup(address="2835 Gainesville St SE, Unit 304", name="Adams")
    assert {c.property_id for c in found} == {"mar:289471"}
    assert [c.party_role for c in found] == ["housing_licensee", "unit_owner", "unit_owner"]
    assert found[1].party_name == "ADAMS, EARL R"  # the named unit owner leads the unit owners


def test_geocoder_finds_a_property_whose_address_key_misses(geocoder):
    relationship = _relationship(property_id="mar:42192", mar_id="42192", premise_address="301 MASS AVENUE NORTHEAST")
    without = ResidentialIndex(pd.DataFrame([relationship]))
    with_geocoder = ResidentialIndex(pd.DataFrame([relationship]), geocoder=geocoder)
    assert without.lookup(address="301 Massachusetts Ave") == []
    assert [c.property_id for c in with_geocoder.lookup(address="301 Massachusetts Ave")] == ["mar:42192"]


# ------------------------------------------------------------ source_record_id

def test_source_record_id_survives_a_republication():
    row = pd.Series({"CUSTOMERNUMBER": "500525003550", "GLOBALID": "{A}", "OBJECTID": "1",
                     "PREMISEADDRESS": "922 24TH ST NW"})
    republished = row.copy()
    republished["GLOBALID"], republished["OBJECTID"] = "{B}", "99"
    assert _source_record_id(row, 1) == _source_record_id(republished, 7) == "bbl:500525003550"


def test_a_repeated_licence_is_told_apart_by_premise_and_owner():
    base = {"CUSTOMERNUMBER": "L1", "PREMISEADDRESS": "922 24TH ST NW"}
    one = pd.Series({**base, "BUSINESSOWNERFIRSTNAME": "Isis", "BUSINESSOWNERLASTNAME": "Cooper"})
    two = pd.Series({**base, "BUSINESSOWNERFIRSTNAME": "", "BUSINESSOWNERLASTNAME": ""})
    ids = {_source_record_id(r, 1, frozenset({"L1"})) for r in (one, two)}
    assert len(ids) == 2 and all(i.startswith("bbl:L1:") for i in ids)


def test_dslbd_snapshot_feeds_the_dslbd_builder(tmp_path):
    """The CBE layer's snapshot is a drop-in for the portal CSV the builder reads."""
    from scripts.build_reference_from_dslbd import load_dslbd_rows

    names = ("OBJECTID", "CERTIFICATIONNUMBER", "BUSINESSNAME", "ADDRESS", "EXPIRATIONDATE", "MAR_ID")
    fields = [{"name": n, "type": "esriFieldTypeString"} for n in names]
    layer = FakeLayer([{"OBJECTID": 1, "CERTIFICATIONNUMBER": "LSZ12345", "BUSINESSNAME": "ACME LLC",
                        "ADDRESS": "2235 NEWTON STREET NE Washington DC 20018", "EXPIRATIONDATE": "",
                        "MAR_ID": "1"}], fields=fields)
    source = dataclasses.replace(rs.DSLBD_CBE, layer_url=LAYER)
    snapshot_id, manifest = rs.fetch_layer_candidate(_client(layer), source, str(tmp_path))
    assert manifest["validation"]["passed"]
    rows = load_dslbd_rows(rs.raw_path(str(tmp_path), "dslbd", snapshot_id))
    assert list(rows.address_line1) == ["2235 NEWTON STREET NE"] and list(rows.zip) == ["20018"]
