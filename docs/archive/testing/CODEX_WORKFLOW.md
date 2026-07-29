# The Codex Workflow — Click by Click

*When to read: when you're actually building a set. Follow the loop.*

> **Authoring here, not running:** this loop's step 3 ("verify each row by
> running it") and step 5 ("grade it") happen on the **project side**, not on
> your authoring machine. Your job is steps 1–2 and 4 (pick, draft, assemble the
> CSV) plus reasoning out and flagging each expected label
> (`ADVERSARIAL_PLAYBOOK.md`, `REPORTING_FINDINGS.md`). Read steps 3, 5 and 6
> anyway — they tell you exactly what will be checked, which is how you write
> labels that survive it.

## The loop
1. **Pick** a pattern (`PATTERN_CATALOG.md`) + a real business
   (`PICKING_A_REAL_BUSINESS.md`).
2. **Draft** 5–10 rows. Use Codex if you like — see `CODEX_PROMPTS.md` — but
   treat its output as a *draft*, not truth.
3. **Verify each row by running it.** For every draft row, run the input through
   the pipeline and see the real outcome (the one-liner in
   `PICKING_A_REAL_BUSINESS.md`, step 3). Set `expected_*` from verified
   behavior, or flag a bug.
4. **Append** the verified rows to a **scratch copy** first, never the real file:
   ```
   cp data/synthetic/eval_dirty_cases_1.csv /tmp/my_scratch.csv
   # add your rows to /tmp/my_scratch.csv
   ```
5. **Grade** it:
   ```
   PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels /tmp/my_scratch.csv
   ```
6. **Triage each failure** with the one question below.
7. **Fold in** only once the set is green (or a known-fail is documented).

## Step 6, expanded — the decision every failure comes down to
> **"Is my label wrong, or is the code wrong?"**

- **My label is wrong** → the pipeline did something reasonable and I mislabeled
  it. Fix the label. (Most common — usually the REVIEW/blank-id rule from
  `ANATOMY_OF_A_TEST.md`, or a franchise tie I expected to resolve.)
- **The code is wrong** → the input is fair and the pipeline genuinely mishandled
  it. **You found a real gap.** Don't bury it under a label that matches the bug.
  Write it down (input, what it did, what it should do) and hand it to the
  maintainer. This is the *most valuable* thing a test author produces.

How to tell them apart: re-read the outcome definitions. If a human reviewer
would be happy with what the pipeline returned, it's a label problem. If a human
would be surprised or misled, it's a code problem.

## What "good" looks like
- The existing sets pass around **87–93%**, not 100% — they intentionally
  include hard cases. Aim for the same texture.
- A set that's *all* HIGH matches isn't testing much. Include REVIEW, NO_MATCH,
  ties, and garbage.
- Every row traces back to a real registry id (or a deliberate blank).

## Don't
- Don't edit `dc_businesses.csv` to make a test pass. Tests bend to the
  registry, never the reverse.
- Don't invent `entity_id`s.
- Don't hand back a set whose labels you haven't reasoned out per row. (You're
  authoring, not running — grading happens on the project side. Your
  obligation is a considered, anchored label for every row plus a flag on any
  you're unsure of, not a green grader run you can't produce here.)
