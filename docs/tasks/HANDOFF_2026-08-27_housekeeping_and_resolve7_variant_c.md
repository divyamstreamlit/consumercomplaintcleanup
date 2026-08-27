# Mini handoff — housekeeping and RESOLVE-7 variant C audit

**Date:** 2026-08-27

**Branch:** `resolve-1-exact-name-identity`

**Starting HEAD:** `69e9331` (`add reproducible Tier B cluster producer`)

## Completed in this session

- Corrected `docs/tasks/SEQUENCING_2026-08-26_after_4b.md`: P1 is closed by
  scoreboard row 31, stress agreement is 149/150, and `S149` is the sole known
  disagreement with no safe pipeline lever.
- Reconciled the current unit-test baseline to **497 passed** in the modified
  `ROADMAP.md`, `docs/CODEMAP.md`, and historical-notice amendment in
  `AUTOPSY_2026-07-26.md`.
- Audited the uncommitted generated research bundle. Discarded the broad
  research synthesis/UI documents, seven generated research briefs, the stale
  governance/refactor briefs, the broad RESOLVE-7 and RESOLVE-8 implementation
  briefs, and three generated diagnostic scripts. They mixed obsolete
  251-row/456-test baselines, absolute `file://` links, unsupported mechanism
  claims, the refuted RESOLVE-7 τ=0 proposal, known-wrong RESOLVE-8 arithmetic,
  and event counts that were not joined to pipeline outcomes.
- Retained the evidence-backed documentation artifacts:
  `.claude/skills/verify-diagnosis/SKILL.md`,
  `docs/DIAGNOSIS_FAILURE_CATALOGUE.md`, and
  `data/synthetic/api_test_cases_NOTES.md`, along with the focused root-doc
  amendments already in the tree.

## RESOLVE-7 variant C diagnosis gate

The inherited claim was treated as **INHERITED**, not as current evidence. A
fresh read-only probe built 1,631 eligible registry-derived cases and sampled
300 with seed `20260824`. Each case changed one character in a 5–7-character
street basename, required the typo not to be a registry street, and exercised
the real `process_complaints` entry point.

| run | correct original entity | held with no entity | wrong entity |
|---|---:|---:|---:|
| current baseline | 0 | 300 | 0 |
| temporary variant C prototype | **297** | 3 | **0** |

The prototype was exactly the narrow arm described in the corrected sequencing
note: Damerau-Levenshtein distance ≤1 only when the shorter basename has length
5–7, inserted inside the existing `entered_street not in suffix_index` repair
gate. It did not replace the ratio path, did not add τ=0, did not add τ=2, and
kept `is_single_transposition` for longer streets.

The three held prototype cases were `KP MARKETING` on typo `ZAYLOR`, `SB Works`
on typo `ZLAIR`, and `MOE'S TOWING SERVICE` on typo `ZDWIN`. They remained
`REVIEW` with blank resolution notes. Their cause was not traced in this
session, so no mechanism is asserted here.

Prototype verification:

- Tier A: **45/45, 45/45, 21/21, 90/90 = 201/201**.
- Unit tests: **497 passed, 51 warnings**.
- Prototype outcome probe: **297/300 recovered, 0 wrong assertions**.
- The temporary production edit was reverted; `src/` and `tests/` are clean.

This independently supports variant C as the next implementation candidate.
It does not reuse the generated brief's stale **298/300** as if that were a
current result; the populations are not claimed to be identical.

## Boundary for the next build session

Implement only variant C, with additive tests that fail when its new arm is
ablated and that pin the registry-street guard. Run the full Rule 1 gate and
record a per-row diff. Do not touch `C122`, τ=0, τ=2, RESOLVE-8, continuous
Soft-TF-IDF, or evaluation labels. Because implementation changes `src/`, an
`EVAL.md` scoreboard append will require explicit owner authorization before
that protected file is written; no such append was made in this session.
