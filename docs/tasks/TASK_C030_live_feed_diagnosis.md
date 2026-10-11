# C030 on the live registry feed: diagnosis

Open defect 3 of `docs/09_24_26CompleteAssessment.md` §2 says Tier A row `C030`
(suite `eval_dirty_cases_1`, "Speedy Tax and Accounting", category
`generic_vocabulary_name`, expected REVIEW) moves REVIEW to MEDIUM on the live
feed. This note records the cause. Each claim carries a tag: MEASURED means the
command below produced it in this worktree on 2026-10-10.

## Cause

**MEASURED.** The word `TAX` crosses `GENERIC_TOKEN_MIN_ROWS` (15) on any
registry rebuilt from raw, and the generic-word pin that holds it below the
floor stops applying. `data/reference/generic_tokens.json` is valid for one
`names_hash` only. A rebuilt registry hashes differently, `load_generic_pin`
returns None, and `is_generic_token` falls back to the count rule. `TAX` has
15 distinct names in the committed registry, which meets the floor, so the count
rule calls it generic. With `TAX` generic, "Speedy Tax and Accounting" keeps
only the distinctive token `SPEEDY`, and the pipeline promotes
`D6821ea4fed06` ("SPEEDY TAX & ACCOUNTING SERVICES, PLLC") to MEDIUM. With the
pin in force, `TAX` is brand, the name stays ambiguous, and the row lands at
REVIEW.

**The snapshot difference is not the cause.** The row fails identically on a
registry rebuilt from the baseline snapshot `20260924T164843Z`. Every Speedy,
Georgia Avenue and tax-related registry row is byte-identical across the
committed file and both rebuilds (query in "Row diff" below), so no single
registry row flips C030. The flip belongs to the registry as a whole, through
its hash.

**INHERITED, now consistent with the measurements.** The docstring of `DocFreq`
in `src/clean_names.py` says "C030 flipped on one unrelated 'TAX' licence
without it". The measurements below agree that the pin is what holds the row.
They also show the licence is not needed: the baseline-snapshot rebuild fails
with `TAX` still at 15.

## Setup

The worktree links `.venv`, `data/raw` and `data/cache` from the main checkout.
Scratch files live outside the repo. Both snapshots were decompressed and built
with `--output` so no tracked file changed:

```
PYTHONPATH=. .venv/bin/python scripts/build_reference_from_bbl.py --input raw_A.csv --replace-bbl --output ref_A.csv   # 20260924T164843Z (CURRENT)
PYTHONPATH=. .venv/bin/python scripts/build_reference_from_bbl.py --input raw_B.csv --replace-bbl --output ref_B.csv   # 20260924T165211Z (candidate)
```

Row counts: committed `dc_businesses.csv` 18,965; A 18,995; B 19,029.

## Measurements

Reproduction through the scoreboard command, with `--reference` only (no
`--append`, no `--update-baseline`):

```
eval_row.py                          Tier A 44/44 45/45 21/21 90/90 = 200/200, changed vs baseline (0)
eval_row.py --reference ref_A.csv    Tier A 43/44 45/45 21/21 90/90 = 199/200
                                       C030 none -> D6821ea4fed06 REVIEW -> MEDIUM now FAILS
eval_row.py --reference ref_B.csv    identical failure
```

**Row diff.** `TAX` document frequency and pin status for each registry
(`token_document_frequency`, floor 15, pin count for `TAX` is 15, pinned status
brand):

```
committed  names_hash f54d8ca4a130849e  PINNED   TAX 15
A          names_hash 7fd907c7d110b62a  NO PIN   TAX 15
B          names_hash 5a04ad1193863abc  NO PIN   TAX 16
```

The `SPEEDY TAX & ACCOUNTING SERVICES, PLLC`, `BESSTAX`, `PROMINENT TAX SERVICE`
and `Speedy Snack` rows have the same name and address in all three files.

**Ablation of the pin.** One script ran C030 alone, rebinding
`src.clean_names.load_generic_pin` (the only call site of the pin loader is
`token_document_frequency`, line 452, which every pipeline entry point uses).
Columns are registry, pin mode, whether `is_generic_token("TAX")` is true, and
the decision:

```
committed  real pin              TAX_generic=False  None REVIEW           pass=True
committed  pin off               TAX_generic=True   D6821ea4fed06 MEDIUM  pass=False
committed  committed pin forced  TAX_generic=False  None REVIEW           pass=True
committed  pin with only TAX flipped to generic
                                 TAX_generic=True   D6821ea4fed06 MEDIUM  pass=False
A          real pin (stale)      TAX_generic=True   D6821ea4fed06 MEDIUM  pass=False
A          committed pin forced  TAX_generic=False  None REVIEW           pass=True
B          real pin (stale)      TAX_generic=True   D6821ea4fed06 MEDIUM  pass=False
B          committed pin forced  TAX_generic=False  None REVIEW           pass=True
```

Reading the table: turning the pin off on the committed registry reproduces the
failure, so the pin protects the row. Forcing the committed pin onto A and B
restores REVIEW, so nothing else in either snapshot moves the row. Flipping only
`TAX` in the pin reproduces the failure, so `TAX` is the lever among the pin's
433 generic words. `ACCOUNTING` is generic in every variant and does not
distinguish them.

**Re-pin dry run on B.** `scripts/pin_generic_tokens.py --reference ref_B.csv`
(no `--write`) reports `TAX: 15 -> 16 rows, count rule says generic; held at
pinned status`. Re-pinning without `--accept TAX` therefore keeps C030 at REVIEW.

## What the measurements do not show

- **Why the committed file differs from a rebuild of snapshot A.** The committed
  `dc_businesses.csv` is not the current script's output for the baseline
  snapshot: the rebuild has 30 extra rows and 366 rows with a changed name or
  address. This is INFERRED to come from script changes since the file was
  built (including the case-sensitive dedup key of defect 2), and was not
  traced. It matters because any adoption of a rebuilt registry changes the
  hash and so drops the pin.
- **Other tokens.** The dry run lists `FORT` (14 to 15 rows) as a second held
  crossing. Whether some other Tier A row depends on a pin entry was not tested;
  the full Tier A run on A and B shows C030 as the only mover.
- **Tier B** was not run.

## Consequence for the fix (not applied)

The pin step in the adoption sequence is the repair: after a registry rebuild,
run `scripts/pin_generic_tokens.py --reference <new registry> --write` without
`--accept TAX`. The script holds `TAX` at brand status and rewrites the hash.
C030's label needs no change. This note changes no source, data, label or
scorer.
