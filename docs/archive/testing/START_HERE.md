# Start Here — Building Adversarial Test Sets

*Read this first. Five minutes. You cannot break anything — you're writing CSV
files, not changing the tool.*

## What this project does
It cleans messy business names/addresses from DC consumer complaints, matches
each one to a real DC business in a registry, and flags the uncertain ones for
a human. Your job: write **adversarial test sets** that try to make the matcher
confidently *wrong* — especially on tricky, realistic, or hostile inputs.

## Your role — read this carefully
You **author CSV files** on this machine. You do **not** run the matcher, the
unit tests, or the grader here — the project side does that to verify your work.
So for each row you write the outcome a careful human reviewer would expect, as a
**reasoned hypothesis**, and flag anything you're unsure about. Nothing to
install, nothing to run.

## What a "test set" is here
A labeled CSV. Each row is a deliberately-messy input **plus the answer a
reviewer would expect**. Downstream, a grader runs the real pipeline over your
rows and reports pass/fail — but that step happens on the project side, not here.

## The files you'll touch
| File | What it is |
|---|---|
| `data/reference/dc_businesses.csv` | The **real** registry you must anchor every row to (read/search only) |
| `data/synthetic/eval_dirty_cases_3.csv` (+ `_3_NOTES.md`) | The **freshest, fully-verified** model set — imitate this one first |
| `data/synthetic/eval_dirty_cases_1.csv`, `..._2.csv` | Older test sets — usable models, but a few labels are known-shaky |
| `data/synthetic/EVAL_CSV_SPEC.md` | The column format spec |
| your own `adversarial_cases_*.csv` + notes | **What you produce and hand back** |

## Read next, in order
1. `SETUP.md` — what you need on this machine (spoiler: very little)
2. `ANATOMY_OF_A_TEST.md` — the columns and the four outcomes
3. `PICKING_A_REAL_BUSINESS.md` — how to anchor a row (the step people botch)
4. `ADVERSARIAL_PLAYBOOK.md` — **the main event**: how to try to break the matcher
5. `PATTERN_CATALOG.md` — a quick-reference table of messiness patterns
6. `CODEX_WORKFLOW.md` / `CODEX_PROMPTS.md` — using a model to draft rows, with guardrails
7. `REPORTING_FINDINGS.md` — how to package and hand back your CSV + notes

> The `CODEX_WORKFLOW`/`PICKING` docs describe verifying a row by *running* it.
> That's the ideal, and it's what the project side does with your file. On this
> authoring machine you can't run it — so you **reason** the outcome and **flag**
> your uncertainty instead (`ADVERSARIAL_PLAYBOOK.md` + `REPORTING_FINDINGS.md`).

## The one habit that matters most
**Anchor every test to a real registry row, and never invent an `entity_id`.**
Everything else follows from that.
