"""Offline geocoding of DC street addresses against a MAR Address Points snapshot.

An address resolves to a MAR address point, never to a unit: the unit is
dropped before lookup, so "1500 Mass Ave NW #512" and "1500 Massachusetts
Avenue NW" both land on the building. A condo building's point carries the
building-level SSL; unit owners hang off it (src/residential.py).

Lookup is exact on (house number, street name, street type, quadrant), with
names and types normalized by the same helpers the matcher uses. An entered
address missing its type or its quadrant resolves only when exactly one MAR
point fits what was given. Nothing fuzzy happens here: a miss is reported, not
guessed.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional

import pandas as pd

from src.clean_addresses import (
    abbreviate_directional, abbreviate_street_type, parse_address, street_name_with_prefix,
)
from src.registry_snapshot import DEFAULT_SNAPSHOT_ROOT, MAR_ADDRESS_POINTS, current_snapshot, raw_path


@dataclass(frozen=True)
class MarPoint:
    mar_id: str
    ssl: str
    address: str
    zipcode: str
    has_condo: bool


@dataclass(frozen=True)
class GeocodeResult:
    point: Optional[MarPoint]
    method: str  # exact | no_type | no_quadrant | ambiguous | not_found | unparsed


_RANGE_RE = re.compile(r"^\s*(\d+)\s*(?:-|&|,|\s)\s*(\d+)\s+(\D.*)$")


def _number(value) -> str:
    text = str(value or "").strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _key_parts(number: str, parsed: dict) -> tuple[str, str, str, str]:
    street = street_name_with_prefix(parsed).upper()
    street_type = abbreviate_street_type(str(parsed.get("StreetNamePostType", "")).strip(" ,;.")).upper()
    quadrant = abbreviate_directional(str(parsed.get("StreetNamePostDirectional", "")).strip(" ,;."))
    return number.upper(), street, street_type, quadrant


def _clean(value) -> str:
    return "" if value is None or pd.isna(value) else str(value).strip()


class MarGeocoder:
    """An in-memory index over one MAR snapshot."""

    def __init__(self, frame: pd.DataFrame, snapshot_id: str = ""):
        self.snapshot_id = snapshot_id
        self._exact: dict[tuple, list[MarPoint]] = {}
        self._no_type: dict[tuple, list[MarPoint]] = {}
        self._no_quadrant: dict[tuple, list[MarPoint]] = {}
        # Retired and temporary points share numbers with live ones; prefer ACTIVE.
        order = frame["STATUS"].fillna("").ne("ACTIVE") if "STATUS" in frame else None
        rows = frame.assign(_rank=order).sort_values("_rank", kind="stable") if order is not None else frame
        for row in rows.itertuples(index=False):
            mar_id = _number(getattr(row, "MAR_ID"))
            if not mar_id:
                continue
            number = _number(getattr(row, "ADDRESS_NUMBER")) + _clean(getattr(row, "ADDRESS_NUMBER_SUFFIX"))
            parsed = {
                "StreetName": _clean(getattr(row, "STREET_NAME")),
                "StreetNamePostType": _clean(getattr(row, "STREET_TYPE")),
                "StreetNamePostDirectional": _clean(getattr(row, "QUADRANT")),
            }
            n, street, street_type, quadrant = _key_parts(number, parsed)
            if not n or not street:
                continue
            point = MarPoint(
                mar_id=mar_id,
                # OTR's 12-character form (square, suffix padded to 4, lot), as BBL publishes it.
                ssl=_clean(getattr(row, "SSL")).upper(),
                address=_clean(getattr(row, "ADDRESS")),
                zipcode=_number(getattr(row, "ZIPCODE")),
                has_condo=_clean(getattr(row, "HAS_CONDO")).upper() == "Y",
            )
            self._exact.setdefault((n, street, street_type, quadrant), []).append(point)
            self._no_type.setdefault((n, street, quadrant), []).append(point)
            self._no_quadrant.setdefault((n, street, street_type), []).append(point)

    def __len__(self) -> int:
        return sum(len(v) for v in self._exact.values())

    def point(self, mar_id) -> Optional[MarPoint]:
        """The MAR point with this id, or None."""
        if not hasattr(self, "_by_id"):
            self._by_id = {p.mar_id: p for points in self._exact.values() for p in reversed(points)}
        return self._by_id.get(_number(mar_id))

    @staticmethod
    def _one(points: list[MarPoint]) -> Optional[MarPoint]:
        distinct = {p.mar_id: p for p in points}
        return next(iter(distinct.values())) if len(distinct) == 1 else None

    def geocode(self, address: str) -> GeocodeResult:
        # A building spanning several numbers is often entered as a range
        # ("1708 1710 T St SE", "901-905 21st St NE"); either end may be the
        # MAR point, so try each.
        span = _RANGE_RE.match(address or "")
        if span:
            for number in (span.group(1), span.group(2)):
                result = self._geocode_one(f"{number} {span.group(3)}")
                if result.point is not None:
                    return GeocodeResult(result.point, "range")
        return self._geocode_one(address)

    def _geocode_one(self, address: str) -> GeocodeResult:
        parsed = parse_address(address or "")
        if "AddressNumber" not in parsed or "StreetName" not in parsed:
            return GeocodeResult(None, "unparsed")
        n, street, street_type, quadrant = _key_parts(str(parsed["AddressNumber"]), parsed)
        if street_type and quadrant:
            hits = self._exact.get((n, street, street_type, quadrant), [])
            if hits:
                # Several points at one key are aliases of one address; take the
                # first (ACTIVE-first) rather than refusing.
                return GeocodeResult(hits[0], "exact")
            return GeocodeResult(None, "not_found")
        if quadrant:
            hits, method = self._no_type.get((n, street, quadrant), []), "no_type"
        elif street_type:
            hits, method = self._no_quadrant.get((n, street, street_type), []), "no_quadrant"
        else:
            hits, method = [p for k, v in self._no_type.items() if k[:2] == (n, street) for p in v], "no_quadrant"
        if not hits:
            return GeocodeResult(None, "not_found")
        point = self._one(hits)
        return GeocodeResult(point, method if point else "ambiguous")


def load_current(root: str = DEFAULT_SNAPSHOT_ROOT) -> Optional[MarGeocoder]:
    """The geocoder over the adopted MAR snapshot, or None if none is adopted."""
    snapshot_id = current_snapshot(root, MAR_ADDRESS_POINTS.name)
    if snapshot_id is None:
        return None
    path = raw_path(root, MAR_ADDRESS_POINTS.name, snapshot_id)
    if not os.path.exists(path):
        return None
    columns = ["MAR_ID", "ADDRESS", "ADDRESS_NUMBER", "ADDRESS_NUMBER_SUFFIX", "STREET_NAME",
               "STREET_TYPE", "QUADRANT", "ZIPCODE", "SSL", "HAS_CONDO", "STATUS"]
    frame = pd.read_csv(path, dtype=str, usecols=columns, keep_default_na=False)
    return MarGeocoder(frame, snapshot_id)


def fill_property_ids(frame: pd.DataFrame, geocoder: MarGeocoder) -> tuple[pd.DataFrame, dict]:
    """Give relationship rows without a MAR_ID the MAR point their premise address names.

    Only rows whose source published no MAR_ID change: they gain `mar_id`, a
    `mar:` property_id and, where blank, the point's SSL. A source MAR_ID is
    never overwritten. Returns the frame and counts before and after.
    """
    frame = frame.copy()
    missing = frame["mar_id"].fillna("").eq("")
    before = int(missing.sum())
    cache: dict[str, GeocodeResult] = {}
    methods: dict[str, int] = {}
    for index in frame.index[missing]:
        address = str(frame.at[index, "premise_address"])
        if address not in cache:
            cache[address] = geocoder.geocode(address)
        result = cache[address]
        methods[result.method] = methods.get(result.method, 0) + 1
        if result.point is None:
            continue
        frame.at[index, "mar_id"] = result.point.mar_id
        frame.at[index, "property_id"] = f"mar:{result.point.mar_id}"
        if not str(frame.at[index, "ssl"] or ""):
            frame.at[index, "ssl"] = result.point.ssl
    after = int(frame["mar_id"].fillna("").eq("").sum())
    return frame, {"mar_snapshot": geocoder.snapshot_id, "rows_without_mar_id_before": before,
                   "rows_without_mar_id_after": after, "geocode_methods": methods}
