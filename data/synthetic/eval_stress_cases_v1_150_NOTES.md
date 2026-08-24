# Evaluation Dataset Notes: `eval_stress_cases_v1_150.csv`

> **Correction header — added 2026-08-24 when this file was committed. Read this
> before anything below it.**
>
> This is the **design document** the stress set was built from. Its design axes
> are sound and still govern; **several of its stated numbers are stale and are
> known to be wrong.** Do not quote a figure from this file without checking it
> against `docs/tasks/STRESS_SET_DECISIONS.md`.
>
> - **Band counts.** This file plans 49 HIGH / 42 MEDIUM / 39 REVIEW / 20 NO_MATCH.
>   The set as labelled and reviewed is **88 HIGH / 2 MEDIUM / 39 REVIEW / 21 NO_MATCH**.
>   MEDIUM is reachable by only three narrow routes in this pipeline, so the
>   42-row MEDIUM quota manufactured rows demanding a verdict the design does not
>   produce. **The MEDIUM collapse is a finding about the pipeline, not damage to
>   the set. Do not pad it back up.** (`STRESS_SET_DECISIONS.md` §1.)
> - **"Tier C" is not this set's name.** `EVAL.md:101` already defines Tier C as
>   the *Effort* metric. Call it "the stress set."
> - **Case-id ranges.** The category table below shows a clean `S1001–S1150`. The
>   real ids are `S1001…S1098` then `S099…S150`, with `S121–S130` out of order.
>   Renumbering is deferred and must carry a `source_case_id` column.
> - **Density figures.** The "245 / 52 / 49" counts in §1 are a third counting
>   method, not the two used in analysis (exact address-string equality, and the
>   range-aware `find_colocated_businesses` count: 179/281 at 1629 K ST NW,
>   45/71 at 80 M ST SE, 46/73 at 1140 3RD ST NE). State which method you mean
>   whenever you quote a density number.
> - **Six category names were renamed** because they named a confidence band
>   (e.g. `geographic_sw_medium`) while holding rows of another. No category
>   names a band any more.
>
> What this file remains authoritative for: the **anchor-monoculture diagnosis**,
> the **design axes**, and the **natural-language confidence definitions in §2**,
> which are the arbiter when a label is disputed.

**Dataset Classification:** Tier C Out-of-Distribution (OOD) Stress Suite  
**Total Rows:** 150 labeled complaint cases  
**Date Created:** August 24, 2026  
**Reference Registry Anchor:** All `expected_entity_id` values are verified against `data/reference/dc_businesses.csv`.

---

## 1. Executive Purpose & Design Principles

This evaluation suite was constructed to eliminate the historical anchor monoculture (where 65% of test rows tested only 12 brand names) and directly evaluate the pipeline across:
1. **High-Density Commercial Towers:** 30 rows covering 1629 K St NW (245 businesses), 80 M St SE (52 businesses), 1140 3rd St NE (49 businesses), and 1050 Connecticut Ave NW.
2. **Equal 4-Quadrant Balance:** Balanced representation across Northwest (NW), Northeast (NE), Southeast (SE), and Southwest (SW).
3. **Multilingual & Minority-Owned DC Storefronts:** 24 rows covering Hispanic/Latino, Ethiopian/Amharic, and regional minority-owned businesses across Wards 1, 4, 7, and 8.
4. **Franchise & Retail Chains:** 30 rows testing distinct branches with exact addresses (HIGH), minor address errors (MEDIUM), and bare unnumbered complaints across multiple wards (REVIEW).
5. **Same-Premise Dual Licenses:** 10 rows testing distinct entity attribution vs ambiguous trade ties at co-located addresses.
6. **True Negative Invariants:** 20 rows of residential rental housing CTR complaints, Maryland/Virginia out-of-district entries, and unlocated web vendors that must land on `NO_MATCH`.

---

## 2. Confidence Criteria in Natural Language

The expected outcomes in this dataset follow the strict legal and technical definitions established in OAG governance:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ NATURAL LANGUAGE CONFIDENCE DEFINITIONS                                                │
├───────────────────┬────────────┬───────────────────────────────────────────────────────┤
│ Expected Outcome  │ Row Count  │ Exact Definition & Human Landing Process              │
├───────────────────┼────────────┼───────────────────────────────────────────────────────┤
│ 🟢 HIGH Match     │ 49 rows    │ • Distinctive or exact business name + exact physical │
│                   │ (32.7%)    │   address pointing unmistakably to ONE registry entity│
│                   │            │ • An OAG investigator would approve this immediately  │
│                   │            │   without checking maps or reviewing alternatives.    │
├───────────────────┼────────────┼───────────────────────────────────────────────────────┤
│ 🟡 MEDIUM Match   │ 42 rows    │ • Distinctive name + minor address imperfection (e.g. │
│                   │ (28.0%)    │   street type typo, corridor interval, noise token).  │
│                   │            │ • Plausible and correct, but flagged to show partial  │
│                   │            │   spatial inference or external API corroboration.    │
├───────────────────┼────────────┼───────────────────────────────────────────────────────┤
│ 🟠 REVIEW Queue   │ 39 rows    │ • Genuine ambiguity that algorithms must NOT guess    │
│                   │ (26.0%)    │   (e.g. unnumbered multi-storefront chain across DC,  │
│                   │            │   or generic name in a 245-tenant commercial tower).  │
│                   │            │ • expected_entity_id is BLANK (""); held for human.   │
├───────────────────┼────────────┼───────────────────────────────────────────────────────┤
│ 🔴 NO_MATCH       │ 20 rows    │ • The entity does NOT exist in the DC business        │
│                   │ (13.3%)    │   registry (e.g. residential rental housing CTR       │
│                   │            │   complaint, Maryland/Virginia out-of-district, junk) │
│                   │            │ • expected_entity_id is BLANK (""); rejected cleanly. │
└───────────────────┴────────────┴───────────────────────────────────────────────────────┘
```

---

## 3. Category Breakdown & Row Ranges

| Category ID | Row Range | Total Rows | Target Behavior & Expected Outcome |
|---|---|---|---|
| `commercial_tower_distinctive_high` | S1001–S1006 | 6 | Distinctive corporate tenant at 1629 K St NW $\rightarrow$ `HIGH` |
| `commercial_tower_minor_noise_medium` | S1007–S1012 | 6 | Minor suite/street noise at 1629 K St NW $\rightarrow$ `MEDIUM` |
| `commercial_tower_dense_ambiguous_review` | S1013–S1018 | 6 | Generic token at 245-tenant tower $\rightarrow$ `REVIEW` |
| `commercial_tower_se_high` | S1019–S1022 | 4 | Distinctive tenant at 80 M St SE $\rightarrow$ `HIGH` |
| `commercial_tower_se_medium` | S1023–S1024 | 2 | Minor casing/abbreviation at 80 M St SE $\rightarrow$ `MEDIUM` |
| `commercial_tower_se_review` | S1025–S1026 | 2 | Generic token at 80 M St SE $\rightarrow$ `REVIEW` |
| `commercial_tower_ne_high` | S1027–S1028 | 2 | Distinctive tenant at 1140 3rd St NE $\rightarrow$ `HIGH` |
| `commercial_tower_ne_medium` | S1029–S1030 | 2 | Minor abbreviation at 1140 3rd St NE $\rightarrow$ `MEDIUM` |
| `geographic_sw_high` | S1031–S1034 | 4 | Southwest DC storefront $\rightarrow$ `HIGH` |
| `geographic_sw_medium` | S1035–S1038 | 4 | Southwest DC with street typo $\rightarrow$ `MEDIUM` |
| `geographic_sw_review` | S1039–S1040 | 2 | Southwest DC bare name without address $\rightarrow$ `REVIEW` |
| `geographic_se_high` | S1041–S1044 | 4 | Southeast DC storefront $\rightarrow$ `HIGH` |
| `geographic_se_medium` | S1045–S1048 | 4 | Southeast DC with avenue typo $\rightarrow$ `MEDIUM` |
| `geographic_se_review` | S1049–S1050 | 2 | Southeast DC bare name $\rightarrow$ `REVIEW` |
| `geographic_ne_high` | S1051–S1054 | 4 | Northeast DC storefront $\rightarrow$ `HIGH` |
| `geographic_ne_medium` | S1055–S1058 | 4 | Northeast DC with punctuation $\rightarrow$ `MEDIUM` |
| `geographic_ne_review` | S1059–S1060 | 2 | Northeast DC bare name $\rightarrow$ `REVIEW` |
| `geographic_nw_high` | S1061–S1063 | 3 | Northwest DC storefront $\rightarrow$ `HIGH` |
| `geographic_nw_medium` | S1064–S1066 | 3 | Northwest DC with spelled quadrant $\rightarrow$ `MEDIUM` |
| `multilingual_minority_high` | S1067–S1074 | 8 | Distinctive Hispanic/Ethiopian/Asian storefront $\rightarrow$ `HIGH` |
| `multilingual_minority_medium` | S1075–S1084 | 10 | Conversational minority storefront $\rightarrow$ `MEDIUM` |
| `multilingual_minority_review` | S1085–S1090 | 6 | Bare ethnic word with neighborhood name $\rightarrow$ `REVIEW` |
| `chain_exact_address_high` | S1091–S1098 | 8 | Exact chain branch address $\rightarrow$ `HIGH` |
| `chain_minor_address_typo_medium` | S1099–S1105 | 7 | Chain branch with minor address typo $\rightarrow$ `MEDIUM` |
| `chain_bare_brand_no_address_review` | S1106–S1120 | 15 | Bare brand (CVS, Starbucks, Tatte) no address $\rightarrow$ `REVIEW` |
| `dual_license_distinct_high` | S1121–S1126 | 6 | Exact name at shared address premise $\rightarrow$ `HIGH` |
| `dual_license_ambiguous_tie_review` | S1127–S1130 | 4 | Generic name matching both shared tenants $\rightarrow$ `REVIEW` |
| `no_match_residential_rental_housing` | S1131–S1138 | 8 | CTR residential rental apartment complaints $\rightarrow$ `NO_MATCH` |
| `no_match_out_of_district` | S1139–S1146 | 8 | Virginia and Maryland businesses $\rightarrow$ `NO_MATCH` |
| `no_match_gibberish_and_web` | S1147–S1150 | 4 | Unlocated web merchants and gibberish $\rightarrow$ `NO_MATCH` |
