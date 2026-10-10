# TASK DELEGATED-1 — refresh `docs/CODEMAP.md` and add a Tier A CI gate

**For an outside coding agent (Antigravity / Codex).** Two independent tasks in
one brief so they land in one review. **Read `AGENTS.md` at the repo root first,
in full.** It is short and it is binding.

**Run this in a throwaway worktree, not the working tree:**

```bash
git worktree add ../oag-delegated -b delegated/codemap-ci
```

The `pre-commit` hook travels into the worktree (verified), so Rule 2 is
enforced there too. When the work is reviewed and merged, `git worktree remove`.

---

## Why these two and not others

Both are **mechanically checkable**. CODEMAP is prose about files that either
exist or do not; the CI gate either runs green on a known-good commit or does
not. Neither touches the resolution path, the label sets, or the scorers, so
neither can move a score in a way review would miss. That is the whole selection
criterion — not difficulty.

---

## Part 1 — `docs/CODEMAP.md` is 14 commits stale

Its header says **"Verified against commit: 6fc25a3."** HEAD is well past that.

A generator already exists — **use it, do not freehand the file**:

```
docs/archive/prompts/CODEMAP_generation.md
docs/archive/prompts/build_codemap_prompts.sh
```

### Known gaps — seven files exist and are unmentioned

```
src/brand_merge_decisions.py
scripts/build_approved_brand_merges.py
scripts/build_brand_merge_review_queue.py
scripts/diagnose_merge_evidence.py
scripts/diagnose_suggestion_sources.py
tests/test_merge_evidence.py
tests/test_merge_veto.py
```

Also newly present and unlisted: `AGENTS.md` and `.githooks/pre-commit`.
And `data/brand_merge_review_queue_20260816.csv` (check the exact filename on
disk rather than trusting this line).

### Rules specific to this file

- **Describe purpose, not status.** The file says so itself, and means it: if
  CODEMAP and `EVAL.md`/`ROADMAP.md` disagree about whether something is *done*,
  CODEMAP is wrong by construction. Never write "complete", "working",
  "passing", or a score into it.
- **Never invent a file.** Every path named must exist. `ls` it. A previous
  round of this task hallucinated entries; that is the failure mode being
  guarded against.
- **Do not delete existing correct entries** to make the table tidier.
- Update the "Verified against commit" line to the actual commit you verified
  against.

### Self-check before you commit

Every path mentioned in the file resolves on disk, and every `.py` under `src/`,
`scripts/` and `tests/` appears somewhere in the file. Both directions.

---

## Part 2 — a CI gate that runs Tier A

There is **no `.github/` directory**. `EVAL.md` Rule 1 says every build session
runs the full evaluation, and **nothing enforces it.** That is the gap.

Create `.github/workflows/eval.yml`. It should, on push and pull request:

1. Set up Python matching the local venv (check `requirements.txt` and any
   `.python-version` / `pyproject.toml` on disk — do not guess a version).
2. Install `requirements.txt`.
3. Run the full unit suite: `python -m pytest -q`. **Baseline: 456 passed.**
4. Run all five Tier A sets:

```bash
python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_1.csv
python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_2.csv
python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_3.csv
python scripts/eval_against_labels.py --labels data/synthetic/adversarial_cases_codex_3_address_alternates.csv
python scripts/eval_against_labels.py --labels data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv
```

Baselines: **45, 45, 21, 90, 50 — 251/251 total.** `PYTHONPATH=.` is required.

5. **Fail the job on any regression.** Read the scorer's actual exit code and
   output format first (`scripts/eval_against_labels.py`) — if it exits 0
   regardless of score, the workflow must parse the count itself and fail
   explicitly. Do not assume.

### Constraints

- **Tier A only.** Tier B is a 1,605-row run at roughly 128 seconds plus model
  load; it does not belong in a per-push gate.
- Do not add a linter, a formatter, a type checker, or any autofix step. A
  formatter rewriting this codebase would bury real diffs and strip comments
  that carry measurements.
- The workflow **runs** the evaluation. It must never write to any file under
  `data/eval/`, `data/synthetic/`, or to `EVAL.md`. No auto-commit steps.
- If `requirements.txt` cannot install cleanly in CI (the embedding layer pulls
  `torch`, which is large), it is acceptable and preferred to install only what
  Tier A needs — but **say explicitly what you excluded and why**. Do not edit
  `requirements.txt` to make CI convenient.

---

## What "done" looks like

- Two commits on the worktree branch, one per part, each independently
  reviewable.
- A report stating: which CODEMAP entries were added or corrected, the commit
  it is now verified against, the exact CI Python version and install strategy,
  and whether the scorer needed explicit exit-code handling.
- **No file under `data/eval/`, `data/synthetic/`, `scripts/eval_*.py`,
  `scripts/score_clusters.py`, or `EVAL.md` is modified.** The hook enforces
  this; do not work around it. If a task appears to need one of those changed,
  stop and report.

## Out of scope — do not touch

Anything under `src/`. `app.py`. The test suite (beyond CI *running* it). The
brand-merge review queue. Any label set. If you notice a defect in any of those,
**write it in your report; do not fix it.**
