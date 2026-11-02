"""Shared source list for the residential relationship reference.

Both the Streamlit app (app.py) and the headless CLI (scripts/clean_batch.py)
need to load the *same* set of residential relationship files and invalidate
their caches on the *same* condition. Before this module existed, each caller
built its own single-path cache key, so adding a second source (the DHCD Rent
Registry adapter alongside the existing DC Basic Business License extract)
risked one caller noticing a rebuilt file and the other silently serving a
stale cached index. Centralizing the path list, the cache-key function, and
the loader here means there is exactly one place that can get this wrong.

Kept dependency-light (pandas only, no Streamlit) so scripts/clean_batch.py
can import it without pulling in the reviewer UI stack.
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path

import pandas as pd

from src.mar_geocode import load_current as load_mar_geocoder
from src.registry_snapshot import DEFAULT_SNAPSHOT_ROOT, MAR_ADDRESS_POINTS, current_snapshot
from src.residential import ResidentialIndex

# BBL first, RentRegistry second. Both share the identical 22-column schema
# and the identical `mar:<MAR ID>` property_id key space (see
# data/reference/RESIDENTIAL_SOURCE.md), so they concatenate cleanly and
# ResidentialIndex's own (property_id, party_id, party_role) dedup handles
# any overlap. An absent path is not an error, but build_index warns about
# it: a checkout that never ran a builder would otherwise lose that source's
# candidates with nothing to say so.
class MissingResidentialSourceWarning(UserWarning):
    """A listed residential source file is absent, so its candidates are missing."""


RESIDENTIAL_SOURCE_PATHS: tuple[str, ...] = (
    "data/reference/dc_residential_relationships.csv.gz",
    "data/reference/dc_rentregistry_relationships.csv.gz",
    "data/reference/dc_otr_owner_relationships.csv.gz",
)


def sources_version(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS) -> str:
    """Cheap cache key that changes whenever ANY source is rebuilt or appears.

    Each path contributes its own `size:mtime_ns` (or the literal "missing"
    when absent) so a rebuild of either file -- not just the first one --
    invalidates a cache keyed on this string. Only when every path is absent
    does this return the bare "missing" marker, which callers use to detect
    the nothing-to-load case.
    """
    contributions = []
    any_present = False
    for path in paths:
        try:
            stat = os.stat(path)
        except OSError:
            contributions.append(f"{path}=missing")
            continue
        any_present = True
        contributions.append(f"{path}={stat.st_size}:{stat.st_mtime_ns}")
    if not any_present:
        return "missing"
    # The index also carries the MAR geocoder, so adopting a MAR snapshot invalidates it too.
    contributions.append(f"mar={current_snapshot(DEFAULT_SNAPSHOT_ROOT, MAR_ADDRESS_POINTS.name)}")
    return "|".join(contributions)


def build_index(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS, geocoder=None) -> ResidentialIndex | None:
    """Load and concatenate every existing source, or return None if none exist.

    An absent path is skipped with a MissingResidentialSourceWarning naming
    it -- each source is optional, but its absence must be visible. Reading with dtype=str/keep_default_na=False matches
    ResidentialIndex's own CSV loading so an empty cell reads as "" rather
    than NaN in either source.
    """
    frames = []
    for path in paths:
        if not os.path.exists(path):
            warnings.warn(
                f"Residential source {path!r} is missing; its relationships are not loaded. "
                "Run its builder under scripts/ to restore them.",
                MissingResidentialSourceWarning,
                stacklevel=2,
            )
            continue
        frame = pd.read_csv(Path(path), dtype=str, keep_default_na=False)
        frames.append(frame)

    if not frames:
        return None

    combined = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    return ResidentialIndex(combined, geocoder=geocoder if geocoder is not None else load_mar_geocoder())


# A pickled ResidentialIndex, geocoder included, built by
# scripts/build_residential_index.py. Loading it takes about 1s where
# build_index takes about 30s (measured 2026-11-02), which is the whole wait
# a visitor sees after the hosted demo wakes.
PREBUILT_INDEX_PATH = "data/reference/residential_index.pkl.gz"

# The code that shapes the index. A change to any of them makes a prebuilt
# file stale even when the sources are unchanged.
_INDEX_CODE_PATHS: tuple[str, ...] = (
    "src/residential.py",
    "src/clean_addresses.py",
    "src/clean_names.py",
    "src/mar_geocode.py",
    "src/residential_sources.py",
)


def prebuilt_key(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS) -> str:
    """Digest of everything a prebuilt index depends on: each source's bytes,
    the adopted MAR snapshot, and the index code. File contents, not mtimes,
    because a fresh clone gives every file a new mtime."""
    import hashlib

    digest = hashlib.sha256()
    for path in (*paths, *_INDEX_CODE_PATHS):
        digest.update(path.encode())
        try:
            with open(path, "rb") as handle:
                digest.update(hashlib.sha256(handle.read()).digest())
        except OSError:
            digest.update(b"missing")
    digest.update(str(current_snapshot(DEFAULT_SNAPSHOT_ROOT, MAR_ADDRESS_POINTS.name)).encode())
    return digest.hexdigest()


def save_prebuilt_index(index: ResidentialIndex, paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS,
                        out_path: str = PREBUILT_INDEX_PATH) -> None:
    import gzip
    import pickle

    with gzip.open(out_path, "wb", compresslevel=6) as handle:
        pickle.dump({"key": prebuilt_key(paths), "index": index}, handle, protocol=pickle.HIGHEST_PROTOCOL)


def load_or_build_index(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS,
                        prebuilt_path: str = PREBUILT_INDEX_PATH) -> ResidentialIndex | None:
    """The prebuilt index when its key matches the current inputs, else a
    fresh build_index. A stale or unreadable file is ignored, never used."""
    import gzip
    import pickle

    if os.path.exists(prebuilt_path):
        try:
            with gzip.open(prebuilt_path, "rb") as handle:
                stored = pickle.load(handle)
            if stored.get("key") == prebuilt_key(paths):
                return stored["index"]
        except Exception:
            pass
    return build_index(paths)
