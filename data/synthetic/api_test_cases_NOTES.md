# Annotation: `api_test_cases.csv` Status

- **Status:** **Unadopted Research Fixture** (Settled under Task EVAL-1, 2026-08-24).
- **Rule 2 Authority:** This file is **NOT** part of the frozen Tier A
  evaluation suite. Tier A comprises **201 rows across four CSVs**:
  `eval_dirty_cases_1` (45), `eval_dirty_cases_2` (45), `eval_dirty_cases_3`
  (21), and `adversarial_cases_codex_3_address_alternates` (90). The
  authoritative roster is the `SUITES` variable in `.githooks/pre-push`.
- **A fifth file exists on disk but is not a fifth suite.**
  `adversarial_cases_codex_4_address_alternates_50.csv` is retained but
  deliberately unscored in the Tier A headline — all 50 of its rows are exact
  content duplicates of `adversarial_cases_codex_3_address_alternates` rows,
  differing only in `complaint_id` (`EVAL.md` Block 5). Counting it would
  double-weight the same 50 scenarios. See its own
  `adversarial_cases_codex_4_address_alternates_50_NOTES.md` and `AGENTS.md`.
- **Purpose:** Preserved strictly as a historical regression fixture for
  external API and embedding explorations. Agents running standard
  evaluations must use `scripts/eval_against_labels.py` over the four
  official Tier A datasets above.
