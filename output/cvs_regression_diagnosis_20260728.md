# CVS regression diagnosis — 2026-07-28

Diagnoses the six rows flagged in `EVAL.md` Block 4 / Row 6 notes as
"residual gap, traced but not fixed": `C002`, `C003`, `C036`, `C037`, `C107`,
`C131` — all real CVS locations that resolved `HIGH` at `EVAL.md` row 4 and
now resolve `REVIEW`.

Produced by `scripts/diagnose_cvs_regression.py` (read-only instrumentation;
no production file modified). Full run transcript referenced throughout is
reproducible with:

```
PYTHONPATH=. .venv/bin/python scripts/diagnose_cvs_regression.py
```

## Executive finding

**6/6 cases reproduced with a single shared, directly-observed cause.**
`.venv/bin/python -m pytest -q` — **230 passed**, unaffected (this diagnosis
made no code change).

For all six complaints, `disambiguate_by_address()` (`src/disambiguate.py`)
is the call that decides the outcome, and in every case it returns `None`
(still-ambiguous) for the same structural reason: the current registry
(`data/reference/dc_businesses.csv`, 18,048 rows) carries **two separate
`B#####` rows for the same physical CVS premise**, one for each of the two
addresses these complaints target:

| Address | Row A | Row B |
|---|---|---|
| `5013 CONNECTICUT AVE NW 23062A` | `Bc21643d5557e` "CVS/PHARMACY #2104" (business_type: Public Health Food Establish) | `Bd2eda04e9525` "CVS #2104" (business_type: General Business) — **expected entity** for C002/C036/C107/C131 |
| `661 PENNSYLVANIA AVE SE` | `Bfcc0473e7b66` "CVS#1338" (business_type: Public Health Food Establish) — **expected entity** for C003/C037 | `Baf6d3e21d9a7` "CVS/pharmacy #1338" (business_type: Public Health Pharma) |

Both rows at each address score a **perfect, identical 100.0** on
`disambiguate_by_address`'s address comparison (`fuzz.token_set_ratio`),
so the function's tie-break (`ADDRESS_TIE_GAP = 5`, `src/config.py`) engages.
The tie-break tries to pick a winner via `_name_leads_candidate`, which
requires the entered name's tokens to be an **exact ordered prefix** of a
candidate's tokens. Neither duplicate satisfies that for any of the six
complaint phrasings (see per-case detail below), so the tie-break resolves
zero candidates, `disambiguate_by_address` returns `None`, and the row stays
at `REVIEW`. This is the single decisive call in all six traces — confirmed
directly from the instrumented run, not inferred from reading the source.

**Is a code change justified?** The mechanism is clear and consistent across
all six cases, but whether the *fix* belongs in `disambiguate_by_address`'s
tie-break, in registry de-duplication, or is left alone is a design
decision (bounded by "up to three potential fixes," §Potential fixes below)
outside this diagnosis's scope. What is established here is narrower: the
regression is not caused by `GENERIC_TOKEN_MIN_ROWS`, not by
`compute_corpus_generic_tokens`, and not by anything the 2026-07-27/28
sessions changed in `src/clustering.py` or `src/config.py` — see
§Ruled out.

## Section 1 — Evaluation reproduced exactly; isolated == batch confirmed

`scripts/diagnose_cvs_regression.py` calls
`scripts.eval_against_labels.evaluate()` unmodified over the full
`eval_dirty_cases_1.csv` / `eval_dirty_cases_2.csv` files (the batch path),
then calls `src.pipeline.process_complaints()` directly on a single-row
DataFrame carrying only the three columns `evaluate()` itself slices out
(`complaint_id`, `entered_business_name`, `entered_address`) — matching its
input preparation exactly.

**Result: 6/6 rows, isolated single-row execution reproduces the batch
result exactly** (`entity_id`, `confidence`, `resolution_notes`,
`suggested_entity_id`, `suggested_name`, `suggested_address` all match).

One implementation note, not a pipeline discrepancy: the first run flagged
all six rows as mismatched on `entity_id`, because `evaluate()`'s
`DataFrame.merge()` coerces an object column of Python `None` to float
`NaN`, while `process_complaints()` itself always emits `None`. Comparing
`str(nan) != str(None)` is a false positive from the diagnostic script's own
naive comparison, not a real behavioral difference — fixed in the script
(both sides normalized through `pd.isna()` before comparing) before this
report was written. Confirmed CONFIRMED FACT, not a finding about the
pipeline: no other column ever differed, with or without that fix.

## Section 2 — Candidate evidence

**All 47 registry rows whose normalized name contains the token `CVS`** are
enumerated in the script's Section 2 output (47 rows, spanning entity_ids
`B633193fe568b` … `B352037661302`, one `DISTRICT OF COLUMBIA CVS PHARMACY
LLC`). Full list in the run transcript.

For every one of the six cases, the **expected CVS entity is absent from
the top-10 raw WRatio ranking entirely** — excluded by retrieval, not by
any later guardrail. Every top-10 slot in all six cases scores exactly
`85.5` (a tie across dozens of unrelated candidates) or, for C003/C037,
`90.0` for an unrelated business named "EASTERN". Measured directly (`fuzz.WRatio` on
`normalize_name(lookup_name)` vs. `normalize_name(expected_registered_name)`),
the expected entity's own score is also `85.5` in all six cases — it is
simply one of a very large tied cohort at that score, and `fuzzy_match`'s
`process.extract(..., limit=N)` cuts the list at N candidates before any
guardrail runs. The pipeline's own call (`process_complaints`,
`top_n=NUM_ALTERNATES=3`) sees only the top 3, so in practice the expected
CVS entity is retrieval-excluded well before the 10-candidate diagnostic
depth used here, let alone the pipeline's real top-3.

This establishes: **the primary name-only WRatio path never had a chance to
find the correct CVS row for any of these six complaints** — the entire
weight of resolving them falls on `disambiguate_by_address`, which is
exactly where Section 3 shows the tie occurs.

C003/C037 additionally rank an unrelated business, **"EASTERN"**
(`Ba1a90c903414`, 1700 East Capitol St NE), at `90.0` — the single highest
score either case's ranking produces — ahead of every CVS candidate. This
comes from `classify_match` picking "EASTERN" at `MEDIUM` confidence before
any address evidence is consulted; see Section 3.

## Section 3 — Guardrail trace (captured live, not reconstructed)

`src/pipeline.py` calls `conflicts_with_entered_address`,
`lacks_distinctive_name_evidence`, `disambiguate_by_address`,
`address_consistency_check`, `find_colocated_businesses`, and
`references_known_brand`. `src/disambiguate.py` internally calls
`_distinctive_overlap` (once per registry row inside
`disambiguate_by_address`'s Step 1 — 18,048 calls per case) and
`_name_leads_candidate` (only for the tied candidates in Step 2). All were
wrapped with a recording pass-through inside the diagnostic script and
restored immediately after each row; no return value or argument was ever
altered. The sequence numbers below are the real call order for the actual
isolated run, per case.

**C002 / C036 / C107 / C131** (name variants of "CVS ... Connecticut", all
targeting `Bd2eda04e9525` @ 5013 Connecticut Ave NW):

- `classify_match` (not separately instrumented; visible in Section 2) never
  reaches a name-only decision — top score ties below `MEDIUM_SCORE_THRESHOLD`'s
  gap requirement, or the top pick isn't the CVS row at all, so the row enters
  `disambiguate_by_address` at `REVIEW` with `entity_id=None` already.
- `_distinctive_overlap`: 18,048 calls per case; 47–50 return
  `has_distinctive=True` for C002/C036/C107/C131 (the 47 CVS-brand rows plus
  a small number of incidental token collisions). These **supply evidence**
  (which rows even qualify as brand candidates) but do not by themselves
  decide anything.
- `fuzz.token_set_ratio` (address scoring): scores every brand candidate's
  street line against the entered street line. The two duplicate CVS rows at
  5013 Connecticut Ave NW both score **100.0**, tied exactly; next-best
  (5550/2601/4309 Connecticut Ave NW, other real CVS locations) score `~87.8–91.3`,
  correctly below.
- `_name_leads_candidate` called exactly twice, once per tied candidate — both
  return `False`. Example, C002: entered `"CVS Connecticut Ave"` (tokens
  `CVS`, `CONNECTICUT`, `AVE`) vs. candidate `"CVS/PHARMACY #2104"` (tokens
  `CVS`, `PHARMACY`, `2104`) — not an ordered-prefix match; vs. candidate
  `"CVS #2104"` (tokens `CVS`, `2104`) — entered has more tokens than the
  candidate, so `_name_leads_candidate` returns `False` immediately by
  construction (`len(entered) > len(candidate)`).
- `disambiguate_by_address` returns `None`. **This is the decisive call** —
  the first (and only) point in the trace whose return value determines the
  row stays unresolved.
- `find_colocated_businesses` then runs (address-lead fallback for the
  review queue) and correctly surfaces `Bc21643d5557e` "CVS/PHARMACY #2104"
  as a lead — evidence for a human reviewer, not an automated decision.

**C003 / C037** ("CVS ... Eastern Market", targeting `Bfcc0473e7b66` @ 661
Pennsylvania Ave SE) — one extra guardrail fires first:

- `classify_match` picks `Ba1a90c903414` "EASTERN" at `MEDIUM` (score 90.0,
  Section 2) — a wrong candidate, coincidentally sharing only "Eastern" with
  the input's "Eastern Market" reference. (`_distinctive_overlap`: 18,048
  calls, 79 return `has_distinctive=True` for both C003 and C037 — a wider
  brand-candidate pool than the Connecticut Ave cases, since "MARKET" and
  "EASTERN" separately qualify several more registry rows as candidates.)
- `conflicts_with_entered_address` returns `True` (call #1 in both traces):
  "EASTERN" is registered at 1700 East Capitol St **NE**; the complaint's
  entered address is **SE**. This safety net correctly vetoes the wrong pick
  — resolution_notes becomes `quadrant_conflict`, entity_id resets to `None`,
  confidence resets to `REVIEW`.
- Control then reaches `disambiguate_by_address`, which hits the **same
  100.0/100.0 tie** between `Bfcc0473e7b66` "CVS#1338" and `Baf6d3e21d9a7`
  "CVS/pharmacy #1338" at the identical 661 Pennsylvania Ave SE address, and
  the same `_name_leads_candidate` failure (entered `"CVS by Eastern
  Market"` / `"CVS near Eastern Market"` matches neither `"CVS#1338"` nor
  `"CVS/pharmacy #1338"` as an ordered prefix). `disambiguate_by_address`
  returns `None` — again the decisive call.

So `conflicts_with_entered_address` is a real, correctly-firing guardrail in
C003/C037, but it is not what leaves those two rows at `REVIEW` — it only
removes a wrong candidate that a different, unrelated retrieval problem
(WRatio ranking "EASTERN" above any CVS row) introduced. The reason C003/C037
don't then recover is the identical tie-break failure the other four cases
hit directly.

## Section 4 — Address comparison

For all six cases, entered-address parsing and standardization behave
correctly and are not the source of the failure:

| Case | Raw entered_address | Standardized | Expected CVS address_line1 |
|---|---|---|---|
| C002 | `5013 Conn Ave NW` | `5013 CONNECTICUT AVE NW, WASHINGTON, DC` | `5013 CONNECTICUT AVE NW 23062A` |
| C036 | `5013 Connecticut Ave NW` | `5013 CONNECTICUT AVE NW, WASHINGTON, DC` | `5013 CONNECTICUT AVE NW 23062A` |
| C107 | `5013 Connecticut Ave NW` | `5013 CONNECTICUT AVE NW, WASHINGTON, DC` | `5013 CONNECTICUT AVE NW 23062A` |
| C131 | `5013 Connecticut Ave NW` | `5013 CONNECTICUT AVE NW, WASHINGTON, DC` | `5013 CONNECTICUT AVE NW 23062A` |
| C003 | `661 Penn Ave SE` | `661 PENNSYLVANIA AVE SE, WASHINGTON, DC` | `661 PENNSYLVANIA AVE SE` |
| C037 | `661 Pennsylvania Ave SE` | `661 PENNSYLVANIA AVE SE, WASHINGTON, DC` | `661 PENNSYLVANIA AVE SE` |

Street number, street name, suffix, quadrant, city, and state all match the
expected CVS location in every case — the abbreviation ("Conn"/"Penn") and
missing-ZIP cases are both handled correctly by `parse_address`/
`standardize_address` and by `fuzz.token_set_ratio`'s 100.0 score against the
expected row.

**The decisive mismatch is none of street number / street name / suffix /
quadrant / ZIP / city-state / missing field.** Every one of those checks
passes cleanly against the expected CVS row. The actual failure is that a
**second, competing CVS-brand registry row shares the identical
address_line1** as the expected row (see table in Executive finding), so
address evidence alone cannot separate them — `disambiguate_by_address`
reaches its 100.0/100.0 tie specifically because both candidates are
address-identical, not because either is address-wrong. The tie-break that
exists for exactly this situation (`_name_leads_candidate`) then fails
because neither duplicate's registered name (`"CVS/PHARMACY #NNNN"` vs.
`"CVS #NNNN"` / `"CVS#NNNN"` vs. `"CVS/pharmacy #NNNN"`) is an exact ordered
token-prefix of any of the six complaint phrasings tested.

## Per-case: confirmed facts vs. hypotheses

**Confirmed facts (all six cases), from the instrumented run:**
- Isolated single-row execution reproduces the batch evaluation exactly (§1).
- The expected CVS entity is outside the top-10 raw WRatio ranking in all
  six cases, and outside the pipeline's actual top-3 (§2).
- `disambiguate_by_address` is the single call whose return value
  (`None`) determines the final `REVIEW` outcome in all six cases (§3).
- In all six cases, exactly two CVS-brand registry rows share the identical
  `address_line1` as the expected entity, both scoring 100.0 on address
  comparison, with a $0$-point gap (`ADDRESS_TIE_GAP = 5`) between them (§3, §4).
- `_name_leads_candidate` returns `False` for both tied candidates in all
  six cases, so the tie is never broken (§3).
- For C003/C037 specifically: `conflicts_with_entered_address` correctly
  vetoes an unrelated wrong candidate ("EASTERN") before the same tie-break
  failure occurs (§3).
- These two duplicate-row pairs are present in the **current** 18,048-row
  registry and were also present, each duplicated exactly twice more (4
  total rows per address), in the pre-revert 57,516-row backup
  (`data/reference/dc_businesses_with_housing_2026-07-28.csv`). The row-6
  revert's `drop_duplicates()` pass correctly collapsed the exact-duplicate
  copies (4 → 2 per address) but the 2 remaining rows per address were never
  byte-identical to each other (different `entity_id`, different
  `registered_name` spelling, different `business_type`), so dedup does not
  and should not touch them.
- Both rows in every duplicate pair carry a `B#####` entity_id — i.e. both
  came from the BBL source (`scripts/build_reference_from_bbl.py`), not from
  a BBL/DSLBD collision. Per `data/reference/SOURCE.md`, that script's own
  duplicate-avoidance logic only checks a new BBL row against existing
  `D#####` (DSLBD) rows, not against other `B#####` rows — so nothing in the
  build script would have prevented two BBL license records for the same
  physical CVS (a "General Business" license and a separate "Public Health
  Food Establish"/"Public Health Pharma" license) from both becoming
  registry rows.

**Hypotheses (cannot be confirmed with what's available in this
repository):**
- Whether the *original* pre-item-3 18,048-row registry (the one row 4's
  `HIGH` results were measured against, snapshotted 2026-07-22) already
  contained both duplicate rows per address, or whether only one of the pair
  existed then. No byte-for-byte copy of that original file survives
  anywhere in the repo (confirmed absent from `data/reference/`,
  `data/raw/`, `docs/archive/`, `output/` — this matches what Row 6's own
  notes in `EVAL.md` already recorded when reverting the registry size).
  If only one row existed at row 4, the regression is a genuine
  registry-content change introduced during the item-3 rebuild and not fully
  undone by the item-3/4 revert's surgical filter+dedup. If both rows
  already existed at row 4, then row 4's `HIGH` result must be explained by
  something else that changed in `src/disambiguate.py` or
  `src/config.py`'s `ADDRESS_TIE_GAP`/`_name_leads_candidate` behavior
  between row 4 and now — this diagnosis did not attempt to date those
  functions (no version history exists in this repo; it is not a git
  repository) and takes no position on which scenario is true.
- Whether the BBL source data genuinely reflects two separate, currently
  active DC business licenses for one physical CVS storefront (plausible —
  a pharmacy commonly holds both a general retail license and a separate
  health/pharmacy license) or whether one of the two `business_type` /
  `registered_name` variants is itself stale/erroneous data upstream in DC's
  Basic Business License export. Not verifiable from this repository.

## Ruled out

Directly checked and eliminated as causes of these six rows' regression:
- **`GENERIC_TOKEN_MIN_ROWS` (`src/config.py`, currently 15).**
  `token_document_frequency(reference_df)['CVS']` = 4 (distinct
  numeric-stripped name shapes), `is_generic_token('CVS', doc_freq)` =
  `False` — far below the floor, consistent with the re-measurement already
  recorded in `EVAL.md` Row 6 notes. `lacks_distinctive_name_evidence` never
  fires against a CVS candidate in any of the six traces.
- **`compute_corpus_generic_tokens` (`src/clustering.py`).** Not on the
  execution path at all — `eval_against_labels.evaluate()` calls
  `process_complaints()` directly, the row-level path, not
  `process_complaints_clustered()`.
- **Address parsing/standardization** (`src/clean_addresses.py`). Confirmed
  correct for all six entered addresses against their expected CVS row (§4).

## Potential fixes (not implemented, not tested — evaluate before acting)

1. **Extend `_name_leads_candidate`'s tie-break in `disambiguate_by_address`
   with a fallback rule for a tied pair that shares the same store-number
   token** (e.g. both candidate names, numeric-token-stripped, reduce to the
   same brand — "CVS" — and the entered name also contains only that
   brand's tokens plus filler/street words). This targets exactly the
   pattern seen in all six cases without weakening the tie-break for
   genuinely different businesses at a shared address.
2. **De-duplicate the registry at build time** in
   `scripts/build_reference_from_bbl.py`: when two `B#####` candidate rows
   would share the same normalized, store-number-stripped brand token and
   the same `address_line1`, collapse them to one row (or keep both but mark
   them as known-duplicates disambiguation can special-case). Changes what
   ships in `dc_businesses.csv`, not pipeline logic — would need re-running
   against `data/raw/DC_Basic_Business_Licenses.csv` and a fresh full Tier
   A/B verification per `EVAL.md`'s standard.
3. **Widen `ADDRESS_TIE_GAP` handling to consult `business_type`** when two
   tied candidates are otherwise brand-identical (e.g. prefer a "General
   Business" license row over a "Public Health ..." row, or vice versa, as a
   documented convention) — narrower than option 1, but relies on a
   registry field the pipeline doesn't currently use for disambiguation at
   all, so it would need its own evaluation against cases where that
   heuristic might be wrong.

## Completion

Commands run:
```
PYTHONPATH=. .venv/bin/python scripts/diagnose_cvs_regression.py
PYTHONPATH=. .venv/bin/python -m pytest -q
```
- Diagnostic script: exit 0, all six cases traced, 0 batch-vs-isolated
  discrepancies after the comparison-logic fix described in §1.
- Full test suite: **230 passed**, 0 failed (matches the count already on
  record in `EVAL.md` — this diagnosis changed no production code, so no
  change was expected).
- Only `scripts/diagnose_cvs_regression.py` and this report
  (`output/cvs_regression_diagnosis_20260728.md`) were created. No existing
  file was modified; `EVAL.md`, `ROADMAP.md`, other documentation, and the
  test suite were left untouched per the task's constraints.

**Limitations:**
- The "original pre-item-3 registry" comparison in §Per-case hypotheses
  could not be made — no byte-for-byte copy of that file exists anywhere in
  the repository (confirmed by search, and consistent with `EVAL.md` Row 6's
  own note that none existed at the time of the revert either).
- This diagnosis covers only the six named complaint rows. It does not
  claim these are the only rows in the five Tier A eval sets affected by the
  same duplicate-registry-row/tie-break mechanism — a broader sweep for
  other brands with multiple BBL license rows at one address was out of
  scope for this task and was not run.
- No fix was implemented or tested, per the task's constraints; §Potential
  fixes is deliberately unevaluated design input, not a recommendation
  ranked by preference.
