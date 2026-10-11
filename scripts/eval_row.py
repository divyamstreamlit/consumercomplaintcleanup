"""Run the evaluation, diff it row by row, and write the scoreboard row.

Rules 1 and 4 in one command. Tier A runs every suite in eval/targets.json and
compares each row's decision (entity_id, confidence, pass) with the stored
baseline, so the scoreboard row names the rows that moved instead of quoting
totals. Tier B runs on request.

    # see where things stand; changes nothing
    PYTHONPATH=. .venv/bin/python scripts/eval_row.py

    # the pre-push gate: exit 1 if any suite is below its target
    PYTHONPATH=. .venv/bin/python scripts/eval_row.py --check

    # end of a session that changed src/, scripts/ or reference data
    PYTHONPATH=. .venv/bin/python scripts/eval_row.py --tier-b \\
        --append "Key BBL rows on licence number" [--decision "i accept the id switch"] \\
        --update-baseline

`--append` adds one line to the table at the end of EVAL.md. `--update-baseline`
rewrites eval/tier_a_baseline.csv so the next session diffs against this one;
commit both together.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

import pandas as pd

sys.path.insert(0, ".")
from scripts.eval_against_labels import evaluate  # noqa: E402
from src.clean_names import pin_status  # noqa: E402
from src.config import UNIFIED_SEARCH_ENV  # noqa: E402

TARGETS = "eval/targets.json"
BASELINE = "eval/tier_a_baseline.csv"
REFERENCE = "data/reference/dc_businesses.csv"
EVAL_MD = "EVAL.md"
EVAL_ARCHIVE = "EVAL_ARCHIVE.md"
MAX_LISTED = 12
KEY = ["suite", "complaint_id"]
DECISION = ["entity_id", "confidence", "pass"]


def load_targets(path: str = TARGETS) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _suite(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def run_tier_a(targets: dict, reference_path: str = REFERENCE) -> pd.DataFrame:
    reference = pd.read_csv(reference_path, dtype={"zip": str})
    frames = []
    for path in targets["tier_a"]:
        result = evaluate(pd.read_csv(path), reference)
        frames.append(pd.DataFrame({
            "suite": _suite(path),
            "complaint_id": result["complaint_id"].astype(str),
            "entity_id": result["entity_id"].fillna("").astype(str),
            "confidence": result["confidence"].fillna("").astype(str),
            "pass": result["pass"].astype(bool),
        }))
    return pd.concat(frames, ignore_index=True)


def tier_a_summary(rows: pd.DataFrame, targets: dict) -> tuple[str, bool]:
    parts, total, target_total, ok = [], 0, 0, True
    for path, target in targets["tier_a"].items():
        suite = rows[rows["suite"] == _suite(path)]
        passed = int(suite["pass"].sum())
        parts.append(f"{passed}/{len(suite)}")
        total += passed
        target_total += target
        ok &= passed >= target and len(suite) == target
    return f"{' '.join(parts)} = {total}/{target_total}", ok


def diff_rows(current: pd.DataFrame, baseline: pd.DataFrame) -> list[str]:
    """One entry per row whose decision differs from the baseline."""
    merged = current.merge(baseline, on=KEY, how="outer", suffixes=("", "_was"), indicator="side")
    merged = merged.rename(columns={"pass": "passed", "pass_was": "passed_was"})
    changes = []
    for row in merged.itertuples(index=False):
        if row.side == "left_only":
            changes.append(f"{row.complaint_id} new ({row.confidence}, {'pass' if row.passed else 'FAIL'})")
            continue
        if row.side == "right_only":
            changes.append(f"{row.complaint_id} removed")
            continue
        moved = []
        if row.entity_id != row.entity_id_was:
            moved.append(f"{row.entity_id_was or 'none'}→{row.entity_id or 'none'}")
        if row.confidence != row.confidence_was:
            moved.append(f"{row.confidence_was}→{row.confidence}")
        if bool(row.passed) != bool(row.passed_was):
            moved.append("now passes" if row.passed else "now FAILS")
        if moved:
            changes.append(f"{row.complaint_id} {' '.join(moved)}")
    return sorted(changes)


def run_tier_b() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        clusters = os.path.join(tmp, "clusters.csv")
        env = dict(os.environ, PYTHONPATH=".")
        subprocess.run([sys.executable, "-m", "scripts.produce_cluster_eval", "--output", clusters],
                       check=True, capture_output=True, env=env)
        report = subprocess.run([sys.executable, "scripts/score_clusters.py", "--clusters", clusters],
                                check=True, capture_output=True, text=True, env=env).stdout
    metrics = {}
    for label, key in (("Wrong-merge rate", "wrong-merge"), ("Missed-merge rate", "missed-merge"),
                       ("Count-exact", "count-exact"), ("Location accuracy", "location")):
        match = re.search(rf"{label}\s+([\d.]+%)", report)
        metrics[key] = match.group(1) if match else "?"
    return " · ".join(f"{k} {v}" for k, v in metrics.items())


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip()


def next_row_number(path: str = EVAL_MD, archive: str = EVAL_ARCHIVE) -> int:
    """Numbering continues across EVAL_ARCHIVE.md, which holds rows 0-98."""
    numbers = []
    for source in (path, archive):
        if os.path.exists(source):
            text = open(source, encoding="utf-8").read()
            numbers += [int(m.group(1)) for m in re.finditer(r"^\| (\d+) \|", text, re.M)]
    return max(numbers, default=0) + 1


def format_row(number: int, change: str, tier_a: str, tier_b: str, changes: list[str], decision: str) -> str:
    listed = changes[:MAX_LISTED]
    if len(changes) > MAX_LISTED:
        listed.append(f"+{len(changes) - MAX_LISTED} more")
    moved = "; ".join(listed) if listed else "none"
    cells = [str(number), datetime.date.today().isoformat(), change, tier_a, tier_b, moved, decision or "—"]
    return "| " + " | ".join(_cell(c) for c in cells) + " |\n"


def pin_line(reference_path: str) -> tuple[str, bool]:
    """One-line status of the generic-word pin for `reference_path`, and whether it is on."""
    digest, on = pin_status(pd.read_csv(reference_path, dtype=str, keep_default_na=False))
    if on:
        return f"generic pin: on ({digest})", True
    return (f"generic pin: OFF for {digest}; count rule decides generic words. Re-pin with: PYTHONPATH=. "
            f".venv/bin/python scripts/pin_generic_tokens.py --reference {reference_path} --write"), False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if Tier A is below target")
    parser.add_argument("--tier-b", action="store_true", help="also run Tier B (~60s)")
    parser.add_argument("--append", metavar="CHANGE", help="append a scoreboard row describing CHANGE")
    parser.add_argument("--decision", default="", help="owner decision quoted in the row, if any")
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument("--reference", default=REFERENCE)
    parser.add_argument("--unified-search", action="store_true",
                        help="run with OAG_UNIFIED_SEARCH=1 (the opt-in trial); read-only, so it cannot be "
                             "combined with --append or --update-baseline")
    args = parser.parse_args()
    if args.unified_search:
        if args.append or args.update_baseline:
            parser.error("--unified-search measures the trial; the scoreboard and baseline record the default path")
        os.environ[UNIFIED_SEARCH_ENV] = "1"

    targets = load_targets()
    rows = run_tier_a(targets, args.reference)
    tier_a, ok = tier_a_summary(rows, targets)
    baseline = pd.read_csv(BASELINE, dtype={"complaint_id": str}, keep_default_na=False) \
        if os.path.exists(BASELINE) else rows.iloc[0:0]
    if len(baseline):
        baseline["pass"] = baseline["pass"].astype(str).str.lower().eq("true")
    changes = diff_rows(rows, baseline) if len(baseline) else ["no baseline yet"]
    tier_b = run_tier_b() if args.tier_b else "not run"

    print(f"Tier A  {tier_a}  ({'meets' if ok else 'BELOW'} target)")
    print(f"Tier B  {tier_b}")
    pin_text, pin_on = pin_line(args.reference)
    print(pin_text)
    print(f"Changed vs baseline ({len(changes)}):")
    for change in changes:
        print(f"  {change}")
    for row in rows[~rows["pass"]].itertuples(index=False):
        print(f"  failing: {row.suite} {row.complaint_id} → {row.entity_id or 'none'} {row.confidence}")

    if args.append:
        line = format_row(next_row_number(), args.append, tier_a, tier_b, changes, args.decision)
        with open(EVAL_MD, "a", encoding="utf-8") as handle:
            handle.write(line)
        print(f"\nAppended to {EVAL_MD}:\n{line}")
    if args.update_baseline:
        rows.to_csv(BASELINE, index=False)
        print(f"Baseline written: {BASELINE} ({len(rows)} rows)")
    return 0 if (ok and pin_on) or not args.check else 1


if __name__ == "__main__":
    sys.exit(main())
