# RESOLVE-6 re-measured — 2026-09-04

**Status: CLOSED on arrival — negative result confirmed. No `src/` change.**

RESOLVE-6 closed the ordinal-street collision on 2026-08-24. This re-runs it on
today's code and answers the question that reopened it, which was not about
ordinals at all: whether the collision threatens the **landlord and
property-management lane** the project is moving toward.

It does not. RESOLVE-6's decision stands, unchanged and for a stronger reason.

## Why it was reopened

Two things changed after RESOLVE-6 closed, and both looked like grounds to
revisit it.

`C122`'s label was corrected to blank/`REVIEW` on 2026-08-27
(`TASK_C122_governance_decision.md`), so the frozen row RESOLVE-6 declined to
disturb no longer holds the old MEDIUM. The Rule 2 wall is gone.

The forward population also changed. RentRegistry work (`TASK_RR1`) brings in
19,936 rental registrations, of which **5,728 (28.7%) sit on a numbered
street** — against 4,425 of 18,048 (24.5%) in `dc_businesses.csv`. Exposure to
the collision class rises, not falls, as the work moves to housing.

## What was measured

`scripts/diagnose_ordinal_guard.py`, added by this note, applies RESOLVE-6's
own candidate fix by monkeypatch and reports all four numbers below. Seed
20260823, 300 rows, the same construction `scripts/diagnose_ordinal_collision.py`
uses. Read-only; no eval surface, scorer, or label was touched.

**1. The governed surfaces are indifferent to the guard.**

| surface | rows | decision movements |
|---|---:|---:|
| `eval_dirty_cases_1` | 45 | 0 |
| `eval_dirty_cases_2` | 45 | **0** (C122 moves note only) |
| `eval_dirty_cases_3` | 21 | 0 |
| `adversarial_cases_codex_3_address_alternates` | 90 | 0 |
| `cluster_labels_v1` (Tier B) | 1,605 | **0** |

C122 is the single row that moves at all, and it moves from `REVIEW` to
`REVIEW`: only `resolution_notes` changes, `stronger_exact_challenger` →
`street_name_mismatch`. Tier A holds at 201/201. Per RESOLVE-6's own warning
this proves nothing on its own — one exposed row in Tier A and zero in Tier B
cannot measure a 3,692-row population.

**2. The cost RESOLVE-6 inferred is real, and larger than it estimated.**
RESOLVE-6 reasoned that the guard "would convert those 295 correct resolutions
into REVIEW." Run end to end, it converts **291 of 300**:

| | correct entity | held | wrong entity |
|---|---:|---:|---:|
| shipped | 295 (98.3%) | 5 (1.7%) | 0 |
| + ordinal guard | **4 (1.3%)** | 296 (98.7%) | 0 |

**3. The landlord shape, which RESOLVE-6 could not test.**
`build_reference_from_bbl.py` drops 36,999 `Housing: Residential/Transient`
licences, so a residential complaint has **no correct registry answer at all**
— main already reasons from this at `src/pipeline.py:518-522`. Removing the 300
true entities from the reference reproduces that shape. Here the guard looks
like a large win:

| | asserted a wrong entity |
|---|---:|
| shipped | 41 (13.7%) |
| + ordinal guard | 6 (2.0%) |

**4. The control refutes it.** Same 300 rows, same absent answers, address left
**verbatim** — no ordinal swap, so no collision is available:

| | asserted a wrong entity |
|---|---:|
| shipped, address verbatim | **47 (15.7%)** |

The collision produces *fewer* wrong assertions than no collision at all. All
of the 13.7% is explained by the correct answer being absent, none of it by the
street matcher. The guard's apparent 41 → 6 gain is generic suppression of
resolution, the same blunt effect that costs 291 correct rows in measurement 2,
and not a fix for anything.

## What is genuinely new, and worth carrying forward

**C122's current outcome is contingent on one registry row.** The challenger
gate (`TASK_ROW_REGISTRY_CHALLENGER_DEMOTION.md`, 2026-08-27) earns C122's
blank/`REVIEW` only because `B304c8dad0426 TRADER JOE'S EAST INC. @ 1101 25TH
ST NW` exists with exact name overlap at the entered number. Drop that single
row from a copy of the registry and shipped code asserts the old wrong answer
again:

```
full registry          -> (blank) / REVIEW   stronger_exact_challenger
competitor removed     -> B251170df4f17 / MEDIUM   EAJ 1309 5TH STREET LLC. @ 1309 5TH ST NE
```

The label is correct and the gate is doing real work, but the street collision
underneath is untouched, and the gate needs a competitor to fire. Nothing here
argues for the ordinal guard — measurements 2 and 4 refuse it — so this is
recorded as a property of the current design, not a defect with a fix attached.

**The two gates cover disjoint populations.** `find_stronger_assignment_challenger`
proceeds only when `_base_street_relation` returns `"none"`
(`src/disambiguate.py:590`), and that helper compares canonicalized street
names with `!=`, no fuzz. So the challenger gate cannot reach a same-street,
wrong-number row — which is the entire RESOLVE-5 population. The two are not
alternatives to each other and neither substitutes for the other.

## Decision

**RESOLVE-6 stands. Do not apply the guard, and do not move
`_STREET_NAME_MATCH_THRESHOLD`.** The threshold still sits on the cliff
RESOLVE-6 recorded — all 56 ordinal pairs at exactly 85.7 — and that warning
is unchanged: any future change to it needs both population probes run before
and after, not a Tier A/B pass.

`archive/resolve-5-colocation` stays archived on its own merits, which this
work did not disturb: its discriminator is co-location, and scoreboard row 28
already ruled co-location inadmissible as grounds for review for exactly the
residential population driving the question.

pytest **595 passed** and Tier A **201/201** on the tree that produced these
numbers. No `src/` change; the only addition is the diagnostic.
