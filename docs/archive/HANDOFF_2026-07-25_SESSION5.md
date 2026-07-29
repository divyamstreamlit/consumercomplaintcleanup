# Handoff: OAG Entity Cleaner — 2026-07-25 (session 5: review of the reviewer app)

**This is the current entry point**, but it is short by design. Everything
about what this project *is*, how it is architected, and what is still open
lives in `HANDOFF_2026-07-25_SESSION4.md` and is unchanged. Read that one for
context; read this one for what moved.

Session 5 did no feature work. It reviewed the code session 4 shipped —
`src/review.py` and `app.py`, the newest surface and the one with no test
coverage on its presentation half — and fixed what the review found.

---

## Verified state

| Metric | Value | Change |
|---|---|---|
| Unit tests | **177/177 passing** | +10 (all new, regression tests) |
| eval_dirty_cases_1 | 44/45 | unchanged |
| eval_dirty_cases_2 | 45/45 | unchanged |
| eval_dirty_cases_3 | 21/21 | unchanged |
| adversarial codex_4 (50-row) | 43/50 | unchanged |
| adversarial codex_3 (90-row) | 75/90 | unchanged |

All five evals were captured before the changes and re-run after: **byte-identical**.
These fixes are decision-neutral (landmine #7 honoured).

App re-verified: imports clean, boots headless, serves HTTP 200.

---

## What the review found, and what was done

### 1. A rejected match became the pre-selected answer *(the serious one)*

`enhance_with_embeddings` / `enhance_with_api` write `entity_id` through
`_merge_updates` but never touched `suggested_entity_id`. Inside
`process_complaints` those two are mutually exclusive — a veto sets one and
clears the other — so this could not arise there. Through an enhancement pass
it could: a row vetoed by the quadrant net (`suggested_entity_id` = the
rejected entity) and then *resolved* by a later pass ended up carrying both,
with `resolution_notes` overwritten from `quadrant_conflict` to
`embedding`/`foursquare` — a veto with no stated reason.

The row buckets to `verify`, and `candidates_for_row` puts the **withheld**
candidate first, above the actual match, labelled "the tool's own best match,
held back for the reason above". First is the radio's default, and
`source="withheld"` is in `app.py`'s accept set — so it was one click from
recording the wrong-quadrant business the safety net exists to reject.

Reproduced before fixing. Latent today only because embeddings resolve 0 rows;
`--use-foursquare` could reach it now.

**Fix:** `_merge_updates` clears `suggested_entity_id` on any row where a pass
sets `entity_id` — the same reasoning `process_complaints` already applies when
disambiguation rescues a vetoed row. Scoped to resolved rows only; a row the
pass skips keeps its held-back match. Two tests, one per half.

### 2. Duplicate `complaint_id` silently merged two rows' decisions

`row_key` trusted `complaint_id` for uniqueness. Two rows sharing an ID
collided in `DecisionStore`, so deciding one wrote the other's verdict too.
**One complaint naming several respondent businesses is an ordinary shape for
OAG data**, so this was likely to land the moment real data did.

**Fix:** `duplicate_complaint_ids()` detects repeats; `add_review_columns`
suffixes only the colliding keys by position (`C1#0`, `C1#1`), leaving unique
IDs untouched so resumability is unaffected for everything else. `app.py` warns
the reviewer and explains the row-order caveat.

### 3. `DecisionStore.load` crashed on schema drift

It caught `JSONDecodeError`/`OSError`, but `Decision(**value)` raises
`TypeError` on an unexpected key — so the docstring's own promise ("a corrupt
store must not block review") failed the moment a field was added to
`Decision`, taking the app down on a store holding completed work.

**Fix:** drop unknown fields, skip entries missing `row_key`/`action`, and
return cleanly on a non-dict payload. Losing one stale attribute beats losing a
paralegal's afternoon.

### 4. Consumer free text was interpolated into `unsafe_allow_html`

`render_entered`, `render_field`, `render_alternates` and
`render_address_leads` dropped complaint text straight into markup. Verified
that `<img src=x onerror=...>` passed through intact. Beyond injection, an
ordinary name containing `<` or `&` rendered wrong for the reviewer.

**Fix:** a single `_safe()` helper wrapping `html.escape`, applied at every
interpolation in those helpers.

### 5. Minor: bucketing context wasn't forwarded

`queue_frame` / `apply_decisions` / `progress` called `add_review_columns`
without a `context`, so `named_alternates` skipped its evidence filter and a
row could bucket differently there than in the app. Harmless today because
`run_pipeline` precomputes the column — a trap for the next caller. All three
now accept and forward `context`.

---

## Files touched

| File | Change |
|---|---|
| `src/pipeline.py` | `_merge_updates` clears a veto the resolving pass supersedes |
| `src/review.py` | `duplicate_complaint_ids()`; positional suffix for colliding keys; tolerant `DecisionStore.load`; `context` forwarded through `queue_frame`/`apply_decisions`/`progress` |
| `app.py` | `_safe()` escaping in all four render helpers; duplicate-ID warning |
| `tests/test_review.py` | +8 tests |
| `tests/test_pipeline.py` | +2 tests |

---

## What is still open

Unchanged from `HANDOFF_2026-07-25_SESSION4.md` §7. Nothing there was started
this session. In particular:

1. **Real complaint data (~2026-07-29)** — still the #1 blocker, still the
   thing every number here is waiting on.
2. **The codex_3 safe batch (groups D, E, G, C — 7 rows, then A and the OCR
   half of B for 12 of 15)**. Fully specified in §7, risk analysis already
   done, not begun.
3. **Consolidating the handoff docs** — §7.4 called five partially-superseding
   documents a source of project drag. This file makes six. It is deliberately
   short and delegates rather than restates, but the consolidation is still
   owed.
4. Embedding layer stays **frozen** (§5).
