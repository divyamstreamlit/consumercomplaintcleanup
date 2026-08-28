# TASK EVAL-1 — should `api_test_cases.csv` be adopted, and at what cost?

**Status:** briefed 2026-08-23, **resolved 2026-08-24 — see the Resolution
section at the end.** Outcome: the file stays **unadopted** (option 1), and the
confidence-tier question inside it is closed, not deferred.
**No eval file has been edited. Nothing here was acted on as a Rule 2 change.**

---

## What the file is

`data/synthetic/api_test_cases.csv`, 45 rows. From the **initial commit**
(`8faf3cc`), never modified since. It is **not** one of EVAL.md's five Tier A
sets, has never appeared in a scoreboard row, and has never been reviewed under
Rule 5 — so **adopting it would be its first review**, and adding a sixth set to
Tier A changes a metric definition, which Rule 2 reserves to the owner.

`src/embedding_resolve.py:75,349` cites it as the measurement set for the
embedding/API fallback — the layer later measured at 0 rows resolved and now off
by default. Its labels predate the current confidence model.

## It is not "24/45 failing". It is two different files.

| block | rows | pass | the failures |
|---|---:|---:|---|
| `wrong_quadrant` + `wrong_street_suffix` (C819–C845) | 27 | **24** | 1 incoherent label (C828), 2 a real code defect (C841/C842) |
| `acronym`/`nickname`/`abbreviation`/`public_trade_name` (C801–C818) | 18 | **0** | **15 reach exactly the right entity** at HIGH where the label says MEDIUM; 3 genuinely unresolved |

The guardrail block works. The second block is not a matching failure — it is a
**confidence-tier disagreement**, and the tier question is settled the *other*
way by Tier A (below).

The 3 genuinely unresolved: `P and P Books` / `P&P Wharf` (Politics and Prose)
and `ABaked Joint` ("A Baked Joint", missing space). Real capability gaps,
unrelated to the tier question.

## C828 is an incoherent label

```
C828  Trader Joe's #820 @ 701 Monroe St NE  -> label: blank / REVIEW / wrong_quadrant
      pipeline: B63c2ee098c92 / HIGH  ->  Trader Joe's #820 @ 701 MONROE ST, 20017
```

The entered name matches the registered name **exactly**. The registry row
carries **no quadrant at all**, and ZIP 20017 is NE — so the `wrong_quadrant`
premise is false.

**The argument that actually discriminates:** `C686`
(`adversarial_cases_codex_3`) and `C750` (`adversarial_cases_codex_4`) are
**Tier A, frozen, and both passing**, and they demand `B63c2ee098c92` at **HIGH**
from a *strictly worse* input — `701 Monore St NE`, with the street name typo'd.
C828 gives the correctly-spelled address and an exact name and demands REVIEW.
The adopted set and the unadopted one contradict each other, and the adopted one
is the reviewed one.

Same species as the `C028` defect corrected under scoreboard row 20. Would need
the same explicit authorisation.

## The tier question, and why it cannot be answered with a threshold

Measured 2026-08-23: name similarity (`fuzz.WRatio`, entered vs registered) for
**every Tier A row currently resolving HIGH** (96 rows). The nickname band does
**not** separate — it interleaves with Tier A rows the frozen labels demand at
HIGH:

| entered → resolved | WRatio | label |
|---|---:|---|
| `TJs Union Market` → `TRADER JOE'S EAST INC.` | 32 | api45: MEDIUM |
| `CVS on 14th street` → `CVS/ PHARMACY # 17333` | **34** | **Tier A: HIGH** |
| `Mickey Ds Adams Morgan` → `MCDONALD'S #1453` | 37 | api45: MEDIUM |
| `CVS near Eastern Market` → `CVS#1338` | **49** | **Tier A: HIGH** |
| `Starbucks on Connecticut` → `STARBUCKS COFFEE COMPANY` | **63** | **Tier A: HIGH** |
| `BP Takoma` → `BUSBOYS AND POETS-TAKOMA` | 72 | api45: MEDIUM |
| `CVS Pharamcy` → `CVS/ PHARMACY # 17333` | **75** | **Tier A: HIGH** |

`CVS on 14th street` → `CVS/ PHARMACY # 17333` is *labelled HIGH* and is the same
structural claim as `Mickey Ds` → `MCDONALD'S #1453`: a colloquial reference plus
an exactly-matching address.

**18 Tier A rows resolving at HIGH sit below WRatio 85.** Any threshold-based
"nicknames present as MEDIUM" rule is a **251/251 → 233/251 regression**.

**Consequence for adoption:** adopting the file *as-is* imports 15 rows that
contradict 18 adopted, frozen Tier A rows. Tier A would become
self-contradicting, and no code change can satisfy both halves.

### The recommendation that preserves the intent

The intent behind "a nickname should ask" is sound: a reviewer should know when
a match rests on the **address** rather than the **name**. The confidence tier is
the wrong instrument — it is global, frozen, and cannot separate the two
populations. The **reason line** can: `resolution_notes` / `explain_row` already
render per row. Showing *"matched on address — 'Mickey Ds Adams Morgan' is not
the registered name"* next to a HIGH match delivers the caution on exactly the
rows meant, with **zero Tier A exposure**. That is a UI change, not a
confidence-model change.

## Options

1. **Leave unadopted, document as a known gap.** Zero cost. `C841`/`C842` still
   gets fixed on its own merits (`TASK_RESOLVE5_wrong_quadrant_house_number.md`).
2. **Adopt as-is, then correct labels separately.** Record the honest 24/45 as a
   baseline scoreboard row *first*, so "what the code did" stays separable from
   "what the labels did" — adopting and relabelling in one motion is precisely
   what Rule 2 exists to prevent. Cost: the Tier A headline becomes **275/296**,
   and the tier contradiction above lands inside Tier A.
3. **Adopt only the guardrail block (C819–C845).** Coherent, 24/27 passing, and
   it covers an adversarial family nothing else does. Leaves C801–C818 out of
   the contradiction.
4. **Delete it.** Removes the ambiguity; loses the 27-row guardrail set.

**Recommended if the demo is near:** option 1 now, then option 3. Option 2's
cost is a worse headline days before a demo, for a stale file that contradicts
the reviewed sets.

---

## Resolution — 2026-08-24

**The 18-row block was never a pipeline label set. It is a retrieval benchmark
for the embedding layer, and its uniform `MEDIUM` is that layer's ceiling.**

Provenance, recovered from the deleted Net 2 results doc
(`git show 3c9dbb3^:docs/NET2_TASKA_RESULTS_2026-07-25.md`, line 124):

> Bucket A = C801–C818, terse aliases with a known expected entity.

That is exactly the block. It is the population behind the recall numbers still
quoted in `src/embedding_resolve.py:75` (`8/18 @ K=1, 15/18 @ K=5, 18/18 @ K=20`)
and `:349` (`recall@5 5/18 raw → 15/18 alias-expanded`), and behind
`scripts/probe_oracle_resolution_ceiling.py:5`.

And every embedding resolution is **hard-capped at MEDIUM** —
`src/embedding_resolve.py:420`, documented at `:326`, pinned by
`tests/test_embedding_resolve.py:102` ("an embedding match is never HIGH,
however similar the vectors"). All 18 rows carry the identical label because
`MEDIUM` is the **ceiling of the layer under test**, not 18 separate judgements
that the answer should be uncertain.

So the "0/18" is not a failure. Those rows say *"the embedding fallback should
be what catches this"*, and the deterministic path now reaches **15 of the 18
outright at HIGH**. That is the fallback being **obsoleted by the main path** —
the best possible outcome for that block, recorded as a failure only because the
label encodes a routing expectation rather than a correctness expectation.

This removes the block's claim on Tier A entirely. There is no confidence-model
question left in it.

**Decisions taken:**

- **The tier question is closed.** The owner agreed 2026-08-24 that the caution
  belongs in the **reason line**, not the confidence tier. No threshold change,
  no Tier A exposure. Tracked separately as a UI change.
- **Option 1 stands: the file is not adopted**, and this brief is the record of
  why. Re-open only for option 3 (the coherent 27-row guardrail block
  C819–C845), and only with explicit authorisation.
- **C828 remains an incoherent label** and is inert while the file is unadopted.
  Fix it only if option 3 is ever taken.
- `C841`/`C842` is unaffected — it is a real code defect and is fixed on its own
  merits under `TASK_RESOLVE5_wrong_quadrant_house_number.md`.

**Still true and still not fixed:** `P and P Books`, `P&P Wharf`, `ABaked Joint`
are genuine capability gaps. They are unrelated to the tier question and are not
covered by any adopted set.
