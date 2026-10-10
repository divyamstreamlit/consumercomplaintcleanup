---
name: verify-diagnosis
description: Pre-flight gate for any claim about WHY a row lands where it does. Use before writing a mechanism claim into a brief or scoreboard row, before building a fix from an inherited spec, and before reporting a diagnosis as fact. This repo has 32 recorded instances of confidently-stated, measurably-wrong diagnoses; see docs/DIAGNOSIS_FAILURE_CATALOGUE.md.
---

# Verifying a diagnosis before you act on it

This repo has lost work to wrong diagnoses **32 recorded times**. Not to wrong
fixes — to *correct fixes for causes that were never the cause.*
`docs/archive/AUTOPSY_2026-07-26.md:106` named it first: **"work has repeatedly been queued
off assertions that turned out to be wrong."**

The evidence base is `docs/DIAGNOSIS_FAILURE_CATALOGUE.md`. This file is the
gate. It is short because it has to run every time.

---

## 0. When this fires

Any time you are about to do one of these:

- Write a sentence of the form *"row X lands at Y **because** Z"*.
- Build from a spec that contains such a sentence — **including a spec written
  by a previous session, by the owner, or by you earlier in this session.**
- Record a diagnosis in a scoreboard row, handoff, or commit message.
- Delete, disable, or "simplify" something on the grounds it is unused.

If you are only reading code to find out where something lives, this does not
fire. It fires the moment a *causal* claim forms.

---

## 1. The one question

> **Did I observe the decision, or something adjacent to it?**

Every one of the 32 false-when-written cases failed this and only this. The
claim was formed from something *near* the decision — the source text of a
line, the name of a function, a count of string events, the size of a band, a
formula, a document that said so first — and then written in the imperative
mood, which strips the hedge that would have marked it underdetermined.

**A plausible mechanism read off the code feels exactly like a measurement.**
Nothing in the authoring moment forces you to say which of the two you have.
This gate is that forcing step.

The refuting measurement has been **cheaper than the work the false claim
authorised** in every single recorded case: one ablation, one grep of four
symbol names, one join of 242 rows to labels, one dry run.

---

## 2. Classify the claim before you act on it

Tag every mechanism claim you are relying on. Write the tag down.

| Tag | Means | What you may do with it |
|---|---|---|
| **MEASURED** | You ran it and read the decision itself. Name the run and the population. | Build on it. |
| **INHERITED** | A doc/spec/comment/commit says so. You did not re-run it. | **Re-measure, or mark it unverified in your output.** Never build on it silently. |
| **INFERRED** | You reasoned it from code, names, counts, or shape. | Treat as a hypothesis. Measure before building. |

`HANDOFF_2026-08-26_item3_q3.md:236` states the standing rule for external
research docs: **"Treat them as leads to re-measure, not findings to build on."**
That rule is not special to those docs. It applies to every INHERITED claim,
including ones this repo authored.

**Two documents agreeing is not corroboration when one copied the other.**
(Catalogue A26: a stemming fix recommended by two separate handoffs, unnecessary.)

---

## 3. The eight ways this repo has actually gotten it wrong

Find yours. Run the check in the right column.

| # | Genesis | Cheap check that catches it |
|---|---|---|
| 1 | **Read the code, reasoned forward, never ran it** | Ablate the suspect line to `pass`; re-run the full corpus; diff per row. |
| 2 | **Inherited from an earlier doc unchecked** | Re-run it, or read the constant out of the *enforcing artefact* (`.githooks/pre-push`), never out of prose. |
| 3 | **Counted events, never joined them to an outcome** | Join the count to labels or to a pipeline verdict. A 100.0% number about string behaviour is not a result. |
| 4 | **Generalised from one row or a partial population** | Re-run the separation over *every* suite, not the one the probe was pointed at. |
| 5 | **Enumerated exposure, never measured outcome** | Exposure ≠ outcome. Generate the phenomenon deliberately and read the pipeline's verdict on each instance. |
| 6 | **Assumed a threshold was the lever** | Revert the threshold *alone* and re-run. If the effect persists, it was never the lever. |
| 7 | **Assumed a component's semantics from its name** | Dry-run it. (`build_reference_from_bbl.py` sounds idempotent; it is append-only — a dry run produced 73,593 rows.) |
| 8 | **Deferred to a prior ruling or doc over the evidence** | Ask what a future session reading only the artefact would conclude. A label designed to fail is worse than a correct label. |

---

## 4. How to measure it — the repo's actual toolkit

Full descriptions in the catalogue §C. The ones you will reach for most:

- **Ablate to `pass`, re-run all corpora, diff per row.** The default first move
  on any "line X holds row Y" claim.
- **`inspect.getsource` on the *imported* module** to confirm the ablation is
  actually live. Guards against a null produced by an edit that never reached
  the interpreter.
- **Rebind a patched function in every importing module.** `src/pipeline.py`,
  `src/api_resolve.py`, `src/embedding_resolve.py` import by name — *"patching
  the defining module alone silently does nothing and produces a convincing
  null result."*
- **Verify through the entry point** (`process_complaints`), not the unit. A
  unit test can pass while the pipeline path is unchanged.
- **Population probe before building.** Run the candidate predicate over the
  18,048-row registry and count fires *before* briefing it — and join those
  fires to an outcome. **"Gate on a population probe first."**
- **Counterfactual outcome trial.** Generate the phenomenon synthetically (300
  rows, fixed seed) and read the verdict per instance.
- **Guard ablation, one guard at a time.** Then label each honestly:
  *uniquely load-bearing* vs *kept as a conservative gate, not a demonstrated
  necessity.*
- **Every new test must fail under its own ablation.** A test that passes with
  and without the change tests nothing.
- **Tests assert their own precondition** so they cannot pass vacuously.
- **Build indexes once.** The registry and the eight `process_complaints`
  indexes are keyword arguments; build them once (~2.1s) and share them across
  every variant and corpus. Do not re-scan the registry per run.

---

## 5. Reading the result correctly — where the gate is usually failed twice

Getting a number is not the hard part. Reading it is.

**A zero has three readings.** Unreachable · reachable-but-not-exercised-by-this-corpus ·
genuinely dead. **Say which one you are claiming.**
*"Zero fires across 486 rows is not the same as dead code."*
*"Zero occurrences, not zero exposure."*

**A disjunction cannot be ablated one arm at a time.** If the gate is
`A or B or C`, a single-arm ablation that moves nothing is **ambiguous, not a
result.** Ablate each arm **and** all arms together.
> *Recorded 2026-08-27, scoreboard row 29.* Item 4c's spec named signal 1 of
> `references_known_brand` as what holds `S149`. Ablating signal 1 alone moves
> the row not at all — which reads as *"signal 1 is not the lever"*. The truth
> is *"signal 1 is **a** lever, and so is signal 3."* Only removing both moves
> it — at a cost of 12 Tier A rows.

**A green eval is not evidence the fix worked.** It can mean the fix never
fired. Check *why* a row was protected, not just that it was.
> *Same row.* The prescribed `doc_freq` floor passes **Tier A 201/201** — and
> moves its own target row **not at all**. A session that built it and checked
> it the way the spec said would have shipped a no-op and read the green as
> permission.

**"Unchanged by construction" is checked, not assumed.** Tier A flatness can be
*enforced* by the pre-push hook, in which case it proves nothing about your
change.

**A flat eval is not evidence until the eval is shown to contain the
phenomenon.** *"A fix must be measured on a population that can actually
exercise it."*

**Report both error directions.** Never a single blended score (Rule 3).
Per-row diff, never headline counts (Rule 4) — **"totals have hidden a
regression here before."**

---

## 6. Before you write it down

- State the **population** the claim ranges over, and show it contains the
  phenomenon.
- Mark INHERITED and INFERRED claims as such **in the artefact**, in the same
  sentence. The imperative mood is what stripped the hedge every previous time.
- **Be honest about the gap.** If you argued statically that a metric cannot
  move rather than running it, say the run was not done.
- If a claim you inherited turns out false, **correct it in place with a dated
  note. Never silently rewrite it** — leave the original readable and say what
  superseded it. Seven Class II entries in the catalogue follow this idiom;
  match them.
- One item per scoreboard row. A second defect gets written down, not fixed
  here.

---

## 7. Standing priors

> **Prefer a missing fact over a moved threshold.** Six score-tuning attempts
> failed where giving the pipeline a fact it lacked succeeded. Two closed
> negative results (RESOLVE-5, RESOLVE-6) and five refused routes in row 26 came
> from the tuning reflex.

> **A negative result is a deliverable.** Closing an item as unbuildable, with
> the measurement that closes it, is worth more than a fix for a cause that was
> never the cause. Rows 26 and 29 are both this.

> **The measurement is almost always cheaper than the work the wrong claim
> authorises.** If it feels too expensive to check, compare it to rebuilding
> what you are about to build.
