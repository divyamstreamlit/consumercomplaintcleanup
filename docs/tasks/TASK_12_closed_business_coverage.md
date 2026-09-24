# TASK 12 — Coverage for businesses that have closed or let a licence lapse

> **Superseded plan (2026-09-24):** the work order now lives in docs/09_24_26CompleteAssessment.md; next-step lists below are historical.

Status: **scoped, not started.** Written 2026-09-17 after the expansion probe
recorded in `EVAL.md` row 96.

## What the probe settled

Read row 96 first. The short version, all MEASURED 2026-09-17:

- The expired family adds **19,882 net-new businesses**, +104% on the registry.
  They are mostly not renewals — only 6.9% collide with a shipped row.
- Tier A degrades monotonically with registry size (197 / 196 / 184 at
  12mo / 24mo / all) with **zero improvements at any size**.
- The damage is **displacement, not deletion**: 15 of 16 all-expired
  regressions never had an expired row as the winner, and in 11 no winner
  survived at all. The correct row is still in the registry and loses.
- **REVIEW-capped leads are inert.** Measured: 184→185 at full size, no change
  at either middle size. A cap on the winner cannot reach damage upstream of
  the winner.
- **Dropping one-off/event licences is not the lever either.** Measured
  2026-09-17: removing the 3,249 `Special Event` / `Charitable Solicitation` /
  temporary-fireworks rows gives 191/200 at full size and **197/200 and
  196/200 at 12 and 24 months — identical to the unfiltered variants.**
  C015, C030 and C140 survive it. This closes the hypothesis floated at the
  end of the probe write-up.
- **The motivating case is in no corpus.** 0 matches for closure language
  across every `data/synthetic/*.csv` and `data/eval/*.csv`.

Three routes remain. They are not alternatives to each other in the order
given — 0 is a precondition for 1 and 2.

---

## Option 0 — Build the corpus first (precondition, do this regardless)

**Nothing else on this page can be evaluated until this exists.** Every option
below would currently be measured only on its costs, and a flat eval would
prove nothing because the population cannot exercise the change.

Scope: ~30–50 labelled rows naming businesses absent from the active registry
and present in the expired family, written in the complaint registers the
existing suites use (yelp-style phrase, partial name, conversational
reference), with expected outcome recorded per row.

The interesting design question is what the expected outcome *should* be. A
complaint about a business that closed in 2023 is not a `NO_MATCH` — the office
still needs to know who it was. It is probably `REVIEW` carrying a suggestion,
which is what the quadrant-conflict precedent already does. That decision is
the owner's and should be written down before any row is authored.

Cost: 1 session. Risk: low. **Rule 5 applies** — a new label set is frozen once
reviewed, so get the expected-outcome ruling first.

## Option 1 — Second-pass lookup against a separate expired file

Do **not** merge expired rows into `dc_businesses.csv`. Keep them in a second
file consulted only when the primary pass returns no winner.

Why this is the strongest candidate: it is the only route that addresses the
measured mechanism. Displacement happens inside candidate ranking over one
registry; if the primary pass never sees an expired row, the 14 confidence-loss
regressions cannot occur by construction.

**"By construction" is a claim to check, not assume.** The residual risk
surface is precise and small: rows that currently expect `REVIEW` or
`NO_MATCH`. Those are the rows where the primary pass finds no winner and the
second pass would now fire — 76 of the 200 Tier A rows. C030 and C110, the two
wrong-direction failures the probe found, are both in that set. The gate is
whether a second-pass hit can be held at `REVIEW`-with-suggestion rather than
promoted, and unlike the cap tested in the probe, this cap sits on a pass that
only runs when nothing else won, so it has something to act on.

Cost: moderate — a loader, a second-pass hook in `src/pipeline.py`, and a
confidence ceiling. Runtime should be near-free on the 89% of rows that resolve
on the first pass; measure it, do not assume it.

## Option 2 — Fix candidate ranking so registry size stops mattering

The probe measured two causes of displacement. Both are addressable and both
are worth having independently of closed-business coverage, because both get
worse on every refresh as the registry grows.

**2a. `GENERIC_TOKEN_MIN_ROWS` is an absolute floor.** 391 tokens cross it
between 19,053 and 38,935 rows. Row 95 already noted the floor "tightens as the
registry grows." A proportional floor would be size-stable. **ROADMAP item 4
(recalibrate this constant) was dropped**, and `src/config.py` carries seven
`[df-claims]` figures pinned to the current value, so this is a scope change
needing the owner, not a tuning knob to reach for. The standing prior also
warns against it: six score-tuning attempts failed where supplying a missing
fact succeeded.

**2b. Candidate ranking is crowded out by name-similar rows.** Ledo Pizza went
5→9 candidates, Shaw Tavern 18→35. This is item 3's recorded mechanism and is
the genuinely hard problem. Treat as research, not a scheduled fix.

Cost: 2a is small but politically expensive; 2b is open-ended. **Neither should
be started before Option 0.**

---

## Recommended sequence

1. Option 0, with the expected-outcome ruling written down first.
2. Option 1, gated on the 76 `REVIEW`/`NO_MATCH` rows holding.
3. Option 2a only if Option 1's second pass turns out to be displaced by
   generic-token dilution in its own right — measure before assuming it is.

Do not reopen a status filter on the merged registry. That route is closed by
row 96 and by ROADMAP item 3 before it.

## Separate defect, not part of this task

The full expanded build produces 6 duplicate `entity_id` pairs — mixed-case
twins (`79 Potomac AVE SE` / `79 POTOMAC AVE SE`) that escape
`_address_dedup_key` because `parse_address` tags case-sensitively, then
collide on the content hash in `src/entity_ids.py`. **Latent: 0 occurrences in
the shipped registry.** It surfaces only under expansion, so it blocks Option 1
only if expired rows are ever id-assigned. Own item.
