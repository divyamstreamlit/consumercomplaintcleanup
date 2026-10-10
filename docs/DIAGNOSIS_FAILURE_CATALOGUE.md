# Catalogue of refuted diagnoses

**Compiled 2026-08-27** by a read-only sweep of the working tree, as the
evidence base for `.claude/skills/verify-diagnosis/SKILL.md`. Every quotation
below is from a file in this repo; line references were accurate at compile
time and, like all line references here, drift.

**Purpose.** `docs/archive/AUTOPSY_2026-07-26.md:106` — *"work has repeatedly been queued off
assertions that turned out to be wrong."* This file is the enumeration behind
that sentence, so the pattern can be recognised rather than re-derived.

---

## How to read this

**39 instances**, in two classes a checklist must not conflate. The counts
below are the row counts of the two tables in §A and §A.2; if you add an entry,
re-count both tables and update this line, the skill's front matter and
`docs/CODEMAP.md` together.


- **Class I — false when written (32).** A causal mechanism was asserted, later
  measured, found wrong. This is the class a pre-flight gate can prevent.
- **Class II — true when written, decayed afterwards (7).** Correct at
  authoring time, invalidated by later work. No reasoning discipline prevents
  these. The countermeasure is the repo's amendment idiom: *correct in place
  with a dated note, never silently rewrite.*

**Provenance of the "genesis" column.** **[stated]** means the repo itself
records how the wrong claim was arrived at, and it is quoted. **[inferred]**
means the record shows claim and refutation but not genesis, so the
classification belongs to the compiler, not the repo. **Do not quote an
[inferred] cell as if the repo said it.**

---

## A. Index — Class I

| # | Instance | Where the false claim lives | Genesis | Src |
|---|---|---|---|---|
| 1 | `RECOMMENDATIONS.md`, entire document | deleted; autopsied at `ROADMAP.md:11-38` | read code, reasoned forward, never ran it (+ fabrication) | [stated] |
| 2 | Docket item 3's promotion line | `HANDOFF_2026-08-24.md:305-339` | read code and reasoned forward; stale line refs | [stated] |
| 3 | Item 3 restated in the sequencing doc | `docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md:46-58` | inherited from an earlier doc unchecked | [stated] |
| 4 | "Tier B may lean on it, measure first" | `STRESS_SET_DECISIONS.md:180` | inherited by two handoffs unchecked | [stated] |
| 5 | RESOLVE-5's briefed discriminator | `ROADMAP.md:523-531` | measured on the wrong subpopulation | [stated] |
| 6 | RESOLVE-6 ordinal-collision fix | `ROADMAP.md:560-604` | reasoning sound, population never checked | [stated] |
| 7 | RESOLVE-7's "11,816 / 11,816" headline | `docs/tasks/closed/SEQUENCING_2026-08-24_remaining_fixes.md:115-126` | count never joined to a pipeline outcome | [stated] |
| 8 | RESOLVE-8 corridor arithmetic | same file, `:260-292` | derived from a formula, never checked against data | [stated] |
| 9 | `TASK_REFACTOR`'s premise→conclusion | same file, `:91` | generalised from a *label* ("OCR") not behaviour | [stated] |
| 10 | Tier B three-valued merge policy | `EVAL.md:1445-1448` | arithmetic instead of joining to labels | [stated] |
| 11 | "Target site 1 instead" | `EVAL.md:1449-1452` | shape argument from token vocabulary | [stated] |
| 12 | `margin <= 4.0`'s justification | `EVAL.md:1453-1461` | asserted band property, never enumerated | [stated] |
| 13 | Row 3's "beats stem baseline!" | `EVAL.md:218-220` | one error direction reported alone | [stated] |
| 14 | Block-3 collapse blamed on the token floor | `EVAL.md:1013` ff | assumed a threshold was the lever | [stated] |
| 15 | "CVS 47" justifying the floor at 50 | `src/config.py:50-57` | count taken over a corrupted population | [stated] |
| 16 | "'Georgetown' appears in ~4 rows" (really 83) | `src/config.py:71-78` | inherited from a ~2,000-row registry | [stated] |
| 17 | "~9 rows for STREET" (really 199) | `src/config.py:105-112` | same | [stated] |
| 18 | `RESIDENTIAL_RENTAL_WORDS` by frequency | `src/config.py:130-175`; commit `83aa0dd` | corpus correlation mistaken for signal | [stated] |
| 19 | PERF-1's projections for sibling functions | `docs/archive/tasks/TASK_PERF5_disambiguate_step1_scan.md:735-750` | generalised from one measured case (~2× off) | [stated] |
| 20 | PERF-1's "step 4 not needed" | same file, `:755-759` | forecast necessity of unmeasured work | [stated] |
| 21 | Item 1's "both-present-and-differ and nothing else" | `HANDOFF_2026-08-24.md:214-215` | read rows, reasoned forward | [inferred] |
| 22 | Item 4a's "Keep both guards" | `HANDOFF_2026-08-24.md:402-403` | necessity asserted without one-at-a-time ablation | [inferred] |
| 23 | Item 4c's S150 diagnosis | `HANDOFF_2026-08-24.md:438` | reasoned from row content, not a trace | [inferred] |
| 24 | Row 26 route (d), APT/UNIT | `EVAL.md` row 26 notes | generalised from labelled corpus to population | [inferred] |
| 25 | Row 28's literal reading of the ruling | `src/pipeline.py` junk-floor comment | translated intent to implementation unmeasured | [stated] |
| 26 | Four inherited-doc errors | `docs/archive/AUTOPSY_2026-07-26.md:136` ff | inherited unchecked | [stated] |
| 27 | Q1 abbreviation ruling | `STRESS_SET_DECISIONS.md:117-142` | ruling generalised past its evidence | [stated] |
| 28 | D2 reconciliation-note advice | same file, `:156-158` | deference to consistency over correctness | [stated] |
| 29 | `TASK_GOVERNANCE`'s own three numbers | `TASK_GOVERNANCE_purge_documentation_contradictions.md:10-30` | inherited pre-consolidation constants | [stated] |
| 30 | Item 2's path-agreement acceptance signal | `EVAL.md:1199` ff | criterion assumed satisfied, never run | [stated] |
| 31 | "Re-run the builder to revert" | `EVAL.md:620-632` | assumed a script's semantics from its name | [stated] |
| 32 | **Item 4c's prescribed `doc_freq` floor** | `docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md` §2 | **named one arm of a disjunction as the cause** | [stated] |

---

## A.1 The most instructive entries in full

### A2 — "the promotion holds those three rows" *(the central instance)*

**Claim** (`HANDOFF_2026-08-24.md:305-339`): three Q3 rows sit at `REVIEW` only
because the reverse-address fallback promotes them —
`if confidence == "NO_MATCH": confidence = "REVIEW"`.

**Refutation** (`docs/tasks/closed/HANDOFF_2026-08-26_item3_q3.md:24-29`): *"**That line fires on
0 of 486 corpus rows.** Ablated to `pass`, not one row moves."* The true holder
is the Stage-5 junk floor's `not address_lead` conjunct.

**Genesis [stated]**: the docket's line references *"were already stale before
this session."* Read code, reasoned forward, on line numbers that had drifted.

**Cheap check**: ablate to `pass`, re-run 486 rows, diff per row. One sweep.

**Discipline note the same file adds**: *"Zero fires across 486 rows is not the
same as dead code."*

---

### A6 — RESOLVE-6, where the reasoning was right and the sign was wrong

**Claim**: every short ordinal collides with its teen counterpart at exactly
85.7, one point over `_STREET_NAME_MATCH_THRESHOLD = 85` — 56 colliding pairs
across 62 ordinal street names. Requiring exact equality removes a real error
source.

**Refutation**: *"The measurement inverted it."* 300 trials → **295 correct / 5
REVIEW / 0 wrong**. The collision does useful repair far more often than harm.

**Genesis [stated]** (`ROADMAP.md:577`): *"**The reasoning was sound; the
population was never checked.**"* The threshold really was the lever; the error
was about the *sign* of the effect.

**The transferable lines**: *"zero occurrences, not zero exposure"* (`:600`);
*"a fix must be measured on a population that can actually exercise it, and a
flat eval is not evidence until the eval is shown to contain the phenomenon"*
(`:602-604`); and from the measurement doc, *"Neither tier could have caught
this, which is the transferable part."*

---

### A7 / A10 — counts never joined to an outcome

**RESOLVE-7** headlined *"blocked 11,816 / 11,816 synthetic ordinal swap errors
(100.0%)"*. Refutation: *"a string-metric count that was never joined to a
pipeline outcome. **It counts the same events RESOLVE-6 measured as helpful.**"*

**Tier B merge policy** (`EVAL.md:1445-1448`) inferred *"the band is mostly
correct merges"* from band size (84%) against the pairwise wrong-merge rate
(0.95%) — *"**arithmetic, not measurement**"*. Joined to the labels, *"the
correct conclusion is the opposite."*

The header for both corrections (`EVAL.md:1442`) names the general technique:
*"Both were caught by **asking whether the process actually minimizes wrong
merges**, and both came from **reporting counts without joining them to
truth**."*

---

### A22 — the right outcome from an ablation is often a re-labelled warrant

Item 4a's handoff said *"Keep both guards even though the 8 target rows would
clear a looser test."* Per-guard ablation (row 25, commit `4e84c41`) found the
quadrant guard *"the only guard that is uniquely load-bearing"*, while of the
`PlaceName` guard: *"**Measured, this guard catches nothing the others miss** …
kept as a deliberate conservative gate, not a demonstrated necessity."*

**The guard was kept.** Only its warrant changed, from *necessary* to
*conservative*. That is usually the right disposition — not deletion.

---

### A32 — one arm of a disjunction named as the cause *(2026-08-27, scoreboard row 29)*

**Claim** (`docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md` §2): `S149` is held at `REVIEW`
by `references_known_brand`'s signal 1, whose tokens are *"genuinely rare"*;
therefore *"a floor **under** signal 1 … is the obvious shape."*

**Refutation** (486 rows, eight corpora, arm-by-arm ablation): the gate is a
**disjunction of three arms**, and a floor gates only the first. Signal 3 fires
on `S149` independently. Measured: `doc_freq >= 3` moves **0 rows**;
`doc_freq >= 4` moves **1 row, not the target**; `S149` stays `REVIEW` under
both, and **Tier A stays 201/201 under both.** Only removing signals 1 and 3
together moves it, costing **12 Tier A rows (201 → 189)**.

**Genesis [stated]**: the spec named *a* sufficient cause as *the* cause. It
also inherited an exemption from the repo's own refusal table
(`STRESS_SET_CONFIDENCE_ALGORITHM.md`) on the ground that S149's tokens are
*"genuinely rare rather than rare-by-exclusion"* — but a frequency floor cannot
read *why* a token is rare, and they interleave with the protected brands
(`INTERNET` 3 = `SAFEWAY` 3; `ONLINE` 2 = `WALGREENS` 2; `SELLER` 1 =
`MAKETTO` 1).

**Two new reading rules this instance contributes:**

1. **A single-arm ablation that moves nothing is ambiguous, not a result.**
   Ablate each arm **and** all arms together.
2. **A green acceptance gate can mean the fix never fired.** Building the
   prescribed floor and checking it as specified yields **Tier A 201/201** and
   a change that does nothing to its own target row.

---

## A.2 Class II — true when written, decayed later

Included so a gate does not misdirect agents to "reason harder" about them.

| Where | What decayed | Handling |
|---|---|---|
| `STRESS_SET_CONFIDENCE_ALGORITHM.md:130-151` | *"was true when written and is false as of row 28"* | dated amendment, original intact |
| same, `:82-88` | *"Superseded 2026-08-24 by docket item 4a (row 25)"* | dated banner naming the superseding row |
| same, `:276-280` | *"Route 4 did not exist when this file was written"* | dated banner |
| same, `:233-266` | *"This table and the claim under it are stale … Do not quote the old numbers."* | warning banner; table left intact rather than half-rewritten |
| `src/clean_names.py:356-400`; commit `7e1e5c2` | `names_residential_rental`'s docstring *"outlived its own caller contract"* | amended in place, naming the row |
| `ROADMAP.md:373` | *"the arithmetic above is stale, the question is not"* | separates decayed number from live question |
| `HANDOFF_2026-08-24.md` `:351` `:363` `:388` | line numbers drifted | **deliberately left uncorrected** as the historical docket record |

The pattern across all seven: **never silently rewrite.** State the date, state
what superseded it, leave the original readable.
`docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md:46` — *"struck here rather than silently
edited"*; `:255` — keeping a stale table *"intact rather than half-rewritten"*
is safer than a partial repair.

---

## B. What the repo already says against this

**The five rules** (`AGENTS.md:15-35`, verbatim from `EVAL.md:11-27`). Preamble:
*"They are not style preferences. **Every one of them exists because this
project already lost work the way the rule prevents.**"* Rule 4 —
*"Per-row diff, not headline counts … **Totals have hidden a regression here
before.**"* — is the direct structural answer to A7, A10 and A13.

**The standing prior** (`docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md:199-204`):

> *"corridor chains, Soft-TF-IDF and τ=0 all push the pipeline to resolve more
> or veto more by tuning a score, and this project holds two closed negative
> results (RESOLVE-5, RESOLVE-6) from that reflex — plus five refused routes in
> row 26. Row 27 moved three rows that six score-tuning attempts could not, by
> giving the pipeline a fact it did not have. **Prefer a missing fact over a
> moved threshold.**"*

**Population probes** — *"Every one of them needs its population probe joined to
a pipeline outcome **before** it is briefed, not after"*
(`docs/tasks/closed/SEQUENCING_2026-08-24_remaining_fixes.md:385`); *"gate on a population probe
first"* (`docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md:225`).

**Constants** — `src/config.py:5-11`: *"Do not trust a document-frequency claim
in this file that is not dated 2026-07-26 or later."* `src/config.py:136`:
*"**DECLARED, NOT DERIVED** — and the attempt to derive it is recorded so it is
not retried."* `ROADMAP.md:355`: *"Treat 85 as load-bearing and
un-instrumented — not as tuned."*

**Scope** (`AGENTS.md:115-124`) — *"If you find a second defect, write it down;
do not fix it in the same change."* · *"invert the assertion and say so in the
test's docstring"* · *"**Comments in this codebase carry measurements. Do not
strip them.**"*

**Label-quality bound** (`EVAL.md:125-144`) — *"nothing in the label-building
process checked that an expected `entity_id` was the best-supported answer for
its input."* This bounds how much a green Tier A proves.

---

## C. Verification techniques this repo has actually used

1. **Ablate to `pass`, re-run all corpora, diff per row.** Default first move.
2. **`inspect.getsource` on the imported module** — confirm the ablation is live.
3. **Rebind a patched function in every importing module.** `src/pipeline.py`,
   `src/api_resolve.py`, `src/embedding_resolve.py` import by name; *"patching
   the defining module alone silently does nothing and produces a convincing
   null result."*
4. **Verify through the entry point** (`process_complaints`), not the unit.
5. **Interpret a zero correctly** — unreachable vs unexercised vs dead. Say which.
6. **Degraded-name probe** (160 rows), recorded with its one accepted false
   negative (`GWC DISTRICT RESIDENTIAL LLC` at address `0 NW`).
7. **Population / exposure probe before building**, joined to an outcome.
8. **Counterfactual outcome trial** on synthetic perturbations (300 rows, fixed
   seed) — converts an exposure count into an outcome measurement.
9. **Collision-surface enumeration** — establishes exposure only; do not stop there.
10. **Guard ablation, one guard at a time**, with each result labelled honestly.
11. **Guard ablation vs over-widening probe, kept distinct.** A guard ablation
    should fail exactly one test; an over-widening probe should fail the test
    that exists to refuse the broader fix.
12. **Every new test verified to fail under its own ablation** (commit `dbcf6c3`).
13. **Tests assert their own precondition** so they cannot pass vacuously.
14. **`git worktree` at the prior commit** to produce a genuine "before" side.
15. **Simulate the hazard rather than reason about it** — two re-key bugs *"both
    found by simulating item 3 rather than by reasoning about it."*
16. **Re-measure with the shipped function, not the probe's stand-in.** A probe
    that approximates the real predicate produces a number about the probe.
17. **Byte-identical / determinism gate** — and know what it covers. PERF-1's
    byte-identical check and its timing number covered *different files*.
18. **"Unchanged by construction is checked, not assumed."** And the positive
    form: when a static argument shows a metric cannot move, say the run was not
    done — *"Be honest about the gap."*
19. **Score each disagreement against the labels** rather than reporting an
    agreement rate. Yielded a far stronger claim than 249/251.
20. **Coincidence-as-evidence, with its strength stated** — *"the two numbers
    have no reason to coincide otherwise."*
21. **Arm-by-arm ablation of a disjunction**, each arm and all arms together
    *(added 2026-08-27, row 29)*.
22. **Build indexes once and share them** across every variant and corpus; the
    registry is a keyword argument, not a re-scan *(row 29)*.

---

## D. Synthesis

Across all 32 Class I instances the same step fails, and it is always the same
step: **a claim about *why* a row lands where it does was formed from something
adjacent to the decision rather than from the decision itself** — from the
source text of a line, the name of a function or a corpus, a count of string
events, a band's size, a formula, or a document that said so first — and then
written into a brief in the imperative mood, which stripped the hedge that would
have marked it underdetermined.

RESOLVE-7 counted 11,816 string events and asserted a pipeline benefit. The
Tier B note counted 84% of a band and asserted its composition. The docket read
`src/pipeline.py:363` and asserted three rows depended on it. `TASK_REFACTOR`
read the word "OCR" and asserted provenance. RESOLVE-5 measured one suite and
asserted a separation over five. Item 4c named one arm of a disjunction and
asserted it was the cause.

**In every case the refuting measurement was cheaper than the work the false
claim authorised.** That is the finding that should drive the gate: the failure
is not that measurement is expensive — it is that *a plausible mechanism read
off the code feels like a measurement*, and nothing in the authoring moment
forces the author to name which of the two they have.

The two countermeasures the repo has converged on: **name the population your
claim ranges over and show the population contains the phenomenon**, and **join
every count to an outcome before it is briefed, not after** — with *"prefer a
missing fact over a moved threshold"* as the standing prior about which kind of
fix survives contact with measurement.

---

## E. Not verified by this sweep

Named rather than paraphrased, so the gaps are visible:

1. `TASK_RESOLVE1_exact_name_identity_escape.md` and
   `TASK_RESOLVE5_wrong_quadrant_house_number.md` — not opened. A5 rests on
   `ROADMAP.md:520-545`, not on the brief.
2. `EVAL.md:675-853` (rows 7–8 notes) — not read.
3. `EVAL.md:1250-1440` — read only in part.
4. The deleted `RECOMMENDATIONS.md` — relied entirely on `ROADMAP.md:11-38`'s
   restatement.
5. **Genesis for A21–A24 is inferred, not stated by the repo.**
6. `TASK_INSTR-1`'s deployment notes — cross-reference at `EVAL.md:1452` not
   located and read.
