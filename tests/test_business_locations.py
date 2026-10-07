"""scripts/build_business_locations.py: durable location keys per business."""

import pandas as pd

from scripts.build_business_locations import build, published_keys
from src.mar_geocode import GeocodeResult, MarPoint


class _Geocoder:
    def __init__(self, by_address, by_id):
        self.by_address, self.by_id = by_address, by_id

    def geocode(self, address):
        point = self.by_address.get(address.split(",")[0])
        return GeocodeResult(point, "exact" if point else "not_found")

    def point(self, mar_id):
        return self.by_id.get(mar_id)


def _p(mar, ssl):
    return MarPoint(mar_id=mar, ssl=ssl, address="", zipcode="", has_condo=False)


REF = pd.DataFrame([
    ["BL100", "ACME", "1 A ST NW", "WASHINGTON", "DC", "20001", "x"],
    ["BL100-2", "ACME", "9 Z ST NE", "WASHINGTON", "DC", "20002", "x"],
    ["Dabc", "Beta LLC", "2 B ST NW", "Washington", "DC", "20001", "CBE"],
    ["BL200", "GAMMA", "3 C ST NW", "WASHINGTON", "DC", "20001", "x"],
    ["BL300", "DELTA", "4 D ST NW", "WASHINGTON", "DC", "20001", "x"],
], columns=["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"])
RAW = pd.DataFrame([
    ["100", "1 A ST NW WASHINGTON DC 20001", "11.0", "0001    0001"],
    ["100", "9 Z ST NE WASHINGTON DC 20002", "99.0", "0009    0009"],
], columns=["CUSTOMERNUMBER", "PREMISEADDRESS", "MAR_ID", "SSL"])
CROSSWALK = pd.DataFrame({"entity_id": ["Dabc"], "mar_id": ["22.0"]})


def test_published_keys_follow_the_licence_premise_and_the_certification():
    keys = published_keys(REF, RAW, CROSSWALK)
    assert keys["BL100"] == ("11", "0001    0001") and keys["BL100-2"] == ("99", "0009    0009")
    assert keys["Dabc"] == ("22", "")


def test_gaps_are_geocoded_and_ssl_comes_from_the_mar_point_with_sources_recorded():
    geocoder = _Geocoder({"3 C ST NW": _p("33", "0003    0003"), "1 A ST NW": _p("11", "")},
                         {"22": _p("22", "0002    0002")})
    frame, stats = build(REF, published_keys(REF, RAW, CROSSWALK), geocoder)
    rows = frame.set_index("entity_id")
    assert (rows.loc["Dabc", "ssl"], rows.loc["Dabc", "ssl_source"]) == ("0002    0002", "mar_point")
    assert (rows.loc["BL200", "mar_id"], rows.loc["BL200", "mar_source"]) == ("33", "geocoded:exact")
    assert rows.loc["BL300", "mar_source"] == "missing"
    assert stats["geocoder_agrees_with_published"] == "1 of 1"
