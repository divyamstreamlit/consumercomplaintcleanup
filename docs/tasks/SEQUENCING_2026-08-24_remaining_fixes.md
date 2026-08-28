# Sequencing note — the remaining fixes, ordered

**Authored:** 2026-08-24. **Verified against commit:** `81a7374` (working tree,
one uncommitted `docs/CODEMAP.md` edit).
**Purpose:** decide the order the outstanding briefs are executed in, and which
of them are safe to hand to a delegated Sonnet-medium agent.

**This note is not a scoreboard row and asserts no status.** Everything below
that says "measured" was run read-only against the working tree; no file under
`data/`, `scripts/eval_*`, or `EVAL.md` was written. The probes live in the
session scratchpad, not in `scripts/` — reproduce them from the descriptions
here if they are needed again.

---

## 0. Baseline, verified today, not taken on trust

| Check | Result |
|---|---|
| Tier A, all five sets | **251/251** (45, 45, 21, 90, 50) |
| `pytest -q` | **456 passed** (one expected `ApprovedMappingLoadWarning`) |

That is the number every item below is measured against.

---

## 1. The order

**Owner decisions taken 2026-08-24 (Divyam Sharma), and folded in below:**
keep the `delegated/codemap-ci` version of CODEMAP; enforce Rule 1 with a local
`pre-push` hook rather than a remote; **Tier A consolidation 251 → 201 is
authorised** as a Rule 5 new block; Tier C is relabelled by the owner, then
adopted.

| # | Item | Why here | Delegable to Sonnet-medium? |
|---|---|---|---|
| 1 | Merge `delegated/codemap-ci` — take its `docs/CODEMAP.md`, discard the working-tree edit | Settles the two competing "verified against 81a7374" versions before anything lands on top | Yes |
| 2 | **Tier A 251 → 201**, authorised eval edit + Rule 5 block header (Rule 4 diff: **no pipeline column changes at all** — the delta is 50 duplicate rows leaving the suite, and the row must say so or it reads as a −50 regression); in the *same* task write the local `pre-push` gate and set the CI workflow to 201/201 across 4 suites | Must precede every item below: the gate hard-codes 251, and `TASK_GOVERNANCE` writes "251 rows across 5 CSVs" into three documents. Doing it after means writing the wrong number twice and then purging it as a contradiction. | Yes — mechanical, but needs `OAG_EVAL_EDIT_AUTHORISED=1` and the block header |
| 3 | `TASK_GOVERNANCE_purge_documentation_contradictions` | Docs only, zero `src/` risk; now writes the post-consolidation numbers once | **Yes — best delegation in the pile** |
| 4 | RESOLVE-7 **variant C** — τ=1 as a third arm in the existing repair site | Recovers 298/300 typo'd streets, 0 new wrong assertions, 0 new street collisions, Tier A unmoved | Yes, with the corrected spec in §3.4 |
| 5 | Tier C: schema fix → owner relabels → adopt | Packet for the relabel is at `docs/tasks/TIERC_ADJUDICATION_PACKET.md` | Schema yes; labels **no** |
| 6 | Multi-tenant premises / reverse-address precision | The only remaining item aimed at the *dangerous* error direction — gate it on a population probe first | Probe yes, fix no |
| 7 | RESOLVE-8 corridor chains | Brief's arithmetic **and its expected values** are wrong (§4) | No |
| 8 | Continuous Soft-TF-IDF | Touches the guard RESOLVE-1 just repaired; ROADMAP item 4 already closed the calibration question | No |
| — | `TASK_REFACTOR` point-regex removal | **Do not run as written** — measured at 246/251 (§2). Its eval-consolidation half is now item 2, decoupled from the code removal it was bundled with. | No |
| — | UI Phase 2/3 (React/FastAPI) | A rewrite, not a fix; Phase 1 Streamlit polish is separable | Phase 1 only |

### Sequencing constraints that are not preferences

- **Item 2 before item 3.** `TASK_GOVERNANCE` §2.3 writes "251 rows across 5
  CSVs" into `api_test_cases_NOTES.md`, and its acceptance gate asserts
  251/251. Running it first bakes in a number item 2 immediately falsifies.
- **Item 2 before item 4.** Variant C's scoreboard row should record against
  one baseline, not one that changes underneath it.
- **Item 2 is two files' worth of number changes beyond the CSV** — the CI
  workflow and the new `pre-push` hook both hard-code 251 and the five suite
  paths. Neither is a protected path; both must move in the same commit as the
  consolidation or the gate fails on green code.
- **`C122`'s label stands.** No item above touches it, and per `ROADMAP.md` it
  is not to be reached for as a lever. Variant C was chosen partly because it
  leaves C122 alone.

> **Status correction, 2026-08-27:** the constraint above records the state in
> which this sequence was written. The owner corrected C122's label in
> scoreboard row 40, and row 41's separate indexed challenger gate earned the
> new blank/`REVIEW` target. Variant C still did not use C122 as its lever.

---

## 2. `TASK_REFACTOR` regresses Tier A. Measured, not argued.

The brief proposes dropping `ocr_repair_ordinal_street` and
`is_single_transposition` on the reasoning that OAG intake is typed, not
scanned, so OCR repair is dead weight.

Simulated exactly that (both functions stubbed out in memory, nothing on disk
changed) and ran all five Tier A sets:

```
eval_dirty_cases_1                                 45/45
eval_dirty_cases_2                                 45/45
eval_dirty_cases_3                                 21/21
adversarial_cases_codex_3_address_alternates       87/90
    FAIL C631  'Dupont Circle Pharmacy' @ '1506 2lst St NW'  HIGH -> REVIEW
    FAIL C682  'District Fishwife'      @ '1309 Sth St NE'   HIGH -> REVIEW
    FAIL C686  "Trader Joe's"           @ '701 Monore St NE' HIGH -> REVIEW
adversarial_cases_codex_4_address_alternates_50    48/50
    FAIL C724  (duplicate of C631)                           HIGH -> REVIEW
    FAIL C750  (duplicate of C686)                           HIGH -> REVIEW

TOTAL 246/251
```

These are scoreboard rows 18 and 19 being undone. Two things follow:

1. **The "human intake doesn't OCR" premise is sound and the conclusion still
   does not follow.** `2lst`, `Sth` and `Monore` are keyboard corruptions as
   much as glyph ones — `Monore` is a plain adjacent transposition. The
   heuristics are named after OCR; what they actually absorb is typing.
2. **Dropping `codex_4` does not hide this.** Three of the five broken rows
   (C631, C682, C686) live in `codex_3`, which survives the proposed
   consolidation. Anyone reading "Tier A consolidated to 201 rows" alongside a
   dropped pass count should know the two are independent.

**The redundancy finding inside the brief is real and worth keeping.** Verified:
all 50 `codex_4` rows are exact content duplicates of `codex_3` rows, differing
only in `complaint_id`. But consolidating Tier A from 251 to 201 changes what
every scoreboard row above it means — that is Rule 5, a new scoreboard block,
and an owner decision. It is not a refactor.

---

## 3. RESOLVE-7 is two changes in opposite directions. Ship one.

`τ(L)` bundles a **tightening** (τ=0 for L≤4: short streets must match exactly)
and a **loosening** (τ=1 for L=5–7, τ=2 for L≥8: admit edits the ratio≥85 cutoff
rejects). They have to be judged separately, and the evidence points opposite
ways.

### 3.1 The tightening half is already refuted

τ=0 on L≤4 is RESOLVE-6's proposal restated. RESOLVE-6 measured it and closed
it as a negative result: on 300 registry rows drawn from the colliding-ordinal
population, the current fuzzy behaviour returned the **correct** entity 295/300
(98.3%) and asserted a wrong entity **0** times. τ=0 converts those 295 correct
resolutions into REVIEW.

RESOLVE-7's headline for this half — "blocked 11,816 / 11,816 synthetic ordinal
swap errors (100.0%)" — is a string-metric count that was never joined to a
pipeline outcome. It counts the same events RESOLVE-6 measured as *helpful*.

Two further reasons this half cannot proceed as briefed:

- Its own research spec (§6.1) requires a probe arm "(b) Fuzzy/noisy registered
  name". The findings in §8 report only arm (a). The spec did not meet its own
  pre-implementation gate.
- It moves `C122`, and `ROADMAP.md`'s open question on `C122` says in terms:
  *"not to be reached for as a lever by any future fix."*

> **Status correction, 2026-08-27:** ROADMAP's C122 question is now decided,
> so this bullet is no longer a live objection. The rejection still stands on
> the measured population harm and the missing required probe arm above; rows
> 40–41 record the later label correction and narrow implementation.

### 3.2 The loosening half is net-positive — and nobody had measured it

Applied each variant in memory, rebound in `src.pipeline`, `src.api_resolve`
and `src.embedding_resolve`, **not just `src.disambiguate`** — those modules
import the function *by name*, so patching the defining module alone silently
does nothing and produces a convincing null result. (This bit me once; it will
bite an implementing agent too.)

**New collisions τ(L) creates.** Enumerated every pair of distinct real registry
street basenames that ratio≥85 rejects today and τ(L) would admit: **16 pairs,
239 registry rows exposed.** Not obscure ones:

```
MARYLAND  <-> MORELAND    69 / 1 rows    ratio 75.0  DL 2     <- tau=2 arm
MAINE     <-> MARNE       48 / 1 rows    ratio 80.0  DL 1
NAYLOR    <-> TAYLOR      13 / 28 rows   ratio 83.3  DL 1
BERRY     <-> PERRY        2 / 10 rows   ratio 80.0  DL 1
HALLEY    <-> VALLEY       2 /  9 rows   ratio 83.3  DL 1
BATES     <-> OATES        1 /  5 rows   ratio 80.0  DL 1
```

This is the same shape of defect τ=0 claims to remove — real distinct streets
treated as one — so it deserved the same scrutiny and had received none.

**τ=2 (L≥8) buys nothing and carries 7 of the 16 pairs.** The gain population
below, built by filtering to typos the ratio cutoff currently rejects, came out
**entirely L=5–6** (`{5: 114, 6: 186}`) — because a single substitution scores
85.7 at L=7 and 87.5 at L=8, i.e. it already passes. RESOLVE-7's own §1.1 table
says so outright: `WISCONSON↔WISCONSIN 88.89% ✅ Absorbed`,
`PENNSYLVANAI↔PENNSYLVANIA 91.67% ✅ Absorbed`. **The showcase examples for τ=2
are cases that were never broken.** Its gain is unmeasured, not zero — a
2-substitution probe on L≥8 would settle it — but nothing yet justifies it.

### 3.3 Four variants, measured side by side

Populations: **gain** = 300 registry rows on L≥5 streets perturbed by a single
substitution landing on a non-street token (the ordinary typo neither existing
repair reaches — `ocr_repair_ordinal_street` handles only ordinals,
`is_single_transposition` only adjacent swaps); **harm** = all 239 rows exposed
by the new collision pairs, both directions. Each run twice: once with the exact
registered name, once with a **degraded** name (last token dropped,
punctuation stripped, lowercased) — RESEARCH §6.1's arm (b), the arm RESOLVE-7
specified and never ran.

| variant | gain ok | gain (noisy) | harm wrong | harm (noisy) | Tier A |
|---|---:|---:|---:|---:|---:|
| baseline | 0 | 0 | 1 | 1 | **251/251** |
| **A** — τ(L) verbatim from the brief | 298 | 277 | 1 | 1 | **250/251** |
| **B** — split, τ=1 and τ=2 | 298 | 277 | 1 | 1 | **251/251** |
| **B′** — split, τ=1 only | 298 | 277 | 1 | 1 | **251/251** |
| **C** — τ=1 gated by `suffix_index` | 298 | 277 | 1 | 1 | **251/251** |

The lone "harm wrong" is present in **baseline too** and is an apostrophe
artifact (`L’ENFANT` vs `L''ENFANT`) resolving to the same business at the same
address. **No variant produces a new wrong-entity assertion, under either the
exact or the degraded name.**

Variant A reproduces the brief's own claimed −1 row (C122). Everything else
holds Tier A.

### 3.4 Brief variant C

> [!NOTE]
> **BUILT 2026-08-27.** This section is now a historical spec, not a queue item.
> What shipped differs from the diff below in one respect: the predicate lives in
> `src/clean_addresses.py` as the public `is_single_edit_short_street`, beside its
> sibling `is_single_transposition`, rather than as a private
> `_within_length_scaled_distance` in `src/disambiguate.py` — that module is where
> the other two repair predicates live and where their tests already are. The band
> (`5 <= min(len) <= 7`), the distance (Damerau-Levenshtein ≤ 1), the call site and
> the guards are exactly as specified.
>
> Measured on the shipped tree, 300 registry-derived cases, seed `20260824`:
> typo'd-street recovery **158 → 299**, gain **141 rows, all L=5–6**, **0 wrong
> entities**, **0 of 486** corpus rows moved, Tier A **201/201**, pytest
> **497 → 510**. The one unrecovered row is `SB Works`, a name tie that holds
> identically on the correct street — scoreboard row 35's finding, reproduced.
>
> See §3.5 for the two corrections this brief needed, both of which were applied.


```python
# src/disambiguate.py, inside the EXISTING repair site (~line 651)
if entered_street != ref_street and entered_street not in suffix_index:
    if ocr_repair_ordinal_street(entered_street) == ref_street:
        entered_street = ref_street
    elif _within_length_scaled_distance(entered_street, ref_street):   # new arm
        entered_street = ref_street
    elif is_single_transposition(entered_street, ref_street):
        entered_street = ref_street
```
with `_within_length_scaled_distance` = `5 <= min(len) <= 7 and
DamerauLevenshtein.distance(...) <= 1`.

Why C over B′, given identical numbers:

1. **It creates zero new street-vs-street collisions.** The existing
   `entered_street not in suffix_index` guard is precisely what separates the
   gain population (non-street tokens, by construction) from the harm
   population (both sides real registry streets). B′ still admits the 9 τ=1
   pairs across 145 rows — measured harmless *when the name corroborates*, but
   un-instrumented latitude with no upside.
2. **It matches the design intent already written down.** The comment at that
   site says: *"WATER and WALTER are both real DC streets, so even a rule that
   admitted insertions could not relate them here."* B and B′ contradict that
   comment; C extends it.
3. **It is a four-line diff to an existing repair site**, not a replacement of
   the ratio path — a much safer delegation.

**Acceptance numbers, measured by applying variant C to `src/disambiguate.py`
for real (not by monkeypatch) and reverting:**

```
.venv/bin/python -m pytest -q          456 passed          (baseline 456)
Tier A, five sets                      251/251             (baseline 251/251)
```

No test needed its assertion inverted. **Note the moving target:** item 2
consolidates Tier A first, so the gate the implementing agent must report
against is **201/201 across four suites**, not 251/251 across five. The 251/251
above is the pre-consolidation measurement, recorded so the two can be
reconciled.

> [!IMPORTANT]
> **Correction, 2026-08-27 — the acceptance gate above is stale on both lines.**
> The original numbers are left in place for the record; report against these.
>
> | line above | as written 2026-08-24 | current, verified 2026-08-27 |
> |---|---|---|
> | `pytest -q` | 456 passed | **497 passed, 51 warnings** |
> | Tier A | 251/251, five sets | **201/201, four suites** (45, 45, 21, 90) |
>
> The Tier A half was already flagged by the "moving target" note above; the
> pytest half was not, and the 2026-08-27 housekeeping pass that reconciled
> **497** into `ROADMAP.md`, `docs/CODEMAP.md`, `AUTOPSY_2026-07-26.md` and
> `.githooks/pre-push` did not reach this section. Both numbers are now
> enforced by the pre-push hook, so a session reporting a green against 456
> would be blocked rather than believed — but only after the work was done.

`is_single_transposition` becomes a strict subset of the new arm for L=5–7 but
still covers L≥8 transpositions; keep it, and say so, rather than deleting it
and discovering C686 the hard way.

### 3.5 Corrections the brief needs before an agent reads it

- **"Record Row 21" is wrong — row 21 is taken** (reviewer app, 2026-08-23).
  The next row is 22. An agent following the brief literally edits a row above,
  which the pre-commit hook only catches after the work is done.
- The brief's replacement block re-expresses the `fuzz.ratio` fallbacks for
  usaddress mis-parses (merged suffix, stolen leading token) through the
  length-adaptive matcher. **Dropping those fallbacks costs a Tier A row** —
  measured: the same split without them scores 250/251, with them 251/251.
  Variant C leaves them untouched, which is a further argument for it.
- `address_consistency_check` is imported by name into `src/pipeline.py`,
  `src/api_resolve.py` and `src/embedding_resolve.py`. Any change to its
  behaviour must be verified through `process_complaints`, not by unit-testing
  `src.disambiguate` alone.

---

## 4. RESOLVE-8's grid arithmetic fails its own acceptance tests

`extract_corridor_house_number_range` as written in §3.1 of the brief:

```
P/Q  -> code returns (1500, 1799)   brief asserts (1500, 1699)
U/V  -> code returns (2000, 2299)   brief asserts (2000, 2199)
C/D  -> code returns (200, 499)     real DC block is 300–399
```

Four separate defects — and note the first, which is what makes fixing this
from the brief actively dangerous:

1. **The brief's expected values are themselves wrong.** A single lettered
   interval is *one* 100-block: P–Q is **1500–1599**, and the brief's own
   motivating example (Tatte at `1545 WISCONSIN AVE NW`) sits inside it. The
   asserted `(1500, 1699)` reaches into the Q–R block. An agent that "fixes"
   the code to match the stated tests still emits a two-block range — which for
   a chain filter means two branches match where one is correct, so the row
   demotes to REVIEW and the feature silently does nothing. **The tests must be
   corrected before the code is.**
2. **The upper bound is one block too wide** — `100 * offset_max + 99` where
   `offset_max` already carries a `+1`.
3. **The J-skip term is a no-op:** `(0 if ord(l_min) < ord('J') else 0)` returns
   0 on both branches. Pre-J letters come out 100 low. Both acceptance tests use
   post-J letters (P/Q, U/V), so the tests as written could never surface it.
4. **§2's prose formula contradicts §3.1's code** — `100*(ord(L)-ord('A')+1)`
   gives 1600 for P where the code gives 1500.

Do not repair this from the formula. Derive the letter→block table empirically
from the registry and hard-code the measured table, or the same class of error
recurs. Separately, RESOLVE-8 §3.2 makes itself depend on RESOLVE-7's helper —
under the split in §3.3 that dependency needs restating, since cross-street
ordinals are exactly the L≤4 case the split leaves on the ratio path.

---

## 5. The Tier C stress set: unrunnable, and its headline number is misleading

`data/synthetic/eval_stress_cases_v1_150.csv` cannot be scored by
`scripts/eval_against_labels.py` at all — it ships
`case_id, entered_name, expected_confidence, category` where the scorer and
`data/synthetic/EVAL_CSV_SPEC.md` both require
`complaint_id, entered_business_name, expected_outcome, test_category`. The
scorer raises `KeyError` on it.

Scored through a column-rename shim, it reads **80/150**. That number should not
be quoted without its breakdown:

```
expected \ got    HIGH  MEDIUM  NO_MATCH  REVIEW
HIGH                47       0         0       2
MEDIUM              38       0         0       4
NO_MATCH             0       1         2      17
REVIEW               6       0         2      31
```

**All 42 MEDIUM rows fail, and 38 of them carry the correct `entity_id` at
HIGH.** The label author treated "1629 K Street Northwest" (a formatting variant
the pipeline canonicalizes correctly) as deserving a confidence demotion. That
is a labelling opinion, not a pipeline defect. Likewise 17 of 20 `NO_MATCH` rows
land at `REVIEW` — a definitional disagreement about what the pipeline should
emit for a registry-absent business.

What *is* worth extracting: 6 rows expected REVIEW resolve at HIGH inside
high-density towers (`Velora Consulting Group` @ 1629 K St NW → `Velora Care
Inc` @ 1629 K ST NW). Even these are arguable — the distinctive token and the
address both match exactly — but they are the honest core of the multi-tenant
concern and the only part of this file pointing at the dangerous direction.

**Do not delegate the relabelling.** An agent authoring 150 labels that the same
class of reasoning is then scored against is exactly what Rule 2 exists to
prevent. Fixing the *schema* is mechanical and delegable; deciding what the rows
should assert is the owner's.

---

## 6. Governance task — verified, and it needs two amendments

`TASK_GOVERNANCE_purge_documentation_contradictions` is the safest item in the
pile: markdown only, `src/` untouched, and it removes contradictions that have
demonstrably misled agents. Its four claimed contradictions check out against
`README.md`, `ROADMAP.md` and `EVAL.md`. Two amendments before it runs:

1. **Its acceptance gate is "251/251 and 456 passed."** Both verified today, so
   the gate is meetable — but a docs-only change cannot move either number, and
   the scoreboard row must say the flatness is by construction (the row-21
   precedent already phrases this correctly).
2. **`data/synthetic/api_test_cases_NOTES.md` is safe to create** — the
   pre-commit hook's protected pattern is `data/synthetic/.*\.csv$`, so a `.md`
   sibling is not blocked. Confirmed against `.githooks/pre-commit`.

The same applies to the existing `eval_stress_cases_v1_150.csv`: it is
**untracked and sitting in a protected path**. Committing it requires
`OAG_EVAL_EDIT_AUTHORISED=1` and an owner decision, whatever else happens.

---

## 7. Two defects in the working tree, unrelated to any brief

1. **The uncommitted `docs/CODEMAP.md` edit garbles its own guard sentence** —
   "If this file and one of those **agree or disagree** about whether something
   is done, this file is wrong by construction." The original read "disagree".
   As edited it is meaningless.
2. **The CI gate has nowhere to run.** `git remote -v` is empty. The workflow in
   `delegated/codemap-ci` hard-codes the right thing (251/251, exits non-zero on
   any shortfall) but GitHub Actions will never fire without a remote. Either
   add one, or mirror the gate as a local `pre-push` hook so Rule 1 is actually
   enforced rather than nominally enforced.

---

## 8. What I would not hand to a Sonnet-medium agent, and why

| Item | Reason |
|---|---|
| `TASK_REFACTOR` as written | Regresses to 246/251; the eval consolidation inside it is a Rule 5 decision wearing a refactor's clothes |
| RESOLVE-8 | Arithmetic wrong in three ways, tests that pass while wrong, and a live label question on `C630` |
| Continuous Soft-TF-IDF | Rewrites `lacks_distinctive_name_evidence`, the guard RESOLVE-1 (row 17) just repaired; ROADMAP item 4 closed the calibration question with measured doc-frequencies (brands 2–7, generics 178+, floor 15 — nothing near the boundary) |
| Tier C relabelling | Rule 2 |
| UI Phase 2/3 | A React/FastAPI rewrite of a working Streamlit app is not a fix |

The pattern worth naming: **corridor chains, Soft-TF-IDF and τ=0 all push the
pipeline to resolve more or to veto more, and this project has two closed
negative results (RESOLVE-5, RESOLVE-6) from exactly that reflex.** Every one of
them needs its population probe joined to a pipeline outcome *before* it is
briefed, not after.
