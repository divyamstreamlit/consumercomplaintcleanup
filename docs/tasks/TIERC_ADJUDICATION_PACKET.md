# Tier C adjudication packet — `eval_stress_cases_v1_150.csv`

> **Superseded — historical.** This is the packet that *asked* for the
> adjudication round. The authoritative record of what was decided is
> `docs/tasks/STRESS_SET_DECISIONS.md`; read that first.
>
> **"Tier C" in this filename and title is a misnomer.** `EVAL.md` uses Tier C
> for the *Effort* metrics. This set has never been Tier C anywhere
> authoritative — see `STRESS_SET_DECISIONS.md`, which calls it "the stress
> set" and explains the collision. The name is left in place here only because
> other documents cite this file by it.
>
> Every count below is the state on 2026-08-24 and has moved since. `EVAL.md`
> is the status authority; do not quote this file's totals as current.

**Generated 2026-08-24, read-only.** Every row where the stress set's label disagrees with what the pipeline produces at commit `81a7374`, grouped by the *kind* of disagreement so the 70 rows can be ruled on in six passes rather than one at a time.

**This file is not a label set and not a scoreboard row.** It records what the pipeline does today next to what the file asserts. Nothing here has been adopted into any tier.

Totals: **80/150 agree**, 70 disagree.

## The headline this file's raw score hides

**"80/150" is not an accuracy figure and must never be reported as one.** Two
statements together are the honest read, and they point different ways:

1. **Among the 91 rows where the label asserts a specific business, the pipeline
   named a different one zero times.** Group B is empty. 85 of those 91 resolved
   to exactly the labelled entity; the other 6 were held for review (group C).
   On "did it name the right business", this set — built specifically to break
   the 12-brand anchor monoculture — found no defect.
2. **Seven rows assert an entity where the label says hold or reject** — the 6
   in group D plus `S132`. That is the dangerous direction, and it is the part
   of this file worth arguing about.

The second statement is not visible in group B, and cannot be: the scorer's
`_entity_match` returns `True` unconditionally when `expected_outcome` is
`REVIEW` or `NO_MATCH`, so **entity correctness is never judged on 59 of the 150
rows**. Group B is therefore empty partly by construction, not purely by
measurement. Read groups B and D together or not at all.

The remaining 63 disagreements are a confidence-band opinion repeated 38 times,
a `NO_MATCH`-vs-`REVIEW` definition question (17), and parse edge cases (3).

**The one row worth reading closely is `S132`.** `Woodner Apartments Tenant Mgmt`
@ `4801 16th St NW` resolves at MEDIUM to `WOODNER APARTMENTS` @ `3636 16TH ST
NW` — a **different house number**. It is a residential-tenant complaint, which
`ROADMAP.md` item 3 states is out of scope by construction, landing on a
commercial registry row at an address the complainant did not give. Whether that
is a useful lead or a misleading assertion is a real decision, and it is the
only row here that touches the dangerous direction on live-shaped input.

| Group | Rows | What it means |
|---|---:|---|
| D. Expected review, pipeline asserted an entity | 6 | Label says hold for a human; pipeline resolved. The dangerous direction — but see the note under the group. |
| C. Expected a match, pipeline held for review | 6 | Label says resolvable; pipeline held. Conservative direction, costs review effort. |
| A. Right entity, confidence disputed | 38 | **Correct `entity_id`**, different confidence band. A calibration opinion, not a defect. |
| E. NO_MATCH vs REVIEW - definitional | 17 | Business genuinely absent from the registry. Label wants `NO_MATCH`; pipeline emits `REVIEW`. A definition question about what the pipeline *should* say. |
| F. Other | 3 | Everything else. |


---

## D. Expected review, pipeline asserted an entity  (6 rows)

These are constructed names — a real tenant's distinctive token with a generic descriptor swapped in. The distinctive token *and* the address both match exactly, so HIGH is defensible; the label's position is that a differing trade descriptor should force a human look inside a 245-tenant tower. **This is the real question the file raises.**

| id | entered name | entered address | label | pipeline | pipeline resolved to |
|---|---|---|---|---|---|
| S1013 | Velora Consulting Group | 1629 K St NW | REVIEW | HIGH | `B3b25cdcf3fb6` Velora Care Inc @ 1629 K ST NW |
| S1014 | MIK Consulting Group | 1629 K St NW | REVIEW | HIGH | `B78a8dc858c3f` MIK Healthcare Solutions @ 1629 K ST NW |
| S1015 | JAS Consulting Group | 1629 K St NW | REVIEW | HIGH | `B4bafb33a0ceb` JAS & JU HEALTHCARE SERVICES @ 1629 K ST NW |
| S1017 | Jayines Consulting Group | 1629 K St NW | REVIEW | HIGH | `Be4ea26bb0322` Jayines Air Duct Cleaning @ 1629 K ST NW |
| S1025 | EXCELLENT Associates | 80 M St SE | REVIEW | HIGH | `B4a424a09bc82` EXCELLENT COMMUNITY SERVICES, INC. @ 80 M ST SE STE 02-224 |
| S1026 | AIRTOWER Associates | 80 M St SE | REVIEW | HIGH | `B8cd2708b1e47` AIRTOWER NETWORKS @ 80 M ST SE |

---

## C. Expected a match, pipeline held for review  (6 rows)

| id | entered name | entered address | label | pipeline | pipeline resolved to |
|---|---|---|---|---|---|
| S1055 | Ad Modum Solutions LLC | 2321 4TH St.REET NE | MEDIUM → Ad Modum Solutions LLC | REVIEW | — |
| S1056 | ADP Group, Inc. | 4917 AMES St.REET NE | MEDIUM → ADP Group, Inc. | REVIEW | — |
| S1057 | ADSWAILES, LLC dba A&A Premium Paint Distributors, LLC | 5661 3RD St.REET NE | MEDIUM → ADSWAILES, LLC dba A&A Premium Paint Distributors, LLC | REVIEW | — |
| S1058 | Alpha Power and Alarm Company | 530 EDGEWOOD St.REET NE | MEDIUM → Alpha Power and Alarm Company | REVIEW | — |
| S121 | Chevy Chase Distributor, LLC | 0 SE | HIGH → Chevy Chase Distributor, LLC | REVIEW | — |
| S124 | PERFECT MATCH HEALTH SERVICES | 0 SE | HIGH → PERFECT MATCH HEALTH SERVICES | REVIEW | — |

---

## A. Right entity, confidence disputed  (38 rows)

Almost all of these are one editorial decision repeated: the file treats `1629 K Street Northwest` (spelled-out, which the pipeline canonicalizes correctly) as deserving a demotion from HIGH. **Ruling on the principle settles the whole group.**

| id | entered name | entered address | label | pipeline | pipeline resolved to |
|---|---|---|---|---|---|
| S1007 | JGLC | 1629 K Street Northwest Suite 400 | MEDIUM → JGLC | HIGH | `Bb33215600e4c` JGLC @ 1629 K ST NW |
| S1008 | ASTIR LIFEPATH LLC | 1629 K Street Northwest Suite 400 | MEDIUM → ASTIR LIFEPATH LLC | HIGH | `B7c948962055d` ASTIR LIFEPATH LLC @ 1629 K ST NW |
| S1009 | TESSERACT RESEARCH CENTER, INC. | 1629 K Street Northwest Suite 400 | MEDIUM → TESSERACT RESEARCH CENTER, INC. | HIGH | `Bcc3aee48edd9` TESSERACT RESEARCH CENTER, INC. @ 1629 K ST NW STE 300 |
| S1010 | CREEKSIDE CARING PROFESSIONAL INC | 1629 K Street Northwest Suite 400 | MEDIUM → CREEKSIDE CARING PROFESSIONAL INC | HIGH | `Bd2297ad117d3` CREEKSIDE CARING PROFESSIONAL INC @ 1629 K ST NW |
| S1011 | George's Healthcare | 1629 K Street Northwest Suite 400 | MEDIUM → George's Healthcare | HIGH | `B35690a81d01a` George's Healthcare @ 1629 K ST NW |
| S1012 | MQCC Bungay International | 1629 K Street Northwest Suite 400 | MEDIUM → MQCC Bungay International | HIGH | `B2b272933c87d` MQCC Bungay International @ 1629 K ST NW |
| S1023 | groundswell, inc. | 80 M Street Southeast | MEDIUM → Groundswell, Inc. | HIGH | `Bb7bdbac9a02f` Groundswell, Inc. @ 80 M ST SE |
| S1024 | answer title & escrow llc. | 80 M Street Southeast | MEDIUM → ANSWER TITLE & ESCROW LLC. | HIGH | `Be6bb4a854020` ANSWER TITLE & ESCROW LLC. @ 80 M ST SE |
| S1029 | WOODBRIDGE PROPERTIES DEVELOPMENT L.L.C. | 1140 3rd Street Northeast | MEDIUM → WOODBRIDGE PROPERTIES DEVELOPMENT L.L.C. | HIGH | `Bf018511bf775` WOODBRIDGE PROPERTIES DEVELOPMENT L.L.C. @ 1140 3RD ST NE |
| S1030 | HSS Enterprises | 1140 3rd Street Northeast | MEDIUM → HSS Enterprises | HIGH | `B65002ac2fbe9` HSS Enterprises @ 1140 3RD ST NE |
| S1035 | Accurate Conceptions, LLC | 19 O StreetREET SW | MEDIUM → Accurate Conceptions, LLC | HIGH | `De242adfde6f1` Accurate Conceptions, LLC @ 19 O STREET SW |
| S1036 | Area Probe, LLC | 800 4TH StreetREET SW | MEDIUM → Area Probe, LLC | HIGH | `Ddd16edacaf45` Area Probe, LLC @ 800 4TH STREET SW |
| S1037 | Armada Construction LLC | 53 DANBURY StreetREET SW | MEDIUM → Armada Construction LLC | HIGH | `Dcb62d6c5ad44` Armada Construction LLC @ 53 DANBURY STREET SW |
| S1038 | ALLN1 Proservices, LLC | 3988 2ND StreetREET SW | MEDIUM → ALLN1 Proservices, LLC | HIGH | `D543973122a4b` ALLN1 Proservices, LLC @ 3988 2ND STREET SW |
| S1045 | AgroCulture | 5125 QUEEN'S STROLL PLACE SE | MEDIUM → AgroCulture | HIGH | `D1feacd686298` AgroCulture @ 5125 QUEEN'S STROLL PLACE SE |
| S1046 | 3109, LLC | 3109 MARTIN LUTHER KING JR AvenueNUE SE | MEDIUM → 3109, LLC | HIGH | `D5839d6e9dc98` 3109, LLC @ 3109 MARTIN LUTHER KING JR AVENUE SE |
| S1047 | 360West Management Group | 600 HOWARD ROAD SE | MEDIUM → 360West Management Group | HIGH | `D78cbb6b6c70c` 360West Management Group @ 600 HOWARD ROAD SE |
| S1048 | 404 LLC | 404 KENTUCKY AvenueNUE SE | MEDIUM → 404 LLC | HIGH | `Dbcb10b979380` 404 LLC @ 404 KENTUCKY AVENUE SE |
| S1064 | Bridging Technologies LLC | 300 NEW JERSEY AVENUE Northwest | MEDIUM → Bridging Technologies LLC | HIGH | `Dcb9bec97b2b2` Bridging Technologies LLC @ 300 NEW JERSEY AVENUE NW |
| S1065 | Briscoe & Woods Services | 1725 I STREET Northwest | MEDIUM → Briscoe & Woods Services | HIGH | `D5e58adf0bcb3` Briscoe & Woods Services @ 1725 I STREET NW |
| S1066 | Azierta LLC | 2201 WISCONSIN AVENUE Northwest | MEDIUM → Azierta LLC | HIGH | `Dc8cb414f5341` Azierta LLC @ 2201 WISCONSIN AVENUE NW |
| S1075 | the huephoria with mb | 4738 TILDEN ST NW | MEDIUM → Huephoria with MB | HIGH | `Bc290a6386903` Huephoria with MB @ 4738 TILDEN ST NW |
| S1076 | the xiphos solutions | 1050 CONNECTICUT AVE NW | MEDIUM → XIPHOS SOLUTIONS | HIGH | `Bb1b664f23ac6` XIPHOS SOLUTIONS @ 1050 CONNECTICUT AVE NW |
| S1077 | the das ethiopian cusine | 1201 28TH ST NW | MEDIUM → DAS ETHIOPIAN CUSINE | HIGH | `B1bfe4b174b6c` DAS ETHIOPIAN CUSINE @ 1201 28TH ST NW |
| S1078 | the mauricio's photos | 3415 HOLMEAD PL NW UNIT B | MEDIUM → Mauricio's Photos | HIGH | `B7fd41226eb7c` Mauricio's Photos @ 3415 HOLMEAD PL NW UNIT B |
| S1079 | the kfcvf photography | 2218 1ST ST NW 1 | MEDIUM → KFCVF Photography | HIGH | `Bb7cdeed6dade` KFCVF Photography @ 2218 1ST ST NW 1 |
| S1080 | the taqueria xochi yard | 300 Tingey ST SE STE 170 | MEDIUM → Taqueria Xochi Yard | HIGH | `B366211a751c1` Taqueria Xochi Yard @ 300 Tingey ST SE STE 170 |
| S1081 | the afro-american historical and genealogical society, | 1717 N ST NW STE 1 | MEDIUM → AFRO-AMERICAN HISTORICAL AND GENEALOGICAL SOCIETY, | HIGH | `Be2a938b99a83` AFRO-AMERICAN HISTORICAL AND GENEALOGICAL SOCIETY, @ 1717 N ST NW STE 1 |
| S1082 | the charmthai | 2514 L ST NW | MEDIUM → CHARMTHAI | HIGH | `Bc712c175b3f7` CHARMTHAI @ 2514 L ST NW |
| S1083 | the dba afro foods kitchen llc | 2000 5TH ST NE | MEDIUM → DBA AFRO FOODS KITCHEN LLC | HIGH | `B40e7985c1d72` DBA AFRO FOODS KITCHEN LLC @ 2000 5TH ST NE |
| S1084 | the phone repair tech | 1796 COLUMBIA RD NW | MEDIUM → Phone Repair Tech | HIGH | `Ba32c1b3434db` Phone Repair Tech @ 1796 COLUMBIA RD NW |
| S099 | Tatte Bakery & Cafe | 1835 COLUMBIA RD NW | MEDIUM → Tatte Bakery & Cafe | HIGH | `Bbf99712c1c8b` Tatte Bakery & Cafe @ 1835 COLUMBIA RD NW |
| S100 | CVS/PHARMACY #2104 | 5013 CONNECTICUT Avenue NW 23062A | MEDIUM → CVS/PHARMACY #2104 | HIGH | `Bc21643d5557e` CVS/PHARMACY #2104 @ 5013 CONNECTICUT AVE NW 23062A |
| S101 | DOS Dunkin | 2201 C Street NW | MEDIUM → DOS Dunkin | HIGH | `B2074f4f122a4` DOS Dunkin @ 2201 C ST NW |
| S102 | Starbucks Coffee | 1000 H Street NW | MEDIUM → Starbucks Coffee | HIGH | `Bfd243913708d` Starbucks Coffee @ 1000 H ST NW |
| S103 | GIANT FOOD #378 | 1345 PARK RD NW | MEDIUM → GIANT FOOD #378 | HIGH | `Bcb0245d10507` GIANT FOOD #378 @ 1345 PARK RD NW |
| S104 | GIANT OF MARYLAND LLC | 4303 CONNECTICUT Avenue NW | MEDIUM → GIANT OF MARYLAND LLC | HIGH | `B450f612daa65` GIANT OF MARYLAND LLC @ 4303 CONNECTICUT AVE NW |
| S105 | Safeway #2737 | 490 L Street NW MCU | MEDIUM → Safeway #2737 | HIGH | `Beb6975b71ded` Safeway #2737 @ 490 L ST NW MCU |

---

## E. NO_MATCH vs REVIEW - definitional  (17 rows)

| id | entered name | entered address | label | pipeline | pipeline resolved to |
|---|---|---|---|---|---|
| S131 | Park Crest Apartments LLC | 2075 Park Rd NW Apt 402 | NO_MATCH | REVIEW | — |
| S133 | Colchester Residential Leasing | 1435 N St NW Unit 12 | NO_MATCH | REVIEW | — |
| S134 | Unlicensed Private Landlord Rental | 1200 Florida Ave NE Apt 3 | NO_MATCH | REVIEW | — |
| S135 | Capitol Hill Residential Flat 301 | 300 Constitution Ave NE | NO_MATCH | REVIEW | — |
| S136 | Columbia Heights Tenant Property | 1400 Irving St NW Apt 501 | NO_MATCH | REVIEW | — |
| S137 | Dupont Circle Apartment Rentals | 1500 20th St NW Unit 4B | NO_MATCH | REVIEW | — |
| S138 | Anacostia Residential Housing LLC | 2100 Martin Luther King Jr Ave SE | NO_MATCH | REVIEW | — |
| S139 | Fairfax Towing & Recovery Inc | 8400 Lee Hwy, Fairfax VA | NO_MATCH | REVIEW | — |
| S140 | Arlington Law Associates PC | 2111 Wilson Blvd, Arlington VA | NO_MATCH | REVIEW | — |
| S141 | Alexandria Seafood Market | 100 King St, Alexandria VA | NO_MATCH | REVIEW | — |
| S142 | McLean Financial Advisory LLC | 1400 Old Chain Bridge Rd, McLean VA | NO_MATCH | REVIEW | — |
| S143 | Silver Spring Auto Body Shop | 8120 Georgia Ave, Silver Spring MD | NO_MATCH | REVIEW | — |
| S144 | Bethesda Bagels MD Branch | 4819 Bethesda Ave, Bethesda MD | NO_MATCH | REVIEW | — |
| S145 | Chevy Chase Legal Partners | 5400 Wisconsin Ave, Chevy Chase MD | NO_MATCH | REVIEW | — |
| S146 | Hyattsville Automotive Services | 3500 East West Hwy, Hyattsville MD | NO_MATCH | REVIEW | — |
| S147 | asdfkjh qwerty enterprise | 9999 Unknown Blvd NW | NO_MATCH | REVIEW | — |
| S149 | Random Internet Online Seller | Online Purchase / No Physical Premise | NO_MATCH | REVIEW | — |

---

## F. Other  (3 rows)

| id | entered name | entered address | label | pipeline | pipeline resolved to |
|---|---|---|---|---|---|
| S1086 | HI | Columbia Heights / Adams Morgan | REVIEW | NO_MATCH | — |
| S1088 | ETHIOPIAN | Columbia Heights / Adams Morgan | REVIEW | NO_MATCH | — |
| S132 | Woodner Apartments Tenant Mgmt | 4801 16th St NW | NO_MATCH | MEDIUM | `Bef91ed1ab626` WOODNER APARTMENTS @ 3636 16TH ST NW |

---

## Before any of this is adopted

1. **The file cannot be scored as it stands.** It ships `case_id, entered_name, expected_confidence, category`; `scripts/eval_against_labels.py` and `data/synthetic/EVAL_CSV_SPEC.md` both require `complaint_id, entered_business_name, expected_outcome, test_category`. The scorer raises `KeyError`. Every number in this packet came from a rename shim.
2. **It sits in a protected path.** Committing it needs `OAG_EVAL_EDIT_AUTHORISED=1` and a Rule 5 block header, whatever the labels end up saying.
3. **All 150 `expected_entity_id` values were checked against the registry — 0 invented IDs.** That part of `EVAL_CSV_SPEC.md` was honoured.
