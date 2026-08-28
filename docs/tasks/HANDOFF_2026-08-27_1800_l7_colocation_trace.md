# Mini handoff — L=7 co-location trace and EVAL.md row 37

**Date:** 2026-08-27, 6:00 PM

**Branch:** `resolve-1-exact-name-identity`

**HEAD at end of session:** `434eae1`

## What this session did

Traced the "still open, still not chased" item left by the last handoff: five
L=7 rows (plus a related `G0207`) that resolve `HIGH` to the correct entity
with a **typo'd** street but hold at `REVIEW` with the **correct** one.

### Mechanism found (MEASURED)

Each of the five affected seeded entities has a **same-name duplicate row in
the registry at the same street address**, under a formatting variant (e.g.
`AVENUE` vs `AVE`, quadrant present or absent) with a distinct `entity_id`.

- **Ablation, 6 of 6:** dropping only that duplicate row from the registry (in
  memory, no file written) flips the result from `REVIEW`/no entity to
  `HIGH`/right entity, including `G0207`.
- **`G0207` is a distinct case:** its sibling row is at a genuinely different
  address, not the same one, and it returns `REVIEW` in both arms with **no
  rank evidence at all** — consistent with the early `TIE_SCORE_GAP` return in
  `classify_match` (`src/clean_names.py:354`). The other five *do* produce
  rank evidence, so they aren't on that branch.
- **Instrument defect measured:** 31 of 300 seeded entities have a same-name
  duplicate; all 6 correct-street failures are inside those 31; 0 of the 269
  unique-name cases fail. Correct-street is 269/269 on unique names, 25/31 on
  duplicates.

### Correction to an earlier claim (this session, before it was written down)

A first pass claimed the two duplicate candidates always return
byte-identical rank evidence, so "there is no signal to rank on." Re-measured
before writing to `EVAL.md` and found this holds for **`G0058` only**. In
`G0140`, `G0169`, and `G0240` the seeded entity carries **strictly stronger**
evidence (`dir:agree` vs the duplicate's `dir:unknown`; `G0240` also
`hn:match` vs `hn:unavailable`) and the pipeline **still** returns `REVIEW`.
This is now the accurate statement in row 37: co-location suppresses the
confident answer even where the evidence *would* separate the two, and why is
**untraced**.

### How the typo evades the duplicate (INFERRED only, not ablated)

`address_registered_businesses` is populated in all six correct-street arms
and empty in all six typo'd arms — a correlate observed on 6 of 6, not a
mechanism that was isolated. Nothing in row 37 rests on this.

## EVAL.md changes (protected path, owner-authorized: "please edit the evaluation")

- **Row 37 appended** — the trace above, as a read-only diagnosis row. Notes
  cover the mechanism, the ablation, the corrected ranking-evidence claim, the
  `G0207` distinction, the instrument defect, and what the row does *not*
  license (no `src/` change proposed).
- **Row 36 amended** — a pure insertion (verified via word-diff: the only `-`
  line is the `--- a/EVAL.md` header, no original text removed). Marks row 36
  superseded the same day by row 37, records the owner's authorization, and
  withdraws two claims: that row 35's three corroborating rows are "the
  stronger basis" (they're the same artifact), and that "non-unique
  normalized names" was the right cut (the operative fact is the duplicate
  shares the *address*, not just the name). The `G0207` reading from row 36
  survives.
- Row 35 left untouched (Rule 2 — build sessions don't edit past rows).
- Gate re-run and passed before writing: `.githooks/pre-push` executed
  directly (not reimplemented) — exit 0, pytest **510 passed**, Tier A
  **201/201** (45/45, 45/45, 21/21, 90/90), denominators asserted.
- `git diff --numstat HEAD~1` = `2  1  EVAL.md`. Tree clean. Commit `434eae1`.

## Boundary for the next session

Two open threads, neither started, and no `src/` change is proposed by
anything above:

1. **Untraced (higher priority):** why co-location suppresses the confident
   answer even where the evidence would separate the two candidates. Read as
   "the co-location check likely gates ahead of the ranking rather than
   feeding into it" — a hypothesis, not yet measured. This probably subsumes
   the multi-tenant premises question below; run it first.
2. **Multi-tenant premises probe:** several *different* businesses at one
   address — the same address-index machinery seen from the other side. Not
   answered by this session. Must be read before anything touches stage 3.

Separately, **collapsing duplicate registry rows** is a distinct task with its
own blast radius, named but not started, and not implied by row 37.

Still standing from before: `is_single_transposition` measured inert (kept,
own decision needed to remove); L=7 retained in variant C's band but measured
inert; stress-set scorer schema mismatch (`eval_stress_cases_v1_150.csv`
columns vs scorer's expected columns) unresolved.

> **Status correction, 2026-08-27:** the boundary above is historical.
> Scoreboard row 37 traced the correct-street REVIEW cases to duplicate registry
> identities at the same address; row 38 shipped the guarded
> same-normalized-name categorical tie-break. Its 2,491-premise population
> probe found zero wrong assertions in 600 outcomes, while the broader
> different-business counterfactual remained refused because it moved C124.
> The stress-set schema was already resolved when row 23 adopted that set.
> Collapsing duplicate registry rows and deciding whether to remove the inert
> transposition branch remain separate work.
