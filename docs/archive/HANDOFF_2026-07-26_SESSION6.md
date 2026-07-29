# Handoff: OAG Entity Cleaner — 2026-07-26 (session 6: the codex_3 safe batch)

**This is the current entry point.** It is short by design. Read
`HANDOFF_2026-07-25_SESSION4.md` for what this project is and how it is
architected (unchanged), `HANDOFF_2026-07-25_SESSION5.md` for the reviewer-app
review. This file covers what moved.

Session 6 executed the safe batch from SESSION4 §7 — groups **E, D, G, C** —
in that order. All four landed. No real-complaint-data work was done; that
track is explicitly deferred.

---

## Verified state

| Metric | Value | Change |
|---|---|---|
| Unit tests | **203/203 passing** | +26 |
| eval_dirty_cases_1 | 44/45 | unchanged |
| eval_dirty_cases_2 | 45/45 | unchanged |
| eval_dirty_cases_3 | 21/21 | unchanged |
| adversarial codex_4 (50-row) | **46/50** | **+3** (was 43) |
| adversarial codex_3 (90-row) | **84/90** | **+9** (was 75) |

**12 rows newly passing, 0 regressions.** Verification was a *per-row* snapshot
of every decision column across all five evals, captured before the first change
and re-diffed after each group — not just the headline counts, which can stay
flat while individual rows swap outcomes. 13 rows changed in total; the 13th
(C678) stayed passing and improved incidentally (it now records
`suggested_entity_id=D00838` with `resolution_notes=suffix_conflict` instead of
vetoing silently, so the reviewer gets a named business to judge).

Snapshot script used: `scratchpad/snapshot_evals.py` (not committed to the repo —
recreate it if you want the same gate; it is ~40 lines around
`scripts.eval_against_labels.evaluate`).

---

## What was fixed

### Group E — `usaddress` mistags DC's single-compass-letter streets

`parse_address("650 E St NW")` raised `RepeatedLabelError`: usaddress reads the
lone "E" as a directional, which collides with the real "NW" quadrant, and
returns **no StreetName**. That silently disabled a safety net —
`address_consistency_check` returns `"ok"` when the entered side has no street
name, on the sound reasoning that a vague address can't *contradict* a name
match. A mis-parsed *precise* address got the same free pass.

Whether it fires depends on the house number, not just the letter ("1200 N St
NW" parses, "650 N St NW" does not), so it was never a fixed set of addresses to
special-case. **Measured: 24 of the 333 single-compass-letter registry rows lost
their street name this way — 19% of every parse failure in the file.**

**Fix:** `_recover_lettered_street` + `_merge_tagged` in `clean_addresses.py`.
The repair is structural, not a lookup: a directional token sitting *before* the
street type, with no StreetName anywhere, cannot be a directional — a genuine
leading directional is tagged `StreetNamePreDirectional` (verified: "1200 N
Capitol St NW" parses correctly), and no address has a street type but no street
name. Audited over the full registry: 24 rows recovered, **zero misfires**, and
real pre-directionals untouched.

Fixed C618, and C713 in codex_4 — a row no handoff had diagnosed.

### Group D — cross-street proximity, and landmark-only addresses

Two distinct deficiencies, deliberately given two different verdicts:

1. **Address names a street but no confirmable house number** ("H Street NE near
   14th"). `is_intersection_address` had `at 3rd` but not `near 14th`. Extended
   the existing trailing-number regex to `(?:at|near)`. Verified as safe as the
   existing signal: of 18,048 registry addresses, **zero contain "AT" and zero
   contain "NEAR"**. Caps HIGH→MEDIUM. Fixed C659.
2. **Address names no street at all** ("Union Market near 5th and Neal"). New
   `names_no_street()` predicate → REVIEW, applied to MEDIUM as well as HIGH,
   because the deficiency is in the evidence rather than the degree of it. This
   is the deterministic twin of the existing `registry_address_unverifiable`
   branch, which already refuses to resolve on name alone when it is the
   *registry* address that won't parse. Fixed C684, C630, C723.

**C630 was a group F row** (`§7: "Do not do — Group F… Defer past Wednesday"`).
It came along free, because tightening reaches it from the opposite direction
from the cross-street *scoring* §7 warned about. Group F itself is still not
built and still deferred.

Careful boundaries, each verified against a labeled row:
- `"by"` is **not** in the proximity pattern. C141 `"N St NW by 6th St"` is a
  labeled *resolve-confidently* row, which is what the pre-existing
  `test_is_intersection_address_false_cases` was protecting. That test stands
  unmodified.
- A proximity word beside a real house number is incidental and must not fire —
  C101 `"near 3100 14th St NW"` and C130 are labeled HIGH.
- `names_no_street` requires no street-*type* token anywhere in the raw text,
  which is what excludes `"N St NW by 6th St"`: usaddress can't tag it, but it
  plainly names streets. It is a vague address, not a landmark.
- An empty address is deliberately excluded. Naming no location is a different
  situation from naming one that can't be checked.

### Group G — rarity can't tell a rare brand from a rare category

`is_distinctive_phrase` rescued "MEDICAL SUPPLY" as brand evidence because the
pair co-occurs in only 9 registry names, under `GENERIC_TOKEN_MIN_ROWS = 15` —
the exact "Smoke Shop" case its own docstring warned about but could not solve,
calling it "a semantic call."

**It is not semantic; it is derivable from the registry.** Of the 9 names sharing
MEDICAL + SUPPLY, 8 put their own distinguishing word in front (ANACOSTIA,
BRIGHTSTAR, LENOX, NEW HAMPSHIRE…). Of the 2 names sharing COMPASS + COFFEE,
neither does — they are "Compass Coffee" and "Compass Coffee LLC", one business
spelled two ways. So: **count how many distinct brands qualify the phrase with a
non-generic word of their own; two or more means the phrase belongs to none of
them.** Measured separation on the real registry: MEDICAL SUPPLY 4, SMOKE SHOP 2,
AUTO REPAIR 4, MARKET DELI 11, CONSULTING GROUP 42, against 0 for COMPASS COFFEE,
GEORGETOWN CUPCAKE, SHAW'S TAVERN.

Why the bare category mattered here: **1231 Marion Barry Ave SE hosts 36
registrations** — it is a shared incubator, and one of them is
`B14566 "Emergency Medical Supplies and Training"`. So the phrase rescue's whole
safety argument ("the address independently confirms the match") was false for
this row. The address confirms nothing.

**There are now two named predicates, not a flag:**
- `is_sole_brand_phrase(tokens, name_index, doc_freq)` — rarity **plus** the
  category test. Licenses a *resolution*; used by `_distinctive_overlap`'s
  phrase rescue.
- `is_distinctive_phrase(tokens, name_index)` — rarity only, original semantics
  restored. Used by `references_known_brand`, whose job is telling a real
  reference from junk ("asdfghjkl"). A complainant who typed a bare category
  named no single business but did **not** type junk, and must stay REVIEW.

That split is load-bearing, and it was found by audit rather than by the evals:
with the category test applied to the junk filter too, address-less **"Howard
University" returned NO_MATCH** — bucketed with "🍕 the best 🍕". No labeled row
covers it, so no eval caught it. Verified fixed: Howard and Georgetown University
are REVIEW again, junk is still NO_MATCH.

Fixed C675 and C749 — **and C674**, the finding SESSION4 §6 "flagged hardest":
the same entity failing in *both* directions, unreachable by its real name and
reachable by the bare category. One change resolved both directions, and it
needed **no `SUPPLY`/`SUPPLIES` stemming**. That stemming fix, which earlier
handoffs recommend and §6 warned would trade one failure for another, is now
**unnecessary — do not build it.**

### Group C — two same-brand candidates at one address

`Grubb's Pharmacy of DC, Inc.` (D00838) and `GRUBB'S CARE PHARMACY` (B13584) are
both registered at 326 East Capitol St NE. Both clear the brand filter, both
score identically on address, so the tie check gave up → REVIEW.

**Fix:** `_name_leads_candidate` breaks the tie only when exactly one tied
candidate has the entered name as the **leading** words of its registered name.
Two or none, and the row stays ambiguous — which is the answer that branch
already gave.

**Anchoring at the start is the whole fix, and it was learned the hard way.** The
first version accepted any contiguous interior run and it *cost a regression*:
C306 "Busboys and Poets" @ 1390 V St NW resolved HIGH to
`TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE` — a different
organization's bookstore inside the restaurant, at the restaurant's own address —
over `BUSBOYS AND POETS-14 & V`. A registered name leads with its own identity;
anything prepended belongs to somebody else. With the prefix anchor, C306 is
correctly ambiguous again and all three target rows still resolve.

Note for the record: **group C is the one item in the batch that is a loosening,
not a tightening**, contrary to §7's framing of the batch as uniformly
tightening. It unlocks resolutions, which is why the C306 regression was possible
at all. The eval gate is what caught it.

Fixed C676, C677, C680.

---

## Files touched

| File | Change |
|---|---|
| `src/clean_addresses.py` | `_recover_lettered_street`, `_merge_tagged`; `_INTERSECTION_AT_RE` → `_INTERSECTION_CROSS_STREET_RE` (adds `near`); new `names_no_street` |
| `src/clean_names.py` | new `is_sole_brand_phrase` + `_qualifying_brand_count`; `is_distinctive_phrase` restored to rarity-only |
| `src/disambiguate.py` | `_apostrophe_folded`, `_name_leads_candidate`; prefix tie-break in `disambiguate_by_address`; phrase rescue now calls `is_sole_brand_phrase` |
| `src/pipeline.py` | landmark-address safety net (`resolution_notes="address_names_no_street"`) |
| `scripts/diagnose_generic_phrases.py` | audits `is_sole_brand_phrase` (the resolution path) |
| `tests/test_clean_addresses.py` | +11 |
| `tests/test_clean_names.py` | +4 |
| `tests/test_disambiguate.py` | +6 |
| `tests/test_pipeline.py` | +5 |

---

## What is still open

1. **Real complaint data (~2026-07-29)** — still the #1 blocker. The user
   explicitly deferred all ingestion prep this session ("don't worry about real
   data yet"), so encoding fallback and column mapping are **not** started and
   should not be until asked. Measured for whenever it resumes: throughput
   ~0.28s/row; no `encoding=` on either complaints-file read (`app.py:186`,
   `src/pipeline.py:403`); no column mapping anywhere, and a realistic cp1252
   agency export raises `UnicodeDecodeError` and yields headers
   `['Complaint ID', 'Business Name', 'Street Address']` — missing both required
   columns.
2. **The 6 remaining codex_3 failures are exactly groups A and B**, the next two
   items in SESSION4 §7:
   - **Group A** (C666, C667, C669) — `RIGGS` and `WASHINGTON` are both in
     `DC_NEIGHBORHOOD_WORDS`, so `is_distinctive_phrase` refuses phrase-rescue
     when *every* token is a neighborhood word, even on a 100% exact self-match.
     §7 says: narrow exact-whole-string exception only; do **not** loosen
     `DC_NEIGHBORHOOD_WORDS` generally.
   - **Group B** (C631, C682, C686) — OCR substitution is applied only to
     `AddressNumber`, never `StreetName`. §7 approves extending it to
     street-name tokens (C631 `2LST`/`21ST`, C682 `STH`/`5TH`) and **forbids**
     lowering the 85 street-name threshold for C686 (`MONORE`/`MONROE` at 83.3).
3. **Group F** (cross-street proximity scoring) — still unbuilt, still deferred.
   Note that C630 and C674, both listed under F/G in §6, are now fixed without
   it, so F is worth **re-scoping before building**: it may be smaller than §6
   assumed.
4. **Embedding layer stays frozen** (SESSION4 §5).
5. **Handoff consolidation still owed.** This file makes seven. It delegates
   rather than restates, but seven partially-superseding documents is the same
   project drag §7.4 named.

## Landmines added this session

- **`is_distinctive_phrase` and `is_sole_brand_phrase` are not
  interchangeable.** Using the strict one in `references_known_brand` sends real
  institutions to NO_MATCH, and **no eval row catches it.** If you touch either,
  hand-check `references_known_brand("Howard University")` → True.
- **A name-shape tie-break must anchor at the start of the registered name.** An
  interior match resolves to a tenant-inside-a-tenant at the host's address. See
  C306.
- **Verify with a per-row snapshot, not the eval headline counts.** Group C
  looked like +3 on the totals while silently costing C306.
