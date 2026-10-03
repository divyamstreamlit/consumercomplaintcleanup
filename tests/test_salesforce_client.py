"""Step 8: the Salesforce client, against a mocked HTTP seam only."""

import json
import logging
import re
from urllib.parse import unquote

import pandas as pd
import pytest

from src import salesforce_client as sf
from src.salesforce_client import (
    Credentials,
    Mapping,
    SalesforceClient,
    SalesforceError,
    HttpResult,
    build_records,
    evidence_id,
    load_mapping,
    parse_mapping,
    prepare,
    scrub,
    summarize,
    write_report,
)

SECRET_ID = "3MVG-client-id-SENTINEL"
SECRET_SECRET = "client-secret-SENTINEL"
SECRET_TOKEN = "00D-access-token-SENTINEL"
INSTANCE = "https://example.my.salesforce.com"

RAW_MAPPING = {
    "object": "Complaint__c",
    "external_id_field": "OAG_Complaint_Key__c",
    "fields": {
        "resolution_status": "OAG_Status__c",
        "resolved_id": "OAG_Resolved__c",
        "evidence_id": "OAG_Evidence__c",
        "party_role": "OAG_Role__c",
    },
}


@pytest.fixture
def mapping():
    return parse_mapping(RAW_MAPPING)


def _export():
    rows = [
        # complaint_id, status, final id, role
        ("C1", "auto", "E100", ""),
        ("C2", "accept", "E200", ""),
        ("C3", "pending", "", ""),
        ("C4", "correct", "P300", "owner"),
        ("C5", "unresolved", "", ""),
        ("C6", "discard", "", ""),
    ]
    return pd.DataFrame([{
        "complaint_id": cid, "row_key": cid, "review_status": status, "final_entity_id": eid,
        "final_party_role": role,
        "final_source_record_id": "bbl:500100000001" if role else "",
        # The housing row's own candidate list, which says where party P300 was found.
        "residential_candidates": json.dumps([
            {"party_id": "P300", "party_role": "owner", "property_id": "mar:77271"},
            {"party_id": "P301", "party_role": "property_manager", "property_id": "mar:77271"},
        ]) if role else "",
        # columns that must never reach Salesforce
        "entered_business_name": "NARRATIVE-SENTINEL", "entered_address": "ADDRESS-SENTINEL",
        "final_name": "NAME-SENTINEL", "final_address": "FINAL-ADDR-SENTINEL",
        "review_note": "NOTE-SENTINEL", "reviewed_by": "REVIEWER-SENTINEL",
        "alternates": "ALT-SENTINEL", "suggested_name": "SUGGEST-SENTINEL",
    } for cid, status, eid, role in rows])


# -- mapping -----------------------------------------------------------------


def test_example_mapping_file_loads_and_is_marked_placeholder():
    mapping = load_mapping("config/salesforce_mapping.example.json")
    assert mapping.object_name == "Complaint__c"
    assert mapping.external_id_field == "OAG_Complaint_Key__c"
    assert mapping.example is True


@pytest.mark.parametrize("mutate, message", [
    (lambda m: m.pop("object"), "object"),
    (lambda m: m.pop("external_id_field"), "external_id_field"),
    (lambda m: m["fields"].pop("evidence_id"), "evidence_id"),
    (lambda m: m["fields"].update(resolved_id="OAG_Complaint_Key__c"), "only once"),
    (lambda m: m["fields"].update(resolved_id="bad name; DROP"), "API name"),
    (lambda m: m["fields"].update(mystery="X__c"), "unknown field"),
    (lambda m: m.update(extra=1), "unknown key"),
    (lambda m: m.update(status_values={"maybe": "X"}), "status_values"),
])
def test_mapping_validation_fails_loudly(mutate, message):
    raw = json.loads(json.dumps(RAW_MAPPING))
    mutate(raw)
    with pytest.raises(SalesforceError, match=message):
        parse_mapping(raw)


def test_mapping_file_that_is_not_json_fails(tmp_path):
    path = tmp_path / "m.json"
    path.write_text("{nope")
    with pytest.raises(SalesforceError, match="not valid JSON"):
        load_mapping(str(path))


# -- records -----------------------------------------------------------------


def test_pending_rows_are_not_sent_and_are_counted(mapping):
    prepared = prepare(_export(), mapping, dataset="ds", batch_id="b1")
    keys = [r["external_id"] for r in prepared.records]
    assert keys == ["C1", "C2", "C4", "C5", "C6"]
    assert prepared.skipped == [("C3", "pending")]
    assert prepared.skipped_pending == 1


def test_unknown_status_and_decided_without_id_are_skipped_not_sent(mapping):
    frame = pd.DataFrame([
        {"complaint_id": "X1", "row_key": "X1", "review_status": "", "final_entity_id": ""},
        {"complaint_id": "X2", "row_key": "X2", "review_status": "accept", "final_entity_id": ""},
        {"complaint_id": "X3", "row_key": "X3", "review_status": "weird", "final_entity_id": "E1"},
    ])
    prepared = prepare(frame, mapping)
    assert prepared.records == []
    assert prepared.skipped == [("X1", "pending"), ("X2", "accept-without-id"), ("X3", "weird")]


def test_only_compact_fields_leave_the_export(mapping):
    records = build_records(_export(), mapping, dataset="ds", batch_id="b1")
    allowed = {"OAG_Status__c", "OAG_Resolved__c", "OAG_Evidence__c", "OAG_Role__c"}
    for record in records:
        assert set(record) == {"external_id", "fields"}
        assert set(record["fields"]) == allowed
    wire = json.dumps(records)
    for sentinel in ("NARRATIVE", "ADDRESS", "NAME-SENTINEL", "FINAL-ADDR", "NOTE", "REVIEWER",
                     "ALT-SENTINEL", "SUGGEST"):
        assert sentinel not in wire


def test_record_values_and_housing_role(mapping):
    """A housing decision resolves to its property, not to the party's
    internal hash. This test used to assert the hash ("P300") went out as the
    resolved ID; that was reversed because the hash means nothing in
    Salesforce, and ARCHITECTURE.md D7 makes the property the identity."""
    by_key = {r["external_id"]: r["fields"] for r in build_records(_export(), mapping, "ds", "b1")}
    assert by_key["C1"] == {"OAG_Status__c": "auto", "OAG_Resolved__c": "E100",
                            "OAG_Evidence__c": evidence_id("ds", "b1", "C1"), "OAG_Role__c": None}
    assert by_key["C4"]["OAG_Role__c"] == "owner"
    assert by_key["C4"]["OAG_Resolved__c"] == "mar:77271"
    assert "P300" not in json.dumps(by_key)
    # a decision that found nothing clears the resolved ID with null
    assert by_key["C5"]["OAG_Resolved__c"] is None and by_key["C5"]["OAG_Status__c"] == "unresolved"


def test_role_is_omitted_when_the_mapping_has_no_role_field():
    raw = json.loads(json.dumps(RAW_MAPPING))
    del raw["fields"]["party_role"]
    record = build_records(_export(), parse_mapping(raw))[0]
    assert set(record["fields"]) == {"OAG_Status__c", "OAG_Resolved__c", "OAG_Evidence__c"}


def test_party_record_id_is_sent_for_housing_only_when_mapped():
    raw = json.loads(json.dumps(RAW_MAPPING))
    raw["fields"]["party_record_id"] = "OAG_Party_Record__c"
    by_key = {r["external_id"]: r["fields"] for r in build_records(_export(), parse_mapping(raw))}
    assert by_key["C4"]["OAG_Party_Record__c"] == "bbl:500100000001"
    assert by_key["C1"]["OAG_Party_Record__c"] is None


def test_housing_party_found_in_the_address_leads_resolves_to_its_property(mapping):
    frame = _export()
    i = frame.index[frame.complaint_id == "C4"][0]
    frame.at[i, "residential_candidates"] = ""
    frame.at[i, "residential_address_leads"] = json.dumps(
        [{"party_id": "P300", "party_role": "owner", "property_id": "ssl:5213 0033"}])
    by_key = {r["external_id"]: r["fields"] for r in build_records(frame, mapping)}
    assert by_key["C4"]["OAG_Resolved__c"] == "ssl:5213 0033"


@pytest.mark.parametrize("candidates", [
    "",
    "not json",
    json.dumps([{"party_id": "OTHER", "party_role": "owner", "property_id": "mar:1"}]),
    # the same party at two properties under other roles: ambiguous, never guessed
    json.dumps([{"party_id": "P300", "party_role": "agent", "property_id": "mar:1"},
                {"party_id": "P300", "party_role": "agent", "property_id": "mar:2"}]),
])
def test_housing_party_without_a_known_property_is_skipped_not_sent_as_a_hash(mapping, candidates):
    frame = _export()
    frame.loc[frame.complaint_id == "C4", "residential_candidates"] = candidates
    prepared = prepare(frame, mapping)
    assert "C4" not in {r["external_id"] for r in prepared.records}
    assert ("C4", "correct-housing-party-without-property") in prepared.skipped
    assert "P300" not in json.dumps(prepared.records)


def test_status_values_translate_to_the_office_picklist():
    raw = json.loads(json.dumps(RAW_MAPPING))
    raw["status_values"] = {"auto": "Auto Matched"}
    by_key = {r["external_id"]: r["fields"] for r in build_records(_export(), parse_mapping(raw))}
    assert by_key["C1"]["OAG_Status__c"] == "Auto Matched"
    assert by_key["C2"]["OAG_Status__c"] == "accept"


def test_evidence_id_is_deterministic_and_indexed(mapping):
    assert evidence_id("ds", "b1", "C1") == evidence_id("ds", "b1", "C1")
    assert evidence_id("ds", "b1", "C1") != evidence_id("ds", "b2", "C1")
    assert re.fullmatch(r"ev-[0-9a-f]{16}", evidence_id("ds", "b1", "C1"))
    prepared = prepare(_export(), mapping, "ds", "b1")
    assert prepared.evidence_index[evidence_id("ds", "b1", "C1")] == \
        {"dataset": "ds", "batch_id": "b1", "row_key": "C1"}


def test_rows_without_a_complaint_id_get_a_dataset_scoped_key(mapping):
    frame = pd.DataFrame([{"row_key": "row-0", "review_status": "accept", "final_entity_id": "E1"}])
    assert build_records(frame, mapping, dataset="march")[0]["external_id"] == "march:row-0"


def test_duplicate_keys_in_one_export_are_refused(mapping):
    frame = pd.DataFrame([{"complaint_id": "D", "row_key": "D", "review_status": "accept", "final_entity_id": "E1"}] * 2)
    with pytest.raises(ValueError, match="twice"):
        prepare(frame, mapping)


def test_export_without_review_status_is_refused(mapping):
    with pytest.raises(ValueError, match="review_status"):
        prepare(pd.DataFrame([{"complaint_id": "A"}]), mapping)


# -- a fake org behind the HTTP seam -----------------------------------------


class FakeOrg:
    """Salesforce stand-in: token endpoint, upsert by external ID, read-back,
    scripted failures, and an optional set of fields the user cannot see."""

    def __init__(self):
        self.calls = []
        self.records = {}
        self.script = []  # statuses to answer with before behaving normally
        self.hidden = set()
        self.altered = {}

    def __call__(self, method, url, headers=None, json_body=None, form=None, timeout=0):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": json_body, "form": form})
        if url.endswith("/services/oauth2/token"):
            return HttpResult(200, {"access_token": SECRET_TOKEN, "instance_url": INSTANCE})
        if self.script:
            status = self.script.pop(0)
            if status is None:
                return HttpResult(None, None, "ConnectionError: no response from Salesforce")
            if status != 200:
                return HttpResult(status, [{"errorCode": f"E{status}", "message": f"scripted {status}"}],
                                  headers={"Retry-After": "2"} if status == 429 else {})
        path = url[len(INSTANCE):]
        base, _, query = path.partition("?")
        key = unquote(base.rsplit("/", 1)[1])
        if method == "PATCH":
            created = key not in self.records
            self.records.setdefault(key, {}).update(json_body)
            return HttpResult(201 if created else 204, {"id": "a01", "success": True} if created else None)
        if method == "GET":
            wanted = query.split("=", 1)[1].split(",")
            stored = self.records.get(key)
            if stored is None:
                return HttpResult(404, [{"errorCode": "NOT_FOUND", "message": "nope"}])
            row = {f: self.altered.get(f, stored.get(f)) for f in wanted if f not in self.hidden}
            return HttpResult(200, row)
        raise AssertionError(method)


@pytest.fixture
def org(monkeypatch):
    fake = FakeOrg()
    monkeypatch.setattr(sf, "_http", fake)
    return fake


def _client(mapping, **kw):
    kw.setdefault("sleep", lambda s: None)
    return SalesforceClient(mapping, Credentials("https://login.example", SECRET_ID, SECRET_SECRET), **kw)


def _records(mapping, n=3):
    return build_records(_export(), mapping, "ds", "b1")[:n]


def _patches(org):
    return [(c["method"], c["url"], json.dumps(c["body"], sort_keys=True)) for c in org.calls if c["method"] == "PATCH"]


# -- upsert ------------------------------------------------------------------


def test_upsert_issues_a_patch_per_record_by_external_id(org, mapping):
    results = _client(mapping).upsert(_records(mapping, 2), dry_run=False)
    patches = [c for c in org.calls if c["method"] == "PATCH"]
    assert [p["url"] for p in patches] == [
        f"{INSTANCE}/services/data/v66.0/sobjects/Complaint__c/OAG_Complaint_Key__c/C1",
        f"{INSTANCE}/services/data/v66.0/sobjects/Complaint__c/OAG_Complaint_Key__c/C2",
    ]
    assert patches[0]["body"] == {"OAG_Status__c": "auto", "OAG_Resolved__c": "E100",
                                  "OAG_Evidence__c": evidence_id("ds", "b1", "C1"), "OAG_Role__c": None}
    assert "OAG_Complaint_Key__c" not in patches[0]["body"]
    assert patches[0]["headers"]["Authorization"] == f"Bearer {SECRET_TOKEN}"
    assert [r.outcome for r in results] == ["created", "created"]


def test_external_id_is_url_encoded(org, mapping):
    record = {"external_id": "T4#3", "fields": {"OAG_Status__c": "accept"}}
    _client(mapping, readback=False).upsert([record], dry_run=False)
    assert org.calls[-1]["url"].endswith("/OAG_Complaint_Key__c/T4%233")


def test_resending_a_batch_issues_the_same_patches_and_creates_nothing(org, mapping):
    client = _client(mapping)
    records = _records(mapping, 5)
    first = client.upsert(records, dry_run=False)
    count_after_first = len(org.records)
    org.calls.clear()
    second = client.upsert(records, dry_run=False)
    assert [r.outcome for r in first] == ["created"] * 5
    assert [r.outcome for r in second] == ["updated"] * 5
    assert len(org.records) == count_after_first == 5
    assert _patches(org) == [(r.method, INSTANCE + r.path, json.dumps(r.body, sort_keys=True)) for r in second]
    assert summarize(second)["created"] == 0


def test_a_retry_after_a_lost_response_cannot_duplicate(org, mapping):
    org.records["C1"] = {}
    org.script = [503]
    results = _client(mapping, readback=False).upsert(_records(mapping, 1), dry_run=False)
    assert results[0].outcome == "updated" and results[0].attempts == 2
    assert len(org.records) == 1


# -- retry policy ------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 503, 500, None])
def test_transient_failures_are_retried_with_backoff(org, mapping, status):
    sleeps = []
    org.script = [status, status]
    client = _client(mapping, sleep=sleeps.append, readback=False)
    result = client.upsert(_records(mapping, 1), dry_run=False)[0]
    assert result.outcome == "created" and result.attempts == 3
    assert len(sleeps) == 2 and sleeps[1] >= sleeps[0] > 0
    if status == 429:
        assert sleeps[0] >= 2.0  # Retry-After honoured


def test_retries_stop_after_max_attempts(org, mapping):
    org.script = [503] * 10
    result = _client(mapping, readback=False).upsert(_records(mapping, 1), dry_run=False)[0]
    assert result.outcome == "failed" and result.attempts == sf.MAX_ATTEMPTS
    assert "503" in result.error


@pytest.mark.parametrize("status", [400, 404, 403, 300])
def test_client_errors_are_not_retried(org, mapping, status):
    sleeps = []
    org.script = [status]
    result = _client(mapping, sleep=sleeps.append).upsert(_records(mapping, 1), dry_run=False)[0]
    assert result.outcome == "failed" and result.attempts == 1 and sleeps == []
    assert sum(1 for c in org.calls if c["method"] == "PATCH") == 1
    assert f"E{status}" in result.error


def test_request_limit_stops_the_run(org, mapping, monkeypatch):
    def limited(method, url, **kw):
        if url.endswith("/token"):
            return HttpResult(200, {"access_token": SECRET_TOKEN, "instance_url": INSTANCE})
        return HttpResult(403, [{"errorCode": "REQUEST_LIMIT_EXCEEDED", "message": "limit"}])
    monkeypatch.setattr(sf, "_http", limited)
    results = _client(mapping).upsert(_records(mapping, 3), dry_run=False)
    assert [r.outcome for r in results] == ["failed"] * 3
    assert "not attempted" in results[1].error and results[1].attempts == 0


def test_an_expired_token_is_refreshed_once(org, mapping):
    client = _client(mapping, readback=False)
    client.upsert(_records(mapping, 1), dry_run=False)
    tokens = sum(1 for c in org.calls if c["url"].endswith("/token"))
    org.script = [401]
    org.calls.clear()
    result = client.upsert(_records(mapping, 1), dry_run=False)[0]
    assert result.outcome == "updated"
    assert sum(1 for c in org.calls if c["url"].endswith("/token")) == 1 and tokens == 1


# -- read-back ---------------------------------------------------------------


def test_read_back_passes_when_every_field_matches(org, mapping):
    result = _client(mapping).upsert(_records(mapping, 1), dry_run=False)[0]
    get = [c for c in org.calls if c["method"] == "GET"][0]
    assert get["url"].endswith("/C1?fields=OAG_Status__c,OAG_Resolved__c,OAG_Evidence__c,OAG_Role__c")
    assert result.readback == "ok" and result.mismatches == []


def test_a_field_that_comes_back_missing_is_reported_as_possible_fls(org, mapping):
    org.hidden = {"OAG_Resolved__c"}
    results = _client(mapping).upsert(_records(mapping, 2), dry_run=False)
    assert all(r.readback == "mismatch" for r in results)
    mismatch = results[0].mismatches[0]
    assert mismatch["field"] == "OAG_Resolved__c" and mismatch["kind"] == "missing"
    assert mismatch["expected"] == "E100" and mismatch["actual"] == ""
    assert "field-level security" in mismatch["note"]
    summary = summarize(results)
    assert summary["readback_mismatches"] == 2 and summary["sent"] == 2


def test_a_field_that_comes_back_different_is_reported(org, mapping):
    org.altered = {"OAG_Status__c": "something else"}
    result = _client(mapping).upsert(_records(mapping, 1), dry_run=False)[0]
    assert result.mismatches == [{
        "field": "OAG_Status__c", "expected": "auto", "actual": "something else", "kind": "different",
        "note": "stored value differs from the value sent"}]


def test_a_blank_value_that_reads_back_blank_is_not_a_mismatch(org, mapping):
    record = [r for r in _records(mapping, 4) if r["external_id"] == "C1"][0]
    assert record["fields"]["OAG_Role__c"] is None
    assert _client(mapping).upsert([record], dry_run=False)[0].readback == "ok"


def test_a_failed_read_back_is_unverified_not_ok(org, mapping, monkeypatch):
    def flaky(method, url, **kw):
        if method == "GET":
            return HttpResult(400, [{"errorCode": "INVALID_FIELD", "message": "No such column"}])
        return org(method, url, **kw)
    monkeypatch.setattr(sf, "_http", flaky)
    result = _client(mapping).upsert(_records(mapping, 1), dry_run=False)[0]
    assert result.outcome == "created" and result.readback == "unverified"
    assert "INVALID_FIELD" in result.error
    assert summarize([result])["readback_unverified"] == 1


# -- dry run -----------------------------------------------------------------


def test_dry_run_makes_no_http_calls_and_needs_no_credentials(org, mapping):
    client = SalesforceClient(mapping)
    results = client.upsert(_records(mapping, 3))  # dry_run defaults on
    assert org.calls == []
    assert [r.outcome for r in results] == ["dry_run"] * 3
    assert results[0].method == "PATCH"
    assert results[0].path == "/services/data/v66.0/sobjects/Complaint__c/OAG_Complaint_Key__c/C1"


def test_live_run_without_credentials_fails_loudly(org, mapping):
    with pytest.raises(SalesforceError, match="credentials"):
        SalesforceClient(mapping).upsert(_records(mapping, 1), dry_run=False)
    assert org.calls == []


def test_dry_run_report_holds_requests_and_no_secrets(org, mapping, tmp_path, monkeypatch):
    for name, value in (("SF_CLIENT_ID", SECRET_ID), ("SF_CLIENT_SECRET", SECRET_SECRET)):
        monkeypatch.setenv(name, value)
    prepared = prepare(_export(), mapping, "ds", "b1")
    results = SalesforceClient(mapping).upsert(prepared.records)
    summary = summarize(results, prepared)
    for name in ("r.json", "r.csv"):
        write_report(str(tmp_path / name), results, summary, mapping, True, prepared)
    document = json.loads((tmp_path / "r.json").read_text())
    assert document["dry_run"] is True and document["summary"]["skipped_pending"] == 1
    assert document["requests"][0]["method"] == "PATCH"
    assert document["requests"][0]["body"]["OAG_Resolved__c"] == "E100"
    assert document["skipped"] == [{"external_id": "C3", "status": "pending"}]
    csv_text = (tmp_path / "r.csv").read_text()
    assert "OAG_Complaint_Key__c/C1" in csv_text
    for text in (json.dumps(document), csv_text):
        for secret in (SECRET_ID, SECRET_SECRET, SECRET_TOKEN, "Authorization", "Bearer"):
            assert secret not in text


# -- secrets -----------------------------------------------------------------


def test_credentials_come_from_the_environment_and_do_not_print():
    creds = Credentials.from_env({"SF_LOGIN_URL": "https://x.my.salesforce.com/", "SF_CLIENT_ID": SECRET_ID,
                                  "SF_CLIENT_SECRET": SECRET_SECRET})
    assert creds.login_url == "https://x.my.salesforce.com"
    assert SECRET_ID not in repr(creds) and SECRET_SECRET not in repr(creds)
    with pytest.raises(SalesforceError, match="SF_CLIENT_SECRET"):
        Credentials.from_env({"SF_LOGIN_URL": "https://x", "SF_CLIENT_ID": "a"})
    with pytest.raises(SalesforceError, match="https"):
        Credentials.from_env({"SF_LOGIN_URL": "http://x", "SF_CLIENT_ID": "a", "SF_CLIENT_SECRET": "b"})


def test_token_request_uses_the_client_credentials_grant(org, mapping):
    _client(mapping, readback=False).upsert(_records(mapping, 1), dry_run=False)
    token = org.calls[0]
    assert token["url"] == "https://login.example/services/oauth2/token"
    assert token["form"] == {"grant_type": "client_credentials", "client_id": SECRET_ID,
                             "client_secret": SECRET_SECRET}


def test_secrets_never_reach_logs_results_or_exceptions(org, mapping, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    # An error body that echoes the secrets must come out scrubbed.
    def echoing(method, url, **kw):
        if url.endswith("/token"):
            return HttpResult(200, {"access_token": SECRET_TOKEN, "instance_url": INSTANCE})
        return HttpResult(400, [{"errorCode": "BAD", "message": f"{SECRET_TOKEN} {SECRET_SECRET} {SECRET_ID}"}])
    monkeypatch.setattr(sf, "_http", echoing)
    results = _client(mapping).upsert(_records(mapping, 2), dry_run=False)
    blob = json.dumps([r.__dict__ for r in results]) + caplog.text
    for secret in (SECRET_TOKEN, SECRET_SECRET, SECRET_ID):
        assert secret not in blob
    assert "***" in results[0].error


def test_failed_authentication_raises_a_scrubbed_error(mapping, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(sf, "_http", lambda *a, **k: HttpResult(
        400, {"error": "invalid_client", "error_description": f"bad {SECRET_SECRET}"}))
    with pytest.raises(SalesforceError) as caught:
        _client(mapping).upsert(_records(mapping, 1), dry_run=False)
    assert "invalid_client" in str(caught.value)
    assert SECRET_SECRET not in str(caught.value) and SECRET_SECRET not in caplog.text


def test_scrub_replaces_every_secret():
    assert scrub("a S1 b S2 S1", ["S1", "S2", ""]) == "a *** b *** ***"


def test_the_http_seam_reports_a_connection_failure_without_the_exception_text(monkeypatch):
    import requests

    def boom(*a, **k):
        raise requests.ConnectionError(f"failed for {SECRET_SECRET}")
    monkeypatch.setattr(requests, "request", boom)
    result = sf._http("GET", "https://x")
    assert result.status is None and SECRET_SECRET not in result.message


# -- the CLI -----------------------------------------------------------------


def test_cli_dry_run_over_an_export_csv(org, tmp_path, capsys):
    from scripts import salesforce_sync

    export = tmp_path / "export.csv"
    _export().to_csv(export, index=False)
    mapping_path = tmp_path / "m.json"
    mapping_path.write_text(json.dumps(RAW_MAPPING))
    report = tmp_path / "out" / "report.json"
    code = salesforce_sync.main(["--export", str(export), "--dataset", "ds", "--batch-id", "b1",
                                 "--mapping", str(mapping_path), "--report", str(report)])
    out = capsys.readouterr().out
    assert code == 0 and org.calls == []
    assert "sent: 0  skipped-pending: 1  failed: 0  read-back mismatches: 0" in out
    assert len(json.loads(report.read_text())["requests"]) == 5


def test_cli_refuses_a_live_run_with_the_placeholder_mapping(org, capsys):
    from scripts import salesforce_sync

    code = salesforce_sync.main(["--export", "x.csv", "--live",
                                 "--mapping", "config/salesforce_mapping.example.json"])
    assert code == 2 and org.calls == []
    assert "placeholder" in capsys.readouterr().err


def test_cli_reads_a_batch_from_the_store(org, tmp_path, registry_df, capsys):
    from scripts import salesforce_sync
    from src.review import Decision, add_review_columns
    from src.service import Service
    from src.store import Store

    path = tmp_path / "oag.sqlite"
    service = Service(Store(str(path)), registry_df, "snap-test", matcher=lambda frame: add_review_columns(
        frame.assign(entity_id="", suggested_name="", suggested_address="", confidence="LOW")))
    batch = service.intake([{"complaint_id": "S1", "entered_business_name": "Alpha", "entered_address": "1 Main St"},
                            {"complaint_id": "S2", "entered_business_name": "Beta", "entered_address": "2 Main St"}],
                           source_name="march.csv")
    service.match(batch)
    service.decide(batch, Decision(row_key="S1", action="unresolved"))
    service.store.close()
    mapping_path = tmp_path / "m.json"
    mapping_path.write_text(json.dumps(RAW_MAPPING))
    reference = tmp_path / "ref.csv"
    registry_df.to_csv(reference, index=False)
    report = tmp_path / "r.json"
    code = salesforce_sync.main(["--batch", batch, "--store", str(path), "--reference", str(reference),
                                 "--mapping", str(mapping_path), "--report", str(report)])
    assert code == 0 and org.calls == []
    document = json.loads(report.read_text())
    assert [r["external_id"] for r in document["requests"]] == ["S1"]
    assert document["summary"]["skipped_pending"] == 1
    assert list(document["evidence_index"].values())[0] == {"dataset": "march", "batch_id": batch, "row_key": "S1"}
