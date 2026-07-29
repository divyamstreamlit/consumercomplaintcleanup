# Setup — What You Need to Author Test CSVs

*Read this first if the project is new to you on this machine. Five minutes.*

## Your job, in one sentence
You **write CSV files** of deliberately-messy, adversarial inputs — each row
anchored to a real DC business — and hand them back. You do **not** run the
matcher, the tests, or the grader on this machine. Someone on the project side
runs your CSVs through the pipeline to verify them. Your deliverable is the CSV
(plus notes), nothing else.

> Because you're not running anything, you don't need Python, a virtualenv, or
> any install step. You need to **read** two files and **write** one.

## What you need present
Confirm these three came with the repo — they're all you touch:

| File / folder | Why you need it | Must be present? |
|---|---|---|
| `data/reference/dc_businesses.csv` | The **real** registry. Every row you write anchors to a business in here. ~18,000 rows. | **Yes — critical.** |
| `data/synthetic/eval_dirty_cases_1.csv`, `..._2.csv` | Existing test sets. Your models to imitate for format and texture. | Yes |
| `data/synthetic/EVAL_CSV_SPEC.md` | The authoritative column spec. | Yes |

If `dc_businesses.csv` is missing or tiny, stop — you have an incomplete copy.
Ask whoever sent you the repo for it. Everything depends on it.

## The two tools you actually use
1. **A way to search the registry.** Either:
   - Command line: `grep -i "compass coffee" data/reference/dc_businesses.csv`
   - Or open `dc_businesses.csv` in Excel / Google Sheets / Numbers and use
     column filters. Whatever lets you find a real business and copy its exact
     `entity_id`, `registered_name`, and `address_line1`.
2. **A plain-text editor or spreadsheet** to write your output CSV. If you use a
   spreadsheet, export as CSV (UTF-8) when done — don't hand back an `.xlsx`.

## The registry columns you'll read
```
entity_id, registered_name, address_line1, city, state, zip, business_type
```
You anchor to the first three. Example real rows:
```
B13854,Compass Coffee,555 13TH ST,WASHINGTON,DC,20004,Public Health Food Establish
B07378,LINCOLN HOUSE RESTAURANT,504 506 10TH ST NW,WASHINGTON,DC,20004,Public Health Food Establish
```

## What you hand back
A CSV following `EVAL_CSV_SPEC.md` — columns:
```
complaint_id, entered_business_name, entered_address, expected_entity_id, expected_outcome, test_category
```
Plus a short notes file for anything you're unsure about (see
`REPORTING_FINDINGS.md`). Because you can't run the grader, treat your
`expected_outcome` as a **well-reasoned hypothesis**, not a verified fact — the
project side confirms it. `ADVERSARIAL_PLAYBOOK.md` shows how to reason it out.

## You're ready when
You can open `dc_businesses.csv`, search it, and copy a real `entity_id`. That's
the whole setup. Go to `START_HERE.md` for the reading order.
