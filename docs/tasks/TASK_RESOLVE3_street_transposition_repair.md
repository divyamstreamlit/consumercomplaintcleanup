# Task RESOLVE-3 — Admit a single adjacent transposition in an unknown street name

**This task does not move `_STREET_NAME_MATCH_THRESHOLD` either.** `RESOLVE-2`
rejected that for reasons that apply here unchanged; this brief adds the
measurement that closes the question for `MONORE` specifically.

Read `EVAL.md` Rules 1 and 2 before starting. You may run evaluations; you may
not edit them.

**Depends on `RESOLVE-2`** for the vocabulary guard, which is the same guard and
should not be written twice. Land `RESOLVE-2` first.

---

## Outcome

`701 Monore St NE` is a keyboard transposition of `701 Monroe St NE`.
`disambiguate_by_address` **already resolves it correctly** — it returns
`B63c2ee098c92` / `Trader Joe's #820` at HIGH — and
`address_consistency_check` then throws that answer away on
`street_name_mismatch`.

After this task, a street name the registry has never heard of that is exactly
one adjacent transposition away from the candidate's street is treated as the
same street.

**Two Tier A rows turn on this**: `C686` and `C750`.

---

## The defect

### Traced, and the surprise is where it is not

| Stage | `701 Monore St NE` | `701 Monroe St NE` (control) |
|---|---|---|
| `classify_match` | REVIEW — `#820` and `#819` both 95.0, gap 0 | REVIEW, same tie |
| `disambiguate_by_address` | **`B63c2ee098c92` / HIGH** | `B63c2ee098c92` / HIGH |
| `address_consistency_check` | **`street_name_mismatch`** | `ok` |
| final | REVIEW, no `entity_id` | HIGH |
| label | HIGH | — |

The tie between the two Trader Joe's locations is correct behaviour and is not
what fails. The address disambiguation is correct too, and copes with the typo
because it scores whole street lines with `token_set_ratio` against a threshold
of 80. The row is lost only at the final consistency check, which scores the
street *token* alone with `fuzz.ratio` against 85.

**Two functions in the same pipeline disagree about whether `Monore` is
`Monroe`, and the stricter one runs last and wins.**

### Why `fuzz.ratio` says no

`fuzz.ratio("MONORE", "MONROE") = 83.3`, against a threshold of 85.

The reason is structural: `fuzz.ratio` is built on a longest-common-subsequence
alignment, in which an adjacent transposition costs **two** edits, not one.

| Pair | `fuzz.ratio` | Levenshtein | OSA (Damerau, restricted) |
|---|---:|---:|---:|
| `MONORE` / `MONROE` | 83.3 | **2** | **1** |
| `WATER` / `WALTER` | 90.9 | 1 | 1 |

A six-character street name has no room for a two-edit penalty under an 85-point
cutoff. So the threshold does not reject `MONORE` because the evidence is weak —
it rejects it because the scorer charges double for the one corruption a
keyboard produces most often.

---

## Design — settled, do not redesign

### The predicate

New in `src/clean_addresses.py`, beside `ocr_repair_ordinal_street`:

```python
from rapidfuzz.distance import Levenshtein, OSA

_MIN_TRANSPOSITION_LEN = 5


def is_single_transposition(a: str, b: str) -> bool:
    """True if `a` and `b` differ by exactly one adjacent transposition.

    OSA charges an adjacent swap 1 and plain Levenshtein charges it 2, so the
    pair (OSA == 1, Levenshtein == 2) identifies a transposition and *only* a
    transposition: a substitution, insertion or deletion scores 1 under both.
    """
    a, b = a.upper(), b.upper()
    if len(a) < _MIN_TRANSPOSITION_LEN or len(b) < _MIN_TRANSPOSITION_LEN:
        return False
    return OSA.distance(a, b) == 1 and Levenshtein.distance(a, b) == 2
```

The `(OSA == 1, Levenshtein == 2)` pair is the whole design. It is not a
similarity score with a cutoff; it is an exact characterization of one edit
operation. `WATER`/`WALTER` — an insertion — scores 1 under both and is
excluded, which is what a looser "edit distance ≤ 1" rule would have wrongly
admitted.

`_MIN_TRANSPOSITION_LEN = 5` keeps the rule away from DC's short streets. A
4-character street has 3 adjacent pairs to swap and the vocabulary is dense
there; 5 costs nothing measured and removes the question.

### Where it is applied

`src/disambiguate.py`, in `address_consistency_check`, folded into the block
`RESOLVE-2` added so there is one guarded repair site rather than two:

```python
    if entered_street != ref_street and entered_street not in suffix_index:
        if ocr_repair_ordinal_street(entered_street) == ref_street:
            entered_street = ref_street
        elif is_single_transposition(entered_street, ref_street):
            entered_street = ref_street
```

The two guards are `RESOLVE-2`'s, unchanged and for the same reasons:

1. **`entered_street not in suffix_index`** — a street the registry knows is
   never reinterpreted as a typo of another. This is what makes the rule safe
   in the direction that matters: `WATER` is a real DC street, so even if the
   distance rule admitted insertions it could not turn `WATER` into `WALTER`.

2. **the repair must land on `ref_street`** — it can only confirm the candidate
   the name path already chose, never redirect to a different one.

---

## Collision analysis — measured 2026-08-18 on the 18,048-row registry

Vocabulary = `build_street_suffix_index` keys: **785 street names**, **630** of
them 5 characters or longer (the rule's domain).

| Question | Answer |
|---|---:|
| Pairs of **distinct known streets** one adjacent transposition apart | **0** |
| Known streets one transposition from `MONORE` | **1** — `MONROE` |

Zero collisions among 630 real street names, over all 198,135 pairs. The rule
cannot confuse two DC streets with each other, because no two DC streets are
one transposition apart. That is a property of the vocabulary, measured, not an
assumption — and it is why this rule can be admitted while a threshold move
cannot.

---

## Rejected alternatives — read before "improving" the design

### Rejected: lower the threshold from 85 to 83

The smallest move that reaches `MONORE`. It is a blunt instrument aimed at a
precise problem, and the two adversarial sets contain 15 `wrong_adjacent_street`
and 4 `wrong_state_named_street` rows whose job is to make the pipeline reject a
plausible street. A 2-point global loosening puts nineteen passing rows at
unmeasured risk to gain two. The transposition rule gains the same two rows and
is provably incapable of relating any two real DC streets.

### Rejected: `edit distance <= 1`

Admits `WATER` → `WALTER`, `12TH` → `2TH`, and every single-character
substitution. It is the rule that *looks* equivalent and is materially looser:
substitutions and insertions are how genuinely different streets differ, while a
transposition is how a typist misses.

### Rejected: use `Jaro-Winkler` instead

`JaroWinkler.similarity("MONORE", "MONROE")` is high, but so it is for many
unrelated short strings, and it reintroduces exactly the thing this design
avoids — a similarity score needing a cutoff, whose behaviour has to be
re-argued for every street length.

### Rejected: fix `disambiguate_by_address` to agree with the check instead

The inverse repair — make the *search* path as strict as the verification path —
would lose rows the pipeline currently gets right, and the search path's
judgement is the one the label agrees with here.

### Rejected: allow more than one transposition

Two transpositions in a short street name is not a typo pattern, it is a
different word. Nothing in the eval sets asks for it.

---

## Change 1 — `src/clean_addresses.py`

Add `_MIN_TRANSPOSITION_LEN` and `is_single_transposition`, with the OSA /
Levenshtein reasoning in the docstring — a reader who does not know that OSA and
Levenshtein price a swap differently will read the two-distance test as
redundant and "simplify" it into the rejected `distance <= 1` rule.

`rapidfuzz` is already a dependency; `rapidfuzz.distance` is a new import in
this module.

## Change 2 — `src/disambiguate.py`

Extend `RESOLVE-2`'s guarded block with the `elif`. No new guard, no second
site.

## Change 3 — tests

`tests/test_clean_addresses.py`:

- `MONORE`/`MONROE` → `True`
- `WATER`/`WALTER` → `False` — **the insertion case. This test is the reason the
  design is two distances instead of one; do not delete it if it fails.**
- a pure substitution (`MONROE`/`MONRUE`) → `False`
- identical strings → `False` (distance 0, not a transposition)
- a short pair under the length floor → `False`
- symmetry: the predicate holds in both argument orders

`tests/test_disambiguate.py`:

- `701 Monore St NE` vs `701 MONROE ST` → `"ok"`
- a transposition landing on a known street that is **not** the candidate's →
  still `street_name_mismatch`
- an entered street that is itself in `suffix_index` is never repaired, even
  when a transposition of it exists in the vocabulary
- `RESOLVE-2`'s pins still pass unchanged

---

## Verification

### Step 0 — baseline

`RESOLVE-2`'s post-state: Tier A **248/251**, Tier B 0.47% / 0.98% / 98.03% / 9,
path agreement 251/251.

### Step 1 — Tier A

Expected: **250/251** — `44/45, 45/45, 21/21, 90/90, 50/50`. Both adversarial
sets clean. `C028` is the only remaining failure, and it is `RESOLVE-4`.

### Step 2 — the row-level diff (Rule 4)

`C686` and `C750` only, REVIEW → HIGH on `B63c2ee098c92`.

### Step 3 — the categories that must not move

Report `wrong_adjacent_street` (15), `wrong_state_named_street` (4),
`street_name_typo` (13) and `wrong_street_suffix` (10) **by category**, not
folded into the total. A pass count that rises while a rejection category falls
is a regression wearing a green number.

### Step 4 — Tier B, determinism, path agreement, tests

Brand metrics flat by construction; location/health recorded either way;
determinism PASS; path agreement 251/251; full suite green.

---

## Done when

- Tier A 250/251, with both adversarial sets at 90/90 and 50/50.
- Every rejection category still at its baseline count.
- `_STREET_NAME_MATCH_THRESHOLD` is still 85.
- The `WATER`/`WALTER` test asserts `False` and passes.
- New `EVAL.md` scoreboard row.

---

## Constraints

- `src/clean_addresses.py` and `src/disambiguate.py` only, plus tests.
- No threshold changes.
- One repair site in `address_consistency_check`, not two.
- Do not touch `disambiguate_by_address`.
- `EVAL.md` Rule 2.

---

## What this brief does not decide

- **`C028`.** `RESOLVE-4`.
- **Whether the two street-scoring paths should be unified.** They disagree by
  design — one searches, one verifies — and this task narrows the disagreement
  without merging them. A real unification is a larger change with its own
  measurement.
- **Transpositions in business names.** `_TOKEN_TYPO_THRESHOLD` has the same
  double-charge blind spot and it is not in scope here; the name side has the
  tie guard and the distinctive-token guard, which the address side does not.
