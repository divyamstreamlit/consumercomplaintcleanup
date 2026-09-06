# PARSE-1 — the two `parse_premise_address` definitions

**Date:** 2026-09-05
**Status authority:** `EVAL.md` scoreboard row 53. This note records a
measurement and an implementation boundary; it does not declare itself done.

`parse_premise_address` is defined twice, in two builder scripts, against the
same upstream `data/raw/DC_Basic_Business_Licenses.csv` column:

- `scripts/build_residential_reference.py:103` → `dc_residential_relationships.csv.gz`
- `scripts/build_reference_from_bbl.py:133` → `dc_businesses_proposed.csv`

(Line numbers refreshed 2026-09-05 after rows 56 and 57.)

The two disagree. **Most of that disagreement has no outcome, and this brief
exists mainly to record which part does.**

---

## Population

Every distinct non-null `PREMISEADDRESS` string in the upstream export:
**268,400 rows, 163,623 distinct strings.** Both functions were imported from
their own modules and called on the same string. MEASURED 2026-09-05.

| outcome | distinct strings |
|---|---:|
| identical | 75,218 |
| street line differs; city/state/zip agree | 48,837 |
| both drop | 39,485 |
| residential drops, bbl keeps | 83 |
| bbl drops, residential keeps | 0 |

Of the 124,055 strings both functions keep, **39.4% disagree.** Against all
163,623 distinct strings the figure is 29.9%; both denominators are reported
because the first is the one that describes the products.

---

## The measured null — read this before scoping any fix

All 48,837 street-line differences are **absorbed by every lookup key either
product is read through.** MEASURED over the same population:

```
divergent pairs                                        48,837
src.residential.property_address_key   IDENTICAL       48,837
build_reference_from_bbl._address_dedup_key IDENTICAL  48,837
```

Zero survive. The reason is structural, not lucky: the differences consist
entirely of whether a unit/suite component is comma-separated or space-
separated, and `property_address_key` (`src/residential.py:149`) keeps only
house number, street name, street type, and quadrant — its docstring says it
"intentionally drops apartment/unit information, city, state, and ZIP."
`_address_dedup_key` reduces to the same four fields.

**So no match decision, in either lane, can move on the 48,837.** The
divergence is real in the stored `premise_address` / `address_line1` text and
in what a reviewer reads on screen; it is invisible to every join.

This is the failure mode `docs/DIAGNOSIS_FAILURE_CATALOGUE.md` §3 row 5 names —
exposure enumerated, outcome never measured. **A future session should not
spend a build cycle unifying the two parsers on the strength of the 29.9%.**

---

## Mechanism, attributed precisely

The divergence was first written up on 2026-09-04 with three causes named. Two
of the three were wrong. Corrected here in place, per the catalogue's Class II
idiom; the original reading is left visible rather than overwritten.

| claim as first written | status | what is actually true |
|---|---|---|
| "bbl joins the pre-city parts with a space" | **false** | Both join with `", "` (residential `:119`, bbl `:155`). The comma is removed one line later by `normalize_whitespace_punctuation` (bbl `:156`), whose `re.sub(r"[.,]+(?=\s|$)", "", text)` at `src/clean_addresses.py:554` strips any comma followed by whitespace or end-of-string. Residential never calls it. **This one call explains 48,831 of the 48,837 differences.** |
| "bbl blanks nothing" | **false** | bbl blanks `NONE` (`:154`, and since row 56 `:153` too); residential blanks the wider `_MISSING_VALUES` set (`:75`). The effect of that gap is exactly **6 strings**, all of them an `N/A` unit part that residential drops and bbl keeps. |
| "residential validates zip by fullmatch, bbl by match" | **true when written; closed 2026-09-05 by row 57** | `^(\d{5})(?:-\d{4})?$` fullmatch against `^\d{5}` match. Both definitions now compile the same anchored, punctuation-tolerant `^(\d{5})(?:-\d{4})?[\s.,-]*$` and call `fullmatch` (residential `:74`/`:116`, bbl `:85`/`:148`). This explained **82 of the 83** drop divergences — e.g. `1001 CONNECTICUT AVE NW, WASHINGTON, DC, 20036-`, whose trailing hyphen fails fullmatch. |

### The 83rd drop is a defect, not a divergence

```
raw : 1413 Morris RD SE, NONE, DC, 20020
res : None                       (city blanked by _text, row dropped)
bbl : ('1413 Morris RD SE', 'NONE', 'DC', '20020')
```

bbl emitted a **literal city of `NONE`** because it applied its `NONE` filter
only to street parts and took `city = parts[-3]` raw. (Line numbers as they
stood before row 56: `:123` and `:122`.) Residential's
`_text()` blanks it and drops the row.

**Latent, not live.** `data/reference/dc_businesses.csv` has **0 rows with city
`NONE`** across all 18,048 — MEASURED, not assumed. The shipped registry is a
reviewed artifact and this row did not reach it. The defect is in the builder,
so a refresh could surface it.

**Built 2026-09-05, scoreboard row 56.** `city` now goes through the same
placeholder rule as the street parts, hoisted into `_PLACEHOLDER_PARTS`; a
blanked city falls into the function's existing `if not street_line or not city`
and the row drops, as residential's `_text()` already made it. Re-measured over
the whole export before building: that Morris Rd string is the **only** one of
the 163,623 distinct strings that reaches a placeholder city, and the wider
`_MISSING_VALUES` set fires on the same one string, so the narrow rule and the
wide one are indistinguishable on this data. Product diff: **18,048 rows either
way, byte-identical, 0 rows differing.**

---

## Scope, if this is built

Only the part with an outcome:

1. **The 83 dropped rows.** Decide which zip validation is correct and apply one
   of them to both definitions. `20036-` is a well-formed 5-digit zip with
   trailing punctuation; bbl's `match` keeps it, residential's `fullmatch` does
   not. 82 addresses present in the storefront lane are absent from the
   residential lane for this reason alone. **Both halves built: residential
   2026-09-05, row 55; storefront 2026-09-05, row 57.** The rule chosen for both
   is the tolerant one, anchored — it keeps the punctuation and refuses the
   truncation, which neither original rule did on its own.
2. **The literal `NONE` city.** Route bbl's city through the same placeholder
   blanking its street parts already get. **Built 2026-09-05, row 56** — see
   the note above; the product is byte-identical, so this closes a latent
   builder defect and moves nothing shipped.

Explicitly **out of scope**: unifying the street-line rendering. It is measured
to change nothing, and touching it would rewrite 48,837 cells in a gitignored
product for no decision gain. If it is ever done, the reason must be display
consistency for reviewers, stated as such — not match quality.

## Re-measured at row granularity, 2026-09-05

Everything above counts **distinct strings over all 268,400 raw rows**. The
builders each read a filtered slice, so the population that decides scope is the
slice, not the export. Re-measured there:

| | rows |
|---|---:|
| residential lane (active `Business License`, housing subtypes) | 36,999 |
| dropped by residential, kept by bbl | 16 |
| — zip `fullmatch` vs `match` | 15 |
| — literal `NONE` city | 1 |
| of those 15, recoverable by a punctuation-tolerant zip | **14** |
| of those 15, malformed (`20152 349`) and correctly still dropped | 1 |
| storefront lane rows bbl emits with a placeholder city | **0** |

The 14 are the whole of scope item 1's live outcome, and they are worth more
than their count: **all 14 carry properties absent from the built index**, 13
distinct properties, **8 of them the Columbia Heights Village Apartments
buildings at 1300-1311 Columbia Rd NW** — one apartment complex missing from
the tenant-facing lane because its zip is written `20009-`.

### A third defect — built 2026-09-05, scoreboard row 57

bbl's `^\d{5}` is unanchored, so it does not merely tolerate trailing
punctuation — **it truncates**. On the storefront population, 31 kept rows fail
a strict zip check: 30 are punctuation, and one is
`3728 FRANKLIN D ROOSEVELT PL NE, WASHINGTON, DC, 200019`, read as `20001`.
That contradicts the function's own docstring ("dropped rather than guessed
at"), and the row is in the shipped registry as `Baf709fd2eee3`
(`MURPHY CONTRACTORS SERVICES LLC.`, zip `20001`).

Both counts above were reproduced 2026-09-05 before building: the 31 are the
30 bare-hyphen forms (`20036-` ×8, `20003-` ×5, `20001-` ×4, and 13 more) plus
`200019`, and the "strict check" they fail is residential's pre-row-55
`^(\d{5})(?:-\d{4})?$`.

**Correction — the paragraph that followed here was false.** It read:

> **So the tolerant rule must not simply be copied into bbl.** Applying it there
> drops that row on rebuild, 18,048 -> 18,047, which breaks the exact
> row-count reproduction scoreboard row 54 established.

That was reasoned from the parse, never run. It ignores what row 54 itself
built: `build_reference()` carries every existing `B` row through `kept` and
only *adds* what is new, and the shipped registry is already fully merged
(`new_b_rows` 0). Dropping the row at parse time therefore moves it out of
`skipped_existing_b_duplicates` (16,077 → 16,076) and changes nothing else.
MEASURED by running `build_reference()` against the real export both ways:
**18,048 rows either way, the two CSVs byte-identical, 0 rows differing**, and
the rebuilt frame equals the shipped `dc_businesses.csv` cell for cell. Row 54's
reproduction holds *because of* this fix's shape, not despite it.

The 27 other strings the anchored rule newly refuses — `122002` Gurgaon,
`201301` Noida, `020774` Upper Marlboro, and so on — are non-DC addresses the
existing `state != "DC"` check already dropped, so they never reached the
product either.

**The owner call this left open is now closed — row 58, 2026-09-05.** The
builder no longer *creates* the guessed row: it emits 0 rows for
`3728 FRANKLIN D ROOSEVELT PL NE` where it used to emit one. The row already
written stayed in `data/reference/dc_businesses.csv` carrying zip `20001`, and
no rebuild removes it, because the builder never deletes.

This brief said the true zip was "unrecoverable from the source", equally
consistent with `20001` and `20019`. **That was wrong, and it was wrong because
the question was asked of one string instead of the export.** The owner supplied
`20019` from Yelp; checking it against the export corroborated it far more
strongly than the outside source did. Every other Franklin D Roosevelt Pl NE
address in the raw data reads `20019`:

```
3703, 3707, 3709, 3710, 3715, 3725, 3727, 3730 FRANKLIN D ROOSEVELT PL NE  ->  20019
3728 FRANKLIN D ROOSEVELT PL NE                                            ->  200019
```

So `200019` is an inserted digit in `20019`, and the old `^\d{5}` did not merely
truncate — **it kept the wrong five digits**, relocating the business from
Deanwood (NE) to Shaw. The registry cell was corrected to `20019` under explicit
owner authorisation; the builder rule was left refusing the string, because
which five of six digits are real is a fact about the block and not about the
string `parse_premise_address` is handed.

## Not done here

- **Both scope items are built** — item 1's residential half at row 55, item 2
  at row 56, item 1's storefront half at row 57. What remains open is the
  street-line rendering, which is measured to change nothing. The owner call
  row 57 narrowed was closed by **row 58**: `Baf709fd2eee3`'s zip is now
  `20019`, the value every other address on its block carries. A **fourth** divergence is
  recorded but not fixed: residential blanks the wider `_MISSING_VALUES` set
  where bbl blanks only `NONE`. Its measured effect is **6 strings, all `N/A`
  unit parts of a street line** — so closing it is the rendering item, not a
  correctness fix.
- The two definitions were **not** merged into a shared helper. That is the
  obvious refactor and it is still deliberately not briefed, though the reason
  has changed: as of row 57 the zip rules agree and only the street-line
  rendering and the placeholder set differ, so a merge would now freeze a rule
  both sides already share plus one measured-inert difference. It is a
  refactor with no defect behind it, which is a weaker case for spending a
  build cycle than the one row 56 recorded, not a stronger one.
- **No complaint corpus exercises either product's `premise_address` text.**
  Tier A holds no residential row; Tier B is ~93% `registry_derived`. A flat
  eval after any fix here is zero *observed*, not zero *exposure* — the same
  blind spot scoreboard row 52 records for the RentRegistry lane.
- The 129 rows in the shipped registry that carry a comma in `address_line1`
  were noticed and traced only far enough to rule this brief out as their
  cause: **all 129 have `business_type == "Certified Business Enterprise
  (DSLBD)"`** (MEASURED), so they enter through the DSLBD merge and never pass
  through either `parse_premise_address`. Whether that source should be
  comma-stripped for consistency is a separate question and is not asked here.
