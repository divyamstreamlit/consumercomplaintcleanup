"""scripts/eval_row.py: the per-row diff and the scoreboard line it writes."""
import pandas as pd

from scripts import eval_row


def _rows(*records):
    return pd.DataFrame(records, columns=["suite", "complaint_id", "entity_id", "confidence", "pass"])


def test_an_unchanged_run_reports_no_changes():
    rows = _rows(("s", "C1", "BL1", "HIGH", True))
    assert eval_row.diff_rows(rows, rows.copy()) == []


def test_each_kind_of_movement_is_named():
    baseline = _rows(("s", "C1", "BL1", "MEDIUM", True), ("s", "C2", "BL2", "HIGH", True),
                     ("s", "C3", "", "REVIEW", True))
    current = _rows(("s", "C1", "BL1", "HIGH", False), ("s", "C2", "BL9", "HIGH", False),
                    ("s", "C4", "BL4", "HIGH", True))
    assert eval_row.diff_rows(current, baseline) == [
        "C1 MEDIUM→HIGH now FAILS",
        "C2 BL2→BL9 now FAILS",
        "C3 removed",
        "C4 new (HIGH, pass)",
    ]


def test_the_summary_is_below_target_when_any_suite_misses():
    targets = {"tier_a": {"data/synthetic/a.csv": 2, "data/synthetic/b.csv": 1}}
    rows = _rows(("a", "C1", "", "", True), ("a", "C2", "", "", False), ("b", "C3", "", "", True))
    assert eval_row.tier_a_summary(rows, targets) == ("1/2 1/1 = 2/3", False)


def test_a_row_never_gains_a_column_from_a_pipe_in_its_text():
    line = eval_row.format_row(7, "a|b", "1/1 = 1/1", "not run", ["C1 x|y"], "")
    assert line.count("|") == 8


def test_row_numbers_continue_from_the_last_row(tmp_path):
    path = tmp_path / "EVAL.md"
    path.write_text("| # | Date |\n|---|---|\n| 98 | x |\n| 99 | y |\n", encoding="utf-8")
    assert eval_row.next_row_number(str(path), str(tmp_path / "none.md")) == 100
    archive = tmp_path / "EVAL_ARCHIVE.md"
    archive.write_text("| 150 | old |\n", encoding="utf-8")
    assert eval_row.next_row_number(str(path), str(archive)) == 151


def test_the_governed_targets_total_two_hundred():
    targets = eval_row.load_targets()
    assert sum(targets["tier_a"].values()) == 200
