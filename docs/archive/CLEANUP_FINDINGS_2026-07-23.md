# File Review & Cleanup Findings — OAG Entity Cleaner, 2026-07-23

## 1. SCOPE

**Project:** `/Users/divyams/Documents/OAG-EntryCleanUp-Project/`
**Not a git repo.** No version control history; changes are destructive.

**Review covered:**
- **Goal 2 (cleanup & reorganization):** Every file at the project root and in `docs/`, `output/`, `data/`, and `adversarial test notes/` was reviewed for: duplicates, stale/orphaned artifacts, naming inconsistency, documentation accuracy, and cross-reference integrity. Source code (`src/`, `tests/`, `scripts/`) was read for hardcoded paths but not modified.
- **Goal 2.1 (apostrophe documentation):** All project files mentioning apostrophe/possessive handling were checked for consistency against the known revert history.
- **Goal 2.2 (Goal 3 handoff):** All three eval sets were run and failure cases categorized to scope the API integration layer. A fresh-session handoff document was authored.

**Files explicitly excluded from modification (per HANDOFF.md instructions):**
`src/`, `tests/`, `data/reference/dc_businesses.csv`, `data/synthetic/`, `scripts/`

---

## 2. FINDINGS

### Finding 1
- **Severity:** should-fix
- **File:** `/adversarial_cases_codex.csv` (project root)
- **Issue:** Exact duplicate of `/adversarial test notes/adversarial_cases_codex.csv` (MD5 `72bad7a3929392e701a32ab5a00b876d`, 3,612 bytes each). The root copy had no references from any code or documentation — it was a leftover from when the file was first received from the external reviewer.
- **Fix:** Deleted the root copy. Canonical location is now `docs/testing/findings/adversarial_cases_codex.csv`.
- **Status:** already-fixed-this-session

### Finding 2
- **Severity:** should-fix
- **File:** `/adversarial_testing_bundle.zip` (project root, 457,512 bytes)
- **Issue:** Stale snapshot built for the external Codex reviewer. It predates three algorithm fixes (accent handling, range-address house numbers, quadrant-confirmation safety net) so its contents are outdated. No code references it. No documentation depends on it.
- **Fix:** Deleted. User confirmed.
- **Status:** already-fixed-this-session

### Finding 3
- **Severity:** should-fix
- **Files:** `.DS_Store` at 8 locations: project root, `.pytest_cache/`, `.pytest_cache/v/`, `tests/`, `output/`, `docs/`, `data/`, `src/`
- **Issue:** macOS metadata files scattered throughout the project. Not in `.gitignore` (which exists but has no effect since this isn't a git repo yet).
- **Fix:** Deleted all 8 `.DS_Store` files. Added `.DS_Store` to `.gitignore` (line 3) for when the project becomes a git repo.
- **Status:** already-fixed-this-session

### Finding 4
- **Severity:** should-fix
- **File:** `/README.txt` -> `/README.md`
- **Issue (a):** File extension `.txt` inconsistent with the rest of the project (all other docs are Markdown).
- **Issue (b), line 88-90:** References `claude_resolve.py` as the "layer 2" AI disambiguation module. This file does not exist in `src/`. The architecture evolved: what was originally an LLM-powered step became the fully deterministic `src/disambiguate.py` (address-assisted scoring, reverse-address lookup, safety nets). No Claude API calls exist anywhere in the current codebase.
- **Issue (c), line 94:** References `docs/decisions.md` ("See `docs/decisions.md` for why each choice was made"). This file does not exist. `docs/` contains only the `testing/` subdirectory.
- **Issue (d), lines 99-100:** States "Franchises/subsidiaries (same brand, many locations) are matched by name, not by specific location -- a future version could disambiguate by address." This feature has been implemented: `disambiguate_by_address()` in `src/disambiguate.py` does exactly this, and the sub-tenant reverse-address lookup in `find_colocated_businesses()` extends it further.
- **Fix:** Renamed to `README.md`. Updated line 88-90 to describe `disambiguate.py`. Changed `docs/decisions.md` reference to `HANDOFF.md`. Updated franchise line to reflect current capability.
- **Status:** already-fixed-this-session

### Finding 5
- **Severity:** should-fix
- **Files:** `/adversarial test notes/` (directory with space in name, 3 files) and `/adversarial_cases_codex_2.csv` (project root, 61 rows, C501+)
- **Issue:** Two directories held adversarial-testing artifacts from the same development cycle with overlapping purpose: `docs/testing/` (9 files -- instructions *sent to* the reviewer) and `adversarial test notes/` (3 files -- findings *sent back by* the reviewer). The space in the directory name required quoting in all shell commands. The `_2.csv` file at root was a second batch of adversarial test cases with no clear home.
- **Cross-reference safety verified:** The 9 docs in `docs/testing/` reference each other by bare filename (e.g., `SETUP.md`), not by full path. No Python code references any file in either directory. The reviewer's files reference `data/reference/dc_businesses.csv` by relative path -- still valid from the new location.
- **Fix:** Created `docs/testing/findings/`. Moved all 3 files from `adversarial test notes/` plus `adversarial_cases_codex_2.csv` from root into it. Deleted the empty `adversarial test notes/` directory.
- **Status:** already-fixed-this-session

### Finding 6
- **Severity:** nice-to-have
- **Files:** `/output/adversarial_cases_codexCLEANED1.csv` and `/output/adversarial_cases_codexCLEANED2.csv`
- **Issue:** Naming inconsistency. Other output files follow `*_cleaned.csv` convention (e.g., `eval_dirty_cases_1_cleaned.csv`). These two use `*CLEANED1.csv` / `*CLEANED2.csv`. The `output/` directory is gitignored and no code reads these files by name -- purely cosmetic.
- **Fix:** Renamed to `adversarial_cases_codex_cleaned.csv` and `adversarial_cases_codex_2_cleaned.csv`.
- **Status:** already-fixed-this-session

### Finding 7
- **Severity:** should-fix
- **File:** `/data/FinalTestOutputonUI_Jul22nd_5-53pm.csv` (19 rows)
- **Issue:** One-off Streamlit UI test output from July 22nd sitting in the `data/` directory. This is a pipeline output, not source data. The memory file (`project-status.md`) notes this file was "STALE/pre-Fix-#1" -- its contents are from before the first round of algorithm fixes and are no longer representative.
- **Fix:** Deleted. User confirmed.
- **Status:** already-fixed-this-session

### Finding 8
- **Severity:** should-fix
- **File:** `/docs/testing/findings/adversarial_recommendations_codex.md`, line 20
- **Issue:** The external Codex reviewer lists "apostrophes" in a Stage 1 preflight normalization recommendation, presenting it as a straightforward fix. However, apostrophe stripping was attempted in `normalize_name()` (`src/clean_names.py`) and reverted -- it caused "JOE'S"->"JOE" which then fuzzy-matched "JOSE" (`fuzz.ratio("JOE","JOSE")` = 85.7, above the 74-point typo threshold), contaminating Trader Joe's matching. The reviewer didn't have visibility into this revert history.
- **Fix:** Added an editor's note (blockquote) immediately after line 20 explaining the revert, the recommended narrower fix path (scope to `_significant_tokens` in `disambiguate.py`), and a pointer to HANDOFF.md "Known open gap."
- **Status:** already-fixed-this-session

### Finding 9
- **Severity:** observation
- **File:** `/src/clean_names.py`, `normalize_name()` (lines 50-69)
- **Issue:** `normalize_name()` strips periods, commas, hash signs, HTML tags, and diacritics -- but does NOT strip apostrophes. This is the root cause of the Shaw's Tavern case: `"SHAW'S"` and `"SHAW"` are treated as different tokens throughout the pipeline. The function is shared across the primary fuzzy-matching path (`clean_names.py`), alternate-name generation, and disambiguation (`disambiguate.py`) -- modifying it has high blast radius, which is why the previous fix attempt caused collateral damage.
- **Fix:** No action -- informational. The recommended fix (scope possessive-stripping to `disambiguate.py`'s `_significant_tokens` only) is documented in HANDOFF.md and memory but is an algorithm change, not a cleanup item.
- **Status:** open (tracked as known gap, see Finding 12)

### Finding 10
- **Severity:** observation
- **Files:** `src/pipeline.py` (line 224), `app.py` (line 23), `scripts/build_reference_from_bbl.py` (line 58), `scripts/build_reference_from_dslbd.py` (line 37), `scripts/eval_against_labels.py` (line 53), `scripts/diagnose_generic_phrases.py` (line 79)
- **Issue:** The path `data/reference/dc_businesses.csv` is hardcoded as a default in 6 different files. If the reference file is ever moved or renamed, all 6 must be updated together. Not a bug today, but a maintenance risk.
- **Fix:** No action -- informational. Centralizing to `src/config.py` would be a reasonable refactor but is out of scope for a cleanup pass.
- **Status:** open (not blocking)

### Finding 11
- **Severity:** observation
- **File:** `/HANDOFF.md`, Goal 2 section
- **Issue:** After all cleanup actions, the Goal 2 section needed to be updated to reflect completed work so future readers aren't confused by a to-do list that's already done.
- **Fix:** Replaced the Goal 2 task list with a "COMPLETED (2026-07-23)" summary listing every action taken. Added a pointer to the new `HANDOFF_GOAL3.md`.
- **Status:** already-fixed-this-session

### Finding 12
- **Severity:** observation (deferred)
- **File:** `src/clean_names.py` `normalize_name()` and `src/disambiguate.py` `_significant_tokens()`
- **Issue:** The Shaw's Tavern apostrophe case. "Shaw Tavern" (entered) doesn't resolve HIGH against registry "SHAW'S TAVERN" because possessive apostrophes aren't stripped before token comparison, and since "SHAW" is in `DC_NEIGHBORHOOD_WORDS` (generic) and "TAVERN" is generic, the phrase-rescue path (needs >= 2 exact-shared tokens) never fires.
- **Fix:** Deferred. See Section 3.
- **Status:** deferred

---

## 3. ANYTHING DEFERRED

### Shaw's Tavern apostrophe case
- **What:** "Shaw Tavern" -> registry "SHAW'S TAVERN" stays REVIEW instead of resolving HIGH.
- **Root cause:** `normalize_name()` preserves apostrophes, so `"SHAW'S"` != `"SHAW"` at the token level. Both "SHAW" (DC neighborhood word) and "TAVERN" are individually generic, so without exact token overlap, the brand-rescue path can't fire.
- **Why deferred:** A global apostrophe-stripping fix in `normalize_name()` was attempted and reverted in a prior session. It caused "JOE'S"->"JOE" to fuzzy-match "JOSE" (`fuzz.ratio` = 85.7), contaminating Trader Joe's brand-candidate matching. A follow-up length-floor patch made eval scores worse (89%/82%/95% vs baseline 91%/93%/95%), including an unexplained CVS regression that wasn't root-caused.
- **Recommended approach (documented, not attempted):** Scope possessive-stripping to `disambiguate.py`'s `_significant_tokens()` function only -- not the shared `normalize_name()` which feeds the primary WRatio fuzzy-matching path and alt-name generation. If a fuzzy-typo collision guard is still needed, prefer an absolute edit-distance check over a token-length floor.
- **Impact:** Zero failures in the main eval suites. Only the adversarial test file (`docs/testing/findings/adversarial_cases_codex.csv`, row C417) encodes this as a test expectation. Low priority relative to the API integration work.

### Generic vocabulary threshold tuning (C017, C029, C127)
- **What:** Three eval failures where the system resolves at HIGH/MEDIUM confidence but the test labels expect REVIEW. The names ("District Electrical Services", "Atlantic Electric") use words that are individually generic but match real registry businesses.
- **Why deferred:** These are label disagreements about where the confidence threshold should be, not code bugs. Tuning thresholds risks breaking other cases. The Codex reviewer's recommendations (Stage 3 in `adversarial_recommendations_codex.md`) suggest a name-specificity scoring layer, which is a feature addition rather than a cleanup item.

### Garbage input short-circuit (C041, C136)
- **What:** "some grocery store" and an emoji-only string both get REVIEW instead of NO_MATCH.
- **Why deferred:** Algorithmic improvement (tighter NO_MATCH detection). A partial fix for address-less garbage was already implemented in a prior session; these remaining cases are edge cases where the system finds just enough fuzzy-match signal to flag for review. Fixing them risks suppressing legitimate near-matches.

### Hardcoded reference path (6 files)
- **What:** `data/reference/dc_businesses.csv` hardcoded in 6 locations.
- **Why deferred:** Not causing any issues today. Centralizing to `src/config.py` is a reasonable refactor but adds complexity for no immediate benefit. Could be done as part of a future code-quality pass.

---

## 4. STATE AT END OF REVIEW

### Test results
- **52/52 unit tests pass** (`PYTHONPATH=. .venv/bin/python -m pytest -q` -- 0.71s)
- **Eval scores unchanged from pre-cleanup baseline:**
  - `eval_dirty_cases_1`: 91% (41/45)
  - `eval_dirty_cases_2`: 93% (42/45)
  - `eval_dirty_cases_3`: 95% (20/21)
- **Import verification:** `from src.pipeline import process_complaints` succeeds

### Files modified this session

| Action | File |
|--------|------|
| Deleted | `/.DS_Store` (and 7 others in subdirs) |
| Deleted | `/adversarial_cases_codex.csv` (root duplicate) |
| Deleted | `/adversarial_testing_bundle.zip` |
| Deleted | `/data/FinalTestOutputonUI_Jul22nd_5-53pm.csv` |
| Deleted | `/adversarial test notes/` (directory, after moving contents) |
| Moved | `/adversarial test notes/*` -> `/docs/testing/findings/` (3 files) |
| Moved | `/adversarial_cases_codex_2.csv` -> `/docs/testing/findings/` |
| Renamed | `/README.txt` -> `/README.md` (+ content fixes on lines 88-94, 99-100) |
| Renamed | `/output/adversarial_cases_codexCLEANED1.csv` -> `adversarial_cases_codex_cleaned.csv` |
| Renamed | `/output/adversarial_cases_codexCLEANED2.csv` -> `adversarial_cases_codex_2_cleaned.csv` |
| Edited | `/.gitignore` -- added `.DS_Store` |
| Edited | `/HANDOFF.md` -- marked Goal 2 complete, added Goal 3 pointer |
| Edited | `/docs/testing/findings/adversarial_recommendations_codex.md` -- added editor's note on apostrophe revert |
| Created | `/HANDOFF_GOAL3.md` -- full handoff document for API integration (Goal 3) |
| Created | `/docs/CLEANUP_FINDINGS_2026-07-23.md` -- this document |

### Repo state
- **Runnable:** Yes. All entry points work (`pipeline.py` CLI, `app.py` Streamlit, `eval_against_labels.py`).
- **Not a git repo:** No commits to verify. Changes are on-disk only.
- **Project root contents (post-cleanup):** `app.py`, `data/`, `docs/`, `HANDOFF.md`, `HANDOFF_GOAL3.md`, `output/`, `README.md`, `requirements.txt`, `scripts/`, `src/`, `tests/` -- plus dotfiles (`.claude/`, `.gitignore`, `.pytest_cache/`, `.venv/`).
