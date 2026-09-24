"""Registry snapshot connector: retrieval, validation, diff, adoption, rollback.

Every test runs against a fake ArcGIS session; none touches the network.
"""
import gzip
import json
import os

import pandas as pd
import pytest

from src import registry_snapshot as rs

LAYER = "https://example.test/FeatureServer/0"
REFRESHED_MS = 1790222400000  # 2026-09-24 04:00:00 UTC


def _fields(names=None):
    names = names or rs.BBL_EXPECTED_FIELDS
    date_fields = {"LICENSESTATUSDATE", "LICENSESTARTDATE", "LICENSEENDDATE", "INITIALISSUEDATE", "DATAREFRESHEDON"}
    return [
        {"name": n, "type": "esriFieldTypeDate" if n in date_fields else "esriFieldTypeString"}
        for n in names
    ]


def _record(oid, custno, status="Active", refreshed=REFRESHED_MS):
    rec = {n: None for n in rs.BBL_EXPECTED_FIELDS}
    rec.update({
        "OBJECTID": oid, "CUSTOMERNUMBER": str(custno), "LICENSESTATUS": status,
        "LICENSETYPE": "Business License", "ENTITYNAME": f"BIZ {custno}",
        "PREMISEADDRESS": "1 MAIN ST NW, WASHINGTON, DC, 20001, USA",
        "DATAREFRESHEDON": refreshed,
    })
    return rec


class FakeResponse:
    def __init__(self, payload=None, status=200, headers=None):
        self._payload, self.status_code, self.headers = payload, status, headers or {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeLayer:
    """Serves layer info, counts and keyset pages from an in-memory record list."""

    def __init__(self, records, fields=None, page_size=3, failures=None, count_after=None):
        self.records = sorted(records, key=lambda r: r["OBJECTID"])
        self.fields = fields or _fields()
        self.page_size = page_size
        self.failures = list(failures or [])  # responses served before real ones
        self.count_calls = 0
        self.count_after = count_after
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        if url == LAYER:
            return FakeResponse({"fields": self.fields, "objectIdField": "OBJECTID",
                                 "maxRecordCount": self.page_size})
        if params.get("returnCountOnly"):
            self.count_calls += 1
            count = len(self.records)
            if self.count_after is not None and self.count_calls > 1:
                count = self.count_after
            return FakeResponse({"count": count})
        where = params["where"]
        last = int(where.rsplit(">", 1)[1]) if "OBJECTID >" in where else None
        rows = [r for r in self.records if last is None or r["OBJECTID"] > last]
        page = rows[: int(params["resultRecordCount"])]
        return FakeResponse({
            "features": [{"attributes": r} for r in page],
            "exceededTransferLimit": len(rows) > len(page),
        })


def _client(layer):
    return rs.ArcGISClient(layer, sleep=lambda s: None)


def _fetch(tmp_path, layer):
    return rs.fetch_bbl_candidate(_client(layer), str(tmp_path), layer_url=LAYER)


def _read_raw(tmp_path, snapshot_id):
    return pd.read_csv(rs.raw_path(str(tmp_path), "bbl", snapshot_id), dtype=str)


# ---------------------------------------------------------------- retrieval

def test_fetch_pages_through_every_record_with_keyset_pagination(tmp_path):
    layer = FakeLayer([_record(i, 1000 + i) for i in range(1, 8)], page_size=3)
    snapshot_id, manifest = _fetch(tmp_path, layer)
    raw = _read_raw(tmp_path, snapshot_id)
    assert len(raw) == 7
    assert raw["OBJECTID"].astype(int).is_unique
    page_wheres = [p["where"] for u, p in layer.calls if u.endswith("/query") and "outFields" in p]
    assert page_wheres[0] == "1=1"
    assert page_wheres[1] == "(1=1) AND OBJECTID > 3"
    assert manifest["validation"]["passed"] is True


def test_raw_file_matches_the_portal_csv_shape(tmp_path):
    """Builders read the raw file exactly like the portal CSV: same column
    order, dates as `YYYY/MM/DD HH:MM:SS+00`."""
    layer = FakeLayer([_record(1, 42)])
    snapshot_id, manifest = _fetch(tmp_path, layer)
    raw = _read_raw(tmp_path, snapshot_id)
    assert list(raw.columns) == rs.BBL_EXPECTED_FIELDS
    assert raw.loc[0, "DATAREFRESHEDON"] == "2026/09/24 04:00:00+00"
    assert manifest["source_refreshed_on"] == "2026/09/24 04:00:00+00"


def test_null_dates_beside_real_dates_export_blank(tmp_path):
    """Found on the first live fetch: pandas turns a null date in a numeric
    column into NaN, which crashed the epoch conversion."""
    blank = _record(2, 2)
    blank["LICENSEENDDATE"] = None
    dated = _record(1, 1)
    dated["LICENSEENDDATE"] = REFRESHED_MS
    snapshot_id, _ = _fetch(tmp_path, FakeLayer([dated, blank]))
    raw = _read_raw(tmp_path, snapshot_id)
    assert raw.loc[0, "LICENSEENDDATE"] == "2026/09/24 04:00:00+00"
    assert pd.isna(raw.loc[1, "LICENSEENDDATE"])


def test_retryable_failures_are_retried_then_succeed(tmp_path):
    failures = [FakeResponse(status=503), TimeoutError("slow"), FakeResponse({"error": {"code": 500, "message": "x"}})]
    layer = FakeLayer([_record(1, 1)], failures=failures)
    snapshot_id, _ = _fetch(tmp_path, layer)
    assert len(_read_raw(tmp_path, snapshot_id)) == 1


def test_retry_after_header_is_honoured():
    slept = []
    layer = FakeLayer([_record(1, 1)], failures=[FakeResponse(status=429, headers={"Retry-After": "7"})])
    client = rs.ArcGISClient(layer, sleep=slept.append)
    client.count(LAYER)
    assert slept == [7.0]


def test_permanent_http_error_fails_without_writing(tmp_path):
    layer = FakeLayer([_record(1, 1)], failures=[FakeResponse(status=403)])
    with pytest.raises(rs.SnapshotError, match="permanent"):
        _fetch(tmp_path, layer)
    assert not os.path.exists(os.path.join(tmp_path, "bbl"))


def test_exhausted_retries_fail(tmp_path):
    layer = FakeLayer([_record(1, 1)], failures=[FakeResponse(status=502)] * 5)
    with pytest.raises(rs.SnapshotError, match="gave up"):
        _fetch(tmp_path, layer)


def test_malformed_json_is_a_failure(tmp_path):
    layer = FakeLayer([_record(1, 1)], failures=[FakeResponse(ValueError("bad json"))])
    with pytest.raises(rs.SnapshotError, match="non-JSON"):
        _fetch(tmp_path, layer)


def test_a_page_that_goes_backwards_is_rejected():
    class Backwards(FakeLayer):
        def get(self, url, params=None, timeout=None):
            response = super().get(url, params, timeout)
            if "OBJECTID >" in (params or {}).get("where", ""):
                response._payload["features"] = [{"attributes": _record(1, 1)}]
            return response

    layer = Backwards([_record(i, i) for i in range(1, 6)], page_size=2)
    with pytest.raises(rs.SnapshotError, match="backwards"):
        _client(layer).fetch_all(LAYER, page_size=2)


def test_layer_changing_mid_fetch_is_rejected(tmp_path):
    layer = FakeLayer([_record(1, 1), _record(2, 2)], count_after=3)
    with pytest.raises(rs.SnapshotError, match="changed during fetch"):
        _fetch(tmp_path, layer)


# ---------------------------------------------------------------- validation

def test_missing_field_is_blocking_schema_drift(tmp_path):
    names = [n for n in rs.BBL_EXPECTED_FIELDS if n != "PREMISEADDRESS"]
    layer = FakeLayer([_record(1, 1)], fields=_fields(names))
    _, manifest = _fetch(tmp_path, layer)
    assert manifest["validation"]["passed"] is False
    assert "PREMISEADDRESS" in manifest["validation"]["blocking"][0]


def test_new_field_is_a_warning_not_a_block():
    frame = pd.DataFrame([{**_record(1, 1), "NEWFIELD": "x"}])
    report = rs.validate_bbl(frame, expected_count=1, field_names=rs.BBL_EXPECTED_FIELDS + ["NEWFIELD"])
    assert report["passed"] is True
    assert "NEWFIELD" in report["warnings"][0]


def test_duplicate_objectids_and_short_counts_block():
    frame = pd.DataFrame([_record(1, 1), _record(1, 2)])
    report = rs.validate_bbl(frame, expected_count=3, field_names=rs.BBL_EXPECTED_FIELDS)
    assert report["passed"] is False
    assert any("duplicate OBJECTID" in b for b in report["blocking"])
    assert any("row count" in b for b in report["blocking"])


def test_mixed_refresh_dates_block_adoption(tmp_path):
    layer = FakeLayer([_record(1, 1), _record(2, 2, refreshed=REFRESHED_MS - 86400000)])
    _, manifest = _fetch(tmp_path, layer)
    assert manifest["validation"]["passed"] is False
    assert any("DATAREFRESHEDON" in b for b in manifest["validation"]["blocking"])


# ---------------------------------------------------------------- diff

def test_diff_keys_on_the_licence_number_not_the_row():
    before = pd.DataFrame([
        {"CUSTOMERNUMBER": "1", "LICENSESTATUS": "Active"},
        {"CUSTOMERNUMBER": "2", "LICENSESTATUS": "Active"},
        {"CUSTOMERNUMBER": "3", "LICENSESTATUS": "Expired"},
        {"CUSTOMERNUMBER": "4", "LICENSESTATUS": "Active"},
    ])
    after = pd.DataFrame([
        {"CUSTOMERNUMBER": "1", "LICENSESTATUS": "Active"},
        {"CUSTOMERNUMBER": "1", "LICENSESTATUS": "Active"},  # listed twice: still one licence
        {"CUSTOMERNUMBER": "2", "LICENSESTATUS": "Expired - Enforcement"},
        {"CUSTOMERNUMBER": "3", "LICENSESTATUS": "Active"},
        {"CUSTOMERNUMBER": "5", "LICENSESTATUS": "Active"},
    ])
    diff = rs.diff_bbl(before, after)
    assert diff == {
        "licences_before": 4, "licences_after": 4,
        "added": 1, "added_active": 1,
        "removed": 1, "removed_were_active": 1,
        "newly_inactive": 1, "reactivated": 1,
        "active_before": 3, "active_after": 3,
    }


def test_fetch_diffs_against_the_adopted_snapshot(tmp_path):
    first, _ = _fetch(tmp_path, FakeLayer([_record(1, 10), _record(2, 20)]))
    rs.adopt(str(tmp_path), "bbl", first, actor="test")
    _, manifest = _fetch(tmp_path, FakeLayer([_record(5, 10), _record(6, 30)]))
    assert manifest["comparison"]["against"] == first
    assert manifest["comparison"]["added"] == 1
    assert manifest["comparison"]["removed"] == 1


# ---------------------------------------------------------------- adoption

def test_fetch_never_changes_current(tmp_path):
    _fetch(tmp_path, FakeLayer([_record(1, 1)]))
    assert rs.current_snapshot(str(tmp_path), "bbl") is None


def test_adopt_refuses_a_candidate_that_failed_validation(tmp_path):
    names = [n for n in rs.BBL_EXPECTED_FIELDS if n != "SSL"]
    bad, _ = _fetch(tmp_path, FakeLayer([_record(1, 1)], fields=_fields(names)))
    with pytest.raises(rs.SnapshotError, match="failed validation"):
        rs.adopt(str(tmp_path), "bbl", bad, actor="test")
    assert rs.current_snapshot(str(tmp_path), "bbl") is None


def test_adopt_then_rollback_restores_the_previous_snapshot(tmp_path):
    root = str(tmp_path)
    first, _ = _fetch(tmp_path, FakeLayer([_record(1, 1)]))
    second, _ = _fetch(tmp_path, FakeLayer([_record(2, 2)]))
    assert first != second
    rs.adopt(root, "bbl", first, actor="a")
    rs.adopt(root, "bbl", second, actor="b", note="weekly")
    assert rs.current_snapshot(root, "bbl") == second
    event = rs.rollback(root, "bbl", actor="c")
    assert event["from"] == second
    assert rs.current_snapshot(root, "bbl") == first
    with open(os.path.join(root, "bbl", rs.HISTORY_FILE)) as handle:
        history = [json.loads(line) for line in handle]
    assert [e["event"] for e in history] == ["adopt", "adopt", "rollback"]
    assert history[1]["actor"] == "b" and history[1]["previous"] == first


def test_raw_checksum_is_deterministic_for_identical_content(tmp_path):
    a, ma = _fetch(tmp_path, FakeLayer([_record(1, 1)]))
    b, mb = _fetch(tmp_path, FakeLayer([_record(1, 1)]))
    assert a != b
    assert ma["raw_sha256"] == mb["raw_sha256"]
    with gzip.open(rs.raw_path(str(tmp_path), "bbl", a), "rb") as fa, gzip.open(rs.raw_path(str(tmp_path), "bbl", b), "rb") as fb:
        assert fa.read() == fb.read()
