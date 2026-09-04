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
fix never fired"). ~~Pin the new arm with a **substitution, insertion, or
deletion** at L=5–7.~~ The probe above generated single-character substitutions,
so its 297/300 is unaffected by this; the committed test would not have been.

> [!IMPORTANT]
> **Correction, 2026-08-27 (later, same day) — the struck sentence above is
> wrong in the same way it was warning about, and would have admitted seven of
> the nine edits it authorized.** A single indel costs `fuzz.ratio` one edit,
> not two, so an insertion or deletion never falls under the threshold at any
> length in the band. Measured on real DC basenames (`BLAIR`, `MONROE`,
> `VERMONT`), all DL distance 1:
>
> | edit | L=5 | L=6 | L=7 |
> |---|---:|---:|---:|
> | substitution | **80.0** | **83.3** | 85.7 |
> | deletion | 88.9 | 90.9 | 92.3 |
> | insertion | 90.9 | 92.3 | 93.3 |
>
> Only the two bolded cells fall under `_STREET_NAME_MATCH_THRESHOLD = 85`.
> Every other combination already passes at baseline, so a test built on one
> goes green with the new arm deleted — row 29's failure mode a second time,
> through the door this paragraph left open while closing the transposition
> door.
>
> **The ablation test must be a substitution at L=5 or L=6, and nothing else.**
> The correction section below — which says L=7 already recovers at baseline —
> already implied this; the two paragraphs were written in the same pass and
> did not reconcile.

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

---

## The build (2026-08-27, later same day)

Variant C is **built**. Everything above this line is the diagnosis that
authorized it; this section is what shipped.

### What changed

| file | change |
|---|---|
| `src/clean_addresses.py` | new public `is_single_edit_short_street(a, b)` — Damerau-Levenshtein ≤ 1 when `5 <= min(len) <= 7`, plus the two band constants |
| `src/disambiguate.py` | one new `elif` arm at the existing repair site in `address_consistency_check`, between the OCR arm and the transposition arm |
| `tests/test_clean_addresses.py` | 7 additive predicate tests |
| `tests/test_disambiguate.py` | 6 additive `address_consistency_check` tests |

The predicate went to `clean_addresses.py` rather than the spec's private
`_within_length_scaled_distance` in `disambiguate.py`, because that is where
`ocr_repair_ordinal_street` and `is_single_transposition` already live and where
their tests already are. Band, distance, call site and guards are as specified.
The `fuzz.ratio` usaddress fallbacks were not touched.

### Measured

300 registry-derived cases, seed `20260824`, one random-position substitution
per 5–7-character street basename, typo required not to be a registry street,
real `process_complaints`, run once on the correct street and once on the typo:

| basename length | n | correct street | baseline, typo'd | shipped, typo'd | wrong entity |
|---|---:|---:|---:|---:|---:|
| L=5 | 47 | 46 | **0** | **46** | 0 |
| L=6 | 95 | 95 | **0** | **95** | 0 |
| L=7 | 158 | 153 | **158** | 158 | 0 |
| total | 300 | 294 | **158** | **299** | **0** |

**Gain 141 rows, every one L=5–6. L=7 is exactly inert (158 → 158), as row 35
predicted from the arithmetic.** The single unrecovered row is `SB Works` on
`BLAIR`, and it is one of row 35's three name ties — it holds identically on the
correct street, which the `correct street` column confirms at 46 of 47.

Full gate: **pytest 510 passed** (497 + 13 additive, no assertion inverted),
**Tier A 201/201** (45, 45, 21, 90), **0 of 486** rows moved across all eight
corpora on `entity_id`, `confidence`, `suggested_entity_id` or `resolution_notes`.

### The ablation pins actually fail

Verified by deleting the arm and re-running, which is the check row 29 exists to
force:

- `test_address_consistency_repairs_a_substituted_short_street` (L=6) — **RED**
- `test_address_consistency_repairs_a_substituted_short_street_at_five` — **RED**
- the two guard tests — **green, correctly**: they pin refusals, not gain.

Both pins are substitutions, per the correction above. Nothing in the suite
pins this arm with an insertion, a deletion, or a transposition, because none
of those fail at baseline in the band.

### Finding: `is_single_transposition` is now inert

Not part of the task, found while writing the call-site comment, and recorded
because the sequencing note tells the next reader the opposite.

A transposition preserves length and costs `fuzz.ratio` two characters out of
`2*L`, so it scores **87.5 at L=8** and rises from there — every swap the
transposition arm can still see above the band already clears the threshold on
the ratio path below it. Its only live range was L=5–6 (80.0 and 83.3), and the
new arm is a strict superset there. **Measured by deleting the branch: 0 of 486
corpus rows move, Tier A holds 201/201.**

`SEQUENCING_2026-08-26_after_4b.md` §4 said "keep `is_single_transposition` (it
still covers L≥8)". Keeping it is right; the stated reason is not, and that note
is now corrected. **The branch was kept** — it is the only thing that identifies
a swap *as* a swap, it costs nothing, and removing a guard because today's
corpora do not exercise it is a separate decision needing its own measurement
and its own scoreboard row. The call-site comment says all of this so nobody
cites it as load-bearing again.

The existing `test_address_consistency_repairs_a_transposed_street` no longer
isolates the transposition rule either — `MONORE`/`MONROE` is L=6 and distance
1, so the new arm reaches it first and that test stays green with
`is_single_transposition` deleted. It still states the repair site's contract
correctly, so it stands, with a note saying what its green does and does not
prove.

### Still open, still not chased

The L=7 rows that resolve correctly with a **typo'd** street but hold at
`REVIEW` with the **correct** one. Five instances in this 300-case sample (the
`correct street` column's 153 of 158). Present at baseline, unchanged by this
build, mechanism untraced and none asserted. Own probe, own row.

> **Status correction, 2026-08-27:** scoreboard row 37 traced this to duplicate
> registry identities at the same address, and row 38 shipped the guarded
> same-normalized-name tie-break. It is historical build context, not an open
> task.

### Governance

~~`EVAL.md` was **not** written by this session. Rule 1's run is satisfied above;
the scoreboard append needs `OAG_EVAL_EDIT_AUTHORISED=1` and the owner's
authorization recorded in the row itself, and the authorization cited by row 35
was for that session.~~

> [!NOTE]
> **Superseded the same day.** The owner granted the eval-edit authorization
> ("yes, write row 36 with both numbers flagged"), and **scoreboard row 36 is
> written** — commit `c766168`, a pure append of one line, `OAG_EVAL_EDIT_AUTHORISED=1`,
> authorization recorded in the row itself per Rule 5. Rule 1 is now satisfied
> in both halves for this build. Two things were settled while writing it that
> are worth carrying forward:
>
> - **The 300/294 vs row 35's 299/296 discrepancy is fully reconciled, not just
>   flagged.** The two probes draw near-disjoint samples from the same 3,606-row
>   eligible pool — only **2 entity_ids in common**. Re-running both construction
>   paths side by side reproduces 299 (47/94/158) and 300 (47/95/158) exactly.
>   The cause is `rng.sample` vs `rng.shuffle` plus differing eligibility filters,
>   not the seed and not the pipeline. Both land baseline typo'd at exactly 158,
>   so they are replication, not contradiction. Row 35 was not edited.
> - **`gain_probe.py` has a casing asymmetry** — its typo arm uppercases the whole
>   address, its correct arm does not. Measured inert here (2 of 300 rows affected,
>   both L=7, both correct in all four conditions; gain still exactly 141 without
>   them), but **fix it before reusing the script**, and prefer `probe_ceiling.py`'s
>   construction, which has no such asymmetry. The baseline surfaces that are *not* protected were
reconciled from 497 to **510 passed**: `.githooks/pre-push`, `ROADMAP.md`,
`AGENTS.md`, `docs/CODEMAP.md`, `AUTOPSY_2026-07-26.md`.
