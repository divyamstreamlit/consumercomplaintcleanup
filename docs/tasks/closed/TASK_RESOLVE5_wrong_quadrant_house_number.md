# TASK RESOLVE-5 — a wrong quadrant lets a *different* business win

**Status: CLOSED 2026-08-24 — negative result. Reverted, not shipped.**
Implemented twice, measured, and reverted both times; the owner declined the
Rule 2 decision the second attempt required. `src/` was never modified on the
working branch; the code is preserved unmerged on branch
`archive/resolve-5-colocation`. Tier A verified at **251/251**. See "Attempt 1" at the
end of this file, and the ROADMAP `Closed` entry.

**The headline rate below is superseded.** The original probe was lost; the
rebuild (`scripts/diagnose_quadrant_flip.py`) measures **1 row in 300**, and
three of the five baseline wrong assertions belong to ROADMAP item 3's registry
duplicate defect rather than to this one.

---

## The defect

An entered address whose quadrant is wrong (`1050 K St NE` for a business really
on `1050 K ST NW`) can resolve to a **different business on the right-quadrant
street**, because the house number is discarded and only street+quadrant
agreement is used. The name is then allowed to be almost anything.

Two rows in `data/synthetic/api_test_cases.csv` show it (that file is **not**
Tier A — see `TASK_EVAL1_api_test_cases_adoption.md`):

```
C841  POTBELLY SANDWICH WORKS LLC @ 1050 K St NE
        -> Bcbc16dfa089a  'Sandwiches by Phillip 1' @ 77 K ST NE   MEDIUM
C842  POTBELLY SANDWICH SHOP      @ 1445 K St NE
        -> Bcbc16dfa089a  'Sandwiches by Phillip 1' @ 77 K ST NE   MEDIUM
```

The registry holds an **exact-name row at the same house number on the same
street** in both cases (`Bdf1445b915a7 POTBELLY SANDWICH WORKS LLC @ 1050 K ST
NW`, `B805d7d863ccc POTBELLY SANDWICH SHOP @ 1445 K ST NW`). The resolver
returns neither. It returns a third business sharing only the generic token
SANDWICH(ES).

**MEDIUM still writes an `entity_id`.** On legal case data this is the costly
direction.

## Measured rate — 2.0%

300 registry rows sampled at random (seed 20260823) from the 13,977 whose
address carries a quadrant. Only the quadrant was flipped; the **exact
registered name** was fed back in. Read-only probe, no eval surface touched.

| outcome | rows | |
|---|---:|---|
| held at REVIEW (correct) | 293 | 97.7% |
| asserted a **different** entity | 7 | 2.3% |

One of the 7 is a false positive of the probe, not a resolver error:
`WALGREENS #15953` has **two registry rows** (`B3a590e239644 @ 1155 F ST NW` and
`B1178ee3872cb @ 1155 F ST`), so the resolver returned the duplicate sibling.
*(That duplicate is itself an instance of the `build_reference_from_bbl.py`
incremental-merge defect ROADMAP item 3 records.)*

**6 genuine, all MEDIUM.** They are not near misses:

```
'Spero Studio'         @ 80 M ST NW     -> 'Superior Gunite'      @ 3277 M ST NW
'STUDIO ONE DANCE LLC' @ 738 7TH ST NW  -> 'Capital One Cafe'     @ 732 7TH ST NW
'24 7 BEST CONVENIENCE'@ 2201 MINNESOTA -> '24/7 DELI & CONVEN.'  @ 3847 MINNESOTA AVE
'Joe & The Juice…'     @ 950 15TH ST SE -> 'Joe In The District'  @ 245 15TH ST SE
'Focolare Movement…'   @ 609 H ST NW    -> 'WOK AND ROLL REST.'   @ 604 H ST NW
"MAC'S TIRE SERVICE"   @ 423 FLORIDA NW -> 'SECOND STAR TILE LLC' @ 929 FLORIDA AVE NW
```

Every one discards the house number: 80→3277, 738→732, 2201→3847, 950→245,
609→604, 423→929.

## Do NOT fix it by requiring house numbers to match

**34 Tier A rows currently resolve across a house-number mismatch and all
pass.** The `address_alternates` sets exist to test exactly that: transposed
house numbers (`310`/`301`, `1490`/`1409`, `3310`/`3301`, `1531`/`1351`) and
multi-number registry addresses (`504 506 10TH ST NW`, `512 520 FLORIDA AVE NW`).
A blanket "numbers must agree" guard is a 34-row regression.

## The discriminator — measured, separates perfectly

Two independent signals, each with total separation:

| | digit-related¹ | name WRatio ≥ 85 |
|---|---:|---:|
| Tier A patterns that must not move (16 distinct) | **16/16** | **16/16** (min 89) |
| measured wrong-entity assertions (8, incl. C841/C842) | **0/8** | **0/8** (max 77) |

¹ same digit multiset (a transposition), or the entered number falls inside a
multi-number registry address.

12 points of margin on name similarity alone.

## Where the fix goes — smaller than it looks

`src/pipeline.py:301` **already has** a `house_number_mismatch` verdict, and it
already demotes:

```python
elif verdict == "house_number_mismatch":
    ...
    if confidence == "HIGH":
        confidence = "MEDIUM"
```

C841/C842 sit at MEDIUM *because of this branch* — MEDIUM is the demotion, not
an independent judgement. The fix is to make that branch send the row to
**REVIEW** instead of MEDIUM when the name evidence is too weak to carry the
match on its own, leaving the demote-to-MEDIUM path for the transposition and
multi-number cases Tier A pins.

The range-aware `matched_number` comparison at `src/disambiguate.py:1167-1174`
already handles multi-number registry rows, and
`_has_unaccounted_known_distinctive_token` (`src/disambiguate.py:1189`) is the
existing precedent for "an exact house-number match can't rescue a name the
candidate cannot account for" — this is the same idea one step further out.

## Acceptance

1. **Tier A stays 251/251**, with a per-row diff showing zero decision changes
   (Rule 4). The 34 mismatch rows are the ones to watch.
2. `C841`/`C842` stop asserting `Bcbc16dfa089a`.
3. Re-run the 300-row quadrant-flip probe: the 6 genuine wrong-entity
   assertions go to 0, and the 293 correct REVIEWs stay REVIEW.
4. Purpose-built regression tests in `tests/test_pipeline.py`, in the style of
   Group G's `_medical_supply_reference_df` — a small fixture registry with a
   right-quadrant decoy and a wrong-quadrant exact-name row.
5. Tier B is expected **flat by construction** and that is not evidence of
   safety — see below.

## The caveat that must travel with this

**Tier B cannot exercise this defect.** Over its 1,605 rows, 1,456 resolve to an
`entity_id` and **0** have a house-number mismatch — because 93% of Tier B is
`registry_derived`, so the entered address *is* the registry address and the
street-level fallback never fires. Zero occurrences, **not** zero exposure. A
flat Tier B on this change means the population is blind to it, and the
scoreboard row must say so rather than claim it as a safety signal.

## Probes used (job-scoped, not in the repo)

`probe_quadflip.py` (the 300-row rate), `probe_housenum.py` (Tier B sweep),
`probe_tierA_housenum.py` (the 34-row Tier A cost). All read-only; none touch an
eval CSV, a scorer, or a metric definition. Re-derivable from this brief.

---

## Attempt 1 — 2026-08-24. **Stopped at a Rule 2 boundary. Not shipped.**

Implemented, measured, and **held back**. The code is preserved on branch
`archive/resolve-5-colocation` (nothing merged, `src/` on the working branch is
untouched). The probe was rebuilt and **is** committed:
`scripts/diagnose_quadrant_flip.py`.

### The briefed discriminator is wrong. It was measured on the wrong population.

This brief claimed name `WRatio ≥ 85` separates 16/16 Tier A patterns from 0/8
wrong assertions. That measurement only ever covered the `address_alternates`
sets. Run against all five Tier A sets, the guard cost **3 rows** —
`C010`, `C122`, `C138`, all expected MEDIUM, all pushed to REVIEW:

| row | entered | resolved to | WRatio |
|---|---|---|---:|
| C010 | `Whole Foods on I street` @ `2200 I St NW` | `WHOLE FOODS MARKET` @ `2201 I ST NW` | 73 |
| C122 | `Trader Joe's 25th NE` @ `1101 25th St NE` | `EAJ 1309 5TH STREET LLC.` @ `1309 5TH ST NE` | **44** |
| C138 | `ร้านกาแฟ Starbucks` @ `1801 Connecticut Ave NW` | `STARBUCKS COFFEE COMPANY` @ `1501 CONNECTICUT AVE NW` | 66 |

**C122 at 44 sits below six of the eight known wrong assertions.** No threshold
orders the two populations. `token_set_ratio` and `partial_ratio` were measured
too and fail the same way. So does numeric distance: `2200`/`2201` (1 apart)
must stay, `609`/`604` (5 apart) and `738`/`732` (6 apart) must move.
`resolution_notes` is `''` on every row in both populations, so there is no path
marker to gate on either. **Four signals refuted.**

### The discriminator that does work — co-location, no threshold

Replace "is the name similar enough" with **"is a better-named business
registered at the number that was actually entered?"** — looking up the entered
house number and street while **ignoring the quadrant**, which is the whole
point, since a wrong quadrant is the commonest way for the row to disagree with
the registry in the first place. It is comparative, not absolute: either someone
at the entered number matches the entered name more closely than the candidate
does, or nobody does. Nothing to tune, nothing to interleave.

`build_address_index` already provides the lookup and is already in scope in
`src/pipeline.py`.

Result: **Tier A 250/251** (45, 44, 21, 90, 50) — C010 and C138 both recovered.

### Why it still did not ship: C122 is pinned twice

C122 is the single remaining failure, and it is frozen in **two** places:

1. `data/synthetic/eval_dirty_cases_2.csv`, category `quadrant_swap_ambiguous`,
   expected MEDIUM.
2. `tests/test_pipeline.py::test_legitimate_fuzzy_matches_unaffected_by_unaccounted_token_guard`
   — a purpose-built regression test from an earlier fix. **1 failed, 455
   passed.**

What the row actually does:

```
entered   Trader Joe's 25th NE   @ 1101 25th St NE
resolved  EAJ 1309 5TH STREET LLC. @ 1309 5TH ST NE   MEDIUM
```

`1101 25TH ST` and `1309 5TH ST` are different streets. They pass
`address_consistency_check` as the same street because `fuzz.ratio("25TH","5TH")`
is **85.7**, just over `_STREET_NAME_MATCH_THRESHOLD = 85`. And the registry
holds `B304c8dad0426 TRADER JOE'S EAST INC. @ 1101 25TH ST NW` — the exact
number and street entered, differing only in quadrant, matching the entered name
at 78 against the labelled answer's 44.

So the co-location guard sends C122 to REVIEW *for the right reason*: the row is
genuinely ambiguous, which is what its own category name says. But the frozen
label says MEDIUM, and **Rule 2 forbids a build session from touching that.**

### The decision required

1. **Revert and close as a negative result.** Zero risk. The measured defect
   rate on the rebuilt probe is low (below), so the cost of not fixing is small.
2. **Authorise a review of C122** — the same path scoreboard row 20 used for
   C028. If C122's MEDIUM survives review, option 1 stands. If it does not, the
   co-location guard lands at 251/251 and closes the defect.

**Not an option: shipping 250/251.** The regression guard exists so that this
does not happen quietly, days before a demo.

### What the rebuilt probe measures

`scripts/diagnose_quadrant_flip.py`, 300 rows, seed 20260823. The original
probe's flip rule was not recorded in this brief; the rebuild uses N↔S, so the
population differs (14,039 quadrant-carrying rows found, against the 13,977
originally reported) and the rate is **not** comparable to the 2.0% above.

| | baseline | with the co-location guard |
|---|---:|---:|
| held at REVIEW (correct) | 295 | 296 |
| asserted a **different** entity | 5 | 4 |

Of the 5 baseline assertions, **3 are registry duplicates**, not resolver errors
— `WALGREENS #15953`, `Eddings Consulting Firm LLC` and `Farmworker Justice`
each have a second, quadrant-less registry row, which is the
`build_reference_from_bbl.py` incremental-merge defect ROADMAP item 3 records,
not this one. A 4th, `BENNING ROAD SHELL @ 3355` → `SHELL BENNING ROAD @ 5010`,
is the same brand at a different location.

**Only one row in 300 is the defect this brief describes**, and the guard caught
it: `MAYA ANGELOU PUBLIC CHARTER SCHOOL @ 5600 EAST CAPITOL ST` →
`Angela Beckham @ 713 EAST CAPITOL ST`, MEDIUM.

That materially changes the cost/benefit. **On the rebuilt population this fix
buys one row in 300 and costs one frozen Tier A row plus one frozen test.**
Recommendation: option 1 unless C122's label is independently in doubt for
reasons of its own — and `fuzz.ratio("25TH","5TH") = 85.7` is a reason of its
own, so it is worth asking, but as its own question, not as a lever for this fix.
