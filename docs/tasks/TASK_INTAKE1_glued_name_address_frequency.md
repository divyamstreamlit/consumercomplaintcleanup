# TASK INTAKE-1 — measure addresses glued into the name field

**Date:** 2026-09-16  
**Status:** frequency gate blocked; implementation deferred.  
**Scope:** intake-boundary pre-processing only (`app.py` / `scripts/clean_batch.py`).
No change inside `src/` is authorised by this task.

---

## 0. Decision

Do not build the splitter yet. The repository contains no real consumer-
complaint export on which to measure the target shape. A zero from the available
synthetic and registry-derived corpora cannot establish that the shape is rare
in historical complaint data.

This result does not close the item as "not worth building." It leaves the item
at its required frequency gate until a real, preferably redacted, complaint
export is available.

## 1. Target shape

The target is a row in which:

1. `entered_address` is blank; and
2. `entered_business_name` contains a house number followed by a street name
   and a street-type token.

The motivating row is:

```text
entered_business_name = "Starbucks Coffee, 1000 H St NW"
entered_address = ""
```

The measurement predicate was controlled against that row before the census.
It matched `1000 H St`, so a zero below does not come from a predicate that
misses the motivating example. The street-type vocabulary covered common long
and abbreviated forms of street, avenue, road, boulevard, drive, lane, court,
place, parkway, way, terrace, and circle.

## 2. What is and is not available

`README.md` states that the project was built and tested only with synthetic
complaint data because real consumer complaint data is confidential. The one
large real export in the checkout,
`data/reference/registrations_2026-09-01T18-00-00-473Z.csv`, is a 19,943-row
RentRegistry export. It is not complaint intake and has neither
`entered_business_name` nor `entered_address`.

`output/api_log.csv` contains 27 runtime API records. It is not a complaint
export, and none of its rows has a blank address. It is reported separately
below rather than treated as the requested population.

## 3. Census

**MEASURED 2026-09-16:** 0 target rows in every compatible local corpus.

| corpus | rows | blank-address rows | target rows | provenance |
|---|---:|---:|---:|---|
| `data/eval/cluster_labels_v1.csv` | 1,605 | 98 | 0 | registry-derived / synthetic Tier B |
| `data/synthetic/eval_dirty_cases_1.csv` | 45 | 3 | 0 | synthetic |
| `data/synthetic/eval_dirty_cases_2.csv` | 45 | 1 | 0 | synthetic |
| `data/synthetic/eval_dirty_cases_3.csv` | 21 | 4 | 0 | synthetic |
| `data/synthetic/adversarial_cases_codex_3_address_alternates.csv` | 90 | 0 | 0 | synthetic |
| `data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv` | 50 | 0 | 0 | synthetic, duplicate suite not counted in Tier A |
| `data/synthetic/sample_complaints.csv` | 40 | 0 | 0 | synthetic sample |
| `data/synthetic/api_test_cases.csv` | 45 | 0 | 0 | synthetic |
| `data/synthetic/tenant_cases_v1.csv` | 24 | 1 | 0 | synthetic |
| `api_smoke.csv` | 1 | 0 | 0 | smoke fixture |
| `output/api_log.csv` | 27 | 0 | 0 | runtime log, not an export |

The compatible non-log corpora contain 1,966 rows in total. Their combined
zero is useful only as a coverage note. It is not the frequency gate requested
for a real export.

## 4. Gate to resume work

Obtain a real complaint export with the intake name and address fields, or a
redacted extract that preserves punctuation, word order, and blankness in
those fields. Run the same predicate over the full export and record both the
numerator and denominator.

Only a material count authorises implementation. If that count clears the
gate, the change belongs before `process_complaints()` at both intake
boundaries. Its required controls remain:

1. Each glued fixture must produce the same `entity_id` and confidence as its
   hand-split twin.
2. `I bought a coffee at the Starbucks on H Street and was overcharged` must
   remain `HIGH`; prose containing `H Street` must not be split.
3. A name field that contains only an address must stay non-empty and remain
   `REVIEW`.
4. Tier A must remain 201/201. Any movement would show that the change escaped
   the intake boundary.

## 5. Repository effect

This measurement changed no code, evaluation label, scorer, source data,
generated output, or prior `EVAL.md` row. It therefore adds no scoreboard row:
this was a frequency investigation, not a build session.
