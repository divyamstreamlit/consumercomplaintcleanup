# TASK RR1 — RentRegistry adapter

Source: `data/reference/registrations_2026-09-01T18-00-00-473Z.csv`
(19,936 rows, 15,035,564 bytes, public portal export from
https://rentregistry.dc.gov/data-exports/ — NOT an office-sanctioned snapshot).
Gitignored.

## Measurements taken before design (MEASURED, this session)

| fact | value |
|---|---|
| rows | 19,936 |
| `BBL MAR ID` non-empty | 19,720 (98.9%), 14,065 distinct |
| `Owner of the Property` non-empty | 19,765 (99.1%) |
| `PMC Entity Name` non-empty | 10,771 (54.0%), 2,648 distinct |
| `Agent Entity Name` non-empty | 9,017 (45.2%), 2,220 distinct |
| owners that look like an entity (LLC/INC/TRUST/...) | 913 (4.6%) |
| owners that look like a natural person | 18,852 (95.4%) |
| expected relationships (MAR present) | ~39,142 |

`normalize_name` collapse (justifies name-only `party_id`):
PMC 2,648 -> 2,395 · Agent 2,220 -> 2,004 · Owner 14,837 -> 14,271.

## Decisions and the evidence behind them

1. **`evidence_tier = "strong"`, same as BBL.** MEASURED: `_EVIDENCE_ORDER` is
   read in exactly one place, `ResidentialIndex._prefer` (`src/residential.py`
   :368-373), which chooses between two rows sharing an identical
   `(property_id, party_id, party_role)` key. It never orders distinct
   candidates — `_candidates_for` sorts on
   `(-name_score, party_name, party_role, source_record_id)` and the tier does
   not appear. So the tier cannot make RentRegistry outrank BBL; it only breaks
   exact-duplicate ties. `"strong"` matches BBL and asserts nothing extra.

2. **`property_id = f"mar:{BBL MAR ID}"`**, falling back to
   `_stable_id("address", BBL Site Address)` for the 216 rows (1.1%) with no
   MAR. This is byte-identical to `build_residential_reference.py::_property_id`,
   so RentRegistry rows land on the *same* property keys as BBL rows. That key
   join — not fuzzy matching — is what makes the adapter worth building.

3. **`party_id = _stable_id("rr-party", <name>)`, name only, no address.**
   `PMC Street Address` is inconsistently populated and would fragment one firm
   into several parties. `_stable_id` runs `normalize_name` over its parts, so
   `BMG LAUREL LLC` and `BMG Laurel LLC` collapse. A distinct `rr-party:` prefix
   from BBL's `bbl-party:` is deliberate: the sources stay separate parties, and
   the index's `(property_id, party_id, party_role)` dedup is left to do only
   what it should.

4. **Each role is emitted from the name fields the filing populates, and the
   two `Populate Owner in ...` flags are ignored.** The two roles do not share
   one rule, and an earlier draft of this decision described only the manager
   half. All counts below were MEASURED on the 19,936-row export, 2026-09-04.

   `property_manager` is emitted only when `PMC Entity Name` is non-empty —
   10,771 rows. No fallback field is consulted.

   `registered_agent` is emitted when `Agent Entity Name` is non-empty and
   **falls back to `Agent Trade Name of Business` when it is not**
   (`build_rentregistry_reference.py:114-116`). Entity name carries 9,017 rows
   and the trade-name fallback carries 6,278 more; together they account for all
   15,295 emitted agent rows, leaving nothing unexplained. Where both fields are
   present and differ — 2,017 rows — the trade name becomes an alias on the
   agent row, not a second party. Dropping the fallback would cost 6,278 agent
   relationships, 41.0% of the role.

   Both flags are ignored because neither means "the owner was copied into this
   field". `Populate Owner in Property Manager` is set on 7,382 rows; of those,
   `PMC Entity Name` is blank on 5,503 and equals the owner on 26 by exact
   string or 61 after `normalize_name`. (An earlier draft of this decision said
   30, which reproduces under neither comparison.) Flagged rows are individual
   owners, and where PMC is populated it holds a genuinely different entity,
   often the owner's own LLC or trust.

   `Populate Owner in Agent` behaves differently and is worth stating apart
   rather than folding into the manager rule. It is set on 4,061 rows; the agent
   name is blank on 1,543 of them and matches the owner on 675 of the remaining
   2,518 — 26.8% normalized, against the PMC flag's 3.2%. A minority is still a
   minority, so the flag is ignored here too, but the correlation is real.
   **Open, not settled by this brief:** whether those 675 rows should emit a
   `registered_agent` party at all when the declared agent is the owner.

5. **Registration status is not used as a filter.** `Status` takes values
   3/2/1/blank/4 (13,638 / 3,424 / 2,793 / 75 / 6) and the public export ships
   no data dictionary, so any filter would be a guess. Staleness is handled the
   way the schema already handles it: `valid_to` carries
   `Registration Expiry Date`, and `ResidentialIndex._active_on` drops expired
   rows whenever the caller passes `as_of`.

6. **`control_group_id` stays blank**, per `RESIDENTIAL_SOURCE.md`. A shared
   agent, manager, or address never implies a corporate family.

## Privacy posture — flagged for the owner

95.4% of `property_owner` parties are **natural persons** (individual DC
landlords), roughly 14,271 distinct normalized names tied to addresses. They are
emitted, because excluding them would gut the small-landlord coverage the
residential lane exists to provide. The generated file is gitignored and stays
local; it must not be redistributed. This differs from BBL, where person names
appear only as a fallback *display* name and are never labelled as ownership
evidence — here the filer is affirmatively declaring ownership, so the
`property_owner` label is accurate.

## Verification obligations

Tier A stays 201/201 · full suite >= 580 passed · Rule 4 per-row diff 0/201
(this adapter is reviewer-lead-only and must not move a machine decision) ·
append scoreboard row 52.

---

## Session record — built 2026-09-01, measured and committed 2026-09-04

This section records what was measured and when. It does not record status:
per `AGENTS.md`, **`EVAL.md` is the single source of truth for that**, and this
work's status lives in **scoreboard row 52**. Read that row before trusting any
number below.

The work reached the tree on 2026-09-01 and sat uncommitted until 2026-09-04,
when every figure was re-measured rather than carried and the row was appended
under the owner's explicit authorisation. Four commits carry it:

| commit | contents |
|---|---|
| `cbd20ef` | the adapter, `src/residential_sources.py`, tests, wiring |
| `d43a753` | `api_smoke.csv`, the single-row smoke input |
| `daf65ae` | scoreboard row 52 |
| `258e20c` | decision 4 corrected (see below) |

### Measured (2026-09-04 unless noted)

| check | result |
|---|---|
| Tier A | **201/201** (45 / 45 / 21 / 90) |
| full pytest | **595 passed**, 58 warnings |
| Tier B | 0.47% wrong-merge · 0.98% missed-merge · 98.03% count-exact · max overcount 9 · location 90.97% of 1,594 |
| Rule 4 per-row diff | **empty** across `src/`, `data/synthetic/`, `data/eval/`, all three scorers |
| builder determinism | two builds to one path are byte-identical |
| `source_record_id` | unique across all 45,831 rows |
| generated file gitignored | `.gitignore:11` resolves |

Test baseline moved 572 -> 595 (+23: 13 adapter, the rest wiring/loader tests).

Tier A cannot move here, and that is structural rather than lucky:
`src/pipeline.py` has no commit since row 49, and `src/residential_sources.py`
— the only `src/` file this work adds — is imported by neither `src/pipeline.py`
nor `scripts/eval_against_labels.py`. Tier B's location figure reads against
row 49's carried 90.72%; the delta was not bisected.

**Determinism trap, recorded because it cost a false failure.** An earlier check
built twice to two different filenames and reported DIFFERS. gzip stores the
source filename in its header, so that comparison can never pass. Built twice to
one output path, the file is byte-identical. The md5 this section once quoted
(`788da8da6c46957ad4dbcc7e19621623`) is therefore path-dependent and has been
dropped; compare at a fixed path instead.

### Build result (MEASURED)

45,831 relationships over 14,220 properties — 19,765 `property_owner`,
15,295 `registered_agent`, 10,771 `property_manager`. Distinct parties 19,080.
Output 1.86 MB gzip.

**Headline: 11,785 of 14,220 RentRegistry properties (82.9%) also appear in the
BBL source**, joined on the shared `mar:` key. Combined property coverage rises
23,827 -> 26,262.

### Files

New: `scripts/build_rentregistry_reference.py`, `src/residential_sources.py`,
`tests/test_build_rentregistry_reference.py`, `tests/test_residential_sources.py`,
this doc.
Modified: `app.py`, `scripts/clean_batch.py`, `tests/test_app.py`,
`tests/test_clean_batch.py`, `.gitignore`, `data/reference/RESIDENTIAL_SOURCE.md`.

### Two defects found and fixed after the subagent reported clean

1. **`source_record_id` collided on 280 rows.** The spec above originally said to
   key on `Registration Number or ID`; `Registration Number` collides on 160 of
   19,936 rows because one registration can cover several properties. Two
   different parties shared one id and 54 ids spanned more than one property.
   Now keyed on `ID` (unique, 19,936 distinct). Regression test added.
2. **2,303 rows are redundant** on the index's `(property_id, party_id,
   party_role)` key. Not a bug — `_prefer` collapses them deterministically —
   but the builder's `duplicate_rows_dropped: 0` is misleading, since it only
   drops fully-identical rows. Left as is; noted so nobody reads that 0 as
   "no overlap".

### Open question for the owner (did not block the commit; still unanswered)

95.4% of `property_owner` parties are natural persons. They are emitted. If the
owner prefers entity-shaped owners only, that is a one-line filter in
`_role_records` plus a rebuild — no schema or wiring change.

### Correction applied 2026-09-04

Decision 4 above was rewritten in `258e20c`. It had claimed one emission rule
for both `property_manager` and `registered_agent`; the builder falls back to
`Agent Trade Name of Business` for the agent role, which is 6,278 rows, 41.0%
of that role. Reconciling 9,017 + 6,278 = 15,295 against the emitted agent
count also closed the ~20-row emitted-vs-raw gap that row 52 flagged as
unexplained — the gap was an artefact of superseded figures, not a defect.
Row 52 itself is unchanged, since editing a row above the last one is a
stop-and-ask.

### Still open

- the live `AppTest` picker check against the *combined* index has not been
  run; `tests/test_app.py` exercises the picker against a monkeypatched index,
  never against both real reference files at once
- whether `registered_agent` should be emitted when the declared agent is the
  owner (675 rows) — decision 4 records the measurement, not a ruling
- whether `property_owner` should be filtered to entity-shaped owners, per the
  open question above
