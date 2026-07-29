# Net 2, Task A — Results (2026-07-25)

> **Status: Task B has since landed.** All three recommendations at the bottom of
> this document were adopted (`EMBEDDING_TOP_K = 20`, no absolute similarity
> threshold, explicit clone-tie handling). See the "Task B outcome" section
> appended at the end for what happened when they met real eval data.

Recorded deliverable for `HANDOFF_NET2_SETUP.md`. Task A is **complete**; Task B
(`HANDOFF_NET2.md`) is unblocked. Everything below was measured on the target
MacBook Air M2 (8 GB), not estimated.

## Environment

| | |
|---|---|
| `sentence-transformers` | 5.6.1 |
| `torch` | 2.13.0 |
| MPS (Metal) available | **True** — model runs on `mps:0`, not CPU |
| Model | `BAAI/bge-small-en-v1.5`, 384-dim, cached in `~/.cache/huggingface` |

`sentence-transformers>=3.0` added to `requirements.txt`. Install pulled 28 packages
(torch, transformers, scikit-learn, scipy et al).

## Build measurements

| Metric | Observed | Handoff estimate |
|---|---|---|
| One-time embed (18,042 rows) | **19.2 s** total, ~10 s of encoding | "seconds-to-a-minute" ✓ |
| Peak RSS during embed | **491 MB** | "<1 GB" ✓ |
| Matrix on disk | **26 MB** (float32) | "~27 MB" ✓ |
| Cache-hit load | **0.12 s**, no model load | — |
| Query latency | **62 ms/row** (encode + full 18k-row search) | — |

Memory pressure was a non-issue; the "close heavy apps" warning in the setup handoff
turned out to be unnecessary at this corpus size.

**6 of 18,048 registry rows were dropped** — their `registered_name` normalizes to
empty. So `ids` is parallel to the *matrix rows* (18,042), **not** to `reference_df`.
Task B must map back through `ids`, never by positional index into the frame.

## Cache invalidation — verified, not assumed

The fingerprint is `{n_rows, sha256(normalized names), model}`, hashing the strings
actually embedded rather than the source file's mtime/bytes. All three paths tested:

1. Unchanged registry → cache hit, model never loaded. ✓
2. One `registered_name` edited → cache correctly rejected. ✓
3. `MODEL_NAME` changed → cache correctly rejected (vectors from two models aren't
   comparable, so this must never silently mix). ✓

The fingerprint file is written **last**, so an interrupted build leaves a
missing/stale fingerprint and rebuilds, rather than serving a half-written matrix.

## Tokenizer casing (checked, since `normalize_name` upper-cases)

The BGE tokenizer is uncased: `GEORGETOWN CUPCAKE` and `georgetown cupcake` produce
**identical token ids**. Reusing the pipeline's `normalize_name` for the corpus costs
nothing in embedding quality.

## Smoke test — `scripts/embedding_smoke.py`

Top-5 neighbours are sane across all six queries. The headline cases:

| Query | Rank 1 | Score |
|---|---|---|
| "the cupcake shop in georgetown" | GEORGETOWN CUPCAKE LLC | 0.871 |
| "drugstore near dupont circle" | DUPONT CIRCLE PHARMACY | 0.822 |
| "corner market" | CORNER MARKET | 0.919 |
| "place that sells hardware and tools" | Annie's Hardware, LLC | 0.702 |
| "chinese food restaurant" | Howard China Restaurant | 0.771 |
| "barber shop for haircuts" | Like That Barber Shop | 0.794 |

"drugstore" → "PHARMACY" is the clearest proof of value: **zero shared characters**,
so no fuzzy-match score could ever bridge it. Same for "chinese food restaurant" →
MANDARIN CARRYOUT at rank 5. This is the residual Net 2 exists to catch.

## Three findings that matter for Task B

**1. Score gaps vary enormously by query type — a single global threshold will not work.**
Descriptive multi-word queries separate cleanly ("cupcake shop in georgetown": 0.871
then 0.756, a 0.115 gap). Category queries cluster flat ("hardware and tools": 0.702,
0.695, 0.695, 0.687, 0.675 — a 0.027 spread across five *different* businesses). A
cutoff that admits the second case admits near-arbitrary picks. Prefer a
**relative** margin (rank1 − rank2), or lean on the existing `TIE_SCORE_GAP` idea,
rather than an absolute cosine floor.

**2. The embedding index reproduces a known false positive — by design, and it's fine.**
"the cupcake shop in georgetown" ranks **CAFE GEORGETOWN [B14239] at #3 (0.749)**.
That is the exact business that caused the documented Foursquare false positive
(HANDOFF.md, Key Discovery #2). Live evidence that embeddings *will* propose
plausible-but-wrong neighbours, and confirmation that the address guardrails are
non-negotiable rather than belt-and-braces. Candidate generation is not resolution.

**3. The BGE query prefix barely changes ranking here — but it changes the scale.**
Ran with `--compare-prefix`. Ranking is near-identical with and without the
instruction; what shifts is the **absolute scores**, uniformly ~0.04 lower *with* the
prefix (cupcake 0.871 vs 0.909; dupont 0.822 vs 0.876). Two consequences:
- The prefix is implemented correctly per the model card and slightly demotes the
  CAFE GEORGETOWN trap (#3 with prefix vs #2 without), so keep it.
- **Any threshold Task B tunes is only valid for the prefixed query path.** Silently
  dropping the prefix later wouldn't break ranking loudly — it would inflate every
  score by ~0.04 and quietly loosen the gate. This is the "silent degradation" the
  setup handoff warned about, and it shows up as calibration drift, not bad results.

## Scope

Built: `src/embedding_resolve.py` (`build_registry_embeddings`, `embed_queries`,
`sentence_transformers_available`, cache/fingerprint helpers) and
`scripts/embedding_smoke.py`. `BGE_QUERY_PREFIX` lives in `embedding_resolve.py` so
the corpus and query sides can't drift apart.

Deliberately **not** built (Task B): `resolve_via_embeddings()`,
`enhance_with_embeddings()`, the `--use-embeddings` flag, guardrail integration,
resolution tests.

Regression check: **113/113 existing unit tests pass** after the install.

---

# Addendum — index probed against `api_test_cases.csv` (45 rows)

Ran the 45-row Foursquare stress set through the embedding index as a pure
**candidate-recall** probe (no resolution logic — Task B didn't exist yet).
Bucket A = C801–C818, terse aliases with a known expected entity. Bucket B =
C819–C845, exact registered names at deliberately wrong addresses.

## Recall: the right answer is reachable, but not at rank 1

| K | Bucket A recall (alias-expanded) |
|---|---|
| 1 | 8/18 |
| 5 | 15/18 |
| 10 | 16/18 |
| **20** | **18/18** |
| 50 / 200 | 18/18 (no further gain) |

Recall saturates at K=20. As a *candidate generator* this is better than the
Net 2 handoff predicted. The problem is entirely **selection**, not retrieval.

Raw entered name scored **5/18 @ K=5** vs **15/18** alias-expanded — on this set
most of the lift comes from `src/aliases.py`, not the embedding model. Since the
alias table already resolves those 15 deterministically at HIGH (HANDOFF.md
addendum D), embeddings add ~nothing *on this particular file*.

## Why tuning cannot close the rank-1 gap

**1. Identical names embed to identical vectors — a structural ceiling.**
9.8% of the registry (**1,777 rows across 614 name groups**) shares a
byte-identical normalized name: `STARBUCKS COFFEE` ×22, `COLONIAL PARKING INC`
×69, `LAZ PARKING MID-ATLANTIC LLC` ×25. This is why **20 of 27** Bucket B rows
scored `margin = +0.000` *exactly*. Not noise — degeneracy. No threshold, model
swap, or fine-tune separates two identical input strings.

**2. Score separation is inverted, so no absolute cutoff can work.**

| Bucket | Mean top-1 score |
|---|---|
| A — *should* resolve | 0.865 |
| B — *must* stay REVIEW | **0.935** |

The rows that must be blocked score **higher** than the rows that should
resolve. Any absolute cosine floor admitting Bucket A admits all of Bucket B.

**3. Every failure is a branch-selection problem, not a name problem.**
C804 `TJs Union Market` → Trader Joe's #819; C805 `Mickey D's Minnesota Ave` →
McDonald's; C812/C813 `BP Takoma` and `BP Anacostia` → *both* to BUSBOYS AND
POETS-BROOKLAND at margin +0.007. The brand is right and the location is wrong
in every case. Names cannot distinguish chain branches; only the address can.

**Fairness caveat:** this file is the worst case for embeddings by construction
— terse chain shorthand, built to stress Foursquare. Net 2's actual target
(descriptive, conversationally-worded references) does not appear in it. The
smoke test above shows the genuine wins ("drugstore" → PHARMACY, zero shared
characters). Do not generalize this file into "embeddings don't help."

## Consequences for Task B (all three adopted)

1. **K = 20**, not 5. Recall 15→18; candidates are free, guardrails decide.
2. **No absolute similarity threshold** — inverted on this data. Use the
   rank1−rank2 margin plus mandatory address corroboration.
3. **Explicit clone-tie rule (latent bug).** Among identical vectors
   `np.argsort` returns the lowest *row index*, which looks like a ranked
   decision but is an artifact of registry ordering — Task B would otherwise
   confidently pick an arbitrary Starbucks. If top candidates share a
   normalized name, the model has expressed **no preference**: the address must
   select, or the row stays REVIEW.

---

# Task B outcome (2026-07-25, same day)

**Shipped:** `resolve_via_embeddings()` (this file's module),
`enhance_with_embeddings()` in `src/pipeline.py`, `--use-embeddings` on both the
pipeline CLI and `scripts/eval_against_labels.py`, and
`tests/test_embedding_resolve.py`. Suite went 113 → **128 tests, all passing**.
Ordering committed as **deterministic → embeddings → Foursquare**, verified by
instrumentation: Foursquare receives only what embeddings leave unresolved.

## Eval gate: no regressions, and no gains

| Set | Deterministic | + Embeddings |
|---|---|---|
| eval_dirty_cases_1 | 44/45 | 44/45 |
| eval_dirty_cases_2 | 45/45 | 45/45 |
| eval_dirty_cases_3 | 21/21 | 21/21 |
| adversarial (50) | 43/50 | 43/50 |

**Across all five case sets the pass resolves 0 rows and surfaces 11 leads.**
That is the headline result and it should not be papered over.

## Selection rule, and why it is not "trust rank 1"

Retrieve K=20, run *every* candidate through the existing guardrails, resolve
only if **exactly one survives** *and* that survivor is tied to within
`EMBEDDING_TIE_EPSILON` (0.01) of the best-scoring candidate. Two extra gates:
the entered address must have a parseable street, and the usual blocking
verdicts apply.

This shape was forced by four false positives the first implementation produced:

| Row | Resolved to | Why it was wrong |
|---|---|---|
| C124 `Home Depot 901 Rhode Island NW` | RHODE ISLAND AVE BP | Street typed into the *name* field; the model matched the street, and the address guardrail *confirmed* it |
| C135 `some cvs in dc` @ `DC` | one arbitrary CVS of ~47 | No street on the entered side, so nothing corroborated |
| C314 `Anacostia Medical Supplies` | rank-16 candidate | The *correct* row ranked #1 at 0.944, was rejected by the name-evidence guard, and the scan cascaded downward |
| C040 `Walgreens on the west side` | a specialty-pharmacy branch | Every real Walgreens failed the address check; rank 5 survived |

C314/C040 are the **cascade bug from HANDOFF.md Key Discovery #2**, reproduced
in a new net. The tie window is the embedding-shaped fix: chain clones have
*identical* vectors so all are rank-1-equivalent, but a genuinely worse-ranked
candidate can never be rescued by a coincidentally-consistent address.

One self-inflicted bug worth recording: filtering candidates by the tie window
*before* counting survivors manufactured uniqueness out of ambiguity, turning
leads into resolutions (broke C030/C306). Ambiguity must be judged over the full
surviving set; the tie test applies only to the winner.

## Why zero gains, honestly

Every guardrail strong enough to stop those false positives also stops the true
positives, because on this data **whenever the address is specific enough to
disambiguate, the deterministic pipeline has already resolved the row** — and
when it isn't, nothing can resolve safely. Embeddings retrieve well (recall@20
= 18/18) and decide badly. That is a statement about *this* data, not about
embeddings: the descriptive, conversationally-worded references they genuinely
handle ("drugstore near dupont circle" → DUPONT CIRCLE PHARMACY, zero shared
characters) appear in **none** of the synthetic sets. Real complaint data
remains the only way to know their worth.

## Two findings that outrank the feature

1. **Contradictory eval labels.** `Anacostia Medical Supplies` is labelled
   `B14566 @ MEDIUM` in eval_1 (C028) but `REVIEW, blank` in eval_3 (C314) —
   the *more* specific address expected to resolve *less* confidently. Registry
   row `D00187 "Anacostia Medical Supply"` at that exact address looks like the
   real answer to both. Confirms HANDOFF.md Open Decision #7.
2. **`D00187` is unreachable by every net.** It ranks #1 at 0.944 but
   `lacks_distinctive_name_evidence` rejects it: ANACOSTIA and MEDICAL are both
   generic, and SUPPLY ≠ SUPPLIES as tokens. Closing that *deterministic*
   name-matching gap is a cheaper, more certain win than anything semantic.
