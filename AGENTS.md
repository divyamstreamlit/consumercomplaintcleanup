# Working agreement for coding agents

Read this before you change anything.

This repo is the **OAG Consumer Complaint Entity Cleaner**. It takes the
business names and addresses that consumers type into complaints and maps them
onto DC's business registry and, separately, onto housing properties.

- `docs/09_24_26CompleteAssessment.md` is the current plan: what to build, in
  what order, with a brief for each step.
- `ARCHITECTURE.md` holds the settled decisions (D1–D10).
- `EVAL.md` defines what "working" means and holds the scoreboard.
- `eval/targets.json` holds every governed number. Nothing else quotes them.
- `README.md` says how to run the tool.

Inside this repo, this file overrides two of the owner's global rules in
`~/.claude/CLAUDE.md`: "Never modify data or secrets without asking" (for
`data/` and `output/` only) and "Ask before installing packages". The
section "Data, secrets and packages" below states what replaces them. Every
other global rule still applies.

---

## Evaluation rules

The five rules are in `EVAL.md`. In short:

1. A change to `src/`, `scripts/` or reference data appends one scoreboard
   row, written by `scripts/eval_row.py`. Docs, tests and tooling need none.
2. Label sets and scorers change only on an owner decision, recorded as a
   commit trailer.
3. Wrong-merge and missed-merge are always reported apart, never blended.
4. The row lists the complaints that changed decision. The script does this.
5. Reviewed labels are frozen.

### Protected paths

```
data/eval/**                      label sets (Tier B)
data/synthetic/*.csv              label sets (Tier A) + fixtures
scripts/eval_against_labels.py    the Tier A scorer
scripts/score_clusters.py         the Tier B scorer
scripts/eval_path_agreement.py    the path-agreement scorer
```

A commit that touches one of these, or lowers a number in `eval/targets.json`,
needs this trailer, and `.githooks/commit-msg` blocks it otherwise:

```
Owner-Decision: "<the owner's words, quoted>" (YYYY-MM-DD)
```

Only the owner supplies those words. If your task seems to need a protected
edit, stop and ask; do not paraphrase an earlier approval into a new one.

### When a refresh disarms a guardrail row

A registry refresh can make a Tier A row stop failing, or start, without any
code changing. Usually a confusable competitor expired or moved. The label
was not wrong. Before touching it, ablate: delete the competitor row and
confirm it is the cause. Then take one of three moves, each with an
owner decision:

1. **Re-point** the row at an ambiguity that still exists, chosen by
   ablation. The replacement must return the expected outcome on the full
   registry *and* flip when its competitor is deleted.
2. **Retire** the row, lowering its suite's target in `eval/targets.json` in
   the same commit.
3. **Downgrade** the expected outcome and rename its `test_category`.

Never relabel a row to green. That turns a guardrail into a tautology.

## What "done" means

For any change under `src/` or `scripts/`:

```bash
.venv/bin/python -m pytest -q
PYTHONPATH=. .venv/bin/python scripts/eval_row.py --tier-b \
    --append "what changed" --update-baseline
```

- pytest must be green and at or above `pytest_floor` in `eval/targets.json`.
  If you add tests, raise the floor to the new count.
- Tier A must meet every target in `eval/targets.json`. The script prints the
  per-suite counts and every complaint that moved.
- Report both outputs in your summary. If you skipped one, say so.

`.githooks/pre-push` runs the same gate and blocks a push that fails it.
One `ApprovedMappingLoadWarning` in pytest is expected.

## Claims about why

Tag a claim about *mechanism* (why a row lands where it does, what a line of
code causes) as MEASURED, INHERITED or INFERRED, and run the
`verify-diagnosis` skill before you build on one. This repo has a catalogue of
confident, wrong diagnoses (`docs/DIAGNOSIS_FAILURE_CATALOGUE.md`). Counts and
test results need no tag; they need their command output.

## Scope discipline

- Do the task in the brief. Write down any second defect you find instead of
  fixing it in the same change.
- Never delete or rewrite a test to make a change pass. If a test encodes a
  decision that is being reversed, invert its assertion and say why in its
  docstring.
- Do not reformat or reorganise files you were not asked to touch.
- Comments explain the code as it is now. Keep measurements that justify a
  constant; move history to the commit message.

## Data, secrets and packages

- `data/` and `output/` hold real client data. You may read and write them
  when the task needs it; say what you changed. This overrides the global
  ask-first rule for these two directories.
- Never read or edit a `.env` file. If you need a value from one, ask.
- You may install a package when the task needs it. Add it to
  `requirements.txt` and name it in the commit message. This overrides the
  global "Ask before installing packages" rule.

## Subagents

Before dispatching one, tell the owner which model and effort you are giving
it and why the task needs that much. Builds over ~100k tokens go to Sonnet at
high effort, not an inherited Opus. Mechanical work (doc sweeps, renames)
goes to Haiku.

## Environment

- Use `.venv/bin/python` with `PYTHONPATH=.` for anything importing `pandas`
  or `src/`. The module form (`-m pytest`, `-m streamlit run app.py`)
  survives a directory move; console scripts do not.
- No parent directory of the checkout may contain a space. macOS truncates a
  `#!` line at the first whitespace, which breaks every console script.
- A fresh worktree lacks `.venv`, `data/raw`, `data/cache` and the gitignored
  residential files in `data/reference/`. Symlink them from the main checkout
  and never commit the links. Without the residential files, six tests skip
  and the pytest floor fails.
- pytest takes about a minute; Tier B takes about a minute; Tier A takes
  seconds.

## Reference schema

`data/reference/dc_businesses.csv` has these columns:

```
entity_id, registered_name, address_line1, city, state, zip, business_type
```

Not `business_name`, `address` or `zip_code`.

## Prose

These rules apply to documentation, not to commit messages or code comments.

- **Closed cores.** Keep a subject next to its verb and the verb next to its
  object. Put long modifiers before the subject, after the object, or in
  their own sentence.
- **Given before new.** Open each sentence on something the reader already
  holds and end on what is new, so each ending sets up the next opening. End
  sentences on substance, not hedges.
- Write the present state. A document that narrates its own history is a
  document nobody can act on; history belongs in git.
