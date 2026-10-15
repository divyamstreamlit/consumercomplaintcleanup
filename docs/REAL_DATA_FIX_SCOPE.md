# Real-data fix scope (scoped 2026-10-14, nothing implemented)

This document groups the errors found on the 2026-10-14 real-data run by root
cause, proposes one minimal fix per group, and reports what each fix does to
the real rows and to Tier A. No file under `src/`, `scripts/`, `data/eval/`,
`data/synthetic/` or `eval/targets.json` changed, and nothing was committed.
Every experiment patched modules in a scratch process and left the tree
clean (`git status` empty).

Tags follow `AGENTS.md`: MEASURED means a command was run and its output read,
INHERITED means a document says so and it was not re-run, INFERRED means
reasoned from code or shape and not measured.

## Baseline

| Item | Value | Tag |
|---|---|---|
| Tier A today | 44/44 45/45 21/21 90/90 = 200/200, "Changed vs baseline (0)" (`scripts/eval_row.py`, no `--append`) | MEASURED |
| Path used for the real-data run | The CLI default, which is the clustered path (`src/pipeline.py:946-975`). D1 says intake is row-level. | MEASURED |
| Row-level vs clustered on the 1,135 labelled rows | Every HIGH and MEDIUM row is identical in both paths (crosstab diagonal 13/16 public, 9 CFPB) | MEASURED |
| Wrong HIGH/MEDIUM today | CFPB 8 rows / 284 complaints; public 18 rows / 106 complaints (2 HIGH = 38 complaints) | MEASURED |
| Registry | 18,965 rows | MEASURED |

The identical H/M rows mean the clustered path is not the cause of any wrong
merge. It does distort notes and REVIEW counts; see group 6.

## How a wrong row is made

Every wrong HIGH or MEDIUM row already holds that tier in the proposal that
resolution hands to `decide`. No stage in `src/decision.py` creates them, and
`address_consistency` only rewrites the note (MEASURED: a trace of all 26
wrong rows printed `PROPOSAL` and `FINAL`; each `FINAL` tier equals its
`PROPOSAL` tier). Two resolution sources produce them (MEASURED, trace of
`classify_match` then `disambiguate_by_address`):

| Source | Rows | Code |
|---|---|---|
| Name-only fuzzy match (`classify_match` returns MEDIUM and the veto passes) | Comerica, LEXISNEXIS, Omega RMS, Innovis, Valor, Texas Guaranteed, Churchill, Aequitas, CIA | `src/pipeline.py:302`, `:335`; `src/clean_names.py:689` |
| Address-assisted match (`disambiguate_by_address`) | the other 17 public rows, including both wrong HIGH | `src/pipeline.py:343`; `src/disambiguate.py:1309` |

The address-assisted source scores the street line with
`fuzz.token_set_ratio(entered_street, ref_street)` on text that includes the
house number (`src/disambiguate.py:1428`), so "1301 PENNSYLVANIA AVE" against
"3204 PENNSYLVANIA AVE SE" clears the 80 cutoff (`:1437`). It then grants MEDIUM
for any number mismatch and HIGH for a number match (`:1576`). The only
name test it applies is `_distinctive_overlap` (`:316`), which accepts one
shared non-generic word or one fuzzy token pair. That single test is the
common thread in groups 1 to 3.

## Evidence table: what the name test accepted

For each wrong row, the tokens that carried the match (MEASURED, `why.py`
output; "left" means non-generic tokens the other name does not explain).

| Class | Rows (complaints) | Evidence the test accepted |
|---|---|---|
| Fuzzy pair only, no shared word | Lung (2), Bluemercury (1), CIA (6), FINRA (2), IRS (1), Long Term Investors (2), NDTC (1), Biden (8), CBP (3), Veterans Admin (1), Comerica (33), Innovis (4), Valor (2) | LUNG~LUNA 75, BREACH~BRANCH 83, INTELLIGENCE~TELLIGEN 80, INDUSTRY~INDUSTRIAL 78, INTERNAL~MINERALS 75, LONG~LOTG 75, DEMOCRATIC~DEMOCRACY 84, BIDEN~BEN 75, PROTECTION~PROTECTIVE 80, ADMINISTRATION~ADMINISTRATORS 86, COMERICA~ECOAMERICA 89, INNOVIS~INNOVIUS 93, INTELLIGENT~TELLIGEN 84 |
| One shared word, registry name has unexplained tokens | DOJ x2 (11), White House (5), LEXISNEXIS (237), Omega RMS (5), Texas Guaranteed (1), Churchill (1) | DEPARTMENT, WHITE, LEXISNEXIS, OMEGA, GUARANTEED, SETTLEMENT; registry left over: DIPLOMATIC ENDOWMENT RECEPTION ROOMS, FELLOWS, RULE, MITS, GMP MAXIMUM PRICE, TERRA NOVA TITLE |
| One shared word, building-level number match (HIGH) | Treasury (36), ICMA (2) | TREASURY with HISTORICAL left; RETIREMENT with MISSIONSQUARE SCHOLARSHIP left, ICMA left on the entered side |
| One shared word, nothing left over | RNC x2 (24), Aequitas (1) | REPUBLICAN; AEQUITAS |
| Street name used as brand | New York Avenue Shelter (1) | AVENUE and YORK, accepted by the phrase rescue; the entered street is New York Ave NE |

The twelve correct HIGH or MEDIUM rows leave nothing unexplained on the
registry side (OPM and Dept of Labor leave only BLDG and DEPT, which are a
facility word and an abbreviation).

## Group 1. A lone shared word plus a matching house number earns HIGH

Rank 1, because HIGH exports without review (D9).

| Item | Detail |
|---|---|
| Rows | US Department of the Treasury (36 complaints) and ICMA Retirement Corporation (2). 2 rows, 38 complaints. |
| Code | `src/disambiguate.py:1576` sets `confidence = "HIGH" if matched_number`. The dense-premise guard at `:1559` only applies at 50 or more tenants. |
| Mechanism | MEASURED that Treasury and ICMA both come from `disambiguate_by_address` as HIGH (`resolve.py`), that the shared word is the only link (TREASURY has document frequency 1), and that both names carry tokens the other lacks. INFERRED that the dense-premise guard stays silent because these buildings hold few registry rows; the premise count was not taken. |
| Fix | Cap HIGH at MEDIUM when the shared evidence is one word whose registry document frequency is at most 1 and both names have unexplained non-generic tokens (a `lone_word_overlap` stage after `address_consistency`, or the same test inside `disambiguate_by_address` before `:1576`). |
| Alternatives | (a) Cap whenever the registry side has leftovers: moves 6 Tier A rows (C004 C012 C104 C109 C115 C119), rejected. (b) Two-sided leftovers without the frequency clause: moves C104 and C109, rejected. The frequency clause is fitted to five Tier A rows and is therefore fragile (INFERRED about the future; the five-row fit is MEASURED). |
| Effect | MEASURED (`T2+N2+G+H+S`): both rows drop to MEDIUM and stop auto-exporting. They remain wrong MEDIUMs. |
| Tier A rows on this path | C004, C012, C104, C109, C115 (HIGH with a registry remainder, all chain brands with frequency 2 or more). They stay unchanged under the frequency clause. |
| Owner | No governed number moves. A reviewer note is needed for the new code (`RULES`, `review.NOTE_EXPLANATIONS`). |

## Group 2. Partial-name evidence reaches MEDIUM at the wrong door or with no address

Rank 2, the largest by complaints.

| Item | Detail |
|---|---|
| Rows | With no address (stage N2): LEXISNEXIS 237, Comerica 33, Omega RMS 5, Innovis 4, Texas Guaranteed 1, Churchill 1 = 6 rows, 281 complaints. At a mismatched number (stage G): Lung 2, Bluemercury 1, IRS 1, Biden 8, DOJ 9 and 2, White House 5 = 7 rows, 28 complaints. Total 13 rows, 309 complaints. |
| Code | Name test: `src/disambiguate.py:316`, `:1070`. Demotion that leaves MEDIUM standing: `src/decision.py:288-295` (a number mismatch only demotes HIGH). Blank-address cap: `src/decision.py:346`. |
| Mechanism | MEASURED. In all 13 rows the proposal is MEDIUM from a one-word or one-pair match, and the registry name carries unexplained tokens (table above). The number mismatch or missing number is what leaves MEDIUM as the ceiling; nothing asks whether the name is the registry business. |
| Fix | Two new stages after `chain_location`/`address_consistency`. N2: for a blank or city-only address (`names_no_location`), withhold to REVIEW, keeping the candidate as `suggested_entity_id`, unless the name is an exact identity; otherwise withhold when the registry name has an unexplained non-generic token or the evidence is a typo pair only. G: for a MEDIUM with `house_number_mismatch`, withhold under the same condition without the typo clause. "Unexplained" must fold apostrophes, accept a prefix (DEPT of DEPARTMENT), accept ratio 80 or more, skip digits and BLDG-type words, and ignore text before `dba`/`t/a` in the registry name. |
| Alternatives | (a) Fold the test into `lacks_distinctive_name_evidence` as a veto: fixes the CFPB rows but moves C035 from MEDIUM to HIGH, because the vetoed row falls through to `disambiguate_by_address` (MEASURED, `T2+LB`); rejected. (b) Withhold every MEDIUM with a number mismatch: loses C010 C113 C138 C628 C637 (MEASURED, variant C); rejected. (c) Withhold every blank-address MEDIUM with any remainder, including rows that have a street: would break C144 (no number, "Americas Auto Parts"), untested as coded, avoided by limiting N2 to blank addresses. |
| Effect | MEASURED. N2 alone takes CFPB wrong MEDIUM from 8 rows to 1 (Aequitas stays); G takes the public set from 12 to 5 wrong rows; no correct HIGH or MEDIUM row is lost (Tesla and 11 public rows remain). |
| Tier A rows on this path | MEDIUM with a mismatched number: C010, C113, C138, C628, C637. MEDIUM with no number: C033 (the `dba` case), C035, C144. Partial-name HIGH: C004 C012 C104 C109 C115. All unchanged (MEASURED, 200/200, 0 rows moved). |
| Owner | N2 extends C1 (D10): "no house number never earns HIGH" becomes "a partial name with no address never earns MEDIUM". Layer A ceilings are owner-signed (ARCHITECTURE.md, Confidence policy), so the owner should see this one even though it is written as a Layer B rule. |

## Group 3. The typo fallback matches unrelated words

Rank 3. It is the entry point for most of group 2's rows, and fixing it removes the candidates before the later stages see them.

| Item | Detail |
|---|---|
| Rows | Valor 2, CIA 6, FINRA 2, Long Term Investors 2, NDTC 1, CBP 3, Veterans Admin 1 = 7 rows, 17 complaints fixed by this stage alone. The other six fuzzy-only rows (Lung, Bluemercury, IRS, Biden, Comerica, Innovis) pass an entered token that the registry does not know (Biden: BIDEN~BEN), so only groups 2 stages catch them. |
| Code | `src/disambiguate.py:75` (`_TOKEN_TYPO_THRESHOLD = 74`) and `:409`, used by `_distinctive_overlap` and by `lacks_distinctive_name_evidence` (`:1070`). |
| Mechanism | MEASURED. `fuzz.ratio >= 74` on any two non-generic tokens counts as brand evidence. The threshold is not the lever: STARBUX~STARBUCKS, which Tier A C045 needs, scores 75.0, as do LUNG~LUNA, LONG~LOTG and INTERNAL~MINERALS. Raising the threshold to 80 or 85 loses C045; 90 loses C045 C113 C118 C321; switching the fallback off loses 8 rows. |
| What separates them | MEASURED over 20 pairs. In 9 of the 14 wrong pairs the entered token is already a registry word (document frequency 1 to 11: INTELLIGENCE, INDUSTRY, LONG, DEMOCRATIC, JOSEPH, PROTECTION, ADMINISTRATION, INTELLIGENT, POST), while all 6 Tier A typos are absent from the registry (document frequency 0). `_has_unaccounted_known_distinctive_token` (`:282`) already reasons the same way. |
| Fix | In the fallback at `:409`, require `doc_freq.get(entered_token, 0) == 0`, and add apostrophe-folded exact matching to the exact-overlap step (`_apostrophe_folded` exists at `:418`). |
| Alternatives | A minimum token length of 6 on the shorter token would also stop BIDEN~BEN, LUNG~LUNA and LONG~LOTG. It was not run (variant `T3` was written but not executed). |
| Effect | MEASURED (`T2`): public wrong rows 18 to 12, CFPB 8 to 7, Tier A 200/200 with 0 rows moved. Without the apostrophe fold the same change moves C306 from REVIEW to HIGH (MEASURED, variant `T`): the three Schmidt's Electrical rows (`SCHMIDT'S` against `SCHMIDTS`) tie only because the fuzzy path admits the variants. |
| Tier A rows on this path | Typo-only proposals: C112, C113, C116, C122, C321, C645, C660, C677; also C045 (known-brand test) and C306. |
| Owner | None. |

## Group 4. Wrong merges that this scope does not fix

Rank 4, because no minimal rule separates them.

| Row | Complaints | Why it stays | Tag |
|---|---|---|---|
| Republican National Committee x2 | 24 | Shares REPUBLICAN with "National Republican Club of Capitol Hill"; the registry leftovers (CLUB, CAPITOL, HILL) are generic. | MEASURED |
| Aequitas Capital Opportunities Fund | 1 | The registry name AEQUITAS sits wholly inside the entered name, the same shape as the correct WP COMPANY LLC. | MEASURED |
| New York Avenue Shelter | 1 | The evidence is the street name. A stage that withholds when every shared word is a street word was written and run, and it did not move this row. The cause (the shared words AVENUE and YORK are generic, so the stage's non-generic test skips it) is INFERRED. | MEASURED / INFERRED |
| ICMA, Treasury (after group 1) | 38 | They remain wrong MEDIUMs. | MEASURED |

The RNC rows need an owner or paralegal ruling, such as an alias entry for the committee's registered name.

## Group 5. Misses

Eight rows, 124 complaints. Four causes, only some defects.

| Row (complaints) | Cause | Tag | Proposed handling |
|---|---|---|---|
| WP Company LLC dba Washington Post (3) | `classify_match` returns WP COMPANY LLC at 90 on the same address. `lacks_distinctive_name_evidence` then vetoes it because `_significant_tokens` drops the two-letter token WP (`src/disambiguate.py:51`, `:165`). With `_MIN_TOKEN_LEN = 2` the veto clears. The row then falls to `disambiguate_by_address`, where POST~OST (85.7) selects OST, INC. on a different street, and the street check withholds it. | MEASURED | Add an escape to the veto: a registered name of two or more tokens that leads the entered name in full (`_name_leads_candidate(registered, entered)`). MEASURED (`D2`): the row becomes MEDIUM on WP COMPANY LLC; Tier A 200/200, 0 moved. Alternative, `_MIN_TOKEN_LEN = 2`, cleared this veto but its Tier A cost was not run. |
| US Office of Personnel Management (5), United States OPM (4) | The registry holds "OPM BLDG 401"; no word overlaps. | MEASURED | Data, no code: a reviewer alias (`install_reviewer_aliases`, `src/aliases.py:99`). MEASURED (`AL`): HIGH and MEDIUM on OPM BLDG 401; Tier A flat. |
| US Department of Education (105 and 1) | The registry holds "DEPT OF ED" at 550 12th St SW; the complaints give 400 Maryland Ave SW and 830 1st St NE. | MEASURED | The same alias supplies the right entity; the street check still withholds it (REVIEW with `DEPT OF ED` suggested), which is correct for two real office addresses. |
| US Department of State (5), National Academy of Sciences (1) | The correct entity is found and withheld by `street_name_mismatch` (registry 320 21st St NW against 2201 C St NW; 2101 Constitution against 500 5th St). | MEASURED | No change. The reviewer already sees the right suggestion. Treat as correct REVIEW. |
| JPMORGAN CHASE & CO. (836), Fairway Independent Mortgage (1) | Not defects. JPMorgan scores 85.5 against its 23 branch rows, which ties them; Fairway has two exact 100.0 rows. With no address, `classify_match` returns REVIEW by tie (`src/clean_names.py:701`), the chain-without-location policy (ARCHITECTURE.md, Measured on this branch). | MEASURED | Rescore as correct, or show the tied branches. The `alt_*` columns already list them. |

AARP stays correct as REVIEW under the owner ruling.

## Group 6. Second defect: the clustered path flags every unresolved sub-cluster

Found while checking group 5; it is a separate defect and is not in the error inventory.

| Item | Detail |
|---|---|
| Rows | 1,535 of 1,698 public rows (51 sub-clusters) carry `subcluster_disagreement`; CFPB carries 22. |
| Code | `src/pipeline.py:664-665`: `if s_row.get("entity_id") != rep_entity`. |
| Mechanism | MEASURED. Under pandas 3.0.3 a column of strings and `None` becomes dtype `str` with NaN as the missing marker. Both sides are then NaN, and `nan != nan` is true. The type counts in the run were 95 float and 28 str (representatives), 137 float and 35 str (samples). A three-row test of identical WP rows, whose column held only `None`, did not trigger it. |
| Effect | MEASURED. Of the 1,565 REVIEW public rows, 103 become NO_MATCH at row level, all of them rows the flag had lifted. The flag also replaces the true reason (`street_name_mismatch`, `house_number_mismatch`) on the missed rows. |
| Fix | Compare with a missing-aware equality (`pd.isna(a) and pd.isna(b)` or `a == b`) at `:665`. One line. |
| Tier A | None; Tier A is row-level. Tier B uses clustering and could move; it was not run (see the list at the end). |
| Owner | No, but the fix needs a scoreboard row and a Tier B run. |

## Group 7. Weak abstention: 691 REVIEW rows with nothing to review

| Item | Detail |
|---|---|
| Rows | 691 of 1,004 CFPB names; at row level 686 REVIEW and 5 NO_MATCH. Complaint weight 26,297 of 62,049. |
| Code | `src/decision.py:471-506` (`junk_floor`), `src/disambiguate.py:1106` (`references_known_brand`), `src/review.py:375` (`classify_row`). |
| Mechanism | MEASURED. 685 of the 686 survive only through `references_known_brand` (the last is an exact-identity case). 591 pass signal 1, "a non-generic token the registry uses", and the tokens are industry words that are rare only because the registry holds storefront licences: CREDIT (3 rows), MORTGAGE (2), BANK (8), FINANCE (7), COLLECTION (6), LOAN, LENDING, DEBT, ASSET. None of the 686 has a suggestion. In the reviewer app 641 land in "Search needed" and 45 in "Choose between locations" with junk alternates ("World Bank Community Connections Fund" for "PNC Bank N.A."). |
| Defect or intended | Both. The floor keeps REVIEW for brand evidence by design (`junk_floor` docstring), and Tier A encodes it: C043 "no idea" with a blank address expects REVIEW. But the evidence test accepts any rare registry word, which is the failure `RESIDENTIAL_RENTAL_WORDS` was built to stop for rentals. D8 and the ARCHITECTURE decisions do not rule on this. |
| Option A (floor needs a suggestion) | MEASURED. Requiring a suggestion moves 8 Tier A rows REVIEW to NO_MATCH (C043 C045 C132 C135 C305 C318 C630 C684). Also allowing a chain tie (`FL2`) still moves 5 (C043 C132 C135 C305 C684). Rejected: it conflicts with frozen labels. |
| Option B (declare financial-services vocabulary generic) | MEASURED (`WL`, 36 words added to `COMMON_NONBRAND_WORDS`, `src/config.py:221`): Tier A 200/200 with 0 rows moved; CFPB REVIEW 686 to 540, NO_MATCH 309 to 456, "Choose" bucket 45 to 23; it also clears Churchill's wrong MEDIUM. The tail is open-ended, since 540 rows remain. GENERIC_TOKEN_MIN_ROWS stays at 15 (settled in `src/config.py`). |
| Recommendation | Option B if the owner wants it, as a declared category with its measurement recorded the way rows 26 to 28 did. Otherwise leave it. |
| Owner | Yes. The word list is a scope declaration, and Option A needs relabelled Tier A rows (protected). |

## Combined effect

All fixes together, patched in a scratch process (`T2+N2+G+H+S+D2+AL+WL`, MEASURED):

| Measure | Before | After |
|---|---|---|
| Tier A | 44/44 45/45 21/21 90/90 | 44/44 45/45 21/21 90/90, 0 rows moved |
| CFPB wrong MEDIUM | 8 rows, 284 complaints | 1 row (Aequitas), 1 complaint |
| CFPB correct MEDIUM (Tesla) | 1 | 1 |
| Public wrong HIGH | 2 rows, 38 complaints | 0 (both now MEDIUM) |
| Public wrong rows (HIGH and MEDIUM together) | 18 rows, 106 complaints | 5 rows, 63 complaints (RNC x2, NY Ave, and ICMA and Treasury now at MEDIUM) |
| Public correct HIGH or MEDIUM | 11 | 11 |
| Public misses with a correct HIGH or MEDIUM | 0 of 7 | 3 of 7 (WP, both OPM rows; 12 complaints) |

Without the alias and word-list fixes (`T2+N2+G+H+S`) the first six rows are the same and the last row stays at 0. pytest was not run, because no code
changed. A real implementation must run pytest at or above the floor of 1,632, raise the floor for new tests, and give each new test a failing
ablation.

## Ranked fix order

| Rank | Fix | Wrong merges removed | Why this order |
|---|---|---|---|
| 1 | Group 1, cap lone-word HIGH | 2 wrong HIGH (38 complaints) leave auto-export | HIGH bypasses review. |
| 2 | Group 2, partial names at the wrong door or with no address | 13 rows, 309 complaints | The largest set of wrong MEDIUMs. |
| 3 | Group 3, typo fallback hardening | 7 rows, 17 complaints directly; protects group 2 | Cheap, no governed number. |
| 4 | Group 5, WP veto escape and agency aliases | 0 wrong; 3 misses closed, 12 complaints | Misses cost less than wrong merges. |
| 5 | Group 6, NaN comparison | 0 wrong; corrects 1,535 notes, 103 tiers | Matters most for backfill runs. |
| 6 | Group 7, vocabulary list | 0 wrong; 147 rows leave the queue | Needs an owner ruling. |
| 7 | Group 4 | The RNC row pair needs a ruling | No safe general rule. |

## Needs an owner decision

| Item | Reason |
|---|---|
| N2 (blank address plus partial name never MEDIUM) | It extends C1/D10. |
| Group 7 word list | A declared category, like the rental vocabulary. |
| Group 7 Option A | Needs frozen labels C043, C045, C132, C135, C305, C318, C630, C684 changed. Not recommended. |
| Aliases for OPM, Education and State | Data entered through the reviewer alias store; the paralegal maintains it. |
| RNC | A registry-name ruling. |

No fix lowers a number in `eval/targets.json` or edits a protected path, so none needs an `Owner-Decision` trailer. Each new reason code needs an entry in `RULES`
(`src/confidence_policy.py`) and reviewer text in `review.NOTE_EXPLANATIONS`; the tests require both.

## Things not determined

| Gap | Note |
|---|---|
| Tier B | Not run. Group 6 touches clustering, and Tier B is where it would show. Run `eval_row.py --tier-b` before and after. |
| `T3` (length floor 6) and the `_MIN_TOKEN_LEN = 2` alternative | Written, not executed on Tier A. |
| The street-word stage | Did not move New York Avenue Shelter; the reason is INFERRED. |
| The frequency clause in group 1 | Fitted to five Tier A rows; no registry-wide population probe was run. |
| The "entered token absent from the registry" rule | A registry refresh could add a typo's spelling as a real word; the drift is unmeasured. |
| Hand labels | Aequitas, ICMA and RNC depend on the 2026-10-14 labels; they were not re-derived. |
| Whether `derived_brand` should keep that name for NO_MATCH rows | It labels any unresolved member; I did not trace its readers. |
