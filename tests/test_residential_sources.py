"""Tests for src/residential_sources.py, the shared multi-source loader.

The bug this module fixes: before it existed, both app.py and
scripts/clean_batch.py built a cache key over a single path, so a rebuild of
a *second* residential source would never invalidate the cache. These tests
are written to fail against a single-path implementation -- in particular
test_sources_version_changes_when_either_file_changes writes two files,
captures a version, changes only the *second* one, and asserts the version
changed.
"""

import time

import pandas as pd
import pytest

from src.residential import RELATIONSHIP_COLUMNS
from src.residential_sources import MissingResidentialSourceWarning, build_index, sources_version


def _relationship(**changes):
    row = {column: "" for column in RELATIONSHIP_COLUMNS}
    row.update(
        {
            "property_id": "mar:100",
            "mar_id": "100",
            "premise_address": "1000 14TH ST NW",
            "party_id": "party-1",
            "party_name": "Park View Owner LLC",
            "party_role": "owner",
            "source": "TEST",
            "source_record_id": "rec-1",
            "evidence_tier": "strong",
        }
    )
    row.update(changes)
    return row


def _write_csv(path, rows):
    pd.DataFrame(rows).to_csv(path, index=False, compression="infer")


def test_sources_version_changes_when_either_file_changes(tmp_path):
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"
    _write_csv(first, [_relationship()])
    _write_csv(second, [_relationship(party_id="party-2", source_record_id="rec-2")])

    paths = (str(first), str(second))
    version_before = sources_version(paths)

    # Touch/modify only the SECOND path. A single-path implementation keyed
    # only on `first` would not notice this and would fail this assertion --
    # that is the regression this test guards against.
    time.sleep(0.01)
    _write_csv(second, [_relationship(party_id="party-3", source_record_id="rec-3")])

    version_after = sources_version(paths)
    assert version_before != version_after


def test_sources_version_all_absent_reports_missing(tmp_path):
    paths = (str(tmp_path / "no_such_first.csv.gz"), str(tmp_path / "no_such_second.csv.gz"))
    assert sources_version(paths) == "missing"


def test_build_index_returns_none_when_all_paths_absent(tmp_path):
    paths = (str(tmp_path / "no_such_first.csv.gz"), str(tmp_path / "no_such_second.csv.gz"))
    with pytest.warns(MissingResidentialSourceWarning) as caught:
        assert build_index(paths) is None
    assert len(caught) == 2


def test_build_index_builds_from_a_single_present_path(tmp_path):
    present = tmp_path / "present.csv.gz"
    absent = tmp_path / "absent.csv.gz"
    _write_csv(present, [_relationship()])

    with pytest.warns(MissingResidentialSourceWarning, match="absent.csv.gz"):
        index = build_index((str(present), str(absent)))
    assert index is not None
    assert index.property_count == 1
    assert index.relationship_count == 1


def test_build_index_combines_both_sources_and_tags_candidates_by_source(tmp_path):
    first = tmp_path / "bbl.csv.gz"
    second = tmp_path / "rentregistry.csv.gz"
    # Same property_id, different party -- both sources' candidates must
    # surface at a shared property lookup.
    _write_csv(
        first,
        [
            _relationship(
                party_id="bbl-party-1",
                party_name="Park View Owner LLC",
                party_role="owner",
                source="DC Basic Business License (BBL)",
                source_record_id="bbl-rec-1",
            )
        ],
    )
    _write_csv(
        second,
        [
            _relationship(
                party_id="rr-party-1",
                party_name="Park View Management",
                party_role="property_manager",
                source="DC Rent Registry",
                source_record_id="rr-rec-1",
            )
        ],
    )

    index = build_index((str(first), str(second)))
    assert index is not None
    assert index.property_count == 1
    assert index.relationship_count == 2

    candidates = index.lookup(mar_id="100")
    sources = sorted(candidate.source for candidate in candidates)
    assert sources == ["DC Basic Business License (BBL)", "DC Rent Registry"]


def test_prebuilt_index_loads_when_its_key_matches(tmp_path):
    from src.residential_sources import load_or_build_index, save_prebuilt_index

    source = tmp_path / "source.csv.gz"
    _write_csv(source, [_relationship()])
    paths = (str(source),)
    prebuilt = tmp_path / "index.pkl.gz"
    save_prebuilt_index(build_index(paths, geocoder=object()), paths, str(prebuilt))

    loaded = load_or_build_index(paths, str(prebuilt))
    # Only the pickled index carries the placeholder geocoder; a rebuild loads the real one.
    assert type(loaded.geocoder) is object
    assert loaded.property_count == 1


def test_stale_prebuilt_index_is_ignored(tmp_path):
    from src.residential_sources import load_or_build_index, save_prebuilt_index

    source = tmp_path / "source.csv.gz"
    _write_csv(source, [_relationship()])
    paths = (str(source),)
    prebuilt = tmp_path / "index.pkl.gz"
    save_prebuilt_index(build_index(paths, geocoder=object()), paths, str(prebuilt))

    _write_csv(source, [_relationship(), _relationship(property_id="mar:200", mar_id="200",
                                                       source_record_id="rec-2")])
    rebuilt = load_or_build_index(paths, str(prebuilt))
    assert type(rebuilt.geocoder) is not object
    assert rebuilt.property_count == 2


def test_unreadable_prebuilt_index_falls_back_to_a_build(tmp_path):
    from src.residential_sources import load_or_build_index

    source = tmp_path / "source.csv.gz"
    _write_csv(source, [_relationship()])
    prebuilt = tmp_path / "index.pkl.gz"
    prebuilt.write_bytes(b"not a pickle")

    assert load_or_build_index((str(source),), str(prebuilt)).property_count == 1
