# TASK RESOLVE-5 — a wrong quadrant lets a *different* business win

**Status:** briefed 2026-08-23, not started. Measurement complete; no code changed.
**Owner:** open.
**Cost of not doing it:** ~2% of wrong-quadrant entries assert a wrong `entity_id`.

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
