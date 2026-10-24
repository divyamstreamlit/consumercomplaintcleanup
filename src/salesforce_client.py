"""Salesforce client: upsert decided complaints by external ID (ARCHITECTURE.md D4).

    mapping = load_mapping("config/salesforce_mapping.json")
    prepared = prepare(service.export(batch), mapping, dataset=ds, batch_id=batch)
    client = SalesforceClient(mapping, Credentials.from_env())
    results = client.upsert(prepared.records, dry_run=False)

What is sent. One record per complaint a person or the HIGH-confidence rule has
decided (D9): the complaint key, the resolution status, the resolved ID, and an
evidence ID. A storefront decision resolves to its business registry ID. A
housing decision resolves to the property (D7), with the party's role and the
licence or registry record behind it in optional fields; the tool's internal
party hash is never sent. Rows that export as `pending` are left out and
counted. Alternatives, history and the
complaint text stay in the evidence store.

Names. Every Salesforce object and field name comes from the mapping file,
because the office's admin owns them. `load_mapping` rejects a mapping that is
missing a required key or names the external-ID field twice.

Writes. Each record is one PATCH to
`/services/data/v66.0/sobjects/{Object}/{ExternalIdField}/{key}`, an upsert, so
a retry or a re-sent batch updates the record it created (HTTP 204) and never
adds one. 429, 5xx and no-response failures retry with backoff; other 4xx
answers are the caller's error and fail at once. After a write the client reads
the record back and compares every mapped field; a field that comes back
missing or different is reported on that record as possibly blocked by
field-level security.

Auth. OAuth 2.0 Client Credentials for an External Client App. SF_LOGIN_URL,
SF_CLIENT_ID and SF_CLIENT_SECRET come from the environment only, and every
error text passes through `scrub` before it is stored, logged or raised.

All HTTP goes through `_http`; tests patch that one function. A dry run makes
no call at all and returns the exact requests it would send.
"""

import csv
import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import quote

import pandas as pd

from src.config import demo_mode

log = logging.getLogger(__name__)

API_VERSION = "v66.0"
REQUEST_TIMEOUT_SECONDS = 30
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 4
BACKOFF_SECONDS = 1.0
MAX_RETRY_AFTER_SECONDS = 60.0

# Export statuses that are final (D9): the HIGH-confidence rule's "auto" and a
# reviewer's action. Anything else, "pending" above all, is not sent.
DECIDED_STATUSES = ("auto", "accept", "correct", "unresolved", "discard")
STATUS_PENDING = "pending"
# Decided statuses that must name the resolved entity or property.
_NEEDS_ID = ("auto", "accept", "correct")

REQUIRED_FIELDS = ("resolution_status", "resolved_id", "evidence_id")
OPTIONAL_FIELDS = ("party_role", "party_record_id")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_MAPPING_KEYS = {"object", "external_id_field", "fields", "status_values", "_comment", "_example"}


class SalesforceError(RuntimeError):
    """A mapping, credential or auth failure. The text is already scrubbed."""


# ---------------------------------------------------------------------------
# Mapping
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Mapping:
    object_name: str
    external_id_field: str
    fields: dict  # logical name -> Salesforce field API name
    status_values: dict  # export status -> value sent (identity when absent)
    example: bool = False


def load_mapping(path: str) -> Mapping:
    with open(path, encoding="utf-8") as handle:
        try:
            raw = json.load(handle)
        except ValueError as error:
            raise SalesforceError(f"{path} is not valid JSON: {error}") from error
    return parse_mapping(raw, source=path)


def parse_mapping(raw, source: str = "mapping") -> Mapping:
    if not isinstance(raw, dict):
        raise SalesforceError(f"{source}: the mapping must be a JSON object")
    unknown = set(raw) - _MAPPING_KEYS
    if unknown:
        raise SalesforceError(f"{source}: unknown key(s) {sorted(unknown)}")
    for key in ("object", "external_id_field", "fields"):
        if not raw.get(key):
            raise SalesforceError(f"{source}: required key '{key}' is missing or empty")
    fields = raw["fields"]
    if not isinstance(fields, dict):
        raise SalesforceError(f"{source}: 'fields' must map logical names to field names")
    missing = [name for name in REQUIRED_FIELDS if not fields.get(name)]
    if missing:
        raise SalesforceError(f"{source}: 'fields' lacks {missing}")
    extra = set(fields) - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS)
    if extra:
        raise SalesforceError(f"{source}: unknown field role(s) {sorted(extra)}")
    names = [raw["object"], raw["external_id_field"], *fields.values()]
    for name in names:
        if not isinstance(name, str) or not _NAME.match(name):
            raise SalesforceError(f"{source}: {name!r} is not a Salesforce API name")
    targets = [raw["external_id_field"], *fields.values()]
    if len(set(targets)) != len(targets):
        raise SalesforceError(f"{source}: each field name may appear only once, "
                              "and the external-ID field is not a data field")
    status_values = raw.get("status_values") or {}
    bad = set(status_values) - set(DECIDED_STATUSES)
    if bad or not all(isinstance(v, str) and v for v in status_values.values()):
        raise SalesforceError(f"{source}: 'status_values' keys must be among {list(DECIDED_STATUSES)} "
                              "and values non-empty text")
    return Mapping(raw["object"], raw["external_id_field"], dict(fields), dict(status_values),
                   example=bool(raw.get("_example")))


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


def _text(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def _parties(value) -> list:
    """The housing parties a row carries, from its JSON column; [] when blank."""
    text = _text(value)
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except ValueError:
        return []
    return [p for p in parsed if isinstance(p, dict)] if isinstance(parsed, list) else []


def property_for_party(row, party_id: str, role: str) -> str:
    """The property a housing decision resolves to (ARCHITECTURE.md D7: the
    property is the identity; owners and managers are relationships to it).

    A reviewer's housing pick records the party's internal ID, a hash that
    means nothing outside this tool. The row's own candidate lists say which
    property that party was found at, so the property ID comes from there:
    the exact (party, role) pair first, then the party alone if every match
    names one property. "" when the row cannot say, and such a row is not
    sent, because a hash in Salesforce would be worse than nothing.
    """
    parties = _parties(row.get("residential_candidates")) + _parties(row.get("residential_address_leads"))
    exact = {_text(p.get("property_id")) for p in parties
             if _text(p.get("party_id")) == party_id and _text(p.get("party_role")) == role}
    exact.discard("")
    if len(exact) == 1:
        return exact.pop()
    loose = {_text(p.get("property_id")) for p in parties if _text(p.get("party_id")) == party_id}
    loose.discard("")
    return loose.pop() if len(loose) == 1 else ""


def evidence_id(dataset: str, batch_id: str, row_key: str) -> str:
    """The reference Salesforce holds for a decision. The export carries no
    stable evidence column, so it is derived from where the decision lives in
    the store; `Prepared.evidence_index` maps it back."""
    digest = hashlib.sha256(f"{dataset}|{batch_id}|{row_key}".encode("utf-8")).hexdigest()
    return "ev-" + digest[:16]


@dataclass
class Prepared:
    records: list = field(default_factory=list)
    skipped: list = field(default_factory=list)  # (complaint key, export status)
    evidence_index: dict = field(default_factory=dict)  # evidence id -> where it lives

    @property
    def skipped_pending(self) -> int:
        return len(self.skipped)


def prepare(export_df: pd.DataFrame, mapping: Mapping, dataset: str = "", batch_id: str = "") -> Prepared:
    """Split an export into records to send and rows to skip.

    A record is `{"external_id": key, "fields": {salesforce field: value}}`.
    The key is the row's complaint ID, or `dataset:row_key` for a row with no
    complaint ID, whose `row-N` key repeats from one dataset to the next.
    """
    if "review_status" not in export_df.columns:
        raise ValueError("export has no review_status column; send the output of Service.export")
    if "row_key" not in export_df.columns and "complaint_id" not in export_df.columns:
        raise ValueError("export has neither row_key nor complaint_id")
    out = Prepared()
    seen = set()
    for _, row in export_df.iterrows():
        complaint_id = _text(row.get("complaint_id"))
        row_key = _text(row.get("row_key")) or complaint_id
        status = _text(row.get("review_status")) or STATUS_PENDING
        resolved = _text(row.get("final_entity_id"))
        key = row_key if complaint_id else f"{dataset}:{row_key}"
        if status not in DECIDED_STATUSES:
            out.skipped.append((key, status))
            continue
        if status in _NEEDS_ID and not resolved:
            out.skipped.append((key, f"{status}-without-id"))
            continue
        role = _text(row.get("final_party_role"))
        if role and resolved:
            resolved = property_for_party(row, resolved, role)
            if not resolved:
                out.skipped.append((key, f"{status}-housing-party-without-property"))
                continue
        if key in seen:
            raise ValueError(f"complaint key {key!r} appears twice in the export; an upsert would overwrite")
        seen.add(key)
        evidence = evidence_id(dataset, batch_id, row_key)
        values = {
            "resolution_status": mapping.status_values.get(status, status),
            "resolved_id": resolved or None,
            "evidence_id": evidence,
        }
        if "party_role" in mapping.fields:
            values["party_role"] = role or None
        if "party_record_id" in mapping.fields:
            # The licence or registry record behind a housing party (e.g. a
            # BBL licence number), which an investigator can look up. Blank
            # for storefront decisions.
            values["party_record_id"] = (_text(row.get("final_source_record_id")) or None) if role else None
        out.records.append({
            "external_id": key,
            "fields": {mapping.fields[logical]: value for logical, value in values.items()},
        })
        out.evidence_index[evidence] = {"dataset": dataset, "batch_id": batch_id, "row_key": row_key}
    return out


def build_records(export_df: pd.DataFrame, mapping: Mapping, dataset: str = "", batch_id: str = "") -> list:
    return prepare(export_df, mapping, dataset, batch_id).records


# ---------------------------------------------------------------------------
# HTTP seam and secrets
# ---------------------------------------------------------------------------


@dataclass
class HttpResult:
    status: Optional[int]  # None when no response came back
    data: object = None
    message: str = ""
    headers: dict = field(default_factory=dict)


def _http(method: str, url: str, headers: Optional[dict] = None, json_body: Optional[dict] = None,
          form: Optional[dict] = None, timeout: int = REQUEST_TIMEOUT_SECONDS) -> HttpResult:
    """Single seam for outbound HTTP; tests mock this function. Never raises:
    a failure to connect comes back with status None and the exception's class
    name only, because exception text can echo a URL or a body."""
    import requests

    try:
        response = requests.request(method, url, headers=headers, json=json_body, data=form, timeout=timeout)
    except requests.RequestException as exc:
        return HttpResult(None, None, f"{type(exc).__name__}: no response from Salesforce")
    try:
        data = response.json() if response.content else None
    except ValueError:
        data = None
    return HttpResult(response.status_code, data, "" if data is not None else response.text[:200],
                      dict(response.headers))


@dataclass(frozen=True)
class Credentials:
    login_url: str
    client_id: str = field(repr=False)
    client_secret: str = field(repr=False)

    @classmethod
    def from_env(cls, environ=None) -> "Credentials":
        if demo_mode():
            raise SalesforceError("Salesforce is switched off in demo mode (OAG_DEMO_MODE)")
        env = os.environ if environ is None else environ
        names = ("SF_LOGIN_URL", "SF_CLIENT_ID", "SF_CLIENT_SECRET")
        missing = [n for n in names if not env.get(n)]
        if missing:
            raise SalesforceError(f"set {', '.join(missing)} in the environment for a live run")
        login = env["SF_LOGIN_URL"].rstrip("/")
        if not login.startswith("https://"):
            raise SalesforceError("SF_LOGIN_URL must be an https:// URL")
        return cls(login, env["SF_CLIENT_ID"], env["SF_CLIENT_SECRET"])


def scrub(text, secrets) -> str:
    """Replace each secret value in `text` with ***."""
    out = _text(text)
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return out


def _error_text(result: HttpResult) -> str:
    data = result.data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        code, message = _text(data[0].get("errorCode")), _text(data[0].get("message"))
        return f"{code}: {message}".strip(": ")[:300]
    if isinstance(data, dict) and (data.get("error") or data.get("error_description")):
        return f"{_text(data.get('error'))}: {_text(data.get('error_description'))}".strip(": ")[:300]
    return _text(result.message)[:300]


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


@dataclass
class RecordResult:
    external_id: str
    method: str
    path: str
    body: dict
    outcome: str  # dry_run | created | updated | failed
    http_status: Optional[int] = None
    attempts: int = 0
    error: str = ""
    readback: str = ""  # "" (not checked) | ok | mismatch | unverified
    mismatches: list = field(default_factory=list)  # [{field, expected, actual, kind}]

    @property
    def written(self) -> bool:
        return self.outcome in ("created", "updated")


class SalesforceClient:
    def __init__(self, mapping: Mapping, credentials: Optional[Credentials] = None,
                 sleep: Callable[[float], None] = time.sleep, max_attempts: int = MAX_ATTEMPTS,
                 backoff: float = BACKOFF_SECONDS, readback: bool = True):
        self.mapping = mapping
        self.credentials = credentials
        self._sleep = sleep
        self.max_attempts = max_attempts
        self.backoff = backoff
        self.readback = readback
        self._token = ""
        self._instance_url = ""

    # -- paths ---------------------------------------------------------------

    def record_path(self, external_id: str) -> str:
        m = self.mapping
        return (f"/services/data/{API_VERSION}/sobjects/{quote(m.object_name, safe='')}/"
                f"{quote(m.external_id_field, safe='')}/{quote(external_id, safe='')}")

    def _secrets(self) -> list:
        c = self.credentials
        return [c.client_id, c.client_secret, self._token] if c else [self._token]

    def _scrub(self, text) -> str:
        return scrub(text, self._secrets())

    # -- auth ----------------------------------------------------------------

    def _authenticate(self) -> None:
        if self.credentials is None:
            raise SalesforceError("a live run needs credentials (Credentials.from_env())")
        c = self.credentials
        result = _http("POST", f"{c.login_url}/services/oauth2/token",
                       form={"grant_type": "client_credentials", "client_id": c.client_id,
                             "client_secret": c.client_secret})
        data = result.data if isinstance(result.data, dict) else {}
        if result.status != 200 or not data.get("access_token") or not data.get("instance_url"):
            shown = f"HTTP {result.status}" if result.status else "no response"
            raise SalesforceError(self._scrub(f"token request failed ({shown}): {_error_text(result)}"))
        self._token = data["access_token"]
        instance = str(data["instance_url"]).rstrip("/")
        if not instance.startswith("https://"):
            raise SalesforceError("token response named a non-https instance URL")
        self._instance_url = instance

    # -- requests ------------------------------------------------------------

    def _delay(self, attempt: int, result: HttpResult) -> float:
        wait = self.backoff * (2 ** (attempt - 1))
        retry_after = {k.lower(): v for k, v in (result.headers or {}).items()}.get("retry-after")
        if result.status == 429 and retry_after:
            try:
                wait = max(wait, min(float(retry_after), MAX_RETRY_AFTER_SECONDS))
            except ValueError:
                pass
        return wait

    def _call(self, method: str, path: str, body: Optional[dict] = None) -> tuple:
        """(HttpResult, attempts). Retries 429, 5xx and no-response with
        backoff, and re-authenticates once on a 401; other 4xx answers return
        at once."""
        if not self._token:
            self._authenticate()
        reauthenticated = False
        attempt = 0
        while True:
            attempt += 1
            result = _http(method, self._instance_url + path,
                           headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json"},
                           json_body=body)
            if result.status == 401 and not reauthenticated:
                reauthenticated = True
                self._authenticate()
                continue
            retryable = result.status is None or result.status in RETRY_STATUSES
            if not retryable or attempt >= self.max_attempts:
                return result, attempt
            wait = self._delay(attempt, result)
            log.warning("Salesforce %s %s: %s; retrying in %.1fs (attempt %d of %d)", method,
                        path, result.status or "no response", wait, attempt, self.max_attempts)
            self._sleep(wait)

    # -- upsert --------------------------------------------------------------

    def upsert(self, records: list, dry_run: bool = True) -> list:
        """Upsert each record by its external ID. A dry run authenticates
        nothing, calls nothing, and returns the requests it would send."""
        results = []
        halted = ""
        for record in records:
            path = self.record_path(record["external_id"])
            body = dict(record["fields"])
            result = RecordResult(record["external_id"], "PATCH", path, body, "dry_run" if dry_run else "failed")
            results.append(result)
            if dry_run:
                continue
            if halted:
                result.error = halted
                continue
            response, result.attempts = self._call("PATCH", path, body)
            result.http_status = response.status
            if response.status == 201:
                result.outcome = "created"
            elif response.status in (200, 204):
                result.outcome = "updated"
            else:
                shown = f"HTTP {response.status}" if response.status else "no response"
                result.error = self._scrub(f"{shown}: {_error_text(response)}")
                if "REQUEST_LIMIT_EXCEEDED" in result.error:
                    halted = "not attempted: the org's API request limit was reached"
                continue
            if self.readback:
                self._read_back(result, record["fields"])
        return results

    def _read_back(self, result: RecordResult, expected: dict) -> None:
        query = ",".join(expected)
        response, _ = self._call("GET", f"{result.path}?fields={quote(query, safe=',')}")
        if response.status != 200 or not isinstance(response.data, dict):
            result.readback = "unverified"
            result.error = self._scrub(f"read-back failed (HTTP {response.status}): {_error_text(response)}")
            return
        for name, want in expected.items():
            want_text = _text(want)
            got = response.data.get(name)
            got_text = _text(got)
            if got_text == want_text:
                continue
            kind = "missing" if name not in response.data or got is None else "different"
            result.mismatches.append({
                "field": name, "expected": want_text, "actual": got_text, "kind": kind,
                "note": "possibly blocked by field-level security for the integration user"
                        if kind == "missing" else "stored value differs from the value sent",
            })
        result.readback = "mismatch" if result.mismatches else "ok"


# ---------------------------------------------------------------------------
# Summary and report
# ---------------------------------------------------------------------------


def summarize(results: list, prepared: Optional[Prepared] = None) -> dict:
    live = [r for r in results if r.outcome != "dry_run"]
    return {
        "records": len(results),
        "sent": sum(1 for r in live if r.written),
        "created": sum(1 for r in live if r.outcome == "created"),
        "updated": sum(1 for r in live if r.outcome == "updated"),
        "skipped_pending": prepared.skipped_pending if prepared else 0,
        "failed": sum(1 for r in live if r.outcome == "failed"),
        "readback_mismatches": sum(1 for r in live if r.readback == "mismatch"),
        "readback_unverified": sum(1 for r in live if r.readback == "unverified"),
    }


def write_report(path: str, results: list, summary: dict, mapping: Mapping, dry_run: bool,
                 prepared: Optional[Prepared] = None) -> None:
    """Write the requests and outcomes. JSON (any other extension but .csv)
    carries the summary, the skipped rows and the evidence lookup too; CSV
    carries one row per request. Neither holds a header or a credential."""
    rows = [{
        "external_id": r.external_id, "method": r.method, "path": r.path,
        "body": json.dumps(r.body, sort_keys=True), "outcome": r.outcome,
        "http_status": "" if r.http_status is None else r.http_status, "attempts": r.attempts,
        "readback": r.readback, "mismatches": json.dumps(r.mismatches), "error": r.error,
    } for r in results]
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    if path.lower().endswith(".csv"):
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["external_id"])
            writer.writeheader()
            writer.writerows(rows)
        return
    document = {
        "api_version": API_VERSION, "object": mapping.object_name, "dry_run": dry_run,
        "summary": summary,
        "skipped": [{"external_id": k, "status": s} for k, s in (prepared.skipped if prepared else [])],
        "evidence_index": prepared.evidence_index if prepared else {},
        "requests": [{**row, "body": r.body, "mismatches": r.mismatches} for row, r in zip(rows, results)],
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2, sort_keys=True)
