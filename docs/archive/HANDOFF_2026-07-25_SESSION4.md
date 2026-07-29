# Handoff: OAG Entity Cleaner — 2026-07-25 (session 4: reviewer app + queue)

**This is the current entry point.** Written for a fresh session with no prior
context. Read this fully before touching anything.

Supersedes `HANDOFF_2026-07-25.md`, which remains accurate as history for
session 3 (Net 2 / embeddings) and is still the best source for the embedding
implementation details. `HANDOFF.md` remains the source for the Foursquare
design rationale. Do not read all five handoff docs — read this one, then only
the section of an older one you actually need.

---

## 1. What this project is

A tool that standardizes messy business names/addresses from DC Office of the
Attorney General consumer-complaint data against the real DC business registry
(18,048 rows), so case data is consistent and searchable.

**Not a git repo.** There is no undo. Back up before destructive operations.

**Real OAG complaint data is expected Wednesday 2026-07-29 at the earliest.**
Every number in this repo is measured on synthetic data. This has been the #1
blocker for four sessions.

### Architecture in one sentence

Four layers propose candidate registry rows; **the same address/name guardrails
make every actual decision**, so no layer can resolve a row the guardrails
reject, and no layer can invent an `entity_id`. A fifth step — human review —
owns everything the guardrails refuse.

| Layer | File | Cost | Enabled by |
|---|---|---|---|
| 0a. Fuzzy name match | `clean_names.py` (rapidfuzz WRatio) | free | always |
| 0b. Address disambiguation | `disambiguate.py` | free | always |
| 2. Local embeddings | `embedding_resolve.py` | free, local | `--use-embeddings` |
| 1. Foursquare API | `api_resolve.py` | 200 calls/day | `--use-foursquare` |
| 3. **Human review** | `review.py` + `app.py` | a person's time | always |

---

## 2. Verified state (all measured 2026-07-25, not estimated)

| Metric | Value |
|---|---|
| Unit tests | **167/167 passing** (was 128 at session start) |
| eval_dirty_cases_1 | 44/45 |
| eval_dirty_cases_2 | 45/45 |
| eval_dirty_cases_3 | 21/21 |
| adversarial (50-row) | 43/50 |
| adversarial codex_3 (90-row) | 75/90 |

**Every eval number is byte-identical to the session-3 baseline.** This session
changed `src/pipeline.py`, and the evals were re-run specifically to prove the
change is decision-neutral. If you touch the pipeline, re-run all five.

### Commands

```bash
# tests
PYTHONPATH=. .venv/bin/python -m pytest -q

# the reviewer app
PYTHONPATH=. .venv/bin/streamlit run app.py

# eval (all eval CSVs live in data/synthetic/)
PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py \
    --labels data/synthetic/eval_dirty_cases_1.csv
# add --use-embeddings to exercise Net 2

# pipeline
PYTHONPATH=. .venv/bin/python -m src.pipeline --input <in.csv> --output <out.csv>
#   optional: --use-embeddings   (local, free)
#   optional: --use-foursquare   (needs: set -a && source .env && set +a)
```

`PYTHONPATH=.` and the `-m` module form are both **required** — the package uses
absolute imports.

---

## 3. What was built this session

### A. The reviewer app (`src/review.py` + rewritten `app.py`)

The pipeline leaves 30–60% of rows at REVIEW/NO_MATCH by design. That queue is
the product, and until now the only UI was a developer's one-row-at-a-time
tester. Two decisions the user made, which shape everything here:

- **Primary user is an OAG staffer, not the developer.** Plain language on
  screen, no jargon, guardrails against mis-clicks, resumable.
- **Cleaned CSV only.** Reviewer decisions are *not* exported as eval labels.
  This was offered (decisions match `EVAL_CSV_SPEC.md`'s schema exactly and
  would have generated the labeled dataset the project lacks) and the user
  declined. Do not rebuild it without asking.

`src/review.py` holds all queue logic and is unit-tested (37 tests). `app.py` is
presentation only — Streamlit scripts can't be imported under pytest.

**Buckets**, ordered by decidability (cheapest decision first). The queue is
sorted by this, not by CSV row order:

| Bucket | Meaning | Reviewer cost |
|---|---|---|
| `confirm` | A guardrail vetoed a named match; `suggested_entity_id` holds it | 1 click |
| `choose` | Several plausible registered businesses | 1 click |
| `verify` | Already matched at MEDIUM; wants a glance | bulk-acceptable |
| `lead` | Only evidence is who else is registered at that address | judgment |
| `search` | Nothing usable; manual registry search | expensive |
| `discard` | No usable name and no usable address | dismiss |
| `auto` | HIGH + resolved; never enters the queue | — |

Three modes: **Review a batch**, **Look up one business** (the original tester,
preserved), **Batch summary**.

Decisions persist to `output/review_decisions/<dataset>.json`, keyed on
`complaint_id`, written via a temp file and `os.replace` so an interrupted save
can't truncate completed work. `output/` is gitignored, which is correct —
reviewer decisions on real complaint data are confidential.

Export adds `final_entity_id` / `final_name` / `final_address` /
`review_status` / `review_note` / `reviewed_by` / `reviewed_at` and leaves every
pipeline column intact. Unreviewed rows export as `auto` or `pending`, never
blank — a blank would read as "a human rejected this."

**Verified end to end:** app boots and serves (HTTP 200); a simulated session of
45 rows → 23 auto + 22 queued → all decided → reloaded from disk → exported
works, and original columns survive.

### B. Pipeline change: vetoes now record what they rejected

**This is the change that made the queue useful, and the one to re-verify if
anything looks off.**

Three code paths veto a match. Only one recorded what it vetoed. Concretely:
`Pupatella Pizza @ 301 Massachussetts Ave NW` scored a **perfect 100** against
B08215, was discarded by the quadrant safety net, and reached the reviewer as
"nothing came close" — a dead end, when the tool had the answer and a stateable
objection (registered NE, complaint says NW).

Both `conflicts_with_entered_address` vetoes in `src/pipeline.py` now set
`suggested_entity_id` and `resolution_notes = "quadrant_conflict"`, matching
what the address-consistency path already did. `suggested_entity_id` is now
initialized at the top of the per-row loop (it used to be initialized
mid-loop, which would have clobbered the earlier writes).

**The generic-name veto (`lacks_distinctive_name_evidence`) deliberately still
records nothing.** When the only overlap with a candidate is generic
vocabulary there is no defensible business to show a reviewer, and offering one
would reintroduce exactly the coincidental matches that guard exists to
suppress. There is a test asserting this stays silent — don't "fix" it.

Effect on codex_3's queue: one-click `confirm` bucket **17 → 27**, no-evidence
`search` bucket **11 → 5**. Zero effect on any eval.

### C. Candidate quality: reuse the guard, don't invent a threshold

First implementation filtered alternates on score ≥ 80 and offered `Maketto` →
an entry literally named **"M"**, and `Georgetown Cupcake` → **"Georgetown
Public Affairs"**. WRatio inflates partial-word overlap. Fixed by running each
alternate through the pipeline's own `lacks_distinctive_name_evidence`: if the
pipeline wouldn't trust a name match, the queue doesn't propose it.

`ReviewContext.build(reference_df)` holds the doc-frequency index; it walks all
18,048 rows, so build it once (the app caches it with `st.cache_resource`).

---

## 4. Measured: how workable is the review queue

The one metric this project had never tracked. `queue_metrics()` reports
`lead_coverage` — the share of rows needing a person that arrive with something
concrete attached.

| File | needs review | workable | one-click `confirm` | `search` |
|---|---|---|---|---|
| codex_3 (90) | 65 | 92% | 27 | 5 |
| adversarial (50) | 37 | 92% | 13 | 3 |
| eval_dirty_cases_1 (45) | 22 | 68% | 0 | 5 |

**Correction to `HANDOFF_2026-07-25.md` §6.5**, which estimated leads reach only
~3 of 37 rows: these are not the same measurement. §6.5 counted only the
`address_registered_businesses` column; `lead_coverage` counts any concrete
candidate. The queue is far more workable than §6.5 implied, but it varies a lot
by input — eval_1 at 68% is the honest floor.

---

## 5. Diagnosis: the embedding layer (Net 2)

**Recall was already measured and is saturated.** `src/embedding_resolve.py:63-68`
and `docs/NET2_TASKA_RESULTS_2026-07-25.md`: **8/18 @ K=1, 15/18 @ K=5,
18/18 @ K=20**, flat thereafter. (An earlier claim in this session's
conversation that recall had never been measured was wrong.)

So the 0-resolutions result is **not** a retrieval failure. Every embedding
candidate must survive `lacks_distinctive_name_evidence` +
`address_consistency_check` + the quadrant check — the same guardrails that put
the row in REVIEW in the first place. The layer is structurally redundant with
what stands in front of it. The bottleneck is verification.

### Do not add addresses to the embedding

Asked and answered this session. The corpus is `normalize_name(registered_name)`
only, by design, and it should stay that way:

1. **It cannot help.** Recall is 100% at K=20. Address context could only change
   *ranking within the top 20*, and `EMBEDDING_TIE_EPSILON = 0.01` deliberately
   makes ranking nearly irrelevant — the address chooses among name matches the
   model rates equally and may never rescue a worse-ranked one.
2. **It would actively hurt.** Cosine cannot see the distinctions that matter in
   DC addresses. "301 Massachusetts Ave NE" and "301 Massachusetts Ave NW" are
   near-identical vectors, as are 1231 and 1321. Adding address text would raise
   the similarity of wrong-quadrant candidates — the most dangerous
   false-positive class in this dataset, and the reason
   `conflicts_with_entered_address` exists.

**Precedent:** the current design is the standard one. Record linkage has always
been blocking (cheap, recall-oriented candidate generation) followed by
comparison (expensive, precision-oriented). Dense retrieval is a modern blocking
key; LinkTransformer (arxiv 2309.00789) frames record linkage as exactly this.
The "concatenate every attribute into one embedded string" alternative is called
schema-agnostic ER, and the VLDB experimental analysis of pre-trained embeddings
for ER (vldb.org/pvldb/vol16/p2225-skoutas.pdf) flags the catch directly:
concatenated attributes "do not form actual sentences, even if they are treated
as such." Hybrid exact-plus-semantic is the recommended pattern for
identifier/numeric matching. You already have it.

**Recommendation: freeze the embedding layer.** It is the most intellectually
interesting part of this project and the lowest-yield. It needs no further
decision until real data says otherwise.

---

## 6. Diagnosis: the 15 codex_3 failures

Traced per-row this session with instrumented calls; the mechanical claims below
were independently verified.

**All 15 are real defects** — no suspect labels in this file. (The known-suspect
Anacostia label pattern lives in `eval_dirty_cases_1`/`_3`, not here.)

**Split: 10 too-conservative / 5 too-permissive.** The over-permissive rows are
C618, C630, C659, C675, C684 — a third of the failures, and the dangerous class
for legal data. Two of them (C675, C684) are rows the test author explicitly
wrote to *stay* REVIEW.

### The finding worth flagging hardest

The same entity fails in both directions:

- **C674** "Anacostia Medical Supply" @ Marion Barry Ave SE → expected
  MEDIUM/D00187, got REVIEW *(too conservative)*
- **C675** bare "Medical Supply" @ 1231 Marion Barry Ave SE → expected REVIEW,
  got HIGH/D00187 *(too permissive)*

So D00187 is **not** "unreachable by every net" as `HANDOFF_2026-07-25.md` §6.4
frames it. It is reachable by the *wrong* name and unreachable by the *right*
one. The name-evidence logic keys on the wrong signal. This reframes the
`SUPPLY`/`SUPPLIES` stemming fix that earlier handoffs recommend — one of these
two failures needs D00187 found *less* readily, so a naive "make it findable"
change trades one failure for another.

### Root-cause groups

| Group | Rows | Cause |
|---|---|---|
| A | C666, C667, C669 | `RIGGS` and `WASHINGTON` are both in `DC_NEIGHBORHOOD_WORDS`, so `is_distinctive_phrase` (`clean_names.py:188`) refuses phrase-rescue when *every* token is a neighborhood word — even a 100% exact self-match is ruled non-distinctive |
| B | C631, C682, C686 | OCR substitution is applied only to `AddressNumber`, never `StreetName`; mangled street tokens are compared raw against a fixed `_STREET_NAME_MATCH_THRESHOLD = 85` (`disambiguate.py:390`). Verified: `2LST`/`21ST` = 75.0, `STH`/`5TH` = 66.7, `MONORE`/`MONROE` = 83.3 |
| C | C676, C677, C680 | A candidate containing a distinguishing word absent from the input ("Grubb's **Care** Pharmacy") is admitted as same-brand, then ties on address with the true target at the same street address |
| D | C659, C684 | `is_intersection_address` (`clean_addresses.py:155-170`) has no "near N" or bare-landmark pattern, so the HIGH→MEDIUM cap never fires |
| E | C618 | `usaddress` mis-tags single-letter DC streets — verified: `parse_address("650 E St NW")` raises `RepeatedLabelError` (reads "E" as a compass direction, collides with "NW") and returns no `StreetName`, which `address_consistency_check` then waves through as "ok" |
| F | C630, C674 | No cross-street/block-proximity scoring exists; `_strip_cross_street_clause` discards the cross-street tokens entirely |
| G | C675 | "MEDICAL"+"SUPPLY" co-occur in only 9 registry names, under `GENERIC_TOKEN_MIN_ROWS = 15`, so the rarity floor calls a generic *category* phrase distinctive — the exact "Smoke Shop" case that function's own docstring warns about |

---

## 7. Recommendations, in the order I'd do them

### Before Wednesday — decidable now

1. **The safe codex_3 batch: Groups D, E, G, C (7 rows).** Every one of these
   *tightens* a guard or fixes a parse bug. None can create a false positive;
   D and E currently cause over-confidence, so fixing them makes the tool more
   conservative. Highest value per unit of risk in the repo.
2. **Group A (3 rows) — narrow.** An exact-whole-string exception to the
   neighborhood-word phrase block. Contained, but do **not** loosen
   `DC_NEIGHBORHOOD_WORDS` or `is_distinctive_phrase` generally — that list
   exists to close a false-positive class ("Georgetown Piano Bar" vs "Clyde's
   Georgetown").
3. **The OCR half of Group B (2 rows).** Extend the existing digit/letter
   substitution from house numbers to street-name tokens. Narrow and safe.

That is **12 of 15 rows with no loosening of any guard.** Gate each group on all
167 tests plus all five evals staying at baseline; stop if a group costs a
regression.

4. **Consolidate the five handoff docs into one roadmap** with a decidable-now
   list and a blocked-until-data list. Five partially-superseding documents is
   itself a source of project drag.

### Do not do

- **The other half of Group B.** Lowering the 85 street-name threshold to catch
  `MONORE`/`MONROE` at 83.3 would start passing genuinely different short DC
  streets as the same street — the wrong-adjacent-street failure mode this
  project has spent sessions closing. One row is not worth it. **Open question
  for the user:** is C686 worth revisiting anyway? Asked, not yet answered.
- **Group F (cross-street proximity).** The only fix that *unlocks* resolutions
  rather than tightening. Real work, real risk, and the test author's own notes
  list it as unbuilt. Defer past Wednesday.
- **Any embedding work.** See §5. Frozen.
- **Loosening the embedding tie window or filtering candidates before counting
  survivors.** Both were tried in session 3 and manufactured false positives —
  the Anacostia row resolved at rank 16.

### When real data lands (~2026-07-29)

1. Run a batch through the reviewer app and watch a real person use it. Every
   assumption in §4 is synthetic until then.
2. Measure `lead_coverage` on real rows. If it holds near 90%, the queue is
   productive; if it collapses toward eval_1's 68%, lead generation becomes the
   priority — and *that* is where embeddings could finally earn their place, as
   a lead generator where being approximately right is useful and being wrong is
   harmless.
3. Only then revisit thresholds, Foursquare quota/cost, and Group F.

---

## 8. Landmines — do not relearn these the hard way

1. **Never cascade to lower-ranked candidates**, in any layer. Foursquare
   learned it (Georgetown Cupcake, HANDOFF.md Key Discovery #2); embeddings
   reproduced it exactly (Anacostia at rank 16).
2. **BGE is asymmetric.** Corpus embedded with no prefix; query prefix applied
   at query time only. Getting it backwards degrades ranking *silently*.
3. **`ids` is parallel to the embedding matrix, not to `reference_df`.** 6 rows
   normalize to an empty name and are dropped.
4. **Absolute similarity is inverted on this data.** Rows that must stay REVIEW
   average 0.935 top-1; rows that should resolve average 0.865.
   `EMBEDDING_MIN_SIMILARITY = 0.60` is a noise floor, never a resolve threshold.
5. **Never ask for the Foursquare key in chat.** A previous key was pasted into
   a transcript and had to be rotated. Ask the user to populate `.env`
   themselves.
6. **`suggested_entity_id` feeds humans only.** It must never influence
   `entity_id` or `confidence`. There are tests on both halves of this.
7. **Re-run all five evals after any pipeline change**, even one you believe is
   additive. That is how this session proved §3.B was decision-neutral.

---

## 9. Files touched this session

| File | Change |
|---|---|
| `src/review.py` | **new** — queue logic, buckets, candidates, decision store, export |
| `tests/test_review.py` | **new** — 37 tests |
| `app.py` | rewritten; single-entry tester preserved as one of three modes |
| `src/pipeline.py` | quadrant vetoes record `suggested_entity_id` + note; `suggested_entity_id` initialized at top of loop |
| `tests/test_pipeline.py` | +2 tests (veto records; generic-name veto stays silent) |
| `README.md` | reviewer-app section; layer 5 in the architecture; two limitations |

Nothing was changed outside the project this session.

## Recommended model for the next session

**Sonnet** for §7's safe batch — well-scoped, clear pass/fail, and the risk
analysis is already done. **Opus** for anything touching the guardrails
directly, for real-data validation, or for the Group F design, where
false-positive judgment is the whole job.
