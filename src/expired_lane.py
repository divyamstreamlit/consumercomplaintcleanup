"""The expired-licence lane: a reviewer-triggered second look, never automatic.

Pass one searches active licences only, exactly as it always has. When it comes
back REVIEW or NO_MATCH the reviewer may ask for this lane, which searches the
same September export's *expired* storefronts. Nothing here runs on its own and
nothing here overwrites a decision: the lane returns evidence, the reviewer
decides, and the residential lane still owns the rows it owned before.

Why a separate registry rather than one widened file
----------------------------------------------------
MEASURED 2026-09-17. Merging active and expired into a single 38,935-row
registry costs 11 regression failures and 2.10x the query time, because an
expired row competes with a live one in the same candidate pool. The clearest
case: `SAFEWAY GRAND RE-OPENING CEREMONY( HELD AT 1701 CORCORAN ST., NW)` is an
expired Special Event licence at 1701 CORCORAN ST NW, the same address as the
trading `Safeway #923`. Merged, the two tie and the row falls to REVIEW. Split,
`Safeway #923` resolves in pass one and this lane is never consulted.

A row that already matched can therefore never be displaced by an expired one,
which is the property that makes the lane safe to ship.

Confidence is capped at MEDIUM
------------------------------
An expired licence is evidence that a business once traded at an address, not
that it trades there now. HIGH would assert the latter, so `EXPIRED_CAP` lowers
it. The lane never returns HIGH however well the name scores.
"""
import os
import threading
from typing import Optional

import pandas as pd

from src.entity_group_mapping import DEFAULT_MAPPING_PATH
from src.pipeline import build_reference_indexes, process_complaints

#: Pass-one outcomes that entitle a reviewer to ask for this lane.
EXPIRED_MISS_CONFIDENCE = frozenset({"REVIEW", "NO_MATCH"})

#: The most this lane will ever claim. See the module docstring.
EXPIRED_CAP = "MEDIUM"

EXPIRED_REFERENCE_PATH = "data/reference/dc_businesses_expired.csv"

#: DSLBD businesses whose certification lapsed, kept by build_reference_from_dslbd.py.
#: A file of its own, because the BBL builder regenerates the expired file.
LAPSED_DSLBD_PATH = "data/reference/dc_dslbd_lapsed.csv"

#: How many colocated expired businesses to show before summarising the rest.
MAX_EXPIRED_ADDRESS_LEADS = 5


def load_expired_reference(path: str = EXPIRED_REFERENCE_PATH,
                           lapsed_path: str = LAPSED_DSLBD_PATH) -> Optional[pd.DataFrame]:
    """Return the expired registry plus any lapsed DSLBD rows, or None when
    the expired registry has not been built.

    A missing file disables the lane rather than failing a lookup: the active
    lane is the product, and this one is an addition to it.
    """
    try:
        expired = pd.read_csv(path, dtype={"zip": str})
    except FileNotFoundError:
        return None
    try:
        lapsed = pd.read_csv(lapsed_path, dtype={"zip": str})
    except FileNotFoundError:
        return expired
    return pd.concat([expired, lapsed], ignore_index=True)


def _cap(confidence: str) -> str:
    return EXPIRED_CAP if confidence == "HIGH" else confidence


# The prepared registry and its indexes, for the file identity they were built
# from. One entry is enough: the lane serves one registry at a time, and a
# changed file replaces the entry rather than growing a second one.
_PREPARED_LOCK = threading.Lock()
_PREPARED: dict = {}


def _file_identity(path: str):
    """Size and mtime of a file, or None when it is absent.

    Read before the file is loaded, so a write that lands during the load leaves
    the stored identity older than the content: the next call sees a different
    identity and rebuilds rather than serving the stale copy.
    """
    try:
        stat = os.stat(path)
    except FileNotFoundError:
        return None
    return (os.path.abspath(path), stat.st_size, stat.st_mtime_ns)


def _prepared_expired(path: str, lapsed_path: str):
    """Return (registry, indexes) for the files at `path`, reusing the last build
    while none of the three inputs (expired, lapsed, approved mapping) has changed.
    """
    key = (_file_identity(path), _file_identity(lapsed_path),
           _file_identity(DEFAULT_MAPPING_PATH))
    with _PREPARED_LOCK:
        if _PREPARED.get("key") == key:
            return _PREPARED["registry"], _PREPARED["indexes"]
    registry = load_expired_reference(path, lapsed_path)
    if registry is None or registry.empty:
        return None, None
    indexes = build_reference_indexes(registry, DEFAULT_MAPPING_PATH)
    with _PREPARED_LOCK:
        _PREPARED.clear()
        _PREPARED.update(key=key, registry=registry, indexes=indexes)
    return registry, indexes


def search_expired(
    entered_name: str,
    entered_address: str,
    expired_df: Optional[pd.DataFrame] = None,
    *,
    path: str = EXPIRED_REFERENCE_PATH,
    lapsed_path: str = LAPSED_DSLBD_PATH,
) -> dict:
    """Search expired licences for one entry, by name and by address.

    With `expired_df` omitted, the registry at `path` (plus `lapsed_path`) is
    loaded and its indexes are built once, then reused until one of those files
    changes. A caller that passes a DataFrame gets the same result from a fresh
    build on every call; the cached path is only a speed-up, never a different answer.

    Returns a dict the caller renders; it never mutates a pipeline result.
    `suggestions` holds name-ranked candidates, `address_businesses` holds
    expired licences recorded at the entered address whether or not the name
    matched — the second half is what reaches an entry whose name is useless,
    such as a storefront licensed under a per-location LLC named after its own
    street.
    """
    indexes = {}
    if expired_df is None:
        expired_df, indexes = _prepared_expired(path, lapsed_path)
    if expired_df is None or expired_df.empty:
        return {"available": False, "confidence": "NO_MATCH",
                "suggestions": [], "address_businesses": []}

    frame = pd.DataFrame([{
        "entered_business_name": entered_name or "",
        "entered_address": entered_address or "",
    }])
    result = process_complaints(frame, expired_df, **indexes).iloc[0]

    suggestions = []
    for i in (1, 2, 3):
        name = result.get(f"sugg_{i}_name")
        if isinstance(name, str) and name.strip():
            suggestions.append({
                "entity_id": result.get(f"sugg_{i}_entity_id"),
                "name": name,
                "address": result.get(f"sugg_{i}_address"),
                "reason": result.get(f"sugg_{i}_reason"),
            })

    leads = result.get("address_registered_businesses")
    address_businesses = []
    if isinstance(leads, str) and leads.strip():
        address_businesses = [part.strip() for part in leads.split(";") if part.strip()]
        if len(address_businesses) > MAX_EXPIRED_ADDRESS_LEADS:
            hidden = len(address_businesses) - MAX_EXPIRED_ADDRESS_LEADS
            address_businesses = (address_businesses[:MAX_EXPIRED_ADDRESS_LEADS]
                                  + [f"(+{hidden} more)"])

    confidence = _cap(str(result.get("confidence", "NO_MATCH")))
    entity_id = result.get("entity_id")
    matched = isinstance(entity_id, str) and entity_id.strip()

    return {
        "available": True,
        "confidence": confidence,
        "entity_id": entity_id if matched else None,
        "name": result.get("suggested_name") if matched else None,
        "address": result.get("suggested_address") if matched else None,
        "suggestions": suggestions,
        "address_businesses": address_businesses,
    }
