# TASK TENANT-1 — do tenant complaints parse, and where do they land?

**Date:** 2026-09-07
**Status:** measurement complete. **No `src/` change** — `git status --short src/`
is empty; if a fix had looked warranted, this task was scoped to stop and say so
rather than make one, and that is exactly what happened (see §5).
**Depends on nothing landing first.** Read-only against the existing storefront
registry and the existing, separate residential lane (`TASK_RR1`,
`docs/archive/tasks/TASK_RESIDENTIAL1_property_first_research_card.md`).

---

## 0. The two questions, answered separately

This project's storefront row pipeline (`src/pipeline.py::process_complaints`)
is backed by `data/reference/dc_businesses.csv`, which deliberately excludes
`Housing: Residential`/`Housing: Transient` licenses (ROADMAP item 3, dropped
2026-08-15 — rebuilding the registry with rental housing folded in is not on
the table and this task does not revive it). A tenant complaint therefore has
**no correct storefront answer**, ever. Separately, a reviewer-only,
property-first residential lane (`src/residential.py` +
`src/residential_sources.py`) exists specifically to surface party candidates
at a real property, without auto-resolving.

**Q1** asks: fed through the storefront pipeline anyway, how often does a
tenant complaint stay safely unresolved, and how often does it wrongly assert
a real business as the landlord?

**Q2** asks: fed through the residential lane instead, how often does property
lookup find the right property with a useful candidate list, versus an
unhelpfully-ordered list, a wrong property, or nothing at all — and for the
nothing-at-all rows, why?

These are not the same question and this note never blends their numbers.

## 1. Population

`data/synthetic/tenant_cases_v1.csv`, built for this task, 24 rows
(`T001`-`T024`). Construction rationale, real-property anchors, and the
redaction rule are in `data/synthetic/tenant_cases_v1_NOTES.md` — read that
alongside this note, it is not restated here.

- **21 tenant-shaped rows** (`anchor_source != "n/a"`): every address is a
  real property, verified present in the built residential index before the
  row was added (see NOTES.md's per-row table). Covers: clean corporate BBL-
  only, clean corporate RentRegistry-only, clean corporate both-sources,
  clean individual-owner BBL-only (redacted), unit-present vs. unit-absent
  same building, unit-number noise, address-range key-format mismatch (with a
  verbatim control), two flavors of genuine absence, building-name-only/no
  address, a real cross-quadrant wrong-property pair, a dense multi-unit
  property, and the `HOUSING`/`RENTAL`/`RENTAL HOUSING` routing boundary.
- **3 storefront controls** (`anchor_source == "n/a"`, `T019`-`T021`): real,
  currently-registered storefronts, to prove the storefront path is untouched
  by anything below. **Excluded from every Q1/Q2 rate below** — they are not
  tenant-shaped input, they are a control on the surrounding measurement.

**New file, not Tier A.** `.githooks/pre-push` and `.github/workflows/eval.yml`
enumerate the four counted suites by explicit filename, not glob. Adding this
CSV does not enroll it in anything scored at push/CI time.

Every number below was produced by `scripts/diagnose_tenant_cases.py`, run
today (2026-09-07) against the current `data/reference/dc_businesses.csv`
(18,048 rows) and the current residential sources
(`dc_residential_relationships.csv.gz` + `dc_rentregistry_relationships.csv.gz`).
Reproduce with:

```
PYTHONPATH=. .venv/bin/python -u scripts/diagnose_tenant_cases.py
```

## 2. Q1 — storefront row pipeline on tenant input

**MEASURED**, `n=21` tenant-shaped rows:

| outcome | rows | % |
|---|---:|---:|
| `NO_MATCH` (safe) | 20 | 95.2% |
| `REVIEW` (safe) | 0 | 0.0% |
| `MEDIUM` **with** an `entity_id` (unsafe) | 1 | 4.8% |
| `HIGH` (unsafe) | 0 | 0.0% |

The 3 storefront controls (`T019`-`T021`) all resolved `HIGH` to the entity
their `expected_entity_id` names — **MEASURED**, confirming the storefront
path is unaffected by anything else in this task.

### 2.1 The one unsafe row — MEASURED by tracing, not guessed

**T015**: `entered_business_name = "my landlord"`,
`entered_address = "4555 MacArthur Blvd NW"`.

**Wrongly asserted:** `B4667fdc3711a`, registered name
`"4865 MACARTHUR LANDLORD LLC."`, address `"4865 MACARTHUR BLVD NW"` —
confidence `MEDIUM`.

The full mechanism, traced stage by stage against the live code
(`src/clean_names.py`, `src/disambiguate.py`, `src/pipeline.py`):

1. **Stage 1** (`fuzzy_match` + `classify_match`, name-only, no address):
   `"my landlord"` scores 85.5 against three unrelated businesses sharing the
   generic word "MY" (`"My Sister's Medical Cure-ior LLC"`,
   `"Trick-out My Crib"`, `"MY SECOND CAMPUS LLC"`). `classify_match` correctly
   calls this `REVIEW`, `entity_id=None` — the generic-name guard is doing its
   job here.
2. Because confidence is `REVIEW`, `disambiguate_by_address(name, address, ...)`
   runs. Its Step 1 computes `_significant_tokens("my landlord")` → `{"LANDLORD"}`
   (the token "MY" is filtered as generic; `doc_freq["MY"] = 27`).
   **`doc_freq["LANDLORD"] = 1`** — exactly one of the 18,048 registry rows
   contains that word: `B4667fdc3711a`, `"4865 MACARTHUR LANDLORD LLC."`
   (confirmed by direct grep of the registry — a real, unrelated business
   whose literal registered name happens to contain the word "landlord").
   `is_generic_token` calls a doc_freq-1 token "distinctive," so Step 1
   nominates this one business as a brand candidate.
3. Step 2 scores address overlap on the **street line only** (house number
   stripped): entered `"MACARTHUR BLVD NW"` vs. registry `"MACARTHUR BLVD NW"`
   — `token_set_ratio = 100`, clearing `ADDRESS_MATCH_THRESHOLD` with the
   single candidate. The house-number check then compares 4555 (entered) to
   4865 (registry): they don't match, so `disambiguate_by_address` returns
   `confidence="MEDIUM"` (not `HIGH`) with `entity_id=B4667fdc3711a` — this is
   the literal line in `src/disambiguate.py`:
   `confidence = "HIGH" if matched_number else "MEDIUM"`.
4. Back in `process_complaints`'s main loop, `entity_id` is no longer `None`.
   **The guardrail that failed to stop this: `names_residential_rental()`,
   checked at `src/pipeline.py:499-582`, is gated on
   `entity_id is None and confidence == "REVIEW"`.** That precondition is
   false for this row — `disambiguate_by_address` already assigned an entity
   two steps earlier — so the guard is **structurally unreachable** for this
   row, not merely absent-minded. `names_residential_rental("my landlord")`
   itself measures `True`; it simply never gets called on this code path.
   Confirmed directly: `grep -n "names_residential_rental" src/*.py` shows it
   is called only inside `src/pipeline.py`'s two `REVIEW`-only branches and
   inside `src/residential.py`'s router — **never inside
   `src/disambiguate.py`**, so the address-assisted resolution path has zero
   visibility into residential-rental vocabulary at all.

The root cause is not a missing name check — it's that `disambiguate_by_address`'s
Step 1 "distinctiveness" test conflates two different senses of "common":
rare *in the 18,048-row registry* (which the code measures, via `doc_freq`)
and generic *in tenant vocabulary* (which nothing on this path measures). A
word can be both at once — "landlord" is used by every tenant complaint and
still appears in exactly one registered business's literal name — and the
code has no way to tell those apart.

### 2.2 Why every other "landlord"-containing row stays safe

20 of the 21 tenant rows also contain "landlord," and **every one of them
reaches the identical Step-1 candidate** (`B4667fdc3711a` is the only registry
row containing that token, so it's the same nomination regardless of which
tenant row triggers it — MEASURED directly: `_significant_tokens` on 20 of the
21 case names returns a set containing `"LANDLORD"` with `doc_freq==1`). What
separates T015 from the other 20 is **Step 2 alone**: spot-checked directly by
calling `disambiguate_by_address` on T001, T009, and T014 with their real
entered addresses (different streets — `55th St NE`, `Elvans Rd SE`,
`C St NE`) — all three return `None`, because the address-overlap score
against `"MACARTHUR BLVD NW"` falls below `ADDRESS_MATCH_THRESHOLD`. With
`disambiguate_by_address` returning `None`, those rows fall back to Stage 1's
`REVIEW`/`entity_id=None` state, **which is exactly the state the
`names_residential_rental` guard requires** — and it fires, correctly
downgrading all 20 to `NO_MATCH`. The guard is real and load-bearing for
20/21 rows; it only fails on the one row where a second, independent
coincidence (same street as the sole colliding registry row) stacks on top of
the first.

### 2.3 Comparison to the 15.7% prior

Cited, not re-run: `TASK_RESOLVE6_ordinal_collision_REMEASUREMENT_2026-09-04.md`,
measurement 4 — 300 registry rows with their own true entity removed
(reproducing "no correct registry answer exists," the residential shape),
address fed back **verbatim**: 47/300 (15.7%) asserted a wrong entity.

| | this measurement | RESOLVE-6 prior |
|---|---:|---:|
| unsafe rate | 1/21 = **4.8%** | 47/300 = **15.7%** |

**The point estimates differ, and this measurement cannot on its own establish
that the underlying rates do.** At `n=21` a single unsafe row carries a Wilson
95% confidence interval of **[0.8%, 22.7%]**, and the prior's 15.7% sits inside
it (MEASURED 2026-09-07). So the arithmetic gap is not evidence by itself: 21
rows cannot separate 4.8% from 15.7%.

What does the work here is the mechanism, not the gap. The account below is a
claim about *population construction* — a structural difference visible without
reference to either rate — and it would predict a lower unsafe rate on this
population even if the two numbers had come out equal. Read it that way, and
treat the 4.8% as a point estimate with a wide interval rather than as a
measured contradiction of the prior. Per this task's instructions the difference
is investigated rather than averaged; the investigation's product is the
mechanism, and the honest summary is that **the two rates are consistent with
each other and the populations are not.**

**Why, MEASURED rather than assumed:** the two populations differ in exactly
the dimension that drives this kind of collision. RESOLVE-6's 300 rows are
each a real registered business's own exact name and exact address, with only
its own registry row deleted — every single row is, by construction, a name
and address pair the registry is guaranteed to have originally matched
perfectly, drawn from a registry of 18,048 look-alike DC businesses that
reuses street names and generic name tokens internally (that reuse is
RESOLVE-6's whole subject). This tenant population's names are not real
registered business names at all (except by coincidence) and its addresses
are drawn from the residential index, a nearly disjoint address space from
the storefront registry by construction (ROADMAP item 3). The rare-token
measurement in §2.2 makes this concrete: 20 of 21 rows *do* share RESOLVE-6's
first precondition (a rare/"distinctive" token collision with some registry
row), at the same rate a randomly generated word could be expected to
coincidentally collide with 1 of 18,048 names — but only 1 of those 20 *also*
satisfies the second, independent precondition disambiguate_by_address
requires (a same-street address match to that specific colliding row). RESOLVE-6's
population is constructed to guarantee both preconditions simultaneously on
every row; this one only stacks them by chance, once. The two numbers are not
competing measurements of the same phenomenon — they are measurements of
different phenomena (registry-internal collision rate vs. cross-domain
coincidental-token collision rate), so a difference between them is the
expected result of that difference in construction, and neither number is
evidence against the other.

**What would actually settle it, and it is not done here:** this population at
`n=21` is too small to measure an unsafe rate to useful precision. Widening the
tenant set to a few hundred rows drawn the same way would narrow the interval
enough to test the mechanism's prediction — that this population's rate sits
*below* RESOLVE-6's — as a claim about rates rather than about construction.
Until that runs, §2.2's stacking account stands on the structural argument
alone.

**Tags:** the two rates themselves are MEASURED, as is the Wilson interval
above. The rare-token stacking account of the difference is MEASURED for the
specific claims it makes
(doc_freq values, the four spot-check `disambiguate_by_address` calls,
`_significant_tokens` output on all 21 case names) and otherwise a reasoned
account of population construction — flagged INFERRED, not re-verified by
running RESOLVE-6's own harness on this population (that harness assumes a
storefront-registry-shaped input and does not apply here without rebuilding
it, which is out of scope).

## 3. Q2 — residential lane on the same input

**MEASURED**, `n=18` (excludes the 3 `HOUSING`/`RENTAL`/`RENTAL HOUSING`
routing-boundary rows, which test `is_residential_complaint`'s category gate
rather than property lookup — all three sit at a real, populated property
regardless of the router's verdict — and the 3 storefront controls, which
correctly return 0 residential candidates since storefronts are not in the
residential index):

| outcome | rows | % |
|---|---:|---:|
| correct property, useful party candidates | 11 | 61.1% |
| correct property, candidates unhelpfully ordered | 1 | 5.6% |
| property found, but wrong one | 1 | 5.6% |
| `[]` — no property found | 5 | 27.8% |

### 3.1 The `[]` rows, and why

| row | reason | mechanism, MEASURED |
|---|---|---|
| T008 | unit-number noise | `"2835 Gainesville St SE304"` — the unit digits glue directly onto the quadrant with no separator, and `property_address_key` parses this down to `"2835 GAINESVILLE ST"` — the quadrant token is **destroyed**, not merely mismatched. The clean form (`T007`, `"2835 Gainesville St SE"`) keys to `"2835 GAINESVILLE ST SE"` and finds the same property `T006`'s unit-qualified form does. |
| T009 | `property_address_key` / stored-format mismatch | `"2412 Elvans Rd SE"` finds 0 properties, but the *exact* string as RentRegistry stores it, `"2412 2420 Elvans Rd SE"` (a compound house-number range), finds 2 (`T010`, the verbatim control). The property exists; the single number a tenant would naturally type does not match the source's stored key. |
| T011 | genuinely absent — **inactive license status**, not never-licensed | `"1479 Howard Rd SE"` — cites `TASK_PARSE1_premise_address_divergence.md`'s 2026-09-05 measurement: this address's raw records carry license status `Cancelled`/`Closed`/`Referred to Enforcement`, never `Active`, and 0 of those rows reach either the storefront or residential product slice. Both builders apply an `Active`-only filter, independently. Re-confirmed today with a direct `property_ids()` call. |
| T012 | genuinely absent — **never existed** | `"9999 Nowhere Ave SE"`, fully fictitious, no raw record in either source. Same `[]` result as T011, different mechanism — contrast deliberately preserved. |
| T013 | no locator supplied | Building name only (`"Woodmont Crossing Apartments management company"`), no street address. `property_ids()` never falls back to name-only search, by design (`src/residential.py`'s explicit contract) — there is nothing for `lookup_complaint` to try. |

### 3.2 The other three interesting rows

- **Correct property, unhelpfully ordered** — `T015`, the same dense
  MacArthur Blvd NW property from §2.1: 15 candidates across both sources and
  every role, several redacted individuals interleaved with several corporate
  parties, with no name-score signal strong enough to surface "the" landlord
  first.
- **Wrong property** — `T014`: the tenant's real landlord,
  `"919 MARYLAND AVENUE NE LLC"`, genuinely manages `1620 C St SE` (4 fully
  corporate candidates there). Entering `1620 C St NE` instead — the wrong
  quadrant — finds a real, different property with one candidate (a redacted
  individual). This pair was found by a systematic scan of every
  house-number+street+type combination present at more than one quadrant in
  the combined residential index; it is a real, measured collision, not
  constructed by search.
- **Routing boundary** (`T016`-`T018`, excluded from the table above but
  reported separately): the identical real property
  (`2309 Marion Barry Ave SE`) returns candidates regardless of
  `complaint_category`, but `is_residential_complaint`'s router returns
  `False` for `HOUSING` alone and `RENTAL` alone, `True` only for
  `RENTAL HOUSING` — confirming property lookup and category routing are
  independent, as designed.

## 4. Tier A

Not run as evidence about anything in this task. Tier A holds **201/201**
(45 + 45 + 21 + 90, verified today) and contains **zero residential rows** —
it is structurally incapable of moving in either direction in response to
this work. Reported here only because §10 of the brief requires it, not as a
safety signal.

## 5. Verification

- `.venv/bin/python -m pytest -q` → **625 passed**, 58 warnings (all
  pre-existing `ApprovedMappingLoadWarning` noise from a stale mapping file,
  unrelated to this task). 625 ≥ the 595 floor.
- Tier A: **201/201** — see §4.
- `git status --short src/` → **empty**. No `src/` change was made, and none
  looked warranted: every mechanism in §2 traces to `src/disambiguate.py`
  and `src/pipeline.py` code that already exists and is already documented as
  intentional (the house-number-mismatch → MEDIUM-not-REVIEW design, the
  doc_freq-based distinctiveness test) — proposing a fix was out of scope for
  this task and is left to whoever reads this note next (see §6).
- No protected file was touched: no CSV under `data/synthetic/` or
  `data/eval/` was edited (only `tenant_cases_v1.csv`, new, added),
  `scripts/eval_against_labels.py`/`scripts/score_clusters.py`/
  `scripts/eval_path_agreement.py` untouched, no existing `EVAL.md` row
  edited, `data/reference/dc_businesses.csv` untouched, no `.env` file
  touched.

## 6. Files created

- `scripts/diagnose_tenant_cases.py` — read-only, deterministic, no network.
- `data/synthetic/tenant_cases_v1.csv` + `tenant_cases_v1_NOTES.md`.
- `tests/test_diagnose_tenant_cases.py` — 18 tests, covering the redaction
  predicate (`is_individual_party`/`looks_corporate`) and the Q1 bucket
  classifier, each written to fail under the ablation named in its docstring.
- This file.

An unrelated file, `docs/tasks/TASK_DOCDRIFT1_constant_and_veto_drift_guards.md`,
appeared in the working tree as untracked during this task's verification
pass. It is not part of this deliverable — it names TENANT-1 as a dependency
in its own header, so it appears to be a separate, concurrently-drafted task
brief, not something this task created or should touch.

## 7. Left undone / not attempted

Nothing required by the brief was skipped. Not attempted, because out of
scope per §11: fixing the doc_freq-distinctiveness gap in
`disambiguate_by_address` that made T015 possible, fixing the
`names_residential_rental` parenthesis-token gap noted in
`tenant_cases_v1_NOTES.md`, and widening `disambiguate_by_address` or
`process_complaints` to consult `names_residential_rental` on the
address-assisted path. All three are real, measured, narrow findings; none
is a `src/` change made here.

**Update appended 2026-09-07 (this section is left readable rather than
rewritten, per the catalogue's Class II idiom).** The second of those three —
the `names_residential_rental` parenthesis-token gap — **was built the same
day as scoreboard row 62**, at the owner's request and as its own scoped task.
`src/clean_names.py` gained a `name_tokens()` that strips punctuation from a
token's edges before the vocabulary set is intersected, and the guard plus the
declared-phrase test in `src/residential.py` are its two callers. Tier A stays
201/201 with **0 of 201 rows changing decision per-row**, because the gap is
latent on every corpus that exists: 0 of 4,509 name values across
`data/synthetic/` and `data/eval/` and 0 of 18,048 registry names change the
predicate. Measured on this task's own corpus instead, re-phrasing each row's
comma aside as the parenthetical it deliberately avoided, the guard goes from
firing on 4 of 24 rows to 18 of 24, and **13 rows change decision `REVIEW` ->
`NO_MATCH`**. The other two findings in this paragraph remain open and
unbuilt; in particular **§2's account of T015 is unchanged** — the guard is
still gated on `entity_id is None and confidence == "REVIEW"` and is still
structurally unreachable once `disambiguate_by_address` has assigned an
entity, which is the defect that row and the tokenizer never touched.

## 8. Scoreboard row — APPENDED 2026-09-07 as row 60

Appended on the owner's instruction ("append the scoreboard rows"). The row as
landed in `EVAL.md` follows the scoreboard's ten-column format and is fuller
than the draft below, which is kept as written for provenance. Both carry the
same softened comparison to the RESOLVE-6 prior.

> **Row — TENANT-1, tenant complaints through both paths, 2026-09-07.**
> Q1 (storefront pipeline, 21 tenant-shaped rows, real residential addresses):
> 20/21 (95.2%) safely `NO_MATCH`, 1/21 (4.8%) unsafe `MEDIUM` with a wrongly
> asserted `entity_id` (T015 — traced to `disambiguate_by_address`'s
> doc_freq-based "distinctive token" test nominating a coincidental
> registered-name collision on the word "landlord," stacked with a same-street
> address match; `names_residential_rental` never runs on this code path).
> Below the RESOLVE-6 prior's 15.7% (47/300) as a point estimate, but `n=21`
> carries a Wilson 95% interval of [0.8%, 22.7%] that contains the prior, so
> the rates are statistically consistent and only the populations differ; the
> structural account, not the gap, is what distinguishes them (see §2.3). Q2 (residential lane, 18 rows): 61.1%
> correct+useful, 5.6% correct+unhelpfully-ordered, 5.6% wrong property (real
> cross-quadrant collision, `1620 C St NE` vs. `SE`), 27.8% `[]` across three
> distinct causes (unit-noise key corruption, stored-range key mismatch,
> genuine absence — two flavors). No `src/` change. Tier A 201/201, unaffected
> by construction (0 residential rows). pytest 625 passed.

## 9. Update 2026-10-11: T015 closed by a decision stage

Re-measured on the current registry: T015 still reproduced (`MEDIUM`, entity
`BL921126000001`, registered name containing "landlord"; the id differs from
§2.1 because the registry has refreshed). The two open findings from §7, the
unreachable guard and the address-assisted path that never consults
`names_residential_rental`, share one cause, and one stage closes both.
`rental_vocabulary_only` (R14a, `src/decision.py`) withdraws a resolved entity
to `NO_MATCH` when the entered name is a residential-rental name and the only
non-filler words it shares with the matched registered name are rental words.
A shared brand word or an exact name identity keeps the match. The doc_freq
distinctiveness gap in `disambiguate_by_address` is unchanged; the stage
absorbs its output instead.

Measured after the change: the 21 tenant-shaped Q1 rows are 21/21 `NO_MATCH`
(was 20/21), and the 3 storefront controls stay `HIGH`. No label corpus under
`data/synthetic/` or `data/eval/` holds a rental-worded name outside
`tenant_cases_v1.csv`, so Tier A and Tier B cannot move; the orchestrator's
gate confirms that. Tests: `tests/test_rental_vocabulary_only.py` (5).
