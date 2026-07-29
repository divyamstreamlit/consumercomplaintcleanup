# Handoff: Net 2 — Task A, Model & Embedding Infrastructure Setup

> **✅ COMPLETED 2026-07-25.** This is the design doc; the work is done. Measured
> results (embed time, RAM, cache invalidation, smoke test) are in
> `docs/NET2_TASKA_RESULTS_2026-07-25.md`. Current entry point:
> `HANDOFF_2026-07-25.md`.

This is a **small, self-contained setup task**, split off from the Net 2 build so the
environment plumbing is proven before any resolution logic is written. It is the
**prerequisite** for `HANDOFF_NET2.md` (Task B, the resolution logic). When this task
is done, Task B starts from a working, cached embedding index and never has to touch
torch installs or model downloads.

**Scope boundary — what this task does NOT do:** no pipeline integration, no
resolve/REVIEW decisions, no guardrails, no `--use-embeddings` flag. Only: install the
stack, prove the model runs on this machine, embed + cache the registry, and smoke-test
that similarity search returns sensible results. All decision logic is Task B.

---

## Why embeddings at all (one paragraph of context)

The full rationale lives in `HANDOFF_NET2.md`. Short version: Net 2 adds a **local,
free, no-hallucination semantic candidate generator** — a small embedding model that
ranks the real DC registry rows by *meaning* so the resolution logic (Task B) can catch
cases where the right business is in the registry under a differently-*worded* name that
character-level fuzzy matching misses. Embeddings only ever propose real registry rows,
so they cannot invent an entity. Minimal cost on all three axes: dollars ($0/local),
risk (no hallucination), complexity (feeds existing guardrails).

---

## Target hardware (confirmed)

**MacBook Air M2, 8 GB RAM, ~130 GB free.** Comfortable for this model:
- ~130 MB model file, ~27 MB registry matrix, <1 GB peak RAM for the one-time embed.
- Uses Apple MPS (Metal) via torch — the one-time 18k-row embed is seconds-to-a-minute.
- 8 GB is tight for macOS generally; close heavy apps (browser tabs) during the initial
  embed to avoid memory pressure. Runtime after caching is trivial.
- Note for later: this machine **cannot** comfortably run a local generative 7B model —
  irrelevant to this task, but it's why Net 2 is embeddings, not an LLM.

---

## Model (pinned): `BAAI/bge-small-en-v1.5`

33.4M params, 384-dim, ~130 MB. Chosen for stronger retrieval quality than
`all-MiniLM-L6-v2` at nearly the same footprint (matters for short, ambiguous business
names). Loads via `sentence-transformers`.

**BGE gotcha — build the cache the RIGHT way (this is the one thing to get correct in
this task):** BGE v1.5 is *asymmetric*. It expects a query instruction on the **query
side only**, never the corpus side.
- **In THIS task**, you are embedding the **corpus** (the registry names) → **embed them
  as-is, with NO prefix.**
- The query-side instruction (`"Represent this sentence for searching relevant
  passages: "` prepended to the *entered* complaint name) is applied later, in Task B,
  at query time — NOT baked into the cached matrix.
- **Normalize all embeddings to unit length** so cosine similarity == dot product.

If you prefix the corpus by mistake, every downstream ranking is subtly wrong and Task B
will chase a phantom bug. Get this right here.

---

## Steps

1. **Add dependency & install.** Add `sentence-transformers` to `requirements.txt`
   (pulls in `torch`, ~1–2 GB installed — one-time disk cost, $0 to run). Install into
   the existing `.venv`. Verify torch sees MPS:
   `.venv/bin/python -c "import torch; print(torch.backends.mps.is_available())"` → `True`.

2. **Load the model & confirm it runs.** First load downloads the weights (cached under
   `~/.cache/huggingface`). Embed one string, print the vector shape (expect 384).

3. **Build the registry embedding cache.** Write a small, reusable builder (this becomes
   `build_registry_embeddings()` that Task B imports — put it in `src/embedding_resolve.py`
   so Task B extends the same file, but keep this task's code limited to building/caching):
   - Read `data/reference/dc_businesses.csv` (~18,048 rows).
   - Normalize each `registered_name` with the existing `normalize_name` (from
     `src/clean_names.py`) for consistency with the rest of the pipeline. Embed the
     corpus **with no BGE prefix**, normalized to unit length.
   - Persist `data/cache/registry_embeddings.npy` (the matrix) + `data/cache/registry_embeddings_ids.json`
     (parallel `entity_id` list, same row order). Ensure `data/cache/` is gitignored (it
     already is).
   - **Cache invalidation:** store a fingerprint of the registry (row count + a hash of
     the file, or mtime) alongside the cache; rebuild only when it changes. Never
     silently serve a stale matrix against a changed registry.

4. **Smoke test (prove it works).** A throwaway script (or `scripts/embedding_smoke.py`):
   embed a handful of query names **with the BGE query prefix**, cosine against the
   cached matrix, print top-5 `(registered_name, score)` for each. Try a few where the
   right answer is known but *worded differently* than the registry, e.g.:
   - "the cupcake shop in georgetown" → expect GEORGETOWN CUPCAKE near the top
   - "corner market" / a category-ish phrase → eyeball whether neighbors are sane
   Record: does it surface plausible semantic neighbors? Note the one-time embed time and
   peak RAM you observed on the M2.

---

## Deliverables (what Task B consumes)

- `sentence-transformers` installed in `.venv`; MPS confirmed working.
- `data/cache/registry_embeddings.npy` + `registry_embeddings_ids.json` + a fingerprint
  for cache invalidation — all gitignored.
- `build_registry_embeddings(reference_df) -> (matrix, ids)` in `src/embedding_resolve.py`,
  with load-from-cache / rebuild-on-change behavior. Corpus embedded with **no prefix**,
  unit-normalized.
- A recorded smoke-test result (top-5 neighbors for a few queries) confirming similarity
  search is sane, plus observed embed time / RAM.

**Explicitly NOT in this task:** `resolve_via_embeddings()`, `enhance_with_embeddings()`,
the `--use-embeddings` flag, guardrail integration, tests of resolution behavior. Those
are Task B (`HANDOFF_NET2.md`).

## Recommended model for this session: Sonnet is fine

This is well-scoped environment/infra work with one correctness trap (corpus-side, no
prefix). No pipeline judgment calls — those are Task B, where Opus is recommended.
