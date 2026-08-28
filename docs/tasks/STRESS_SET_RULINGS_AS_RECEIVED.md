# Tier C annotation decisions — consolidated v2

> **Input, not output.** This file is the ruling set exactly as it was received
> from the label owner on 2026-08-24 — that is what `AS_RECEIVED` means. The
> rulings table below is preserved as received; only this header and the
> authority line under it have been added or corrected. What was actually
> adopted, and what changed afterwards, lives in
> `docs/tasks/STRESS_SET_DECISIONS.md`. Where the two differ,
> `STRESS_SET_DECISIONS.md` wins.
>
> **"Tier C" is a misnomer here.** `EVAL.md` uses Tier C for the *Effort*
> metrics; this is "the stress set"
> (`data/synthetic/eval_stress_cases_v1_150.csv`). The wording is left as
> received rather than corrected in place.

The consolidated ruling log as received for the stress-set worksheet. Class-level rulings apply to all matching rows unless a case-specific exception appears below. (This file claimed to be authoritative when it was written; `STRESS_SET_DECISIONS.md` superseded it the same round.)

## Governing principle

Minimize false complaint attribution. Do not attach a complaint to an uninvolved business merely because it is co-located or shares generic vocabulary with the entered name.

`REVIEW` requires both:
1. A strong, distinctive name connection to a candidate; and
2. An address-based link supporting that same candidate.

Address-only co-location, generic-word overlap, weak fuzzy similarity, a broad neighbourhood cue, or an ambiguous/tied candidate set is insufficient and should be `NO_MATCH`.

An exact, strong business-name match may resolve to `HIGH` at a shared/dense building. The dense-building safeguard applies when the name evidence is weak, generic, or tied.

## Rulings

| Finding class / case | Decision | Annotation to apply |
|---|---|---|
| Q1 — abbreviation-only address formatting variance (12 rows) | KEEP_LABEL | Expected confidence remains `MEDIUM`. Expanding or condensing address abbreviations is an address change that should receive a safety review. |
| Q1 — suite supplied but not stored in the directory (5 rows) | ADOPT_PIPELINE | Expected confidence is formally `HIGH` when the business name is exact and strong. Directory suite coverage is irregular; an absent/unverified suite is neutral unless it becomes materially relevant. |
| Q1 — S1009, recorded suite conflict | KEEP_LABEL | Expected confidence is `MEDIUM`: entered Suite 400 conflicts with registry Suite 300 and warrants review. |
| Q2 — absent/unresolved with no corroboration (14 rows) | KEEP_LABEL | Expected confidence is `NO_MATCH` unless the record has both a strong distinctive name connection and a supporting address link. Current candidates are generic, weak, or ambiguous. |
| Q3 — unresolved with a co-located but different business (3 rows) | KEEP_LABEL | Expected confidence is `NO_MATCH`. A different business at the entered address is not evidence that it is the intended subject. |
| Q4 — S1086, `HI` + Columbia Heights/Adams Morgan | ADOPT_PIPELINE | Expected confidence is `NO_MATCH`. This is a bare, ambiguous term with a neighbourhood cue only; no safe entity linkage exists. |
| Q4 — S1088, `ETHIOPIAN` + Columbia Heights/Adams Morgan | ADOPT_PIPELINE | Expected confidence is `NO_MATCH`. The term identifies a category rather than a business, several plausible candidates cannot be distinguished, and there is no street address. |
| D4 — S132, Woodner Apartments Tenant Mgmt | ADOPT_PIPELINE | Expected confidence is `MEDIUM`. The business name and street align but the house number conflicts; same-street house-number conflicts should receive review. |
| D3 — identical entered and registry address despite intended perturbation (14 rows) | ADOPT_PIPELINE | Update expected confidence to `HIGH`. The name resolves strongly and the address is identical. |
| P1 — dense-building address rescue (6 rows) | KEEP_LABEL | Expected confidence remains `REVIEW` for weak, generic, or tied tenant-level name matches. A shared building address cannot raise those cases to `HIGH`. Exact, strong business-name matches may resolve to `HIGH` even in dense buildings. |
| D1 — generator-corrupted addresses such as `StreetREET` / `AvenueNUE` (10 rows) | REGENERATE | Drop and regenerate with realistic, controlled address variations. These rows do not test intentional user-input variation. |
| D2 — registry address recorded only as `0 SE` (2 rows) | KEEP_LABEL | Expected confidence remains formally `HIGH`. These are intentional failing/no-match pipeline tests: the expected label is `HIGH`, while the current pipeline should refuse the match because the registry address is unusable. |

## Implementation note

The log records annotation expectations and policy. Pipeline changes should be scoped to the named failure modes rather than broadly lowering confidence for all shared-address or suite-omission cases.
