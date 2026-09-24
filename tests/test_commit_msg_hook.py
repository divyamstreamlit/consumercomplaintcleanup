"""The commit-msg hook: protected edits need an Owner-Decision trailer."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "commit-msg"


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)


@pytest.fixture
def repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not available")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    os.symlink(sys.executable, tmp_path / ".venv" / "bin" / "python")
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "targets.json").write_text(json.dumps({"tier_a": {"a.csv": 2}, "pytest_floor": 10}))
    (tmp_path / "data" / "synthetic").mkdir(parents=True)
    (tmp_path / "data" / "synthetic" / "a.csv").write_text("x\n")
    (tmp_path / "notes.md").write_text("x\n")
    _git(tmp_path, "add", "eval", "data", "notes.md")
    _git(tmp_path, "commit", "-q", "-m", "seed")
    return tmp_path


def _hook(repo, message):
    msg = repo / "MSG"
    msg.write_text(message)
    return subprocess.run(["sh", str(HOOK), str(msg)], cwd=repo, capture_output=True, text=True)


def test_a_label_edit_without_a_decision_is_blocked(repo):
    (repo / "data" / "synthetic" / "a.csv").write_text("y\n")
    _git(repo, "add", "data")
    result = _hook(repo, "relabel\n")
    assert result.returncode == 1
    assert "data/synthetic/a.csv" in result.stdout


def test_a_label_edit_with_a_decision_trailer_passes(repo):
    (repo / "data" / "synthetic" / "a.csv").write_text("y\n")
    _git(repo, "add", "data")
    assert _hook(repo, 'relabel\n\nOwner-Decision: "yes" (2026-09-24)\n').returncode == 0


def test_lowering_a_target_is_blocked_but_raising_one_is_not(repo):
    targets = repo / "eval" / "targets.json"
    targets.write_text(json.dumps({"tier_a": {"a.csv": 1}, "pytest_floor": 10}))
    _git(repo, "add", "eval")
    lowered = _hook(repo, "lower\n")
    assert lowered.returncode == 1 and "tier_a.a.csv: 2 -> 1" in lowered.stdout

    targets.write_text(json.dumps({"tier_a": {"a.csv": 2}, "pytest_floor": 12}))
    _git(repo, "add", "eval")
    assert _hook(repo, "raise\n").returncode == 0


def test_an_ordinary_edit_needs_nothing(repo):
    (repo / "notes.md").write_text("y\n")
    _git(repo, "add", "notes.md")
    assert _hook(repo, "docs\n").returncode == 0
