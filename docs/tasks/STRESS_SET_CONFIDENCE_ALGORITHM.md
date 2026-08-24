# The stress set — how the pipeline assigns confidence

Reference for the five-stage confidence path at the output stage. **Decisions,
rulings, and current status live in `STRESS_SET_DECISIONS.md`** — this file is
the algorithm only.

The adjudication sections that used to follow (§3–§8: the 70-row partition, the
six proposed rulings, the projected landing arithmetic) have been removed. They
described a round that is finished; two of their recommendations were not
adopted and the arithmetic is superseded by the measured 126/150.

## 1. The output-stage confidence algorithm

Confidence is not one rule. It is a **name-score band** that four later stages can
move. Reading only the first stage — which is what the label set's own rubric
appears to assume — gets the behaviour wrong.

### Stage 1 — the name band (`src/clean_names.py:341`, `classify_match`)

Scored on `rapidfuzz.fuzz.WRatio` of the entered name against the registry's
18,048 names. **The address is not consulted at all.**

| Condition | Band |
|---|---|
| no candidates | `NO_MATCH` |
| top and 2nd within `TIE_SCORE_GAP` (3) **and** top ≥ 80 | `REVIEW` |
| top ≥ `HIGH_SCORE_THRESHOLD` (92) | `HIGH` |
| top ≥ `MEDIUM_SCORE_THRESHOLD` (80) | `MEDIUM` |
| otherwise | `NO_MATCH` |

Thresholds live in `src/config.py:24-29`.

### Stage 2 — pre-nets that can knock the band down (`src/pipeline.py:210-233`)

Both fire *before* any address rescue and both force `REVIEW`:

- `quadrant_conflict` — the entered quadrant contradicts the matched business's.
  DC reuses street numbers across NW/NE/SE/SW.
- `lacks_distinctive_name_evidence` — the win rests on a generic word only.

### Stage 3 — the address rescue, which **raises** confidence (`src/pipeline.py:235-253`, `src/disambiguate.py:1187`)

Runs only for rows sitting at `REVIEW`/`NO_MATCH` after stage 2. It searches by
address, and `pipeline.py:253` takes its verdict wholesale:

```python
confidence = "HIGH" if matched_number else "MEDIUM"   # disambiguate.py:1187
```

**This is the route the label set's rubric has no counterpart for.** A row whose
name score was too weak or too tied to resolve can come back out at `HIGH`
purely because the house number in the entered address matched. **17 of the 150
rows get their `HIGH` this way** — including all six rows in §4 below, which are
the worst answers in the set.

### Stage 4 — safety nets that can only lower it (`src/pipeline.py:277-342`)

Applied to rows still holding an entity. `address_consistency_check` returns one
of:

| Verdict | Effect |
|---|---|
| `street_name_mismatch` / `suffix_conflict` / `registry_address_unverifiable` | entity dropped → `REVIEW` |
| `house_number_mismatch` (same street, wrong number) | `HIGH` → `MEDIUM` |
| `suite_conflict` (right building, both sides name a unit, units differ) | `HIGH` → `MEDIUM` |
| `ok` | keep, and rewrite the address to the registry's canonical form |

Plus `is_intersection_address` (`HIGH` → `MEDIUM`) and `names_no_street`
(→ `REVIEW`).

### Stage 5 — the floor adjustments (`src/pipeline.py:344-386`)

- An **out-of-district** address (`is_out_of_district` — another state's city,
  no DC quadrant) drops an unresolved row to `NO_MATCH`, clears any vetoed
  `suggested_entity_id`, and **skips the reverse-address fallback entirely**.
- A `NO_MATCH` with a real business registered at the entered address is
  **promoted to `REVIEW`** — "there's now something concrete for a human to weigh".
- A `REVIEW` with no street, no co-located lead and no known brand token drops to
  `NO_MATCH`.

**Superseded 2026-08-24 by docket item 4a (scoreboard row 25).** The
out-of-district net did not exist when this file was written — hence "the two
floor adjustments" — and its ordering matters: it sits *above* the promotion
line, and suppresses it, because two jurisdictions number their streets
independently, so a DC business at the same house number is a coincidence
rather than a lead. It fires on 8 rows (S139–S146) and on nothing else in any
measured corpus.

### What this means in one sentence

> Confidence answers **"how sure am I this is the right registry row"**, where the
> address is corroborating evidence that can both promote (stage 3) and veto
> (stage 4). It does **not** answer "how clean was the input" — and correctly
> normalising a messy address does not cost the row any confidence.

---

## 2. The headline: `MEDIUM` is nearly unreachable

| label ↓ / pipeline → | HIGH | MEDIUM | NO_MATCH | REVIEW | **All** |
|---|---|---|---|---|---|
| **HIGH** | 47 | 0 | 0 | 2 | 49 |
| **MEDIUM** | 38 | 0 | 0 | 4 | 42 |
| **NO_MATCH** | 0 | 1 | 2 | 17 | 20 |
| **REVIEW** | 6 | 0 | 2 | 31 | 39 |
| **All** | 91 | **1** | 4 | 54 | 150 |

**The labels expect 42 `MEDIUM`s. The pipeline emits one.**

There are now **four** routes into `MEDIUM`, and this dataset exercises two of
them once each:

1. name score in `[80, 92)` with a gap ≥ 3 — **fires once**, on S132
2. `house_number_mismatch` demotion from `HIGH` — **never fires**
3. intersection-address cap — **never fires**
4. `suite_conflict` demotion from `HIGH` — **fires once**, on S1009

**Superseded 2026-08-24 by docket item 1 (scoreboard row 24).** Route 4 did not
exist when this file was written: the occupancy identifier was parsed on both
sides and never consulted, so S1009 held the `HIGH` its name band gave it and
the count above read "three routes, one exercised". Routes 2 and 3 are still
unexercised by this set.

**Settled since:** S132 is now labelled `MEDIUM` against
`Bef91ed1ab626` — same name, same street, conflicting house number — and the set
carries exactly two `MEDIUM` rows, S132 and S1009 (entered `Suite 400` against a
registry `STE 300`). Both are genuine contradictions. The v1 quota of 40 `MEDIUM`
rows was the source of most of the set's original disagreements.

That leaves the design question standing on its own: **is a band that fires
twice in 150 realistic rows carrying its weight?** A reviewer who almost never
sees `MEDIUM` cannot use it to triage. See `STRESS_SET_DECISIONS.md` §1.
