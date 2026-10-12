"""Step 3: override-rate report per snapshot and the daily spot-check queue."""

import sqlite3

import pandas as pd
import pytest

from src.drift import override_rate_by_snapshot, spot_check_queue
from src.review import Decision
from src.service import Service
from src.store import Store, StoreCorruptError

REFERENCE = pd.DataFrame(columns=["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"])

ROWS = [
    {"complaint_id": "A", "entered_business_name": "Acme", "entered_address": "1 Main St NW"},
    {"complaint_id": "B", "entered_business_name": "Bobs", "entered_address": "2 Main St NW"},
    {"complaint_id": "C", "entered_business_name": "Cafe", "entered_address": "3 Main St NW"},
    {"complaint_id": "D", "entered_business_name": "Dry", "entered_address": "4 Main St NW"},
    {"complaint_id": "E", "entered_business_name": "Eats", "entered_address": "5 Main St NW"},
]


def _matcher(frame):
    out = frame.copy()
    out["entity_id"] = ["E1", "E2", "E3", "", "E5"][: len(out)]
    out["suggested_entity_id"] = ["", "", "", "E4", ""][: len(out)]
    out["suggested_name"] = ["Acme Inc", "Bobs LLC", "Cafe Co", "Dry Co", "Eats Co"][: len(out)]
    out["confidence"] = ["HIGH", "HIGH", "MEDIUM", "REVIEW", "HIGH"][: len(out)]
    out["review_bucket"] = ["auto", "auto", "verify", "choose", "auto"][: len(out)]
    out["row_key"] = out["complaint_id"]
    return out


def _reviewed(path):
    service = Service(Store(str(path)), REFERENCE, "snap-1", matcher=_matcher)
    batch = service.intake(ROWS, "march.csv")
    service.match(batch)
    service.decide(batch, Decision(row_key="A", action="accept", entity_id="E1", reviewer="r"))   # agrees
    service.decide(batch, Decision(row_key="B", action="correct", entity_id="E9", reviewer="r"))  # auto overridden
    service.decide(batch, Decision(row_key="C", action="unresolved", reviewer="r"))               # rejected
    service.decide(batch, Decision(row_key="D", action="accept", entity_id="E4", reviewer="r"))   # takes suggestion
    return service.store


def test_override_rate_counts_disagreement_with_the_proposal(tmp_path):
    report = override_rate_by_snapshot(_reviewed(tmp_path / "s.sqlite"))
    row = report.iloc[0]
    assert row.snapshot_id == "snap-1"
    assert (row.decisions, row.overrides, row.override_rate) == (4, 2, 0.5)
    assert (row.auto_decisions, row.auto_overrides, row.auto_override_rate) == (2, 1, 0.5)
    assert row.no_match_result == 0


def test_override_rate_is_split_by_snapshot_and_uses_the_latest_decision(tmp_path):
    store = _reviewed(tmp_path / "s.sqlite")
    service = Service(store, REFERENCE, "snap-2", matcher=_matcher)
    batch = service.intake(ROWS[:2], "april.csv")
    service.match(batch)
    service.decide(batch, Decision(row_key="A", action="correct", entity_id="X", reviewer="r"))
    service.decide(batch, Decision(row_key="A", action="accept", entity_id="E1", reviewer="r"))  # changed mind
    report = override_rate_by_snapshot(store).set_index("snapshot_id")
    assert report.loc["snap-2", "decisions"] == 1 and report.loc["snap-2", "overrides"] == 0
    assert report.loc["snap-1", "decisions"] == 4


def test_cleared_decisions_and_imports_without_a_result_are_not_overrides(tmp_path):
    store = _reviewed(tmp_path / "s.sqlite")
    store.clear_decision("march", "B")
    store.record_decision("legacy", Decision(row_key="Z", action="accept", entity_id="E1"), None, event="import_json")
    report = override_rate_by_snapshot(store).set_index("snapshot_id")
    assert report.loc["snap-1", "decisions"] == 3
    assert report.loc["unversioned", "no_match_result"] == 1 and report.loc["unversioned", "decisions"] == 0


def test_empty_store_gives_an_empty_report(tmp_path):
    assert override_rate_by_snapshot(Store(str(tmp_path / "e.sqlite"))).empty


def test_spot_check_samples_only_undecided_auto_rows(tmp_path):
    store = _reviewed(tmp_path / "s.sqlite")
    queue = spot_check_queue(store, "2026-10-11", n=10)
    assert list(queue.row_key) == ["E"]  # A and B are decided; C, D are not auto
    assert queue.iloc[0].proposed_entity_id == "E5" and queue.iloc[0].entered_business_name == "Eats"
    assert queue.iloc[0].snapshot_id == "snap-1"


def _many(path, count=200):
    rows = [{"complaint_id": f"R{i}", "entered_business_name": f"N{i}", "entered_address": "x"} for i in range(count)]

    def matcher(frame):
        out = frame.copy()
        out["entity_id"] = [f"E{i}" for i in range(len(out))]
        out["review_bucket"] = "auto"
        out["row_key"] = out["complaint_id"]
        return out

    service = Service(Store(str(path)), REFERENCE, "snap-1", matcher=matcher)
    batch = service.intake(rows, "big.csv")
    service.match(batch)
    return service, batch


def test_spot_check_is_deterministic_per_day_and_varies_across_days(tmp_path):
    service, _ = _many(tmp_path / "s.sqlite")
    today = list(spot_check_queue(service.store, "2026-10-11", n=20).row_key)
    assert len(today) == 20 and len(set(today)) == 20
    assert today == list(spot_check_queue(service.store, "2026-10-11", n=20).row_key)
    assert today != list(spot_check_queue(service.store, "2026-10-12", n=20).row_key)


def test_a_reviewed_spot_check_leaves_the_queue_and_enters_the_rate(tmp_path):
    service, batch = _many(tmp_path / "s.sqlite")
    first = spot_check_queue(service.store, "2026-10-11", n=20).iloc[0]
    service.decide(batch, Decision(row_key=first.row_key, action="correct", entity_id="WRONG", reviewer="r"))
    assert first.row_key not in set(spot_check_queue(service.store, "2026-10-11", n=20).row_key)
    report = override_rate_by_snapshot(service.store).iloc[0]
    assert (report.auto_decisions, report.auto_overrides) == (1, 1)


def test_read_only_store_never_writes_or_creates(tmp_path):
    path = tmp_path / "s.sqlite"
    _reviewed(path).close()
    before = path.read_bytes()
    store = Store(str(path), read_only=True)
    override_rate_by_snapshot(store)
    spot_check_queue(store, "2026-10-11")
    with pytest.raises(sqlite3.OperationalError):
        store.set_meta("k", "v")
    store.close()
    assert path.read_bytes() == before
    with pytest.raises(StoreCorruptError):
        Store(str(tmp_path / "missing.sqlite"), read_only=True)
    assert not (tmp_path / "missing.sqlite").exists()


def test_script_prints_the_report_and_writes_the_queue(tmp_path, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location("drift_report", "scripts/drift_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = tmp_path / "s.sqlite"
    _reviewed(path).close()
    out = tmp_path / "q.csv"
    assert module.main(["--store", str(path), "--spot-check-out", str(out), "--day", "2026-10-11"]) == 0
    text = capsys.readouterr().out
    assert "snap-1" in text and "0.5" in text and "1 rows" in text
    assert list(pd.read_csv(out).row_key) == ["E"]
