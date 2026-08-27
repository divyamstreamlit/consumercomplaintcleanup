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

**Where the code shape is written (added 2026-08-27).** This note describes
variant C in prose but does not carry its diff. The surviving specification is
`docs/tasks/SEQUENCING_2026-08-24_remaining_fixes.md` **§3.4 "Brief variant C"**
(lines 195–257), which holds the four-line diff against the existing repair
site, the argument for C over B′, and the instruction to keep
`is_single_transposition` for L≥8 rather than delete it. Its companion §3.5
lists corrections that brief needs before an agent acts on it. The broad
generated RESOLVE-7 implementation brief was discarded in this session, so §3.4
is the only surviving copy — read its dated 2026-08-27 acceptance correction,
not the original `456 passed` / `251/251` numbers printed above it.

**The ablation test must not use a transposition (added 2026-08-27).** The
boundary above asks for a test that fails when the new arm is ablated. Note
what would defeat that: `is_single_transposition` already covers adjacent swaps
at *every* length, and Damerau-Levenshtein ≤1 over a 5–7-character basename is
a strict superset of it inside that band. A test built on a transposed street
(`MONORE` for `MONROE`) therefore still passes with the new arm deleted — a
green that proves nothing, which is the exact failure mode scoreboard row 29
recorded ("Green Tier A was not evidence the fix was safe; it was evidence the
fix never fired"). Pin the new arm with a **substitution, insertion, or
deletion** at L=5–7. The probe above generated single-character substitutions,
so its 297/300 is unaffected by this; the committed test would not have been.

**Dependency, verified 2026-08-27.** No new dependency is required.
`rapidfuzz.distance.DamerauLevenshtein` ships in the already-pinned
`rapidfuzz>=3.6` and returns 1 for `MONORE`/`MONROE`.

---

## The three held cases, traced (2026-08-27, scoreboard row 35)

The section above declined to assert a mechanism for `ZAYLOR`, `ZLAIR` and
`ZDWIN`. It has now been measured, and the answer changes what the build
session should implement.

**They are name ties, and no street repair can reach them.** Each of the three
entered names matches **two** registry entities whose normalized names are
identical, both scoring **100.0** with a gap of **0.0**, so
`classify_match` (`src/clean_names.py:354`) takes its `TIE_SCORE_GAP` branch and
returns `(None, "REVIEW")` before any address logic runs:

| entered name | tied entities |
|---|---|
| `KP MARKETING` | `Bbe1681c0eff1` @ 1600 TAYLOR ST NE, `Bee6742ff2bac` @ 1600 TAYLOR ST |
| `SB Works` | `B148e42fd36cc` @ 7059 BLAIR RD NW, `B5a6e71cf5d45` @ 2316 RHODE ISLAND AVE NE |
| `MOE'S TOWING SERVICE` | `B16789141b054` @ 1859 EDWIN ST NE A, `Ba67e4ea5ee8c` @ 2307 BLADENSBURG RD NE |

The decisive control: **all three hold identically when handed the CORRECT
street.** `1600 TAYLOR ST NE`, `7059 BLAIR RD NW` and `1859 EDWIN ST NE A` each
land `REVIEW` with `entity_id` empty and a blank resolution note — byte-identical
to the typo'd rows. The street repair confirms a candidate the name path has
already chosen; it never chooses one. These three are **outside variant C's
reach by construction, not a shortfall in it.** Ship at 297/300 and do not
attempt to trace them further inside this task.

## Correction — the gain population is L=5-6, not L=5-7

The baseline row in the table above (`0` correct of 300) does not reproduce on a
5-7 population. Re-measured on an independently constructed sample of 299
registry-derived cases (seed `20260824`, one random-position substitution per
street basename, typo required not to be a registry street, real
`process_complaints`), split by basename length:

| basename length | n | correct street | baseline, typo'd | variant C, typo'd |
|---|---:|---:|---:|---:|
| L=5 | 47 | 47 | **0** | **47** |
| L=6 | 94 | 94 | **0** | **94** |
| L=7 | 158 | 155 | **158** | 158 |
| total | 299 | 296 | 158 | **299** |

**Wrong entity asserted: 0 in every column.**

`L=7 already passes at baseline`, and it is arithmetic rather than sampling:
one substitution in a 7-character name leaves `fuzz.ratio` at 12/14 = **85.7**,
over the `_STREET_NAME_MATCH_THRESHOLD = 85` at `src/disambiguate.py:588`. L=6
scores 83.3 and L=5 scores 80.0, so those are the only lengths the existing
ratio path cannot reach. `SEQUENCING_2026-08-24_remaining_fixes.md` §3 line 162
already said this — *"85.7 at L=7 and 87.5 at L=8, i.e. it already passes"* —
but §3.4's spec band is `5 <= min(len) <= 7`. **The brief contradicts its own
arithmetic.** Implement the band as **5-6**, or keep 7 and state in the
scoreboard row that the seventh length is measured inert; do not report a
recovery number that credits variant C with the 158 rows L=7 already had.

## Separate finding, not part of this task

Three L=7 rows — `BABA MARKET` (twice, `Ba251584ffb32` and `B3a558de3b92a`) and
`Legacy Management LLC` (`D2ac6f4b52131`) — **resolve `HIGH` to the correct
entity with a typo'd street but hold at `REVIEW` with the correct one.** This is
present at baseline, unchanged by variant C, and is why the "correct street"
column reads 296 rather than 299. The mechanism was **not traced**, so none is
asserted here. It is a latent oddity in the REVIEW-path address fallback and
wants its own read-only probe and its own scoreboard row. Do not bundle it into
the variant C build.
