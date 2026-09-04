# Residential handoff addendum

`EVAL.md` row 49 is still pending. Two compliant `apply_patch` attempts to add
it failed because the edit tool reported the existing file as missing even
though shell reads confirmed it exists. Do not bypass that guard with another
write mechanism. After resolving the workspace/tool path, append one pure row
that records:

- Tier A `45/45, 45/45, 21/21, 90/90 = 201/201`;
- `0/201` rows changed across the 37 existing pipeline columns;
- full pytest `555 passed`, 51 warnings before the final test-only addition;
- final `tests/test_residential.py` `14 passed` and no repeated full suite;
- BBL coverage and the Greystar source-coverage limitation in the main handoff.

Change no label, scorer, metric definition, or prior scoreboard row.

---

**Resolved 2026-09-01.** Row 49 was appended in commit `66a5d8d` — a pure
one-line append (`1 insertion, 0 deletions`), field count matching rows 47 and
48, committed under `OAG_EVAL_EDIT_AUTHORISED=1` as the hook's mechanical gate.
No protected-path guard was bypassed; the earlier failure was a tool/workspace
path fault, not the guard.

Two numbers in the list above did not survive re-measurement and the row records
the corrected form rather than the inherited one:

- **`0/201` across "37 existing pipeline columns"** — the count is **36**
  (30 pipeline columns plus each corpus's 6 label/input columns). The zero
  itself reproduces.
- **`555 passed`** — the full suite was re-run to completion this session:
  **561 passed, 51 warnings** (539 baseline + 19 in the two new test files + 3
  added to existing ones). The "no repeated full suite" caveat is therefore
  spent and was not carried into the row.

Tier A was re-run this session: 45/45, 45/45, 21/21, 90/90 = 201/201. Tier B was
not run, and row 49 tags its four Tier B cells INFERRED rather than asserting
them unchanged. Do not append a second row for this work.
