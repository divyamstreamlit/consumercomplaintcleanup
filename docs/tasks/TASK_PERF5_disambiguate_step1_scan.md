# Task PERF-5 — Cut `disambiguate_by_address`'s Step 1 registry scan

**Serves:** clustering-performance track. This is the largest remaining cost in
the run and the last large one that is fixable without changing behavior.
**Depends on:** nothing. Rows 9–12 are already landed; this builds on the
indexes they introduced but does not require any new task to land first.
**Read first:** `EVAL.md` — Rule 1, the scoreboard (rows 9–12), and the
subsection *"Investigation notes — `disambiguate_by_address` profile,
2026-08-15"*, which is where every number in this brief comes from. Then this
brief. `docs/tasks/TASK_PERF1_hoist_name_index.md` is worth skimming for the
house pattern; it is the brief this one is modelled on.

**This brief carries no status.** Done-ness lives in `EVAL.md`'s scoreboard.

**Scope discipline:** this task changes **two source files** (`src/disambiguate.py`,
`src/pipeline.py`) and **two test files**. If you find yourself editing a third
source file — especially `src/suggestions.py`, which has one of the same defects
and is deliberately fenced off — stop and re-read *"What this brief does not
decide"*.

---

## Outcome

`disambiguate_by_address`'s Step 1 candidate scan stops rebuilding, on every
one of its 701 calls, work that is either constant for the call or constant for
the entire run — and stops paying pandas to construct 11.3 million row tuples
it never reads.

Output does not change — not "does not regress", **does not change**, byte for
byte, on every eval set. The 1,605-row clustered run drops from **128.1 s to
≈ 80 s**.

Unlike PERF-4 (`process.cdist` batching, parked — see `EVAL.md`), this change is
**equivalent by construction**: it is pure hoisting plus a cheaper way to walk
the same data, with no scorer swap, no new comparison, and no tie-break change.
The byte-identical gate that governed rows 9–12 still applies and still passes.

---

## The defect

`src/disambiguate.py:928–938`, the Step 1 scan:

```python
input_tokens = _significant_tokens(name)
brand_candidates = []
for row in reference_df.itertuples(index=False):          # <-- 18,048 rows
    has_distinctive, is_exact = _distinctive_overlap(
        input_tokens,
        registry_tokens[row.entity_id],                   # <-- only field read
        doc_freq, name_index,
        use_phrase_rescue=True, phrase_index=phrase_index,
    )
    if has_distinctive:
        brand_candidates.append((row, is_exact))
```

627 of the 701 calls reach this loop (the rest exit on the blank-name /
blank-street guard at line 899 or the disjunctive-address guard at line 902),
so it runs 627 × 18,048 = **11.3 M iterations per run**. Three independent
defects live in those iterations.

### (a) `itertuples` builds a 7-field row tuple to read one field — 35.0 s

The loop body reads exactly one attribute, `row.entity_id`, and uses it only to
index `registry_tokens`. `row` itself is used solely on the branch where the
candidate survives, which is rare.

`reference_df.itertuples(index=False)` nevertheless materialises all seven
columns per row. Six of them (`entity_id`, `registered_name`, `address_line1`,
`city`, `state`, `business_type`) are **Arrow-backed string columns** — this
project runs pandas 3.0.3 / pyarrow 24.0.0, and pandas 3.0 made `str` an
Arrow-backed dtype by default. Iterating such a column goes through
`ArrowExtensionArray.__iter__`, which is a Python-level loop calling `.as_py()`
on every element:

```python
# .venv/lib/python3.12/site-packages/pandas/core/arrays/arrow/array.py:819
def __iter__(self) -> Iterator[Any]:
    ...
    for value in self._pa_array:
        val = value.as_py()
```

6 columns × 11.3 M rows = **67.9 M arrow→Python scalar conversions**, and that
single line is the largest entry in the profile.

> This defect is **newer than the code that contains it.** The loop was
> reasonable against NumPy-object string columns; it became expensive when the
> project moved to a pandas version that stores strings in Arrow. Nothing in
> `disambiguate.py` changed to cause it. Do not treat it as an old mistake —
> treat it as a dtype-driven regression that no test could have caught,
> because behavior never changed.

`registry_tokens` is already keyed by `entity_id`, so iterating **it** instead
of the DataFrame skips all of this. `reference_by_id` — which
`process_complaints` already builds and threads (`src/pipeline.py:99, 499`) —
supplies the full row for the handful of survivors.

### (b) The input side of `_distinctive_overlap` is loop-invariant — 11.8 s

`src/disambiguate.py:239` and `:276`:

```python
stripped_input   = {_strip_trailing_possessive(t) for t in input_tokens}
distinctive_input = {t for t in input_tokens if not is_generic_token(t, doc_freq)}
```

Both depend only on `input_tokens`, which is fixed for the whole call. They are
rebuilt **18,048 times per call** instead of once.

### (c) The registry side is *run*-invariant — 12.1 s

`src/disambiguate.py:240` and `:277`:

```python
stripped_ref    = {_strip_trailing_possessive(t) for t in ref_tokens}
distinctive_ref = {t for t in ref_tokens if not is_generic_token(t, doc_freq)}
```

`ref_tokens` comes from `registry_tokens`, and `doc_freq` is a once-per-run
index. So both derived sets are pure functions of things that never change
during a run: **18,048 computations per run, currently done 11.3 M times.**

This is the same defect shape as rows 9–12, one level deeper — the fourth time
this track has found it. Together (b) and (c) are most of the 66.0 M `re.sub`
and 65.6 M `is_generic_token` calls in the profile.

---

## Measured baseline — 2026-08-15, do not re-derive

Reproduce with `.venv/bin/python -u scripts/profile_disambiguate.py`. It
captures the 701 real `(name, address)` argument pairs from a live clustered
run, caches them to `scripts/.disambig_calls.json` (gitignored), and replays
them offline. **You do not need to re-run any of this to start work.**

Full clustered run on `data/eval/cluster_labels_v1.csv` (1,605 rows) against the
18,048-row registry: **128.1 s.** (Scoreboard row 12 records 129.2 s; run-to-run
noise is a second or two. Either is a fine "before".)

`disambiguate_by_address` in isolation: **62.3 s across 701 calls, 88.9 ms/call.**

cProfile of the replay, top entries by `tottime` (2.1× instrumentation
overhead — use for ranking, not absolute numbers):

| | ncalls | tottime |
|---|---:|---:|
| `pandas/arrow/array.py:819(__iter__)` | 67,905,354 | 32.0 s |
| `_distinctive_overlap` | 11,316,096 | 26.9 s |
| `disambiguate_by_address` itself | 701 | 12.3 s |
| `re.Pattern.sub` | 66,021,996 | 11.5 s |
| `is_generic_token` | 65,625,469 | 11.1 s |
| `_strip_trailing_possessive` | 65,603,814 | 8.3 s |

Cumulative ablation of the Step 1 scan alone (`--ablate`):

| Variant | After | Saved |
|---|---:|---:|
| v0 as shipped | 68.8 s | — |
| v1 + (a) iterate the token dict | 33.7 s | **−35.0 s** |
| v2 + (b) hoist input-side invariants | 21.9 s | **−11.8 s** |
| v3 + (c) precompute registry side | 9.8 s | **−12.1 s** |

Confidence distribution on the baseline run — **pin these, they must not move**:
`HIGH 1,361 · REVIEW 234 · MEDIUM 7 · NO_MATCH 3`.

Stage 0a + 0b clustering is 0.13 s of the run. It is not in scope and must not
be touched.

---

## Research — why `itertuples` costs this, and what else was measured

Row-iteration alternatives, timed over the real 18,048-row registry, 20 passes
each. **These were measured on this machine against this data; do not
substitute figures from blog posts, several of which disagree with them.**

| Approach | ms/pass | vs. `itertuples` |
|---|---:|---|
| `itertuples(index=False)`, reading one field | 42.79 | baseline |
| `itertuples(index=False)`, reading all 7 fields | 44.40 | 1.04× slower |
| `df["entity_id"].tolist()` | **0.45** | **95× faster** |
| `zip(*[df[c].tolist() for c in df.columns])` | 4.95 | 8.6× faster |
| `df.to_numpy(dtype=object).tolist()` | 5.35 | 8.0× faster |
| `df.to_dict(orient="records")` | 67.11 | **1.6× SLOWER** |

Two things worth internalising:

- **Reading one field costs almost exactly what reading all seven costs**
  (42.79 vs. 44.40 ms). The expense is materialising the row, not touching the
  attributes. This is why "just read fewer fields" is not a fix and why the
  only real fix is not building the tuple at all.
- **`to_dict(orient="records")` is *slower*, despite being widely recommended
  as an `itertuples` speed-up.** It was measured and rejected. If you find
  yourself reaching for it, this is why not.

**Alternatives considered and rejected for this task — do not revisit:**

| Option | Why not |
|---|---|
| `zip(*[df[c].tolist() ...])` over the registry | 8.6× better than today, but still walks all 18,048 rows building tuples we then discard. Iterating `registry_tokens` directly is ~95× better and needs no new data structure. Strictly dominated. |
| `df.itertuples(index=False, name=None)` (plain tuples) | Avoids the namedtuple class but not the six arrow→Python conversions, which are the actual cost. Also replaces every `row.entity_id` with a brittle positional index. |
| Convert the registry to NumPy-object dtype at load | Fixes this loop by pessimising everything else (memory, and every vectorised path in the codebase). Reaches outside this function to fix a problem local to it. |
| Inverted index: token → candidate `entity_id`s | Would make Step 1 sublinear rather than merely cheap, and is the right long-term answer. But it changes *which* candidates are considered and in what order, so it cannot be verified by a byte-identical diff. It is a separate task with real equivalence risk. **Not this one.** |
| Cache `_distinctive_overlap` results with `@lru_cache` | Keys are sets (unhashable), and a `frozenset` conversion per call costs more than the work it saves. Also carries the same cache-validity hazard rows 9–12 rejected. |
| Inline `_distinctive_overlap` into the Step 1 loop | Measured: buys ~3.5 s more (77.0 s vs. 80.5 s) by eliminating 11.3 M function calls. **Rejected** — it forks a function with four other callers into two copies that must be kept in sync forever. 3.5 s is not worth that. See "Design" below. |

---

## Design — settled 2026-08-15, do not redesign

Three pieces, all of them the pattern this codebase already uses everywhere:
an optional precomputed value, keyword-only, with a build-it-yourself fallback
when omitted.

1. **`OverlapTokens`** — a `NamedTuple` bundling a token set with the two sets
   derived from it (`stripped`, `distinctive`).
2. **`build_overlap_index(reference_df, doc_freq, registry_tokens=None)`** —
   returns `dict[entity_id, OverlapTokens]`. Built once per run alongside
   `registry_tokens` / `phrase_index`, threaded through `pipeline.py` exactly
   like they are. Costs **0.10 s** to build.
3. **`_distinctive_overlap` gains two keyword-only params**, `input_pre` and
   `ref_pre`, each `OverlapTokens | None`.

`disambiguate_by_address` then computes the input side **once**, iterates
`overlap_index` instead of the DataFrame, and materialises a row from
`reference_by_id` only for candidates that survive.

**`_distinctive_overlap` stays one function with its existing signature
intact.** It has four other callers —
`lacks_distinctive_name_evidence` (`disambiguate.py:657`),
`references_known_brand` (`disambiguate.py:702`),
`suggest_for_row` (`suggestions.py:187`), plus
`tests/test_disambiguate.py:204` and two `scripts/` probes. None of them passes
precomputed tokens, none of them changes, and none of them may get slower.

> **The single most important correctness detail in this task.** In the current
> function, `distinctive_input` / `distinctive_ref` are built **lazily**, below
> the two early returns, so a call that resolves on the exact-overlap path
> never pays for them. If you precompute them eagerly at the top of the
> function, every caller that hits the early return — including
> `suggest_for_row`, which calls this 18,048 times per call — gets *slower*.
> **Keep the `distinctive_*` assignments exactly where they are in the body.**
> The fallback expression goes on those lines; it does not move above them.

---

## Equivalence evidence — already established, do not re-run to decide

The design below was implemented as a patch, run end-to-end, and diffed. You
are reproducing a known-good result, not discovering one.

- **Full clustered run, this exact design (function preserved, not inlined):
  80.5 s, output byte-identical to the 128.1 s baseline CSV.**
- The faster inlined variant was also measured (77.0 s, also byte-identical)
  and rejected on maintainability, as recorded above.
- At the function level, all 701 replayed calls return `DisambiguationResult`
  objects equal to the current implementation's — **0 mismatches**.
- The end-to-end byte-identical diff covers `suggest_for_row`,
  `lacks_distinctive_name_evidence` and `references_known_brand` too, since all
  three run inside that pipeline and their contributions to the output matched.

**Two invariants this rests on. Both must survive your edit:**

1. **`registry_tokens` insertion order is load-bearing.** It is built from
   `reference_df.itertuples()` in row order, and `brand_candidates` inherits
   that order. `scored.sort(...)` at line 962 is Python's stable sort, so
   candidates with equal address scores keep registry order, and *that* decides
   which of 845 duplicate-name registry rows wins a tie. `build_overlap_index`
   must preserve `registry_tokens`' iteration order exactly — build it with a
   plain dict comprehension over `registry_tokens.items()`. Do not sort, do not
   round-trip through a set, do not rebuild it from `reference_df` in a
   different order.
2. **The empty-`exact_shared` phrase-rescue call must be preserved.** When
   `exact_shared` is empty, the current code still calls
   `is_sole_brand_phrase(set(), phrase_index, doc_freq)` once per registry row.
   Its result cannot depend on the row, so it is wasted work — but removing it
   is a behavior change unless you first prove it always returns `False`.
   **Leave it in.** It is listed under "does not decide" as a follow-up.

---

## Change 1 — `src/disambiguate.py`

### 1a. Add `OverlapTokens` and its two builders

`NamedTuple` is not currently imported here; add it to the existing `typing`
import. Place these immediately after `build_registry_token_index` (line ~166),
so the two registry indexes read together.

```python
class OverlapTokens(NamedTuple):
    """A token set plus the two sets _distinctive_overlap derives from it.

    `stripped` is the possessive-folded form (_strip_trailing_possessive) used
    for exact-overlap matching; `distinctive` is the non-generic subset used
    for the fuzzy-typo fallback. Both are pure functions of `tokens` (and, for
    `distinctive`, of doc_freq), so on the REGISTRY side they are invariant for
    a whole run -- see build_overlap_index. On the INPUT side they are
    invariant for one disambiguate_by_address call.
    """

    tokens: set
    stripped: set
    distinctive: set


def precompute_overlap(tokens: set, doc_freq: dict) -> OverlapTokens:
    """Derive the two sets _distinctive_overlap would otherwise rebuild inline."""
    return OverlapTokens(
        tokens=tokens,
        stripped={_strip_trailing_possessive(t) for t in tokens},
        distinctive={t for t in tokens if not is_generic_token(t, doc_freq)},
    )


def build_overlap_index(reference_df, doc_freq: dict, registry_tokens: Optional[dict] = None) -> dict:
    """Build the registry's precomputed overlap sets: entity_id -> OverlapTokens.

    disambiguate_by_address's Step 1 scan rebuilt these for every one of the
    registry's 18,048 rows on every one of its 701 calls -- 11.3M times per run
    for 18,048 distinct values. Same defect shape as build_registry_token_index
    (scoreboard row 10) and build_name_choices (row 9), one level deeper.
    Measured at 12.1s of the Step 1 scan's 68.8s; this index costs 0.10s.

    CONTRACT: iteration order is inherited from `registry_tokens` and is
    load-bearing -- brand_candidates inherits it, and Python's stable sort in
    disambiguate_by_address then lets it decide ties among the 845 duplicate
    registered_name rows. Do not reorder.
    """
    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)
    return {
        entity_id: precompute_overlap(tokens, doc_freq)
        for entity_id, tokens in registry_tokens.items()
    }
```

### 1b. `_distinctive_overlap` — add the two optional params

Signature becomes (positional params unchanged, two keyword-only additions):

```python
def _distinctive_overlap(
    input_tokens: set,
    ref_tokens: set,
    doc_freq: dict,
    name_index: Optional[dict] = None,
    use_phrase_rescue: bool = False,
    phrase_index: Optional[dict] = None,
    *,
    input_pre: Optional[OverlapTokens] = None,
    ref_pre: Optional[OverlapTokens] = None,
) -> tuple[bool, bool]:
```

Add to the docstring:

```
`input_pre` / `ref_pre` (precompute_overlap / build_overlap_index) supply the
possessive-stripped and non-generic token sets this function otherwise derives
inline. Pass them when scanning many registry rows against one entered name --
disambiguate_by_address's Step 1 does, which is 11.3M calls per run. Omitted,
they are derived here exactly as before, so all other callers are unaffected.

CONTRACT: a supplied input_pre/ref_pre MUST have .tokens equal to the
input_tokens/ref_tokens passed alongside it. Neither is revalidated.
```

Then change exactly **four lines** in the body. Nothing else moves — in
particular the two `distinctive_*` lines stay below the early returns:

```python
    # line ~239-240, was two set comprehensions
    stripped_input = (input_pre.stripped if input_pre is not None
                      else {_strip_trailing_possessive(t) for t in input_tokens})
    stripped_ref = (ref_pre.stripped if ref_pre is not None
                    else {_strip_trailing_possessive(t) for t in ref_tokens})

    # ... exact_shared, the generic check, and the whole use_phrase_rescue
    #     block are UNCHANGED ...

    # line ~276-277, still here, still after the early returns
    distinctive_input = (input_pre.distinctive if input_pre is not None
                         else {t for t in input_tokens if not is_generic_token(t, doc_freq)})
    distinctive_ref = (ref_pre.distinctive if ref_pre is not None
                       else {t for t in ref_tokens if not is_generic_token(t, doc_freq)})
```

### 1c. `disambiguate_by_address` — two new params and a new Step 1 loop

Add to the signature, after `phrase_index`:

```python
    overlap_index: Optional[dict] = None,
    reference_by_id: Optional[dict] = None,
```

Add the fallbacks alongside the existing ones (after the `registry_tokens`
fallback at line ~925):

```python
    if overlap_index is None:
        overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    if reference_by_id is None:
        reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
```

Replace the Step 1 loop (lines 926–938). **Keep the entire existing comment
block above it** — it explains why the distinctiveness check exists and is
still accurate. Append a short note about the iteration change rather than
rewriting it.

```python
    input_tokens = _significant_tokens(name)
    # Precomputed once per call, not once per registry row: _distinctive_overlap
    # derives these from input_tokens alone, so rebuilding them inside the scan
    # repeated the same work 18,048 times (11.8s/run -- see EVAL.md's
    # disambiguate_by_address profile note).
    input_pre = precompute_overlap(input_tokens, doc_freq)
    brand_candidates = []
    # Iterate the token index, not reference_df. The loop needs only entity_id,
    # but reference_df.itertuples() materialises all 7 columns, 6 of them
    # Arrow-backed strings -- 67.9M arrow->Python conversions per run, 35.0s,
    # the single largest cost in this function. reference_by_id supplies the
    # full row for the few candidates that survive. Order is inherited from
    # registry_tokens and is load-bearing (see build_overlap_index's contract).
    for entity_id, ref_pre in overlap_index.items():
        has_distinctive, is_exact = _distinctive_overlap(
            input_tokens,
            ref_pre.tokens,
            doc_freq,
            name_index,
            use_phrase_rescue=True,
            phrase_index=phrase_index,
            input_pre=input_pre,
            ref_pre=ref_pre,
        )
        if has_distinctive:
            brand_candidates.append((reference_by_id[entity_id], is_exact))
```

**Everything from `if not brand_candidates:` (line 939) downward is unchanged.**
If your diff touches Step 2, the tie-break block, the house-number check, or
the `DisambiguationResult` construction, you have gone too far.

---

## Change 2 — `src/pipeline.py`

Thread `overlap_index` exactly as `registry_tokens` and `phrase_index` are
threaded today. `reference_by_id` already exists and is already threaded — you
only need to pass it down to `disambiguate_by_address`, which currently does
not receive it.

1. Import `build_overlap_index` alongside `build_phrase_index` (line ~49).
2. `process_complaints`: add `overlap_index: Optional[dict] = None` to the
   keyword-only params (after `phrase_index`, line ~106).
3. Add the build-if-None fallback next to the `phrase_index` one (line ~165):

```python
    if overlap_index is None:
        # Eighth once-per-run index: the precomputed possessive-stripped and
        # non-generic token sets disambiguate_by_address's Step 1 scan needs.
        # Pure function of registry_tokens/doc_freq, both already once-per-run.
        overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
```

4. Pass `overlap_index=overlap_index` and `reference_by_id=reference_by_id` at
   the `disambiguate_by_address` call site (line ~225–235).
5. `process_complaints_clustered`: build it once alongside the others
   (line ~506) and pass it into **both** internal `process_complaints` calls
   (line ~527 and ~573) — row 12 exists precisely to keep these in sync, and
   its regression test will catch you if you miss one.

---

## Change 3 — tests

Two files. **No existing test may be edited to make it pass.**

### `tests/test_disambiguate.py`

1. `test_precompute_overlap_derives_stripped_and_distinctive` — `"SHAW'S TAVERN"`
   tokens produce `stripped` containing `SHAW`, and `distinctive` excluding a
   token that `is_generic_token` accepts.
2. `test_build_overlap_index_preserves_registry_token_order` — the key invariant:
   `list(build_overlap_index(ref, doc_freq, rt)) == list(rt)`.
3. `test_build_overlap_index_matches_inline_derivation` — for every entity in a
   small fixture registry, the indexed `OverlapTokens` equals what
   `precompute_overlap` returns for that row's tokens.
4. `test_distinctive_overlap_precomputed_matches_unprecomputed` — **the
   equivalence test.** Parametrize over a table of `(input_name, ref_name)`
   pairs covering all four exit paths: exact non-generic overlap, possessive
   overlap (`"Shaw Tavern"` / `"Shaw's Tavern"`), phrase rescue
   (`"Compass Coffee"`), fuzzy-typo (`"Wallgreens"` / `"Walgreens"`), and no
   overlap. Assert the `(bool, bool)` tuple is identical with and without
   `input_pre`/`ref_pre`.
5. `test_distinctive_overlap_unchanged_for_existing_callers` — call with the
   original positional signature only and assert the result matches a pinned
   expected value, guarding the four other callers.
6. `test_disambiguate_by_address_builds_overlap_index_when_omitted` — call
   without `overlap_index`/`reference_by_id` and assert a correct
   `DisambiguationResult`, exercising the fallback.
7. `test_disambiguate_by_address_precomputed_matches_fallback` — same inputs,
   with and without the two new params, identical result. Include at least one
   case that resolves HIGH, one MEDIUM, and one returning `None`.
8. **Tie-order guard**, modelled on
   `test_precomputed_choices_preserve_franchise_tie_order` in
   `tests/test_clean_names.py`: a fixture registry with two rows sharing a
   `registered_name` at equally-scoring addresses, asserting the same
   `entity_id` wins with and without the precomputed index. This is the test
   that would catch a reordered `build_overlap_index`.

### `tests/test_pipeline.py`

9. Extend the existing
   `test_process_complaints_clustered_builds_each_index_exactly_once` (row 12's
   regression test) to cover `build_overlap_index` as a ninth builder. **Extend
   it — do not add a parallel test.**

---

## Verification

`EVAL.md` Rule 1 requires a full evaluation every build session. Because this
is a pure hoist, the bar is stricter than "no regression": **byte-identical
output**. Anything else is a bug in the hoist, not a tradeoff to weigh.

**Step 0 — capture "before", on the unmodified tree, before you edit anything.**
These cannot be reconstructed afterwards. This is the single most common way to
lose a day on this kind of task.

```bash
mkdir -p /tmp/oag5_before /tmp/oag5_after

for s in eval_dirty_cases_1 eval_dirty_cases_2 eval_dirty_cases_3 \
         adversarial_cases_codex_3_address_alternates \
         adversarial_cases_codex_4_address_alternates_50; do
  .venv/bin/python scripts/eval_against_labels.py \
      --labels data/synthetic/$s.csv > /tmp/oag5_before/$s.txt 2>&1
done

.venv/bin/python -m src.pipeline \
    --input data/synthetic/sample_complaints.csv \
    --output /tmp/oag5_before/sample_clustered.csv --use-clustering
```

Confirm the before pass rates read **44/45, 45/45, 21/21, 84/90, 46/50**. If
they do not, **stop** — something regressed before your change and must be
triaged first, or the comparison proves nothing.

Also capture the 1,605-row output, which is the one this task's timing is
measured against and the one the 80.5 s result was diffed on:

```bash
.venv/bin/python -u scripts/profile_disambiguate.py --ablate   # warms the call cache
.venv/bin/python - <<'PY' > /tmp/oag5_before/labels_clustered.log 2>&1
import time, pandas as pd, sys; sys.path.insert(0, ".")
from src.pipeline import process_complaints_clustered
c = pd.read_csv("data/eval/cluster_labels_v1.csv").rename(
        columns={"entered_name": "entered_business_name"})
t0 = time.perf_counter()
out = process_complaints_clustered(c, pd.read_csv("data/reference/dc_businesses.csv"))
print(f"elapsed {time.perf_counter() - t0:.1f}s")
out.to_csv("/tmp/oag5_before/labels_clustered.csv", index=False)
print(out["confidence"].value_counts().to_string())
PY
```

Expect **≈ 128 s** and `HIGH 1361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3`.

**Step 1 — unit tests.** `.venv/bin/python -m pytest -q`. Expect the current
**384** collected tests to pass, plus your new ones.

**Step 2 — Tier A, byte-identical.**

```bash
for s in eval_dirty_cases_1 eval_dirty_cases_2 eval_dirty_cases_3 \
         adversarial_cases_codex_3_address_alternates \
         adversarial_cases_codex_4_address_alternates_50; do
  .venv/bin/python scripts/eval_against_labels.py \
      --labels data/synthetic/$s.csv > /tmp/oag5_after/$s.txt 2>&1
  diff -q /tmp/oag5_before/$s.txt /tmp/oag5_after/$s.txt \
      && echo "IDENTICAL  $s" || echo "*** DIFFERS  $s ***"
done
```

Expect five `IDENTICAL` lines.

**Step 3 — Tier B, byte-identical, and determinism.** Re-run both captures from
Step 0 into `/tmp/oag5_after/` and diff. **Both** CSVs must be byte-identical —
`sample_complaints.csv` and the 1,605-row `cluster_labels_v1.csv` output. Then:

```bash
.venv/bin/python -m scripts.score_clusters \
    --clusters /tmp/oag5_after/sample_clustered.csv \
    --determinism-check /tmp/oag5_after/sample_clustered_rerun.csv
```

Tier B metrics must remain wrong-merge **0.95%**, missed-merge **0.32%**,
count-exact **89.11%**, max overcount **9**.

**Step 4 — performance.** `.venv/bin/python -u scripts/bench_pipeline.py`.

Expect total **≈ 80 s**, `disambiguate_by_address` **≈ 14 s** at **≈ 20 ms/call**
across 701 calls, confidence distribution unchanged.

### If anything differs — triage order

1. **Did `build_overlap_index` change iteration order?** Assert
   `list(overlap_index) == list(registry_tokens)`. This is the most likely
   cause of a small number of changed rows, and it will look like a
   tie-break regression rather than an ordering bug.
2. **Did the `distinctive_*` fallbacks move above the early returns?** Symptom
   is correct output but a *slower* run than the baseline in
   `suggest_for_row` — see the boxed warning in "Design".
3. **Is `ref_pre.tokens` the same object as the `ref_tokens` passed alongside
   it?** The contract is not revalidated, so a mismatch fails silently.
4. **Is `reference_by_id` built from the same `reference_df`?** Same
   unenforced-contract class of bug as (3).
5. **Did the empty-`exact_shared` phrase-rescue call get optimised away?**
   Removing it is a behavior change (see "Equivalence evidence", invariant 2).
6. If Tier A differs but Tier B does not, suspect (1); the duplicate-name
   registry rows that tie-breaks depend on are concentrated in the adversarial
   sets.

---

## Numbers this task sets

| | Measured | Mechanism |
|---|---:|---|
| Baseline (row 12) | 128.1 s | measured 2026-08-15 |
| **This task** | **≈ 80 s** | (a) + (b) + (c) above, validated end-to-end |
| `disambiguate_by_address` | 62.3 s → ≈ 14 s | 88.9 → ≈ 20 ms/call |

**≈ 80 s is the expected and correct outcome. Do not chase the last 3.5 s by
inlining `_distinctive_overlap`** — that variant was measured at 77.0 s and
rejected on maintainability, and re-deriving it will look like an improvement
while quietly forking a five-caller function.

The retired `< 90 s` target is **not** a live requirement — the project owner
withdrew it 2026-08-15. Do not treat 80 s as "clearing" anything, and do not
present it that way in the scoreboard row.

---

## Done when

- [ ] `OverlapTokens`, `precompute_overlap`, `build_overlap_index` in
      `src/disambiguate.py`
- [ ] `_distinctive_overlap` takes keyword-only `input_pre` / `ref_pre` with
      build-it-yourself fallbacks; signature otherwise unchanged; the
      `distinctive_*` derivations still below the early returns
- [ ] `disambiguate_by_address` takes `overlap_index` / `reference_by_id`,
      iterates `overlap_index`, and materialises rows only for survivors
- [ ] `process_complaints` builds `overlap_index` once and passes it, plus
      `reference_by_id`, at the one call site
- [ ] `process_complaints_clustered` builds it once and passes it into **both**
      internal `process_complaints` calls
- [ ] Nine new/extended tests; no existing test edited to pass
- [ ] Full pytest green (384 + new)
- [ ] All five Tier A sets byte-identical to the captured before-state
- [ ] **Both** Tier B outputs byte-identical; determinism gate PASS
- [ ] Timed run ≈ 80 s; confidence distribution `HIGH 1,361 / REVIEW 234 /
      MEDIUM 7 / NO_MATCH 3` unchanged
- [ ] `EVAL.md` scoreboard row appended
- [ ] The `disambiguate_by_address` investigation note in `EVAL.md` updated to
      point at the landed row — it currently says "prototype measured, nothing
      landed", which stops being true

Suggested scoreboard row:

```
| 13 | PERF-5 — cut disambiguate_by_address's Step 1 registry scan
  (`src/disambiguate.py`, `src/pipeline.py`) | 2026-08-__ |
  44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) |
  0.95% | 0.32% | 89.11% | 9 |
  Pure hoist plus a cheaper walk over the same data, no behavior change by
  construction. Three defects in the 11.3M-iteration Step 1 scan: (a)
  itertuples materialised all 7 columns -- 6 of them Arrow-backed strings,
  67.9M arrow->Python conversions -- to read only entity_id (35.0s); (b)
  stripped_input/distinctive_input rebuilt per registry row though invariant
  per call (11.8s); (c) stripped_ref/distinctive_ref rebuilt 11.3M times
  though run-invariant, now build_overlap_index, 0.10s to build (12.1s).
  Clustered run: 128.1s -> __s; disambiguate_by_address 62.3s -> __s
  (88.9 -> __ ms/call). Defect (a) is dtype-driven and newer than the code:
  pandas 3.0 made str Arrow-backed. The <90s target was withdrawn 2026-08-15
  and is not what this measures against. suggest_for_row (21.8s) has defect
  (a) verbatim and is deliberately left for a follow-up. Confidence
  distribution unchanged: HIGH 1,361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3.
  Tests: ___ passed (was 384). |
```

---

## Constraints

- **Two source files, two test files.** Editing a third source file means the
  scope fence broke.
- **No new dependency, no config value, no data file.** Rollback is
  `git checkout -- src/disambiguate.py src/pipeline.py`.
- **Do not touch `src/clustering.py`.** Stage 0a/0b is 0.13 s of the run.
- **Do not touch `src/suggestions.py`.** It has defect (a) verbatim and is the
  obvious next win. It is a separate task with its own before-capture.
- **Do not change `_distinctive_overlap`'s positional signature**, and do not
  inline it.
- **Do not weaken a test to make it pass.**
- **Do not commit `scripts/.disambig_calls.json`** — it is gitignored.

---

## What this brief does not decide

Each of these is real. Each belongs to a later task with its own verification,
and none may be folded into this one.

| Left alone | Why | Owner |
|---|---|---|
| `suggestions.py:185` full-registry `itertuples` scan | Defect (a) verbatim, ~21.8 s function. Same fix, but needs its own before-capture and scoreboard row | follow-up, next |
| The empty-`exact_shared` phrase-rescue call | Provably row-independent, so hoistable — but removing it is a behavior change until proven always-`False` | follow-up |
| Inverted token → `entity_id` index | Makes Step 1 sublinear instead of merely cheap. Changes which candidates are considered, so no byte-identical gate | separate task, real risk |
| `process.cdist` batching (PERF-4) | Investigated, parked. ~33 s, and it cannot pass the byte-identical gate — 50/1,855 rows change top-3 order | parked, see `EVAL.md` |
| `api_resolve.py:176` per-call rebuild | Same defect family, capped at 200 calls/day by API quota | follow-up |
| Registry dtype/loading strategy | Defect (a) is fixed locally by not iterating the DataFrame. Changing how the registry is loaded is a far wider blast radius | not planned |

---

## Notes from how PERF-1 was deployed

PERF-1 went well and this brief copies its structure deliberately. Four things
are worth knowing, three of which are corrections.

**What worked, and is repeated here.** Scope fencing held perfectly: all four
commits in that track (`77ffcc6`, `dc6e05b`, `ac415d7`, `9646288`) touched
exactly the named files plus `EVAL.md` and tests, with no drift. The
"do not re-derive / do not redesign / already-measured alternatives" sections
prevented re-litigation. PERF-1's own projection was excellent — it predicted
≈ 205 s and delivered 206.8 s.

**Correction 1 — that brief's projections for *other* functions were wrong, by
about 2×.** It forecast the track reaching ≈ 63 s after step 2 and ≈ 61 s after
step 3. Actual: 146.9 s, then 128.0 s, then 129.2 s. The error was assuming
that because `disambiguate_by_address` and `suggest_for_row` had the *same
defect shape* as `fuzzy_match`, the same *proportion* of their cost was that
defect. It wasn't — most of their cost was intrinsic per-call work, which is
what this task finally addresses. **Consequence for you: the ≈ 80 s here is not
an extrapolation.** It is a measured end-to-end result from running this exact
design. Trust it more than you would trust a projection, and if you land
something materially different, that is a signal you deviated from the design.

**Correction 2 — that brief declared step 4 "not needed, target already
cleared".** Both halves were wrong: the target was never cleared, and step 4
(cdist) turned out to be a genuine, if now-parked, option. Avoid forecasting
the necessity of work you have not measured. This brief states what was
measured and marks everything else as unmeasured.

**Correction 3 — the `< 90 s` target it set had no basis** and was withdrawn by
the project owner on 2026-08-15. Rows 9–12 all carry "does not meet the <90s
target" language that now reads as a failure against a requirement that never
existed. Do not add more of it.

**One process note.** PERF-1's Tier B byte-identical check ran only on
`sample_complaints.csv`, while its performance number came from
`cluster_labels_v1.csv` — two different files, so the byte-identical claim and
the timing claim covered different data. This brief requires both.
