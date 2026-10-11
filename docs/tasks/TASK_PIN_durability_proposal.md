# Proposal: make loss of the generic-word pin loud or impossible

Design only; no source, data, label or scorer changes. Tags: MEASURED means a
command in this worktree on 2026-10-10 produced it; INHERITED means a document
or docstring says so and I did not re-run it; INFERRED means I reasoned from
the code I read.

## What exists today

- **MEASURED (code read).** `token_document_frequency` (`src/clean_names.py`
  line 422) hashes the distinct normalized names (`names_hash`, line 473) and
  calls `load_generic_pin(hash)` (line 487). On a mismatch it returns None and
  emits `GenericPinStaleWarning` naming the file and the re-pin command (row
  140). `is_generic_token` then falls back to the count rule.
- **MEASURED (code read).** `tests/test_generic_pin.py::test_installed_pin_matches_the_installed_registry`
  (commit eb955f3, row 145) compares `generic_tokens.json`'s hash with the hash
  of `data/reference/dc_businesses.csv` and fails with the re-pin command.
  `.githooks/pre-push` runs pytest, so a push of a mismatched pair is blocked.
- **MEASURED (run).** The hash covers every distinct name. Appending " ZZQ" to
  one registered name changes the hash (`f54d8ca4a130849e` to
  `9f0bfe3e9f0283e3`), turns `pinned` to None, emits one warning, and makes
  `is_generic_token("TAX")` true. The pin still knows 99.993% of the edited
  registry's 14,654 tokens, so the hash is far stricter than the pin's content
  needs.

So the C030 note's word "silently" is no longer true for the installed pair.
Three gaps remain, all INFERRED from the code above:

1. **Candidate registries.** The gate test reads only the installed
   `dc_businesses.csv`. A registry built with `--output`, or fed to
   `eval_row.py --reference`, is not checked. In the C030 diagnosis the stale
   pin produced only a Python warning and a failing Tier A row.
2. **The window between write and push.** `build_reference_from_bbl.py --write`
   (line 374) and `build_reference_from_dslbd.py --write` (line 167) overwrite
   `dc_businesses.csv` and never mention the pin. The red gate appears at the
   next pytest, not at adoption.
3. **Fixture noise.** Fixture registries warn by design (the row 145 commit says
   so), which trains readers to ignore the warning.

## Options

**A. Re-pin inside adoption (recommended core).** Both `--write` paths call a
new importable function after the registry file is written; the pin script's
dry run also runs on every non-write build and prints into the build summary.
Re-pinning without `--accept` is safe: `build_pin` holds every crossing at its
pinned status (MEASURED in the C030 note: re-pinning B without `--accept TAX`
keeps C030 at REVIEW). The step therefore needs no owner input; crossings are
printed, and `--accept` stays a deliberate second command.

**B. Key the pin by token, not by hash.** Apply the pin to any registry for the
tokens it knows. This makes loss impossible, but it removes the guard the
`load_generic_pin` docstring gives (a pin must not apply to fixtures; INHERITED:
10 of 15 statuses change on a 5-row fixture, not re-measured here). It also
makes drift quiet: counts creep past the floor, the pin holds them, and nothing
ever asks for review. A coverage threshold (apply when, say, 98% of tokens are
known) repairs the fixture case but adds a tuned constant to a governed system;
INFERRED to need an `eval/targets.json` entry and an owner decision. Not
recommended.

**C. Make the warning an error on the production path.** Raise in
`token_document_frequency` when the reference path is the installed registry.
The function receives a DataFrame, not a path, so the caller must opt in
(INFERRED). Better placed as a preflight in the entry points (below).

**D. Preflight in `eval_row.py`.** Print a one-line pin status for the
`--reference` registry and exit nonzero under `--check` when it is off. Cheap,
and it covers gap 1.

## Recommendation

A plus D, with the existing gate test kept. Reject B.

### Exact changes

`scripts/pin_generic_tokens.py`
- Extract `repin(reference_path, write, accept=()) -> tuple[dict, list]` from
  `main` (load frame, suppress `GenericPinStaleWarning`, `build_pin`, optional
  write, return pin and crossings). `main` becomes argument parsing plus a call.
- Write the JSON to a temp file and `os.replace` it, so an interrupted adoption
  cannot leave a half-written pin.

`scripts/build_reference_from_bbl.py` (`main`, after `merged.to_csv`, line 375)
and `scripts/build_reference_from_dslbd.py` (after line 167)
- With `--write`: call `repin(REFERENCE_PATH, write=True)` and print the
  crossings and "pin rewritten for names_hash X".
- Without `--write`: call `repin(out_path, write=False)` and print the crossings,
  so a dry run shows what a rebuild would hold before anyone adopts it.
- Order matters (INFERRED): the pin must be written after the registry, since
  its hash derives from the registry's names.

`scripts/eval_row.py` (`main`, around line 165, `--reference` handling)
- Load the pin status for `args.reference`; print `generic pin: on (hash)` or
  `generic pin: OFF for <hash>; count rule decides generic words`. Under
  `--check` an OFF status is a failure. Needs a small helper in
  `src/clean_names.py`, `pin_status(reference_df) -> (hash, bool)`, that does
  not warn; reuse it from the gate test.

`src/clean_names.py`
- Add `pin_status`. Leave `load_generic_pin` and the warning as they are.

### Tests to add (`tests/test_generic_pin.py`)

1. `repin` on a temp registry with a previous pin holds a crossing (TAX 14 to 15)
   and writes a pin whose hash matches the registry.
2. `build_reference_from_bbl.main` with `--write` against temp paths leaves a
   pin that `load_generic_pin` accepts (monkeypatch `REFERENCE_PATH` and
   `GENERIC_PIN_PATH`).
3. The same for the DSLBD builder.
4. A non-write build prints the crossing report and does not touch the pin file.
5. `eval_row --check --reference <registry with no pin>` exits nonzero and names
   the re-pin command; with a matching pin it exits zero.
6. Atomic write: a failure inside `repin` leaves the previous pin file intact.

Raise `pytest_floor` in `eval/targets.json` by the number added (AGENTS.md).
Changes under `scripts/` need a scoreboard row from `scripts/eval_row.py`.

## Trade-offs

- A couples three scripts to the pin script. The coupling is the point: the
  hash makes the two files one unit, so one step should write both.
- A writes `generic_tokens.json` as a side effect of a registry build. That is
  a reviewed-data file, but `build_pin` only ever holds statuses, so the write
  cannot change a decision. Any `--accept` still needs the separate command.
- D fails `--check` for candidate registries that a reviewer wants to look at
  unpinned. Scope it to `--check`, not plain runs.
- Neither A nor D covers a hand-edited `dc_businesses.csv`; the gate test still
  does.

## Not tested

I did not run the adoption scripts, Tier A or Tier B, and did not confirm that
no other code path writes `dc_businesses.csv` beyond a grep for `to_csv` and the
filename in `scripts/` and `src/registry_snapshot.py` (INFERRED complete).
