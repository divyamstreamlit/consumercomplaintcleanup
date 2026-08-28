# Adjudication — the 26 duplicate-registry-identity groups

Companion to the read-only duplicate-registry-identity audit of 2026-08-28
(§4b, §7) and to **`EVAL.md` scoreboard row 47**, which records the eval run
behind the nine approvals applied here. Written 2026-08-28 against HEAD
`4c86125`.

**That audit was a terminal-only read-only session and was never written to a
file.** Its section numbers (§4b, §6, §7, §8) resolve only against this
document and scoreboard row 47; do not go looking for `AUDIT_*.md`. Every audit
finding this document depends on has been re-measured here and is marked.

## What the 26 are

The registry (`data/reference/dc_businesses.csv`, 18,048 rows) contains the
same real business filed twice under two different `entity_id`s. Key B — same
`normalize_name(registered_name)`, same canonical street/type/quadrant,
overlapping house-number range — finds **28 such groups (56 rows)**, every one
a pair. Two of them are the SPECTRUM MANAGEMENT and TECH ANALYSIS pairs that
sit on frozen Tier B label ids and were handled separately (scoreboard row 45,
the four blanked location labels). **The remaining 26 are these.**

The dominant cause is structural, not data entry: **15 of 26 pair a DSLBD
certification record (`D*` id) with a BBL licence record (`B*` id)** for one
firm. The rest are two BBL rows under different licence categories for one
storefront (Rafael, Gold Coast, Hilton), or outright duplicate BBL filings
(All-Star Towing, MCND Transport).

## What approving one does — and what it measurably costs

An approved group compiles into `data/reference/approved_entity_group_mapping.csv`
and is consumed by `_resolve_tied_via_approved_mapping` (`src/disambiguate.py:1212`).
It fires only when a complaint's address ties several registry candidates **and
every tied candidate is in the mapping**; if any tied candidate is absent, it
declines (fail-closed). So an approval can only collapse a tie between exactly
the two rows it names.

**MEASURED:** adding all 26 to the mapping moves **0 of 486 rows** across the
eight-corpus ablation population and **0 of 1,605 rows** on Tier B. No
correct→wrong transition, no metric movement in either direction. The value of
adjudicating is the standing precedent and a cleaner registry, not a score.

**That zero is "reachable but not exercised by these corpora", not "dead".**
Feeding each approved group's own registered name and address through
`process_complaints` under the old and new mapping, **7 of the 9 applied groups
convert `REVIEW` → `HIGH`** with the correct entity id. The two that do not are
the two the audit predicted: F & L Construction never reaches the address-tie
branch at all (audit §8), and Prestige Healthcare is held by the fail-closed
rule because `Be17a7edc627e PRESTIGE COMMUNITY RESOURCES` ties as a non-member.
No corpus row happens to have this shape; real complaint traffic will.

**INFERRED (not measured):** that each pair is one real business. The evidence
is registered name plus street address plus the D/B provenance pattern — not
incorporation records. Where that inference is weak it is flagged below.

### The sibling traps, measured

Four groups sit at addresses that also hold a *differently named* business, and
this document originally claimed the fail-closed rule "declines" for each. That
was read off standardized-address buckets, not run — and a decline has two
readings: a non-member tied and fail-closed held, or the address-tie branch was
never reached at all (the F & L shape). **Measured** by mapping only the pair,
running its own registered identity through `process_complaints`, then adding
the suspected sibling and re-running; a `REVIEW` → `HIGH` flip on the second arm
proves the sibling was the blocker.

| group | sibling | result |
|---|---|---|
| Banneker Communities | `B62a1f14a6b03 BANNEKER VENTURES, LLC.` | ties; fail-closed held |
| Discovery Construction | `Da3aad1f7a210 Career Discovery LLC` | ties; fail-closed held |
| Prestige Healthcare | `Be17a7edc627e PRESTIGE COMMUNITY RESOURCES` | ties; fail-closed held |
| H.E.P. Construction | `B0a59947029e7 HEP DEVELOPMENT LLC` **and** `D4f6da89d6f59 HEP Development` | **two** tied non-members, not one — mapping only the first still declines; mapping both fires |

Two corollaries worth carrying forward, both measured on the H.E.P. case:

- **The tie set is not the exact standardized-address string.** `SUITE 200`,
  `SUITE 201`, `STE 107` and bare no-suite rows tie with one another. Bucket
  equality is the *queue builder's* rule, not the resolver's — do not reason
  about one from the other.
- **The tie set is narrower than the building.** Four of the 21 registry rows
  at 1227 Marion Barry Ave SE, not 21.

## Decisions

25 APPROVE, 1 REJECT.

### Group A — approve, already in the review queue (9)

These have a row in `entity_group_review_queue_20260728.csv`, so they go
through the intended workflow: set `review_status` + `reviewer_notes`, rebuild
the mapping. **Applied** — the nine queue rows are marked APPROVED.

| queue group | pair | why |
|---|---|---|
| `GRPf79839de368e` | F & L Construction — `D0dbf803b1f66` / `B07b834941e9c` @ 1512 Marion Barry Ave SE | DSLBD + BBL for one firm |
| `GRP398855ea267e` | District Supply Procurement — `D1752bcc043f0` / `B1752bcc043f0` @ 2522 Baldwin Cres NE | identical name and address; the two ids differ only in source prefix |
| `GRP8ef6a0fd3dd4` | Prestige Healthcare Resources — `D3614e99b6880` / `B8d1b88163f1f` @ 1418 Marion Barry Ave SE | DSLBD + BBL. `Be17a7edc627e PRESTIGE COMMUNITY RESOURCES` sits at the same address and is **not** a member — the fail-closed rule declines whenever it ties |
| `GRPa34a908c76cf` | Zuri Productions — `Dad8bd8aca2c3` / `B34831e2c6ded` @ 5411 9th St NW Unit 1 | identical address *and* unit; no other entity at the address |
| `GRP8f1dd839aac2` | Rafael Grocery Deli / Grocery/Delil — `B8ce7997bb841` / `Bc908ccca9b09` @ 233 Florida Ave NW | one storefront, two BBL categories (General Sales, Food Establishment); no other entity at the address |
| `GRPbb6b03ee8740` | Gold Coast Café & Mart — `B31ccfa80f196` / `B7599b8d3d8a1` @ 5501 Colorado Ave NW | one storefront, two BBL categories (Pharmacy, Food Establishment); no other entity at the address |
| `GRPc95002168c13` | ALL-STAR TOWING — `B1202672884b7` / `B1202672884b7-2` @ 2405 22nd St NE | identical name, address and licence category — a duplicate filing. See the caveat below |
| `GRP263889a5028e` | MCND Transport — `B13ea9083af71` / `Bd491a8e69932` @ 1231 Good Hope Rd SE | identical name and address |
| `GRP94a727f35c8f` | Hilton Washington DC/National Mall — `Bb119bed65122` / `Bf713623b295b` @ 480 L'Enfant Plz SW | one hotel, two BBL categories (Food Establishment, Public Accommodation) |

**Caveat on All-Star Towing.** `B1202672884b7-2` is not a stable identifier —
the `-2` is `assign_entity_ids` collision handling. A future registry rebuild
that adds another colliding row can hand the base id to the new row and bump
this one. The mapping row is keyed on it, so it would silently stop matching.
This is the same fragility recorded for label row R00839.

### Group B — approve, but **no queue row exists** (16)

The queue builder buckets on the *exact* standardized address; key B is
range-aware and tolerates a suite present on one side only. That is why these
16 were never proposed. They cannot be applied through the builder without
hand-authoring queue rows into a file `docs/CODEMAP.md:160` declares
irreproducible — **so they are adjudicated here and not applied.** See "The
open decision" below.

| pair | address | note |
|---|---|---|
| Banneker Communities — `D3416d58c06b2` / `Bfefcf4313064` | 1227 Marion Barry Ave SE **Ste 107** (both) | `B62a1f14a6b03 BANNEKER VENTURES, LLC.` is at the *same suite*; fail-closed declines whenever it ties, so this approval is a measured no-op |
| Capitol Services Management — `D6c652b0284f8` / `Bdc2a2ef86a7f` | 3200 MLK Jr Ave SE | "3rd Floor" vs none — a floor, not a conflicting suite |
| Discovery Construction — `D5339c1489e42` / `B35c200bff877` | 601 Pennsylvania Ave NW | Ste 900 vs none. `Da3aad1f7a210 Career Discovery LLC` @ 601 Pennsylvania Ave NW #900 is a name-similar co-tenant; **it ties** and fail-closed handles it — measured, see above |
| Enlightened Inc. — `D5aab45de0d6a` / `B5eff0076da90` | 1205 Marion Barry Ave SE | Suite 300 vs none; no other entity at the address |
| Hirpassa Environmental Consulting — `D197e721e5166` / `Be718fc1bbf6f` | 1730 Montello Ave NE | Unit 1 vs none; identical name; no other entity at the address |
| H.E.P. Construction — `Dbbc03abd9b7c` / `B19384c24b901` | 1227 Marion Barry Ave SE | Suite 200 vs none. `B0a59947029e7 HEP DEVELOPMENT LLC` and `D4f6da89d6f59 HEP Development` are separate businesses at the same building; **both tie** and fail-closed declines — measured, see above |
| HealthBest Services — `De1d462cbe25f` / `B9c02780afe71` | 4607 Connecticut Ave NW | `#816` vs `UNIT 816` — the same unit, two renderings |
| National Capitol Strategy Group — `D4a3fae40d507` / `B60670c59971e` | 7059 Blair Rd NW | Ste 203 vs none; eight co-tenants, none name-similar |
| PEER Consultants, P.C. — `D769044d7a40b` / `B449eb9869b04` | 409 12th St SW | Suite 603 vs none |
| Senoda Inc. — `Da16a5658cf6d` / `B07c278289d77` | 1300 Pennsylvania Ave NW | Ste 700 vs none; 26 co-tenants, none name-similar |
| Sylver Rain Consulting — `Daddc606f81ea` / `Bd258aaa107c2` | 2000 Pennsylvania Ave NW | Ste 4009 vs none; 25 co-tenants, none name-similar |
| Roig Communications — `Db604e11212be` / `B2c8910378707` | 1150 Connecticut Ave NW | Suite 611 vs none |
| Good Company Doughnuts & Cafe — `B55e68aa1b40a` / `Bb74e55ef7a45` | 555 Pennsylvania Ave NW | Ste 600 vs none; `B03896d5f6a7a GCO - 555 PENN, LLC` at Ste 600 is a distinct name |
| **Dramatic Solutions** — `D6c547029cd90` / `B57557b4e0ade` | 1112 11th St NW | **suite conflict: `UNIT 2` vs `Suite C2`** |
| **MindFinders** — `D0f43cda281f3` / `B9061e6ebaa48` | 1200 18th St NW | **suite conflict: `550` vs `Suite 700`** |
| **Zane Networks** — `D4d84614314c5` / `Bca0b5627afdf` | 1205 Marion Barry Ave SE | **suite conflict: `M200` vs `STE 204`** |

**On the three suite conflicts.** A suite present on one side only is not a
conflict; two *different* suites named is. For all three, the registry holds
**zero other entities at that address**, so there is no second business the
merge could confuse this one with — a wrong merge here cannot produce a wrong
entity assertion, only a slightly wrong displayed address. Combined with an
identical distinctive registered name on both rows, the likeliest reading is a
relocation within the building recorded at different times by DSLBD and DCRA.
Approved with the conflict recorded. INFERRED, not measured.

### Group C — reject (1)

**DHAKA TECHNOLOGIES — `Bc6f148891841` / `B2f3d1a981a39` @ 1015 15th St NW.**
Three independent problems:

1. **Zip conflict** — 20005 vs 20020. One of the two is wrong and nothing in
   the registry says which.
2. **Suite conflict** — `STE 600` vs none, on top of the zip conflict.
3. **A third entity is excluded from the pair.** `D91c0031a2dc5 Dhaka
   Technologies Limited Company` sits at 1015 15th Street NW. Approving the
   two-member group asserts that two of the three Dhaka rows are one business
   and the third is not — a claim the registry does not support.

The correct unit of work is a three-way review against the DSLBD and DCRA
source records, not a pair merge. **REJECTED as a pair.** Approving it would
be a measured no-op anyway: the third row ties and fail-closed declines.

## Written down, not fixed

1. **The queue's canonical choice prefers the wrong record for three groups.**
   `GRP398855ea267e` proposes `D1752bcc043f0` (a DSLBD *certification* record)
   as canonical over the BBL licence row. For an office handling complaints
   against licensed businesses, the BBL row is the more useful assertion.
   `proposed_canonical_entity_id` is a builder-generated column, not a review
   column, so it was left alone.
2. **The queue builder's address bucket is exact-standardized.** Making it
   range-aware would propose the 16 Group B pairs on its own, which is the
   principled fix for the split below — and a larger change than this task.
3. **Duplicate suggestions are indistinguishable in the reviewer panel.** On
   the four blanked rows both duplicate registrations appear as SUGG 1 and
   SUGG 2 with the same displayed name, the same displayed address, and a
   byte-identical reason string. The field that separates them — registry
   `business_type` — is not shown. `src/suggestions.py`.
4. **A name-only entry returns an empty suggestion panel** (audit §6 arm B,
   56/56 empty). Maximum reviewer effort, zero assistance.
5. **The 168-group unreviewed backlog** in the review queue is untouched — 183
   rows: 11 APPROVED, 4 REJECTED, 168 blank after this change (it was 177 blank
   before). The 26 here are a different population that only partly overlaps it.

## The open decision

The 9 in Group A are applied. The **16 in Group B have no mechanism** that does
not either hand-write rows into an irreproducible file or rebuild the queue
generator. That choice is the project owner's:

- **(i) Stop here.** Group A is applied; Group B stands as a written
  adjudication for whenever the queue is next regenerated.
- **(ii) Hand-author 16 queue rows** carrying these decisions. Fastest, but the
  queue becomes a hybrid the builder can never reproduce.
- **(iii) Make `build_entity_group_review_queue.py` range-aware** and generate a
  new dated queue that proposes all 26, carrying the existing decisions
  forward. Principled, and a separate task.
