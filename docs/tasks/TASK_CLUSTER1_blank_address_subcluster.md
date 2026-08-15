# Task CLUSTER-1 — Stop admitting address-less rows to a located sub-cluster

**Serves:** `ROADMAP.md` item 2. It is the open follow-up that item 2's
path-agreement measurement surfaced on 2026-08-15, and the only known
correctness defect left in the clustered path.
**Depends on:** nothing. `EVAL.md` scoreboard row 13 (PERF-5) is already
landed; this touches none of it.
**Read first:** `EVAL.md` — Rule 1, and the subsection *"Investigation notes —
path agreement (ROADMAP item 2's signal), 2026-08-15"*, which is where this
brief's problem statement comes from. Then `ROADMAP.md` item 2. Then this
brief. `docs/tasks/TASK_B_clustering_pass.md` is the original design document
for Stage 0a/0b and is worth skimming for intent — but note it predates this
defect and does not discuss it.

**This brief carries no status.** Done-ness lives in `EVAL.md`'s scoreboard.

**Scope discipline:** this task changes **one source file**
(`src/clustering.py`), by deleting a branch, and **two test files**. It does
not touch `src/pipeline.py`. If you find yourself editing the spot-check
logic, the disagreement guard, or Stage 0a brand keys, stop and re-read *"What
this brief does not decide"* — every one of those is a deliberate exclusion
with a reason, not an oversight.

**This is a small change with a large amount of evidence behind it.** The diff
is roughly six lines. The reason the brief is long is that the *obvious*
alternative fix is wrong in the dangerous direction, and the labels are what
prove it. Read "Design — settled" and "Rejected alternatives" before writing
any code.

---

## Outcome

A complaint row whose own address cannot be parsed stops being filed into
another row's location sub-cluster.

Path agreement between the row pipeline and the clustered pipeline goes from
**249/251 (99%) to 251/251 (100%)** across the five Tier A sets. On the Tier B
label set, three rows that currently resolve to nothing resolve to their
**correct** `entity_id`, and no row loses one.

This is a **correctness** change, not a performance one. Runtime is unchanged
(82.3 s → 79.0 s measured, which is run-to-run noise on a ~80 s run — do not
report it as a speedup).

---

## The defect

### Where it is

`src/clustering.py:357–364`, inside Stage 0b (Step 6, `src/clustering.py:342`):

```python
        distinct_loc_keys = list(loc_subclusters.keys())

        if blank_members:
            if len(distinct_loc_keys) == 1:
                # Exactly one location -> attach blank rows to that location
                single_loc = distinct_loc_keys[0]
                loc_subclusters[single_loc].extend(blank_members)
            else:
                # 0 or >1 locations -> pool blank rows into UNKNOWN sub-cluster
                loc_subclusters["UNKNOWN"].extend(blank_members)
```

`blank_members` is every member of the brand cluster with
`is_blank_addr == True`. That flag is set at `src/clustering.py:216`:

```python
        is_blank_addr = not raw_addr.strip() or "[ADDRESS PARSE UNCERTAIN]" in std_addr or parsed_addr.get("error") == "empty_input"
```

Note what that covers. It is **not** only literally-empty addresses. It is
"this row has no usable address", and it includes **disjunctive** addresses —
`"Massachusetts Ave NE or H St NE"` standardizes to
`"MASSACHUSETTS AVE NE OR H ST NE [ADDRESS PARSE UNCERTAIN]"`, so
`is_blank_addr` is `True`. That is the same class of address
`disambiguate_by_address` refuses outright via `_DISJUNCTIVE_ADDRESS_RE`
(`src/disambiguate.py`). Verified:

| entered address | `is_blank_addr` | disjunctive | standardized |
|---|---|---|---|
| `1000 H St NW` | False | no | `1000 H ST NW, WASHINGTON, DC` |
| `Massachusetts Ave NE or H St NE` | **True** | yes | `MASSACHUSETTS AVE NE OR H ST NE [ADDRESS PARSE UNCERTAIN]` |
| `5335 Wisconsin Ave NW` | False | no | `5335 WISCONSIN AVE NW, WASHINGTON, DC` |
| `701 Monroe St or 1914 14th St NW` | **True** | yes | `701 MONROE ST OR 1914 14TH ST NW [ADDRESS PARSE UNCERTAIN]` |
| `` (empty) | True | no | ` [ADDRESS PARSE UNCERTAIN]` |

### Why the `len(distinct_loc_keys) == 1` branch is wrong

The branch reads as a reasonable inference: *if this brand has exactly one
known location, a row of that brand with no address is probably at it.* The
problem is that "probably" is doing load-bearing work in a pipeline whose
governing constraint is that **a row without evidence goes to REVIEW**.

A row with no parseable address carries **no location evidence at all**. It is
not weak evidence for the one known location; it is silence. Stage 0b's whole
job is to partition a brand into resolution units *by location*, and a row that
names no location cannot be placed in one. `UNKNOWN` is exactly the bucket
that exists for this, and `EVAL.md` already says so — the health-signal table
defines the unknown-bucket rate as *"rows with no determinable location, routed
to REVIEW. High is honest, not necessarily bad."*

### How silence becomes a wrong answer

The damage is not that the blank row is mis-placed. It is that placing it there
**destroys the resolution of the row that did have an address**, through the
spot-check disagreement guard.

The chain, with file references:

1. Stage 0b puts a blank-address row and an addressed row in one sub-cluster
   (`src/clustering.py:361`).
2. `process_complaints_clustered` groups by `(brand_cluster, sub_cluster)` and
   resolves **`members[0]` only** as the representative. Member order is input
   file order — there is no preference for a member that actually has an
   address.
3. The spot check (`src/pipeline.py:558–597`) resolves `members[1:1+3]`
   independently and compares:
   ```python
   rep_entity = rep_res_map[key].get("entity_id")
   if s_row.get("entity_id") != rep_entity:
       disagreements.add(key)
   ```
   A blank-address member resolves to `None`. `None != <rep's id>` → the
   sub-cluster is marked as disagreeing.
4. `src/pipeline.py:628–632` then blanks **every** member of that sub-cluster:
   ```python
   if has_disagreement:
       row_dict["entity_id"] = None
       row_dict["suggested_entity_id"] = rep_res.get("entity_id")
       row_dict["confidence"] = "REVIEW"
       row_dict["resolution_notes"] = "subcluster_disagreement"
   ```

**The guard is behaving exactly as designed.** `TASK_B_clustering_pass.md`
specifies it: *"Disagreement → flag the sub-cluster, do not apply. Disagreement
is a signal that the cluster is wrong."* That is correct — the cluster *is*
wrong. Do not change the guard. Change what Stage 0b puts in the cluster.

The one-line statement of the bug: **the spot check cannot distinguish "this
member disagrees" from "this member could not answer", and Stage 0b is feeding
it members that structurally cannot answer.**

### The two sub-cases, both real

They fail differently, and a fix that only handles the first is not a fix. Both
were observed in the 2026-08-15 path-agreement run.

**Sub-case 1 — the representative is fine, the blank sibling vetoes it.**
`eval_dirty_cases_2`, brand cluster `BRAND_STARBUCKS NEAR UNION STATION`,
sub-cluster `1000 H ST NW, WASHINGTON, DC`:

| id | entered name | entered address | role |
|---|---|---|---|
| C105 | the Starbucks near GWU | `1000 H St NW` | representative — resolves `Bfd243913708d` HIGH |
| C133 | Starbucks near Union Station | `Massachusetts Ave NE or H St NE` | blank → resolves `None` → **disagreement** |

Result: C105 loses a correct HIGH and becomes REVIEW with no `entity_id`.

**Sub-case 2 — the representative is itself a blank row.**
`eval_dirty_cases_3`, brand cluster `BRAND_TRADER JOE'S`, sub-cluster
`5335 WISCONSIN AVE NW, WASHINGTON, DC`:

| id | entered name | entered address | role |
|---|---|---|---|
| C317 | Trader Joe's | `701 Monroe St or 1914 14th St NW` | blank — **representative** (first in file order); resolves `None` |
| C318 | Trader Joes | *(missing)* | blank — sampled; resolves `None` |
| C319 | Trader Joe's | `5335 Wisconsin Ave NW` | sampled; resolves `B030720a98c8f` → **disagreement** |

Result: C319 loses a correct HIGH. Note the inversion — here the *good* row is
the one that triggers the disagreement, because the representative had nothing
to say. Any fix aimed only at "exclude blank members from the spot check"
leaves this case broken. See "Rejected alternatives".

---

## Measured baseline — 2026-08-15, do not re-derive

Every number below was measured on the current `main` (`b783380`) before any
change. Reproduce only if you suspect drift; do not spend a session
re-deriving them.

**Path agreement** — `.venv/bin/python -u scripts/eval_path_agreement.py`:

| set | rows | entity agree |
|---|---:|---:|
| `eval_dirty_cases_1` | 45 | 45/45 |
| `eval_dirty_cases_2` | 45 | **44/45** |
| `eval_dirty_cases_3` | 21 | **20/21** |
| `adversarial_cases_codex_3` | 90 | 90/90 |
| `adversarial_cases_codex_4` | 50 | 50/50 |
| **total** | **251** | **249/251 (99%)** |

**Tier A** — `scripts/eval_against_labels.py`, five sets:
`44/45, 45/45, 21/21, 84/90, 46/50`. Unchanged since scoreboard row 9.

**Tier B** — `scripts/score_clusters.py` on the clustered run over
`data/eval/cluster_labels_v1.csv`:

| metric | baseline |
|---|---:|
| Wrong-merge | 0.95% |
| Missed-merge | 0.32% |
| Count-exact | 89.11% |
| Max overcount | 9 |
| Location accuracy | 88.42% |
| Unknown-bucket | 6.36% |
| Brand-only attach | 100.00% of 98 address-less rows |

---

## Design — settled 2026-08-15, do not redesign

**Address-less rows always go to `UNKNOWN`.** Delete the
`len(distinct_loc_keys) == 1` special case. There is no new rule, no new
parameter, no new flag — the `else` branch already present is the whole
correct behavior, and it is already what happens for every brand with zero or
two-plus known locations.

The rule stated positively: *a sub-cluster keyed by a standardized address
contains only rows that produced that address themselves.* `UNKNOWN` is the
one sub-cluster that is not address-keyed, and it is where every address-less
row of a brand belongs.

Three properties that make this the right shape:

1. **It removes a branch rather than adding one.** The behavior it leaves is
   the behavior the multi-location case already had, so there is one rule
   instead of two and no new interaction to reason about.
2. **It cannot change brand clusters or counts.** Stage 0a runs entirely
   before Step 6 and is untouched, so wrong-merge, missed-merge, count-exact
   and max overcount are unchanged **by construction**, not by luck. The
   measurements confirm this (see below); if yours do not, you have changed
   something you should not have.
3. **It is conservative in the direction the project has already chosen.**
   Rows move *into* the honest unknown bucket, never into a confident wrong
   answer. `ROADMAP.md` (Closed) sets wrong-merge at 0% as a hard constraint
   and names missed-merge as the thing traded against it.

### Validated result of this exact design

Prototyped and measured end-to-end on 2026-08-15, then reverted. These are the
numbers this task should reproduce:

**Path agreement: 251/251 (100%), all five sets clean.** Both sub-cases fixed.

**Tier A: `44/45, 45/45, 21/21, 84/90, 46/50` — unchanged.** Expected: Tier A
runs `process_complaints` (the row pipeline), which never calls
`cluster_records`. If Tier A moves, you have changed something outside Stage 0b.

**Tier B:**

| metric | before | after |
|---|---:|---:|
| Wrong-merge | 0.95% | **0.95%** |
| Missed-merge | 0.32% | **0.32%** |
| Count-exact | 89.11% | **89.11%** |
| Max overcount | 9 | **9** |
| Location accuracy | 88.42% | **88.61%** |
| Unknown-bucket | 6.36% | **6.54%** |
| Brand-only attach | 100.00% (98 rows) | **100.00% (98 rows)** |
| `registry_derived` location | 89.20% | **89.40%** |
| `synthetic` location | 76.53% | **76.53%** |

**Row-level diff over the 1,605-row Tier B set:**

| | count |
|---|---:|
| `brand_cluster` changed | **0** |
| `sub_cluster` changed | 3 |
| `entity_id` changed | 3 |
| — gained an entity (`none` → id) | **3** |
| — lost an entity (id → `none`) | **0** |
| — changed to a *different* id | **0** |
| of those changes: wrong → **right** | **3** |
| of those changes: right → wrong | **0** |

The three rows, all of which have real addresses and keep their sub-cluster —
they gain their correct id purely because a blank sibling stopped vetoing them:

| row_id | entered name | address | resolves to |
|---|---|---|---|
| `R00158` | Clarity Healthcare Services | `6323 GEORGIA AVE NW` | `B451f28979a32` |
| `R00660` | Page Southerland Page, Inc. | `1615 M ST NW Suite 700` | `Be8b7f9512c71` |
| `R00888` | Story District, Inc. | `3329 GEORGIA AVE NW` | `B8ab3bd6c2a7c` |

**Determinism gate: PASS** (two runs, byte-identical).

### What the deleted branch was actually buying — measured

The obvious worry is that removing the attachment strands address-less rows
that used to inherit a resolution. Measured on the 1,605-row Tier B set, it
strands nobody, because **the branch never delivered a resolution to anyone**:

| | rows |
|---|---:|
| total rows | 1,605 |
| address-less (`is_blank_addr`) | 105 |
| — already pooled into `UNKNOWN` (brand had 0 or 2+ known locations) | 102 |
| — **attached to a located sub-cluster by the deleted branch** | **3** |
| of those 3, how many held an `entity_id` in the before-run | **0** |

The branch fires only when a brand has *exactly one* known location, which on
this data is 3 rows out of 105. Each of those 3 sat in a two-member
sub-cluster, paired 1:1 with the addressed row it destroyed:

| address-less row | its addressed sibling | sibling before → after |
|---|---|---|
| `R00159` Clarity Healthcare Services L.L.C. (`0 AVE NW`) | `R00158` | none → `B451f28979a32` |
| `R00659` Page Southerland Page (`0 NW`) | `R00660` | none → `Be8b7f9512c71` |
| `R00887` Story District (`0 - NE`) | `R00888` | none → `B8ab3bd6c2a7c` |

(Their addresses are corrupted stubs — `0 AVE NW` and friends — which is why
they parse as uncertain.) In the before-run the address-less row held nothing
**and** its sibling held nothing. After the fix the address-less row still
holds nothing — it moves to `UNKNOWN`, having lost a resolution it never had —
and the sibling holds its correct id. On this dataset the branch was 100% harm
and 0% benefit. "Zero rows lost an entity" is not luck; it is arithmetic.

### When the branch *could* deliver something, and why that is not a loss

It is worth knowing the one shape where the attachment survives long enough to
hand over an id, because it explains why this is not a real trade.

An attached address-less row usually resolves to `None` on its own, and
`None != <rep's id>` is a disagreement, which blanks the whole sub-cluster. So
the attachment self-destructs — *unless the row escapes the spot check*. The
spot check samples `members[1:1+spot_check_sample_size]`, i.e. positions 2–4
(`src/pipeline.py:566–567`). A blank row at position 5 or later is never
independently resolved, never registers a disagreement, and silently inherits
the representative's `entity_id`.

So the benefit case is: a sub-cluster with **five or more** members, in a
single-location brand, where the address-less rows happen to fall late in input
file order. And what it delivers there is an inherited location for a row with
no location evidence, which the spot check by construction never checked.

That is precisely what the Tier A labels say must not happen — C133, C317 and
C318 are `franchise_ambiguity` / `disjunctive_address` rows expected at REVIEW
(see "Rejected alternatives"). **The only thing this change can cost is an
unverified inheritance the eval sets classify as wrong.** Removing it is a
correctness improvement, not a trade against one.

The signal to watch is still the unknown-bucket rate (+0.18pp here), which
`EVAL.md` describes as "honest, not necessarily bad". If a future run shows it
climbing sharply, that is worth a note — not a revert.

---

## Rejected alternatives — read this before "improving" the design

The natural instinct is to keep the attachment and fix the *symptom* instead,
by making the spot check smarter. **Every version of that is wrong, and the
labels are what prove it.** Do not implement any of these.

### Rejected: exclude blank-address members from the spot check

*"A member with no address cannot disconfirm an address-based resolution, so it
should not be allowed to register a disagreement."* The reasoning is sound and
the fix is wrong, for two independent reasons:

1. **It does not fix sub-case 2.** There, the representative (C317) is itself
   a blank row and resolves to nothing, while the *addressed* row (C319) is the
   one that disagrees. Excluding blank members from voting leaves C319 vetoing
   a representative that had no answer.
2. **It makes the blank rows inherit an id the labels forbid.** With no
   disagreement recorded, every member takes the representative's `entity_id`.
   Check what the labels say those rows must do:

| id | entered name | `expected_entity_id` | `expected_outcome` | `test_category` |
|---|---|---|---|---|
| C133 | Starbucks near Union Station | *(none)* | **REVIEW** | `franchise_ambiguity` |
| C317 | Trader Joe's | *(none)* | **REVIEW** | `disjunctive_address` |
| C318 | Trader Joes | *(none)* | **REVIEW** | `franchise_ambiguity` |
| C105 | the Starbucks near GWU | `Bfd243913708d` | HIGH | `natural_conversational_reference` |
| C319 | Trader Joe's | `B030720a98c8f` | HIGH | `franchise_disambiguated_by_address` |

All three blank rows are labelled **REVIEW on purpose**. `disjunctive_address`
is a test category that exists specifically to assert the pipeline refuses to
guess. Handing C133 the id of the Starbucks at 1000 H St NW — when C133 says
"near Union Station" and C105 says "near GWU" — is a confident wrong location.
That is a regression in the dangerous direction, dressed as an improvement in
resolution rate.

### Rejected: prefer a member with a usable address as the representative

Fixes sub-case 2's symptom and nothing else. Combined with the exclusion above
it produces exactly the forbidden inheritance in the table. On its own it makes
sub-case 2 behave like sub-case 1 — still broken.

There *is* a real observation buried in it: representative selection is
`members[0]`, i.e. input file order, with no quality preference. That is worth
knowing and it is **out of scope here** — once address-less rows are confined
to `UNKNOWN`, every member of an address-keyed sub-cluster has a usable
address by construction, so the representative is always a row that can
answer. The fix removes the motivation rather than patching it.

### Rejected: make the disagreement guard spare the representative's own row

*"Blank every member except the one that actually resolved."* This treats the
guard's all-or-nothing behavior as the bug. It is not — it is the specified
design (`TASK_B_clustering_pass.md`), and it is the conservative choice when a
cluster is genuinely incoherent. It would also paper over sub-case 2, where the
representative is the row with nothing to say.

### Rejected: teach Stage 0b to parse disjunctive addresses

Out of scope and larger than it looks. `is_blank_addr` correctly classifies
these as unusable, and `disambiguate_by_address` independently refuses them.
Extracting one of two candidate addresses from `"701 Monroe St or 1914 14th St
NW"` is a guess, and the label category `disjunctive_address` says the expected
behavior is REVIEW.

---

## Change 1 — `src/clustering.py`

One deletion and one dead-variable removal, in Step 6.

**Before** (`src/clustering.py:355–364`):

```python
        distinct_loc_keys = list(loc_subclusters.keys())

        if blank_members:
            if len(distinct_loc_keys) == 1:
                # Exactly one location -> attach blank rows to that location
                single_loc = distinct_loc_keys[0]
                loc_subclusters[single_loc].extend(blank_members)
            else:
                # 0 or >1 locations -> pool blank rows into UNKNOWN sub-cluster
                loc_subclusters["UNKNOWN"].extend(blank_members)
```

**After:**

```python
        # A row whose own address will not parse carries no location evidence,
        # so it never joins a sub-cluster keyed by someone else's address --
        # not even when the brand has exactly one known location, which this
        # used to treat as a safe inference. It is not safe: the row then
        # resolves to nothing on its own, the spot check (pipeline.py:558-597)
        # reads "could not answer" as "disagrees", and the disagreement guard
        # blanks entity_id for EVERY member of the sub-cluster -- including the
        # row that did have an address and had resolved correctly. That cost
        # two of the five Tier A sets a correct HIGH each; see EVAL.md,
        # "Investigation notes -- path agreement".
        #
        # is_blank_addr (line ~216) is broader than "empty string": it also
        # covers disjunctive addresses ("701 Monroe St or 1914 14th St NW"),
        # which standardize with an [ADDRESS PARSE UNCERTAIN] marker and which
        # disambiguate_by_address refuses outright for the same reason.
        if blank_members:
            loc_subclusters["UNKNOWN"].extend(blank_members)
```

**`distinct_loc_keys` becomes dead** — it is assigned at line 355 and read
nowhere else once the branch is gone. Delete the assignment. (Verify with
`grep -n distinct_loc_keys src/clustering.py`; the only hit should disappear.)

Nothing else in the file changes. In particular:

- Do **not** change `is_blank_addr` (line 216). Its three-way condition is
  correct and is what makes disjunctive addresses land here.
- Do **not** change how `blank_members` is populated (lines 349–353).
- Do **not** change the `for loc_key, sub_members in loc_subclusters.items()`
  assignment loop (lines 366–369) or the deterministic output sort (line
  371–373). Sub-cluster iteration order feeds downstream ordering and is
  load-bearing.

---

## Change 2 — tests

Two existing tests fail after Change 1. **Both failures are expected and
neither is a bug in your change** — but how you resolve them matters, so do not
simply delete either one.

Confirmed failing set (`.venv/bin/python -m pytest -q`): `2 failed, 394 passed`.

### 2a. `tests/test_clustering.py::test_location_subclustering_blank_addresses`

This test pins the exact behavior being removed:

```python
    results = cluster_records(records)
    sub_clusters = [r["sub_cluster"] for r in results]
    # Single location -> blank address attaches to that location
    assert len(set(sub_clusters)) == 1
    assert sub_clusters[2] != "UNKNOWN"
```

**Invert it.** Same three records (two `Safeway` rows at
`1700 Columbia Rd NW`, one with `""`), now asserting the blank row routes to
`UNKNOWN` while the two addressed rows keep their shared address key. Rename it
to say what it now guards — e.g.
`test_location_subclustering_blank_address_never_joins_a_located_subcluster` —
and give it a docstring explaining *why*, referencing the disagreement-guard
interaction. A future reader must not be able to mistake this for an arbitrary
bucketing preference and "optimize" it back.

Its sibling
`test_location_subclustering_multiple_locations_blank_goes_to_unknown`
(`tests/test_clustering.py:120`) already asserts the multi-location case and
**passes unchanged**. After your edit the two tests assert the same rule under
different conditions, which is the point — keep both.

### 2b. `tests/test_pipeline.py::test_clustered_members_get_their_own_address_suggestions_not_the_representatives`

This one is subtler. It does not test the attachment rule — it *uses* the
attachment rule to construct a shared sub-cluster, then asserts something else
entirely (that a member computes its own `sugg_*` columns rather than
inheriting the representative's — the guard against the "Bug 1" clone
corruption). Its setup comment says so:

> *"the blank-address member folds into the sole real-location sub-cluster
> clustering.py produces"*

After Change 1 that premise is unreachable: a blank-address row can never share
a sub-cluster with an addressed row. The assertion that breaks is
`assert (result["sub_cluster"] == result["sub_cluster"].iloc[0]).all()`.

**What I verified, so you do not repeat the search.** I tried to preserve the
original scenario by finding two rows that share a sub-cluster *and* produce
different suggestions. Two candidate reframings — same address with names
`("Tatte Vaker", "Tatte Vaker Cafe")` and `("Tatte Vaker", "Tatte Bakry")` —
both produce **identical** `sugg_1_entity_id` / `sugg_1_name` for the two rows
(`B84ed11084607`, "Tatte Bakery & Café"), so neither discriminates and neither
is a real test. Do not spend time re-trying this shape.

**Recommended resolution:** reframe the test to assert the new correct
behavior, which is still a meaningful property and is what the original was
reaching for. Measured post-fix output for the test's own fixture rows:

| complaint_id | entered_address | brand_cluster | sub_cluster | sugg_1_entity_id |
|---|---|---|---|---|
| REP | `""` | `BRAND_TATTE VAKER` | `UNKNOWN` | *(none)* |
| MEMBER | `Wisconsin Ave SE` | `BRAND_TATTE VAKER` | `WISCONSIN AVE SE, WASHINGTON, DC` | `B84ed11084607` |

So: the address-less row is isolated in `UNKNOWN` and gets **no**
address-derived suggestions, while the addressed row keeps its own. Rename
accordingly and state in the docstring that the clone-corruption property is
still covered elsewhere.

**Do not delete the coverage.** The clone-corruption property remains guarded
by the very next test,
`test_member_review_via_subcluster_disagreement_gets_its_own_suggestions`
(`tests/test_pipeline.py:1382`), which builds a shared sub-cluster by
monkeypatching `process_complaints` and therefore does not depend on
address-blanking at all. It passes unchanged. Reference it from your new
docstring so the relationship is explicit.

### 2c. New test — the regression this task actually fixes

Neither existing test would catch a reintroduction of the defect's *impact*.
Add one that does, in `tests/test_clustering.py` or `tests/test_pipeline.py`:
a brand with one addressed row and one address-less row must leave the
addressed row's resolution intact. Model it on sub-case 1 above. Assert the
addressed row keeps a non-null `entity_id` and does **not** carry
`resolution_notes == "subcluster_disagreement"`.

Consider a second covering sub-case 2 (the address-less row appearing *first*
in file order, so it would have been the representative) — that ordering is the
part a naive fix misses, and it is cheap to pin.

---

## Verification

Run these in order. Steps 0–2 are Rule 1; Step 3 is what this task is for.

### Step 0 — baseline, before touching anything

```
.venv/bin/python -m pytest -q                                  # expect 396 passed
.venv/bin/python -u scripts/eval_path_agreement.py             # expect 249/251
```

If either differs from this brief, stop and say so — something drifted and the
rest of these numbers are suspect.

### Step 1 — Tier A, all five sets

```
for f in eval_dirty_cases_1 eval_dirty_cases_2 eval_dirty_cases_3 \
         adversarial_cases_codex_3_address_alternates \
         adversarial_cases_codex_4_address_alternates_50; do
  PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py \
      --labels data/synthetic/$f.csv | head -1
done
```

Expect `44/45, 45/45, 21/21, 84/90, 46/50` — **identical to baseline**. Tier A
does not run `cluster_records`, so any movement here means you changed
something outside Stage 0b.

### Step 2 — Tier B and the determinism gate

Emit a clusters CSV (`row_id`, `brand_cluster`, `sub_cluster`, `entity_id`
keyed by `data/eval/cluster_labels_v1.csv`'s `row_id`) from a
`process_complaints_clustered` run, twice, then:

```
.venv/bin/python scripts/score_clusters.py --clusters run1.csv
.venv/bin/python scripts/score_clusters.py --clusters run1.csv --determinism-check run2.csv
```

Expect the "after" column of the Tier B table above, and `Determinism gate:
PASS`. **The brand-tier four must be bit-identical to baseline.** If
wrong-merge, missed-merge, count-exact or max overcount moved at all, you have
changed Stage 0a — revert and re-read Change 1.

### Step 3 — path agreement, the headline

```
.venv/bin/python -u scripts/eval_path_agreement.py --show-rows
```

Expect **251/251 (100%)** on entity agreement and confidence agreement, and
`none -- the two paths agree on entity_id for every row`.

### Step 4 — the row-level diff

Diff your Tier B clusters CSV against the baseline one. Expect exactly the
table above: 0 brand changes, 3 sub-cluster changes, 3 entity changes, all
`none` → correct id, none lost, none redirected. Name the three `row_id`s in
your writeup and confirm they match `R00158`, `R00660`, `R00888`.

### Step 5 — tests

```
.venv/bin/python -m pytest -q
```

Expect all passing, with a count above 396 (394 pre-existing + the two you
rewrote + whatever you add in 2c).

---

## Numbers this task sets

Fill the `EVAL.md` scoreboard row with measured values, not these:

| | expected |
|---|---|
| Tier A pass | `44/45, 45/45, 21/21, 84/90, 46/50` (unchanged) |
| Tier A rows changed | none |
| Wrong-merge | 0.95% (unchanged) |
| Missed-merge | 0.32% (unchanged) |
| Count-exact | 89.11% (unchanged) |
| Max overcount | 9 (unchanged) |
| Location accuracy | 88.42% → 88.61% |
| Unknown-bucket | 6.36% → 6.54% |
| Path agreement | 249/251 → **251/251** |
| Determinism | PASS |
| Runtime | unchanged (~80 s; do not report a speedup) |

**This row's headline is path agreement, not a Tier A or Tier B number.** Tier
A is flat by construction and the Tier B brand tier is flat by construction —
say so explicitly in the notes column, so a later reader does not read "flat"
as "did nothing".

Also update:

- `ROADMAP.md` item 2 — the measured-signal block currently ends with the
  disagreement diagnosis and calls the sub-cluster admission rule "the open
  follow-up". Update it to record the fix and the new 251/251, and drop
  "follow-up" language.
- `EVAL.md`'s *"Investigation notes — path agreement"* subsection — change its
  status line to point at your scoreboard row, the same way the
  `disambiguate_by_address` profile note points at row 13.

---

## Done when

1. `src/clustering.py`'s `len(distinct_loc_keys) == 1` branch is gone and
   `distinct_loc_keys` no longer exists.
2. `src/pipeline.py` is **unmodified**.
3. Tier A is `44/45, 45/45, 21/21, 84/90, 46/50`.
4. Tier B's four brand-tier metrics are unchanged; location accuracy is up.
5. Path agreement is 251/251 with an empty disagreement list.
6. Determinism gate passes.
7. The two failing tests are **rewritten, not deleted**, and at least one new
   test pins the fixed behavior.
8. A scoreboard row exists in `EVAL.md`; `ROADMAP.md` item 2 and the path-
   agreement investigation note are updated.

---

## Constraints

- Do not edit existing eval CSVs, `scripts/eval_against_labels.py`,
  `scripts/score_clusters.py`, `scripts/eval_path_agreement.py`, or scoreboard
  rows above yours.
- Do not change `src/pipeline.py`. The spot check and the disagreement guard
  are correct; they are being fed bad clusters.
- Do not change `is_blank_addr`'s definition, Stage 0a, or any `src/config.py`
  value.
- Do not add a parameter, flag, or threshold to `cluster_records`. This fix
  deletes a branch; if your diff adds configurability, it is the wrong diff.
- Preserve determinism. `EVAL.md` requires per-row diffs between scoreboard
  rows; no dict-iteration-order dependence, no set ordering, no randomness.
- Report what you measure. If any number disagrees with this brief, say so with
  the output rather than adjusting the claim — the numbers here were measured
  on `b783380` and are reproducible.

---

## What this brief does not decide

- **Representative selection** (`members[0]`, i.e. input file order, with no
  quality preference). After this fix every member of an address-keyed
  sub-cluster has a usable address, so the motivation largely evaporates — but
  the `UNKNOWN` bucket still picks its representative by file order. Not a
  known defect; not investigated.
- **Stage 0a brand keys absorbing descriptors.** The same two cases show
  `BRAND_STARBUCKS NEAR UNION STATION` containing both "Starbucks near Union
  Station" *and* "the Starbucks near GWU" — two different locations under one
  brand key named after one of them. That is a Stage 0a naming/merging
  question, it does not affect counts (the brand merge itself is intended per
  `TASK_B` §5), and it is explicitly out of scope. Do not fix it here.
- **The `UNKNOWN` bucket's internal structure.** All address-less rows of a
  brand share one `UNKNOWN` sub-cluster and are resolved as one unit. That is
  existing behavior, unchanged by this task.
- **Whether a higher unknown-bucket rate is acceptable long-term.** This task
  moves it +0.18pp and `EVAL.md` calls the signal "honest". A policy on the
  ceiling is a separate conversation.
- **`suggest_for_row`'s performance defect** (`src/suggestions.py:185`,
  ~21.8 s). Unrelated track, deliberately fenced.

---

## Notes from how the last two briefs were deployed

Both PERF-1 and PERF-5 held scope perfectly — every commit touched only the
named files. Keep that. Three things worth carrying into this one:

1. **PERF-1's projections for functions it had not measured were ~2× wrong**,
   because it assumed a shared defect *shape* implied a shared cost
   *proportion*. Everything in this brief's "Validated result" section was
   measured end-to-end on the actual design, not extrapolated — the design was
   prototyped, run, scored on Tier A, Tier B, path agreement and the
   determinism gate, then reverted. So a materially different result means you
   deviated from the design, and is worth stopping over.
2. **PERF-1 declared a step unnecessary on unmeasured grounds.** If you
   conclude any verification step here is redundant, measure it and say so with
   the output; do not reason your way past it.
3. **PERF-5's brief promised ~80 s rather than the prototype's 77 s**, because
   the prototype had inlined a function the real change could not. The
   equivalent trap here is the *test* rewrites: it is tempting to delete
   `test_clustered_members_get_their_own_address_suggestions_not_the_representatives`
   because its premise is genuinely gone. Deleting it silently removes clone-
   corruption coverage. Rewrite it, and say in the docstring where the
   remaining coverage lives.

One process note, since it caused a real inconsistency once: PERF-1's
byte-identical check ran on `sample_complaints.csv` while its timing came from
`cluster_labels_v1.csv` — two different files, so the two claims covered
different data. Here, Tier B, path agreement and the row diff must each name
the file they ran on.
