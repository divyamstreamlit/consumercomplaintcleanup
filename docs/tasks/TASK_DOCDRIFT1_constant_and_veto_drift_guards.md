# TASK DOCDRIFT-1 — bind two documented claims to a check that fails when they drift

**Date:** 2026-09-07
**Status authority:** `EVAL.md`. This note is a brief, not a status record. Nothing
here is built; the scoreboard row this work owes is drafted in §8 and not appended.
**Depends on:** TENANT-1 landing first. That work is live in `scripts/`, `tests/`,
and `docs/tasks/` as this is written, and part 2 below touches
`scripts/build_stress_set_report.py`.
**Changes `src/`:** no. Both parts are additive tests plus comment corrections.

---

## 1. Why this task exists

Two claims in this repo are written in prose, load-bearing, and unguarded. Both
have already drifted at least once. Neither has a mechanism that would say so.

This is the failure class `docs/DIAGNOSIS_FAILURE_CATALOGUE.md` exists to record —
32 instances of a confidently stated, measurably wrong claim. Four of those sit in
`src/config.py`, which makes it the single most-recurring site in the catalogue
(rows 15–18). Three of the four are the identical shape: **a document-frequency
figure quoted in a comment, measured against a registry that no longer exists.**

The file's own header already concedes the problem:

> Do not trust a document-frequency claim in this file that is not dated
> 2026-07-26 or later.

That sentence asks a human to distrust the file. It does not make the file
trustworthy, and it does not fire when a figure moves.

## 2. MEASURED 2026-09-07 — the drift is live, not hypothetical

Re-derived every quoted document frequency in `src/config.py` from the current
`data/reference/dc_businesses.csv` (18,048 rows) using
`token_document_frequency` (`src/clean_names.py:164`) — the same function the
pipeline calls at `src/pipeline.py:149`, so this is the production basis rather
than a re-implementation.

**MEASURED — 9 of 20 documented figures no longer match the registry:**

| token | comment says | registry says | |
|---|---:|---:|---|
| GEORGETOWN | 83 | 82 | drifted |
| WASHINGTON | 282 | 272 | drifted |
| CAPITOL | 128 | 123 | drifted |
| SHAW | 12 | 11 | drifted |
| STREET | 199 | 190 | drifted |
| HOME | 132 | 128 | drifted |
| HOUSE | 106 | 105 | drifted |
| WORKS | 38 | 36 | drifted |
| WORK | 13 | 11 | drifted |
| CVS · STARBUCKS · SAFEWAY · TARGET · SUBWAY · WALGREENS · MCDONALD | 4 · 5 · 3 · 6 · 7 · 2 · 3 | identical | holds |
| DUPONT · PETWORTH · AVENUE · PLACE | 37 · 3 · 48 · 33 | identical | holds |

**MEASURED — and this next line is the honest half: no classification moves.**
`GENERIC_TOKEN_MIN_ROWS` is 15. Of the nine drifted figures, the only two that sit
anywhere near the floor are `WORK` (13 → 11) and `SHAW` (12 → 11), and both were
under it before and remain under it. Every other drifted token is an order of
magnitude clear of the boundary. **No token changes side, so no match decision
changes today.**

INFERRED, and flagged as such: the drift is most plausibly the registry edits of
scoreboard rows 54–59 — the idempotence fix, the placeholder and zip rules, and
the one corrected cell — each of which removed or altered rows. This was not
bisected and the brief does not need it to be. What matters is that figures moved
and nothing reported it.

**So the value of this task is not the nine corrections.** It is that the tenth
drift, the one that crosses 15 and silently changes what `is_generic_token`
returns, would arrive exactly as invisibly as these nine did.

## 3. Part 1 — bind the constant justifications to the registry

**Build a test that re-derives each documented figure and fails on mismatch.**

The pattern is Rust's doctests and the JDOCTOR line of work: a documentation claim
becomes a test oracle, so code and comment cannot diverge without the build going
red. Applied here it is narrower and simpler, because the claims are all integers
produced by one function over one file.

Suggested shape — `tests/test_config_claims.py`, new:

- A module-level table mapping token -> documented figure, transcribed from the
  comments in `src/config.py`, with the comment's line number beside each entry.
- One test that calls `token_document_frequency` over the real registry and
  asserts every figure matches, reporting **all** mismatches in one failure
  message rather than stopping at the first.
- One test asserting the *classification* rather than the count: every token the
  comments call "already generic by frequency" is `is_generic_token(...) is True`,
  and every token they call "under the floor" (`WORK`, `SHAW`, `PETWORTH`) is
  `False`. This is the assertion that actually protects behaviour; the count test
  protects the prose.

**Correct the nine figures in `src/config.py` in the same commit**, dated
2026-09-07 in the house style the file already uses, so the test passes on a true
baseline rather than on a frozen wrong one.

**Design note, and it decides the task's worth.** Assert the counts *exactly*, not
within a tolerance. A tolerance would convert this guard into the thing it is
meant to replace — a claim nobody checks. An exact assertion that goes red on a
registry rebuild is correct behaviour: a rebuild is precisely when these figures
must be re-derived, and `src/config.py`'s own STATUS block already says so
("re-derive these from freshly measured document frequencies rather than
adjusting them by argument"). The test is that sentence, enforced.

**Deliberately out of scope:** changing `GENERIC_TOKEN_MIN_ROWS`, or any threshold.
ROADMAP item 4 dropped that question 2026-08-15 and this task does not reopen it.
The floor stays 15; only the prose around it becomes checkable.

## 4. Part 2 — bind the replicated veto to the pipeline's

`scripts/build_stress_set_report.py:181-189` re-implements the pipeline's two
pre-nets. Its own comment says so:

> Replicate pipeline.py's two pre-nets, because both can knock a HIGH/MEDIUM name
> band down to REVIEW and thereby *open* the address rescue.

The replication hardcodes both the membership and the order: `quadrant_conflict`
first via `conflicts_with_entered_address`, then
`lacks_distinctive_name_evidence`.

**MEASURED 2026-09-07 — the order currently matches.** `src/pipeline.py:225` runs
`conflicts_with_entered_address`, `:240` runs `lacks_distinctive_name_evidence`,
in that order. **This is a drift risk, not a live bug, and the brief must not be
read as reporting a defect.**

**MEASURED — nothing guards it.** There is no test file for
`scripts/build_stress_set_report.py`; `ls tests/ | grep -i "stress\|report"`
returns nothing.

What makes this worth a guard rather than a shrug is *what* drifts. The stress-set
worksheet is a diagnostic instrument — its `route_to_confidence` and `pre_net_veto`
columns are how a human reasons about why a row landed where it did. A third
pre-net added to `src/pipeline.py`, or the two reordered, leaves this file
silently reporting the old mechanism. A tool that misreports *why* is this
project's signature failure, and the catalogue is 32 entries long because of it.

Suggested shape — `tests/test_stress_set_report.py`, new. Two options, and the
second is preferred:

1. **Guard the duplication.** Assert that the pre-nets named in the report script
   are exactly the ones `src/pipeline.py` applies before its address rescue, and
   in the same order. Cheap, but couples a test to source-position facts and will
   be brittle.
2. **Remove the duplication.** Extract the two pre-nets from `src/pipeline.py`
   into one small named helper both callers use — the "single authoritative home"
   the DRY-as-knowledge argument asks for — then test that helper once. This is
   the better fix and the more invasive one: it **does** change `src/`, so it
   needs its own decision.

**Recommendation: scope part 2 as option 1 in this task, and raise option 2 as a
separate question for the owner.** Option 2 touches `process_complaints()`, the
function every Tier A row flows through, and this repo's history (RESOLVE-5,
RESOLVE-6, the rejected `parse_premise_address` merge) is unanimous that a
structural change to the resolver needs a defect behind it and a population that
exercises it. A drift that has not yet happened is not that defect.

## 5. What this task deliberately does not do

- **It does not refactor `process_complaints()`.** At 544 lines and 46 branches it
  is the largest function in the repo, and its eight safety nets are inline with
  their ordering implicit in code position. No defect is currently attributed to
  that size. ROADMAP already rejected a same-shaped refactor — the
  `parse_premise_address` shared helper — as "a refactor with no defect behind it,"
  and that reasoning applies here unchanged.
- **It does not touch any threshold or label.** No `src/config.py` *value* moves;
  only comments and new tests.
- **It does not reopen ROADMAP items 3 or 4.**

## 6. Governance

Protected surfaces, per `EVAL.md` Rule 2 and `.githooks/pre-commit`: no CSV under
`data/eval/` or `data/synthetic/`, no scorer (`eval_against_labels.py`,
`score_clusters.py`, `eval_path_agreement.py`), no existing scoreboard row, no
`data/reference/dc_businesses.csv`. Part 1 reads the registry and must not write
to it.

**MEASURED 2026-09-07, and worth knowing before you plan a commit:
`.githooks/pre-commit` blocks a brand-new CSV as well as an edited one.** It
greps `git diff --cached --name-only --diff-filter=ACMR`, and `A` is *added*, so
`data/synthetic/anything.csv` trips the Rule 2 block on its first commit. The
rule permits the addition; the hook cannot tell an add from a rewrite. Committing
one needs `OAG_EVAL_EDIT_AUTHORISED=1` and the authorisation recorded per Rule 5.
Neither part of this task adds a CSV, so neither needs the override — but an
earlier draft of this brief claimed new CSVs pass freely, and they do not.

Tag every mechanism claim `MEASURED` / `INHERITED` / `INFERRED`, per the repo skill
`verify-diagnosis`.

## 7. Verification obligations

- `.venv/bin/python -m pytest -q` -> at or above **595 passed**, plus the new tests.
- Tier A -> **201/201**, and reported as *unchanged and structurally incapable of
  moving*: this task adds tests and edits comments, so a green Tier A is zero
  exposure rather than zero regression. Do not present it as a safety signal.
- `git status --short src/` -> shows `src/config.py` only, and its diff must be
  **comments only**. Confirm with `git diff src/config.py` that no assignment
  changed.
- Negative control, and it is the one check that proves the guard works: plant a
  wrong figure in the table, confirm the test goes red, revert it. A guard never
  observed failing is not known to guard anything.

## 8. Proposed scoreboard row (NOT appended)

Draft for the owner. Column format follows the existing rows.

**Renumbered 2026-09-07: this is no longer row 60.** Row 60 was appended that
day for TENANT-1, and this draft was deliberately withheld because none of the
work it describes exists — neither test file has been written and the nine
figures below are still stale in `src/config.py`. `EVAL.md` carries a note under
row 60 recording that. Take the next free number when this actually builds; the
`60` in the table below is left only so the row's shape stays readable.

| # | change | date | Tier A | per-row diff |
|---|---|---|---|---|
| 60 | **DOCDRIFT-1 — two unguarded documented claims bound to checks.** (1) `src/config.py`'s quoted document frequencies were re-derived from the current 18,048-row registry via `token_document_frequency`, the production basis: **9 of 20 had drifted** (GEORGETOWN 83->82, WASHINGTON 282->272, CAPITOL 128->123, SHAW 12->11, STREET 199->190, HOME 132->128, HOUSE 106->105, WORKS 38->36, WORK 13->11). **No token crosses `GENERIC_TOKEN_MIN_ROWS` = 15** — `WORK` and `SHAW` were under the floor before and after — so **no classification and no match decision moves**; the figures were stale, not wrong in effect. Nine comments corrected and dated; no value changed. New `tests/test_config_claims.py` re-derives every figure and asserts the classification each comment claims, so the tenth drift — the one that does cross 15 — fails the build instead of arriving silently. (2) `scripts/build_stress_set_report.py:181` replicates the pipeline's two pre-nets and their order; MEASURED as currently faithful to `src/pipeline.py:225`/`:240`, and MEASURED as having no test of any kind. New `tests/test_stress_set_report.py` asserts membership and order against the pipeline. | 2026-09-07 | **201/201** — unchanged, and **structurally incapable of moving**: no `src/` value changed, `src/config.py`'s diff is comments only, and the two new test files are not imported by `src/pipeline.py` or any scorer. A green Tier A here is zero exposure, not zero regression. | **none — zero rows changed decision.** `git diff` over `src/` is comments-only and every threshold assignment is byte-identical; `entity_id`, `confidence`, `resolution_note` and `suggested_entity_id` are unchanged on all 201 Tier A rows. Rule 4 satisfied by construction rather than by measurement, and stated as such. |

## 9. Sequencing

TENANT-1 first — it is live in the same directories. Then part 1, which is
self-contained and carries the measured finding. Then part 2 option 1. Option 2,
the extraction into a shared helper, goes to the owner as a question rather than
into a build.
