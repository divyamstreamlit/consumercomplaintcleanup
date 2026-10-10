# Licence re-key: name and activity changes

Commit 39fc9b1 re-keyed the BBL storefront ids onto `BL<lowest CUSTOMERNUMBER>`. The same commit changed the content of `data/reference/dc_businesses.csv`. This note measures that content change. Both registries come from the same raw file, `data/raw/snapshots/bbl/20260924T164843Z/raw.csv.gz`, so the difference comes from the rule, not the source.

## Summary

| Measure | Count |
|---|---|
| Rows that differ before and after (id-free multiset) | 335 of 19,053 |
| Rows matched one-to-one on the builder dedup key | 17,085 |
| `registered_name` changed | 113 |
| `address_line1` or `zip` changed | 36 |
| `business_type` changed | 316 |
| Groups whose representative licence changed | 361 |

The 335 total matches the reviewer. The per-field counts differ slightly: the reviewer reported 112 names, 35 addresses and 122 activities. This measurement finds 113, 36 and 316 on the same join. The 122 activity figure was not reproduced.

## Classification of the 113 name changes

| Class | Count | Reading |
|---|---|---|
| (a) cosmetic: case only | 37 | same business |
| (a) cosmetic: punctuation or spacing only | 36 | same business |
| (a) cosmetic: legal suffix or article only | 40 | same business |
| (b) same business, different trade name | 0 | none |
| (c) different business named | 0 | none |
| (d) older licence chosen over newer (flag) | 55 | overlaps (a); lowest licence started earlier |
| (d) expired licence chosen | 0 | the pool admits only `Active` licences |

Every licence in a dedup group shares the same normalised name key, so no name change can move a row to a different business. The classes (b) and (c) are empty by construction. The (d) flag applies to 55 of the 113. In 99 of the 113, the activity also changes, because the representative licence changed.

## Method

1. Joined the before and after files on the builder dedup key, `_name_dedup_key` plus `_address_dedup_key` (`scripts/build_reference_from_bbl.py` at 39fc9b1). The join is one-to-one on 17,085 rows.
2. Rebuilt every dedup group from the raw snapshot. Validation: the first-in-file-order licence reproduces the before row in 17,085 of 17,085 cases, and the lowest licence reproduces the after row in 17,085 of 17,085 cases.
3. Read `LICENSESTATUS`, `LICENSESTARTDATE` and `INITIALISSUEDATE` for each group member. The active pool holds 21,780 rows in 18,148 groups.
4. The licence crosswalk is not written to disk. It is recoverable from the builder key, as above.

## Tier B labels and stored decisions

- `data/eval/cluster_labels_v1.csv`: 4 of 1,605 label rows point at a name-changed id (R00323, R00422, R00629, R01158). No label row points at an old `B` id.
- `output/oag.sqlite` holds 40 decisions, not 24. Of these, 32 carry an `entity_id`. One, C310 in `eval_dirty_cases_3`, points at a name-changed id, and its stored name is `MAKETTO, LLC.` while the registry now reads `Maketto`.

## Rule comparison

Universe: the 18,148 groups in the active storefront pool. Each rule picks one licence per group. Differences are measured against the current rule, lowest `CUSTOMERNUMBER`.

| Rule | Groups where licence differs | Groups where name string differs | Groups where activity differs |
|---|---|---|---|
| Lowest `CUSTOMERNUMBER` (current) | 0 | 0 | 0 |
| First in file order (before this commit) | 408 | 141 | 360 |
| Most recent `LICENSESTARTDATE` | 352 | 151 | 286 |
| Most recent `INITIALISSUEDATE` | 471 | 186 | 386 |

Name strings differ under every rule only cosmetically, by the key argument above. Activity is the only field where the rules disagree in substance. Among the 2,279 multi-licence groups, the lowest licence's activity is one of the most common activities in 2,238 (98.2%). A unique majority activity differs from the lowest licence's in 40 groups.

## Recommendation

1. Keep `BL<lowest CUSTOMERNUMBER>` as the id rule. It is deterministic: the id equals `BL` plus the representative's licence number in all 113 name-changed rows. The id stays fixed by this rule, whatever display rule is chosen.
2. Treat the name rule as low stakes. No measured rule would name a different business, and "most recent licence" would not name a more recognisable one (INFERRED: consumer recognition is not measured directly here).
3. Treat activity as the real exposure. The commit changed 316 rows' `business_type`. A majority-activity tie-break would change 40 groups, the smallest measured change. The owner should choose between the lowest licence and the majority activity. This is a display decision, not a re-key.
4. Clean trailing commas in the display name. Three new names end with a comma (`Brooklyn on U,`, `Nino's Bakery,`, `KOVAIS INNOVATIVE SOLUTIONS,`). These come from the raw trade name, so the fix belongs in the builder's name cleaning, not in the id.
5. Scoreboard row 98 already records 113 names, 316 activities and 28 addresses changing once. Those counts match this measurement, and the 28 matches the address-only count. Row 98 does not record the 9 zip-only changes. The owner's quoted decision, "i accept the id switch", covers the id change. It does not name the display-name and activity changes, so the owner should confirm those separately.

## Appendix: the 113 name changes

Class `a` means cosmetic. "Older" means the lowest licence started before the earlier representative's licence.

| Entity id (after) | Name before | Name after | Class | Licence before → after | Older |
|---|---|---|---|---|---|
| BL100122000001 | MINDFINDERS, INC | MINDFINDERS | a: suffix or article | 400315902696 → 100122000001 | no |
| BL100123000015 | BRIDGES ASSOCIATES, INC | BRIDGES ASSOCIATES, INC. | a: punctuation | 400324802144 → 100123000015 | yes |
| BL100222000008 | COLES GROUP (THE) LLC. | COLES GROUP (THE) | a: suffix or article | 400314902523 → 100222000008 | yes |
| BL100225000002 | Staff Solutions | STAFF SOLUTIONS | a: case | 400326807472 → 100225000002 | yes |
| BL300122000012 | A VETERANS ENVIRONMENTAL TECHNOLOGY SERVICES INC | A Veterans Environmental Technology Services, Inc. | a: punctuation | 400312000203 → 300122000012 | no |
| BL301117000004 | Anacostia Mobil | ANACOSTIA MOBIL | a: case | 800226808039 → 301117000004 | yes |
| BL301125000001 | SHERMAN AVENUE AMOCO | Sherman Avenue Amoco | a: case | 400324002693 → 301125000001 | yes |
| BL301923000003 | PERKINS GENERAL HAULING | PERKINS GENERAL HAULING INC | a: suffix or article | 302023000026 → 301923000003 | no |
| BL301925000005 | D & K WASTE REMOVAL | D & K WASTE REMOVAL LLC. | a: suffix or article | 302026000003 → 301925000005 | yes |
| BL302022000008 | JLT TRUCKING | JLT Trucking | a: case | 302025000054 → 302022000008 | no |
| BL39605655 | Best Way Liquors INC | BEST WAY LIQUORS INC. | a: punctuation | 930623000020 → 39605655 | no |
| BL39606219 | WASHINGTON PLAZA HOTEL | WASHINGTON PLAZA HOTEL, L.L.C. | a: suffix or article | 39804511 → 39606219 | no |
| BL39807054 | NEW DA HSIN TRADING INC. | NEW DA HSIN TRADING INC | a: punctuation | 910117000011 → 39807054 | yes |
| BL39900067 | RAFAEL GROCERY/DELI | RAFAEL GROCERY DELI | a: punctuation | 41004187 → 39900067 | no |
| BL400121000098 | FRIENDSHIP PUBLIC CHARTER SCHOOL INC. | FRIENDSHIP PUBLIC CHARTER SCHOOL | a: suffix or article | 931226000007 → 400121000098 | yes |
| BL400121000100 | LEARN DC PUBLIC CHARTER SCHOOL | LEARN DC Public Charter School | a: case | 931222000022 → 400121000100 | yes |
| BL400124000019 | Student National Medical Association Inc. | Student National Medical Association Inc | a: punctuation | 400224000197 → 400124000019 | no |
| BL400125000120 | CENTER FOR THE STUDY OF ORGANIZED HATE INC | CENTER FOR THE STUDY OF ORGANIZED HATE, | a: suffix or article | 400226000125 → 400125000120 | yes |
| BL400126000012 | LAYC Career Academy Public Charter School | LAYC CAREER ACADEMY PUBLIC CHARTER SCHOOL | a: case | 930626000019 → 400126000012 | yes |
| BL400215000399 | KINGSMAN ACADEMY PUBLIC CHARTER SCHOOL | Kingsman Academy Public Charter School | a: case | 931216000001 → 400215000399 | yes |
| BL400222000371 | Lab School of Washington (The) | LAB SCHOOL OF WASHINGTON (THE) | a: case | 400326001141 → 400222000371 | no |
| BL400223000084 | HABITAT FOR HUMANITY OF WASHINGTON, D.C. & NORTHERN VIRGINIA | HABITAT FOR HUMANITY OF WASHINGTON, D.C. & NORTHERN VIRGINIA, INC. | a: suffix or article | 410523000234 → 400223000084 | no |
| BL400225000086 | IDEA PUBLIC CHARTER SCHOOL | IDEA Public Charter School | a: case | 931219000003 → 400225000086 | yes |
| BL400225000317 | Washington International School | WASHINGTON INTERNATIONAL SCHOOL | a: case | 931325000165 → 400225000317 | no |
| BL400313900797 | Katinas Bruckwick Architecture | Katinas Bruckwick Architecture, LLC | a: suffix or article | 400325000883 → 400313900797 | no |
| BL400313901329 | R & R JANITORIAL, PAINTING & BUILDING SERVICES INC. | R & R JANITORIAL, PAINTING & BUILDING SERVICES, INC. | a: punctuation | 410513000224 → 400313901329 | no |
| BL400314900042 | MBI HEALTH SERVICES LLC | MBI Health Services, LLC | a: punctuation | 400319801522 → 400314900042 | no |
| BL400316000130 | Grubb's Care Pharmacy | GRUBB'S CARE PHARMACY | a: case | 930526000083 → 400316000130 | yes |
| BL400316001566 | LOVE & CARROTS LLC | LOVE & CARROTS LLC. | a: punctuation | 410523000260 → 400316001566 | no |
| BL400316800333 | FunkyPiece Co. | FunkyPiece Co | a: punctuation | 410316800334 → 400316800333 | no |
| BL400316903041 | ARUP USA P.C. | ARUP USA, P.C. | a: punctuation | 400322002150 → 400316903041 | yes |
| BL400316904264 | One Source | One Source, LLC | a: suffix or article | 410523000781 → 400316904264 | no |
| BL400317001310 | EASTBANC RE DEVELOPMENT LLC | EASTBANC RE DEVELOPMENT LLC. | a: punctuation | 410524000298 → 400317001310 | no |
| BL400317001946 | MICHIGAN LIQUORS LLC | MICHIGAN LIQUORS LLC. | a: punctuation | 930617000036 → 400317001946 | no |
| BL400319000201 | DREAMS | DREAMS LLC. | a: suffix or article | 410323800372 → 400319000201 | no |
| BL400319002342 | LAZ PARKING MID-ATLANTIC LLC. | LAZ PARKING MID-ATLANTIC | a: suffix or article | 420819000041 → 400319002342 | yes |
| BL400319002445 | West Half Residential II, | WEST HALF RESIDENTIAL II, LLC | a: suffix or article | 921120000014 → 400319002445 | yes |
| BL400319804791 | ABDO DEVELOPMENT LLC. | ABDO DEVELOPMENT | a: suffix or article | 410522000742 → 400319804791 | yes |
| BL400322802840 | Novo Management Corporation | Novo Management | a: suffix or article | 410522000333 → 400322802840 | yes |
| BL400323001280 | Wanda J. Reif | Wanda J Reif | a: punctuation | 400323001286 → 400323001280 | no |
| BL400323803638 | OMC CONTRACTORS LLC | OMC CONTRACTORS | a: suffix or article | 410521000134 → 400323803638 | yes |
| BL400323810950 | The Hartley Owner, LLC | The Hartley Owner | a: suffix or article | 921124000017 → 400323810950 | yes |
| BL400324000434 | EQUINOX 3900 WISCONSIN AVENUE NW INC. | EQUINOX 3900 WISCONSIN AVENUE NW | a: suffix or article | 920724000001 → 400324000434 | no |
| BL400324803977 | RAMUS PARTNERS LLC. | RAMUS PARTNERS | a: suffix or article | 410524000568 → 400324803977 | no |
| BL400325810025 | AMELIE RIVALAN | Amelie Rivalan | a: case | 400326000215 → 400325810025 | yes |
| BL400325810290 | Capitol Towing & Recovery Inc. | Capitol Towing & Recovery | a: suffix or article | 801026000009 → 400325810290 | yes |
| BL400326000232 | KOVAIS INNOVATIVE SOLUTIONS, LLC. | KOVAIS INNOVATIVE SOLUTIONS, | a: suffix or article | 410522000810 → 400326000232 | yes |
| BL400326800299 | penn ave citgo | Penn Ave Citgo | a: case | 910123801485 → 400326800299 | no |
| BL400326800620 | Capitol Towing LLC | Capitol Towing | a: suffix or article | 800926000011 → 400326800620 | yes |
| BL400326801907 | BLUE NILE BOTANICALS LLC | Blue Nile Botanicals | a: suffix or article | 930626000008 → 400326801907 | yes |
| BL400326802718 | Signarama DC North | SIGNARAMA DC NORTH | a: case | 410526000379 → 400326802718 | yes |
| BL400326803599 | Tenleytown Automotive LLC | tenleytown automotive | a: suffix or article | 800421000005 → 400326803599 | no |
| BL410317000010 | WATERGATE HOTEL LESSEE, LLC. | WATERGATE HOTEL LESSEE, LLC | a: punctuation | 921116000023 → 410317000010 | yes |
| BL410319801967 | Benning BP | BENNING BP | a: case | 930621000015 → 410319801967 | yes |
| BL410320000003 | ALLURE LOUNGE LLC. | ALLURE LOUNGE LLC | a: punctuation | 931319000057 → 410320000003 | no |
| BL410320000009 | Select Reserves | SELECT RESERVES | a: case | 930622000018 → 410320000009 | yes |
| BL410322802048 | Virginia Market | VIRGINIA MARKET | a: case | 930622000008 → 410322802048 | yes |
| BL410322806780 | VIP Lounge | VIP LOUNGE | a: case | 931322000134 → 410322806780 | no |
| BL410323801838 | BROOKLYN ON U, LLC | Brooklyn on U, | a: suffix or article | 931319000080 → 410323801838 | yes |
| BL410323810691 | AIR RESTAURANT | Air Restaurant | a: case | 931322000019 → 410323810691 | yes |
| BL410324000021 | PROVOST LLC | PROVOST LLC. | a: punctuation | 930319000040 → 410324000021 | yes |
| BL410326800452 | LVELTU | Lveltu | a: case | 410326809005 → 410326800452 | yes |
| BL410326801135 | TRADE | Trade | a: case | 931316000034 → 410326801135 | yes |
| BL410523000529 | MEDERT SERVICES LLC | MEDERT SERVICES L.L.C. | a: punctuation | 420223000047 → 410523000529 | no |
| BL410524000462 | Ruda Masonry | RUDA MASONRY | a: case | 420221000010 → 410524000462 | yes |
| BL410526000113 | Project 1816-13th St LLC | Project 1816-13th St LLC. | a: punctuation | 420226000045 → 410526000113 | yes |
| BL420824000084 | Union Temple Baptist Church | UNION TEMPLE BAPTIST CHURCH | a: case | 931323000184 → 420824000084 | yes |
| BL50009729 | FREEDOM MARKET Inc. | FREEDOM MARKET INC | a: punctuation | 53004377 → 50009729 | yes |
| BL53000936 | GW DELICATESSEN, INC. | GW DELICATESSEN, INC., THE | a: suffix or article | 53004726 → 53000936 | no |
| BL53001421 | L & R SERVICES INC. | L & R SERVICES, INC. | a: punctuation | 910116000005 → 53001421 | no |
| BL53004810 | OASIS INC. | OASIS INC | a: punctuation | 400323000667 → 53004810 | no |
| BL65000380 | U-HAUL CO. OF DISTRICT OF COLUMBIA , INC. | U-HAUL CO. OF DISTRICT OF COLUMBIA | a: suffix or article | 400313001764 → 65000380 | yes |
| BL65000381 | U-HAUL CO. OF DISTRICT OF COLUMBIA , INC. | U-HAUL CO OF DISTRICT OF COLUMBIA | a: suffix or article | 400313001763 → 65000381 | yes |
| BL65004417 | COLUMBIA HEIGHTS SERVICE | COLUMBIA HEIGHTS SERVICE INC | a: suffix or article | 65005123 → 65004417 | yes |
| BL66000201 | The Corner Market | THE CORNER MARKET | a: case | 400316902446 → 66000201 | yes |
| BL66002886 | Capital Grille Holdings, Inc | CAPITAL GRILLE HOLDINGS, INC | a: case | 421424000006 → 66002886 | no |
| BL66005043 | ANCHOR MENTAL HEALTH ASSOCIATION, INC. | ANCHOR MENTAL HEALTH ASSOCIATION INC | a: punctuation | 400114000005 → 66005043 | no |
| BL66990020 | GUEST SERVICES COMPANY OF VIRGINIA LLC. | GUEST SERVICES COMPANY OF VIRGINIA LLC | a: punctuation | 931316000109 → 66990020 | yes |
| BL67004229 | Albert's Liquors | ALBERT'S LIQUORS | a: case | 930826000007 → 67004229 | yes |
| BL67005693 | TWO RIVERS PUBLIC CHARTER SCHOOL INC | TWO RIVERS PUBLIC CHARTER SCHOOL INC. | a: punctuation | 69003207 → 67005693 | no |
| BL68004923 | Rosebar | ROSEBAR | a: case | 410318805470 → 68004923 | no |
| BL68007258 | A-1 MOTORS INC | A-1 MOTORS INC. | a: punctuation | 800422000003 → 68007258 | yes |
| BL69003553 | National Council of University Research Administrators | NATIONAL COUNCIL OF UNIVERSITY RESEARCH ADMINISTRATORS | a: case | 400223000384 → 69003553 | no |
| BL70101626 | CVS#1333 | CVS #1333 | a: punctuation | 70101627 → 70101626 | no |
| BL70101731 | CVS#1364 | CVS #1364 | a: punctuation | 70101736 → 70101731 | no |
| BL70103160 | FRIENDSHIP PUBLIC CHARTER SCHOOL INC | FRIENDSHIP PUBLIC CHARTER SCHOOL INC. | a: punctuation | 400119000056 → 70103160 | no |
| BL70107427 | UNITED GERMAN-AMERICAN COMMITTEE OF THE USA INC | UNITED GERMAN-AMERICAN COMMITTEE OF THE USA | a: suffix or article | 400312001719 → 70107427 | no |
| BL71100165 | Chevy Chase Executive Services Inc. | CHEVY CHASE EXECUTIVE SERVICES INC | a: punctuation | 400321804195 → 71100165 | no |
| BL800115000001 | MURPHY'S AUTO BODY INC | MURPHY'S AUTO BODY INC. | a: punctuation | 800920000006 → 800115000001 | yes |
| BL800126000002 | C4R Solutions | C4R SOLUTIONS LLC | a: suffix or article | 800626000006 → 800126000002 | yes |
| BL800819000007 | TOWING GROUP INC. | TOWING GROUP INC | a: punctuation | 800919000007 → 800819000007 | no |
| BL800823000001 | Young's Towing | YOUNG'S TOWING | a: case | 801023000001 → 800823000001 | no |
| BL800824000001 | NTB Towing & Recovery | NTB Towing & Recovery LLC | a: suffix or article | 800924000002 → 800824000001 | no |
| BL800824000004 | DC EXPRESS TOWING INC | DC EXPRESS TOWING | a: suffix or article | 801022000003 → 800824000004 | yes |
| BL800826000007 | 1A TOWING LLC | 1A Towing | a: suffix or article | 800926000007 → 800826000007 | no |
| BL800826000015 | ADC TOWING & RECOVERY INC. | ADC TOWING & RECOVERY INC | a: punctuation | 801026000015 → 800826000015 | no |
| BL910124809890 | MINNESOTA AVE CITGO | Minnesota Ave Citgo | a: case | 930619000007 → 910124809890 | no |
| BL910126000005 | COLOMBIA RD MARKET | COLOMBIA RD MARKET LLC. | a: suffix or article | 930825000045 → 910126000005 | no |
| BL920117000013 | BOURN TO CUT INC. | BOURN TO CUT INC | a: punctuation | 920217000020 → 920117000013 | no |
| BL920226000013 | The Spa at the Wharf | The Spa at The Wharf | a: case | 920925000003 → 920226000013 | no |
| BL921121000007 | HILTON WASHINGTON DC/ NATIONAL MALL | Hilton Washington DC/National Mall | a: punctuation | 931319000116 → 921121000007 | no |
| BL930118000001 | Nino's Bakery, | NINO'S BAKERY, LLC | a: suffix or article | 930518000057 → 930118000001 | no |
| BL930322000018 | MAKETTO, LLC. | Maketto | a: suffix or article | 931315000121 → 930322000018 | no |
| BL930323000001 | CHINA BOY | china boy | a: case | 930519000112 → 930323000001 | no |
| BL930517000008 | Alabama Convenience | ALABAMA CONVENIENCE | a: case | 930526000004 → 930517000008 | yes |
| BL930517000046 | Metz Culinary Management, LLC | METZ CULINARY MANAGEMENT INC. | a: suffix or article | 931323000349 → 930517000046 | no |
| BL930517000141 | WHOLE FOODS MARKET GROUP INC | WHOLE FOODS MARKET GROUP | a: suffix or article | 930817000013 → 930517000141 | no |
| BL930522000035 | Nagaria Enterprises, LLC | Nagaria Enterprises, LLC. | a: punctuation | 930522000039 → 930522000035 | no |
| BL930524000021 | Herndon Donuts | Herndon Donuts LLC | a: suffix or article | 931324000040 → 930524000021 | no |
| BL930613000009 | Holiday Liquors | HOLIDAY LIQUORS | a: case | 930625000033 → 930613000009 | yes |
| BL931315000095 | Eye Street Grill | EYE STREET GRILL | a: case | 931326000163 → 931315000095 | yes |
| BL931318000275 | Taqueria Distrito Federal | TAQUERIA DISTRITO FEDERAL | a: case | 931326000157 → 931318000275 | yes |
| BL931323000236 | PLANTA QUEEN | Planta Queen | a: case | 931326000074 → 931323000236 | yes |
