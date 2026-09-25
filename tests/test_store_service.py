"""Step 2 acceptance: the SQLite store and the intake -> match -> decide -> export service."""

import json
import sqlite3

import pandas as pd
import pytest

from src.pipeline import process_complaints
from src.review import ACTION_ACCEPT, ACTION_CORRECT, ACTION_UNRESOLVED, Decision, add_review_columns
from src.service import Service, StoreDecisions, import_legacy_decisions
from src.store import Store, StoreCorruptError

COMPLAINTS = [
    {"complaint_id": "T1", "entered_business_name": "Pupatella Pizza", "entered_address": "301 Massachusetts Ave NE"},
    {"complaint_id": "T2", "entered_business_name": "Giant Food", "entered_address": ""},
    {"complaint_id": "T3", "entered_business_name": "Compass Coffee", "entered_address": "1535 7th St NW"},
    {"complaint_id": "T4", "entered_business_name": "asdfgh", "entered_address": "nowhere"},
    {"complaint_id": "T4", "entered_business_name": "Tatte Bakery", "entered_address": "Wisconsin Avenue"},
]


@pytest.fixture
def matcher(registry_df, registry_indexes):
    return lambda frame: add_review_columns(process_complaints(frame, registry_df, **registry_indexes))


def _service(path, registry_df, matcher):
    return Service(Store(str(path)), registry_df, "snap-test", matcher)


def test_round_trip_export_is_identical_after_reload(tmp_path, registry_df, matcher):
    path = tmp_path / "oag.sqlite"
    service = _service(path, registry_df, matcher)
    batch = service.intake(COMPLAINTS, source_name="march.csv")
    result = service.match(batch)
    keys = list(result["row_key"])
    assert keys == ["T1", "T2", "T3", "T4#3", "T4#4"]

    service.decide(batch, Decision(row_key="T2", action=ACTION_CORRECT, entity_id="BL65003105",
                                   reviewer="tester", decided_at="2026-09-24T12:00:00+00:00"))
    service.decide(batch, Decision(row_key="T4#3", action=ACTION_UNRESOLVED, note="junk",
                                   reviewer="tester", decided_at="2026-09-24T12:01:00+00:00"))
    service.decide(batch, Decision(row_key="T1", action=ACTION_ACCEPT, entity_id=str(result.entity_id[0]),
                                   reviewer="tester", decided_at="2026-09-24T12:02:00+00:00"))
    first = service.export(batch).to_csv(index=False)
    service.store.close()

    reloaded = Service(Store(str(path)), registry_df, "snap-test",
                       matcher=lambda frame: pytest.fail("reload must not re-run the pipeline"))
    assert reloaded.export(batch).to_csv(index=False) == first
    exported = reloaded.export(batch).set_index("row_key")
    assert exported.loc["T2", "final_entity_id"] == "BL65003105"
    assert exported.loc["T4#3", "review_status"] == ACTION_UNRESOLVED


def test_same_input_and_snapshot_is_one_batch(tmp_path, registry_df, matcher):
    service = _service(tmp_path / "s.sqlite", registry_df, matcher)
    a = service.intake(COMPLAINTS, "march.csv")
    b = service.intake(json.dumps({"complaints": COMPLAINTS}), "march.csv")
    c = service.intake(pd.DataFrame(COMPLAINTS), "march.csv")
    assert a == b == c
    assert service.store.complaint_count(a) == len(COMPLAINTS)
    other = Service(service.store, registry_df, "snap-other", matcher)
    assert other.intake(COMPLAINTS, "march.csv") != a


def test_intake_rejects_missing_columns(tmp_path, registry_df, matcher):
    service = _service(tmp_path / "s.sqlite", registry_df, matcher)
    with pytest.raises(ValueError, match="entered_address"):
        service.intake([{"entered_business_name": "x"}], "bad.csv")


def test_decisions_are_audited(tmp_path, registry_df, matcher):
    service = _service(tmp_path / "s.sqlite", registry_df, matcher)
    batch = service.intake(COMPLAINTS, "march.csv")
    service.decide(batch, Decision(row_key="T1", action=ACTION_ACCEPT, reviewer="a"))
    service.decide(batch, Decision(row_key="T1", action=ACTION_UNRESOLVED, reviewer="b"))
    service.undo(batch, "T1")
    events = [(e["event"], e["reviewer"], e["before"] is not None, e["after"] is not None)
              for e in service.store.audit("march")]
    assert events == [("decide", "a", False, True), ("decide", "b", True, True), ("clear", "", True, False)]
    assert service.decisions(batch).get("T1") is None


@pytest.mark.parametrize("content", [b"not a database at all" * 50, b""])
def test_corrupt_or_truncated_file_raises(tmp_path, content):
    path = tmp_path / "bad.sqlite"
    path.write_bytes(content)
    with pytest.raises(StoreCorruptError):
        Store(str(path))


def test_database_without_the_schema_raises(tmp_path):
    path = tmp_path / "other.sqlite"
    sqlite3.connect(path).execute("CREATE TABLE unrelated (x)").connection.commit()
    with pytest.raises(StoreCorruptError, match="missing tables"):
        Store(str(path))


def test_wrong_schema_version_raises(tmp_path):
    path = tmp_path / "v.sqlite"
    Store(str(path)).set_meta("schema_version", "999")
    with pytest.raises(StoreCorruptError, match="schema"):
        Store(str(path))


def test_legacy_json_decisions_survive_the_import(tmp_path):
    legacy = tmp_path / "review_decisions"
    legacy.mkdir()
    (legacy / "march.json").write_text(json.dumps({
        "C1": {"row_key": "C1", "action": "accept", "entity_id": "BL1", "retired_field": "x"},
        "C2": {"row_key": "C2", "action": "discard"},
        "C3": {"row_key": "C3"},  # no action: never a decision
    }))
    (legacy / "april.json").write_text(json.dumps({"A1": {"row_key": "A1", "action": "correct", "entity_id": "BL2"}}))
    store = Store(str(tmp_path / "s.sqlite"))
    store.record_decision("march", Decision(row_key="C1", action="correct", entity_id="BL9"))

    report = import_legacy_decisions(store, str(legacy))
    assert report == {"april": (1, 1), "march": (2, 2)}
    assert store.get_decision("march", "C1").entity_id == "BL9"  # the store's newer decision wins
    assert store.get_decision("april", "A1").entity_id == "BL2"
    assert import_legacy_decisions(store, str(legacy)) == {}  # one-time


def test_unreadable_legacy_file_raises_instead_of_importing_nothing(tmp_path):
    legacy = tmp_path / "review_decisions"
    legacy.mkdir()
    (legacy / "march.json").write_text("{truncated")
    with pytest.raises(json.JSONDecodeError):
        import_legacy_decisions(Store(str(tmp_path / "s.sqlite")), str(legacy))


def test_store_decisions_has_the_decision_store_interface(tmp_path):
    view = StoreDecisions(Store(str(tmp_path / "s.sqlite")), "march")
    view.record(Decision(row_key="K", action="accept"))
    assert len(view) == 1 and view.get("K").action == "accept" and "K" in view.decisions
    view.clear("K")
    assert len(view) == 0


def test_round_trip_holds_for_a_whole_label_file(tmp_path, registry_df, matcher):
    """Mixed dtypes, blanks and extra columns survive the store unchanged."""
    complaints = pd.read_csv("data/synthetic/eval_dirty_cases_1.csv")
    path = tmp_path / "s.sqlite"
    service = _service(path, registry_df, matcher)
    batch = service.intake(complaints, "eval_dirty_cases_1.csv")
    direct = matcher(complaints)
    first = service.export(batch)
    # run_id is minted fresh by every pipeline run; every other column must match.
    same = [c for c in direct.columns if c != "run_id"]
    assert first[same].to_csv(index=False) == direct[same].to_csv(index=False)
    service.store.close()
    again = _service(path, registry_df, matcher).export(batch)
    assert again.to_csv(index=False) == first.to_csv(index=False)


def test_a_version_1_store_migrates_in_place(tmp_path):
    """Version 1 had no snapshot or candidates on audit rows; opening it adds
    them and keeps every decision."""
    import src.store as store_module

    path = tmp_path / "v1.sqlite"
    v1_schema = store_module._SCHEMA.replace(",\n    snapshot_id TEXT,\n    candidates  TEXT\n", "\n")
    assert "candidates" not in v1_schema
    conn = sqlite3.connect(path)
    conn.executescript(v1_schema)
    conn.execute("INSERT INTO meta VALUES ('schema_version', '1')")
    conn.execute("INSERT INTO decisions (dataset, row_key, action, decided_at) VALUES ('m', 'K', 'accept', 't')")
    conn.commit()
    conn.close()

    store = Store(str(path))
    assert store.get_meta("schema_version") == store_module.SCHEMA_VERSION
    assert store.get_decision("m", "K").action == "accept"
    store.record_decision("m", Decision(row_key="K", action="discard"), candidates=[], snapshot_id="s")
    assert store.audit("m")[-1]["snapshot_id"] == "s"
