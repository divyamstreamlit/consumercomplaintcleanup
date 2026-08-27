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

### Stage 5 — the floor adjustments (`src/pipeline.py:340-510`)

- An **out-of-district** address (`is_out_of_district` — another state's city,
  no DC quadrant) drops an unresolved row to `NO_MATCH`, clears any vetoed
  `suggested_entity_id`, and **skips the reverse-address fallback entirely**.
- A `NO_MATCH` with a real business registered at the entered address is
  **promoted to `REVIEW`** — "there's now something concrete for a human to weigh".
- A `REVIEW` whose address yielded nothing, with no co-located lead, no exact
  registry name identity and no known brand token, drops to `NO_MATCH` and has
  its vetoed `suggested_entity_id` and note cleared with it.

**Superseded 2026-08-24 by docket item 4a (scoreboard row 25).** The
out-of-district net did not exist when this file was written — hence "the two
floor adjustments" — and its ordering matters: it sits *above* the promotion
line, and suppresses it, because two jurisdictions number their streets
independently, so a DC business at the same house number is a coincidence
rather than a lead. It fires on 8 rows (S139–S146) and on nothing else in any
measured corpus.

**Amended 2026-08-24 by docket item 4b (scoreboard row 26).** The junk floor's
address gate read "no street at all" until row 26, which was wider than the
rationale its own comment gave: it named the partial address ("13th St NW") as
the case to protect, but blocked on *any* street. It now blocks only on a
partial address — a street with no house number, which
`find_colocated_businesses` refuses by design, so its silence is not evidence.
The two guards that make the widening safe are each *uniquely* load-bearing,
measured by ablating one at a time: dropping the partial-address guard costs
C143 and C313 (Tier A 201 → 199); dropping the exact-name-identity guard costs
C668 and C670 (201 → 199); dropping both costs all four (201 → 197). Net effect
across all 486 rows of all eight corpora: **3 rows**, all REVIEW → NO_MATCH —
S135, S147, and `sample_complaints` #39 ("XYZ Consulting Nonexistent",
"123 Fake St NW"). Tier A unchanged at 201/201.

**The floor also now clears the candidate it vetoes.** Left attached,
`review.classify_row` reads the named entity and files the row under *confirm*
— the cheapest, most actionable reviewer bucket — on the strength of a match
this branch just called junk, and `review.explain_row` renders the note as "The
name matches a registered business", the exact claim being withdrawn. Measured
on S135: `confirm` with them, `discard` without.

**Amended 2026-08-26 by the item 4b remainder (scoreboard row 27).** The floor's
"no known brand token" conjunct now carries a scope exception: vocabulary that
names the *excluded* category is not brand evidence.
`references_known_brand` asks whether the registry uses a distinctive word from
the entered name, and for a residential rental complaint it answers yes for the
wrong reason — APARTMENTS appears in 8 registry names, LEASING in 5, RENTALS in
6, and they are that rare only because the registry dropped the 36,999
`Housing: Residential`/`Housing: Transient` licences that use them. Rarity
produced by the scope filter is not distinctiveness.
`src/clean_names.names_residential_rental` is the pipeline-side statement of
that boundary. Net effect across all 486 rows of all eight corpora: **3 rows**,
all REVIEW → NO_MATCH — S131, S133, S137. Tier A unchanged at 201/201; the
clustered path (`process_complaints_clustered`) moves the same three and no
members. Three guards keep it narrow and each was ablated one at a time,
failing exactly its own test and no other: `not address_lead` (which is what
keeps this clear of item 3/Q3 — S134/S136/S138 carry the same vocabulary and
keep their leads), the exact-name-identity guard, and the enclosing
`entity_id is None`.

**Amended 2026-08-26 by docket item 3/Q3 (scoreboard row 28).** The parenthesis
just above — that `not address_lead` "keeps this clear of item 3/Q3" because
S134/S136/S138 "carry the same vocabulary and keep their leads" — was true when
written and is **false as of row 28**. Item 3 took the decision row 27 deferred.
The owner ruled that a co-located business is a legitimate lead *except* where
the complaint's subject belongs to a category the registry deliberately
excludes, in which case it cannot possibly be the subject: the BBL builder
drops every `Housing: Residential`/`Housing: Transient` licence, so a
residential-rental complaint has no correct registry answer and any co-located
hit is guaranteed wrong rather than merely unproven. The floor's conjunct is now
`not address_lead or names_residential_rental(row.entered_business_name)`, and
S134/S136/S138 move REVIEW → NO_MATCH **while keeping
`address_registered_businesses`** — the promotion is withheld, the lead
survives. The guard itself is not weakened and is still load-bearing: the
literal reading of the ruling, dropping `not address_lead` outright, is closed
by Tier A — 30 of 486 rows move and Tier A falls 201 → ~188. What changed is
which test pins it. The test named above was **assertion-inverted, deliberately**,
and renamed `test_residential_rental_scope_reaches_a_row_with_a_colocated_lead`;
the conjunct's ablation evidence moved to
`test_a_non_residential_colocated_lead_still_holds_the_junk_floor_off`, which
pins Tier A `C311` *Lincoln's Waffle Shop* @ `504 10th St NW` at REVIEW with
*LINCOLN HOUSE RESTAURANT* in its lead column.

### Why items 4b/4c stop here — S131, S133, S137, S149

> ⚠️ **Superseded for S131, S133 and S137 by scoreboard row 27 (2026-08-26).**
> The diagnosis below is correct and its five refusals still stand — every one
> of them was an attempt to *tune a score*, and the closing sentence names the
> way out: give the pipeline the registry's scope. Row 27 did exactly that.
> `src/config.py` `RESIDENTIAL_RENTAL_WORDS` and `src/clean_names.py`
> `names_residential_rental` state the excluded category on the pipeline side,
> mirroring the `EXCLUDED_SUBTYPES` filter in
> `scripts/build_reference_from_bbl.py`; the stage-5 junk floor stops counting
> that vocabulary as brand evidence. Route (e) below — "the vocabulary is not
> the signal, because S132 is MEDIUM" — is the one that needed correcting, and
> the correction is narrow: **S132 resolves**, so it never reaches the floor.
> The vocabulary is unusable as a signal on a row that matched something and
> usable on a row that matched nothing, and the floor only ever speaks about
> the second kind.
>
> One further attempt was measured and refused, and is recorded here so it is
> not retried: **deriving the vocabulary from the excluded population's own
> document frequency**. The 36,999 excluded rows are overwhelmingly individual
> landlords and revocable trusts, so their token frequencies rank first names
> far above the category words — MICHAEL 267 · TRUST 515 · CHRISTOPHER 150 vs
> APARTMENTS 148 · RENTAL 116 · RESIDENTIAL 34. Any excluded-vs-included ratio
> that reaches APARTMENTS also admits ~1,000 first-name tokens. That is route
> (a)'s failure reappearing in a different population, and it is why
> `RESIDENTIAL_RENTAL_WORDS` is a declared set rather than a derived one.
>
> **What the exception costs, measured.** Across all eight corpora (486 rows)
> exactly three rows move — S131, S133, S137, all REVIEW → NO_MATCH — and the
> clustered path moves the same three and propagates nothing onto members. The
> false-negative side was probed separately: all 80 registry rows carrying this
> vocabulary, replayed as complaints verbatim *and* with the last token dropped,
> 160 rows. 158 are untouched. The other two are one registry row, GWC DISTRICT
> RESIDENTIAL LLC, whose recorded address is the unusable string `0 NW` — the D2
> shape. Verbatim, the exact-identity guard holds it at REVIEW; degraded, it is
> not held and moves to NO_MATCH. That is the single false negative the exception
> creates. It is accepted and pinned by a test, on the ground that the registry
> cannot corroborate an address it records as `0 NW` for any entered name.
>
> **S149 is not superseded.** It is item 4c and a different cause: its brand
> gate holds on INTERNET/ONLINE/SELLER/RANDOM, which are genuinely rare rather
> than rare-by-exclusion. Everything below still applies to it.
>
> **Correction, 2026-08-27 (scoreboard row 29).** The second sentence is wrong,
> and it is the sentence that sent item 4c after a fix that cannot work. S149 is
> **not** exempt from the table below — it is the table's clearest case. A
> document-frequency floor cannot read *why* a token is rare, and these tokens
> interleave with the protected brands rather than sitting below them:
> `INTERNET` 3 = `SAFEWAY` 3 · `CAVA` 3 · `MEZZE` 3 · `GRUBB'S` 3; `ONLINE` 2 =
> `WOODNER` 2 · `CHIPOTLE` 2 · `WALGREENS` 2; `SELLER` 1 · `RANDOM` 1 =
> `MAKETTO` 1. "No threshold separates them" applies here verbatim.
>
> Measured across all 486 rows of all eight corpora, ablating the gate arm by
> arm: a floor at `doc_freq >= 3` moves **0 rows**; at `>= 4` it moves **1 row**
> (`S112`, not the target); **S149 stays REVIEW in both, and Tier A stays
> 201/201 in both.** The cause is that the floor gates only signal 1, while
> **signal 3 holds S149 independently** (fuzzy-distinctive overlap with
> `Navarro Online` and `A Seller of Purple`). Removing signals 1 and 3 together
> is the only thing that moves it, and that costs **12 Tier A rows** (201 → 189).
>
> So the row below this correction should read: **S149 — same cause as the other
> four, not a different one. Not reachable by any discriminator the pipeline
> has.** The four-row count in the paragraph that follows is therefore **five**.
>
> **One more arm measured while here:** ablating signal 2 (the distinctive
> multi-word phrase) moves **0 of 486 rows**. It is inert on the present corpora.

Four of the six rows the docket grouped under 4b/4c are **not reachable by any
discriminator the pipeline has**, and this is recorded so the next session does
not re-derive it. All four are held at `REVIEW` by `references_known_brand`,
and every way of relaxing it was measured and refused:

| approach | why it fails |
|---|---|
| Lower the brand gate's distinctiveness bar | Document frequency ranks the category words **above** the brands the gate protects: APARTMENTS 8 · RENTALS 6 · LEASING 5 vs STARBUCKS 5 · CVS 4 · SAFEWAY 3 · WOODNER 2. No threshold separates them. |
| Require the brand token to appear in a surfaced candidate | S133's LEASING is in "T-MOBILE LEASING", S137's RENTALS is in "Hegens Rentals" — it reaches neither, and it destroys signal 1's stated purpose (the CVS case exists precisely because the real rows are buried below the cutoff). |
| Key on the candidate-tie shape (top 85.5, gap 0.0) | C143 and C313 have the identical signature and are labelled REVIEW. Not a discriminator. |
| Treat a residential unit designator as out-of-scope | Clean in the labelled corpus (APT: 3/3 NO_MATCH; UNIT rejected because S1078 is a labelled HIGH) but **refuted by the registry**: 758 of 18,048 rows (4.2%) are businesses registered at an APT address — "NBA Office Products, 2121 1ST STREET SW, Apt. 340". Home-based business is a large legitimate category. |
| Treat rental vocabulary as a NO_MATCH signal | S132 "Woodner Apartments Tenant Mgmt" is labelled **MEDIUM** and resolves correctly. The vocabulary is not the signal. |

The underlying reason: these rows are labelled `NO_MATCH` because residential
rental housing is excluded from the registry by a documented scope decision
(`src/config.py` — ROADMAP item 3, "rebuild the registry with rental housing",
dropped 2026-08-15). **The pipeline holds no representation of that scope.**
From inside it, "absent because the registry excludes the category" and "absent
because the fuzzy scorer buried the real row" present identical evidence — and
C143/C313 are the second case, scored REVIEW on purpose. Closing these four
requires giving the pipeline the registry's scope, not tuning a score.

Recorded in passing, not fixed: `references_known_brand` also returns True for
S148 "Invalid Nonexistent Biz 123" and S150 "Fake Web Merchant Anonymous" —
signal 1 fires on doc_freq-1 tokens (BIZ 1, INVALID 1, MERCHANT 1, WEB 2). Both
rows are correct today because the name band (72.0 < 80) catches them before
the floor. Latent, harmless.

### What this means in one sentence

> Confidence answers **"how sure am I this is the right registry row"**, where the
> address is corroborating evidence that can both promote (stage 3) and veto
> (stage 4). It does **not** answer "how clean was the input" — and correctly
> normalising a messy address does not cost the row any confidence.

---

## 2. The headline: `MEDIUM` is nearly unreachable

> ⚠️ **This table and the claim under it are stale — noticed 2026-08-24 while
> measuring docket item 4b (scoreboard row 26), NOT fixed here.** The label
> totals below (49 HIGH / 42 MEDIUM / 20 NO_MATCH / 39 REVIEW) belong to a
> label set that no longer exists. `data/synthetic/eval_stress_cases_v1_150.csv`,
> which landed later at commit `4683138`, holds **88 HIGH / 2 MEDIUM /
> 21 NO_MATCH / 39 REVIEW**. So "the labels expect 42 `MEDIUM`s" is false of
> the current labels — they expect two, and the pipeline now emits exactly
> those two. The measured matrix as of row 26 is:
>
> | label ↓ / pipeline → | HIGH | MEDIUM | NO_MATCH | REVIEW | **All** |
> |---|---|---|---|---|---|
> | **HIGH** | 88 | 0 | 0 | 0 | 88 |
> | **MEDIUM** | 0 | 2 | 0 | 0 | 2 |
> | **NO_MATCH** | 0 | 0 | 14 | 7 | 21 |
> | **REVIEW** | 6 | 0 | 0 | 33 | 39 |
> | **All** | 94 | 2 | 14 | 40 | 150 |
>
> Everything in this section below the old table reasons *from* the old table.
> Re-deriving that argument against the current labels is its own task and was
> deliberately not attempted inside a resolution item — the section is left
> intact rather than half-rewritten. **Do not quote the old numbers.**

| label ↓ / pipeline → | HIGH | MEDIUM | NO_MATCH | REVIEW | **All** |
|---|---|---|---|---|---|
| **HIGH** | 47 | 0 | 0 | 2 | 49 |
| **MEDIUM** | 38 | 0 | 0 | 4 | 42 |
| **NO_MATCH** | 0 | 1 | 2 | 17 | 20 |
| **REVIEW** | 6 | 0 | 2 | 31 | 39 |
| **All** | 91 | **1** | 4 | 54 | 150 |

**The labels expect 42 `MEDIUM`s. The pipeline emits one.** *(stale — see the
warning above)*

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
