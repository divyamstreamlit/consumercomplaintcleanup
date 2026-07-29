# Reporting Findings — Handing Your Work Back

*When to read: when you've drafted rows and are ready to send them back.*

You can't run the grader here, so your handback has two parts: the **CSV** (your
test rows) and a short **notes file** (what you're unsure about, and any traps
you think you found). The notes are what turn a pile of rows into something the
project side can act on fast.

## Part 1 — The CSV
- One file, named `adversarial_cases_<yourname>.csv` (or similar — just not a
  name that collides with the existing `eval_dirty_cases_*.csv`).
- Columns exactly as in `EVAL_CSV_SPEC.md`:
  ```
  complaint_id, entered_business_name, entered_address, expected_entity_id, expected_outcome, test_category
  ```
- Every `expected_entity_id` is a **real** id from `dc_businesses.csv`, or blank
  for REVIEW / NO_MATCH rows.
- Save as **CSV, UTF-8**. If you built it in a spreadsheet, export — don't send
  `.xlsx`. UTF-8 matters because your homoglyph/accent rows depend on the exact
  characters surviving.

## Part 2 — The notes file
A plain-text or Markdown file, `adversarial_notes_<yourname>.md`. It has two
sections.

### A. Rows I'm unsure about
Because you reasoned outcomes instead of running them, list every row whose
`expected_outcome` is a guess you'd want double-checked. This is not a
confession — it's the most useful thing you produce. Format:
```
- C207 ("Georgetown Coffee", "1401 Wisconsin Ave NW"): I labeled REVIEW because
  the only overlap with Georgetown Cupcake is the neighborhood word, but I'm not
  sure whether the address is close enough to force a match. Please verify.
```

### B. Suspected bugs (the valuable part)
Any row where you believe the matcher will do something a human reviewer would
be **surprised or misled** by — especially a confident wrong match (see
`ADVERSARIAL_PLAYBOOK.md`, the ranked list). For each, give:
```
- Input name + address:
- The registry business I think it will wrongly bind to (id + name):
- What a correct reviewer outcome would be, and why:
- Which attack family it came from (Playbook §1–7):
```
You don't need to be right that it's a bug — you need to point clearly enough
that someone can run it in ten seconds and confirm.

## The one distinction that decides everything
When your row's outcome turns out to differ from what the pipeline produces, it's
always one of two things — and you should say which you *suspect*:

> **"Is my label wrong, or is the code wrong?"**

- **My label is probably wrong** → the pipeline likely does something reasonable
  and I mislabeled it (usually the blank-id-for-REVIEW rule, or a franchise tie I
  expected to resolve). Put it in section A.
- **The code is probably wrong** → the input is fair and I expect the pipeline to
  genuinely mishandle it. Put it in section B. *This is the win condition.*

## Checklist before you send
- [ ] Every `expected_entity_id` is either blank or copied verbatim from
      `dc_businesses.csv` — none invented.
- [ ] Every REVIEW / NO_MATCH row has a blank `expected_entity_id`.
- [ ] The set leans into attack families 1, 2, and 4 (not just clean typos).
- [ ] `complaint_id`s are unique within your file.
- [ ] Saved as UTF-8 CSV; accents/emoji look right when reopened.
- [ ] Notes file lists your unsure rows (A) and suspected bugs (B).

## What happens next (so you know the loop closes)
The project side runs your CSV through
`scripts/eval_against_labels.py`, which reports pass/fail per `test_category`.
Rows where your label and the pipeline disagree get triaged with the same
question above. Your section-B suspicions get checked first — those are the ones
that improve the matcher.
