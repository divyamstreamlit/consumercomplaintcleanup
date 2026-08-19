# Task RESOLVE-4 — `C028` is a label question, not a code defect

> ## Decided — 2026-08-18: Option A
>
> **Divya Sharma**, repo author and owner of the label set, authorised the
> relabelling of `C028` to blank / `REVIEW`. It is applied, and recorded in
> `EVAL.md` **scoreboard row 20** and under "Known gaps in the labels".
>
> The four preconditions in "What must happen before any edit" were all met:
> the authorisation is named in the scoreboard row; the row's before and after
> are stated exactly (`expected_entity_id` `B2d7acd52f88f` -> blank,
> `expected_outcome` `MEDIUM` -> `REVIEW`, `test_category` unchanged); Tier A is
> reported **both ways on identical code** — 250/251 against the old label,
> 251/251 against the new; and the known-gaps note is written.
>
> **No code changed, and the pipeline's output did not move by a single value**
> in any of the 251 rows. 251/251 is a corrected target, not new capability.
> Option B — asserting `D19a8c9ddc3bd` — was *not* taken and remains open as a
> policy question needing its own task.
>
> Everything below is the evidence the decision was made on, kept as written.

---

**The brief itself proposed no code change and asked for no implementation.** It was the
"a task that appears to require an eval change is a task that stops and asks"
case from `EVAL.md` Rule 2. Nothing in `data/synthetic/eval_dirty_cases_1.csv`
was to be edited on the strength of this document alone; it existed so the
decision would be made by the person who owns the labels, with the evidence in
front of them. That decision is now recorded above.

---

## The row

```
C028,"Anacostia Medical Supplies","Marion Barry Ave SE",B2d7acd52f88f,MEDIUM,multi_tenant_building_wrong_match
```

It has failed continuously since scoreboard row 3 and is recorded at `EVAL.md`
line 578 as "the pre-existing documented edge case". After `RESOLVE-1` through
`RESOLVE-3` it is the **only** remaining Tier A failure: 250/251.

| | |
|---|---|
| Entered name | `Anacostia Medical Supplies` |
| Entered address | `Marion Barry Ave SE` — no house number, no suite |
| Label expects | `B2d7acd52f88f` **Emergency Medical Supplies and Training**, MEDIUM |
| Pipeline produces | `entity_id` blank, **REVIEW** |

---

## What the registry actually holds

`1231 Marion Barry Ave SE` is a shared business address — an incubator building
in Anacostia. **37 registered businesses list it.** Two of them are candidates
for this row:

| Entity | Registered name | Address as filed | Source |
|---|---|---|---|
| `D19a8c9ddc3bd` | **Anacostia Medical Supply** | 1231 Marion Barry Avenue SE, Suite 102 | DSLBD |
| `B2d7acd52f88f` | **Emergency Medical Supplies and Training** | 1231 Marion Barry AVE SE | Basic Business License |

The label names the second one.

The entered address does not distinguish them — it carries no house number at
all, and **121 registry rows sit on Marion Barry Ave**. So the address
contributes nothing, and the row turns entirely on the name.

On the name, `fuzzy_match` ranks:

```
  92.0  D19a8c9ddc3bd  Anacostia Medical Supply
  85.5  Df450a431da19  All N' 1 Medical Supplies & Treasures, LLC
  85.5  Df7c0075e6d4c  BCG Holdings, Inc. t/a Anacostia Organics
```

`B2d7acd52f88f` does not appear in the top three. `Anacostia Medical Supplies`
shares `ANACOSTIA` and `MEDICAL` with `Anacostia Medical Supply`, and only
`MEDICAL` with `Emergency Medical Supplies and Training`.

**The label's expected answer is a worse match than a tenant in the same
building, on both of the two signals the pipeline has.**

---

## Why this reads as a label defect

The eval spec that governs this file, `data/synthetic/EVAL_CSV_SPEC.md`, states
two rules that both point away from the current label:

> 2. `expected_outcome` should reflect what a reasonable reviewer — **not the
>    current code** — would consider correct, so the eval set stays a fixed
>    target as the matching logic improves.

> 3. Rows testing genuine ambiguity (e.g., "the CVS on Connecticut" with no
>    further detail) should leave `expected_entity_id` blank and use
>    `expected_outcome=REVIEW`, since >1 location plausibly matches.

A name that near-matches one tenant, an address that resolves only to a building
holding 37 of them, and a second tenant whose name also contains `MEDICAL
SUPPLIES` — that is rule 3's situation as plainly as the file describes it.

The category name `multi_tenant_building_wrong_match` supports the same reading.
It names a *hazard* the row exercises, and the outcome a reasonable reviewer
reaches when facing that hazard is "I cannot tell which tenant this is" — which
is `REVIEW`, not a confident pick of the tenant whose name matches least well.

**What cannot be established from this repository:** why `B2d7acd52f88f` was
chosen. Both candidate rows were present in `data/reference/dc_businesses.csv`
at the initial commit (`8faf3cc`), so this is not a case of the DSLBD tenant
being added after the label was written. The label file has exactly one commit
in its history, so git holds no earlier version to compare against. The reasoning
is not recoverable — only the mismatch is observable.

---

## The three options

### Option A — relabel to blank / `REVIEW`

Tier A becomes **251/251** with no code change at all, because REVIEW with no
`entity_id` is exactly what the pipeline already produces.

This is the option the spec's own rules point to, and it keeps the row doing
useful work: it pins that a shared-address building with a near-miss tenant name
must *not* be auto-resolved. That is a real property worth guarding, and it is
the safe direction on count data — the same reasoning that justified the Stage 0a
merge veto in scoreboard row 16.

The cost is honesty about what the number means: 251/251 achieved partly by
correcting a label must be recorded as such in the scoreboard row, or it reads
as a code result that it is not.

### Option B — relabel to `D19a8c9ddc3bd` / `MEDIUM`

Asserts that `Anacostia Medical Supply` is the intended business, which is the
reading a human would reach from the entered name.

This does **not** pass today, and would not pass after `RESOLVE-1`–`RESOLVE-3`:
`lacks_distinctive_name_evidence` vetoes the match (`ANACOSTIA` 17 and `MEDICAL`
58 are both generic, and `SUPPLIES` ≠ `SUPPLY` so `RESOLVE-1`'s identity escape
does not apply), and the address cannot rescue it. Making it pass means deciding
that a 92.0 name match plus a street-level-only address is enough to assert a
specific tenant in a 37-tenant building — which is a substantive policy change in
the dangerous direction, not a small fix.

**If Option B is chosen, it should be chosen as a policy decision with its own
task and its own measurement**, not folded into a label edit.

### Option C — leave it

Tier A stays 250/251 and the scoreboard carries the reason. Defensible: the
label set is frozen and one documented, understood failure is not a crisis. The
cost is a permanent 250/251 whose explanation lives in a doc rather than in the
number.

---

## Recommendation

**Option A**, with the relabelling recorded explicitly in the scoreboard row
that carries it — including that the row was moved from a specific-entity
expectation to `REVIEW`, and that the passing result therefore reflects a
corrected target rather than new pipeline capability.

Option B is worth its own investigation later; the question it raises — how
much name evidence justifies picking one tenant out of a shared address — is a
real one, and `EVAL.md`'s known-gaps section already flags shared-address
resolution as thin.

---

## What must happen before any edit

`EVAL.md` Rule 5: *labels are frozen once reviewed*, and Rule 2 forbids a build
session from editing them. Scoreboard row 2 is the precedent for how an
authorised eval edit is recorded — it was explicitly authorised, it stated
plainly that it was editing eval CSVs, and it demonstrated that no row's meaning
changed. An edit here changes a row's meaning, so it needs more, not less:

1. Explicit authorisation from the label owner, named in the scoreboard row.
2. A statement of which rows changed and from what to what.
3. The Tier A number reported both ways — against the old label and the new —
   so the delta attributable to the relabelling is visible rather than absorbed.
4. A note in `EVAL.md`'s "Known gaps in the labels" section, since this is the
   second known instance (after the `registry_derived`-rows-carry-no-typos gap)
   of the label set encoding something other than ground truth.

All four happened on 2026-08-18; see the decision block at the top of this
brief and `EVAL.md` scoreboard row 20.
