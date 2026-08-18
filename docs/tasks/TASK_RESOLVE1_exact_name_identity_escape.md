# Task RESOLVE-1 — Stop the generic-token net from vetoing an exact name match

**This task changes one predicate and nothing else.** It does not touch
`GENERIC_TOKEN_MIN_ROWS`, `DC_NEIGHBORHOOD_WORDS`, `COMMON_NONBRAND_WORDS`,
`is_generic_token`, `_distinctive_overlap`, or any scoring threshold. If your
diff edits a word list, the diff is wrong — see "Rejected alternatives".

Read `EVAL.md` Rules 1 and 2 before starting. Rule 2 in particular: you may run
evaluations, you may not edit them. That includes `data/eval/*.csv`,
`scripts/eval_against_labels.py`, `scripts/score_clusters.py`,
`scripts/eval_path_agreement.py`, and every scoreboard row above yours.

---

## Outcome

`lacks_distinctive_name_evidence` currently vetoes a match in which the
complainant typed the business's **entire registered name**, character for
character, because every word in that name is individually common vocabulary.

After this task, the net still fires on every partial overlap it was built for,
and stops firing when the entered name *is* the registered name.

**Five Tier A rows turn on this** — `C666`, `C667`, `C669` in
`adversarial_cases_codex_3_address_alternates`, `C745`, `C747` in
`adversarial_cases_codex_4_address_alternates_50` — and two more (`C631`,
`C724`) are unblocked by it but need `RESOLVE-2` as well.

---

## The defect

### Where it is

`src/pipeline.py:228`, the third safety net in the row loop:

```python
if entity_id is not None and lacks_distinctive_name_evidence(
    lookup_name, reference_by_id[entity_id], doc_freq
):
    entity_id = None
    suggested_name = normalize_name(row.entered_business_name)
    confidence = "REVIEW"
```

and the predicate itself, `src/disambiguate.py:700`:

```python
input_tokens = _significant_tokens(name)
ref_tokens = _significant_tokens(reference_row.registered_name)
has_distinctive, _ = _distinctive_overlap(input_tokens, ref_tokens, doc_freq)
return not has_distinctive
```

`_distinctive_overlap` returns `True` only if **some shared token is
non-generic** (`src/disambiguate.py:303`). The phrase rescue that would
otherwise save a multi-word brand built from common words is deliberately
disabled on this path — the docstring at `disambiguate.py:712` says so and gives
the reason: a name-only match has no address to confirm it.

### The mechanism, traced

`Riggs Washington DC` @ `900 F St NW` (`C666`), against the current registry:

| Stage | Result |
|---|---|
| `fuzzy_match` | `Bf0bc1dce1a61` **RIGGS WASHINGTON DC** @ 900 F ST NW, **100.0** |
| runner-up | `B17926bebf880` "Washington", 90.0 — gap 10, no tie |
| `classify_match` | **HIGH**, correct entity |
| `conflicts_with_entered_address` | `False` |
| `lacks_distinctive_name_evidence` | **`True`** → `entity_id = None`, REVIEW |
| `disambiguate_by_address` | recovers `Bf0bc1dce1a61` at **MEDIUM** |
| label expects | **HIGH** |

The veto fires because `_significant_tokens` yields `{RIGGS, WASHINGTON}` —
`DC` is dropped by the 3-character floor — and both survivors are generic:

| Token | `doc_freq` | generic because |
|---|---:|---|
| `RIGGS` | 3 | in `DC_NEIGHBORHOOD_WORDS` (Riggs Park) |
| `WASHINGTON` | 272 | in `DC_NEIGHBORHOOD_WORDS` **and** over the 15-row floor |

`RIGGS` is the striking one. Its document frequency is **3** — as distinctive a
word as this registry holds — and it is called generic anyway because a DC
neighbourhood happens to share the name.

The same shape, same veto, three different reasons:

| Row | Entered name | Registry row | Shared tokens, all generic |
|---|---|---|---|
| `C666`/`C667`/`C669`/`C745`/`C747` | `Riggs Washington DC` | `RIGGS WASHINGTON DC` | `RIGGS` (3), `WASHINGTON` (272) |
| `C631`/`C724` | `Dupont Circle Pharmacy` | `DUPONT CIRCLE PHARMACY` | `DUPONT` (37), `CIRCLE` (28), `PHARMACY` (31) |
| `C028` | `Anacostia Medical Supplies` | `Anacostia Medical Supply` | `ANACOSTIA` (17), `MEDICAL` (58) |

`C028` is listed for completeness and is **not** fixed here: its entered name is
not identical to any registry name (`SUPPLIES` ≠ `SUPPLY`), so the escape below
does not reach it. It is `RESOLVE-4`, and it is a label question, not a code
question.

### Why the net's question is the wrong one here

The net asks: *is the overlap between these two names only generic vocabulary?*

That question presupposes a **partial** overlap — that part of each name is
unaccounted for, and the match rests on the shared remainder. Its own worked
example has exactly that shape:

> `"Starbucks Dupont"` scoring higher against a real `"Dupont Circle Pharmacy"`
> than against the actual Starbucks

Input `{STARBUCKS, DUPONT}`, candidate `{DUPONT, CIRCLE, PHARMACY}`. Half the
input and two thirds of the candidate are unexplained; the match hangs on one
neighbourhood name. Vetoing that is right, and this task leaves it vetoed.

`RIGGS WASHINGTON DC` against `RIGGS WASHINGTON DC` has no unaccounted
remainder on either side. There is no "shared part" distinct from the names
themselves. The complainant did not type a generic word that happened to hit —
they typed the business's name.

**Identity is not overlap.** A rule about how much of a partial overlap is
generic has nothing to say about the case where there is no partial overlap.

---

## Measured baseline — 2026-08-18, do not re-derive

Registry: `data/reference/dc_businesses.csv`, 18,048 rows. Repo at `46f9162`.

**Tier A: 240/251** — `44/45, 45/45, 21/21, 84/90, 46/50`.

**Tier B** (`process_complaints_clustered` over `data/eval/cluster_labels_v1.csv`,
scored by `scripts/score_clusters.py`):

| Metric | Value |
|---|---:|
| Wrong-merge | 0.47% |
| Missed-merge | 0.98% |
| Count-exact | 98.03% |
| Max overcount | 9 |
| Location accuracy | 88.77% (of 1,594) |
| Unknown-bucket | 6.54% |
| Brand-only attach | 100.00% (of 98) |

**Path agreement: 251/251.** **Tests: 427 passed.**

All of the above reproduce scoreboard row 16 exactly.

### The escape's exposure surface, measured

Registry rows whose significant tokens are *all* generic, so the net blocks a
name-only match to them today:

| Population | Count | Share of registry |
|---|---:|---:|
| ≥2 normalized tokens, every significant token generic | 1,448 | 8.0% |
| …of which share a normalized name with another entity | 201 | — |
| …**uniquely named — the escape is genuinely reachable** | **1,247** | **6.9%** |

The 201 are unreachable by construction: two rows with the same normalized name
both score 100.0, `classify_match` sees a 0-point gap against
`TIE_SCORE_GAP = 3`, and returns REVIEW before the net is ever consulted.

So the change makes at most 1,247 registry rows newly resolvable from the name
alone, **and only to a complainant who typed that row's registered name
exactly**. A sample of what they are:

```
Dde8ad736b234  'Adams Investment Group, LLC'      ['ADAMS','GROUP','INVESTMENT','LLC']
Db24a62db568c  'A and E Construction llc'         ['AND','CONSTRUCTION','LLC']
D67e8ad55dde9  'ART Engineering LLC'              ['ART','ENGINEERING','LLC']
D7700c2a0c4cc  'American Management Corporation'  ['AMERICAN','CORPORATION','MANAGEMENT']
D71539bc465ab  'Capitol Engineering Group'        ['CAPITOL','ENGINEERING','GROUP']
```

These are real businesses whose names are built from ordinary words. Resolving
`"ART Engineering LLC"` to `ART Engineering LLC` is the correct answer, and the
current code refuses it.

---

## Design — settled, do not redesign

Add an identity escape at the top of `lacks_distinctive_name_evidence`:

```python
_MIN_IDENTITY_TOKENS = 2


def _is_exact_name_identity(entered: str, registered: str) -> bool:
    entered_norm = normalize_name(entered)
    if not entered_norm or entered_norm != normalize_name(registered):
        return False
    return len(entered_norm.split()) >= _MIN_IDENTITY_TOKENS
```

```python
def lacks_distinctive_name_evidence(name, reference_row, doc_freq) -> bool:
    if _is_exact_name_identity(name, reference_row.registered_name):
        return False
    ...unchanged...
```

Three properties worth stating precisely, because they are what makes the
escape safe:

1. **It compares whole normalized strings, not token sets.** `normalize_name` is
   the same function `build_name_choices` applies to the registry side, so the
   escape fires on exactly the pairs rapidfuzz scored against an identical
   string. Nothing is inferred.

2. **The ≥2-token floor blocks single-word generics.** A registry row literally
   named `Washington` (`B17926bebf880`) must never resolve from a complainant
   typing `"Washington"`. One token → no escape. This costs nothing real: a
   single *distinctive* token is not vetoed in the first place, because the
   shared token is non-generic and `_distinctive_overlap` already returns `True`.

3. **`classify_match`'s tie guard runs first.** Ambiguity between two identically
   named registry rows is caught before the net, so the escape cannot resolve an
   ambiguous name.

### The escape must live in the predicate, not the call site

`lacks_distinctive_name_evidence` has three callers —
`src/pipeline.py:228`, `src/review.py:280`, `src/embedding_resolve.py:402` —
and `review.py:249`'s comment says explicitly that it is mirroring the
pipeline's guard. Putting the escape at one call site would make the reviewer
app's suggestion filter disagree with the pipeline about the same name pair.
Change the predicate; all three inherit it.

---

## Rejected alternatives — read this before "improving" the design

### Rejected: significant-token-set equality instead of string equality

`input_tokens == ref_tokens` looks equivalent and is not, because
`_significant_tokens` drops every token under `_MIN_TOKEN_LEN = 3` — which is
where the discriminating part of these names often lives.

`"DC Group LLC"` and `"BC Group LLC"` both yield `{GROUP, LLC}`. Under token-set
equality a complainant typing a business that is not in the registry would
resolve HIGH onto a different one. Under string equality
`"DC GROUP LLC" != "BC GROUP LLC"` and the net holds.

This is precisely the false positive the net exists for, so a fix that
reintroduces it is not a fix.

### Rejected: `is_sole_brand_phrase` as the escape condition

Structurally the right question — *does this combination pick out one brand?* —
and it fails on the actual data. `is_sole_brand_phrase` calls
`is_distinctive_phrase`, which returns `False` when every token is a DC
neighbourhood word (`clean_names.py:313`). `{RIGGS, WASHINGTON}` is exactly
that, so the rescue declines the case this task is about.

### Rejected: remove `RIGGS` from `DC_NEIGHBORHOOD_WORDS`

Treats the symptom, and the list is right: Riggs Park is a DC neighbourhood, and
`RIGGS` on its own genuinely is not brand evidence. It would also leave
`C631`/`C724` broken, since `DUPONT`, `CIRCLE` and `PHARMACY` are generic for
three different reasons and no single deletion covers them.

### Rejected: raise `GENERIC_TOKEN_MIN_ROWS`

`WASHINGTON` is 272 and `DISTRICT` is 178. Any floor high enough to make
`WASHINGTON` distinctive is far above the 178+ band `src/config.py` records as
the genuinely-generic vocabulary, and `src/config.py` states the value is
settled at this registry size and is not to be adjusted by argument. It also
would not help `RIGGS`, which is generic by list membership at `doc_freq = 3`.

### Rejected: enable the phrase rescue on this path

`_distinctive_overlap`'s `use_phrase_rescue` is off here deliberately
(`disambiguate.py:311-317`) so a bare generic phrase — "Smoke Shop" — never
earns brand credit with no address behind it. That reasoning is sound and
unrelated to name identity. Leave the flag alone.

---

## Change 1 — `src/disambiguate.py`

Only this file. Add `_MIN_IDENTITY_TOKENS`, `_is_exact_name_identity`, and the
early return. `normalize_name` is already imported.

The docstring of `lacks_distinctive_name_evidence` must gain the escape and its
reason — the existing paragraph about the phrase rescue stays, because it is
still true of every non-identical pair.

## Change 2 — tests

New tests in `tests/test_disambiguate.py`. Cover, at minimum:

1. `RIGGS WASHINGTON DC` against its own registry row → `False` (no veto).
2. `Starbucks Dupont` against `Dupont Circle Pharmacy` → still `True`. **This is
   the test that proves the net still works; do not delete or weaken it if it
   fails.**
3. `Washington` (one token) against a row named `Washington` → still `True`.
4. `Anacostia Medical Supplies` against `Anacostia Medical Supply` → still
   `True` (not identical).
5. Case/punctuation insensitivity: `"riggs washington, d.c."` → `False`,
   because `normalize_name` folds both sides.
6. A pair sharing a non-generic token is unaffected either way.

Any existing test asserting a veto on an identical-name pair is describing the
defect. Rewrite it to assert the new behaviour and say so in the commit body —
do not delete it.

---

## Verification

### Step 0 — baseline before touching anything

Capture Tier A per-row (`complaint_id`, `entity_id`, `confidence`,
`resolution_notes`) for all five sets, the Tier B clusters CSV, path agreement,
and the test count. The numbers above are what you should get; if they differ,
stop and report rather than proceeding against an unknown baseline.

### Step 1 — Tier A, all five sets

Expected: **245/251** — `44/45, 45/45, 21/21, 87/90, 48/50`.
`C666`, `C667`, `C669`, `C745`, `C747` flip to pass. `C631`, `C724`, `C682`,
`C686`, `C750`, `C028` still fail.

`C669` deserves a note because it looks like a coincidence and is not: with
`entity_id` surviving the name path at HIGH, `is_intersection_address`
(`pipeline.py:317`) caps it to MEDIUM, which is what the label asks for. The
cross-street address never had to be parsed.

### Step 2 — the row-level diff (Rule 4)

Diff the per-row snapshots. **Every changed row must be one of the five above,
and every change must be REVIEW → HIGH/MEDIUM on the entity the label names.**
A row that changes to a *different* entity is a regression regardless of what
the pass count does.

### Step 3 — Tier B and the determinism gate

The four brand metrics are flat by construction — `cluster_records` never calls
this predicate. Location accuracy and the health signals do run the row
pipeline through `process_complaints_clustered` and may move; record what they
do. Determinism gate must PASS.

### Step 4 — path agreement

251/251 today. It must not fall. This change affects both paths identically, so
a drop means something else moved.

### Step 5 — tests

`.venv/bin/python -m pytest -q`. Note: the venv's console scripts carry a stale
shebang from a repo move — invoke pytest through `python -m`.

---

## Done when

- Tier A is 245/251 with the five named rows flipped and nothing else changed.
- The `Starbucks Dupont` test still asserts a veto and still passes.
- Tier B brand metrics unchanged; location/health recorded either way.
- Path agreement 251/251.
- Full suite green, with the new tests.
- `EVAL.md` has a new scoreboard row (Rule 1) reporting the four brand metrics
  apart (Rule 3) and the per-row diff (Rule 4).

---

## Constraints

- `src/disambiguate.py` only, plus tests. Not `src/config.py`, not
  `src/clean_names.py`, not `src/pipeline.py`.
- Do not edit any word list or threshold.
- Do not touch `_distinctive_overlap`'s signature or its `use_phrase_rescue`
  default.
- `EVAL.md` Rule 2 — run evals, never edit them.
- Report what you measure. Every number here was measured at `46f9162`; a
  materially different one means you deviated and is worth stopping over.

---

## What this brief does not decide

- **`C028`.** Different root cause, and the label itself is in question. See
  `TASK_RESOLVE4_c028_label_question.md`.
- **The corrupted-street failures** (`C631`, `C724`, `C682`, `C686`, `C750`).
  `RESOLVE-2` and `RESOLVE-3`. `C631`/`C724` need this task *and* `RESOLVE-2`;
  neither alone moves them.
- **Whether `DC_NEIGHBORHOOD_WORDS` should carry `RIGGS`.** It should, and
  nothing here depends on the answer.
- **Tier B's residual wrong merges.** The `1 PARKING` family and
  `EL CAMINO DC`/`EL CAMINO` are a Stage 0a generic-token defect in
  `src/clustering.py`, which this predicate is not part of.
