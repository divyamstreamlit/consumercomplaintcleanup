"""scripts/measure_impact.py: the diff and report logic, and one end-to-end run."""
import subprocess
import sys
from pathlib import Path

import pandas as pd

from scripts import measure_impact as mi

REPO = Path(__file__).resolve().parent.parent


def _frame(*records):
    cols = ["complaint_id", "entered_business_name", "entered_address", "review_bucket",
            "confidence", "review_status", "entity_id", "suggested_entity_id",
            "residential_routed", "residential_reclassified", "residential_candidates",
            "residential_address_leads", "residential_quadrant_alternatives"]
    rows = [list(r) + [""] * (len(cols) - len(r)) for r in records]
    return pd.DataFrame(rows, columns=cols)


def test_identical_runs_report_no_change():
    run = _frame(("C1", "CVS", "1 Main", "auto", "HIGH", "auto", "BL1", "BL1"))
    diff = mi.diff_runs(run, run.copy())
    assert (diff["joined"]["changes"] == "").all()
    assert mi.changed_rows(diff["joined"]).empty
    assert "No row changed." in mi.render_report(diff, "a", "b", 1, 1)


def test_each_kind_of_change_is_named():
    base = _frame(("C1", "CVS", "1 Main", "verify", "MEDIUM", "pending", "BL1", "BL1"),
                  ("C2", "Rite", "2 Main", "search", "NO_MATCH", "pending", "", ""),
                  ("C3", "Shop", "3 Main", "search", "NO_MATCH", "pending", "", "", "False"))
    head = _frame(("C1", "CVS", "1 Main", "auto", "HIGH", "auto", "BL1", "BL1"),
                  ("C2", "Rite", "2 Main", "search", "NO_MATCH", "pending", "", "BL7"),
                  ("C3", "Shop", "3 Main", "search", "NO_MATCH", "pending", "", "", "True"))
    changes = mi.diff_runs(base, head)["joined"]["changes"].to_dict()
    assert changes == {"C1": "bucket,confidence,export_status", "C2": "suggestion", "C3": "housing"}


def test_rows_on_one_side_only_are_counted_not_compared():
    base = _frame(("C1", "A", "x", "auto", "HIGH"), ("C2", "B", "y", "auto", "HIGH"))
    head = _frame(("C1", "A", "x", "auto", "HIGH"), ("C3", "C", "z", "auto", "HIGH"))
    diff = mi.diff_runs(base, head)
    assert diff["only_base"] == ["C2"] and diff["only_head"] == ["C3"]
    assert list(diff["joined"].index) == ["C1"]


def test_duplicate_ids_are_refused():
    dup = _frame(("C1", "A", "x"), ("C1", "B", "y"))
    try:
        mi.diff_runs(dup, dup)
    except ValueError as err:
        assert "duplicate" in str(err)
    else:
        raise AssertionError("duplicate ids must be refused")


def test_transition_matrix_and_report_show_before_and_after():
    base = _frame(("C1", "A", "x", "verify", "MEDIUM"), ("C2", "B", "y", "verify", "MEDIUM"))
    head = _frame(("C1", "A", "x", "auto", "HIGH"), ("C2", "B", "y", "verify", "MEDIUM"))
    diff = mi.diff_runs(base, head)
    matrix = mi.transition_matrix(diff["joined"], "review_bucket")
    assert matrix.loc["verify", "auto"] == 1 and matrix.loc["verify", "verify"] == 1
    report = mi.render_report(diff, "base", "head", 2, 2, top=5)
    assert "verify -> auto" in report and "MEDIUM -> HIGH" in report
    assert "C2" not in report.split("## Top changed rows")[1]


def test_end_to_end_env_comparison_on_a_small_file(tmp_path):
    source = tmp_path / "in.csv"
    source.write_text("complaint_id,entered_business_name,entered_address\n"
                      "C1,CVS Pharmacy,3100 14th St NW\nC2,Zzyzx Nothing Co,1 Nowhere Rd\n")
    out = tmp_path / "out"
    done = subprocess.run(
        [sys.executable, str(REPO / "scripts/measure_impact.py"), "--input", str(source),
         "--env", "OAG_UNIFIED_SEARCH=1", "--out-dir", str(out)],
        cwd=REPO, env={**__import__("os").environ, "PYTHONPATH": str(REPO)},
        capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    report = (out / "impact_report.md").read_text()
    assert "rows compared | 2" in report
    assert (out / "impact_changed_rows.csv").exists()
