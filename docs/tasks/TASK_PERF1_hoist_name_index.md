# Task PERF-1 — Hoist the registry name index out of `fuzzy_match`

**Serves:** clustering-performance track, step 1 of 3. Target for the track as a
whole: the 1,605-row eval set clusters + resolves in under 90 s.
**Depends on:** nothing. No other task must land first.
**Read first:** `EVAL.md` (especially Rule 1 and the scoreboard), then this
brief. Do not read the `docs/archive/HANDOFF_*.md` files; they are superseded
— and they no longer exist, having been deleted in `3c9dbb3` (`git show
3c9dbb3^:docs/archive/HANDOFF.md` if you need one). **That warning does not
cover `docs/tasks/HANDOFF_*.md`**, which postdate this brief and are live
context.

**This brief carries no status.** Done-ness lives in `EVAL.md`'s scoreboard.

**Scope discipline:** this task changes two source files and one test file. If
you find yourself editing a third source file, stop and re-read "What this brief
does not decide".

---

## Outcome

`fuzzy_match()` stops rebuilding an 18,048-entry dictionary on every call.
Output does not change — not "does not regress", **does not change**, byte for
byte, on every eval set. The 1,605-row clustered run drops from 450.8 s to
roughly 205 s.

This task does **not** reach the under-90 s target and is not expected to. See
"Numbers this task sets".

---

## The defect

`src/clean_names.py:78–103`. Both dicts are pure functions of `reference_df`,
which never changes during a run, and both are rebuilt on all 1,605 calls:

```python
choices = {
    row.entity_id: normalize_name(row.registered_name)
    for row in reference_df.itertuples(index=False)
}                                      # 18,048 normalize_name() calls

results = process.extract(normalized, choices, scorer=fuzz.WRatio, limit=top_n)

reference_lookup = {
    row.entity_id: row.registered_name
    for row in reference_df.itertuples(index=False)
}                                      # second full pass, to serve <= 3 hits
```

Measured split of the 177.7 ms this function spends per call: **152 ms building
the two dicts, 25.4 ms doing the actual WRatio scan.**

---

## Measured baseline — 2026-08-14, do not re-derive

Wall-clock instrumentation of `process_complaints_clustered` on
`data/eval/cluster_labels_v1.csv` (1,605 rows) against the 18,048-row registry.
`cProfile` was tried and abandoned: its per-call overhead inflates this
call-heavy workload past 25 min and reorders the ranking.

**Total: 450.8 s (281 ms/row).**

| Function | Calls | Total | Per call | % of run |
|---|---:|---:|---:|---:|
| `fuzzy_match` | 1,605 | 286.6 s | 178.6 ms | 63.6% |
| `disambiguate_by_address` | 701 | 116.9 s | 166.7 ms | 25.9% |
| `suggest_for_row` | 402 | 41.9 s | 104.2 ms | 9.3% |
| `build_street_suffix_index` | 2 | 1.7 s | 841.2 ms | 0.4% |
| `build_address_index` | 2 | 1.7 s | 838.4 ms | 0.4% |
| `token_document_frequency` | 3 | 0.3 s | 93.1 ms | 0.1% |
| `token_name_index` | 2 | 0.2 s | 110.0 ms | 0.0% |

Confidence distribution on that run — **pin these, they must not move**:
`HIGH 1,361 · REVIEW 234 · MEDIUM 7 · NO_MATCH 3`.

Stage 0a + 0b clustering itself is **0.13 s** — 0.03% of the run. It is not the
bottleneck and must not be touched by this task.

---

## Design — settled 2026-08-14, do not redesign

An optional keyword-only `name_choices` parameter on `fuzzy_match`, built once
by the caller, with a build-it-yourself fallback when omitted.

This is the pattern `disambiguate_by_address` (`src/disambiguate.py:870–877`)
already uses for `doc_freq` / `name_index` / `address_index` / `mapping`. Copy
that precedent; it needs no new concept to review.

**Four alternatives were measured and rejected. Do not revisit them:**

| Option | Why not |
|---|---|
| Transparent memo cache keyed on a DataFrame fingerprint | `pd.util.hash_pandas_object` costs **19.1 ms/call** — 29.8 s of pure cache-validity checking across 1,563 calls, ~12% of the post-fix runtime. Rejected on measurement. |
| `@lru_cache` keyed on `id(reference_df)` | CPython reuses `id()` after GC. A freed registry whose address is reclaimed silently returns another file's index. Unacceptable on legal case data. |
| Cache on `reference_df.attrs` | `.attrs` propagation across copies/slices is inconsistent across pandas versions — silent staleness with no signal. |
| Batch everything through `process.cdist(..., workers=-1)` | Faster still, but changes the scoring call shape and risks tie-order drift. It is step 3 of this track and the arithmetic says it is not needed. |

---

## Equivalence evidence — already established, do not re-run to decide

1,716 query × `top_n` combinations against the real 18,048-row registry through
both implementations, compared on the full `MatchCandidate` list including float
scores and order: **0 mismatches**.

- Query corpus: 400 real complaint names from `cluster_labels_v1.csv`, plus 29
  edge cases — empty, whitespace-only, `None`, `NaN`, 1/2/3-char, diacritics
  (`Café Riggs`, `Tatté`), digit/word numbers (`7-Eleven`, `7/11`), slash-fused
  (`cvs/pharmacy #402`), embedded HTML, emoji, 300-char.
- `top_n` swept over 1, 3, 5, 20.
- `process.extract` **does not mutate** the choices dict — verified by content
  snapshot before/after and by 50 consecutive reuses returning identical
  results. This is the property that makes one shared dict safe across 1,605
  calls.
- Degenerate registries behave identically: empty DataFrame → `[]`; `None`/`NaN`
  in `registered_name` → normalizes to `""`, scores 0.0, present in both paths;
  `top_n` > row count → returns what exists.

**Insertion order is load-bearing.** The registry holds 18,048 rows but only
17,203 distinct `registered_name` values — **845 genuine name collisions**.
rapidfuzz breaks score ties by iteration order, and that order decides whether
`classify_match` reports a franchise tie (REVIEW) or a confident pick. Build the
dicts in `reference_df` row order, in one pass. Do not sort, do not use a set,
do not build them in separate passes with different iteration.

---

## Change 1 — `src/clean_names.py`

Add the import (`NamedTuple` is not currently imported):

```python
from dataclasses import dataclass
from typing import NamedTuple
```

Insert after the `MatchCandidate` dataclass (line ~47):

```python
class NameChoices(NamedTuple):
    """The registry's name index, built once per run.

    `choices` maps entity_id -> normalized registered_name, and is what
    rapidfuzz scans. `lookup` maps entity_id -> the *original* registered_name,
    needed only for the <= top_n rows that survive scoring.

    Both are pure functions of reference_df, which never changes during a run.
    fuzzy_match rebuilt them on every call -- 152 ms of the 177.7 ms it spent
    per call, against 25.4 ms of actual scoring, and it is called once per
    location sub-cluster (1,605 times on the 1,605-row eval set: 286.6s of a
    450.8s run). Building this once and passing it in is the whole of that fix.
    """

    choices: dict
    lookup: dict


def build_name_choices(reference_df) -> NameChoices:
    """Build the registry name index consumed by fuzzy_match.

    Single pass over the registry, mirroring the two dict comprehensions this
    replaces exactly: same key (entity_id), same insertion order (reference_df
    row order), same normalize_name() call. Insertion order is load-bearing --
    rapidfuzz breaks score ties by iteration order, and the registry holds 845
    duplicate registered_name values whose relative order decides whether
    classify_match sees a franchise tie.
    """
    choices: dict = {}
    lookup: dict = {}
    for row in reference_df.itertuples(index=False):
        choices[row.entity_id] = normalize_name(row.registered_name)
        lookup[row.entity_id] = row.registered_name
    return NameChoices(choices=choices, lookup=lookup)
```

Replace `fuzzy_match` (lines 78–103) in full:

```python
def fuzzy_match(
    name: str,
    reference_df,
    top_n: int = 3,
    *,
    name_choices: "NameChoices | None" = None,
) -> list[MatchCandidate]:
    """Return the top-N reference rows whose registered_name best matches `name`.

    `name_choices` is the registry index from build_name_choices(). Pass it
    when resolving many rows against one registry -- process_complaints builds
    it once alongside doc_freq/name_index/address_index and hands it down, the
    same way disambiguate_by_address already takes its indexes. When omitted it
    is built here, so every existing caller keeps working unchanged.

    CONTRACT: a supplied `name_choices` MUST have been built from this same
    reference_df. It is not revalidated -- fingerprinting the DataFrame costs
    19.1 ms/call, which is most of what this change saves.
    """
    normalized = normalize_name(name)
    if not normalized:
        return []

    if name_choices is None:
        name_choices = build_name_choices(reference_df)

    results = process.extract(
        normalized,
        name_choices.choices,
        scorer=fuzz.WRatio,
        limit=top_n,
    )

    return [
        MatchCandidate(
            entity_id=entity_id,
            registered_name=name_choices.lookup[entity_id],
            score=score,
        )
        for _normalized_choice, score, entity_id in results
    ]
```

**Three invariants that must survive:**

1. **The early return stays first.** `if not normalized: return []` must run
   *before* the `name_choices is None` fallback, or a blank name pays for an
   index build it never uses.
2. **Insertion order is `reference_df` row order**, built in one pass.
3. **`lookup` returns the original name, not the normalized one.** Swapping them
   changes `registered_name` on every candidate and surfaces as diffs in
   `suggested_name` and every `alt_name_*` column.

---

## Change 2 — `src/pipeline.py`

**2a.** Extend the existing `from src.clean_names import (...)` block (line ~39)
with `build_name_choices`.

**2b.** Build it beside the other once-per-run indexes, after
`suffix_index = build_street_suffix_index(reference_df)` (line ~123). Match the
file's existing habit of explaining *why* each index is hoisted:

```python
    suffix_index = build_street_suffix_index(reference_df)
    # Fifth once-per-run index: the registry's normalized-name lookup that
    # rapidfuzz scans. fuzzy_match built this per call -- 18,048
    # normalize_name() calls for every complaint row, 152 ms of its 177.7 ms.
    # Same reference_df for every row in the loop below, so it is built here
    # once, exactly like doc_freq/name_index/address_index above.
    name_choices = build_name_choices(reference_df)
```

**2c.** Pass it at the single call site (line ~138), inside the row loop:

```python
        candidates = fuzzy_match(
            lookup_name, reference_df, top_n=NUM_ALTERNATES, name_choices=name_choices
        )
```

**Deliberately not done here.** `process_complaints_clustered` calls
`process_complaints` twice (representatives, then spot-check), so the index is
built twice per clustered run — 214 ms of the ~205 s result. Sharing it across
both calls needs the index bundle that step 3 of this track introduces. Do not
build that bundle now; it widens the diff and the verification surface for 0.1%
of the runtime.

---

## Change 3 — `tests/test_clean_names.py`

Extend the import block with `build_name_choices`, then append. Reuse the
existing `reference_df` fixture — it already carries two identical
`"CVS Pharmacy"` rows under different entity_ids, which is exactly the tie
fixture these need. **Do not edit any existing test.**

```python
def test_build_name_choices_maps_ids_to_normalized_and_original(reference_df):
    nc = build_name_choices(reference_df)
    assert nc.choices["E009"] == "WHOLE FOODS MARKET"
    assert nc.lookup["E009"] == "Whole Foods Market"
    assert list(nc.choices) == list(reference_df["entity_id"])  # order preserved


@pytest.mark.parametrize(
    "query",
    [
        "Whole Foods Market", "CVS Pharmacy", "C.V.S.", "cvs",
        "Totally Unrelated Business Name Zzz", "Starbucks Coffee",
        "", "   ", "a", "Café", "7-Eleven", "<b>CVS</b>",
    ],
)
@pytest.mark.parametrize("top_n", [1, 3, 5])
def test_precomputed_choices_match_the_built_in_path(reference_df, query, top_n):
    """The hoist must be invisible: same candidates, same scores, same order.

    This is the drift guard between fuzzy_match's two code paths -- the
    precomputed one production uses, and the build-it-yourself one every
    script and existing test uses.
    """
    nc = build_name_choices(reference_df)
    assert fuzzy_match(query, reference_df, top_n=top_n) == fuzzy_match(
        query, reference_df, top_n=top_n, name_choices=nc
    )


def test_precomputed_choices_preserve_franchise_tie_order(reference_df):
    """E001 and E002 share a registered_name, so their order decides whether
    classify_match reports a franchise tie. Hoisting must not reorder them."""
    nc = build_name_choices(reference_df)
    candidates = fuzzy_match("CVS Pharmacy", reference_df, name_choices=nc)
    assert [c.entity_id for c in candidates[:2]] == ["E001", "E002"]
    assert candidates[0].score == candidates[1].score
    _entity_id, _name, confidence = classify_match(candidates, "CVS Pharmacy")
    assert confidence == "REVIEW"


def test_name_choices_dict_is_not_mutated_by_repeated_use(reference_df):
    """One index is shared across ~1,605 calls per run, so extract() must not
    write to it."""
    nc = build_name_choices(reference_df)
    before = dict(nc.choices)
    for _ in range(20):
        fuzzy_match("CVS", reference_df, name_choices=nc)
    assert nc.choices == before


def test_blank_name_returns_empty_without_touching_choices():
    """The early return must precede the index build. Passing None as
    reference_df makes an ordering regression raise AttributeError rather than
    fail vaguely."""
    assert fuzzy_match("", None) == []
    assert fuzzy_match("   ", None) == []


def test_build_name_choices_on_empty_registry():
    empty = pd.DataFrame(
        {"entity_id": pd.Series([], dtype=str),
         "registered_name": pd.Series([], dtype=str)}
    )
    nc = build_name_choices(empty)
    assert nc.choices == {}
    assert fuzzy_match("CVS", empty, name_choices=nc) == []
```

---

## Change 4 — `scripts/bench_pipeline.py` (new, own commit)

The performance claim needs a harness in the repo, not in a session scratchpad.
Land this as a **separate commit** from changes 1–3, and create it **before**
editing anything so it can capture the before-number.

```python
"""Wall-clock baseline of the clustered pipeline, with the hot functions wrapped
by a counting timer.

cProfile is deliberately not used: its per-call overhead inflates this
call-heavy workload past 25 minutes and reorders the ranking.

Usage:
    .venv/bin/python -u scripts/bench_pipeline.py
"""

import time
from collections import defaultdict

import pandas as pd

import src.pipeline as P

LABELS = "data/eval/cluster_labels_v1.csv"
REFERENCE = "data/reference/dc_businesses.csv"

STATS = defaultdict(lambda: [0, 0.0])  # name -> [calls, seconds]


def wrap(module, name):
    fn = getattr(module, name)

    def timed(*a, **kw):
        t = time.perf_counter()
        try:
            return fn(*a, **kw)
        finally:
            s = STATS[name]
            s[0] += 1
            s[1] += time.perf_counter() - t

    setattr(module, name, timed)


# Wrapped where pipeline.py looks them up -- it imported them by name.
for fname in (
    "fuzzy_match",
    "disambiguate_by_address",
    "suggest_for_row",
    "token_document_frequency",
    "token_name_index",
    "build_address_index",
    "build_street_suffix_index",
):
    if hasattr(P, fname):
        wrap(P, fname)


def main():
    labels = pd.read_csv(LABELS)
    complaints = pd.DataFrame({
        "entered_business_name": labels["entered_name"],
        "entered_address": labels["entered_address"],
    })
    reference = pd.read_csv(REFERENCE)

    t0 = time.perf_counter()
    result = P.process_complaints_clustered(complaints, reference)
    total = time.perf_counter() - t0

    print(f"\nTOTAL: {total:.1f}s on {len(complaints)} rows "
          f"({total / len(complaints) * 1000:.0f} ms/row)")
    print(f"confidence: {result['confidence'].value_counts().to_dict()}\n")
    print(f"{'function':32} {'calls':>7} {'total s':>9} {'ms/call':>9} {'% of run':>9}")
    for name, (calls, secs) in sorted(STATS.items(), key=lambda kv: -kv[1][1]):
        print(f"{name:32} {calls:7d} {secs:9.1f} "
              f"{secs / max(calls, 1) * 1000:9.1f} {secs / total * 100:8.1f}%")


if __name__ == "__main__":
    main()
```

Note the column rename: `cluster_labels_v1.csv` uses `entered_name`, the
pipeline expects `entered_business_name`.

---

## Verification

`EVAL.md` Rule 1 requires a full evaluation every build session. Because this is
a pure hoist, the bar is stricter than "no regression": **byte-identical
output**. Anything else is a bug in the hoist, not a tradeoff to weigh.

**Step 0 — capture "before", on the unmodified tree, first.** These cannot be
reconstructed after the edit.

```bash
mkdir -p /tmp/oag_before /tmp/oag_after

for s in eval_dirty_cases_1 eval_dirty_cases_2 eval_dirty_cases_3 \
         adversarial_cases_codex_3_address_alternates \
         adversarial_cases_codex_4_address_alternates_50; do
  .venv/bin/python scripts/eval_against_labels.py \
      --labels data/synthetic/$s.csv > /tmp/oag_before/$s.txt 2>&1
done

.venv/bin/python -m src.pipeline \
    --input data/synthetic/sample_complaints.csv \
    --output /tmp/oag_before/clustered.csv --use-clustering
```

Confirm the before pass rates read **44/45, 45/45, 21/21, 84/90, 46/50**. If
they do not, **stop** — something regressed before this change and must be
triaged first, or the comparison proves nothing.

**Step 1 — unit tests.** `.venv/bin/python -m pytest -q`. Expect the current 318
collected tests to pass, plus ~40 new parametrized cases. No existing test may
be edited to make it pass.

**Step 2 — Tier A, byte-identical.**

```bash
for s in eval_dirty_cases_1 eval_dirty_cases_2 eval_dirty_cases_3 \
         adversarial_cases_codex_3_address_alternates \
         adversarial_cases_codex_4_address_alternates_50; do
  .venv/bin/python scripts/eval_against_labels.py \
      --labels data/synthetic/$s.csv > /tmp/oag_after/$s.txt 2>&1
  diff -q /tmp/oag_before/$s.txt /tmp/oag_after/$s.txt \
      && echo "IDENTICAL  $s" || echo "*** DIFFERS  $s ***"
done
```

Expect five `IDENTICAL` lines.

**Step 3 — Tier B and determinism.**

```bash
.venv/bin/python -m src.pipeline \
    --input data/synthetic/sample_complaints.csv \
    --output /tmp/oag_after/clustered.csv --use-clustering
diff -q /tmp/oag_before/clustered.csv /tmp/oag_after/clustered.csv \
    && echo "TIER B IDENTICAL"

.venv/bin/python -m src.pipeline \
    --input data/synthetic/sample_complaints.csv \
    --output /tmp/oag_after/clustered_rerun.csv --use-clustering
.venv/bin/python -m scripts.score_clusters \
    --clusters /tmp/oag_after/clustered.csv \
    --determinism-check /tmp/oag_after/clustered_rerun.csv
```

Tier B metrics must remain wrong-merge **0.95%**, missed-merge **0.32%**,
count-exact **89.11%**, max overcount **9**.

**Step 4 — performance.** `.venv/bin/python -u scripts/bench_pipeline.py`.
Expect total **≈ 205 s**, `fuzzy_match` **≈ 41 s** at **≈ 25 ms/call** across
1,605 calls, confidence distribution unchanged.

### If anything differs — triage order

1. Is `name_choices` built from the same `reference_df` it is passed alongside?
   That is the one contract this design does not enforce.
2. Did insertion order change? Assert
   `list(nc.choices) == list(reference_df["entity_id"])`.
3. Did the early return move below the fallback?
4. Is `lookup` returning the original name rather than the normalized one?

---

## Numbers this task sets

| After | Projected | Mechanism |
|---|---:|---|
| Baseline | 450.8 s | measured 2026-08-14 |
| **This task** | **≈ 205 s** | hoist the name index |
| Track step 2 | ≈ 63 s | same defect in `disambiguate_by_address` + `suggest_for_row`, 158.8 s |
| Track step 3 | ≈ 61 s | build shared indexes once per clustered run |
| Track step 4 | not needed | `process.cdist` batching — target already cleared |

**205 s is the expected and correct outcome of this task.** It is not a miss
against the under-90 s goal, and the scoreboard row must say so explicitly or a
future reader will misread it. Do not chase further optimization inside this
change.

---

## Done when

- [ ] `build_name_choices` + `NameChoices` in `src/clean_names.py`; `fuzzy_match`
      takes keyword-only `name_choices` with a build-it-yourself fallback
- [ ] `process_complaints` builds it once and passes it at the one call site
- [ ] Six new tests in `tests/test_clean_names.py`; no existing test edited
- [ ] `scripts/bench_pipeline.py` landed as its own commit
- [ ] Full pytest green (318 + new)
- [ ] All five Tier A sets byte-identical to the captured before-state
- [ ] Tier B byte-identical; determinism gate PASS
- [ ] Timed run ≈ 205 s, confidence distribution unchanged
- [ ] `EVAL.md` scoreboard row appended, stating plainly that the under-90 s
      target is not yet met and which steps carry the rest

Suggested scoreboard row:

```
| 9 | PERF-1 — hoist registry name index out of `fuzzy_match`
  (`src/clean_names.py`, `src/pipeline.py`) | 2026-08-__ |
  44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) |
  0.95% | 0.32% | 89.11% | 9 |
  Pure hoist, no behavior change by construction. Clustered run on
  cluster_labels_v1.csv (1,605 rows): 450.8s -> ~205s; fuzzy_match 286.6s ->
  ~41s (177.7 -> 25.4 ms/call). Does NOT meet the <90s target on its own --
  track steps 2 and 3 carry the remaining 158.8s. Tests: ___ passed (was 318). |
```

---

## Constraints

- **Two source files, one test file.** Editing a third source file means the
  scope fence broke.
- **No new dependency, no config value, no data file.** Rollback is
  `git checkout -- src/clean_names.py src/pipeline.py`.
- **Do not touch `src/clustering.py`.** Stage 0a/0b is 0.13 s of the run.
- **Do not weaken a test to make it pass.**

---

## What this brief does not decide

Each of these is a real improvement. Each belongs to a later task with its own
verification, and none of them may be folded into this one.

| Left alone | Why | Owner |
|---|---|---|
| `disambiguate.py:877` registry token rescan | Same defect shape, different function; 116.9 s | track step 2 |
| `suggestions.py:169` registry token rescan | Same defect shape; 41.9 s | track step 2 |
| Indexes built twice per clustered run | Needs an index bundle across both `process_complaints` calls | track step 3 |
| `api_resolve.py:176` per-call rebuild | Same defect, capped at 200 calls/day by API quota | follow-up |
| `app.py:175–187` duplicate implementation | UI layer; consolidation only. Its comment claims per-call rebuilding is "fine for a batch run" — the measurements above disprove that and it should be updated when consolidated | follow-up |
| `process.cdist` batching | The only step that could move output; arithmetic says unnecessary | track step 4, likely dropped |

### Known-stale figures in `RECOMMENDATIONS.md`

**`RECOMMENDATIONS.md` was deleted 2026-08-15** — these figures are why, plus
more found later. Recover the file with `git show 9646288:RECOMMENDATIONS.md`
if you need it; see `ROADMAP.md`'s header for the full account. Kept here as
the record of what this task was working against:

- Its Measurement Dashboard quotes Tier B as 0.98% / 4.55% / 89.26% — that is
  scoreboard row 4, superseded by row 8's 0.95% / 0.32% / 89.11%.
- It quotes unit tests as 203/203; the suite now collects 318.
- Its §2.1 "likely culprits" list names four causes. All four are wrong —
  clustering is 0.03% of runtime, not the bottleneck.
- Its §2.1 profiling command does not run: it passes `-m` twice, and
  `cluster_labels_v1.csv` uses `entered_name` where the pipeline expects
  `entered_business_name`.
