# What remains after item 4b, in the order it should be done

> **Status correction, 2026-08-27.** The core cleanup docket is closed.
> Scoreboard row 31 moved all six P1 rows (`S1013 S1014 S1015 S1017 S1025
> S1026`) from `HIGH` with an assigned entity to `REVIEW` with no entity,
> improving stress-set agreement from 143/150 to **149/150**. `S149` is the
> sole remaining disagreement and row 29 records why it has no safe pipeline
> lever. The ordering below is retained as historical decision context; it is
> no longer a live cleanup queue. The next measured implementation candidate
> is **RESOLVE-7 variant C only**, after its inherited measurements are
> reverified through the real pipeline.

**Authored:** 2026-08-26. **Verified against:** the working tree carrying the
item 4b remainder (scoreboard row 27, not yet appended — see §5).
**Supersedes the ordering in** `SEQUENCING_2026-08-24_remaining_fixes.md` (in this closed folder) **for
the stress-set docket only**; that note's own queue (§4 below) is unchanged and
is not superseded.

Everything called "measured" here was run against this working tree. Nothing
under `data/`, `scripts/eval_*` or `EVAL.md` was written by the measurement.

---

## 0. Baseline, verified today

| Check | Result |
|---|---|
| Tier A, four suites | **201/201** (45, 45, 21, 90) |
| `pytest -q` | **488 passed** (one expected `ApprovedMappingLoadWarning`) |
| Stress set agreement | **140/150** — was 137 before this change |

Item 4b is **closed**: S131, S133 and S137 all move REVIEW → NO_MATCH, and they
are the only three rows that move across all 486 rows of all eight corpora.

---

## 1. The docket, what is left

| item | rows | status |
|---|---|---|
| 1 — `suite_conflict` | S1009 | **done**, row 24 |
| 4a — out-of-district | S139–S146 (8) | **done**, row 25 |
| 4b — residential rental | S135 (row 26), S131 S133 S137 (row 27) | **done** |
| 4c — junk | S147 (row 26) | **closed 2026-08-27, row 29** — S149 is unreachable through the brand gate; see the correction under "2nd" |
| 2 / P1 — dense-building rescue | S1013 S1014 S1015 S1017 S1025 S1026 (6) | **done 2026-08-27, row 31** |
| 3 / Q3 — co-located promotion | S134 S136 S138 (3) | **done 2026-08-26, row 28** (this table predates it) |

**10 disagreements left**, down from 24 at landing.
*(Corrected 2026-08-27 after row 31: **one disagreement remains**, measured —
stress agreement is 149/150. P1's six rows are closed; `S149` remains a known
disagreement with no safe pipeline lever, as recorded in row 29.)*

---

## 2. The order, and why this order

### 1st — item 3 / Q3, the co-located promotion (3 rows)

> **Corrected 2026-08-26, after measurement.** Two claims below were wrong and
> are struck here rather than silently edited. See
> `HANDOFF_2026-08-26_item3_q3.md` §1–§2, which supersedes this
> ranking's *reasoning* (the ranking itself still holds).

~~`src/pipeline.py`, the `if confidence == "NO_MATCH": confidence = "REVIEW"`
line inside the reverse-address fallback.~~ **That line fires on 0 of 486 rows.**
The real lever is the junk floor's `not address_lead` conjunct, which is what
blocks the demotion once the fallback has set a lead.

~~It needs no adjudication, only measurement.~~ **It needed adjudication, and the
owner gave it on 2026-08-26 — principle (b), the registry-eligibility reading;
see the handoff §2.** The
owner's ruling — "A different business at the entered address is not evidence
that it is the intended subject" — governs *any* co-located business, and taken
at that scope Tier A refuses it: dropping `not address_lead` outright moves 30
of 486 rows and ~13 labelled Tier A rows. The narrowing that does work gates on
row 27's residential-rental vocabulary, which is a different criterion from the
ruling's. Item 3 must decide which reading stands before it can cite the ruling.

**Why first, unchanged.** It is still the smallest remaining item with a
pre-measured candidate (3 rows, Tier A 201/201) and still the last item standing
between the stress set and a clean residential-rental story: S134 and S138 carry
exactly the vocabulary row 27 just taught the pipeline to read. The two items
are adjacent, and item 3 is the smaller half.

**The narrowing that is already half-built.** Keep the *lead* (it never sets
`entity_id`, and it is genuinely useful) and withhold the *promotion* unless the
entered name shares distinctive evidence with a co-located business.
`references_known_brand` is already imported at this stage and already computes
close to that question — and row 27 has just given it a scope exception that
applies here for the same reason it applied at the floor.

**Measure before touching.** The promotion serves a real case (`Lincoln's Waffle
Shop` @ `504 10th St NW` → `Lincoln House Restaurant`) and **Tier B clustering
may lean on it**. Run Tier A *and* Tier B before and after, and state Tier B's
number either way.

**Acceptance:** 3 rows → NO_MATCH, `address_registered_businesses` still
populated; Tier A 201/201; Tier B unmoved; pytest green.
**Delegable:** the measurement yes, the change no.

### 2nd — item 4c remainder, S149 (1 row)

> [!IMPORTANT]
> **Correction, 2026-08-27 — this item is CLOSED as a measured negative result
> (scoreboard row 29). Do not build the fix prescribed below; it was measured
> and it does not work.** The original text is preserved beneath for the record.
>
> Three of this section's claims were re-measured against all 486 rows of all
> eight corpora, with `references_known_brand` ablated arm by arm:
>
> 1. **"A floor *under* signal 1 … is the obvious shape."** Measured inert.
>    `doc_freq >= 3`: **0 of 486 rows move, S149 stays REVIEW.** `doc_freq >= 4`:
>    **1 row moves (`S112`, not the target), S149 stays REVIEW.** Tier A is
>    **201/201 in both**. The reason no floor value works is that the floor only
>    gates signal 1, and **signal 3 holds S149 independently** — fuzzy-distinctive
>    overlap against the surfaced candidates `Navarro Online` and
>    `A Seller of Purple`. Deleting signal 1 outright — the limit case of any
>    floor — still leaves S149 at REVIEW.
> 2. **"its brand gate holds on INTERNET (3), ONLINE (2), SELLER (1), RANDOM (1)
>    — genuinely rare tokens, not tokens made rare by a scope filter."** The
>    frequencies are right and the inference from them is wrong. A frequency
>    floor cannot read *why* a token is rare, and these interleave exactly with
>    the brands the gate exists to protect: `INTERNET` 3 = `SAFEWAY` 3 · `CAVA` 3
>    · `MEZZE` 3 · `GRUBB'S` 3; `ONLINE` 2 = `WOODNER` 2 · `CHIPOTLE` 2 ·
>    `WALGREENS` 2; `SELLER` 1 · `RANDOM` 1 = `MAKETTO` 1. This is the same
>    refusal `STRESS_SET_CONFIDENCE_ALGORITHM.md` already recorded for the 4b
>    rows ("Document frequency ranks the category words above the brands the gate
>    protects. No threshold separates them"); S149's exemption from that table
>    does not survive measurement.
> 3. **The acceptance criterion is unreachable, not merely unmet.** Moving S149
>    through the brand gate costs **12 Tier A rows** — ablating signals 1 and 3
>    together is the only thing that reaches it, and Tier A falls **201 → 189**
>    (`C009 C043 C045 C121 C123 C124 C132 C133 C135 C310 C318 C609`). "S149 →
>    NO_MATCH **and** Tier A 201/201" cannot both hold.
>
> **The trap this item set, recorded because it nearly worked.** A session that
> built the prescribed floor and ran only the acceptance gate would have seen
> **Tier A 201/201 — green** — and shipped a change that does nothing to its own
> target row. Green Tier A was never evidence the fix worked here; it was
> evidence the fix never fired.
>
> **Also measured, not previously recorded:** signal 2 (the distinctive
> multi-word phrase arm) moves **0 of 486 rows** when ablated. It is inert on the
> present corpora, notwithstanding the docstring's "none alone is enough."
>
> **What remains open:** the *labels* still disagree with the pipeline on S149
> (stress-set agreement is 143/150 with S149 among the 7). Nothing in the brand
> gate can close it. See row 29 for why the address-side alternative
> (`states_no_premises`) was considered and refused.

`Random Internet Online Seller` @ `Online Purchase / No Physical Premise`.

**Why second.** One row, and the cause is now precisely known rather than
guessed. Row 26 established that its sibling S150 lands NO_MATCH for a *different*
reason than assumed (the name band returns NO_MATCH at `top_score` 72.0; it
never reaches the floor), so the S149/S150 difference is the name band, not the
floor. Row 27 establishes that S149 is **not** the same cause as 4b: its brand
gate holds on INTERNET (3), ONLINE (2), SELLER (1), RANDOM (1) — genuinely rare
tokens, not tokens made rare by a scope filter. So the scope lever does not
reach it and must not be stretched to.

**What it actually needs.** `references_known_brand`'s signal 1 fires on any
registry token with `doc_freq` ≥ 1 that clears the generic floor, which means a
`doc_freq`-1 token is treated as brand evidence. `STRESS_SET_CONFIDENCE_ALGORITHM.md`
already records this as latent on S148 and S150 too. A floor *under* signal 1 —
a token seen in exactly one registry name is a coincidence, not a brand — is the
obvious shape, and it is a `GENERIC_TOKEN_MIN_ROWS`-style constant, so it is
measurable the same way. **Do not build it without sweeping all eight corpora
plus Tier A**: this is the same distinctiveness machinery stages 2 and 3
consume.

**Acceptance:** S149 → NO_MATCH; S148/S150 unmoved; Tier A 201/201.
**Delegable:** no.

### 3rd — item 2 / P1, the dense-building rescue (6 rows)

The largest remaining block, and the only one aimed at the **dangerous** error
direction: `Velora Consulting Group` @ 1629 K St NW resolving to `Velora Care
Inc` @ 1629 K ST NW. Stage 3's `matched_number` rescue identifies a *building*,
not a *tenant*.

**Why third rather than first, despite being the biggest.** It touches the only
stage that *raises* confidence, on a path all 201 Tier A rows run through — the
widest blast radius left. Both items above are strictly narrower and both
sharpen the evidence this one needs. It also overlaps the multi-tenant premises
item in the other queue (§4), and whoever plans it should read
`RESEARCH_MULTI_TENANT_PREMISES_AND_SUBTENANT_RESOLUTION.md` first rather than
re-deriving it.

**Two traps already identified.** `_MIN_IDENTITY_TOKENS = 2` means a
single-token registered name can never satisfy `_is_exact_name_identity`, so
check for a one-token HIGH-expected row at a dense address before relying on it
(S1007 `JGLC` is one-token but reaches HIGH through stage 1, not the rescue —
confirm that still holds rather than assuming). And the density threshold is a
**guard against firing everywhere**, not the mechanism; do not let it become a
building-size test.

**Acceptance:** the 6 rows → REVIEW; S1022/S1023 stay HIGH; S1016/S1018 stay
REVIEW; Tier A 201/201.
**Delegable:** the measurement yes, the fix no.

### 4th — the `alt_*` reviewer-bucket leak (0 label rows, real reviewer cost)

**New finding, recorded here rather than silently fixed, and it is now the third
row to hit it.** A row this pipeline has decided is `NO_MATCH` can still land in
the reviewer's **`choose`** bucket, because `named_alternates` reads the `alt_*`
columns independently of `confidence`:

| row | source | bucket | alternate offered |
|---|---|---|---|
| S140, S144 | row 25 (out-of-district) | `choose` | a DC business, on a Virginia/Maryland address |
| S133 | row 27 (residential rental) | `choose` | `T-MOBILE LEASING`, on a tenancy complaint |

S131, S135, S137 and S147 all reach `discard` correctly; S133 does not, because
its alternate shares the distinctive token LEASING and so survives
`named_alternates`' evidence filter.

**State this plainly in row 27: the S133 instance is one this change created,
not one it merely observed.** Before the scope exception, S133 sat at REVIEW,
where an offered alternate is the point. Demoting it to NO_MATCH is what turned
`T-MOBILE LEASING` into an alternate offered on a row the pipeline has declared
un-reviewable. The demotion is still right — the label agrees, and the corpus
diff moved nothing else — but it is a cost the change added, and row 27 should
own it in the same sentence it claims the three rows.

**Why it is its own item and not a rider on any of the above.** The floor
already clears `suggested_entity_id` when it fires (row 26) precisely to stop
this happening through the `confirm` bucket. `alt_*` is the same damage through
a parallel channel — but fixing it moves rows belonging to **three** scoreboard
rows at once (25, 26, 27), which is exactly the bundling `HANDOFF_2026-08-24.md`
§7 forbids. Small, self-contained, and cheap once it has its own row.

**Likely shape:** `classify_row` should not offer alternates on a row whose
confidence is `NO_MATCH` — the pipeline has already said there is nothing to
choose between. Verify against `app.py`, the only non-test consumer.

### Not scheduled — ID renumbering and `EVAL_CSV_SPEC` conversion

Deferred at landing and still correctly deferred. Must carry a `source_case_id`
column so existing analyses stay joinable. Note the stress set still cannot be
scored by `scripts/eval_against_labels.py` at all — it ships
`case_id, entered_name, expected_confidence, category` where the scorer requires
`complaint_id, entered_business_name, expected_outcome, test_category`. **The
schema fix is mechanical and delegable; it is the relabelling that is not.**

---

## 3. What must not be done, and why — carried forward, still true

| item | reason |
|---|---|
| `TASK_REFACTOR` as written | Measured at **246/251** on the pre-consolidation suite, breaking C631, C682, C686, C724, C750. Its premise (OAG intake is typed, not scanned) is sound and its conclusion does not follow: `2lst`, `Sth`, `Monore` are keyboard corruptions as much as glyph ones. |
| RESOLVE-8 corridor chains | Arithmetic wrong in three ways *and* its stated expected values are wrong, so an agent that makes the code match the tests still ships a two-block range. Derive the letter→block table empirically from the registry; do not repair it from the formula. |
| Continuous Soft-TF-IDF | Rewrites `lacks_distinctive_name_evidence`, the guard RESOLVE-1 repaired and the one row 27 works beside. ROADMAP item 4 already closed the calibration question with measured document frequencies. |
| Tier C relabelling | Rule 2. An agent authoring labels its own reasoning is then scored against is what Rule 2 exists to prevent. |
| RESOLVE-7 τ=0 half (L≤4) | Refuted by RESOLVE-6: 295/300 correct today, 0 wrong assertions; τ=0 converts those into REVIEW. Only **variant C** is live. |
| UI Phase 2/3 | A React/FastAPI rewrite of a working Streamlit app is not a fix. Phase 1 polish is separable. |
| `C122` as a lever | `ROADMAP.md`, in terms: not to be reached for by any future fix. |

**The pattern worth re-naming, because row 27 is the first item to escape it:**
corridor chains, Soft-TF-IDF and τ=0 all push the pipeline to resolve more or
veto more by *tuning a score*, and this project holds two closed negative results
(RESOLVE-5, RESOLVE-6) from that reflex — plus five refused routes in row 26.
Row 27 moved three rows that six score-tuning attempts could not, by giving the
pipeline a fact it did not have. Prefer a missing fact over a moved threshold.

---

## 4. The other queue — `SEQUENCING_2026-08-24_remaining_fixes.md`

Not superseded, and it interleaves with §2 rather than queueing behind it. In
its own order:

1. ~~**`TASK_GOVERNANCE_purge_documentation_contradictions`**~~ — **CLOSED
   2026-08-27. The brief no longer exists**: the 2026-08-27 housekeeping commit
   (`1db99c6`) did its work directly, reconciling the stale baselines into
   `ROADMAP.md`, `docs/CODEMAP.md`, `AUTOPSY_2026-07-26.md` and `README.md`, and
   the brief itself was discarded in the same audit. Do not go looking for the
   file. (Its own acceptance gate is doubly stale now — it said 488 passed; the
   current baseline is **514 passed, Tier A 201/201**.)
2. ~~**RESOLVE-7 variant C only**~~ — **BUILT 2026-08-27.** Shipped as
   `clean_addresses.is_single_edit_short_street`, called from the existing
   repair site in `disambiguate.address_consistency_check`. Measured on the
   shipped tree over 300 registry-derived cases (seed `20260824`): typo'd-street
   recovery **158 → 299**, a gain of **141 rows, every one of them L=5–6**;
   **0 wrong entities** in any column; **0 of 486** corpus rows moved; Tier A
   **201/201**; pytest **497 → 510**, all additive. The `fuzz.ratio` fallbacks
   were left untouched, as this note required.

   Two claims in the line above did not survive the build and are struck rather
   than edited away. **"298/300" was never reproducible** — it counted L=7 rows
   that already recover at baseline (a single substitution scores 85.7, over the
   85 threshold); see scoreboard row 35 and §3.4's dated corrections.
   **"Keep `is_single_transposition` (it still covers L≥8)" is true as code and
   false as a reason** — a transposition preserves length and costs `fuzz.ratio`
   two characters out of 2*L, so at L≥8 it scores 87.5 or better and the ratio
   path already accepts it. Measured by deleting the branch: **0 of 486 rows
   move, Tier A 201/201.** It is now inert on the present corpora. It was kept
   regardless, and the code comment says why — but nothing should cite it as
   load-bearing.
3. ~~**Multi-tenant premises probe**~~ — **CLOSED 2026-08-27, scoreboard row
   38.** The population probe found 2,491 multi-business premise groups and 0
   wrong assertions in 600 density-stratified outcomes. The shipped tie-break
   is limited to duplicate rows with the same normalized registered name; the
   broad different-business variant was measured and refused after it moved
   frozen Tier A row `C124` in the wrong direction. See
   `TASK_MULTITENANT_reviewer_rank_tie_break.md`.
4. RESOLVE-8 rework, then continuous Soft-TF-IDF — both blocked above.

~~**Suggested interleave.**~~ **Spent, 2026-08-27.** Every item it sequenced is
now closed: `TASK_GOVERNANCE` (item 1 above), §2's item 3/Q3 (scoreboard row 28)
and RESOLVE-7 variant C (item 2 above). What is left in this queue is item 3,
the multi-tenant premises probe, which scoreboard row 38 now closes.

**The one loose thread the variant C build did not chase.** In the 300-case
probe, five L=7 rows resolve to the correct entity with a *typo'd* street but
hold at `REVIEW` with the **correct** one. Present at baseline, unchanged by
variant C, mechanism untraced and none asserted. It is a latent oddity in the
REVIEW-path address fallback and wants its own read-only probe and its own
scoreboard row. It was deliberately not bundled into the variant C build.

> **Status correction, 2026-08-27:** this is no longer loose. Scoreboard row 37
> traced the five rows to duplicate registry identities at the same address;
> row 38 then shipped the same-normalized-name categorical tie-break. The
> broader different-business version remained refused after moving C124.

---

## 5. Governance, unfinished

**Scoreboard row 27 for the item 4b remainder is not appended.** `EVAL.md` is a
protected path: appending needs `OAG_EVAL_EDIT_AUTHORISED=1` **and** the owner's
authorisation recorded in the row itself, per rows 23, 25 and 26. The code,
tests and this note are complete and green without it; Rule 1 is satisfied by
the run, not by the write.

The row, when it is written, must **reconcile with row 26** rather than
re-litigate it. Row 26 recorded S131/S133/S137 as measured-unbuildable in a
committed, owner-authorised row. What changed is new evidence, not a change of
mind: the brand gate's rarity signal is computed over a population the registry
*truncated*, so the rarity of APARTMENTS/LEASING/RENTALS is the scope filter's
shadow. Row 26's five refusals all still stand; only route (e)'s conclusion
narrows, and only for rows that resolved to nothing. Row 26 corrected the
handoff's own guard analysis in the same idiom.

**Two costs the row must state, not just the three rows gained.**

1. **One measured false negative.** The 160-row degraded-name probe over every
   registry row carrying this vocabulary leaves 158 untouched. The other two are
   the same registry row, GWC DISTRICT RESIDENTIAL LLC, whose recorded address
   is the unusable string `0 NW`. Entered verbatim it is held at REVIEW by the
   exact-identity guard; entered degraded it is not, and it moves to NO_MATCH.
   Accepted, and pinned by `test_residential_rental_scope_does_not_override_an_exact_registry_identity`
   so it cannot be rediscovered as a surprise. The registry cannot corroborate
   an address it records as `0 NW` for any entered name at all.
2. **One reviewer-bucket instance added**, S133 — see §2's 4th item.

The eight-corpus per-row diff, the clustered-path run, the three guard
ablations, that probe and the refuted frequency-derivation are all recorded in
`docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` §1 and in the code comments at
`src/config.py` `RESIDENTIAL_RENTAL_WORDS` and `src/pipeline.py`'s stage-5 floor.
