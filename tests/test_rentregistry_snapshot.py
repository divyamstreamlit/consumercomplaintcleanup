"""The RentRegistry fetcher: download only when the listed export is new,
and hold back a file that lost columns or rows. No network."""

import pandas as pd

from src import registry_snapshot as rs


class _Response:
    def __init__(self, payload=None, content=b""):
        self._payload, self.content = payload, content

    def json(self):
        return self._payload

    def raise_for_status(self):
        pass


class _Session:
    def __init__(self, name, csv_text):
        self.name, self.csv, self.downloads = name, csv_text.encode(), 0

    def get(self, url, timeout=None):
        if url == rs.RENTREGISTRY_LIST_URL:
            return _Response({"registrations": [
                {"name": "old.csv", "url": "u0", "lastModified": "2026-01-01T00:00:00Z"},
                {"name": self.name, "url": "u1", "lastModified": "2026-10-06T18:00:12Z"}]})
        self.downloads += 1
        return _Response(content=self.csv)


def _csv(n):
    return pd.DataFrame({"ID": [str(i) for i in range(n)], "Owner of the Property": "X"}).to_csv(index=False)


def test_new_export_is_snapshotted_then_skipped_until_it_changes(tmp_path):
    session = _Session("r1.csv", _csv(20))
    sid, manifest = rs.fetch_rentregistry_candidate(session, str(tmp_path), required_columns=("ID",))
    assert manifest["validation"]["passed"] and manifest["source_file"] == "r1.csv"
    rs.adopt(str(tmp_path), "rentregistry_registrations", sid, actor="test")
    assert rs.fetch_rentregistry_candidate(session, str(tmp_path)) is None
    assert session.downloads == 1


def test_missing_column_or_sharp_shrink_blocks_adoption(tmp_path):
    sid, _ = rs.fetch_rentregistry_candidate(_Session("r1.csv", _csv(20)), str(tmp_path))
    rs.adopt(str(tmp_path), "rentregistry_registrations", sid, actor="test")
    _, manifest = rs.fetch_rentregistry_candidate(
        _Session("r2.csv", _csv(10)), str(tmp_path), required_columns=("ID", "BBL MAR ID"))
    blocking = " ".join(manifest["validation"]["blocking"])
    assert "BBL MAR ID" in blocking and "20 -> 10" in blocking


def test_builder_dates_a_snapshot_from_its_manifest(tmp_path):
    from scripts.build_rentregistry_reference import _retrieved_at

    sid, _ = rs.fetch_rentregistry_candidate(_Session("registrations_2026-10-06T18-00-00-607Z.csv", _csv(3)),
                                             str(tmp_path))
    assert _retrieved_at(rs.raw_path(str(tmp_path), "rentregistry_registrations", sid)) == "2026-10-06"
    assert _retrieved_at("data/reference/registrations_2026-09-01T18-00-00-473Z.csv") == "2026-09-01"
