# TASK 11 — adopt the 2026-09-16 registry refresh

**Date:** 2026-09-16
**Status:** adopted. Tier A is **200/201**, a deliberate and explained baseline
move; one row fails for a cause named in §6 and it is not a code defect.
Adoption first landed at 198/201; `C306` and `C314` were re-pointed later the
same day and are recorded in §6a and EVAL row 94.
**Predecessor:** `docs/tasks/TASK_11_registry_refresh_2026-09-16.md` implemented
the five schema repairs and stopped at the adoption gate with the candidate
scoring 189/201. This record covers the adoption itself.

---

## 0. What was adopted

| | before | after |
|---|---:|---:|
| `data/reference/dc_businesses.csv` | 18,048 rows | **19,053** |
| `data/reference/approved_entity_group_mapping.csv` | 54 rows, 27 canonical | **50 rows, 27 canonical** |
| pytest | 816 passed | **816 passed** |
| Tier A | 201/201 | **200/201** (198/201 at adoption; see §6a) |

The registry is reproducible, not transcribed. Rebuilding it with

```
PYTHONPATH=. .venv/bin/python scripts/build_reference_from_bbl.py \
  --input data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv --replace-bbl
```

produced a file **byte-identical** (sha256 prefix `2b6250e0ced28159`) to the
candidate the predecessor task built independently. Rollback is
`git checkout -- data/reference/dc_businesses.csv`.

## 1. Why 189/201 was not the real number

The predecessor stopped at 189/201 with twelve failures. Six of those twelve had
a single cause, and it was not a stale label.

`Bd2eda04e9525` (CVS #2104, 5013 Connecticut Ave NW) and `Bfcc0473e7b66`
(CVS#1338, 661 Pennsylvania Ave SE) are **canonical ids in the approved-group
mapping**, which is what breaks the duplicate-row address tie at those two
addresses. `load_approved_mapping` fails CLOSED: one unresolvable canonical id
disables the whole mapping. Fifteen of the mapping's ids had been invalidated by
the refresh, so address-tie resolution stopped running entirely and every
dependent row fell to REVIEW.

**MEASURED:** both expected entities are present in the September registry with
byte-identical `registered_name` and `address_line1`. The labels were correct
throughout. Migrating the mapping recovered all six rows without touching a
single label.

## 2. The mechanism behind the churn, which is not turnover

1,574 B ids disappear between the two registries. Classifying every one of them
against the September file:

| cause | ids |
|---|---:|
| unit token dropped (`STE 700` → `700`) | 853 |
| same name, same street number, other reformatting | 205 |
| address range collapsed (`1504 1506` → `1504`) | 35 |
| **same business, reformatted address** | **1,093 (69%)** |
| same name at a different street (relocation, or the Good Hope Rd SE → Marion Barry Ave SE rename) | 138 |
| name absent from September (closure or lapse) | 343 |

Only 22% of the "vanished" businesses actually left. `entity_id` hashes
`address_line1` verbatim (`src/entity_ids.py`), so a publisher reformatting its
own address strings renames two thirds of the churn. This is the single most
important fact about the refresh and it will recur on every future one.

**Not fixed here, deliberately.** Normalizing addresses in the id key would
recover ~894 ids (90.2% → 95.8% survival) but re-keys the July registry too,
paying the same label churn in a different currency. It belongs in a ROADMAP
proposal with its own gate, not in an adoption.

## 3. Mapping migration

`scripts/migrate_approved_mapping.py`, new in this commit, re-points the mapping
at a rebuilt registry in two passes with different evidence standards.

- **9 automatic.** Exact `registered_name` plus `address_line1` agreeing after
  normalizing the two publisher formatting changes, accepted only when the
  normalized key resolves to exactly one September row.
- **6 adjudicated**, transcribed from the owner's written decision:

| July id | September id | evidence |
|---|---|---|
| `B13ea9083af71` MCND Transport LLC. | `B02caf518e57b` | street renamed Good Hope Rd SE → Marion Barry Ave SE |
| `B8ce7997bb841` RAFAEL GROCERY DELI | `Bc908ccca9b09` | same address; builder kept the `GROCERY/DELI` spelling |
| `B60670c59971e` National Capitol Strategy Group | `D4a3fae40d507` | BBL row deduped against the DSLBD row; **moves a canonical id from the B slice to the D slice** |
| `Bb119bed65122` Hilton Washington DC/National Mall | `Bf713623b295b` | same address, name spacing only |
| `B7599b8d3d8a1` GOLD COAST CAFE & MART | `B31ccfa80f196` | **still at 5501 Colorado Ave NW; did not move** |
| `Bfefcf4313064` BANNEKER COMMUNITIES LLC | `Bc939ec36407e` | same address, `STE 107` → `107`, `LLC` dropped |

Gold Coast is why pass 2 exists. A separate, unrelated *Gold Coast Cafe & Mart*
trades at 4622 14th St NW, and name-only matching maps this id there. An
automated migration would have silently re-pointed a live business at a
different company's storefront.

**4 rows collapsed.** September's builder deduplicates name variants July kept
apart, so four groups now hold two rows sharing one `source_entity_id` —
rejected by `load_approved_mapping` exactly as a missing id is. The script
deduplicates them and refuses to do so when the collapsing rows disagree about
their canonical id, which would be a real conflict rather than an artifact. All
four agreed. 54 rows → 50; 27 canonical ids, all present.

## 4. Configuration re-derivation — no threshold moved

All twenty `[df-claims]` figures in `src/config.py` were re-derived against the
19,053-row registry. **Twelve moved; the seven that decide anything did not.**

```
CVS 4 · STARBUCKS 5 · SAFEWAY 3 · TARGET 6 · SUBWAY 7 · WALGREENS 2 · MCDONALD 3
```

unchanged, against `GENERIC_TOKEN_MIN_ROWS = 15` and a generic vocabulary still
starting at 178+. `SHAW` holds at 11 and `PETWORTH` moves 3 → 4, both far under
the floor, so the neighborhood list keeps its justification. The floor stays at
15 **on measurement, not inertia**.

Twenty-eight *other* tokens did cross the floor (`CAMPUS` 13→22, `MIDDLE` 13→19,
`ISLAND`, `DAVIS`, `CORNER`, `PLAZA`…), all became-generic. None is quoted in
`config.py` or decides a documented case, but that count is the honest measure of
how much a 5.6% registry growth moves an *absolute* frequency floor. A larger
refresh should re-derive the floor rather than expect it to hold again.

## 5. Rows that changed decision (Rule 4)

**19 of 201**, measured across `entity_id`, `suggested_entity_id`,
`suggested_name`, `suggested_address`, `confidence` and `resolution_notes`.
Reported in both directions separately (Rule 3).

**Improved (3).** `C638` gains a suggestion it previously lacked
(`suggested_entity_id` blank → `B41fe2cff0b01`, with `street_name_mismatch`
recorded). `C003` and `C037` pick up a **corrected zip** — DC fixed
`Bfcc0473e7b66`'s 20020 to 20003, the value
`docs/tasks/ADJUDICATION_zip_column_CVS1338.md` had already concluded was right.

**Degraded (6).** `C631`, `C637`, `C662` HIGH → MEDIUM (§6 Group A). `C028`,
`C306`, `C314` REVIEW → confident (§6 Group B).

**Identity-only (10).** `C632`–`C636`, `C639`, `C661`, `C663`–`C665` carry the
three authorized id substitutions and the shortened registry address; every one
still passes.

## 6. The three remaining failures

Neither group is a code defect, and neither was fixed by relabeling to green.

### Group A — capability genuinely lost (resolved by downgrade, owner-approved)

`C631`, `C637`, `C662` each cite the **far endpoint** of an address range the
registry no longer carries: July held `1504 1506`, `512 520`, `504 506`;
September holds `1504`, `512`, `504`. The numbers 1506, 520 and 506 appear
nowhere in the registry. Right entity, right id, honest downgrade to MEDIUM.

The behaviour is crisp and correct: rows citing the **surviving** endpoint
(`C636`, `C661`) still earn HIGH; only rows citing the **lost** endpoint drop.

`test_category` was renamed on these three — `address_range_endpoint` →
`address_range_endpoint_unregistered`, and `ocr_digit_letter_substitution` →
`ocr_digit_letter_substitution_unregistered_endpoint` — so that a passing MEDIUM
cannot later be read as proof that range-endpoint tolerance still works. It does
not. Restoring it needs an address-alias column carrying prior-snapshot forms;
July's ranges remain on disk in `data/raw/snapshot_2026-07-22/`.

### Group B — guardrails disarmed by real-world change (left failing)

| row | expected | now | why |
|---|---|---|---|
| `C028` | REVIEW | MEDIUM | competitor lost its licence |
| `C314` | REVIEW | HIGH | competitor lost its licence |
| `C306` | REVIEW | HIGH | competitor relocated |

**Root-caused by ablation, not inferred.** Deleting exactly two rows —
`B2d7acd52f88f` *Emergency Medical Supplies and Training* and `B4bc33ba517ab`
*TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE* — from the **July** registry
reproduces all three outcomes exactly. In September the first went `Active` →
`Expired - Enforcement` (so `LICENSESTATUS = Active` correctly drops it) and the
second relocated from `1390 V ST NW` to `1832 11TH ST NW`.

These three labels assert the system should *decline* to be confident. The
ambiguity that justified declining is gone, so the system is now confidently
right and the tests prove nothing. **Relabeling them to HIGH would keep the suite
green while converting three guardrails into tautologies**, which is the opposite
of their purpose. They are left failing as a visible marker.

**`C028` is reclassified, and this is a finding rather than bookkeeping.** Its
entered address is the bare street name `Marion Barry Ave SE` with **no house
number**, and it now reaches MEDIUM in a 53-tenant building. The ablation shows
its REVIEW came entirely from the competitor's presence — nothing caps confidence
when an address carries no house number. The label's category,
`multi_tenant_building_wrong_match`, reads like its author intended that
principle, but the test only ever exercised it through the neighbour. **Suspected
missing guard, not test rot.** A `src/` change with its own gate.

## 6a. AMENDMENT 2026-09-16 — `C306` and `C314` re-pointed, Tier A 200/201

Group B above was written while all three rows were failing. Two of them have
since been re-pointed at ambiguity that still exists in the September registry,
under a written owner decision recorded in EVAL row 94. **Section 6 is kept as
written** because it is the diagnosis that justified the change; what follows
supersedes only its outcome.

| row | was | is now | category |
|---|---|---|---|
| `C306` | `Busboys and Poets` @ `1390 V St NW` | `Schmidt's Electrical Enterprise` @ `2811 Pennsylvania Ave SE` | `colocated_same_brand_tie` (unchanged) |
| `C314` | `Anacostia Medical Supplies` @ `1231 Marion Barry Ave SE` | `Ms Lee Alteration` @ `1424 Wisconsin Ave NW` | `near_name_at_shared_address` (unchanged) |

Both keep `expected_outcome = REVIEW` and an empty `expected_entity_id`, so the
assertion each row makes is the one it always made: **decline to choose between
two confusable businesses at one address.** Only the world the assertion points
at was replaced.

**Selection was by ablation, not by inspection.** A fixture that merely returns
`REVIEW` proves nothing — row 93 is the record of what that costs. Each
candidate had to return `REVIEW` on the full registry *and* flip to a confident
outcome when its competitor was deleted, which is what makes the competitor,
rather than a generic token or a weak name score, the demonstrated cause.

| fixture | full registry | competitor deleted | result |
|---|---|---|---|
| `C306` | `REVIEW` | drop `B92d4744b2535` *Schmidt's Electrical Enterprise P.C* | `HIGH` → `B32423144e8ed` *Schmidts Electrical Enterprise PC* |
| `C314` | `REVIEW` | drop `Bf4c7693bb2d4` *GEORGETOWN ALTERATIONS MS. LEE LLC* | `HIGH` → `Ba711a3babafa` *MS. LEE ALTERATIONS LLC.* |

Scanning all 19,053 rows for shared-address name collisions produced 234
same-brand pairs and 80 confusable-different-business pairs. Twenty-four
candidates were probed, seven returned `REVIEW`, and **two survived ablation**.
Five were rejected because their `REVIEW` had another cause — `Levy at DC
United` stayed `REVIEW` even after all sixteen sibling rows were deleted — and
the rest were rejected because the tool already resolves them, leaving no tie to
pin. Both new pairs share street line, city and zip, and all four ids are absent
from `approved_entity_group_mapping.csv`, so neither tie can be quietly resolved
by an approved group.

**`C028` was deliberately left alone.** Re-pointing it would paper over §6's
finding: it carries no house number and still reaches `MEDIUM` in a 53-tenant
building. That is a `src/` change behind its own gate, not a fixture swap. Tier
A therefore stands at **200/201**, and the pre-push gate still requires
`OAG_EVAL_BASELINE_MOVED=1`.

**These fixtures are as perishable as the ones they replace.** DC can expire or
relocate either competitor on any future refresh. That is intended: the failure
surfaces as a broken precondition rather than a silent pass, which is the whole
reason Tier A uses real registry ids.

## 7. Test fixtures repaired, and one vindication

Five pytest failures surfaced on adoption. None was a code defect; all five were
fixtures pinned to registry conditions.

- `test_config_claims.py` and `test_clean_names.py` each carry an `18_048`
  row-count tripwire. Both were raised to `19_053` **only after** re-deriving
  what they guard: all twenty config figures, and the non-business-name sweep,
  which still finds **zero** false positives across 19,053 rows.
- `test_suggestions.py::MAGIC_MAKER_ENTITY_ID` — *Magic Maker Solutions, Inc* at
  `3601 WISCONSIN AVE NW STE 802` → `802`. Unit-token drop; re-pointed to
  `B1e0fe880f3b4`, same company, same suite.
- `test_build_approved_entity_group_mapping.py` lost two fixture pairs. Its own
  docstring anticipates this — fixtures use real ids "so a registry change that
  invalidates the fixture shows up as a failed precondition rather than a
  silently vacuous pass" — so re-pointing is the intended repair, not a
  workaround.
  - `MCND_IDS`: DC renamed the street on only **one** of the two MCND licence
    records, so the pair no longer shares a street line. Re-pointed to two
    George Washington University records at `1918 F ST NW`, 20052.
  - `CVS_ZIP_MISMATCH_IDS`: **DC corrected the cell this repo had already
    diagnosed as wrong.** The pair existed because `Bfcc0473e7b66` was filed
    20020 against its twin's 20003, and `ADJUDICATION_zip_column_CVS1338.md`
    concluded 20020 was the error (203 of 204 rows on those blocks are 20003).
    September files both at 20003. The fixture stopped being a zip mismatch
    because the adjudication was vindicated upstream. Re-pointed to two Howard
    University Public Charter Middle School records at `2565 GEORGIA AVE NW`,
    filed 20009 and 20001.

`816 passed` before and after — no test added, none lost, floor unchanged at 816.

## 8. Still open

- **Tier B: 141 missing ids**, unchanged and out of scope. Labels untouched, its
  scoring not run. Carried from the predecessor record.
- **C028's suspected missing house-number guard** (§6).
- **Address normalization in the id key** (§2) — recovers ~894 ids per refresh,
  costs one renumber.
- **Address aliases** to restore range-endpoint tolerance (§6 Group A).
- **Licence-status scope.** 57,763 expired-family Business Licence rows are
  excluded today, against 70,429 Active, including 43,446 `Expired -
  Enforcement`. A business whose licence lapsed under enforcement is plausibly
  *more* likely to draw a consumer complaint. A cascade — resolve against Active
  first, retry only unresolved rows against the lapsed tier — has an established
  shape in `enhance_with_embeddings`, but it fires on exactly the 77 of 201
  Tier A rows that expect REVIEW/NO_MATCH, so it needs its own confidence band
  rather than feeding the existing ones. It would **not** have restored C028 or
  C314: those resolve at the first tier, so the fallback never runs.
