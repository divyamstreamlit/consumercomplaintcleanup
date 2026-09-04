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

## PAUSE POINT — 2026-09-01, uncommitted, all green

Working tree holds the finished adapter. Nothing is committed; no scoreboard row
appended yet. Resume by appending **row 52** and committing.

### Verified this session (MEASURED)

| check | result |
|---|---|
| Tier A | **201/201** (45 / 45 / 21 / 90) |
| full pytest | **595 passed**, 58 warnings, 115.61s |
| Rule 4 per-row diff | **empty** across `src/`, `data/synthetic/`, `data/eval/`, all three scorers |
| builder determinism | two runs -> md5 `788da8da6c46957ad4dbcc7e19621623` |
| `source_record_id` | unique across all 45,831 rows |
| generated file gitignored | `.gitignore:11` resolves |

Test baseline moved 572 -> 595 (+23: 13 adapter, the rest wiring/loader tests).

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

### Open question for the owner (does NOT block the commit)

95.4% of `property_owner` parties are natural persons. They are emitted. If the
owner prefers entity-shaped owners only, that is a one-line filter in
`_records_for_row` plus a rebuild — no schema or wiring change.

### Not done

- scoreboard row 52 (Rule 1) — **required before this counts as finished**
- commit
- Tier B not run; row 52 must tag its Tier B cells INFERRED
- the live `AppTest` picker check against the *combined* index was not run
