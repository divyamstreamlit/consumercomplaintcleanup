"""What does a change do to a batch?

Runs the reviewer app's pipeline (ui.data.run_pipeline, then apply_decisions
with no reviewer decisions) over one complaints file twice, and reports how
the decisions differ. The two runs are either two git refs (--base, --head)
or one ref with an environment variable off and on (--env NAME=VALUE).

Read-only: it never writes to data/ or output/. The report and the CSV of
changed rows go to --out-dir (default: a fresh temp directory, printed).
Only the entered name and address of a complaint are ever printed.

    PYTHONPATH=. .venv/bin/python scripts/measure_impact.py \
        --input data/synthetic/eval_dirty_cases_1.csv --base 19d0174
    PYTHONPATH=. .venv/bin/python scripts/measure_impact.py \
        --input batch.xlsx --env OAG_UNIFIED_SEARCH=1
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parent.parent
KEY = "complaint_id"
NAME, ADDRESS = "entered_business_name", "entered_address"

# Column groups compared between the two runs.
BUCKET, CONFIDENCE, STATUS = "review_bucket", "confidence", "review_status"
ENTITY = ["entity_id", "suggested_entity_id"]
HOUSING = ["residential_routed", "residential_reclassified", "residential_candidates",
           "residential_address_leads", "residential_quadrant_alternatives"]
COMPARED = [BUCKET, CONFIDENCE, STATUS] + ENTITY + HOUSING
# Wide, noisy cells are compared but trimmed in the report.
CELL_WIDTH = 60


# ---------------------------------------------------------------- diff logic

def _text(value) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)


def diff_runs(base: pd.DataFrame, head: pd.DataFrame, key: str = KEY) -> dict:
    """Join two result frames on `key` and classify every difference.

    Returns the joined frame, the rows present on one side only, and for each
    row the kinds of change: bucket, confidence, status, suggestion, entity,
    housing.
    """
    for label, frame in (("base", base), ("head", head)):
        if frame[key].duplicated().any():
            raise ValueError(f"{label} run has duplicate {key} values; cannot join rows.")
    columns = [c for c in COMPARED if c in base.columns or c in head.columns]
    left = base.set_index(key)
    right = head.set_index(key)
    only_base = sorted(set(left.index) - set(right.index))
    only_head = sorted(set(right.index) - set(left.index))
    shared = [k for k in head[key] if k in left.index]

    joined = pd.DataFrame(index=pd.Index(shared, name=key))
    for name in (NAME, ADDRESS):
        source = right if name in right.columns else left
        joined[name] = source.reindex(shared)[name].map(_text) if name in source.columns else ""
    for column in columns:
        joined[f"{column}_base"] = left.reindex(shared)[column].map(_text) if column in left.columns else ""
        joined[f"{column}_head"] = right.reindex(shared)[column].map(_text) if column in right.columns else ""

    def differs(column):
        return joined[f"{column}_base"] != joined[f"{column}_head"] if column in columns else pd.Series(False, index=joined.index)

    kinds = {
        "bucket": differs(BUCKET),
        "confidence": differs(CONFIDENCE),
        "export_status": differs(STATUS),
        "entity": differs("entity_id"),
        "suggestion": differs("suggested_entity_id"),
        "housing": pd.concat([differs(c) for c in HOUSING], axis=1).any(axis=1) if joined.shape[0] else pd.Series(False, index=joined.index),
    }
    joined["changes"] = [
        ",".join(name for name, mask in kinds.items() if mask.iloc[i]) for i in range(len(joined))
    ]
    return {"joined": joined, "only_base": only_base, "only_head": only_head, "kinds": kinds}


def transition_matrix(joined: pd.DataFrame, column: str) -> pd.DataFrame:
    """Base values down the side, head values across the top."""
    base, head = joined[f"{column}_base"], joined[f"{column}_head"]
    matrix = pd.crosstab(base.replace("", "(blank)"), head.replace("", "(blank)"))
    matrix.index.name, matrix.columns.name = f"{column} base", "head"
    return matrix


def counts(joined: pd.DataFrame, column: str) -> pd.DataFrame:
    table = pd.DataFrame({
        "base": joined[f"{column}_base"].replace("", "(blank)").value_counts(),
        "head": joined[f"{column}_head"].replace("", "(blank)").value_counts(),
    }).fillna(0).astype(int)
    return table.sort_index()


def changed_rows(joined: pd.DataFrame) -> pd.DataFrame:
    """Rows with any change, most-moved first (more kinds of change first)."""
    out = joined[joined["changes"] != ""].copy()
    out["n_changes"] = out["changes"].str.count(",") + 1
    return out.sort_values("n_changes", ascending=False, kind="stable").reset_index()


def _md_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "(none)"
    cols = [frame.index.name or ""] + [str(c) for c in frame.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for idx, row in frame.iterrows():
        lines.append("| " + " | ".join([str(idx)] + [str(v) for v in row]) + " |")
    return "\n".join(lines)


def _clip(text: str) -> str:
    text = _text(text).replace("|", "/").replace("\n", " ")
    return text if len(text) <= CELL_WIDTH else text[: CELL_WIDTH - 1] + "…"


def summary_table(diff: dict, total_base: int, total_head: int) -> pd.DataFrame:
    kinds = diff["kinds"]
    rows = {
        "rows in base": total_base,
        "rows in head": total_head,
        "rows compared": len(diff["joined"]),
        "only in base": len(diff["only_base"]),
        "only in head": len(diff["only_head"]),
        "rows with any change": int((diff["joined"]["changes"] != "").sum()),
    }
    for name, mask in kinds.items():
        rows[f"{name} changed"] = int(mask.sum())
    return pd.DataFrame({"count": rows})


def render_report(diff: dict, label_base: str, label_head: str, total_base: int,
                  total_head: int, top: int = 20) -> str:
    joined = diff["joined"]
    changed = changed_rows(joined)
    parts = [f"# Impact of {label_base} -> {label_head}", ""]
    parts += ["## Summary", "", _md_table(summary_table(diff, total_base, total_head)), ""]
    for title, column in (("Bucket", BUCKET), ("Confidence", CONFIDENCE), ("Export status", STATUS)):
        if f"{column}_base" not in joined.columns:
            continue
        parts += [f"## {title}: row counts", "", _md_table(counts(joined, column)), "",
                  f"### {title}: transitions (rows)", "", _md_table(transition_matrix(joined, column)), ""]
    parts += ["## Top changed rows", ""]
    if changed.empty:
        parts += ["No row changed.", ""]
    else:
        parts += [f"Showing {min(top, len(changed))} of {len(changed)}; the CSV has all of them.", "",
                  "| id | entered name | entered address | changes | bucket | confidence | status | suggested entity |",
                  "|---|---|---|---|---|---|---|---|"]

        def pair(row, column):
            before, after = _text(row.get(f"{column}_base")), _text(row.get(f"{column}_head"))
            return _clip(before) if before == after else f"{_clip(before)} -> {_clip(after)}"
        for _, row in changed.head(top).iterrows():
            parts.append("| " + " | ".join([
                _clip(row[KEY]), _clip(row[NAME]), _clip(row[ADDRESS]), row["changes"],
                pair(row, BUCKET), pair(row, CONFIDENCE), pair(row, STATUS),
                pair(row, "suggested_entity_id")]) + " |")
        parts.append("")
    if diff["only_base"] or diff["only_head"]:
        parts += [f"Ids only in base: {len(diff['only_base'])}; only in head: {len(diff['only_head'])}.", ""]
    return "\n".join(parts)


# ---------------------------------------------------------------- running

def prepare_input(path: Path, work: Path) -> Path:
    """Read through src/intake.py and write the canonical complaints CSV."""
    sys.path.insert(0, str(REPO))
    from src import intake
    payload = path.read_bytes()
    found = intake.read_upload(payload, path.name)
    frame, _ = intake.apply_mapping(found)
    if KEY not in frame.columns:
        frame.insert(0, KEY, [f"R{i + 1:05d}" for i in range(len(frame))])
    target = work / "complaints.csv"
    frame.to_csv(target, index=False)
    return target


def run_worker(tree: Path, canonical: Path, out: Path, env_extra: dict) -> None:
    """One pipeline run in a child process, with `tree` as the code under test."""
    env = dict(os.environ, PYTHONPATH=str(tree))
    for name, value in env_extra.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker",
                    "--input", str(canonical), "--worker-out", str(out)],
                   cwd=tree, env=env, check=True)


def worker(input_path: str, out_path: str) -> None:
    """Run the app's path: ui.data.run_pipeline, then apply_decisions with no decisions."""
    sys.path.insert(0, os.getcwd())
    import inspect
    import ui.data as app_data
    from src.review import DecisionStore, apply_decisions
    payload = Path(input_path).read_bytes()
    params = inspect.signature(app_data.run_pipeline).parameters
    args = [payload, "complaints.csv", app_data.residential_reference_version(), ""][: len(params)]
    result = app_data.run_pipeline(*args)
    store = DecisionStore(os.path.join(tempfile.mkdtemp(), "no_decisions.json"))
    exported = apply_decisions(result, store, app_data.load_reference(), app_data.review_context(app_data.REFERENCE_PATH))
    exported.to_csv(out_path, index=False)


def link_data(tree: Path) -> None:
    """Symlink what a fresh worktree lacks (data/raw, data/cache, ignored reference files)."""
    wanted = [Path("data/raw"), Path("data/cache")]
    listing = subprocess.run(["git", "ls-files", "--others", "--ignored", "--exclude-standard", "data/reference"],
                             cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    for rel in wanted + [Path(p) for p in listing]:
        source, target = (REPO / rel).resolve(), tree / rel
        if not source.exists():
            continue
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)


class Worktree:
    """A detached worktree at `ref`, removed on exit even after an error."""

    def __init__(self, ref: str, parent: Path):
        self.ref, self.path = ref, parent / f"tree_{len(os.listdir(parent))}"

    def __enter__(self) -> Path:
        subprocess.run(["git", "worktree", "add", "--detach", str(self.path), self.ref],
                       cwd=REPO, check=True, capture_output=True)
        link_data(self.path)
        return self.path

    def __exit__(self, *exc) -> None:
        # Unlink first so `worktree remove` never follows a link into the real data.
        for rel in ("data/raw", "data/cache"):
            link = self.path / rel
            if link.is_symlink():
                link.unlink()
        subprocess.run(["git", "worktree", "remove", "--force", str(self.path)],
                       cwd=REPO, capture_output=True)
        shutil.rmtree(self.path, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=REPO, capture_output=True)


def read_result(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True)
    ap.add_argument("--base", help="git ref for the before run")
    ap.add_argument("--head", default="HEAD", help="git ref for the after run (default HEAD)")
    ap.add_argument("--env", help="NAME=VALUE: compare unset against set, at --head")
    ap.add_argument("--out-dir", help="where the report and CSV go (default: a new temp dir)")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--worker-out", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.worker:
        worker(args.input, args.worker_out)
        return 0
    if bool(args.base) == bool(args.env):
        ap.error("give exactly one of --base or --env")
    if args.env and "=" not in args.env:
        ap.error("--env wants NAME=VALUE")

    out_dir = Path(args.out_dir) if args.out_dir else Path(tempfile.mkdtemp(prefix="measure_impact_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="measure_impact_work_"))
    try:
        canonical = prepare_input(Path(args.input), work)
        base_csv, head_csv = work / "base.csv", work / "head.csv"
        if args.env:
            name, value = args.env.split("=", 1)
            label_base, label_head = f"{name} unset", f"{name}={value}"
            run_worker(REPO, canonical, base_csv, {name: None})
            run_worker(REPO, canonical, head_csv, {name: value})
        else:
            label_base, label_head = args.base, args.head
            for ref, target in ((args.base, base_csv), (args.head, head_csv)):
                with Worktree(ref, work) as tree:
                    run_worker(tree, canonical, target, {})
        base, head = read_result(base_csv), read_result(head_csv)
        diff = diff_runs(base, head)
        report = render_report(diff, label_base, label_head, len(base), len(head), args.top)
        (out_dir / "impact_report.md").write_text(report, encoding="utf-8")
        changed_rows(diff["joined"]).to_csv(out_dir / "impact_changed_rows.csv", index=False)
        print(report)
        print(f"\nWrote {out_dir / 'impact_report.md'} and {out_dir / 'impact_changed_rows.csv'}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
