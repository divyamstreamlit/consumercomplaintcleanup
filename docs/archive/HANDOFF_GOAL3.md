# Handoff: OAG Entity Cleaner — Goal 3: API Integration

This file is for a **fresh session with no prior context** implementing Goal 3:
adding external API fallbacks (Foursquare Places + optionally a HuggingFace-hosted
LLM) to resolve cases the deterministic pipeline can't handle. Read this fully
before writing any code.

## What this project is

A tool that standardizes messy business names/addresses in DC Office of the Attorney
General consumer-complaint data against the real DC business registry, so case data
is consistent and searchable. Architecture (current, pre-Goal-3):

- `src/clean_names.py` — name normalization + rapidfuzz WRatio fuzzy matching.
- `src/clean_addresses.py` — address parsing (usaddress) + standardization.
- `src/disambiguate.py` — address-assisted disambiguation for REVIEW/NO_MATCH rows
  (brand-token overlap + address scoring), reverse-address lookup for the sub-tenant
  gap, and safety nets (quadrant conflicts, generic-word false positives).
- `src/pipeline.py` — orchestrates the above; `process_complaints()` is the main
  entry point; also a CLI (`--input`/`--output`/`--reference`).
- `src/config.py` — thresholds and constants (e.g., `GENERIC_TOKEN_MIN_ROWS`,
  `DC_NEIGHBORHOOD_WORDS`, `COMMON_NONBRAND_WORDS`).
- `app.py` — Streamlit tester UI.
- `data/reference/dc_businesses.csv` — the real ~18,048-row DC registry (source of
  truth; do not modify).
- `tests/` — 52 unit tests. `data/synthetic/eval_dirty_cases_{1,2,3}.csv` — hand/
  run-verified eval sets, graded via `scripts/eval_against_labels.py`.
- **Not a git repo.**

Run tests: `PYTHONPATH=. .venv/bin/python -m pytest -q`
Run an eval: `PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/<file>.csv`

## Current status (as of 2026-07-23)

- BBL registry integration done (real ~18k-row registry).
- Several rounds of matching-accuracy fixes done (generic-word false positives,
  address display bug, sub-tenant/parent-name reverse-address lookup, address-less-
  garbage NO_MATCH short-circuit, accent handling, address-range house numbers,
  quadrant-confirmation safety net).
- **52/52 unit tests pass.** Eval scores: `eval_dirty_cases_1` 91% (41/45),
  `eval_dirty_cases_2` 93% (42/45), `eval_dirty_cases_3` 95% (20/21).
- Goal 2 cleanup completed: project reorganized, docs consolidated under
  `docs/testing/` with reviewer findings in `docs/testing/findings/`.
- Full development history in `HANDOFF.md` and persistent memory
  (`project-status.md`).

---

## The problem Goal 3 solves

The deterministic pipeline (rules + fuzzy matching + address disambiguation) resolves
the large majority of cases. But some rows remain REVIEW or NO_MATCH because:

1. **The business isn't in the DC registry at all.** Sub-tenants (e.g., a pop-up
   inside a food hall), national chains without a DC BBL, informal/DBA names.
2. **No house number to confirm address.** A street name alone ("F Street NW")
   isn't enough for the address-disambiguation path to promote confidence.
3. **Conversational/category references.** "auto parts place over in ivy city" —
   no business-name token exists to fuzzy-match against.
4. **Public-facing names differ from registry names.** "Café Riggs" is licensed as
   "RIGGS WASHINGTON DC" — the reverse-address lookup catches this when a house
   number is present, but not without one.

### Residual failure distribution (current eval sets)

8 total failures across 111 synthetic eval cases (7.2%):

| Category | Count | IDs | API-solvable? |
|----------|-------|-----|---------------|
| Generic vocabulary (system too confident) | 3 | C017, C029, C127 | No |
| Garbage input not rejected | 2 | C041, C136 | No |
| No house number, can't confirm | 1 | C028 | **Foursquare** |
| Conversational/category reference | 1 | C144 | **LLM** |
| Multi-word brand phrase rescue | 1 | C307 | No |

**Important caveat:** These eval sets are synthetic/hand-crafted and may not reflect
real complaint data distribution. Real data likely has a higher rate of "business not
in registry" and "conversational reference" cases. **Before production deployment,
validate on a sample of real complaint data to quantify the actual residual.** Real
data is not available for this implementation pass — design for synthetic data but
build with real-data validation in mind.

---

## Architecture: two-net fallback design

The API layer runs **after** the existing deterministic pipeline, only on unresolved
rows. It never replaces the deterministic results — it supplements them.

```
Raw complaints
    │
    ▼
┌────────────────────────┐
│  Deterministic pipeline │  (existing: clean_names → disambiguate → pipeline)
│  → HIGH / MEDIUM rows   │  ← done, no API needed
│  → REVIEW / NO_MATCH    │  ← candidates for API fallback
└────────────────────────┘
    │ (REVIEW / NO_MATCH only)
    ▼
┌────────────────────────┐
│  Net 1: Foursquare      │  Place Search API — structured, cheap, fast
│  Places API             │  "Is there a business with this name near this address?"
│  → resolved? done       │
│  → still unresolved?    │  pass to Net 2
└────────────────────────┘
    │ (still unresolved)
    ▼
┌────────────────────────┐
│  Net 2: HuggingFace LLM│  Semantic parsing, brand-vs-category, disambiguation
│  (optional — validate  │  "What business is the complainant most likely referring to?"
│   need after Net 1)    │
└────────────────────────┘
    │
    ▼
  Final output (same CSV format as today, with updated confidence + suggestions)
```

### Net 1: Foursquare Places API

**What it does:** Queries Foursquare's place database to find businesses matching
the entered name near the entered address in Washington, DC.

**Endpoint:** `GET https://api.foursquare.com/v3/places/search`
- `query`: the entered business name (after basic normalization)
- `near`: the entered address + ", Washington, DC" (or `ll` lat/lng if geocoded)
- `limit`: 5 (top candidates)
- `fields`: `name,location,chains,categories`

**When to call:** REVIEW or NO_MATCH rows that have at least a partial address
(street name or neighborhood). Skip rows with no usable address signal (e.g.,
"DC" alone, empty address).

**What to do with results:**
- Match Foursquare results against `dc_businesses.csv` by name similarity + address
  proximity. If a strong match exists, propose it as a suggestion and upgrade
  confidence.
- If Foursquare returns a business not in the DC registry, surface it as a reviewer
  lead (similar to the existing `address_registered_businesses` column) but do NOT
  mint a fake entity_id.
- Never auto-promote to HIGH from an API result alone — cap at MEDIUM and flag for
  review. The registry is the source of truth for entity_ids.

**API key:** Store in `.env` as `FOURSQUARE_API_KEY`. The `.env` file is already in
`.gitignore`.

**Rate limits (free tier):**
- 200 regular calls/day + 50 premium calls/day
- Sufficient for eval runs and small batches (111 eval cases × ~7% REVIEW/NO_MATCH
  = ~8 calls per full eval run)
- **Production scaling:** a batch of 500 complaints with 15% REVIEW/NO_MATCH = 75
  calls — fine for daily use. Re-runs, debugging, and multiple users could exhaust
  the free tier. Flag this as a decision point: upgrade to paid tier ($200/month for
  100K calls) or implement aggressive caching.

### Net 2: HuggingFace-hosted LLM (optional — validate need first)

**What it does:** Semantic parsing and disambiguation for cases Foursquare can't
resolve — especially conversational references ("auto parts place over in ivy city")
and brand-vs-category judgment.

**Model options (free-tier HF Inference API):**
- `mistralai/Mistral-7B-Instruct-v0.3` — good instruction-following, structured
  output
- `meta-llama/Meta-Llama-3-8B-Instruct` — strong reasoning, slightly larger

**When to call:** REVIEW/NO_MATCH rows that Foursquare didn't resolve, especially
those with conversational/natural-language names or no distinctive brand tokens.

**Prompt design:** Structured JSON output, grounded in registry data:
```
Given this consumer complaint entry:
  Business name: "{entered_name}"
  Address: "{entered_address}"

And these top fuzzy-match candidates from the DC business registry:
{top_5_candidates_with_names_addresses_scores}

Task: Determine which registry business (if any) the complainant most likely
meant. Return JSON:
{
  "candidate_entity_id": "B#####" or null,
  "candidate_name": "REGISTERED NAME" or null,
  "confidence": "MEDIUM" or "REVIEW",
  "reasoning": "one sentence explaining why"
}

Rules:
- Never invent an entity_id. Use only IDs from the candidate list above.
- If none of the candidates are a plausible match, return null for both fields.
- Never return confidence "HIGH" — that requires registry confirmation.
- If the input appears to be a category description, not a business name, say so.
```

**Guardrails:**
- Every proposed entity_id must be validated against `dc_businesses.csv` before
  output. If the LLM returns an ID not in the registry, discard it.
- The LLM cannot override hard script blockers (quadrant conflict, placeholder
  detection).
- Cap at MEDIUM confidence — never HIGH from an LLM suggestion.

**Important context:** An earlier version of this project had a `claude_resolve.py`
module that called the Claude API for ambiguous cases. It was removed because:
(a) it added cost and latency for every ambiguous row, and (b) the deterministic
disambiguation path (`disambiguate.py`) was built to handle most cases without AI.
The HuggingFace approach avoids the cost issue (free tier) but carries the same
risk: an LLM can confidently return a wrong match that looks plausible. This is why
the cap-at-MEDIUM and validate-against-registry guardrails are non-negotiable.

**Recommendation:** Implement Net 1 (Foursquare) first. Run it on all three eval
sets and measure how many REVIEW/NO_MATCH rows it resolves. If the residual after
Foursquare is small (< 5 rows across all eval sets), Net 2 may not be worth the
complexity. Only build Net 2 if Foursquare leaves a meaningful gap that semantic
parsing could close.

---

## Implementation guide

### New files to create

- `src/api_resolve.py` — Foursquare Places API integration
  - `foursquare_search(name, address, api_key) -> list[dict]` — raw API call
  - `resolve_via_foursquare(unresolved_rows, reference_df, api_key) -> DataFrame`
    — batch processor that takes REVIEW/NO_MATCH rows and returns updated
    suggestions/confidence
  - Cache layer: `_load_cache()` / `_save_cache()` keyed on
    `(normalized_name, normalized_address)`

- `src/llm_resolve.py` (optional, build only if needed after Foursquare validation)
  - `resolve_via_llm(unresolved_rows, reference_df, candidates_per_row) -> DataFrame`
  - Prompt template as a constant at module top
  - Response parsing + entity_id validation against reference_df

### Files to modify

- `src/pipeline.py` — add optional post-processing step after `process_complaints()`
  - New function: `enhance_with_api(results_df, reference_df, config) -> DataFrame`
  - Called only when API keys are configured (graceful degradation: no key = skip)
  - Feature flags: `--use-foursquare` / `--use-llm` CLI args (both default off)
  - Import and call `api_resolve.resolve_via_foursquare()` and optionally
    `llm_resolve.resolve_via_llm()`

- `app.py` — add toggle in Streamlit sidebar for "Enable API fallback"
  - Only show if `FOURSQUARE_API_KEY` is set in environment
  - Display API call count and any rate-limit warnings

- `requirements.txt` — add `requests` (for Foursquare API) and optionally
  `huggingface-hub` (for HF Inference API)

- `.env` template — document new keys:
  ```
  FOURSQUARE_API_KEY=your_key_here
  HUGGINGFACE_API_KEY=your_key_here  # optional, only needed for Net 2
  ```

### Testing strategy

- **Unit tests (mocked):** Mock Foursquare API responses in `tests/test_api_resolve.py`.
  Test: correct parsing of API response, cache hit/miss, graceful handling of API
  errors (timeout, rate limit, malformed response), entity_id validation against
  reference.
- **Integration tests (golden responses):** Save a set of real Foursquare API
  responses for known test cases. Replay them in tests to verify end-to-end behavior
  without hitting the live API.
- **Eval regression:** After implementation, re-run all three eval sets. Scores must
  not decrease. New API-resolved rows should be verified manually.
- **Existing tests must still pass:** The 52 existing tests should be unaffected
  (API integration is additive, not modifying existing logic).

### Configuration and environment

- API keys in `.env` (already gitignored)
- Cache file: `data/cache/foursquare_cache.json` (add `data/cache/` to `.gitignore`)
- Feature flags via CLI args and environment variables
- All API calls should log: timestamp, input (name/address), response status,
  cache hit/miss. Log file: `output/api_log.csv` (gitignored with `output/`)

---

## Best practices

1. **Graceful degradation:** API down or rate-limited → fall back to current
   deterministic output. The pipeline must never produce worse results than the
   no-API baseline.
2. **Caching:** Cache API responses keyed on `(normalized_name, normalized_address)`
   to avoid redundant calls on re-runs. Cache should persist across pipeline runs
   (file-based, not in-memory).
3. **Cost tracking:** Log API call counts per run. Warn if approaching rate limits.
4. **Separation of concerns:** API modules are called from `pipeline.py` but have no
   knowledge of the Streamlit UI or test harness. The pipeline owns the decision of
   when to call them.
5. **Batch processing:** Process all REVIEW/NO_MATCH rows in one batch, not one-at-
   a-time. This enables rate-limit management and progress reporting.
6. **Never mint entity_ids:** API results can suggest matches and provide leads, but
   entity_ids must come from `dc_businesses.csv`. If the API finds a business not in
   the registry, surface it as a lead (like `address_registered_businesses`), don't
   create a synthetic ID.

---

## What to measure (success criteria)

- **Before/after eval scores** on all 3 eval sets (must not decrease)
- **New resolutions:** count of REVIEW/NO_MATCH rows that API promotes to
  MEDIUM (goal: improve at least 2-3 of the 8 current failures)
- **False positive rate:** cases where API "corrects" a correct REVIEW/NO_MATCH to
  the wrong entity (must be zero in eval sets)
- **API call volume** per batch (to project production costs)
- **Latency impact** on pipeline runtime (should be < 2x slowdown with caching)

---

## Known open gaps — explicitly out of scope for Goal 3

- **Shaw's Tavern apostrophe case:** Algorithmic fix, not API-solvable. Tracked
  in HANDOFF.md. Recommended approach: scope possessive-stripping to
  `disambiguate.py`'s `_significant_tokens` only, not the shared `normalize_name`.
- **Generic vocabulary threshold tuning** (C017, C029, C127): Label disagreements
  about when generic-sounding names deserve REVIEW vs. HIGH. Not API-solvable.
- **Garbage input short-circuit** (C041, C136): Algorithmic fix — tighter
  NO_MATCH detection for emoji/nonsense input. Not API-solvable.
- **Real complaint data:** This implementation uses synthetic eval sets only. Before
  production deployment, the pipeline should be validated on a sample of real
  complaint records to confirm the API layer adds value at scale.

---

## Recommended model for this session: Opus

This involves careful API integration with multiple failure modes to handle, caching
logic, and prompt engineering for the LLM net. The guardrails (never mint IDs, cap at
MEDIUM, validate against registry) require careful implementation to avoid introducing
false positives into a tool that government staff will rely on. Opus is recommended
for the judgment calls involved in prompt design, error handling, and deciding when
the LLM net is worth building.

---

## Reviewer recommendations already received

The external Codex reviewer (`docs/testing/findings/adversarial_recommendations_codex.md`)
independently proposed a similar staged architecture:
- Stage 6: External Places API for public-facing names and subtenants
- Stage 7: Optional LLM for classification, explanation, and ambiguous-case triage

Their guardrails align with ours: API provides evidence, never mints IDs; LLM
explains but doesn't override script blockers. Their recommendations are worth
reading for additional case examples (C408, C411, C413, C414, C423, C443).

Note: Their Stage 1 suggestion about apostrophe normalization as preflight was tried
and reverted — see editor's note in that file.
