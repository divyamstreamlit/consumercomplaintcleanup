"""scripts/ai_feedback_report.py: reviewer verdicts on the AI, joined to their decisions."""
import csv
import hashlib
import os

import pandas as pd
import pytest

from scripts import ai_feedback_report as report
from src.review import Decision
from src.service import Service
from src.store import Store

COMPLAINTS = [
    {"complaint_id": key, "entered_business_name": f"Biz {key}", "entered_address": f"{i} Main St NW"}
    for i, key in enumerate("ABCDEFGH", 1)
]


def _record(lane="storefront", choice="", party="", triage="likely_accept", model="m1", prompt="p1"):
    return {"llm_status": "ok", "llm_lane": lane, "llm_choice_entity_id": choice, "llm_choice_party_id": party,
            "llm_triage": triage, "llm_model": model, "llm_prompt_version": prompt}


def _build(path, keep_open=False):
    """A session covering every outcome.

    A  storefront, AI picked E1, reviewer accepted E1        agrees
    B  storefront, AI picked E2, reviewer corrected to E9    wrong pick
    C  storefront, AI picked E3, reviewer: no match          wrong pick (no match)
    D  housing,    AI picked P1, reviewer chose party P1     agrees (housing)
    E  storefront, AI said none, reviewer picked E5          missed pick
    F  housing,    AI said none, reviewer: no match
    G  storefront, AI said none, reviewer discarded
    H  storefront, AI picked E8, no decision yet
    A and B were rated in March, the rest in October; A-C and E-G were decided in March, D in April.
    """
    service = Service(Store(str(path)), pd.DataFrame(), "snap", matcher=lambda f: f)
    batch = service.intake(COMPLAINTS, "march.csv")

    def decide(key, action, entity="", role="", when="2026-03-10T09:00:00+00:00"):
        service.decide(batch, Decision(row_key=key, action=action, entity_id=entity, party_role=role,
                                       reviewer="r1", decided_at=when))

    def verdict(key, value, reviewer="r1", **kwargs):
        service.record_ai_feedback(batch, key, value, _record(**kwargs), reviewer)

    decide("A", "accept", "E1")
    verdict("A", "helpful", choice="E1")
    decide("B", "correct", "E9")
    verdict("B", "wrong", choice="E2", triage="ambiguous_branch", model="m2", prompt="p2")
    decide("C", "unresolved")
    verdict("C", "wrong", choice="E3", model="m2", prompt="p2")
    decide("D", "correct", "P1", role="owner", when="2026-04-10T09:00:00+00:00")
    verdict("D", "helpful", lane="housing", party="P1", triage="ambiguous_party")
    decide("E", "correct", "E5")
    verdict("E", "wrong", triage="needs_research")
    decide("F", "unresolved")
    verdict("F", "helpful", lane="housing", triage="wrong_property")
    decide("G", "discard")
    verdict("G", "helpful", triage="not_a_dc_business")
    verdict("H", "helpful", choice="E8")
    service.store.conn.execute("UPDATE ai_feedback SET at='2026-03-12T10:00:00+00:00' WHERE row_key IN ('A', 'B')")
    service.store.conn.commit()
    if keep_open:
        return service
    service.store.conn.close()
    return batch


def _hash(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _data(path, since=""):
    conn = report.open_read_only(str(path))
    try:
        return report.collect(conn, since)
    finally:
        conn.close()


def test_the_report_counts_agreement_disagreement_and_none_rows_apart(tmp_path):
    _build(tmp_path / "s.sqlite")
    data = _data(tmp_path / "s.sqlite")
    by_key = {r["row_key"]: r["outcome"] for r in data["feedback_rows"]}
    assert by_key == {
        "A": report.AGREES, "B": report.PICKED_OTHER, "C": report.AI_PICK_NO_MATCH, "D": report.AGREES,
        "E": report.NONE_PICKED, "F": report.NONE_NO_MATCH, "G": report.NONE_DISCARD, "H": report.NO_DECISION,
    }
    text = report.render(data)
    assert "### The AI picked a candidate (4 complaint(s))" in text
    assert "| picked the AI's candidate | 2/4 (50%) small n |" in text
    assert "| picked a different candidate (wrong pick) | 1/4 (25%) small n |" in text
    assert "| recorded no match | 1/4 (25%) small n |" in text
    assert "### The AI answered none (3 complaint(s))" in text
    assert "| picked a candidate (missed pick) | 1/3 (33%) small n |" in text
    assert "(1 of 8)" in text  # H has a verdict and no decision


def test_a_housing_pick_matches_the_decision_on_the_party_id(tmp_path):
    _build(tmp_path / "s.sqlite")
    rows = {r["row_key"]: r for r in _data(tmp_path / "s.sqlite")["feedback_rows"]}
    assert rows["D"]["llm_choice_id"] == "P1" and rows["D"]["decision_entity_id"] == "P1"
    assert rows["D"]["decision_party_role"] == "owner"
    assert rows["D"]["outcome"] == report.AGREES


def test_verdicts_are_counted_by_lane_triage_and_model(tmp_path):
    _build(tmp_path / "s.sqlite")
    rows = _data(tmp_path / "s.sqlite")["feedback_rows"]
    assert report._count(rows, lambda r: r["llm_lane"]) == {
        "storefront": {"helpful": 3, "wrong": 3}, "housing": {"helpful": 2, "wrong": 0}}
    assert report._count(rows, lambda r: r["llm_triage"])["ambiguous_branch"] == {"helpful": 0, "wrong": 1}
    assert report._count(rows, lambda r: (r["model"], r["prompt_version"])) == {
        ("m1", "p1"): {"helpful": 5, "wrong": 1}, ("m2", "p2"): {"helpful": 0, "wrong": 2}}
    text = report.render(_data(tmp_path / "s.sqlite"))
    assert "| m2 / p2 | 0 | 2 | 2 |" in text
    assert "Overall: helpful 5/8 (62%) small n, wrong 3/8 (38%) small n." in text


def test_coverage_counts_decisions_with_and_without_a_verdict(tmp_path):
    batch = _build(tmp_path / "s.sqlite")
    service = Service(Store(str(tmp_path / "s.sqlite")), pd.DataFrame(), "snap", matcher=lambda f: f)
    service.decide(batch, Decision(row_key="I", action="accept", entity_id="E7", reviewer="r1",
                                   decided_at="2026-03-11T09:00:00+00:00"))
    service.store.conn.close()
    data = _data(tmp_path / "s.sqlite")
    assert (data["decisions"], data["decisions_with_feedback"], data["decisions_without_feedback"]) == (8, 7, 1)
    assert data["feedback_without_decision"] == 1  # H


def test_since_drops_older_verdicts_and_decisions(tmp_path):
    _build(tmp_path / "s.sqlite")
    everything = _data(tmp_path / "s.sqlite", "2026-03-01")
    assert (len(everything["feedback_rows"]), everything["decisions"]) == (8, 7)
    later = _data(tmp_path / "s.sqlite", "2026-04-01")
    assert [r["row_key"] for r in later["feedback_rows"]] == list("CDEFGH")
    assert (later["decisions"], later["decisions_with_feedback"]) == (1, 1)  # D
    assert "since 2026-04-01" in report.render(later)
    assert report.render(_data(tmp_path / "s.sqlite", "2999-01-01")).startswith(
        "# AI feedback report since 2999-01-01\n\nNo AI feedback recorded yet.")


def test_an_empty_store_says_no_feedback_and_exits_zero(tmp_path, capsys):
    Store(str(tmp_path / "e.sqlite")).close()
    assert report.main(["--store", str(tmp_path / "e.sqlite")]) == 0
    assert "No AI feedback recorded yet. The store holds 0 reviewer decision(s)." in capsys.readouterr().out


def test_decisions_without_feedback_print_the_decision_count(tmp_path, capsys):
    service = Service(Store(str(tmp_path / "d.sqlite")), pd.DataFrame(), "snap", matcher=lambda f: f)
    batch = service.intake(COMPLAINTS, "march.csv")
    service.decide(batch, Decision(row_key="A", action="accept", entity_id="E1", reviewer="r1"))
    service.store.conn.close()
    assert report.main(["--store", str(tmp_path / "d.sqlite")]) == 0
    assert "The store holds 1 reviewer decision(s)." in capsys.readouterr().out


def test_a_missing_store_is_an_error_and_is_not_created(tmp_path, capsys):
    assert report.main(["--store", str(tmp_path / "nope.sqlite")]) == 2
    assert not (tmp_path / "nope.sqlite").exists()


def test_a_bad_since_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        report.main(["--store", str(tmp_path / "s.sqlite"), "--since", "yesterday"])


def test_out_writes_markdown_and_a_row_csv(tmp_path, capsys):
    _build(tmp_path / "s.sqlite")
    out = tmp_path / "reports" / "ai.md"
    assert report.main(["--store", str(tmp_path / "s.sqlite"), "--out", str(out)]) == 0
    assert out.read_text().startswith("# AI feedback report")
    with open(tmp_path / "reports" / "ai_rows.csv", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["row_key"] for r in rows] == list("ABCDEFGH")
    assert rows[1]["outcome"] == "picked_other" and rows[1]["decision_entity_id"] == "E9"


def test_the_report_never_writes_to_the_store(tmp_path, capsys):
    _build(tmp_path / "s.sqlite")
    path = str(tmp_path / "s.sqlite")
    before = (_hash(path), os.stat(path).st_mtime_ns, sorted(os.listdir(tmp_path)))
    assert report.main(["--store", path, "--out", str(tmp_path / "out" / "r.md")]) == 0
    assert report.main(["--store", path]) == 0
    assert (_hash(path), os.stat(path).st_mtime_ns, sorted(os.listdir(tmp_path))) == (
        before[0], before[1], sorted(before[2] + ["out"]))


def test_the_connection_refuses_writes(tmp_path):
    _build(tmp_path / "s.sqlite")
    conn = report.open_read_only(str(tmp_path / "s.sqlite"))
    with pytest.raises(Exception, match="readonly"):
        conn.execute("DELETE FROM ai_feedback")
    conn.close()


def test_a_store_the_app_holds_open_is_read_through_its_wal(tmp_path, capsys):
    service = _build(tmp_path / "s.sqlite", keep_open=True)  # unflushed WAL, as while the app runs
    path = str(tmp_path / "s.sqlite")
    assert os.path.exists(path + "-wal")
    main_file = _hash(path)
    assert len(_data(path)["feedback_rows"]) == 8
    assert report.main(["--store", path]) == 0
    assert _hash(path) == main_file
    assert len(service.store.ai_feedback()) == 8  # the app's own view is unchanged
    service.store.conn.close()
