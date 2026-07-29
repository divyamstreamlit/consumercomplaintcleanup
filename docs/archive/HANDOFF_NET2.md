# Handoff: OAG Entity Cleaner — Net 2, Task B (Embedding Resolution Logic)

> **✅ COMPLETED 2026-07-25.** This is the design doc; the work is done. For what
> was actually built and measured, see `HANDOFF_2026-07-25.md` (current entry
> point) and `docs/NET2_TASKA_RESULTS_2026-07-25.md` (results + Task B addendum).
> Headline: it works, has zero regressions, and resolves zero rows on synthetic
> data — read the results before extending it.

This file is for a **fresh session with no prior context** implementing the resolution
logic of Net 2. Read it fully before writing any code. It assumes Net 0 (deterministic)
and Net 1 (Foursquare) are already built and validated — they are.

**PREREQUISITE: Task A (`HANDOFF_NET2_SETUP.md`) must be done first.** Net 2 is split
into two tasks:
- **Task A — model & embedding infrastructure setup** (`HANDOFF_NET2_SETUP.md`):
  installs the stack, proves BGE runs on the M2, and produces the cached registry
  embedding matrix + `build_registry_embeddings()`. Environment plumbing only.
- **Task B — this file:** the resolution logic that *consumes* that cached index —
  candidate generation, guardrails, pipeline wiring, tests.

Do not start Task B until Task A's deliverables exist (`data/cache/registry_embeddings.npy`
+ id index + a working `build_registry_embeddings()` in `src/embedding_resolve.py`).

**Direction chosen by the project owner (2026-07-24):**
- **Embeddings-first.** Net 2 is *semantic candidate generation* using a small local
  embedding model — NOT a generative LLM. A generative LLM is documented at the end
  only as a capped last resort, to be built only if real data proves it's needed.
- **No hard validation gate.** Build against synthetic evals (and real data if the
  owner supplies it). Real-data validation stays a strong recommendation, not a
  blocker. See "Honest caveat on data" below.

---

## The original goal (keep this in front of you)

**Consolidate and clean the DC OAG consumer-complaint records against the real DC
business registry, with minimal cost.** "Minimal cost" has three axes, and Net 2 is
designed to stay small on all three:

1. **Dollar cost** — embeddings run **locally, for free** (no API, no keys, no rate
   limits). This is the main reason embeddings were chosen over a hosted LLM.
2. **Risk cost** — false positives in *legal case data* are the most expensive
   failure this project can make. An embedding model **cannot hallucinate an
   entity** — it only ranks real registry rows by meaning, so every candidate it
   proposes already has a valid `entity_id`. This is its single biggest advantage.
3. **Complexity cost** — it slots into the existing architecture as a better
   *candidate generator* feeding the *same* guardrails. No new decision logic.

---

## Why Net 2 at all — and its honest scope

The deterministic pipeline + Foursquare already resolve the large majority of rows.
Net 2 targets one specific residual: **the right business IS in the registry, but
under a name whose *meaning* matches while its *spelling* doesn't**, so
character-level fuzzy matching (rapidfuzz WRatio) misses it. Examples:
- category/description → brand: "the cupcake shop in georgetown" → GEORGETOWN CUPCAKE
- public/trade name with different *words* than the registered name
- conversational phrasing with no clean brand token to fuzzy-match

**What embeddings CANNOT do (be honest about this):**
- They can't resolve a business that **isn't in the registry** — there's nothing to
  match to. (That's Foursquare's job, which surfaces such businesses as leads.)
- On very **short** names (1–2 words), sentence-embedding models are noisier than on
  full sentences — they may rank a semantically-adjacent-but-wrong business high
  ("Georgetown Cupcake" vs "Georgetown Bakery"). **This is why the address guardrails
  after candidate generation are non-negotiable** — embeddings *widen* the candidate
  net; the address checks are what keep it safe.

Net effect: embeddings are a strictly-additive **candidate source**, complementary to
fuzzy matching and Foursquare. They never make the final resolve/REVIEW decision on
their own — the existing guardrails do.

---

## Current state you're building on (all done, do not redo)

- **Net 0 — deterministic:** `src/clean_names.py` (WRatio fuzzy), `src/clean_addresses.py`
  (usaddress + OCR/intersection handling), `src/disambiguate.py` (address-assisted
  disambiguation + safety nets), `src/pipeline.py` (`process_complaints()` orchestrator).
- **Net 1 — Foursquare:** `src/api_resolve.py` + `enhance_with_api()` in pipeline.
  Rate-limited (200/day free). Validated on real live calls; guardrails hold.
- **Alias table:** `src/aliases.py` — expands terse nicknames ("BP", "CYM") before
  matching; used by BOTH the deterministic path and the Foursquare query.
- **Hardened guardrails (reuse these directly for Net 2 candidates):**
  - `address_consistency_check()` — verdicts `ok` / `house_number_mismatch` /
    `suffix_conflict` / `street_name_mismatch` / `registry_address_unverifiable`.
    The last one blocks resolving against junk registry addresses ("0 NW", "NW").
  - `conflicts_with_entered_address()` — quadrant/street one-sided check.
  - `lacks_distinctive_name_evidence()` — blocks generic-token-only matches.
- **Tests/evals:** 113/113 unit tests pass. `eval_dirty_cases_{1,2,3}` at 44/45,
  45/45, 21/21. Adversarial 43/50. Run: `PYTHONPATH=. .venv/bin/python -m pytest -q`
  and `scripts/eval_against_labels.py --labels <file>`.
- **Not a git repo.** Keys in gitignored `.env`. Caches/logs under gitignored
  `data/cache/` and `output/`.

---

## The A/B decision (recorded, don't relitigate)

| | **B: Embeddings (CHOSEN)** | A: Generative LLM (last resort) |
|---|---|---|
| Mechanism | Rank registry names by semantic similarity | Ask a model "which business is meant?" |
| Hallucination | **Impossible** (only ranks real rows) | Possible — needs guardrails to catch |
| Cost | **$0, local, no limits** | Hosted = per-token + rate limits, or heavy local GPU |
| Best at | in-registry semantic gaps | conversational refs / not-in-registry reasoning |

Lead with B. Only consider A if real-data validation later shows a meaningful volume
of conversational references that embeddings can't close (see appendix).

---

## Embeddings design (concrete)

**Model:** `BAAI/bge-small-en-v1.5` (384-dim), pinned and installed in Task A. The
cached registry matrix + id index and `build_registry_embeddings()` already exist —
Task B just loads them; do not rebuild that here.

**BGE query-side instruction — YOUR responsibility in Task B:** the cached corpus
(registry names) was embedded with **no prefix** (correct). At *query* time you must
prepend the query instruction to the **entered name only**:
`"Represent this sentence for searching relevant passages: "`, then embed (unit-
normalized) and cosine-compare against the cached matrix. Do NOT re-embed the corpus and
do NOT prefix it. Getting this backwards silently degrades ranking. (If quality is short
on very terse names, `all-MiniLM-L6-v2` is the symmetric fallback — but re-measure.)

**Per unresolved row:**
1. Embed the entered business name (after `normalize_name` / `expand_business_alias`),
   **with the BGE query prefix above.**
2. Cosine-similarity against the cached registry matrix; take top-K (start K=5).
3. Feed those K candidates into the **existing** machinery — `classify_match` style
   selection, then `address_consistency_check` + `conflicts_with_entered_address` +
   `lacks_distinctive_name_evidence`. A candidate that clears them resolves at a
   **hard-capped MEDIUM**, `resolution_notes = "embedding"`. Anything short surfaces
   as a lead / stays REVIEW. IDs are real by construction — never minted.

**Ordering vs Foursquare — DECIDED: embeddings run first.** Embeddings are free;
Foursquare costs quota. Running embeddings *before* Foursquare resolves some rows for
$0 and cuts API spend on the rest. Committed order:
**deterministic → embeddings → Foursquare → (Foursquare leads).**
They're complementary (embeddings only see the registry; Foursquare sees the real
world), so this ordering is a pure cost win, not a correctness tradeoff. Concretely:
`enhance_with_embeddings()` runs before `enhance_with_api()` in the pipeline, and
Foursquare should only receive rows still REVIEW/NO_MATCH after the embedding pass.

---

## Implementation guide

**Extend (already exists from Task A):** `src/embedding_resolve.py`
- `build_registry_embeddings(reference_df) -> (matrix, ids)` — DONE in Task A; reuse.
- **Add** `resolve_via_embeddings(unresolved_rows, reference_df, model=None) -> DataFrame`
  — same return shape as `resolve_via_foursquare` (updates merged back by index).
- Lazy-load the model; no-op/skip cleanly if `sentence-transformers` isn't installed
  (graceful degradation — never worse than baseline).

**Modify:** `src/pipeline.py`
- Add `enhance_with_embeddings(result_df, reference_df)` mirroring `enhance_with_api`.
- CLI flag `--use-embeddings` (default off). Compose cleanly with `--use-foursquare`;
  embeddings run first (see ordering above).

**Environment:** deps, install, hardware, and the cached matrix are all handled by
Task A (`HANDOFF_NET2_SETUP.md`). Task B assumes they exist and adds no new dependency.

**Testing:**
- Unit tests **mock the encoder** (monkeypatch `.encode` to return fixed vectors) so
  the suite downloads nothing and hits no model — mirror `tests/test_api_resolve.py`.
- Eval regression: re-run all three eval sets + adversarial; **scores must not drop**.
- **False-positive rate must be zero on eval sets** — verify every new embedding
  resolution by hand. Short-name noise makes this the critical metric.
- The 113 existing tests must stay green (Net 2 is additive).

---

## What to measure (success criteria)

- Before/after eval scores (must not decrease).
- New resolutions embeddings add that Foursquare didn't (the whole point).
- **False-positive rate (must be zero on evals).**
- Foursquare call reduction when embeddings run first (the cost win).
- One-time embed time + per-row latency (should be trivial after the cached matrix).

---

## Honest caveat on data (gate skipped, but don't forget)

Real OAG complaint data still isn't in the repo — every eval so far is synthetic. The
owner chose to skip the hard validation gate, so build against synthetic. But the
semantic residual embeddings target is exactly what synthetic data underrepresents, so
its *real* value remains unproven until measured on real complaints. If the owner
supplies a real sample, run deterministic → embeddings → Foursquare over it and
categorize the leftovers before investing further. This is also the only way to know
whether the generative-LLM appendix is ever worth building.

---

## Appendix — generative LLM (Option A), only if ever needed

Do **not** build this unless real data shows a meaningful volume of conversational
references embeddings can't close. If that day comes, the original design is intact in
`HANDOFF_GOAL3.md` lines 156–208: structured-JSON prompt, model options
(Mistral-7B-Instruct / Llama-3-8B-Instruct), and the non-negotiable guardrails
(validate every returned ID against the registry, cap at MEDIUM, never override script
blockers). Note the prior `claude_resolve.py` was removed for cost/latency — the same
risks apply. Prefer local/quantized inference over a hosted endpoint for minimal cost.

## Recommended model for the build session: Opus

Judgment calls in candidate thresholds, short-name false-positive control, and cache
invalidation warrant Opus's caution — this feeds a tool government staff rely on.
