# TASK 11 — September BBL refresh: pre-adoption stop

**Date:** 2026-09-16  
**Status:** All five schema repairs implemented; production candidate fails Tier A at 189/201 after authorized ID substitutions. Adoption stopped under the owner’s explicit condition; shipped registry and labels remain unchanged.
**Authorisation:** the owner's TASK 11 brief permits registry replacement and local residential regeneration, freezes labels, and requires a stop when the real missing Tier A IDs are known.

## 0. Decision

This section records the row-88 stop. The final follow-up below supersedes it:
the owner adjudicated the three IDs, but the candidate then failed Tier A.

Keep the shipped July registry until the owner adjudicates the three IDs below.
A scratch candidate exposes eight affected Tier A rows. All three businesses
still have active September licences. Their premise ranges have changed to
single numbers; the evidence does not establish that they closed or relocated.
At the row 88 diagnostic checkpoint, no production builder or data changed.
The row 89 follow-up below implements housing selection only.

This is a diagnostic build, not a completed implementation. The candidate is
`/tmp/task11-evidence/dc_businesses_september_candidate.csv`; the reproducible
measurement script and complete ID censuses are in the adjacent
`TASK_11_registry_refresh_2026-09-16_evidence/` directory. Run that script from
the repository root with `PYTHONPATH=. .venv/bin/python`; create
`/tmp/task11-evidence` first. Its housing membership was provisional at row 88. The row 89 follow-up below
validates that membership and resolves the blank-activity policy.

## 1. Owner adjudication: exact Tier A rows

| Old ID | Registered name | Shipped address | September active premise | Candidate ID | Frozen cases |
|---|---|---|---|---|---|
| Bd401980ff7d6 | DUPONT CIRCLE PHARMACY | 1504 1506 21ST ST NW | 1504 21ST ST NW | B6e2cf4b4db9d | C631, C634 |
| B0c7569c3635f | SHAW'S TAVERN | 512 520 FLORIDA AVE NW | 512 FLORIDA AVE NW | B41fe2cff0b01 | C636, C637, C639 |
| Bd39cb9667ce8 | LINCOLN HOUSE RESTAURANT | 504 506 10TH ST NW | 504 10TH ST NW | B0998eaa13fd7 | C661, C662, C665 |

The raw record numbers are respectively `400317001393`, `931315000152`, and
`39503848`. Lincoln also has an expired-enforcement cigarette licence
`39604520`; its restaurant licence remains active. The complete exact-name
source matches, statuses, and raw addresses are in `tier_a_source_evidence.csv`.
The candidate IDs are evidence for review, not an authorised relabel.

The first three Tier A sets lose zero cited IDs. The fourth loses three distinct
IDs across eight cases. These are referential-integrity findings; candidate
pipeline decisions have not been measured. The explicit stop takes precedence
over adoption and its later validation.

## 2. Five schema breaks and the additional refresh issue

1. **Address parsing:** both current parsers return `None` for the September
   country suffix. A scratch wrapper removes only a final comma-separated
   `USA` token. Both existing parsers already parse ZIP+4 correctly; no ZIP
   rule was rewritten. `parser-controls.txt` records the old-code failure and
   the old-code passing ZIP+4 control. All existing builder/parser tests pass,
   including the six N/A-unit strings. No new tests were added at this stop.
2. **Housing split:** July has 268,400 raw / 70,788 active / 68,205 active
   Business License rows. September has 278,616 / 75,963 / 70,429. July has
   134 total activity values and 95 in the active-business slice; September
   has 113 total values, including blank. The scratch rule below uses activity,
   with no cross-export join. Production vocabulary validation remains pending.
3. **business_type:** repository search finds no consumer in `src/`. Outside
   builders, consumers are the entity-group review queue and CVS diagnostic.
   The candidate uses BUSINESSACTIVITY because it is present in both snapshots
   and describes the licensed activity. This is a proposed replacement, not a
   production change.
4. **Residential fields:** September removes LICENSESUBTYPE, PRIMARYACTIVITY,
   BUSINESSOWNERADDRESS and BILLINGENTITY and adds CATEGORYSERVICETYPE and
   PRIMARYACTIVITYFLAG. BILLINGADDRESS and the BUSINESSOWNER name components
   remain. Neither added field replaces a billing-entity name or owner mailing
   address. Production repair must explicitly report loss of the billing-name
   fallback/alias and owner-address fallback, while retaining BILLINGADDRESS.
   No residential output was generated or redistributed.
5. **Spoken guard:** it still reads July and derives the July subtype figure.
   After adoption it must read September and share the production activity
   rule. The four spoken documents and source provenance still describe the
   shipped snapshot; switching them now would falsely imply adoption.

The existing storefront builder is additive: it retains old B rows and skips
existing duplicate keys. A true refresh therefore needs an explicit replacement
mode. The scratch candidate retains all 1,968 D rows and replaces the B slice;
it does not use an additive build that would conceal vanished IDs. Production
mode design and regression tests remain pending.

The live registry is tracked and byte-identical to `git show HEAD:data/reference/dc_businesses.csv`.
Its SHA-256 is `acccffef5778dffb68cd93c6303662df667a236015aa88624dac79b66e5f35da`.
The HEAD blob was materialised to scratch and compared byte-for-byte, verifying
the rollback source without overwriting the live file. No actual checkout
restoration was needed because adoption did not occur.

## 3. Housing calibration and ablation

The scratch housing set is Apartment, Bed and Breakfast, Boarding House,
Cooperative Association, Hotel, Inn And Motel / Inn and Motel, One Family
Rental, Rooming House, Short Term Rental, Two Family Rental, Vacation Rental,
and Short Term Vacation Rental Exemption. The last activity is present only
outside September's active Business License slice. Other nonblank activities
are provisionally non-housing; a reviewed explicit vocabulary and rejection of
unseen values are still required before production use.

Against July's subtype oracle, 88 of 95 activities are pure and seven are mixed.
The directional errors are **36 housing rows admitted as storefronts**
(36/36,999 housing licences = 0.0973%; 36/68,205 total = 0.0528%) and
**1 non-housing row excluded as housing** (1/31,206 non-housing licences =
0.0032%; 1/68,205 total = 0.0015%). Do not replace these with a blended score.
The activity rule selects 36,964 July licences versus the subtype's 36,999.

The July old-rule rebuild has **18,044 rows**; the July new-rule rebuild has
**18,067 rows**. The new rule adds 23 distinct IDs and removes none after
address filtering and deduplication. Those 23 IDs are enumerated in
`summary.json`. This is within the 37 raw directional disagreements. The
old-rule rebuild is four rows below the shipped 18,048; it is not a reproduction
of every historical manual registry correction. That discrepancy must be
reconciled before production replacement, not concealed by retaining stale rows.

September's activity rule selects **37,007 / 70,429 = 52.5%**, beside July's
subtype **36,999 / 68,205 = 54.2%**. September's category cross-check is
34,131 Housing and Lodging Services + 2,878 Short Term/Vacation Rental =
37,009; it is a magnitude check, not the selection rule.

Eight active-business records have blank activity, category, and primary flag:
`500521002287`, `500521000535`, `500525001824`, `500520001389`, `500525001399`,
`500523000599`, `500523001141`, `65003841`. They are explicitly unclassified and
quarantined from the scratch candidate. Their production disposition is OPEN;
no names or addresses were used to guess housing status. The full vocabulary
mapping and resolution requested by the brief are not yet complete.

### July calibration table

| Activity | Housing | Non-housing |
|---|---:|---:|
| Apartment | 5622 | 0 |
| Asbestos Business | 0 | 78 |
| Athletic Exhibition | 0 | 1 |
| Auction Sale | 0 | 9 |
| Auto Rental | 0 | 16 |
| Auto Wash | 0 | 15 |
| Automobile Repossessor - Bus | 0 | 1 |
| Automobile Repossessor - Business | 0 | 3 |
| Bakery | 0 | 59 |
| Barber Shop | 0 | 88 |
| Beauty Booth | 0 | 5 |
| Beauty Shop | 0 | 217 |
| Beauty Shop Braiding | 0 | 7 |
| Beauty Shop Electrology | 0 | 2 |
| Beauty Shop Esthetics | 0 | 34 |
| Beauty Shop Nails | 0 | 90 |
| Bed and Breakfast | 92 | 0 |
| Billiard Parlor | 0 | 4 |
| Boarding House | 17 | 0 |
| Bowling Alley | 0 | 1 |
| Candy Manufacturing | 0 | 1 |
| Caterers | 0 | 288 |
| Charitable Exempt | 0 | 559 |
| Charitable Solicitation | 0 | 4006 |
| Cigarette Retail | 0 | 755 |
| Cigarette Wholesale | 0 | 37 |
| Consumer Goods (Auto Repair) | 0 | 69 |
| Consumer Goods (Electronic Repair) | 0 | 3 |
| Cooperative Association | 149 | 0 |
| Delicatessen | 0 | 987 |
| Detective Agency | 0 | 2 |
| Driving School | 0 | 4 |
| Dry Cleaners | 0 | 22 |
| Employer Paid Personnel Serv | 0 | 2 |
| Employer Paid Personnel Service | 0 | 136 |
| Employment Agency | 0 | 45 |
| Employment Counseling | 0 | 2 |
| Fireworks Sales | 0 | 3 |
| Fireworks Wholesale | 0 | 1 |
| Food Products | 7 | 561 |
| Food Vending Machine | 2 | 59 |
| Funeral Establishment | 0 | 27 |
| Gasoline Dealer | 0 | 90 |
| Gen Contr-Construction Mngr | 0 | 181 |
| Gen Contr/Construction Mngr | 0 | 4219 |
| General Business Licenses | 1 | 13524 |
| Grocery Store | 0 | 210 |
| Health Spa | 0 | 21 |
| Health Spa Sales | 0 | 21 |
| Home Improvement Contractor | 0 | 838 |
| Hotel | 133 | 1 |
| Ice Cream Manufacture | 0 | 2 |
| Inn And Motel | 9 | 0 |
| Inn and Motel | 40 | 0 |
| Marine Food Product Wholesale | 0 | 2 |
| Marine Food Retail | 0 | 3 |
| Massage Establishment | 0 | 26 |
| Mattress Sale | 0 | 5 |
| Mechanical Amusement Machine | 0 | 13 |
| Mobile Delicatessen | 0 | 1 |
| Motion Picture Theatre | 0 | 5 |
| Motor Vehicle Dealer | 0 | 59 |
| Moving And Storage | 0 | 6 |
| Moving and Storage | 0 | 14 |
| New and Used Tire Dealer | 0 | 11 |
| One Family Rental | 23695 | 0 |
| Parking Facility | 0 | 255 |
| Patent Medicine | 2 | 538 |
| Pawnbrokers | 0 | 4 |
| Pet Shop | 0 | 3 |
| Power Laundry | 0 | 9 |
| Public Hall | 0 | 17 |
| Public School Cafeteria | 0 | 174 |
| Restaurant | 19 | 2040 |
| Rooming House | 47 | 0 |
| Secondhand Dealers (A) | 0 | 16 |
| Secondhand Dealers (B) | 0 | 1 |
| Security Agency (Firm) | 0 | 6 |
| Security Alarm Dealer | 0 | 63 |
| Short Term Rental | 3495 | 0 |
| Skating Rink | 0 | 2 |
| Solid Waste Collection | 0 | 33 |
| Solid Waste Vehicle | 0 | 195 |
| Swimming Pool | 5 | 142 |
| Swimming Pool DC | 0 | 31 |
| Theater (Live) | 0 | 11 |
| Tour Guide | 0 | 5 |
| Tow Truck | 0 | 64 |
| Tow Truck Business | 0 | 58 |
| Tow Truck Storage Lot | 0 | 59 |
| Two Family Rental | 2353 | 0 |
| Used Car Buyer Seller | 0 | 5 |
| Used Car Lot | 0 | 4 |
| Vacation Rental | 1311 | 0 |
| Valet Parking | 0 | 20 |

## 4. Candidate census and known-open Tier B

| Population | Shipped | September candidate |
|---|---:|---:|
| All rows | 18,048 | 19,063 |
| B | 16,080 | 17,095 |
| D | 1,968 | 1,968 |
| C | 0 | 0 |

**16,463 IDs survive, 1,585 vanish, and 2,600 are new.** Among B IDs alone,
14,495 survive (90.1%). These measured figures supersede the brief's projected
churn. Complete lists are `vanished_ids.csv` and `new_ids.csv`.

Two surviving IDs change address TEXT only in capitalization:
`B136ac2f44218` (2311 Ainger PL SE -> 2311 AINGER PL SE) and
`B60e4b2f01ccc` (2701 24TH ST NE -> 2701 24th St NE). Their full before/after
rows are in `surviving_address_changes.csv`. A materially changed address
normally changes the content-derived ID; the three Tier A cases above are
examples. Same-name replacement leads were also saved locally in
`/tmp/task11-evidence/same_name_replacement_leads.csv`; name equality alone does
not prove that two locations are the same.

**Tier B: KNOWN OPEN, OUT OF SCOPE.** The measured candidate loses **142 distinct
IDs across 142 rows**, not the brief's projected 128. The exact IDs and row IDs
are attached in `missing_label_ids.csv`, together with the Tier A findings.
No Tier B labels were repaired and no Tier B score was remeasured. Snapshot
churn has multiple causes, including address changes; it cannot all be called
business closures or a schema-parser regression without row evidence.

## 5. Gates and repository effect

Starting checkout: `8c4f710`, clean main. Starting gate output:

```text
803 passed, 62 warnings in 115.06s (0:01:55)
eval_dirty_cases_1: Overall: 45/45 passed (100%)
eval_dirty_cases_2: Overall: 45/45 passed (100%)
eval_dirty_cases_3: Overall: 21/21 passed (100%)
adversarial_cases_codex_3_address_alternates: Overall: 90/90 passed (100%)
```

Full command output is attached in `pytest-before.txt` and `tier-a-before.txt`.
The test-floor remains 803. Existing builder/parser controls: **17 passed in
0.13s**, including the six N/A-unit strings; see `parser-tests.txt`. After the
scoreboard append, the documentation guards pass: **7 passed in 0.57s**; see
`docs-tests.txt`. `git diff --check` is clean. The EVAL append is mechanically
verified as `1 0`, with 10 fields matching its predecessor. There are no new tests whose old-code failure needs a
separate ablation; the country-suffix failure is directly recorded by the probe.

**After-adoption gates: NOT RUN; adoption stopped.** No claim is made that the
candidate passes Tier A or pytest. No shipped decision changed: the live
registry and all executable code remain byte-identical. EVAL row 88 records
this diagnostic build. Its dependent scoreboard-count prose is updated from
87 to 88; the spoken registry figures remain tied to July.

## 6. Resume after written adjudication

Obtain the owner's decision for each of the three old IDs before any frozen
label change. Then finish both builders, the explicit vocabulary policy,
blank-activity disposition, replacement-mode tests, and July discrepancy
reconciliation. Prove new tests fail on old code and preserve old-code controls.
Rebuild and compare a final candidate, regenerate local residential outputs,
then adopt only under the ruling. Re-derive config claims and all four spoken
figures from that adopted snapshot, update both source documents, and run the
full post-adoption gates and per-row decision diff. Tier B remains known open.
No push is authorised before adjudication.

## Housing-split follow-up — owner authorised 2026-09-16

The owner requested “go ahead and move to the next stage. housing split.”
This authorises the bounded housing implementation; it does not adjudicate the
three frozen Tier A identities. The live registry remains the July snapshot.

Both builders now call `scripts/bbl_activity.py`. The module contains explicit,
reviewed housing and non-housing vocabularies covering both full exports,
including obsolete spellings, individual-licence activities and September's
renamed values. The complete value-by-value decisions are in
`july_vocabulary.csv` and `september_vocabulary.csv`. No nonblank value is
unclassified. Unknown future nonblank values raise an error listing each value.
Classification runs on active Business Licences; unrelated inactive rows do not
block production. The full-export audit separately checks every published value.

Blank activity has an explicit disposition: quarantine from both lanes and emit
a warning with the affected row count. September has eight such active records,
already listed above. Neither names nor addresses supply an inferred category.
The audit also warns once for the single blank entry in its distinct-value list;
that warning is not an additional source row.

July calibration against subtype remains **36 housing licences admitted to the
storefront slice** (36/36,999 = 0.0973%; 36/68,205 = 0.0528%) and **1 non-housing
licence excluded as housing** (1/31,206 = 0.0032%; 1/68,205 = 0.0015%). The
complete recalculated table is `housing_calibration.csv`. Production selection
returns 36,964 housing and 31,241 storefront licences in July.

September selection returns **37,007 housing / 70,429 active Business Licences
= 52.5%**, versus July subtype **36,999 / 68,205 = 54.2%**. The other September
rows are 33,414 storefront and eight quarantined. The category cross-check's
37,009 differs by exactly one Restaurant and one Swimming Pool classified under
Housing and Lodging Services. Both remain non-housing by the calibrated activity
rule. CATEGORYSERVICETYPE does not decide membership.

The production-rule July ablation rebuilds from the shipped D rows: old subtype
selection yields **18,044**, activity selection yields **18,067**. Exactly 23 IDs
are added and none removed (`housing_ablation.json`). That is within the measured
37 raw-row classification disagreements. The four-row gap between an old-rule
rebuild and the shipped 18,048 remains unresolved; this stage does not claim to
reproduce the shipped registry. The additive builder is still additive; the
audit uses a temporary D-only base rather than silently changing merge policy.

`business_type` now carries BUSINESSACTIVITY because selecting September rows
cannot still require the removed subtype column at output. This is a descriptive
licensed activity, with no matcher consumer. Existing builder test fixtures now
supply activity consistent with their old subtype scenario; their assertions
are unchanged. The historical subtype constant remains only for ablation.

Validation evidence: starting pytest **803 passed, 62 warnings, 122.14s**;
starting and ending Tier A **45/45, 45/45, 21/21, 90/90**. All 201 rows match
before/after across entity ID, suggested ID/name/address, confidence and notes;
`housing_tier_a_diff.json` contains the empty changed-row list. New tests were
measured against old code: **6 failed, 2 passed**. The two deliberate controls
exercise existing ZIP+4 support. After implementation, all **25 focused tests
passed**, including the six N/A-unit cases in the existing parser tests.
Full post-change pytest: **811 passed, 62 warnings, 114.20s**
(`housing_pytest_after.txt`). The raised floor is 811. Documentation guards
after the scoreboard update: **7 passed in 0.63s**. EVAL append check: **1 added,
0 removed**, with matching 12-part pipe splits for rows 88 and 89.

The parser country-suffix fix, residential lost-field reporting, replacement
merge mode, local output regeneration, source-document adoption and spoken-figure
update remain unfinished. No `data/` files changed. The July spoken-figure guard
still describes the live July registry. Tier B's 142 missing candidate IDs remain
known open from row 88, outside this stage. No push was performed.


## Item 3 follow-up — business_type (2026-09-16)

The owner chose **BUSINESSACTIVITY with the current first-record value** in this
session. The housing commit `d39fe9d` already implemented that assignment;
this stage confirms its semantics and documents the choice beside the code.
No executable behavior changes in this stage.

BUSINESSACTIVITY describes a licensed activity and exists in both exports.
CATEGORYSERVICETYPE is September-only and groups distinct activities into broad
service categories. A fresh read of the raw exports found **83 distinct activities
among 31,241 July storefront licence rows** and **81 among 33,414 September
storefront licence rows**, with no blank activities in either selected slice.
September's Food Services category alone contains 18 distinct selected activities.
These are licence counts before address parsing and deduplication, not registry
row counts. The eight blank September activities still produce the shared
classifier's warning and remain quarantined.

The field preserves the published activity value. It is neither a canonical
industry taxonomy nor a claim about the business's primary activity. A business
may hold several licences; the existing name/address deduplication keeps the
first source record and its activity. No aggregation, sorting, or
PRIMARYACTIVITYFLAG preference is introduced. Source reordering can therefore
change this descriptive value without changing business identity. July and
September vocabulary differences, such as General Business Licenses versus
General Business, are preserved rather than silently harmonized.

A fresh repository search confirms **no business_type consumer in src/**.
`build_entity_group_review_queue.py` carries it into the displayed
`business_types` column; it does not use it to form groups or choose a canonical
entity. `diagnose_cvs_regression.py` selects and prints it for diagnosis.
The DSLBD builder independently supplies Certified Business Enterprise (DSLBD);
that source-specific description stays intact. `src/entity_ids.py` derives IDs
from name and address, without business_type. Existing B rows retain their
shipped values under the current additive builder, so this decision does not
claim to migrate the live registry. Replacement/adoption remains a later stage.

The existing `test_activity_splits_lanes_without_subtype[storefront]` asserts
Restaurant and General Business outputs. No new tests are added for an unchanged
assignment; the housing-stage old-code failure evidence remains in
`housing_old_code_tests.txt`. No data, labels, scorer, thresholds or src files
changed. Item 4, parser repair, adoption and item 5 remain pending. The three
Tier A adjudications and the 142 missing Tier B IDs remain open; neither census
was repeated here.

Validation: full pytest **811 passed, 62 warnings, 117.74s**. Tier A before and
after: **45/45, 45/45, 21/21, 90/90**. The per-row comparison found **0 of 201
changed** across entity ID, suggested ID/name/address, confidence and notes.
The adjacent `business_type_*` evidence files retain the gate output and diff.
The test floor remains 811. EVAL row 90 records this bounded stage.

## Item 4 follow-up — residential contact-field loss (2026-09-16)

The owner requested item 4. Header inspection finds no equivalent replacement
for `BILLINGENTITY` or `BUSINESSOWNERADDRESS`. The two added columns describe
activity categories and primary-activity flags, not contact identities or
addresses. No cross-snapshot join or registered-agent substitution is justified.

The builder now warns about absent contact columns before parsing and returns
`unavailable_contact_fields` in its printed build summary. Billing-name selection
and aliases are explicitly unavailable without `BILLINGENTITY`; the owner-address
fallback is explicitly unavailable without `BUSINESSOWNERADDRESS`. The existing
legal/contact/trade names and billing address retain their precedence. July inputs
still use the legacy fields. The output schema remains compatible; an absent
mailing address is counted in `relationships_without_mailing_address` among emitted
relationships. The warning and missing-column list distinguish a missing source
column from a blank value in a supplied column.

Fresh aggregate measurements, before parsing, use the current housing rule:

| Measurement | July | September |
|---|---:|---:|
| Raw rows | 268,400 | 278,616 |
| Active housing licence rows | 36,964 | 37,007 |
| Nonblank BILLINGENTITY | 23,508 | Column absent |
| Selected billing-name fallback | 2,641 | Source unavailable |
| Nonblank BUSINESSOWNERADDRESS | 0 | Column absent |
| Selected owner-address fallback | 0 | Source unavailable |
| Nonblank BILLINGADDRESS | 32,158 | 34,183 |
| Nonblank ENTITYNAME | 24,460 | 25,948 |

These are source exposure counts, not linked estimates of lost September parties.
Loss of a selected billing name can change a party ID or remove a relationship;
loss of an alias can reduce name coverage. Mailing addresses also participate in
source-scoped IDs. Existing role and property-first semantics remain unchanged.

The unmodified production parser emits only 374 September relationships and
rejects 36,633 premise addresses. Its emitted rows have zero missing mailing
addresses; that count cannot describe the rejected population. Before parsing,
2,824 September housing rows lack a billing address and 12 have no remaining
legal/contact/trade name. These deficiencies remain distinct from missing columns.
Parser item 1 remains pending. This stage builds in memory only and does not
regenerate, adopt, commit, or redistribute relationship files. Committed evidence
contains headers, aggregate counts and synthetic test output only.

Evidence is in `TASK_11_registry_refresh_2026-09-16_evidence/contact_fields_*`
and `measure_contact_fields.py`. The new missing-column regression fails on old
code because no warning is emitted; the legacy fallback control passes on purpose
(**1 failed, 1 passed**). Focused builder tests pass **17/17**. Starting full pytest
passes **811 tests, 62 warnings, 113.03s**. Both Tier A runs earn **45/45, 45/45,
21/21, 90/90**; the six decision fields are identical for all 201 rows.

Registry adoption still awaits the three owner adjudications. Tier B's **142
missing IDs remain KNOWN OPEN**, inherited from row 88 and not remeasured here.
No frozen labels, scorer, storefront registry, or src code changed. No push.

An intermediate full run caught two scoreboard-count documentation failures
(**2 failed, 811 passed, 65 warnings, 110.65s**): prose was updated to row 91
before its append existed. Appending row 91 resolved both; all seven documentation
guards pass. The final full run below validates the completed state.

Final full pytest: **813 passed, 65 warnings, 110.62s**. The three additional
warnings expose missing contact columns in existing minimal housing fixtures.
The floor and its documentation now read 813. EVAL row 91 is an append only
(1 added, 0 removed; 12 split fields, matching row 90).

## Final schema repairs and adoption gate — owner-authorized attempt (2026-09-16)

The owner requested item 5 and completion of Task 11. Item 5 now derives the
September housing count from the shared production activity rule. Its raw-data
guard checks an explicitly labelled count/denominator/share row in all four
presentation documents; the no-raw-data guard compares those same four rows.
Neither guard embeds the expected count. Historical July figures remain dated
and separate from September, which has not been adopted.

| Source and rule | Housing | Active Business Licences | Share |
|---|---:|---:|---:|
| July subtype rule | 36,999 | 68,205 | 54.2% |
| September activity rule | 37,007 | 70,429 | 52.5% |

Eight September blank activities remain in the denominator and are quarantined
separately. The old guard fails on September's absent LICENSESUBTYPE; its July
control succeeds. The refreshed document guards pass 7/7 before the final gates.

Item 1 is also repaired: both parsers strip only a final comma-separated USA
country token and retain their existing ZIP+4, unit, and malformed-ZIP behavior.
The new tests compare each parser with its own unsuffixed result: storefront
normalizes commas while residential preserves them. An initial new test wrongly
expected both to preserve commas; that test was corrected without changing
existing parser semantics. Final old-code measurement: two suffix regressions
fail, two existing ZIP+4 controls pass. All 30 builder tests pass, including the
existing N/A-unit controls and a new explicit replacement-mode regression.

The storefront builder now supports `--replace-bbl`; its default remains additive.
Replacement retires the old B slice and rebuilds it from the selected snapshot,
retaining other sources and the existing DSLBD deduplication. The replacement
test fails against the prior signature and passes after implementation, including
a second-run equality check. No identity derivation, threshold or scorer changed.

### Written adjudication and verification

The owner's written decision was: "Adjudication for all three: AUTHORIZED.
Replace the expected_entity_id in the affected Tier A labels with the listed
September ids." The owner required: "Change expected_entity_id ONLY" and
"If Tier A does not return to 201/201, the relabel was not the whole story --
stop and report rather than adjusting anything further."

This is authorization for the three surrogate-key substitutions, not permission
to change outcomes, categories or matcher behavior. `OAG_EVAL_EDIT_AUTHORISED=1`
is the commit-hook mechanism, not the authorization. No label edit is retained
in this checkpoint because the candidate gate failed and adoption stopped.

| Cases | Before ID | Authorized September ID |
|---|---|---|
| C631, C634 | Bd401980ff7d6 | B6e2cf4b4db9d |
| C636, C637, C639 | B0c7569c3635f | B41fe2cff0b01 |
| C661, C662, C665 | Bd39cb9667ce8 | B0998eaa13fd7 |

Independent checks used licence numbers 400317001393, 931315000152 and 39503848
against both exports. Names, ZIPs, Active Business License status, range-shortening
and derived IDs match the ruling. Both restaurants retain Restaurant activity.
DUPONT CIRCLE PHARMACY changes activity text from General Business Licenses to
General Business; the first verification stopped on that difference before any
label edit. The owner then explicitly clarified: "Covered. Proceed." This is the
vocabulary shift documented in **break 2 of the TASK 11 brief**, not a reopened
ROADMAP item. The detailed raw verification is attached as aggregate/business
source evidence, without residential relationships.

Only expected_entity_id changed in the eight trial rows; a parsed column-by-column
comparison verified that all other fields and all other rows were identical.
After the failed gate, the candidate labels were preserved locally and the exact
original label bytes restored alongside the unchanged shipped registry. The
proposed per-row edits remain in the evidence JSON for the next authorized step.

### Production census supersedes scratch projections

The repaired production replacement build yields **19,053 rows: 17,085 B and
1,968 D, zero C/E**. Against the shipped 18,048 rows, **16,474 IDs survive,
1,574 vanish, and 2,579 are new**. Three surviving IDs have changed address text;
all are listed in the attached census. The production result supersedes the
row-88 scratch implementation's 19,063 projection: scratch parsing/normalization
was not identical to the builder. Neither the brief's projected churn nor the
owner's contextual estimate of 1,511 vanished IDs is used as measured fact here.
We have not established closure/relocation/lapse for every remaining vanished ID.
The owner's 36 range-shortening cases / 1,475 turnover estimate was not remeasured.

The July old-rule production rebuild is 18,044, with no extra IDs and exactly four
shipped-only IDs: Bc908ccca9b09 RAFAEL GROCERY/DELI; B7599b8d3d8a1 GOLD COAST
CAFE & MART; Bb119bed65122 Hilton Washington DC/National Mall; Baf709fd2eee3
MURPHY CONTRACTORS SERVICES LLC. The first three are name variants sharing
production deduplication keys with retained rows. Murphy's source ZIP is 200019;
the current parser rejects it instead of truncating to 20019. The diagnostic log
records source rows. No stale rows were retained to conceal the discrepancy.

Tier B now has **141 missing IDs across 141 rows, KNOWN OPEN and out of scope**.
This fresh production count supersedes both the brief's 128 and the earlier
scratch count of 142. Its exact IDs are attached. Tier B labels were not edited
and its scoring was not run.

### Required stop: candidate is 189/201 after the faithful relabel

With only the authorized ID changes, the September candidate earns **40/45,
43/45, 19/21, 87/90 = 189/201**. The twelve failures are:

- HIGH → REVIEW: C002, C003, C036, C037, C107, C131.
- HIGH → MEDIUM at the authorized new ID: C631, C637, C662.
- REVIEW → MEDIUM: C028.
- REVIEW → HIGH: C306, C314.

These are nine downgrades and three promotions, reported separately. Across all
six recorded decision fields, 23 of 201 rows change; the full per-row diff and
failure details are attached. This fails the owner's exact condition even though
the three adjudicated identities resolve. No outcome, category, threshold,
scorer, or matcher was adjusted to make it pass.

The candidate also warns that the approved-group mapping is disabled because
13 canonical IDs are missing. That warning is evidence of a further adoption
issue, not proof that it causes every failure. The mapping was not changed.

**Task 11 remains blocked at adoption, not complete.** The shipped registry and
frozen labels remain byte-identical to HEAD. Candidate registry, rollback copy
and trial labels remain under `/tmp/task11-adoption/`. No residential file was
regenerated or redistributed. An in-memory September residential build yields
36,843 relationships, 152 unparseable premises, 12 missing names, 2,815 emitted
rows without mailing addresses and 5,840 unique-exact corporate links. Source
provenance and config claims continue to describe the shipped July registry;
their adoption updates are intentionally deferred. No push.

The range-sensitive identity key is recorded as a fragility for a future ROADMAP
proposal only; changing it here is explicitly forbidden by the owner. No
ROADMAP item is opened or changed in this task.

Final checkpoint validation on the **unchanged shipped registry and restored
labels**: pytest **816 passed, 66 warnings, 112.98s**; Tier A **45/45, 45/45,
21/21, 90/90**, with **zero of 201 decision rows changed** from the starting
shipped run. Final document guards pass **7/7**. This is not a passing September
adoption gate: candidate pytest/config refresh and residential regeneration
were not attempted after the required 189/201 stop. EVAL row 92 adds one row
and removes none, with the same 12 split fields as row 91.
