# Notes — tenant_cases_v1.csv

Built for TASK-TENANT-1. 24 rows, `T001`-`T024`. **Not part of Tier A** —
`.githooks/pre-push` and `.github/workflows/eval.yml` enumerate the four
counted suites by explicit name (`eval_dirty_cases_1/2/3`,
`adversarial_cases_codex_3_address_alternates`), not by glob, so adding this
file changes nothing about what is scored at push/CI time.

Every address is a **real** property, verified present in the built
residential index (`ResidentialIndex` from `src.residential_sources.build_index()`,
concatenating `data/reference/dc_residential_relationships.csv.gz` and
`dc_rentregistry_relationships.csv.gz`) unless the row is deliberately testing
absence. Verified by calling `property_ids(address=...)` directly against the
built index for every row before it was added here — see the per-row notes
below for what that call returned.

**Privacy.** 95.4% of residential `property_owner` parties are natural
persons. No real landlord's name appears in this file, in `NOTES.md`, or in
`scripts/diagnose_tenant_cases.py`'s output — every row's `entered_business_name`
is either a corporate party's real registered name, a generic tenant phrase
("my landlord"), or a placeholder ("Metro Property Services") used only to
carry a `complaint_category` value for the routing tests. Where a case needed
to demonstrate an individual owner, the case is anchored on the *property*
(a real address with a real BBL `Sole Proprietorship`/`General Partnership`
licensee) and the script redacts the party as `[REDACTED individual]` rather
than naming them anywhere.

**Stale-id catch, corrected before this file was written:** `EVAL_CSV_SPEC.md`'s
"verified anchors" table (dated 2026-07-26) lists `B02564`/`B08215`/`B14719`
for Maketto/Pupatella/Starbucks Coffee Company. None of those ids exist in the
*current* `data/reference/dc_businesses.csv` — the registry's `entity_id`
values are regenerated on rebuild and are not stable across it. The three
storefront-control rows below (T019-T021) use the ids actually present today
(`Bbf450df33cfa`, `B5d69095a278e`, `B52e1bf275c90`, confirmed by `grep` against
the live file), not the spec's stale table. This is exactly the mistake
`EVAL_CSV_SPEC.md` itself warns against; flagged here rather than silently
fixed elsewhere, since the spec file is untouched.

## Per-row construction

| id | anchor / what it tests | measured `property_ids()` result |
|---|---|---|
| T001 | `715 55th St NE`, BBL-only, corporate (`entity_type` = LLC). Clean single-source corporate anchor. | 1 hit, `MAR:77271` |
| T002 | `5300 5th St NW`, BBL-only, corporate. Second clean corporate anchor for statistical body. | 1 hit, `MAR:246834` |
| T003 | `1510 Howard Rd SE`, BBL-only, `entity_type = Sole Proprietorship` (individual). Redacted in all output. | 1 hit, `MAR:62115` |
| T004 | `150 Joliet St SW`, RentRegistry-only, corporate `property_owner`. | 1 hit |
| T005 | `2317 Marion Barry Ave SE` (Woodmont Crossing), present in **both** sources, 4 corporate candidates across `property_manager`/`registered_agent`/`property_owner`/`housing_licensee` — tests useful name-ranking across roles, not just presence. | 1 hit |
| T006 | `2835 Gainesville St SE, Unit 304`, unit present. Same building as T007. | 1 hit, `MAR:289471` |
| T007 | `2835 Gainesville St SE`, unit absent — same building, same `property_address_key` as T006 (`property_address_key` deliberately drops unit). Both must return the same candidate set. | 1 hit, same `MAR:289471` |
| T008 | `2835 Gainesville St SE304` — unit glued directly onto the quadrant with no separator. `property_address_key` becomes `"2835 GAINESVILLE ST"` (quadrant lost entirely, corrupted by the parser, not merely a different key) → 0 hits. Contrast with T006/T007. |0 hits — **key corruption**, not a mismatch against a real different key |
| T009 | `2412 Elvans Rd SE` — RentRegistry stores this property under a compound house-number range (see T010). A single entered number does not match the stored key verbatim. | 0 hits |
| T010 | `2412 2420 Elvans Rd SE` — control for T009: the *exact* stored range, fed back verbatim. | 2 hits — confirms T009's failure is a key-format mismatch, not absence |
| T011 | `1479 Howard Rd SE` — a real address whose raw BBL/RentRegistry records are all non-`Active` license status (`TASK_PARSE1_premise_address_divergence.md`'s 2026-09-05 measurement: this address's raw rows carry status `Cancelled`/`Closed`/`Referred to Enforcement`, never `Active`, and confirms 0 of those rows reach either product slice). Both the residential index and the storefront registry apply an `Active`-only filter, independently of each other and for different reasons — this address never clears either one. | 0 hits (independently re-confirmed today) |
| T012 | `9999 Nowhere Ave SE` — fully fictitious, no raw record in either source at all. Contrast with T011: same `[]` result, different mechanism (never existed vs. filtered out by license status). | 0 hits |
| T013 | `Woodmont Crossing Apartments management company`, **no street address supplied** — the way a tenant might actually describe a building by name only. `lookup_complaint` has no locator to try (`property_ids()` never falls back to name-only search, by design). | 0 hits (no address given) |
| T014 | `919 Maryland Avenue NE LLC, my landlord` @ **`1620 C St NE`** — wrong-property control. The tenant's landlord is genuinely named after a *different* street (`919 MARYLAND AVENUE NE LLC`, its real property is `1620 C St SE`, all 4 parties there corporate/redaction-free). Entering the NE quadrant instead of SE finds a *different*, real property at `1620 C St NE` with one candidate (a BBL `General Partnership`, redacted). Found via a systematic scan of all house-number+street+type combinations present at more than one quadrant in the combined residential index — this cross-quadrant pair is real, not constructed. | 1 hit at the entered (wrong) address; the true property (SE) also independently confirmed present |
| T015 | `my landlord` @ `4555 MacArthur Blvd NW` — dense multi-unit property, 15 residential candidates across both sources and multiple roles, several individuals (redacted) plus several corporate parties, none obviously "the" landlord from name alone. Also the sole **Q1-unsafe** row — see the task doc for the full traced mechanism. | 15 hits |
| T016-T018 | Same real property (`2309 Marion Barry Ave SE`, part of Woodmont Crossing, 4 corporate candidates) with `entered_business_name = "Metro Property Services"` (a placeholder never in the residential index — the property lookup is real regardless of who the tenant names) and `complaint_category` set to `HOUSING` / `RENTAL` / `RENTAL HOUSING` respectively, to test `is_residential_complaint`'s exact-phrase routing boundary. Property lookup succeeds in all three; **routing** (`router` column) is `False` for T016/T017 and `True` only for T018 — `HOUSING` and `RENTAL` alone deliberately do not route, only `RENTAL HOUSING` does. | 1 hit, all three rows (same property either way) |
| T019 | `Maketto` @ `1351 H St NE` — storefront control. Must resolve HIGH to the current registry's Maketto row and return 0 residential candidates (it is a restaurant, not housing). | 0 hits (correct — not a residential property) |
| T020 | `Pupatella Pizza` @ `301 Massachusetts Ave NE` — storefront control. | 0 hits |
| T021 | `Starbuck's Coffee` (typo) @ `1501 Connecticut Ave NW` — storefront control, typo-tolerance check. | 0 hits |
| T022 | `427 7th St SE`, BBL-only, corporate. Third clean corporate anchor. | 1 hit, `MAR:24183` |
| T023 | `5049 Kimi Gray Ct SE`, both sources, corporate (`EASTGATE FAMILY GP, L.L.C.` / `EastGate Family Rental LP`), useful multi-role ranking. | 2 hits |
| T024 | `1430 Howard Rd SE`, BBL-only, `Sole Proprietorship` (individual, redacted). Second individual-owner anchor. | 1 hit, `MAR:63573` |

## How this was measured

Every `property_ids()`/`lookup_complaint()` result above was produced by
running the real built index against the real gitignored source files, not
inferred from row counts or column names — see the verify-diagnosis-gated
tracing in `docs/tasks/TASK_TENANT1_tenant_case_measurement.md`. The redaction
in `scripts/diagnose_tenant_cases.py`'s printed output was itself measured
against the corpus before being trusted: `is_individual_party`'s name-shape
fallback (used whenever `entity_type` is blank — all of RentRegistry, ~18% of
BBL) flags 96.1% of the 14,837 unique RentRegistry `property_owner` names as
individual/redact, against this brief's independently-cited 95.4% figure —
close enough to calibrate as conservative, not close enough to be circular.

## Incidental finding, not fixed here (out of scope per brief §11)

`names_residential_rental` (`src/clean_names.py`) splits on whitespace and
checks exact token membership. A trailing parenthesis stays glued to the
preceding word: `normalize_name("C.B. Thornton Realty (my landlord)")` →
`"CB THORNTON REALTY (MY LANDLORD)"`, whose last token is `LANDLORD)`, not
`LANDLORD` — `names_residential_rental` on that string measures `False`, where
the comma-phrased equivalent, `"C.B. Thornton Realty, my landlord"` →
`"CB THORNTON REALTY MY LANDLORD"`, measures `True`. Every
`entered_business_name` in this file uses comma phrasing specifically to avoid
tripping over this, confirmed by calling `names_residential_rental` directly
on each string before it was added here. Not filed as a `src/` change — it is
a real, measured, narrow gap, but fixing it was not asked for and widening
scope to fix it was explicitly out of bounds for this task.

### Update 2026-09-07 — this gap is closed; the heading above is left standing

The paragraph above is preserved rather than rewritten, per the Class II idiom
in `docs/DIAGNOSIS_FAILURE_CATALOGUE.md`: it records what TENANT-1 found and
correctly declined to build, and that record stays readable. What changed is
only its present tense. **The gap was fixed the same day, at the owner's
request and as its own scoped task — scoreboard row 62, commit
`Stop the residential guard losing a word to a bracket`.**

`src/clean_names.py` gained a `name_tokens()` that strips punctuation from
each token's **edges** before the vocabulary set is intersected, and drops
tokens that are punctuation and nothing else. Interior punctuation is
untouched, so `T-MOBILE` survives as one token. Its only two callers are
`names_residential_rental` and the sibling declared-phrase test in
`src/residential.py::is_residential_complaint`, which the same punctuation
defeated one slot over (`"(Rental housing)"` was not the string
`RENTAL HOUSING`). `normalize_name` itself is unchanged, and so are the
registry token index and the query side that joins against it — those must
tokenize identically or the join stops meeting.

**This file's own construction rule still holds and still matters.** Every
`entered_business_name` here remains comma-phrased, so the corpus as shipped
measures **0 rows changed** under the fix; the CSV is a frozen Tier-adjacent
label set and nothing about it needs regenerating. That is also why the fix is
latent everywhere it can be counted today: **0 of 4,509 name values** across
`data/synthetic/` and `data/eval/`, **0 of 18,048** registry `registered_name`s,
and **0 of 446** category values change either test. Tier A stays 201/201 with
**0 of 201 rows changing decision, diffed per-row rather than by total.**

**What the fix is worth was measured on this corpus by undoing its dodge.**
Re-phrasing each row's comma aside as the parenthetical it deliberately avoided
(`"X, my landlord"` → `"X (my landlord)"`) and running the real pipeline both
ways: the guard fires on **18 of 24** rows as written, on **4 of 24**
re-phrased under the old tokenizer, and on **18 of 24** re-phrased under the
new one — end to end, **13 rows change decision `REVIEW` → `NO_MATCH`**. The
14th predicate flip, `T022`, changes no decision because it already reaches
`NO_MATCH` by another route, and the three storefront controls (`T019`-`T021`)
stay `HIGH` under both tokenizers.

**T015 is not affected by any of this, and the brief's §2 account of it still
stands.** The guard remains gated on `entity_id is None and
confidence == "REVIEW"`, so it is still structurally unreachable once
`disambiguate_by_address` has assigned an entity. Tokenization was never that
row's problem.
