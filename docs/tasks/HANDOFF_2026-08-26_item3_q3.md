# Handoff — docket item 3 / Q3 (S134, S136, S138)

**Written:** 2026-08-26, at the close of the session that shipped scoreboard row 27 (item 4b).
**Named by:** `EVAL.md` scoreboard row 27, "Remaining docket".
**Predecessor spec:** `docs/tasks/HANDOFF_2026-08-24.md` §Item 3.
**Status of that spec: partly refuted by measurement. Read §1 before reading it.**

Every number below was measured in the row-27 session against the working tree at
`resolve-1-exact-name-identity` + the uncommitted row-27 change (`git diff --numstat` on
`src/pipeline.py` = `54  6`). Nothing here is inherited from a previous handoff unchecked.

---

## 1. The docket's mechanism is wrong

`HANDOFF_2026-08-24.md` §Item 3 says the three rows sit at REVIEW because Stage 5's
reverse-address fallback ends with:

```python
if confidence == "NO_MATCH":
    confidence = "REVIEW"
```

and that the owner's ruling condemns that promotion. **That line fires on 0 of 486 corpus
rows.** Ablated to `pass`, not one row moves. Verified against the obvious ways to fool
yourself: `inspect.getsource` confirmed the ablation was live in the imported module, and
all four probe rows — S134, S136, S138, plus the canonical case the docket says the
promotion exists to protect (`Lincoln's Waffle Shop` @ `504 10th St NW`, Tier A C311) —
stayed REVIEW with it disabled. Restored cleanly both ways.

Two corrections follow. **Zero fires across 486 rows is not the same as dead code** — a row
reaching the fallback at NO_MATCH with `entity_id is None` and a real address carrying
co-located registrations *will* fire it; no corpus happens to contain that shape. Do not
delete the promotion on the strength of this. And the docket's justification for it is
refuted independently: C311 arrives at the fallback already at REVIEW, so what surfaces
`Lincoln's Waffle Shop` is the **lead**, not the promotion.

**What actually holds the three rows is the Stage-5 junk floor's `not address_lead`
conjunct.** They arrive at the fallback already REVIEW on the name-score band; the fallback
sets `address_lead`; that conjunct then blocks the floor from demoting them.

---

## 2. The adjudication — RESOLVED 2026-08-26 by the owner

The sequencing doc ranked item 3 first partly because it is "settled by an owner ruling,
needs only measurement." **That was not accurate as written** — the ruling on file did not
reach the case. It has since been resolved directly by the owner; see "The ruling" below.
The reasoning is recorded here because row 28 must reproduce it, not just the outcome.

The ruling is: *"A different business at the entered address is not evidence that it is the
intended subject."* That governs **any** unrelated co-located business. The honest test of
the ruling as written is dropping `not address_lead` outright — and **Tier A refuses it**:
30 of 486 rows move, including ~13 labelled Tier A rows (C007, C034, C110, C117, C120,
C145, C306, C311, C312, C314, C675, C683, C690). Tier A would fall from 201 to roughly 188.
The literal reading is closed by evidence.

The candidate in §3 instead gates on `names_residential_rental` — **row 27's vocabulary,
not the ruling's criterion**. It works and its scope rationale is genuine (see row 27 on the
registry's scope shadow), but adopting it means answering first:

> Does the ruling govern all co-located leads — which Tier A has now closed — or only
> registry-excluded categories, in which case item 3 is a row-27 follow-on rather than an
> independent docket item?

### The ruling

Put to the owner (Divyam Sharma, repo author and owner of the label set) in session on
2026-08-26, with the 13 Tier A rows above as evidence. **The owner chose (b):**

> **(a)** A co-located business is weak evidence generally — narrow it.
>   *Rejected: the label set refuses this at 13 rows.*
>
> **(b)** **A co-located business is a legitimate lead, except when the complaint's subject
> belongs to a category the registry deliberately excludes, where it cannot possibly be the
> subject.** ← **adopted**

**Row 28 must state (b) as the governing principle, and must not cite the 2026-08-24 ruling
as authorising the change** — that ruling is broader than (b), and the part of it Tier A
rejects is the part that would otherwise collapse item 3 into item 4b.

### What (b) changes about the justification

(b) is a *different and stronger* reason than the one row 27 shipped, and row 28 should say
so plainly rather than inheriting row 27's wording.

- **Row 27's reason was vocabulary:** LANDLORD / TENANT / RESIDENTIAL are rare *inside this
  registry*, so they read as distinctive when they are not.
- **(b)'s reason is eligibility:** `scripts/build_reference_from_bbl.py` deliberately drops
  every `Housing: Residential` and `Housing: Transient` row. A complaint whose subject is a
  residential landlord therefore has **no** correct registry answer, so any co-located hit is
  guaranteed wrong — not merely unproven, but impossible.

The same three rows move under either reason. (b) is the true one and generalizes to any
future registry-scope exclusion, so prefer it in comments and in the row.

**Implementation note.** `names_residential_rental` remains the correct *implementation* of
(b) today, because residential housing is currently the only deliberate scope exclusion. If a
second exclusion is ever added to the BBL builder, (b) obliges a matching predicate — that
coupling is worth a comment at the call site so the next scope change doesn't silently
diverge from the ruling.

---

## 3. The candidate, pre-measured

In the junk floor in `src/pipeline.py`, replace the bare conjunct

```python
and not address_lead
```

with

```python
and (
    not address_lead
    or names_residential_rental(row.entered_business_name)
)
```

Measured effect — **exactly 3 of 486 rows**, all REVIEW → NO_MATCH:

| row | name | trigger word |
|---|---|---|
| S134 | Unlicensed Private Landlord Rental | LANDLORD |
| S136 | Columbia Heights Tenant Property | TENANT |
| S138 | Anacostia Residential Housing LLC | RESIDENTIAL |

Tier A **stays 201/201** (45/45, 45/45, 21/21, 90/90). `address_registered_businesses` stays
populated on all three — the lead survives, which is item 3's stated acceptance criterion:
withhold the *promotion*, keep the *lead*.

Note the ordering constraint: keep this conjunct where the bare one sits. Row 27 restored
short-circuiting here deliberately after an earlier hoist ran `references_known_brand` — which
builds a possessive-canonical index over `name_index` — on 100% of rows.

---

## 4. Two traps, both already sprung once

**(a) The reviewer bucket leaks — this is S133's bug, pre-built.** Under the candidate:

```
S134: conf=NO_MATCH  bucket=choose  lead=YES
S136: conf=NO_MATCH  bucket=lead    lead=YES
S138: conf=NO_MATCH  bucket=lead    lead=YES
```

S134 lands in `choose` while being NO_MATCH. That is the same class of defect row 27 had to
report against itself for S133. Decide deliberately whether a NO_MATCH row carrying a
populated lead belongs in `lead` or `discard`, fix `classify_row` if it doesn't, and state
the outcome in row 28 either way. Do not let row 28 discover this after the fact.

**(b) Row 28 cannot claim "purely additive."** Rows 24–27 each claim *"no existing test
deleted, rewritten, or assertion-inverted."* Item 3 inverts
`test_residential_rental_scope_does_not_reach_a_row_with_a_colocated_lead`
(`tests/test_pipeline.py:1942`), which asserts S134/S138 stay REVIEW. This is expected, not
an accident: that test's own comment says *"withholding it is item 3's decision to make, not
this one's."* Row 27 deferred the decision; item 3 takes it. Say so plainly in row 28 rather
than fudging the additivity claim.

One consequence to repair: that test was also row 27's third guard ablation — the evidence
that the `not address_lead` conjunct is load-bearing rather than decorative. Inverting it
removes that evidence, so **replace the assertion, don't just delete it**: pin a row that
still needs the conjunct (any non-residential co-located REVIEW — the Tier A thirteen in §2
are candidates).

---

## 5. Tier B: argued, not run

`src/clustering.py` contains no reference to `confidence`, `address_lead`, `colocated`, or
`find_colocated_businesses`. The clustered path's disagreement detection compares
`entity_id` only, which the promotion never sets. So Tier B cannot move — this is a static
argument, and it retires the "Tier B may lean on it, measure before touching" warning that
two prior handoffs carried forward.

**Be honest about the gap:** Tier B was *not* run for this. And the producer of the
`--clusters` file that `scripts/score_clusters.py --clusters <path>` consumes is
unidentified — `scripts/baseline_clusters.py` emits baselines (`--which oracle|none|all|stem`),
not the pipeline's own clusters. If row 28 needs a Tier B number, budget for finding the
producer first; expect the ~128s run. The row-27 session exercised the clustered path
through a scratchpad driver, not through a checked-in producer.

---

## 6. Acceptance criteria

1. S134, S136, S138 → NO_MATCH, with `address_registered_businesses` still populated.
2. Tier A 201/201 across all four suites.
3. No other row of the 486 moves.
4. The §4(a) bucket question answered and, if it is a defect, fixed.
5. Row 28 states principle (b) from §2 as the governing rationale, in the eligibility
   framing rather than row 27's vocabulary framing.

Commands:

```bash
PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_1.csv
```

The four Tier A suites are `eval_dirty_cases_1`, `eval_dirty_cases_2`, `eval_dirty_cases_3`,
`adversarial_cases_codex_3_address_alternates` — the authoritative list is `SUITES` in
`.githooks/pre-push`. Use `.venv/bin/python`; plain `python3` has no pandas.

---

## 7. Governance

Rule 1: this is a build session, so it runs the full eval and records **scoreboard row 28**.
Rule 4: name the rows that moved, not a headline count.
Rule 2: `EVAL.md` is protected. **Row 27's authorisation was scoped to that append alone and
does not carry forward.** Row 28 needs `OAG_EVAL_EDIT_AUTHORISED=1` *and* a fresh owner
authorisation recorded inside the row itself.

The pytest baseline string is `488 passed`, in `.githooks/pre-push`, `AGENTS.md`, and
`docs/CODEMAP.md`. Item 3 changes the test count; update all three.

---

## 8. Repo state at handoff

Branch `resolve-1-exact-name-identity`. **Item 4b is committed as `83aa0dd`** (13 files,
+846/-15), which carries the row-27 change, `EVAL.md` row 27, the `488 passed` baseline
update, `docs/tasks/SEQUENCING_2026-08-26_after_4b.md`, and this file. Tracked tree is clean;
`pytest` is green at 488.

**There is no git remote and nothing has been pushed** — this is a local-only repository by
choice. Do not add a remote.

Still untracked, and deliberately so: a set of Gemini-authored research documents
(`docs/tasks/RESEARCH_*.md`, `docs/ENGINEERING_RESEARCH_AND_FUTURE_ROADMAP.md`,
`docs/UI_SPECIFICATION_AND_MIGRATION_GUIDE.md`, `scripts/diagnose_*.py`, and others). They
predate this work, they cite `src/` line numbers that are stale by several commits, and they
are unverified. Treat them as leads to re-measure, not findings to build on.

`SEQUENCING_2026-08-26_after_4b.md` §2's item-3 paragraph has been corrected to match §1
above; its original claim that the three rows "stay at REVIEW **only** because this
promotion fires" was measured false. `HANDOFF_2026-08-24.md` §Item 3 is left uncorrected on
purpose — it is the historical docket record, and its line references (`src/pipeline.py:351`,
`:363`, `:388`) were already stale before this session. Read it through §1 of this file.

Remaining docket after item 3: item 4c/S149 (1 row), item 2/P1 dense-building (6 rows:
S1013 S1014 S1015 S1017 S1025 S1026), and the `alt_*` leak — see the sequencing doc.
