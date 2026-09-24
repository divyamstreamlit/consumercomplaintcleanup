# P1 — a glued unit number destroys the quadrant

> **Superseded plan (2026-09-24):** the work order now lives in docs/09_24_26CompleteAssessment.md; next-step lists below are historical.

**Date:** 2026-09-11
**Scheduled:** Friday 12 September (day 2 of the presentation runway)
**Parent:** `docs/tasks/PLAN_2026-09-11_presentation_runway.md` §3, item P1
**Status authority:** `EVAL.md` remains the project's status and measurement
authority. This file scopes work and records the measurements taken before the
work starts; it never says whether the work is done.

Every number below was measured on 2026-09-11 against the runway baseline —
pytest 629 passed, Tier A 201/201, residential index 26,262 properties /
77,683 relationships / 24,826 address keys. Measurements marked **PROTOTYPE**
came from a candidate rule applied by monkeypatch in the scratchpad; no file
under `src/` was edited to obtain them.

---

## 1. The defect

`property_address_key("2835 Gainesville St SE304")` returns
`"2835 GAINESVILLE ST"`. The quadrant is not mismatched — it is **gone**.

`usaddress` tags `SE304` as an `OccupancyIdentifier`, so
`StreetNamePostDirectional` comes back empty, and `property_address_key`
refuses to substitute a quadrant it was not given. That refusal is correct and
deliberate: "a quadrant is never discarded, so an NW complaint cannot match a
same-name SE street by address alone." The function is behaving as documented.
The parse beneath it is what is wrong, so the fix belongs above the key, not
inside it.

Cost, measured over 3,000 sampled real address keys (seed 11, both sources):
**2,996 of 3,000 misses, 0.1% recall.** A tenant who types their unit number
with no separator loses the building essentially always.

---

## 2. The failure family is wider than the probe measured

`scripts/probe_residential_coverage.py` tests one glued shape, `SE304`. Six
more shapes fail identically, and three near-neighbours already work. Measured
by direct call, all against `2835 Gainesville St …`:

| typed tail | resulting key | verdict |
|---|---|---|
| `SE304` | `'2835 GAINESVILLE ST'` | **fails** |
| `SE-304` | `'2835 GAINESVILLE ST'` | **fails** |
| `SE.304` | `'2835 GAINESVILLE ST'` | **fails** |
| `SE304B` | `'2835 GAINESVILLE ST'` | **fails** |
| `Southeast304` | `'2835 GAINESVILLE ST'` | **fails** |
| `SE304, Washington DC 20020` | `'2835 GAINESVILLE ST'` | **fails** |
| `se304` (lowercased) | `'2835 GAINESVILLE ST'` | **fails** |
| `SE 304` | `'2835 GAINESVILLE ST SE'` | works |
| `SE #304` / `SE#304` | `'2835 GAINESVILLE ST SE'` | works |
| `SE, 304` / `SE Apt 304` / `SE Apt304` | `'2835 GAINESVILLE ST SE'` | works |

Two consequences follow. The fix must cover the separator-punctuation forms
(`-`, `.`) and the spelled-out quadrant, not only the bare-digit form. And
**the probe under-reports the defect**, because it samples one variant of a
family of seven; extending it is part of this task, not a follow-on.

One shape compounds with P2. `property_address_key("70 N St SE304")` returns
**`''`** — an empty key, a total parse failure rather than a degraded one,
because the glued quadrant and the single-letter street name defeat the parse
together.

---

## 3. What must not be touched, and why the obvious rule is wrong

A rule keyed on "directional followed by digits" corrupts real data. `dc_businesses.csv`
holds **21 rows** in exactly that shape where the letter is a building wing,
not a quadrant:

```
1245 4TH ST SW E808          3003 VAN NESS ST NW APT S616
1301 DELAWARE AVE SW UNIT N118   800 4TH ST SW N723
70 N ST SE N301              530 N ST SW S408
```

Each already carries its correct quadrant. `E808` is the unit. Splitting it
would invent a directional the address does not have — and `70 N ST SE N301`
would suffer twice, since it also has a single-letter street name. **The rule
must therefore exclude single letters N, S, E and W entirely.**

A rule keyed on "quadrant followed by any character" is worse. `NEW` is
indistinguishable in shape from a glued unit `NEB`:

| pattern | registry matches |
|---|---|
| two-letter quadrant + digit (`NE304`) | **0** |
| two-letter quadrant + `.`/`-` + digit (`NE-304`) | **0** |
| spelled quadrant + digit (`Southeast304`) | **0** |
| **single letter + digit (`E808`)** | **21 — must not change** |
| two-letter quadrant + letter (`NEB`) | 471, and they are `NEW JERSEY`, `NEW YORK`, … |

So the glued-**letter** shape (`SE B`, typed `SEB`) is **out of scope**: no
lexical rule separates it from the first three letters of `NEW` or `SEWARD`.
Digits carry the distinction, because no DC street name contains one in that
position.

One more caution sits outside the address path. `data/eval/cluster_label_candidates.csv`
holds the entity name `DDC N NE-175, LLC` — the glued shape is legitimate
inside a **company name**. The normaliser must live in the address path only
and must never be reached from name cleaning.

---

## 4. Where the fix goes

`normalize_whitespace_punctuation` is the wrong home, despite being the
obvious one. It has six callers beyond `parse_address` —
`is_intersection_address`, `names_no_street`, `names_street_without_number`,
`is_out_of_district`, `src/api_resolve.py:44` (an API **cache key**), and
`scripts/build_reference_from_bbl.py:180` (the **reference builder**).
Changing it would move a cache key and a build artefact for no gain.

**Add a separate function and call it from `parse_address` alone**, after
`normalize_whitespace_punctuation` and before `usaddress.tag`:

```python
# A DC quadrant welded to a unit number is a typing habit, not a token:
# "2835 Gainesville St SE304". usaddress reads the whole of "SE304" as an
# OccupancyIdentifier, the post-directional comes back empty, and every
# consumer downstream loses the quadrant. Split them before tagging.
#
# Single letters are deliberately absent from the alternation. "1245 4TH ST
# SW E808" is a real registry shape where E808 is a building wing and the
# quadrant is already correct; 21 registry rows look like that. Only digits
# make the split safe -- no DC street name carries one here, so "NE304" is
# unambiguous where "NEB" is indistinguishable from "NEW".
_GLUED_QUADRANT_UNIT = re.compile(
    r"(?<![A-Za-z0-9])(NE|NW|SE|SW|NORTHEAST|NORTHWEST|SOUTHEAST|SOUTHWEST)[.\-]?(?=\d)",
    re.IGNORECASE,
)


def split_glued_quadrant_unit(text: str) -> str:
    """Separate a DC quadrant from a unit number welded onto it."""
    if not isinstance(text, str):
        return ""
    return _GLUED_QUADRANT_UNIT.sub(lambda m: m.group(1) + " ", text)
```

**Separator: a plain space, not `" #"`.** Both yield identical keys, so the
tie breaks on the reassembled text. A space gives
`'2835 GAINESVILLE ST SE, 304, WASHINGTON, DC'`; a `#` gives `', # 304,'` —
punctuation the complainant never typed. The space also matches what the
already-working `SE 304` path produces, so the two arrive at one output rather
than two.

---

## 5. Blast radius, measured before the fix is written

**PROTOTYPE.** The candidate rule was applied to every address in the
reference registry and the result compared through `standardize_address`:

> **registry rows whose output changes: 0 of 18,048.**

Every label and eval file was then scanned for cells the rule would touch:

| file | rows | cells touched |
|---|---|---|
| `adversarial_cases_codex_3_address_alternates.csv` | 90 | **0** |
| `eval_dirty_cases_1/2/3.csv` | 45 / 45 / 21 | **0** |
| `eval_stress_cases_v1_150.csv` | 150 | 0 |
| `api_test_cases.csv`, `sample_complaints.csv` | 45 / 40 | 0 |
| `cluster_labels_v1.csv` | 1,605 | 0 |
| `cluster_label_candidates.csv` | 1,209 | 2 — both **name** columns, see §3 |
| `tenant_cases_v1.csv` | 24 | 1 — T008, the case this fixes |

All four Tier A suites contain **zero** touchable cells, and the reference
side does not move. Tier A therefore has no content through which this change
can reach it.

**That is a prediction, not a result.** Rule 4 still requires the per-row diff
to be run and reported; absence from the labels is evidence the diff will be
empty, never a substitute for running it.

---

## 6. Predicted outcome

**PROTOTYPE.** The probe re-run with the rule patched in, same 3,000 sample
and same seed 11:

| variant | before | after |
|---|---:|---:|
| **`unit_glued_to_quadrant`** | **4 · 0.1%** | **3,000 · 100.0%** |
| `unit_comma_apt`, `unit_hash`, `unit_word`, `city_state_zip_appended` | 3,000 · 100.0% | 3,000 · 100.0% |
| `as_typed_clean`, `lowercased`, `trailing_period`, `double_spaced` | 2,999 · 100.0% | 2,999 · 100.0% |
| `quadrant_spelled_out` | 2,996 · 99.9% | 2,996 · 99.9% |
| `street_type_spelled_out` | 2,972 · ~~99.1%~~ ‡ | 2,972 · ~~99.1%~~ ‡ |

‡ Corrected 2026-09-12 by P2: this variant is the only one the probe builds
conditionally, and the probe divided it by the sample size anyway. The rate
over trials that actually ran was **99.90%**, and it is unmoved by P1 either
way — the correction changes the number, not P1's finding.

Safety, reported apart and never added to the above (Rule 3):
`quadrant_dropped` **4 → 4**, `quadrant_wrong` 0 → 0, `house_number_wrong`
0 → 0. One variant moves and nothing else does.

### Correction to the runway plan

`PLAN_2026-09-11_presentation_runway.md` §3 says of P5: "P1's normalisation
fixes most of them for free. **Verify the leak goes to 0.0% after P1 rather
than assuming.**" Verified — and the hypothesis is **wrong**. The leak stays
at exactly 4, because its cause is nine stored keys indexed without a
quadrant, which no query-side normalisation can reach. P5 keeps its full
scope and must be fixed on the build side. The instruction to verify rather
than assume is what caught this; the parent plan should be amended to say so.

---

## 7. Tests to write

In `tests/test_clean_addresses.py`, against `split_glued_quadrant_unit` and
`parse_address`:

1. Each of the seven failing shapes in §2 splits, and the post-directional
   survives tagging.
2. The spelled-out quadrant `Southeast304` splits to `Southeast 304`.
3. Case is preserved and matched case-insensitively (`se304`).
4. **Non-regression, one test per line:** `1245 4TH ST SW E808`,
   `70 N ST SE N301`, `3003 VAN NESS ST NW APT S616`, `530 N ST SW S408` pass
   through byte-identical.
5. `1818 NEW YORK AVENUE NE, Suite 208A` and `810 NEW JERSEY AVENUE NW` pass
   through byte-identical — the `NEW` guard.
6. Already-separated forms (`SE 304`, `SE #304`, `SE, 304`) are untouched and
   still parse.
7. Non-string input returns `""`, matching `normalize_whitespace_punctuation`.

In `tests/test_residential.py`:

8. `property_address_key("2835 Gainesville St SE304") == "2835 GAINESVILLE ST SE"`.
9. `property_address_key("70 N St SE304")` is non-empty and keeps its quadrant
   — the empty-key case from §2.
10. A glued query and its separated twin produce the **same** key.

In `scripts/probe_residential_coverage.py`:

11. Add `unit_glued_hyphen`, `unit_glued_period`, `unit_glued_spelled_quadrant`
    and `unit_glued_letter_suffix` to `build_variants`, so the probe measures
    the family rather than one member. The probe is not a scorer and not
    protected, so this needs no approval — but re-running it is part of the
    gate below.

Expect roughly **+14 tests**, so the `PYTEST_BASELINE` floor in
`.githooks/pre-push` rises from 629 to whatever the run reports. Raise it in
the same commit and say why in the scoreboard row; the hook's own comment
explains why leaving it behind re-opens a hole.

---

## 8. Explicitly out of scope

- **P2**, the spelled-out street type eating single-letter street names.
  `1915 9 1/2 St NW304` still keys to `'1915 1/2 ST NW'` after this fix — the
  quadrant returns, the `9` stays gone. Separate item, separate day.
- **The glued-letter shape** (`SEB`) — §3 shows no safe rule exists.
- **P5**, the nine quadrant-less stored keys — §6 shows P1 does not touch them.
- **Build-side re-keying** of any kind. This task changes the query path only.
- Any edit to a Tier A label file.

---

## 9. Gate

Run in this order and stop at the first red:

```bash
.venv/bin/python -m pytest -q
```

```bash
PYTHONPATH=. .venv/bin/python scripts/eval_against_labels.py --labels data/synthetic/eval_dirty_cases_1.csv
```

...and the other three suites, or simply let `.githooks/pre-push` run all four.
The governed target is **201/201 across 45, 45, 21, 90**.

**Per-row diff (Rule 4).** Capture each suite's per-row output before and
after, and diff them. The prediction in §5 is that the diff is empty. Report
which rows changed decision, not a headline count — and if the diff is empty,
say that it was run and was empty.

**Re-run the probe.** The residential sources are gitignored and live **only
in the main checkout**, so the probe cannot run from this worktree directly.
Stay in the worktree and point `--sources` at the main checkout's data:

```bash
cd /Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/.claude/worktrees/charming-villani-ce18f8 && PYTHONPATH=. /Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/.venv/bin/python scripts/probe_residential_coverage.py --sample 3000 --seed 11 --sources /Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/data/reference/dc_residential_relationships.csv.gz /Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project/data/reference/dc_rentregistry_relationships.csv.gz
```

Same sample and same seed as the baseline, or the two runs are not comparable.

### Correction 2026-09-12 — the recipe above replaces a wrong one

This section previously said to `cd` to the **main checkout** and pass
`PYTHONPATH=<worktree>`. That command runs, prints a full report, and measures
**the wrong code**. `scripts/probe_residential_coverage.py` line 46 does
`sys.path.insert(0, ".")`, which puts the *current directory* ahead of
`PYTHONPATH`, so `src.residential` and `src.clean_addresses` both resolve to
the main checkout's copies. MEASURED: under that invocation
`src.clean_addresses.__file__` is the main checkout's file and
`hasattr(ca, "split_glued_quadrant_unit")` is `False`.

The failure mode is the dangerous one — a green-looking run that silently
reports the baseline back to you. The first post-fix probe run of this task
produced an unchanged table for exactly this reason, and the change looked
inert until the import was checked. Direction of the fix: run **from the
worktree**, and move the data to the command rather than the code to the data.

Note also that zsh does not word-split an unquoted `$VAR`, so a shell variable
holding both source paths arrives as one argument. Pass the two paths
literally, as above.

**Scoreboard row.** Rule 1. Append row 64 to `EVAL.md` with the Tier A cells,
the per-row diff result, the probe's before/after on the glued variant, and
the new pytest floor. Tier B cells carry forward from row 62 unchanged — this
change cannot reach clustering. Never blend the probe's number into the Tier A
line (Rule 3).

---

## 10. Rollback

The change is one regex, one function, and one call site. If the per-row diff
is non-empty and the moved rows cannot be explained within the hour, revert
the `parse_address` call site and keep the function and its tests — the
residential lane can then call `split_glued_quadrant_unit` from
`property_address_key` alone, which fixes the demo-critical lane and leaves
the storefront lane exactly as it is today. That fallback is the reason the
function is written standalone rather than inlined.

---

## 11. Sequence and estimate

| step | work | estimate |
|---|---|---|
| 1 | Write `split_glued_quadrant_unit` + the `parse_address` call site | 15 min |
| 2 | Tests 1–10 | 45 min |
| 3 | Probe variants, test 11 | 20 min |
| 4 | Full gate: pytest, Tier A, per-row diff | 15 min run |
| 5 | Probe re-run, before/after captured | 10 min run |
| 6 | Raise `PYTEST_BASELINE`, append scoreboard row 64, commit | 20 min |
| 7 | Amend the parent plan's P5 paragraph with §6's correction | 10 min |

About **two and a half hours**, most of it tests and gate runs. The risk is
low and the blast radius is measured at zero, so the realistic failure mode is
not a regression but a surprise in the per-row diff — which is exactly what
step 4 exists to catch, and step 10 exists to absorb.
