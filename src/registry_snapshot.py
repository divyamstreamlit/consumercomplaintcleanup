"""Authoritative-source snapshots: fetch, validate, diff, adopt, roll back.

The registries this tool matches against are built from DC's published
datasets. Until 2026-09-24 those arrived as hand-downloaded CSVs in
`data/raw/`; this module retrieves the same data from the publisher's API into
an immutable, manifest-described snapshot. It never changes what matching
uses: adoption is an explicit step, and the registry builders
(`scripts/build_reference_from_bbl.py`, `scripts/build_residential_reference.py`)
still run against an adopted snapshot's `raw.csv.gz` exactly as they ran
against the old download.

Lifecycle::

    fetch -> candidate snapshot (raw.csv.gz + manifest.json, validated)
          -> diff against the adopted snapshot
          -> adopt (moves the CURRENT pointer, records who and when)
          -> rollback (moves CURRENT back to the previous adoption)

Complaint processing never calls the API. A failed fetch or failed validation
leaves CURRENT untouched, so the tool keeps running on the last good snapshot.

Source facts, MEASURED 2026-09-24 against the live service
-----------------------------------------------------------
The Basic Business License layer (`BBL_LAYER_URL`) publishes the same 40
columns, in the same order, as the opendata.dc.gov CSV the builders already
read: 278,979 records, every licence status (Active, Expired, Closed,
Cancelled, ...), 2,000 records per page, keyset-pageable on OBJECTID.

`GLOBALID` and `OBJECTID` are regenerated on every publication: the July and
September exports share **zero** of either. `CUSTOMERNUMBER` is the stable
licence key — all 263,148 July numbers are present in September. It is not
unique within one snapshot (273,161 distinct over 278,616 rows) because a
licence can be listed more than once, so diffs key on it as a set.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import io
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import pandas as pd

CONNECTOR_VERSION = "1"

BBL_LAYER_URL = "https://maps2.dcgis.dc.gov/dcgis/rest/services/FEEDS/DCRA/FeatureServer/0"

#: Columns of the September 2026 opendata.dc.gov export, in order. A fetch
#: whose layer schema differs fails validation rather than feeding the
#: builders a shape they were never calibrated on.
BBL_EXPECTED_FIELDS = [
    "CUSTOMERNUMBER", "LICENSESTATUS", "LICENSETYPE", "LICENSESTATUSDATE",
    "LICENSESTARTDATE", "LICENSEENDDATE", "INITIALISSUEDATE", "BUSINESSACTIVITY",
    "PREMISEADDRESS", "PREMISEINDC", "ENTITYNAME", "ENTITYTRADENAME", "ENTITYTYPE",
    "PRIMARYACTIVITYFLAG", "CATEGORYSERVICETYPE", "BUSINESSOWNERFIRSTNAME",
    "BUSINESSOWNERLASTNAME", "BUSINESSOWNERMIDDLENAME", "BILLINGADDRESS",
    "AGENTFIRSTNAME", "AGENTLASTNAME", "AGENTMIDDLENAME", "AGENTENTITY",
    "DATAREFRESHEDON", "WARD", "ANC", "SMD", "DISTRICT", "PSA",
    "NEIGHBORHOODCLUSTER", "BUSINESSIMPROVEMENTDISTRICT", "MAINSTREET", "MAR_ID",
    "SSL", "LATITUDE", "LONGITUDE", "X_COORDINATE", "Y_COORDINATE", "GLOBALID",
    "OBJECTID",
]

BBL_KEY = "CUSTOMERNUMBER"
ACTIVE_STATUS = "Active"

DEFAULT_SNAPSHOT_ROOT = "data/raw/snapshots"

#: HTTP statuses worth retrying. Everything else is a permanent failure.
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class SnapshotError(RuntimeError):
    """A fetch or validation failure. CURRENT is never moved when raised."""


# --------------------------------------------------------------------------
# ArcGIS retrieval
# --------------------------------------------------------------------------

@dataclass
class ArcGISClient:
    """Minimal ArcGIS FeatureServer reader with bounded retries.

    `session` needs only `.get(url, params=, timeout=)` returning an object
    with `.status_code`, `.headers` and `.json()` — a `requests.Session` in
    production, a fake in tests.
    """

    session: object
    timeout: float = 60.0
    max_attempts: int = 5
    backoff_seconds: float = 2.0
    page_delay_seconds: float = 0.2
    sleep: Callable[[float], None] = time.sleep
    requests_made: int = field(default=0, init=False)

    def get_json(self, url: str, params: dict) -> dict:
        last_error = None
        for attempt in range(1, self.max_attempts + 1):
            self.requests_made += 1
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
            except Exception as exc:  # network error or timeout: retryable
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code in RETRYABLE_STATUS:
                    last_error = f"HTTP {response.status_code}"
                    retry_after = response.headers.get("Retry-After") if response.headers else None
                    if retry_after and str(retry_after).isdigit():
                        self.sleep(float(retry_after))
                        continue
                elif response.status_code != 200:
                    raise SnapshotError(f"HTTP {response.status_code} from {url} (permanent)")
                else:
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise SnapshotError(f"non-JSON response from {url}: {exc}") from exc
                    # ArcGIS reports query errors inside a 200 body.
                    if isinstance(payload, dict) and "error" in payload:
                        err = payload["error"] or {}
                        code = err.get("code")
                        if code in RETRYABLE_STATUS:
                            last_error = f"ArcGIS error {code}: {err.get('message')}"
                        else:
                            raise SnapshotError(f"ArcGIS error {code}: {err.get('message')} (permanent)")
                    else:
                        return payload
            if attempt < self.max_attempts:
                self.sleep(self.backoff_seconds * (2 ** (attempt - 1)))
        raise SnapshotError(f"gave up after {self.max_attempts} attempts: {last_error}")

    def layer_info(self, layer_url: str) -> dict:
        return self.get_json(layer_url, {"f": "json"})

    def count(self, layer_url: str, where: str = "1=1") -> int:
        payload = self.get_json(f"{layer_url}/query", {"where": where, "returnCountOnly": "true", "f": "json"})
        if "count" not in payload:
            raise SnapshotError(f"count query returned no count: {sorted(payload)}")
        return int(payload["count"])

    def fetch_all(self, layer_url: str, *, object_id_field: str = "OBJECTID",
                  where: str = "1=1", page_size: int = 2000, out_fields: str = "*",
                  progress: Optional[Callable[[int], None]] = None) -> list[dict]:
        """Every record's attributes, keyset-paginated on the object-id field.

        Keyset (`OBJECTID > last`) rather than `resultOffset`: an offset page
        silently skips or repeats rows if the layer changes between pages.
        """
        rows: list[dict] = []
        last_id = None
        while True:
            clause = where if last_id is None else f"({where}) AND {object_id_field} > {last_id}"
            payload = self.get_json(f"{layer_url}/query", {
                "where": clause,
                "outFields": out_fields,
                "orderByFields": f"{object_id_field} ASC",
                "resultRecordCount": page_size,
                "returnGeometry": "false",
                "f": "json",
            })
            features = payload.get("features")
            if features is None:
                raise SnapshotError(f"page after {object_id_field}={last_id} has no 'features'")
            if not features:
                break
            page = [feature.get("attributes") or {} for feature in features]
            ids = [record.get(object_id_field) for record in page]
            if any(i is None for i in ids):
                raise SnapshotError(f"page after {object_id_field}={last_id} has records without {object_id_field}")
            if last_id is not None and min(ids) <= last_id:
                raise SnapshotError(f"page after {object_id_field}={last_id} went backwards; ordering not honoured")
            rows.extend(page)
            last_id = max(ids)
            if progress:
                progress(len(rows))
            if len(page) < page_size and not payload.get("exceededTransferLimit"):
                break
            self.sleep(self.page_delay_seconds)
        return rows


# --------------------------------------------------------------------------
# Shaping: API records -> the export CSV the builders already read
# --------------------------------------------------------------------------

def _export_date(value) -> str:
    """ArcGIS epoch-ms -> the portal CSV's `2026/09/16 04:00:00+00`."""
    # pandas stores a null in an otherwise-numeric column as NaN, not None.
    if value is None or value == "" or pd.isna(value):
        return ""
    stamp = dt.datetime.fromtimestamp(int(value) / 1000, tz=dt.timezone.utc)
    return stamp.strftime("%Y/%m/%d %H:%M:%S+00")


def records_to_frame(fields: list[dict], records: list[dict]) -> pd.DataFrame:
    """Order columns as the layer declares them and format dates as the CSV does."""
    names = [f["name"] for f in fields]
    date_fields = {f["name"] for f in fields if f.get("type") == "esriFieldTypeDate"}
    frame = pd.DataFrame.from_records(records, columns=names)
    for name in date_fields:
        frame[name] = frame[name].map(_export_date)
    return frame


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def validate_bbl(frame: pd.DataFrame, *, expected_count: int, field_names: list[str]) -> dict:
    """Checks a candidate must pass before it can be adopted.

    Returns a report whose `passed` is False when any blocking check fails.
    Warnings are recorded but do not block.
    """
    blocking, warnings = [], []
    missing = [f for f in BBL_EXPECTED_FIELDS if f not in field_names]
    extra = [f for f in field_names if f not in BBL_EXPECTED_FIELDS]
    if missing:
        blocking.append(f"schema drift: missing fields {missing}")
    if extra:
        warnings.append(f"schema drift: new fields {extra}")
    if len(frame) != expected_count:
        blocking.append(f"row count {len(frame)} != server count {expected_count}")
    if "OBJECTID" in frame and frame["OBJECTID"].duplicated().any():
        blocking.append(f"{int(frame['OBJECTID'].duplicated().sum())} duplicate OBJECTIDs")
    if BBL_KEY in frame:
        blank_keys = int(frame[BBL_KEY].isna().sum())
        if blank_keys:
            warnings.append(f"{blank_keys} rows without {BBL_KEY}")
    statuses = frame["LICENSESTATUS"].fillna("(blank)").value_counts().to_dict() if "LICENSESTATUS" in frame else {}
    if statuses.get(ACTIVE_STATUS, 0) == 0:
        blocking.append("no Active licences in candidate")
    return {
        "passed": not blocking,
        "blocking": blocking,
        "warnings": warnings,
        "row_count": int(len(frame)),
        "status_counts": {str(k): int(v) for k, v in sorted(statuses.items())},
    }


# --------------------------------------------------------------------------
# Diff between two raw snapshots, keyed on the stable licence number
# --------------------------------------------------------------------------

def _licence_status(frame: pd.DataFrame) -> dict[str, bool]:
    """CUSTOMERNUMBER -> whether any listing of it is Active."""
    keyed = frame.dropna(subset=[BBL_KEY])
    active = keyed["LICENSESTATUS"].eq(ACTIVE_STATUS)
    return active.groupby(keyed[BBL_KEY].astype(str)).any().to_dict()


def diff_bbl(previous: pd.DataFrame, candidate: pd.DataFrame) -> dict:
    """What changed between two snapshots, at the licence level."""
    before, after = _licence_status(previous), _licence_status(candidate)
    shared = before.keys() & after.keys()
    added = after.keys() - before.keys()
    removed = before.keys() - after.keys()
    return {
        "licences_before": len(before),
        "licences_after": len(after),
        "added": len(added),
        "added_active": sum(1 for k in added if after[k]),
        "removed": len(removed),
        "removed_were_active": sum(1 for k in removed if before[k]),
        "newly_inactive": sum(1 for k in shared if before[k] and not after[k]),
        "reactivated": sum(1 for k in shared if not before[k] and after[k]),
        "active_before": sum(before.values()),
        "active_after": sum(after.values()),
    }


# --------------------------------------------------------------------------
# Snapshot storage: immutable directories plus a CURRENT pointer
# --------------------------------------------------------------------------

RAW_FILE = "raw.csv.gz"
MANIFEST_FILE = "manifest.json"
CURRENT_FILE = "CURRENT"
HISTORY_FILE = "adoptions.jsonl"


def _source_dir(root: str, source: str) -> str:
    return os.path.join(root, source)


def snapshot_path(root: str, source: str, snapshot_id: str) -> str:
    return os.path.join(_source_dir(root, source), snapshot_id)


def raw_path(root: str, source: str, snapshot_id: str) -> str:
    return os.path.join(snapshot_path(root, source, snapshot_id), RAW_FILE)


def read_manifest(root: str, source: str, snapshot_id: str) -> dict:
    with open(os.path.join(snapshot_path(root, source, snapshot_id), MANIFEST_FILE)) as handle:
        return json.load(handle)


def _write_json_atomic(path: str, payload) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(tmp, path)


def write_snapshot(root: str, source: str, frame: pd.DataFrame, manifest: dict) -> str:
    """Write raw.csv.gz and manifest.json into a new directory. Never overwrites."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot_id, suffix = stamp, 1
    while os.path.exists(snapshot_path(root, source, snapshot_id)):
        suffix += 1
        snapshot_id = f"{stamp}-{suffix}"
    directory = snapshot_path(root, source, snapshot_id)
    os.makedirs(directory)

    buffer = io.StringIO()
    frame.to_csv(buffer, index=False)
    data = buffer.getvalue().encode("utf-8")
    # mtime=0 so identical content yields identical bytes and checksum.
    with open(os.path.join(directory, RAW_FILE), "wb") as handle:
        with gzip.GzipFile(fileobj=handle, mode="wb", mtime=0) as gz:
            gz.write(data)

    manifest = dict(manifest)
    manifest.update({
        "snapshot_id": snapshot_id,
        "source": source,
        "raw_file": RAW_FILE,
        "raw_sha256": hashlib.sha256(data).hexdigest(),
        "adoption_state": "candidate",
    })
    _write_json_atomic(os.path.join(directory, MANIFEST_FILE), manifest)
    return snapshot_id


def current_snapshot(root: str, source: str) -> Optional[str]:
    try:
        with open(os.path.join(_source_dir(root, source), CURRENT_FILE)) as handle:
            value = handle.read().strip()
    except FileNotFoundError:
        return None
    return value or None


def _history(root: str, source: str) -> list[dict]:
    path = os.path.join(_source_dir(root, source), HISTORY_FILE)
    try:
        with open(path) as handle:
            return [json.loads(line) for line in handle if line.strip()]
    except FileNotFoundError:
        return []


def _set_current(root: str, source: str, snapshot_id: Optional[str], event: dict) -> None:
    source_dir = _source_dir(root, source)
    tmp = os.path.join(source_dir, f"{CURRENT_FILE}.tmp")
    with open(tmp, "w") as handle:
        handle.write((snapshot_id or "") + "\n")
    os.replace(tmp, os.path.join(source_dir, CURRENT_FILE))
    with open(os.path.join(source_dir, HISTORY_FILE), "a") as handle:
        handle.write(json.dumps(event, sort_keys=True) + "\n")


def adopt(root: str, source: str, snapshot_id: str, *, actor: str, note: str = "") -> dict:
    """Make a validated candidate CURRENT. Refuses one that failed validation."""
    manifest = read_manifest(root, source, snapshot_id)
    if not manifest.get("validation", {}).get("passed"):
        raise SnapshotError(f"{snapshot_id} failed validation; refusing to adopt")
    previous = current_snapshot(root, source)
    event = {
        "event": "adopt",
        "snapshot_id": snapshot_id,
        "previous": previous,
        "actor": actor,
        "note": note,
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    _set_current(root, source, snapshot_id, event)
    return event


def rollback(root: str, source: str, *, actor: str, note: str = "") -> dict:
    """Point CURRENT back at whatever it pointed to before the latest adoption."""
    current = current_snapshot(root, source)
    if current is None:
        raise SnapshotError("nothing adopted; nothing to roll back")
    adoptions = [e for e in _history(root, source) if e.get("event") == "adopt" and e.get("snapshot_id") == current]
    if not adoptions:
        raise SnapshotError(f"no adoption record for {current}")
    previous = adoptions[-1].get("previous")
    event = {
        "event": "rollback",
        "snapshot_id": previous,
        "from": current,
        "actor": actor,
        "note": note,
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    _set_current(root, source, previous, event)
    return event


# --------------------------------------------------------------------------
# One-call BBL fetch
# --------------------------------------------------------------------------

def fetch_bbl_candidate(client: ArcGISClient, root: str = DEFAULT_SNAPSHOT_ROOT, *,
                        layer_url: str = BBL_LAYER_URL,
                        progress: Optional[Callable[[int], None]] = None) -> tuple[str, dict]:
    """Fetch the whole BBL layer into a new candidate snapshot.

    Blocks on a mid-fetch republication: the server count and DATAREFRESHEDON
    are read before and after, and must agree. The candidate is written even
    when validation fails, so the failure is inspectable, but `adopt` refuses it.
    """
    info = client.layer_info(layer_url)
    fields = info.get("fields") or []
    if not fields:
        raise SnapshotError("layer metadata has no fields")
    field_names = [f["name"] for f in fields]
    count_before = client.count(layer_url)
    started = dt.datetime.now(dt.timezone.utc)
    records = client.fetch_all(layer_url, object_id_field=info.get("objectIdField") or "OBJECTID",
                               page_size=int(info.get("maxRecordCount") or 2000), progress=progress)
    count_after = client.count(layer_url)
    if count_after != count_before:
        raise SnapshotError(f"layer changed during fetch ({count_before} -> {count_after}); retry later")

    frame = records_to_frame(fields, records)
    refreshed = sorted(set(frame["DATAREFRESHEDON"].dropna())) if "DATAREFRESHEDON" in frame else []
    validation = validate_bbl(frame, expected_count=count_before, field_names=field_names)
    if len(refreshed) > 1:
        validation["blocking"].append(f"mixed DATAREFRESHEDON values {refreshed[:3]}...; republished mid-fetch")
        validation["passed"] = False

    root_current = current_snapshot(root, "bbl")
    comparison = None
    if root_current:
        previous = pd.read_csv(raw_path(root, "bbl", root_current), dtype=str, low_memory=False)
        comparison = {"against": root_current, **diff_bbl(previous, frame.astype({BBL_KEY: str}))}

    manifest = {
        "agency": "DC Department of Licensing and Consumer Protection (via DC GIS)",
        "dataset": "Basic Business Licenses",
        "endpoint": layer_url,
        "query": {"where": "1=1", "outFields": "*", "pagination": "keyset on OBJECTID"},
        "connector_version": CONNECTOR_VERSION,
        "retrieval_started": started.isoformat(timespec="seconds"),
        "retrieval_finished": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "requests_made": client.requests_made,
        "server_count": count_before,
        "source_refreshed_on": refreshed[-1] if refreshed else None,
        "layer_fields": field_names,
        "validation": validation,
        "comparison": comparison,
    }
    snapshot_id = write_snapshot(root, "bbl", frame, manifest)
    return snapshot_id, read_manifest(root, "bbl", snapshot_id)


# --------------------------------------------------------------------------
# Any other layer: URL + expected fields + key
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class LayerSource:
    """A DC GIS layer snapshotted the same way as the BBL feed."""

    name: str
    layer_url: str
    expected_fields: tuple
    key: str
    agency: str
    dataset: str
    out_fields: tuple = ()  # empty: every field


MAR_ADDRESS_POINTS = LayerSource(
    name="mar",
    layer_url="https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Location_WebMercator/FeatureServer/0",
    expected_fields=("OBJECTID", "MAR_ID", "ADDRESS", "ADDRESS_NUMBER", "ADDRESS_NUMBER_SUFFIX",
                     "STREET_NAME", "STREET_TYPE", "QUADRANT", "ZIPCODE", "SSL", "HAS_CONDO", "STATUS"),
    key="MAR_ID",
    agency="DC Office of the Chief Technology Officer (Master Address Repository)",
    dataset="Address Points",
)

_PROPERTY_AND_LAND = "https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Property_and_Land_WebMercator/MapServer"

# The owner of record per tax lot. A condo unit is its own lot (lot 2000 and
# up in the building's square), so unit owners appear here one row per unit.
OTR_ITSPE = LayerSource(
    name="itspe",
    layer_url=f"{_PROPERTY_AND_LAND}/53",
    expected_fields=("OBJECTID", "SSL", "SQUARE", "SUFFIX", "LOT", "PREMISEADD", "UNITNUMBER",
                     "OWNERNAME", "OWNNAME2", "CAREOFNAME", "ADDRESS1", "ADDRESS2", "CITYSTZIP",
                     "SALEDATE", "DEEDDATE", "EXTRACTDAT", "USECODE"),
    key="SSL",
    agency="DC Office of Tax and Revenue",
    dataset="Integrated Tax System Public Extract (ITSPE)",
    out_fields=("OBJECTID", "SSL", "SQUARE", "SUFFIX", "LOT", "PREMISEADD", "UNITNUMBER",
                "OWNERNAME", "OWNNAME2", "CAREOFNAME", "ADDRESS1", "ADDRESS2", "CITYSTZIP",
                "SALEDATE", "DEEDDATE", "EXTRACTDAT", "USECODE"),
)

# Condo unit lot -> the building's MAR address point.
OTR_CONDO_RELATE = LayerSource(
    name="condorelate",
    layer_url=f"{_PROPERTY_AND_LAND}/52",
    expected_fields=("OBJECTID", "SSL", "REGIME", "REGIME_ID", "NAME", "UNITNUM", "MARUNITNUM", "MAR_ID"),
    key="SSL",
    agency="DC Office of Tax and Revenue",
    dataset="CONDORELATE",
)


# DSLBD's Certified Business Enterprise list: the same columns as the portal's
# CSV export, so scripts/build_reference_from_dslbd.py reads either one.
DSLBD_CBE = LayerSource(
    name="dslbd",
    layer_url=("https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/"
               "Business_Licensing_and_Grants_WebMercator/MapServer/33"),
    expected_fields=("OBJECTID", "CERTIFICATIONNUMBER", "BUSINESSNAME", "ADDRESS",
                     "EXPIRATIONDATE", "MAR_ID"),
    key="CERTIFICATIONNUMBER",
    agency="DC Department of Small and Local Business Development",
    dataset="Certified Business Enterprise",
)


def validate_layer(frame: pd.DataFrame, source: LayerSource, *, expected_count: int,
                   field_names: list[str]) -> dict:
    """Blocking: missing expected fields, a count mismatch, an empty frame."""
    blocking, warnings = [], []
    missing = [f for f in source.expected_fields if f not in field_names]
    if missing:
        blocking.append(f"schema drift: missing fields {missing}")
    if len(frame) != expected_count:
        blocking.append(f"row count {len(frame)} != server count {expected_count}")
    if frame.empty:
        blocking.append("candidate is empty")
    if source.key in frame:
        blank = int(frame[source.key].isna().sum())
        dupes = int(frame[source.key].dropna().duplicated().sum())
        if blank:
            warnings.append(f"{blank} rows without {source.key}")
        if dupes:
            warnings.append(f"{dupes} duplicate {source.key} values")
    return {"passed": not blocking, "blocking": blocking, "warnings": warnings, "row_count": int(len(frame))}


def fetch_layer_candidate(client: ArcGISClient, source: LayerSource, root: str = DEFAULT_SNAPSHOT_ROOT, *,
                          progress: Optional[Callable[[int], None]] = None) -> tuple[str, dict]:
    """Fetch a whole layer into a new candidate snapshot under `root/source.name`."""
    info = client.layer_info(source.layer_url)
    fields = info.get("fields") or []
    if not fields:
        raise SnapshotError("layer metadata has no fields")
    field_names = [f["name"] for f in fields]
    if source.out_fields:
        fields = [f for f in fields if f["name"] in source.out_fields]
    count_before = client.count(source.layer_url)
    started = dt.datetime.now(dt.timezone.utc)
    records = client.fetch_all(source.layer_url, object_id_field=info.get("objectIdField") or "OBJECTID",
                               page_size=int(info.get("maxRecordCount") or 2000),
                               out_fields=",".join(source.out_fields) or "*", progress=progress)
    count_after = client.count(source.layer_url)
    if count_after != count_before:
        raise SnapshotError(f"layer changed during fetch ({count_before} -> {count_after}); retry later")
    frame = records_to_frame(fields, records)
    manifest = {
        "agency": source.agency,
        "dataset": source.dataset,
        "endpoint": source.layer_url,
        "query": {"where": "1=1", "outFields": "*", "pagination": "keyset on OBJECTID"},
        "connector_version": CONNECTOR_VERSION,
        "retrieval_started": started.isoformat(timespec="seconds"),
        "retrieval_finished": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "requests_made": client.requests_made,
        "server_count": count_before,
        "layer_fields": field_names,
        "validation": validate_layer(frame, source, expected_count=count_before, field_names=field_names),
    }
    snapshot_id = write_snapshot(root, source.name, frame, manifest)
    return snapshot_id, read_manifest(root, source.name, snapshot_id)


# --------------------------------------------------------------------------
# RentRegistry: daily CSV exports listed by the portal's ListExports endpoint
# --------------------------------------------------------------------------

# The endpoint rentregistry.dc.gov/data-exports/ calls to list its files. It
# returns, per dataset, the newest export's name, blob URL, size and time.
RENTREGISTRY_LIST_URL = (
    "https://rccd-rentregistry-export-prod-c4c8bndgambyfxg8.eastus-01.azurewebsites.net/api/ListExports"
)
RENTREGISTRY_DATASETS = ("registrations", "registered_accommodations", "housing_accommodation_units")

# A new export this much smaller than the adopted one is held back as suspect.
RENTREGISTRY_MAX_SHRINK = 0.10


def latest_rentregistry_export(session, dataset: str, timeout: int = 60) -> dict:
    response = session.get(RENTREGISTRY_LIST_URL, timeout=timeout)
    response.raise_for_status()
    entries = response.json().get(dataset) or []
    if not entries:
        raise SnapshotError(f"ListExports lists no {dataset} export")
    return max(entries, key=lambda e: e.get("lastModified", ""))


def fetch_rentregistry_candidate(session, root: str = DEFAULT_SNAPSHOT_ROOT, *,
                                 dataset: str = "registrations", required_columns=(),
                                 key: str = "ID", timeout: int = 300) -> Optional[tuple[str, dict]]:
    """Snapshot the newest export of `dataset`, or return None when CURRENT
    already holds that file. Validation blocks missing required columns, an
    empty file, and a shrink of more than RENTREGISTRY_MAX_SHRINK against
    CURRENT; the caller adopts."""
    source = f"rentregistry_{dataset}"
    entry = latest_rentregistry_export(session, dataset)
    current = current_snapshot(root, source)
    previous = read_manifest(root, source, current) if current else None
    if previous and previous.get("source_file") == entry["name"]:
        return None

    started = dt.datetime.now(dt.timezone.utc)
    response = session.get(entry["url"], timeout=timeout)
    response.raise_for_status()
    frame = pd.read_csv(io.BytesIO(response.content), dtype=str, keep_default_na=False, low_memory=False)

    blocking, warnings = [], []
    missing = [c for c in required_columns if c not in frame.columns]
    if missing:
        blocking.append(f"schema drift: missing fields {missing}")
    if frame.empty:
        blocking.append("candidate is empty")
    if previous:
        before = int(previous["validation"]["row_count"])
        if before and len(frame) < before * (1 - RENTREGISTRY_MAX_SHRINK):
            blocking.append(f"row count fell {before} -> {len(frame)}")
    if key in frame:
        dupes = int(frame[key][frame[key] != ""].duplicated().sum())
        if dupes:
            warnings.append(f"{dupes} duplicate {key} values")

    manifest = {
        "agency": "DC Department of Housing and Community Development (RentRegistry)",
        "dataset": dataset,
        "endpoint": RENTREGISTRY_LIST_URL,
        "source_file": entry["name"],
        "source_url": entry["url"],
        "source_last_modified": entry.get("lastModified"),
        "source_size": entry.get("size"),
        "connector_version": CONNECTOR_VERSION,
        "retrieval_started": started.isoformat(timespec="seconds"),
        "retrieval_finished": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "layer_fields": list(frame.columns),
        "validation": {"passed": not blocking, "blocking": blocking, "warnings": warnings,
                       "row_count": int(len(frame))},
    }
    snapshot_id = write_snapshot(root, source, frame, manifest)
    return snapshot_id, read_manifest(root, source, snapshot_id)
