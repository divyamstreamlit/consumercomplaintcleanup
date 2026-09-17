# Working agreement for coding agents

Read this before you change anything. It is short on purpose.

This repo is the **OAG Consumer Complaint Entity Cleaner** — a batch
entity-resolution pipeline that maps free-text business names and addresses
typed by consumers onto a 18,048-row DC business registry. It is a demo for a
real office. Read `README.md` for what it does and `ROADMAP.md` for scope.

**`EVAL.md` is the single source of truth for project status.** Task briefs in
`docs/tasks/` describe work; they never say whether it is done.

---

## The five rules

These are reproduced verbatim from `EVAL.md`. They are not style preferences.
Every one of them exists because this project already lost work the way the
rule prevents.

1. **Every build session runs the full evaluation and records a scoreboard row.**
   Not a later eval pass — regressions found far from their cause are how this
   project circled before.
2. **Build sessions may run evaluations. They may not edit them.** Not the label
   CSVs, not the scorer, not the metric definitions, not past scoreboard rows.
   A task that appears to require an eval change is a task that stops and asks.
   The failure this prevents: relabeling a row so the current task passes.
   One exception, granted by the project owner on 2026-09-01: **appending** a
   new scoreboard row needs no approval — it is Rule 1's obligation, not an
   eval edit. Editing any row above the last one still stops and asks.
3. **Never report a single blended score.** The two error directions cost
   different things and are always reported apart.
4. **Per-row diff, not headline counts.** A scoreboard row records which rows
   changed decision, not just the totals. Totals have hidden a regression here
   before.
5. **Labels are frozen once reviewed.** Regenerating a label set invalidates
   every scoreboard row above it. If it must happen, the scoreboard starts a new
   block with the reason.

## Protected paths — do not edit

Rule 2, made concrete. A `pre-commit` hook blocks commits touching these.

```
data/eval/**                      label sets (Tier B)
data/synthetic/*.csv              label sets (Tier A) + fixtures
scripts/eval_against_labels.py    the Tier A scorer
scripts/score_clusters.py         the Tier B scorer
scripts/eval_path_agreement.py    the path-agreement scorer
```

If your task looks like it needs one of these files changed, **stop and ask the
project owner.** There is a precedent for an authorised label edit (scoreboard
row 20, the C028 relabel) and it went through a written decision first. That is
the only path.

### When a label stops failing because the world changed

Established 2026-09-16 on the September registry refresh; scoreboard rows 93,
94 and 95, and `docs/tasks/TASK_11_registry_adoption.md` §6, §6a and §6b.

A refresh can disarm a guardrail row without any code changing. Three Tier A
rows asserted that the tool should *decline* to choose between two confusable
businesses; DC's September export expired one competitor and relocated another,
so the ambiguity vanished and the tool became confidently right. **The labels
were never wrong.** Expect this on every refresh.

Three moves are allowed, and each needs a written owner decision:

1. **Re-point the row** at equivalent ambiguity that still exists. The
   replacement must be chosen by **ablation, not inspection** — it has to return
   the expected outcome on the full registry *and* flip when the competitor row
   is deleted. A candidate that merely returns `REVIEW` proves nothing: of 24
   probed that day, 7 returned `REVIEW` and only 2 survived ablation.
2. **Retire the row**, when it pinned an outcome without pinning a cause.
   Deleting one re-baselines the frozen set, so the row count moves in
   `.githooks/pre-push`, `tests/test_clean_names.py`, `docs/FLUENCY.md` and the
   runway plan **in the same commit**. Say in the scoreboard row that the
   finding is now documented and untested, because it is.
3. **Downgrade the expected outcome**, renaming `test_category` so a passing
   weaker result cannot later be read as proof the lost capability still works.

**Never relabel the row to green.** That converts a guardrail into a tautology
that passes whatever the code does, and it is the precise failure Rule 2 exists
to prevent. Before touching any label, ablate to find what actually caused the
old outcome — it is often not what the row's `test_category` claims. `C028`
claimed `multi_tenant_building_wrong_match` and was passing on one neighbouring
licence; that row has since been retired, so row 20's precedent above survives
only in the scoreboard.

### `EVAL.md` — convention, not a gate

`EVAL.md` was on the list above until 2026-09-01, when the project owner removed
it: *"get rid of this requirement to require approval to alter eval.md."* The
hook no longer stops a commit that touches it, and `OAG_EVAL_EDIT_AUTHORISED=1`
is not needed to append a row. The discipline it was enforcing did not go away:

- `EVAL.md` still has **one** legitimate write: **appending** a new scoreboard
  row at the end of a build session. Never edit a row above it.
- A row still records **its own authorisation and its own provenance** — who
  asked for the work, what was measured versus inherited, what was not run.
  That is Rule 5's "recorded here, and not only in the shell," and it is what
  makes the scoreboard auditable now that nothing prompts for it.
- Verify the append mechanically before committing: `git diff --numstat HEAD --
  EVAL.md` must read `1  0`, and the new row's field count must match the row
  above it. An unescaped `|` inside a cell silently adds a column.

If a row above the last one is genuinely wrong, that is still a stop-and-ask.

## What "done" means for a change under `src/`

A change is not finished until all of these pass and are reported:

```bash
PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_1.csv
```

Run that for all four Tier A sets — `eval_dirty_cases_1`, `eval_dirty_cases_2`,
`eval_dirty_cases_3`, `adversarial_cases_codex_3_address_alternates`. The
governed target is **201/201** (45, 45, 21, 90). After the authorised C122
label correction in `EVAL.md` Block 6, the row-to-registry challenger gate now
earns C122 under its corrected blank/REVIEW target, so the current
implementation baseline is again **201/201**. Anything below 201 is a
regression; never restore the old label.

**`adversarial_cases_codex_4_address_alternates_50` is no longer counted** and
is not a fifth set. All 50 of its rows are exact content duplicates of codex_3
rows, so counting it double-weighted 50 scenarios. It stays on disk — several
scripts read it and every scoreboard row up to 21 quotes five numbers. See
`EVAL.md` Block 5 and
`data/synthetic/adversarial_cases_codex_4_address_alternates_50_NOTES.md`.
**Scoreboard rows 0–21 quote five numbers; rows 22+ quote four.** They are not
comparable on the total, only per-row.

A `pre-push` hook runs this gate plus `pytest` and blocks a push that does not
reproduce it. It verifies only — it cannot edit an eval file.

```bash
.venv/bin/python -m pytest -q
```

Baseline **816 passed** (MEASURED 2026-09-16, matching `.githooks/pre-push`'s
`PYTEST_BASELINE`). The final schema-repair session raised it from 813 with two September
country-suffix parser regressions and a snapshot replacement regression, retaining
existing ZIP+4 controls.

That number has drifted three times. It said 595 until 2026-09-12, 87 tests
behind rows 55-66; 682 until 2026-09-15, 47 behind rows 71-82; and 739 on
2026-09-16, when a from-scratch run of the prior checkout actually passed
**744** -- a 5-test gap nobody had caught, because `pre-push` only enforces a
floor (`-lt`) and 744 clears a floor of 739 silently. The hook is the oracle
whenever the two disagree. `docs/FLUENCY.md` and the runway plan's §6 carry
the same number under a drift guard in `tests/test_data_flow_claims.py`; this
file has no such guard, so a session that raises the floor updates this line
by hand. One pre-existing `ApprovedMappingLoadWarning` is expected and is not
your fault.

That number is a floor the `pre-push` hook enforces, not a decoration: a change
that removes tests fails the gate even when what remains is green. Moving it down
deliberately takes `OAG_EVAL_BASELINE_MOVED=1` and a scoreboard row saying why.

Then append a scoreboard row to `EVAL.md` (Rule 1) recording which rows changed
decision and in which direction.

## Environment traps

- **The venv console scripts work again (repaired 2026-08-27).** They used to
  carry a stale shebang from a directory move. All 29 `.venv/bin/*` scripts,
  the three `activate` scripts, and `pyvenv.cfg` were rewritten to the current
  checkout path. The module form (`.venv/bin/python -m pytest`,
  `.venv/bin/python -m streamlit run app.py`) still works and remains the safer
  habit, because it survives the next directory move.
- **Never put a space in any parent directory of this checkout.** macOS
  truncates a `#!` line at the first whitespace, so a spaced path breaks every
  console script no matter how the shebang is written. That is why the parents
  are `Client-Work-Projects/OAG-Project` and not the older
  `Client & Work Projects/OAG Project`. If you move the tree, keep it
  space-free and re-run the shebang rewrite.
- Anything importing `pandas` or `src/` needs `.venv/bin/python` **and**
  `PYTHONPATH=.`.
- The full Tier B run over 1,605 rows takes **~62s** (MEASURED 2026-09-04 via
  `scripts/bench_pipeline.py`: 62.4s, 39 ms/row). This line said ~128s until
  then, which was true at scoreboard row 12 and went stale when rows 13, 39 and
  41 landed. `fuzzy_match` is 74% of that run and `disambiguate_by_address` 20%;
  everything else, index builds included, is under 3%. Tier A is fast.
- `pytest` takes **~53s** (was 113s until 2026-09-04). `tests/conftest.py` now
  builds one set of registry indexes per session instead of ~2.1s per test.

## Reference schema

`data/reference/dc_businesses.csv` columns are:

```
entity_id, registered_name, address_line1, city, state, zip, business_type
```

Not `business_name`, not `address`, not `zip_code`. Two agents have guessed
these wrong.

## Scope discipline

- Do the task in the brief. If you find a second defect, write it down; do not
  fix it in the same change.
- Do not delete or rewrite a test to make a change pass. If a test genuinely
  encodes a decision that is being reversed, **invert the assertion and say so
  in the test's docstring** — several tests are the only surviving record of a
  design document that no longer exists.
- Do not reformat, reorganise, or "clean up" files you were not asked to touch.
- Comments in this codebase carry measurements. Do not strip them.
