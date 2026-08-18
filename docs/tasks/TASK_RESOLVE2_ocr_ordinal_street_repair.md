# Task RESOLVE-2 — Extend the existing OCR repair from house numbers to ordinal street names

**This task does not move `_STREET_NAME_MATCH_THRESHOLD`.** The threshold is not
the defect and lowering it is measurably unsafe — see "Rejected alternatives".
If your diff changes an 85 to anything, the diff is wrong.

Read `EVAL.md` Rules 1 and 2 before starting. You may run evaluations; you may
not edit them.

**Depends on `RESOLVE-1`.** `C631`/`C724` need both. Land `RESOLVE-1` first, or
this task's Tier A number will not be reproducible.

---

## Outcome

`src/clean_addresses.py` already repairs glyph-confusion OCR damage in house
numbers (`_ocr_correct_house_number`, line 236). Street names get no such
treatment, so `1506 2lst St NW` fails to match a business registered on `21ST
ST NW` and the row is pushed to human REVIEW.

After this task, the same closed substitution map applies to street names that
are DC's numbered ordinals, under a grammar check and a registry-vocabulary
check that between them make the repair unable to invent a street.

**Three Tier A rows turn on this**: `C682` on its own, `C631` and `C724`
together with `RESOLVE-1`.

---

## The defect

### Where it is

`src/disambiguate.py:604`, inside `address_consistency_check`:

```python
if entered_street != ref_street:
    ratio = fuzz.ratio(entered_street, ref_street)
    ...two fallbacks for usaddress mis-tagging...
    if ratio < _STREET_NAME_MATCH_THRESHOLD:      # 85
        return "street_name_mismatch"
```

`street_name_mismatch` is one of the three blocking verdicts
(`pipeline.py:294`): it discards `entity_id`, sets REVIEW, and keeps the
candidate only as `suggested_entity_id`.

### The measurement

| Entered | Registry | `fuzz.ratio` | vs 85 |
|---|---|---:|---|
| `2LST` | `21ST` | 75.0 | reject |
| `STH` | `5TH` | 66.7 | reject |
| `MONORE` | `MONROE` | 83.3 | reject (`RESOLVE-3`) |

All three sit below the threshold, and in each case the correct entity was
already sitting in `suggested_entity_id` when the row was written out. On
`C631` the recorded `resolution_notes` is literally `street_name_mismatch` and
`suggested_entity_id` is `Bd401980ff7d6` — the answer the label wants.

### Why a ratio threshold is the wrong instrument here

`fuzz.ratio` is length-sensitive, so a fixed cutoff enforces a rule nobody
wrote down: **one typo is tolerated in a street of 7+ characters and in no
shorter street.** A single edit in `MASSACHUSETTS` scores 92.3 and passes; the
same single edit in `MONROE` scores 83.3 and fails; in `5TH` it scores 66.7.
DC's street vocabulary is mostly short — 62 numbered ordinals and 20-odd single
letters — so the threshold is at its blindest exactly where the city's streets
are densest.

The repair below is length-independent because it does not measure similarity
at all. It asks whether one specific, enumerable corruption happened.

### The precedent this follows

`src/clean_addresses.py:228-239` already does this for house numbers:

```python
_OCR_DIGIT_SUBS = {"O": "0", "I": "1", "L": "1"}
_OCR_HOUSE_NUMBER_RE = re.compile(r"^[0-9OIl]+$")

def _ocr_correct_house_number(token: str) -> str:
    if not token or token.isdigit() or not _OCR_HOUSE_NUMBER_RE.fullmatch(token):
        return token
    return "".join(_OCR_DIGIT_SUBS.get(c.upper(), c) for c in token)
```

and its comment records the reasoning: the substitution is scoped to tokens that
are *entirely* digits plus the confusable letters, so a legitimate letter-suffix
house number (`1350A`) is untouched because `A` fails the `fullmatch`.

This is why `9OO F St NW` (`C667`, `C745`) already parses to house number `900`
and needs nothing from this task. **Do not widen `_OCR_DIGIT_SUBS` or
`_OCR_HOUSE_NUMBER_RE`** — the street rule gets its own map, because `S`→`5`
would let a house number of `SSS` become `555`.

---

## Design — settled, do not redesign

### The repair

New in `src/clean_addresses.py`, beside the house-number rule it mirrors:

```python
_OCR_STREET_SUBS = {"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"}
_OCR_ORDINAL_RE = re.compile(r"^([0-9OILSBZ]+)(ST|ND|RD|TH)$")
_CANONICAL_ORDINAL_RE = re.compile(r"^\d+(ST|ND|RD|TH)$")


def _ordinal_suffix(n: int) -> str:
    if n % 100 in (11, 12, 13):
        return "TH"
    return {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")


def ocr_repair_ordinal_street(token: str) -> str | None:
    """The ordinal street `token` is a glyph-confusion misreading of, or None."""
    token = token.upper()
    if _CANONICAL_ORDINAL_RE.fullmatch(token):
        return None                      # already a well-formed ordinal
    match = _OCR_ORDINAL_RE.fullmatch(token)
    if not match:
        return None
    prefix, suffix = match.groups()
    digits = "".join(_OCR_STREET_SUBS.get(c, c) for c in prefix)
    if not digits.isdigit():
        return None
    number = int(digits)
    if number == 0 or _ordinal_suffix(number) != suffix:
        return None
    return f"{number}{suffix}"
```

**The grammar check is load-bearing, not decoration.** `LIST` substitutes to
`11ST`, and 11 takes `TH`, so the repair declines it. Without that line the rule
would rewrite ordinary English words that happen to end in `ST`/`TH`.

### Where it is applied

`src/disambiguate.py`, in `address_consistency_check`, immediately after
`entered_street` and `ref_street` are canonicalized and **before** the existing
`if entered_street != ref_street:` block:

```python
    # OCR glyph damage in a numbered street ("2lst" for "21st", "Sth" for
    # "5th") lands 8-18 points under _STREET_NAME_MATCH_THRESHOLD, so the
    # fuzzy path below cannot reach it and the row is pushed to REVIEW with
    # the right entity already sitting in suggested_entity_id. Repair it only
    # when the entered street is not itself a street the registry knows AND
    # the repair lands exactly on this candidate's street: the rule can then
    # never move a match onto a business the entered address did not name.
    if (
        entered_street != ref_street
        and entered_street not in suffix_index
        and ocr_repair_ordinal_street(entered_street) == ref_street
    ):
        entered_street = ref_street
```

Two guards, and both matter:

1. **`entered_street not in suffix_index`** — `suffix_index` is
   `build_street_suffix_index(reference_df)`, already built once per run and
   already a parameter of this function, so no new index is introduced. Its keys
   are the 785 canonicalized street names the registry actually uses. A street
   the registry knows is never "repaired".

2. **`== ref_street`** — the repair may only make the entered street equal the
   street of the candidate the name path already chose. It cannot redirect a
   match; the strongest thing it can do is convert a REVIEW into a resolution of
   the candidate that was already named.

### Deliberately not applied in `disambiguate_by_address`

That function *searches* for candidates; a bad repair there would pull an entire
different street's businesses into contention. `address_consistency_check`
*verifies* a candidate that has already been chosen on name evidence, so a
repair there is bounded by guard 2 above. Leave the search path alone.

---

## Collision analysis — measured 2026-08-18 on the 18,048-row registry

Street vocabulary = `build_street_suffix_index` keys: **785 street names**, of
which **62** are well-formed numbered ordinals.

| Question | Answer |
|---|---|
| Known streets the repair would rewrite | **0 of 785** |
| Known-street → known-street collisions | **0** (follows from the above) |
| `2LST` repairs to | `21ST` — in the vocabulary |
| `STH` repairs to | `5TH` — in the vocabulary |

Words the rule was checked against by hand:

```
SOUTH -> None    NORTH -> None    LIST -> None     MIST -> None
BEST  -> None    WEST  -> None    EAST -> None     FIRST -> None
ZOO   -> None    OLIVE -> None
BOOTH -> '800TH'   SIST -> '51ST'
```

`SOUTH` and `NORTH` fail the character class (`U`, `R`). `LIST`, `BEST`, `WEST`,
`FIRST` fail the ordinal grammar. `BOOTH` is the one genuine misfire — it
substitutes to `800TH`, which is well-formed — and it is harmless because
`800TH` is not in the 785-name vocabulary, so guard 2 rejects it. `SIST` →
`51ST` is a correct repair: 51st St NE is a real DC street.

---

## Rejected alternatives — read before "improving" the design

### Rejected: lower `_STREET_NAME_MATCH_THRESHOLD`

Catching `STH`/`5TH` at 66.7 means a cutoff of 66 or below. The two adversarial
sets contain **15 `wrong_adjacent_street` rows and 4 `wrong_state_named_street`
rows, all currently passing**, whose entire job is to make the pipeline
*reject* a plausible-looking street. A cutoff in the 60s is a direct attack on
them. Even 83 — the smallest move that would reach `MONORE` — buys two rows
against an unmeasured risk to nineteen.

The threshold is also the wrong shape for the problem (see "Why a ratio
threshold is the wrong instrument"). Leave it at 85.

### Rejected: an open substitution search

Trying every letter→digit substitution and accepting anything that lands in the
vocabulary would repair `MONORE` too — by coincidence, not by rule — and has no
bound on what else it accepts. The closed map plus the ordinal grammar is what
makes the misfire surface enumerable and, measured, zero.

### Rejected: widen `_OCR_DIGIT_SUBS`

`S`→`5` and `B`→`8` in the house-number rule would let `SSS` become `555`.
House numbers have no grammar to check the result against, which is exactly why
the street rule can afford a bigger map and the house-number rule cannot.

### Rejected: repair the registry side too

The registry is professionally entered and *is* the vocabulary the guard checks
against. Repairing it would mean checking the vocabulary against itself.

---

## Change 1 — `src/clean_addresses.py`

Add `_OCR_STREET_SUBS`, `_OCR_ORDINAL_RE`, `_CANONICAL_ORDINAL_RE`,
`_ordinal_suffix`, `ocr_repair_ordinal_street`. Place them next to
`_ocr_correct_house_number` with a comment tying the two together, since the
whole point is that they are one idea at two granularities.

## Change 2 — `src/disambiguate.py`

Import `ocr_repair_ordinal_street` and add the guarded block described above.
Nothing else in the function moves.

## Change 3 — tests

`tests/test_clean_addresses.py` — the repair in isolation:

- `2LST → 21ST`, `STH → 5TH`, `SIST → 51ST`
- already-canonical input returns `None`: `21ST`, `5TH`, `1ST`
- grammar rejections: `LIST` (11 takes TH), and a constructed `2ND`-family case
- character-class rejections: `SOUTH`, `NORTH`, `MIST`
- `BOOTH → 800TH` — **assert this fires.** It documents that the vocabulary
  guard, not the repair, is what stops it. Do not "fix" the repair to reject it.
- lower-case input is handled (`2lst`)

`tests/test_disambiguate.py` — the guarded integration:

- `1506 2lst St NW` vs `1504 1506 21ST ST NW` → `"ok"`
- `1309 Sth St NE` vs `1309 5TH ST NE` → `"ok"`
- a repair that lands on a *different* known street than the candidate's is
  **not** applied — still `street_name_mismatch`
- an entered street that is itself in `suffix_index` is never repaired
- `701 Monore St NE` vs `701 MONROE ST` → still `street_name_mismatch`
  (`RESOLVE-3`'s job; pin it here so the two tasks stay separable)

---

## Verification

### Step 0 — baseline

Re-run `RESOLVE-1`'s post-state: Tier A **245/251**, Tier B 0.47% / 0.98% /
98.03% / 9, path agreement 251/251.

### Step 1 — Tier A

Expected: **248/251** — `44/45, 45/45, 21/21, 89/90, 49/50`. `C682`, `C631`,
`C724` flip. `C686`, `C750`, `C028` still fail.

### Step 2 — the row-level diff (Rule 4)

Only those three rows may change, and each must go REVIEW → HIGH on the entity
the label names. Watch the `resolution_notes` column: `street_name_mismatch`
must disappear from those rows and appear on no new one.

### Step 3 — Tier B, determinism, path agreement

Brand metrics flat by construction. Location/health recorded either way.
Determinism PASS. Path agreement must stay 251/251.

### Step 4 — tests

`.venv/bin/python -m pytest -q`.

---

## Done when

- Tier A 248/251, exactly three rows changed since `RESOLVE-1`.
- The 15 `wrong_adjacent_street` and 4 `wrong_state_named_street` rows still
  pass. Check this explicitly by category, not by the total.
- `_STREET_NAME_MATCH_THRESHOLD` is still 85.
- Full suite green; `BOOTH → 800TH` asserted rather than suppressed.
- New `EVAL.md` scoreboard row.

---

## Constraints

- `src/clean_addresses.py` and `src/disambiguate.py` only, plus tests.
- No threshold changes anywhere.
- No new once-per-run index — use the `suffix_index` the function already takes.
- Do not apply the repair inside `disambiguate_by_address`.
- Do not touch `_ocr_correct_house_number`, `_OCR_DIGIT_SUBS`, or
  `_OCR_HOUSE_NUMBER_RE`.
- `EVAL.md` Rule 2.

---

## What this brief does not decide

- **`MONORE`/`MONROE`.** A transposition, not glyph confusion; no substitution
  map reaches it. `RESOLVE-3`.
- **Whether the repair belongs in `parse_address`** so `standardize_address`
  emits a corrected street. It does not need to: when the verdict is `"ok"` the
  pipeline already writes the *registry's* canonical address
  (`pipeline.py:305-306`), which is the corrected form by definition.
- **Non-ordinal street OCR damage** (`WISC0NSIN`, `PENNSYLVAN1A`). Real, not
  present in any eval row, and it needs the vocabulary lookup to do the
  admitting rather than a grammar check. Out of scope.
