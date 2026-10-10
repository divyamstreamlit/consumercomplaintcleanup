"""Step 2 acceptance: the SQLite store and the intake -> match -> decide -> export service."""

import json
import sqlite3

import pandas as pd
import pytest

from src.labels import labelled_pairs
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


# -- AI feedback --------------------------------------------------------------

# The schema as it stood at version 2, before ai_feedback: a literal copy, so
# the migration test does not depend on the code it tests.
_V2_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE batches (
    batch_id TEXT PRIMARY KEY, source_name TEXT NOT NULL, dataset TEXT NOT NULL,
    input_fingerprint TEXT NOT NULL, snapshot_id TEXT NOT NULL, created_at TEXT NOT NULL,
    UNIQUE (input_fingerprint, snapshot_id)
);
CREATE TABLE complaints (
    batch_id TEXT NOT NULL REFERENCES batches(batch_id), row_key TEXT NOT NULL,
    position INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (batch_id, row_key, position)
);
CREATE TABLE match_results (
    batch_id TEXT PRIMARY KEY REFERENCES batches(batch_id), result_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE decisions (
    dataset TEXT NOT NULL, row_key TEXT NOT NULL, batch_id TEXT, action TEXT NOT NULL,
    entity_id TEXT NOT NULL DEFAULT '', name TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
    party_role TEXT NOT NULL DEFAULT '', evidence_source TEXT NOT NULL DEFAULT '',
    source_record_id TEXT NOT NULL DEFAULT '', control_group_id TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '', reviewer TEXT NOT NULL DEFAULT '', decided_at TEXT NOT NULL,
    PRIMARY KEY (dataset, row_key)
);
CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, dataset TEXT NOT NULL, row_key TEXT NOT NULL,
    batch_id TEXT, event TEXT NOT NULL, before TEXT, after TEXT, reviewer TEXT NOT NULL DEFAULT '',
    snapshot_id TEXT, candidates TEXT
);
"""

_ANSWER = {
    "llm_status": "ok", "llm_lane": "storefront", "llm_model": "m/x", "llm_prompt_version": "v1",
    "llm_triage": "likely_accept", "llm_choice_entity_id": "BL1", "llm_choice_party_id": "",
}


def _feedback_service(tmp_path, registry_df, matcher):
    service = _service(tmp_path / "fb.sqlite", registry_df, matcher)
    batch = service.intake(COMPLAINTS, "march.csv")
    return service, batch


def test_a_version_2_store_gains_the_feedback_table_and_keeps_its_rows(tmp_path):
    import src.store as store_module

    path = tmp_path / "v2.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(_V2_SCHEMA)
    conn.execute("INSERT INTO meta VALUES ('schema_version', '2')")
    conn.execute("INSERT INTO decisions (dataset, row_key, action, decided_at) VALUES ('m', 'K', 'accept', 't')")
    conn.execute("INSERT INTO audit_log (at, dataset, row_key, event) VALUES ('t', 'm', 'K', 'decide')")
    conn.commit()
    assert "ai_feedback" not in {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    conn.close()

    store = Store(str(path))
    assert store.get_meta("schema_version") == store_module.SCHEMA_VERSION == "4"
    assert store.get_decision("m", "K").action == "accept"
    assert [e["event"] for e in store.audit("m")] == ["decide"]
    assert store.ai_feedback() == []
    store.record_ai_feedback("m", "K", "helpful", "r")
    store.close()
    assert Store(str(path)).get_ai_feedback("m", "K", "r")["verdict"] == "helpful"  # reopening is a no-op


def test_a_version_3_store_gains_the_brand_merge_table_and_keeps_its_rows(tmp_path):
    """Version 4 added brand_merge_decisions; opening a version 3 store adds it
    and keeps every decision and feedback row."""
    import src.store as store_module

    path = tmp_path / "v3mig.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(_V2_SCHEMA)
    conn.executescript(store_module._AI_FEEDBACK_DDL + ";")
    conn.execute("INSERT INTO meta VALUES ('schema_version', '3')")
    conn.execute("INSERT INTO decisions (dataset, row_key, action, decided_at) VALUES ('m', 'K', 'accept', 't')")
    conn.commit()
    assert "brand_merge_decisions" not in {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    conn.close()

    store = Store(str(path))
    assert store.get_meta("schema_version") == "4"
    assert store.get_decision("m", "K").action == "accept"
    assert store.brand_merge_decisions() == {}
    store.record_brand_merge_decision("B", "A", "REJECTED", reviewer="r")
    store.close()
    assert Store(str(path)).brand_merge_decisions() == {frozenset(("A", "B")): "REJECTED"}


def test_a_version_3_store_that_lost_its_feedback_table_raises(tmp_path):
    path = tmp_path / "v3.sqlite"
    Store(str(path)).close()
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE ai_feedback")
    conn.commit()
    conn.close()
    with pytest.raises(StoreCorruptError, match="ai_feedback"):
        Store(str(path))


def test_a_version_2_store_missing_a_core_table_still_raises(tmp_path):
    path = tmp_path / "v2bad.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(_V2_SCHEMA.replace("CREATE TABLE decisions", "CREATE TABLE not_decisions"))
    conn.execute("INSERT INTO meta VALUES ('schema_version', '2')")
    conn.commit()
    conn.close()
    with pytest.raises(StoreCorruptError, match="decisions"):
        Store(str(path))


def test_feedback_is_stored_with_the_suggestion_it_judged(tmp_path, registry_df, matcher):
    service, batch = _feedback_service(tmp_path, registry_df, matcher)
    saved = service.record_ai_feedback(batch, "T1", "helpful", _ANSWER, reviewer="ana")
    assert saved["dataset"] == "march" and saved["batch_id"] == batch and saved["row_key"] == "T1"
    assert (saved["model"], saved["prompt_version"], saved["llm_lane"]) == ("m/x", "v1", "storefront")
    assert (saved["llm_choice_id"], saved["llm_triage"], saved["reviewer"]) == ("BL1", "likely_accept", "ana")
    assert saved["verdict"] == "helpful" and saved["at"]
    assert service.ai_feedback(batch, "T1", "ana")["verdict"] == "helpful"
    assert service.ai_feedback(batch, "T1", "someone else") is None


def test_a_housing_pick_is_stored_by_its_party_id(tmp_path, registry_df, matcher):
    service, batch = _feedback_service(tmp_path, registry_df, matcher)
    record = {**_ANSWER, "llm_lane": "housing", "llm_choice_entity_id": "", "llm_choice_party_id": "P7"}
    assert service.record_ai_feedback(batch, "T1", "wrong", record)["llm_choice_id"] == "P7"


def test_a_second_press_replaces_the_reviewers_verdict_and_the_audit_keeps_both(tmp_path, registry_df, matcher):
    """One current verdict per reviewer per complaint, so a flip or a double
    click is not counted twice; the audit log keeps every press."""
    service, batch = _feedback_service(tmp_path, registry_df, matcher)
    service.record_ai_feedback(batch, "T1", "helpful", _ANSWER, reviewer="ana")
    service.record_ai_feedback(batch, "T1", "wrong", _ANSWER, reviewer="ana")
    service.record_ai_feedback(batch, "T1", "helpful", _ANSWER, reviewer="ben")
    rows = service.store.ai_feedback("march")
    assert [(r["reviewer"], r["verdict"]) for r in rows] == [("ana", "wrong"), ("ben", "helpful")]
    events = [e for e in service.store.audit("march") if e["event"] == "ai_feedback"]
    assert [(json.loads(e["after"])["verdict"], e["before"] and json.loads(e["before"])["verdict"])
            for e in events] == [("helpful", None), ("wrong", "helpful"), ("helpful", None)]
    assert [e["reviewer"] for e in events] == ["ana", "ana", "ben"]


def test_feedback_rejects_bad_input(tmp_path, registry_df, matcher):
    service, batch = _feedback_service(tmp_path, registry_df, matcher)
    with pytest.raises(ValueError, match="verdict"):
        service.record_ai_feedback(batch, "T1", "great", _ANSWER)
    with pytest.raises(ValueError, match="answered"):
        service.record_ai_feedback(batch, "T1", "helpful", {**_ANSWER, "llm_status": "http_error"})
    with pytest.raises(KeyError):
        service.record_ai_feedback("nope", "T1", "helpful", _ANSWER)
    with pytest.raises(KeyError):
        service.record_ai_feedback(batch, "no-such-row", "helpful", _ANSWER)
    assert service.store.ai_feedback() == [] and service.store.audit() == []
    with pytest.raises(sqlite3.IntegrityError):  # the table refuses a verdict the code does not
        service.store.conn.execute(
            "INSERT INTO ai_feedback (at, dataset, row_key, verdict) VALUES ('t', 'd', 'k', 'meh')")


def test_feedback_never_changes_a_decision_or_the_export(tmp_path, registry_df, matcher):
    """D9: a verdict on the AI is evidence about the AI, not about the complaint."""
    service, batch = _feedback_service(tmp_path, registry_df, matcher)
    result = service.match(batch)
    service.decide(batch, Decision(row_key="T1", action=ACTION_ACCEPT, entity_id=str(result.entity_id[0]),
                                   reviewer="ana", decided_at="2026-10-03T09:00:00+00:00"))
    service.decide(batch, Decision(row_key="T2", action=ACTION_CORRECT, entity_id="BL65003105",
                                   reviewer="ana", decided_at="2026-10-03T09:01:00+00:00"))
    before_export = service.export(batch).to_csv(index=False)
    before_decisions = service.decisions(batch).decisions
    before_pairs = labelled_pairs(service.store)

    for row_key in ("T1", "T2", "T3"):  # decided and undecided rows alike
        service.record_ai_feedback(batch, row_key, "wrong", _ANSWER, reviewer="ana")
    service.record_ai_feedback(batch, "T1", "helpful", _ANSWER, reviewer="ana")

    assert service.export(batch).to_csv(index=False) == before_export
    assert service.decisions(batch).decisions == before_decisions
    pd.testing.assert_frame_equal(labelled_pairs(service.store), before_pairs)
    service.store.close()
    reopened = Service(Store(str(tmp_path / "fb.sqlite")), registry_df, "snap-test",
                       matcher=lambda frame: pytest.fail("reload must not re-run the pipeline"))
    assert reopened.export(batch).to_csv(index=False) == before_export


def test_stored_batch_keeps_complaint_ids_and_blanks_as_submitted(tmp_path):
    """A case number like 00123 is the Salesforce upsert key; reading the
    stored batch back must not turn it into 123, nor a blank into NaN."""
    import pandas as pd

    from src.service import Service
    from src.store import Store

    service = Service(Store(str(tmp_path / "s.sqlite")), pd.DataFrame(), snapshot_id="t",
                      matcher=lambda frame: frame.assign(confidence="REVIEW"))
    submitted = pd.DataFrame({"complaint_id": ["00123", "00124"], "entered_business_name": ["CVS", "Giant"],
                              "entered_address": ["1403 14th St NW", ""]})
    back = service.complaints(service.intake(submitted, "ids.csv"))
    assert list(back["complaint_id"]) == ["00123", "00124"]
    assert list(back["entered_address"]) == ["1403 14th St NW", ""]


def test_the_reviewer_a_decision_is_recorded_with_lands_in_the_row_and_its_audit(tmp_path, registry_df, matcher):
    """The path the app's Confirm button takes (service.decisions(batch).record):
    the reviewer on the Decision is kept in the decisions row and in the audit
    log, and both survive a reload."""
    path = tmp_path / "s.sqlite"
    service = _service(path, registry_df, matcher)
    batch = service.intake(COMPLAINTS, "march.csv")
    service.decisions(batch).record(Decision(row_key="T1", action=ACTION_ACCEPT, entity_id="BL1", reviewer="Ana"))
    service.store.close()

    reloaded = Service(Store(str(path)), registry_df, "snap-test",
                       matcher=lambda frame: pytest.fail("reload must not re-run the pipeline"))
    assert reloaded.decisions(batch).get("T1").reviewer == "Ana"
    assert [(e["event"], e["reviewer"]) for e in reloaded.store.audit("march")] == [("decide", "Ana")]
