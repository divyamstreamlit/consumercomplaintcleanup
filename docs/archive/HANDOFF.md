# Handoff: OAG Entity Cleaner — Foursquare API Integration Session (2026-07-24)

This file is for a **fresh session with no prior context**. Read this fully before
touching anything. It supersedes all previous HANDOFF.md versions in this repo.

> ## ⚠️ START WITH `HANDOFF_2026-07-25.md` INSTEAD
>
> That file is the current entry point and supersedes this one. This document
> remains accurate as **history for sessions 1–2** and is still the best source
> for the Foursquare design rationale and its hard-won API lessons — but its
> "current status" and "next steps" sections are out of date.
>
> Net 2 (local embedding search) was built after this file was written. Open
> Decision #4 below ("Net 2 out of scope") is superseded.

---

## What this project is

A tool that standardizes messy business names/addresses in DC Office of the Attorney
General consumer-complaint data against the real DC business registry (~18,048 rows),
so case data is consistent and searchable. Not a git repo.

**Key files:**
- `src/clean_names.py` — name normalization + rapidfuzz WRatio fuzzy matching
- `src/clean_addresses.py` — address parsing (usaddress) + standardization; OCR-digit
  correction and intersection/cross-street handling (this session)
- `src/disambiguate.py` — address-assisted disambiguation, reverse-address lookup,
  safety nets (quadrant, generic-word, address-consistency), suffix-conflict rule,
  possessive/phrase-rescue matching, unique-colocation fallback
- `src/api_resolve.py` — **new this session**: Foursquare Places API fallback (Net 1)
- `src/pipeline.py` — orchestrator; `process_complaints()` is the main deterministic
  entry point; `enhance_with_api()` is the new opt-in Foursquare post-processing pass
- `src/config.py` — thresholds and constants
- `app.py` — Streamlit tester UI (does **not** yet have a Foursquare toggle — see
  Open Decisions)
- `data/reference/dc_businesses.csv` — real DC registry (source of truth; never modify)
- `.env` — holds `FOURSQUARE_API_KEY` (gitignored; created this session, currently
  populated with a live key — see Security note below)
- `tests/` — 128 unit tests. `data/synthetic/eval_dirty_cases_{1,2,3}.csv` — core eval
  sets. All eval CSVs now live under `data/synthetic/` (moved from the repo root
  2026-07-25). `data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv`
  — 50-row stretch eval, currently 43/50.
  `data/synthetic/adversarial_cases_codex_3_address_alternates.csv` — a 90-row
  adversarial set that has **never been in the eval rotation**; it runs today and
  scores **75/90 (83%)**, i.e. 15 unexamined failures. Probably the highest-value
  unexplored signal in the repo.

**Run commands:**
- Tests: `PYTHONPATH=. .venv/bin/python -m pytest -q`
- Eval: `PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/<file>.csv`
  (note: this script does **not** call `enhance_with_api` — it only exercises the
  deterministic pipeline; see Open Decisions #1 for the gap this leaves)
- Pipeline (deterministic only): `PYTHONPATH=. .venv/bin/python -m src.pipeline --input <complaints.csv> --output <output.csv>`
- Pipeline (+ Foursquare): `set -a && source .env && set +a && PYTHONPATH=. .venv/bin/python -m src.pipeline --input <complaints.csv> --output <output.csv> --use-foursquare`

---

## Current status (as of 2026-07-24)

**Completed this session** (in order):
1. Item 3 (cross-street quadrant inference) and item 4 (possessive-stripping,
   scoped narrowly to avoid a JOE/JOSE fuzzy-typo regression) — carried over from
   the previous session's plan.
2. Apostrophe/neighborhood-word collision fix (Shaw Tavern, Georgetown Cupcake-style
   cases) via an orchestrator-agent-designed phrase-index + unique-colocation fallback
   in `disambiguate.py`.
3. OCR digit/letter substitution in house numbers (`O→0`, `I/l→1`, scoped to
   all-digit-or-OIl tokens so it can't fire on real registry data), generalized
   intersection-clause stripping (`corner of X and Y`, trailing-quadrant preservation
   in `between X and Y`), and a confidence cap (`is_intersection_address`) so an
   intersection reference can't earn HIGH via the primary name-match path.
4. **Foursquare Places API integration (Goal 3, Net 1)** — `src/api_resolve.py` +
   `enhance_with_api()` in `pipeline.py`. See below for details and a real bug that
   was caught and fixed during verification.

**Verified baseline (2026-07-24, updated end of 2nd session — see "Session 2" below):**

| Metric | Value |
|--------|-------|
| Unit tests | 128/128 passing (was 113 before Net 2) |
| eval_dirty_cases_1 | 44/45 (98%) — sole failure: C028 (possible label error, see below) |
| eval_dirty_cases_2 | 45/45 (100%) |
| eval_dirty_cases_3 | 21/21 (100%) |
| Adversarial eval, deterministic only | **43/50 (86%)** — up from 39/50 after the suffix fix |
| Adversarial eval, + Foursquare (`--use-foursquare`) | **44/50 (88%)**, zero regressions |

---

## Session 2 addendum (2026-07-24, later)

Two things happened this session:

**A. Live Foursquare validation (the pre-deployment gate).** User populated `.env`
with a live (rotated) key. Confirmed the live key + `places-api.foursquare.com`
endpoint work end-to-end. Ran the full pipeline with `--use-foursquare` through the
real `enhance_with_api` path on the 50-row adversarial set (the realistic messy proxy
— it has actual REVIEW/NO_MATCH rows that reach the API):
- **12 unique live API calls** for 50 rows (only REVIEW/NO_MATCH rows hit the API) —
  far under the 200/day free tier.
- **1 correct resolution**: C747 "Riggs Washington DC" at the intersection address
  "F St NW between 9th and 10th" (which the deterministic pass can't confirm a house
  number for) → B03842 @ MEDIUM. Exactly the case the API is *for*.
- **0 false resolutions.** All guardrails held — e.g. C718 Cafe Berlin stayed REVIEW
  (Foursquare's real address is Massachusetts Ave, entered was Maryland Ave); several
  leads even surfaced the correct answer for reviewers (C724's OCR'd "2lst"→"21st St")
  without over-resolving.
- **11 informative `foursquare_lead` strings** surfaced for human review.
- **STILL OUTSTANDING:** there is **no real OAG complaint dataset in the repo** — the
  only complaint-shaped file is synthetic (`data/synthetic/sample_complaints.csv`, 40
  rows); `data/raw/` holds the DC *registry* sources, not complaints. The mechanism is
  validated on realistic messy inputs, but the literal "run against real complaint
  data" gate needs an actual OAG complaint export dropped into the repo.
- **Minor cosmetic bug (not a quota issue):** resolved rows are logged **twice** in
  `output/api_log.csv` (one "live" line + one "resolved" line) because `_log_call`
  fires at both `api_resolve.py:152` and `:202`. Only one HTTP call is made (line 148).
  Worth a one-line cleanup so the log's row count doesn't overstate API usage.

**B. Fixed the `wrong_street_suffix` cluster (4 adversarial false positives → all pass).**
This reversed a deliberate prior design decision, so read this before touching suffix
logic again:
- **Root cause:** `suffix_conflict_shared_basename` only flags a conflict when *both*
  suffix variants exist in the registry (genuine Ave/St ambiguity). A single-variant
  wrong suffix ("Wisconsin St" where only "Wisconsin Ave" exists) returned False, so
  `address_consistency_check` returned "ok" and the row wrongly resolved HIGH.
- **Fix:** `address_consistency_check` now returns `"suffix_conflict"` for *any*
  shared-basename suffix mismatch, regardless of whether a second variant exists
  (`src/disambiguate.py`, the block that replaced the `suffix_conflict_shared_basename`
  call). `suffix_conflict_shared_basename` itself is unchanged — still the narrow
  both-variants signal — but the pipeline no longer relies on it for the verdict.
- **Tradeoff (intentional):** we no longer silently auto-correct a genuine "St→Ave"
  typo and resolve it. Such rows now surface as REVIEW with a `suffix_conflict` note
  and the entered address shown. For legal-case data, avoiding a false resolution beats
  saving a reviewer a click. Zero regressions on the three core eval sets.
- **Tests touched:** `test_suffix_typo_auto_corrected_when_one_variant` (which encoded
  the old auto-correct behavior) was rewritten as
  `test_single_variant_suffix_mismatch_downgrades_to_review`; added
  `test_address_consistency_flags_single_variant_suffix_mismatch` in test_disambiguate.
  Stale comment at `pipeline.py:137-141` updated.

**C. API stress-test + junk-registry-address false-positive fix.** Generated a
45-row Foursquare-targeted case set (`api_test_cases.csv` / `data/synthetic/`,
notes in `api_test_cases_NOTES.md`): 18 "should resolve" (acronym/abbreviation/
nickname/public-name at correct address) + 27 "guardrail holds" (correct name,
wrong quadrant/suffix). Live run: **34 API calls**, all 27 guardrail rows correctly
stayed leads (0 false positives), terse aliases that returned the wrong venue
(BP→gas station, GC→Georgetown Inn) also failed safe as leads.
- **Bug the test caught (now FIXED):** C801 "CYM Deli" @ 1143 New Hampshire Ave NW
  wrongly resolved at MEDIUM to B12637 "GREEK DELI", whose registry address is the
  junk value "0 NW". Root cause: `address_consistency_check` returns "ok" when it
  can't parse a street from the registry side, so a junk-address registry entry
  cleared both guardrails and let a wrong Foursquare name-match resolve on name
  alone. ~0.7% of registry rows have addresses this unparseable.
- **Fix:** `resolve_via_foursquare` (`src/api_resolve.py`) now requires the matched
  entity's registry address to have a parseable street name before resolving —
  positive corroboration, not just absence of conflict. Junk-address matches now
  surface as a lead. API-only change; deterministic pipeline untouched. Verified:
  C801 no longer resolves, the legitimate C747 intersection resolution still works,
  105/105 unit tests pass (added
  `test_resolve_via_foursquare_leaves_lead_when_registry_address_unparseable`).

**D. Alias table for terse names (`src/aliases.py`).** The stress test showed the
API adds little value for very terse shorthand ("BP", "CYM", "GC", "Mickey D's")
because Foursquare returns the wrong venue for the bare query. Added a curated
nickname/abbreviation → canonical-name table and `expand_business_alias()`, wired
into BOTH the deterministic matcher (`process_complaints` — a per-row `lookup_name`
used for fuzzy_match, classify_match, lacks_distinctive_name_evidence,
disambiguate_by_address) and the Foursquare query (`resolve_via_foursquare`).
- Expansion feeds the *same* matching + address guardrails, so a wrong expansion
  (e.g. a "BP" that was really the gas station) still can't resolve past the
  address check — the alias only adds a candidate.
- Result on `api_test_cases.csv`: **15/18 terse-name rows now resolve
  deterministically at HIGH, all to the correct entity_id** (the address guardrail
  even picks the right *branch* — BP Takoma→B07389, BP Anacostia→B12018), so they
  no longer need an API call (live calls dropped 34→26). The 3 that stay REVIEW are
  safe: "P&P" (multiple Politics & Prose locations, no unique winner) and "ABaked
  Joint" (a spacing typo, not a nickname — out of alias scope).
- Zero regressions: 111/111 unit tests (added `tests/test_aliases.py`), core evals
  unchanged (44/45, 45/45, 21/21), adversarial 43/50.
- To extend: add entries to `BUSINESS_ALIASES` (canonical name → list of raw alias
  spellings); keep them unmistakable DC institutions since short strings are
  ambiguous (the address guardrail is the backstop, not the first line of defense).

**E. Junk-registry-address guard centralized into `address_consistency_check`
(FIXED).** The alias stress test surfaced the same junk-address false positive on
the *deterministic* path that Addendum B had fixed only for the API path: C839
"CAVA MEZZE GRILL" @ 50 Massachusetts Ave NW resolved to B00500 "MEZ General
Services" whose registry address is the junk value "NW". Root cause was the same —
`address_consistency_check` returned "ok" when it couldn't parse a street.
- **Fix:** `address_consistency_check` (`src/disambiguate.py`) now returns a new
  verdict `"registry_address_unverifiable"` when the *registry* side has no
  parseable street (junk like "NW", "0 NW", "P.O. Box …"). One-sided by design: a
  vague/unparseable *entered* address with a real registry street still returns
  "ok" (so intersection/neighborhood resolutions are untouched).
- Both callers treat the new verdict as REVIEW-forcing: `process_complaints`
  (added to the mismatch tuple) and `resolve_via_foursquare` (replaced its earlier
  ad-hoc `registry_has_street` local — the guard is now centralized in one place).
- Verified: C839 now REVIEW (note `registry_address_unverifiable`), C801 still a
  lead, the legitimate C747 resolution still works, core evals unchanged, adversarial
  43/50, **113/113 unit tests** (added `test_junk_registry_address_downgrades_to_review`
  and `test_vague_entered_address_still_resolves_against_real_registry_street`).
- **Still open (separate issue, NOT junk-address):** C841/C842 "Potbelly Sandwich
  …" resolve at MEDIUM to B15684 "Sandwiches by Phillip 1" @ a real address "77 K
  ST NE" — a generic-token name match ("Sandwich") plus same-street
  house_number_mismatch→MEDIUM. Different root cause (name matching, not address);
  not chased.

**Remaining adversarial failures after session 2 (7/50):** the 5 deliberately-ambiguous
address-mismatch cases that *correctly* stay REVIEW (not bugs), plus C724 (OCR in a
street-name ordinal, scoped out) and C723 (correct chain ambiguity). See Open Decision
#5 for the full breakdown — the only remaining *real* bug-shaped items are C749/C750/C713
name-matching/typo gaps.

---

## Foursquare integration — how it works and what to know

**Architecture:** `process_complaints()` (deterministic) runs first and is untouched
by this feature. `enhance_with_api(result_df, reference_df, api_key=None)` in
`pipeline.py` is a separate, strictly additive post-processing pass:
- No-op if `api_key` is falsy (graceful degradation — default behavior unaffected).
- Otherwise filters to rows the deterministic pipeline left at REVIEW/NO_MATCH,
  sends each to `src.api_resolve.resolve_via_foursquare()`, and merges back only
  the cells that function actually changed.

**Inside `api_resolve.py`:**
- `foursquare_search()` calls `https://places-api.foursquare.com/places/search`
  (**not** the deprecated `v3/places/search` — see Key Discovery #1 below) with
  `Authorization: Bearer <key>` and a required `X-Places-Api-Version` header.
- `resolve_via_foursquare()` considers **only Foursquare's own top-ranked result**
  per row (see Key Discovery #2 — this was a real bug caught during verification).
  That top result's name is re-matched against `dc_businesses.csv` through the
  existing `fuzzy_match`/`classify_match` machinery (no new scoring heuristic), and
  the row's **entered address** (not Foursquare's returned address — see Key
  Discovery #3) is checked against the matched entity's registry address via the
  same `address_consistency_check`/`conflicts_with_entered_address` guardrails the
  deterministic pipeline already trusts.
  - A hit that clears both bars resolves `entity_id` at a **hard-capped MEDIUM**,
    `resolution_notes = "foursquare"`.
  - Anything short of that surfaces as a `foursquare_lead` string (same pattern as
    the existing `address_registered_businesses` column) with `entity_id` left unset.
  - Never mints a synthetic `entity_id` — every ID still comes from the registry.
- File-based cache at `data/cache/foursquare_cache.json` (gitignored), keyed on
  `(normalized_name, normalized_address)`. Call log at `output/api_log.csv`
  (gitignored). Both directories get created on first write.
- `_http_get()` is the single seam for all outbound HTTP; every test mocks this
  function, so the test suite makes zero real network calls.

**CLI:** `--use-foursquare` flag on `python -m src.pipeline`, reads
`FOURSQUARE_API_KEY` from the process environment (plain `os.environ.get`, no
`python-dotenv` dependency added — see Open Decisions #2). Prints a one-line notice
and skips the pass if the flag is set but the key isn't.

### Key discoveries from this session (read before touching `api_resolve.py`)

1. **The v3 Foursquare endpoint is dead.** `api.foursquare.com/v3/places/search`
   returns `410 Gone` with a migration-guide pointer. The replacement is
   `https://places-api.foursquare.com/places/search`, requires `Authorization: Bearer
   <key>` (not a bare key) plus an `X-Places-Api-Version: 2025-06-17` header. If this
   date-versioned header format changes again, check
   `https://docs.foursquare.com/fsq-developers-places/reference/place-search`.

2. **Only trust Foursquare's rank-#1 result, never cascade into lower-ranked ones.**
   First implementation attempt iterated through all 5 results looking for one that
   independently re-matched the registry. This caused a real false positive: for
   entered name "Georgetown Cupcake" (address off by one street), Foursquare's #1
   result was the correct "Georgetown Cupcake" — correctly rejected by the address
   guardrail (entered street didn't match) — but the loop then tried result #4,
   "Café Georgetown" (an unrelated real business, coincidentally also containing
   "Georgetown"), which passed the registry re-match and got wrongly resolved. Fixed
   by only ever considering `places[0]`.

3. **Check the *entered* address against the registry, not Foursquare's own returned
   address.** Foursquare's returned address for a correctly-identified place is
   trivially consistent with the registry (it found the real place) — that
   comparison proves nothing. The guardrail must compare what the *complainant
   typed* against the matched entity's registry address, exactly like the
   deterministic pipeline's own safety nets. Getting this backwards caused 5
   deliberately-ambiguous adversarial rows (`wrong_adjacent_street`,
   `wrong_state_named_street`, `quadrant_swap_ambiguous` — all with blank
   `expected_entity_id`) to wrongly resolve at MEDIUM. Confirmed fixed: adversarial
   went 39→35 (regression) with the bug, 39→40 (net gain, zero regressions) after
   the fix in the same session.

### Security note

A real Foursquare API key was pasted into the chat transcript by the user earlier
this session (before `.env` existed). The user rotated it and the new key is now
only in the gitignored `.env` file — it was never re-typed into chat. **If a fresh
session needs to test the live API, ask the user to fill in `.env` themselves**
(`echo 'FOURSQUARE_API_KEY=...' > .env`) rather than requesting the key in chat.

---

## Open Decisions

1. **`scripts/eval_against_labels.py` doesn't exercise Foursquare.** It calls
   `process_complaints()` directly, not `enhance_with_api()`. The 40/50 adversarial
   number above came from an ad hoc comparison script, not the standard eval script.
   Decide: add a `--use-foursquare` flag to `eval_against_labels.py` (mirroring
   `pipeline.py`'s CLI), or keep API evaluation as a separate manual step?

2. **No `.env` auto-loading in `pipeline.py`.** By design (see the approved plan),
   `os.environ.get("FOURSQUARE_API_KEY")` only reads real shell env vars — a `.env`
   file must be sourced manually (`set -a && source .env && set +a`) before running
   `python -m src.pipeline`. This was a deliberate choice to avoid adding
   `python-dotenv` for one variable. Revisit if this friction becomes annoying.

3. **`app.py` (Streamlit UI) has no Foursquare toggle yet.** `HANDOFF_GOAL3.md`'s
   original design called for a sidebar toggle, shown only when
   `FOURSQUARE_API_KEY` is set, with API call count / rate-limit display. Not built
   this session — CLI-only so far.

4. ~~**Net 2 (optional HuggingFace LLM fallback) remains explicitly out of scope.**~~
   **SUPERSEDED (2026-07-25).** Net 2 was built — but as a *local embedding
   model* (`BAAI/bge-small-en-v1.5`), explicitly not a generative LLM, so the
   standing objection to an LLM-in-the-loop step still holds and was honoured.
   An embedding model only ranks real registry rows, so it cannot hallucinate an
   entity. See `docs/NET2_TASKA_RESULTS_2026-07-25.md`. The hosted-LLM design in
   `HANDOFF_GOAL3.md` was NOT built and remains a last resort only.

5. **Remaining adversarial failures (7/50 after session 2's suffix fix):**
   - ~~`wrong_street_suffix` category (4 cases)~~ — **FIXED in session 2** (see addendum B).
   - C724 — OCR corruption in a *street name* ordinal ("21st"→"2lst"), not a house
     number; out of scope for the OCR fix as literally requested.
   - C723 — correctly-ambiguous chain case (multiple Tatte locations); expected
     REVIEW, not a bug.
   - The 5 deliberately-ambiguous address-mismatch cases (`wrong_adjacent_street`,
     `wrong_state_named_street`, `quadrant_swap_ambiguous`) correctly stay REVIEW —
     not failures to fix, they're testing that the pipeline resists over-resolving.
   - C749, C750, C713 — pre-existing name-matching/typo gaps unrelated to this
     session's work.

6. **Rate limits / production cost** (from `HANDOFF_GOAL3.md`, still unaddressed):
   Foursquare free tier is 200 regular + 50 premium calls/day. Fine for eval runs
   and small batches; a real production batch with many REVIEW/NO_MATCH rows could
   exhaust it without more aggressive caching or a paid tier. Not measured against
   real complaint data yet (only synthetic + adversarial evals).

7. **C028 (Anacostia Medical Supplies) eval label may be wrong** — expected entity
   B14566 doesn't match the registry entry D00187 for "Anacostia Medical Supply".
   Long-standing, not touched this session.

---

## Immediate Next Steps (pick one)

1. **[BLOCKED ON USER]** Run `--use-foursquare` against a **real** OAG complaint export
   — the mechanism is validated (session 2, addendum A) but no real complaint file is
   in the repo yet. Drop one in and re-run.
2. One-line cleanup: stop the double-logging of resolved rows in `output/api_log.csv`
   (session 2, addendum A — `_log_call` fires at both `api_resolve.py:152` and `:202`).
3. Add the Streamlit sidebar toggle for Foursquare (Open Decision #3).
4. Add `--use-foursquare` to `scripts/eval_against_labels.py` so eval numbers with the
   API pass are reproducible via the standard script, not an ad hoc one (Open Decision #1).
5. Chase the remaining name-matching/typo gaps (C749/C750/C713) — scoped, deterministic,
   no external dependency. (The `wrong_street_suffix` cluster is done — addendum B.)

## Recommended model: Opus or Sonnet

The remaining work is either well-scoped deterministic cleanup (Sonnet is fine) or
production-validation judgment calls (real-data sampling, rate-limit/cost tradeoffs)
where Opus's caution is more valuable. No known landmine-scoped work remains like
last session's possessive-stripping regression risk.
