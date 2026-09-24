# TASK DOCDRIFT-1 — bind two documented claims to a check that fails when they drift

> **Superseded plan (2026-09-24):** the work order now lives in docs/09_24_26CompleteAssessment.md; next-step lists below are historical.

**Date:** 2026-09-07
**Status authority:** `EVAL.md`. This note was a brief, not a status record.

**BUILT 2026-09-07.** Both parts are live: `tests/test_config_claims.py`,
`tests/test_stress_set_report.py`, and the nine corrected figures in
`src/config.py`. Two of this brief's own claims were measured false before the
build and are corrected in place below — §3's classification assertion, and the
argument in §2 about what the guard buys. The §8 row was rewritten to match what
was actually built and appended as row 61. Read the corrections, not just the
original text: this brief is now a record of a plan *and* of where the plan was
wrong.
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

> **CORRECTED 2026-09-07, MEASURED, original left readable above.** That last
> sentence is false for all nine drifted tokens, and the error is the one this
> repo keeps making — a mechanism read off the code rather than run.
> `is_generic_token` (`src/clean_names.py:337`) returns `True` for any token on
> `DC_NEIGHBORHOOD_WORDS`, `COMMON_NONBRAND_WORDS` or `STATE_NAMES` **before** it
> reaches the frequency floor at `:339`. Every one of the nine drifted tokens is
> on one of those lists, so its count is never consulted and could drift to any
> value without moving a classification. A "tenth drift that crosses 15" is
> possible only for the seven tokens no list covers — CVS 4, STARBUCKS 5,
> SAFEWAY 3, TARGET 6, SUBWAY 7, WALGREENS 2, MCDONALD 3 — and those seven are
> exactly the ones that did **not** drift.
>
> The task survives the correction, re-aimed. The count guard protects prose
> that a human reads and trusts, which is what `src/config.py`'s header asks
> for; the behavioural guard is the seven brand tokens, and
> `tests/test_config_claims.py` now separates the two groups explicitly rather
> than treating all twenty as one undifferentiated set of decisions.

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

> **CORRECTED 2026-09-07, MEASURED. The second half of that bullet is wrong and
> the test as specified would have failed on its first run.**
> `is_generic_token("WORK", doc_freq)`, `is_generic_token("SHAW", ...)` and
> `is_generic_token("PETWORTH", ...)` are all **`True`**, not `False`. `WORK` is
> in `COMMON_NONBRAND_WORDS`; `SHAW` and `PETWORTH` are in
> `DC_NEIGHBORHOOD_WORDS`. Being under the floor is not the same as being
> non-generic — the list branch decides them first and never reads the count.
>
> What was built instead asserts the *branch* rather than a bare boolean: each
> documented token is classified as list-decided (13 of them) or
> frequency-decided (7), the two groups are asserted non-empty so neither can
> pass vacuously, and a token moving between them fails. That is the assertion
> the bullet was reaching for, because a list-decided token under the floor
> flips to non-generic the moment someone removes it from a list — which is a
> real match-decision change, unlike a drift in its count.

**Two departures from the shape above, both deliberate.**

1. **The comment is the oracle, not a table in the test.** The brief specified
   "a module-level table mapping token -> documented figure, transcribed from
   the comments". A transcription reintroduces exactly the drift being guarded:
   the copy and the comment can diverge and the test still passes. Instead
   `src/config.py` now brackets its checked figures with `# [df-claims]` /
   `# [/df-claims]` markers and the test parses them out of the file.
2. **No line numbers are recorded.** The brief asked for "the comment's line
   number beside each entry"; line numbers move whenever anything above them is
   edited, and this commit moved every one of them. The markers locate the
   claims instead.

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

> **BUILT 2026-09-07 as option 1, but not in the brittle form option 1
> describes.** `tests/test_stress_set_report.py` parses both files with `ast`
> and extracts the pre-nets structurally: a pre-net is a call to a name imported
> from `src.disambiguate` appearing in an `if` test, before that function's first
> `disambiguate_by_address` call. No line number is written into the test, so
> the "couples a test to source-position facts and will be brittle" objection
> does not apply to what was built. Verified by ablation: swapping the two nets
> in the report script alone fails the replication test, and adding a third net
> to `src/pipeline.py` alone fails both tests.
>
> **What it does not catch, recorded rather than glossed.** It compares
> membership and order, not semantics. `src/pipeline.py` runs its nets as two
> sequential `if`s whose second is guarded by `entity_id is not None`; the report
> script writes `if`/`elif`. Those agree today. A change to that *guard* — rather
> than to which nets exist or their order — would diverge without failing. Option
> 2 is what closes that gap.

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

> **MET 2026-09-07.** `pytest` **629 passed, 58 warnings** (625 baseline, +4).
> Tier A **45/45, 45/45, 21/21, 90/90 = 201/201**, all four re-run, and reported
> below as zero exposure rather than as a safety signal. `git status --short
> src/` shows `src/config.py` only and its diff is comments-only — checked by
> filtering the diff to non-comment lines, which returns empty. Negative
> controls: seven, five on part 1 and two on part 2, each reverted and the tree
> confirmed clean afterwards. Details in `EVAL.md` row 61.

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

> **SUPERSEDED 2026-09-07 — built and appended as row 61, and the draft below
> was NOT the row that landed.** The table that follows is left readable as a
> record of what was planned. Two things in it are wrong and row 61 says so:
>
> 1. It describes the guard's value as catching a drift that "does cross 15" and
>    so changes what `is_generic_token` returns. All nine drifted tokens are
>    decided by list membership at `src/clean_names.py:337`, which is reached
>    before the frequency floor at `:339`, so none of their counts is ever
>    consulted. See the correction in §2.
> 2. Its Tier A cell is right for the wrong reason in one detail: it is a green
>    read as zero *exposure*, which the cell does say — that part stands.
>
> Row 61 also records the two departures from §3's specified shape (markers in
> `src/config.py` as the oracle rather than a transcribed table; no line numbers
> in either test) and the seven negative controls run against both guards.

| # | change | date | Tier A | per-row diff |
|---|---|---|---|---|
| 60 | **DOCDRIFT-1 — two unguarded documented claims bound to checks.** (1) `src/config.py`'s quoted document frequencies were re-derived from the current 18,048-row registry via `token_document_frequency`, the production basis: **9 of 20 had drifted** (GEORGETOWN 83->82, WASHINGTON 282->272, CAPITOL 128->123, SHAW 12->11, STREET 199->190, HOME 132->128, HOUSE 106->105, WORKS 38->36, WORK 13->11). **No token crosses `GENERIC_TOKEN_MIN_ROWS` = 15** — `WORK` and `SHAW` were under the floor before and after — so **no classification and no match decision moves**; the figures were stale, not wrong in effect. Nine comments corrected and dated; no value changed. New `tests/test_config_claims.py` re-derives every figure and asserts the classification each comment claims, so the tenth drift — the one that does cross 15 — fails the build instead of arriving silently. (2) `scripts/build_stress_set_report.py:181` replicates the pipeline's two pre-nets and their order; MEASURED as currently faithful to `src/pipeline.py:225`/`:240`, and MEASURED as having no test of any kind. New `tests/test_stress_set_report.py` asserts membership and order against the pipeline. | 2026-09-07 | **201/201** — unchanged, and **structurally incapable of moving**: no `src/` value changed, `src/config.py`'s diff is comments only, and the two new test files are not imported by `src/pipeline.py` or any scorer. A green Tier A here is zero exposure, not zero regression. | **none — zero rows changed decision.** `git diff` over `src/` is comments-only and every threshold assignment is byte-identical; `entity_id`, `confidence`, `resolution_note` and `suggested_entity_id` are unchanged on all 201 Tier A rows. Rule 4 satisfied by construction rather than by measurement, and stated as such. |

## 9. Sequencing

TENANT-1 first — it is live in the same directories. Then part 1, which is
self-contained and carries the measured finding. Then part 2 option 1. Option 2,
the extraction into a shared helper, goes to the owner as a question rather than
into a build.
