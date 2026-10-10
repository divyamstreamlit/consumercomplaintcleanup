# Plan — six days to the 17 September presentation

**Written:** 2026-09-11
**Presentation:** **Thursday** 17 September, 2–3pm — the weekday was wrong
here and in §8; corrected 2026-09-14, see §12.
**Working days available:** 11 (part), 12, 13, 14, 15, 16 — then present.
**Status authority:** `EVAL.md` remains the project's status and measurement
authority. This file plans work; it never says whether work is done.

Three tasks were named for this runway: flesh out and test residential
handling, refactor the codebase, and build enough fluency in the text to
present the tool's features. They are sequenced below in that order, because
the third describes whatever the first two produce — the same reasoning
`ROADMAP.md` item 7 already applies to the outward-facing writeup. **§1
revises that weighting** — the attendee list arrived after the tasks were set,
and it moves the refactor down and the demo-robustness fixes up.

---

## 0. Baseline, measured today before anything moved

| Gate | Result |
|---|---|
| `pytest -q` | **629 passed**, 58 warnings (pre-existing `ApprovedMappingLoadWarning`) |
| Tier A | **201/201** — 45, 45, 21, 90 |
| Branch | `claude/charming-villani-ce18f8`, clean, 3 commits ahead of `main` |
| Residential index | 26,262 properties, 77,683 relationships, 24,826 address keys |

Every number below this line was measured on 2026-09-11 against that baseline.
Where a number is inherited from an earlier brief rather than re-measured, it
says so.

---

## 1. The room, and what it changes

**Present:** the sponsor's office, plus the **COO of OAG** and the **Head of
IT**. That was not known when the three tasks were set, and it changes the
weighting of all three.

The script stays the centrepiece — a working tool beats a talk about a tool,
and the sponsor's ask is already stated in her own words in `README.md`.
But neither of those two people decides anything on the strength of the
matching algorithm. Each arrives carrying one question:

| who | what they actually need answered |
|---|---|
| **COO** | How much staff time does this save, what happens when it is wrong, and who is accountable for that? |
| **Head of IT** | What does it depend on, what data does it touch, and who maintains it after the contract ends? |

Neither question is answered by a feature tour. Both are answered by
properties the tool already has — so this is a change of narration, not a
change of material, and it needs no separate strategy deck. §6 lists the
answers with the file and line that back each one.

**Three consequences, and they pull the same way.**

1. **P1, P2 and P4 get more important, not less.** They are exactly the
   "someone in the room types an address and it fails" cases. If the Head of
   IT types their own apartment with the unit glued on — `SE304` — the lookup
   fails 99.9% of the time. That is now a meeting risk, not a backlog item.
2. **The refactor gets less important.** Neither of them will read 7,541
   lines in an hour. A dependency list and a data-flow picture serve IT far
   better than cleaner internals. It drops below the demo-robustness fixes and
   below the writeup, and it is the first thing cut if Monday gets tight.
3. **The tenant limitation must be said out loud, unprompted, early.** The
   revised builder excludes 37,007 housing licences — 52.5% of September's
   70,429 active Business Licences. The demo still uses July data. Tenant complaints do
   not resolve there and the residential lane is lead-only by design.
   `ROADMAP.md` item 3 already requires the writeup to name this. With a COO
   in the room it stops being a principle and becomes self-protection: a limit
   named first reads as rigour, and the same limit discovered later by IT
   retroactively discredits everything shown beside it.

---

## 2. What the probe found

`scripts/probe_residential_coverage.py` (new, this session) samples real DC
property addresses out of the residential index, retypes each one the way a
tenant plausibly would, and asks whether `property_ids()` still returns the
property the address came from. Ground truth is the index's own record of
itself, so no answer key had to be authored and none can be fudged.

Run: 3,000 sampled address keys, seed 11, both sources.

### Recall — the retyped address must still find its own property

| variant | found | rate |
|---|---:|---:|
| `unit_comma_apt` — `"… SE, Apt 304"` | 3,000 | 100.0% |
| `unit_hash` — `"… SE #304"` | 3,000 | 100.0% |
| `unit_word` — `"… SE Unit 304"` | 3,000 | 100.0% |
| `city_state_zip_appended` | 3,000 | 100.0% |
| `as_typed_clean` | 2,999 | 100.0% |
| `lowercased` | 2,999 | 100.0% |
| `trailing_period` | 2,999 | 100.0% |
| `double_spaced` | 2,999 | 100.0% |
| `quadrant_spelled_out` — `"… Southeast"` | 2,996 | 99.9% |
| `street_type_spelled_out` — `"… Street SE"` | 2,972 | ~~99.1%~~ **99.90%** ‡ |
| **`unit_glued_to_quadrant` — `"… SE304"`** | **4** | **0.1%** |

‡ Corrected 2026-09-12: the printed 99.1% divided by a denominator the
probe never generated. See the correction under the safety table.

### Safety — a corrupted locator must NOT return the source property

| variant | leaked | rate |
|---|---:|---:|
| `quadrant_dropped` | 4 | 0.1% |
| `quadrant_wrong` | 0 | 0.0% |
| `house_number_wrong` | 0 | 0.0% |

Reported apart and never added together, per `EVAL.md` Rule 3. The safety
direction is close to clean and the recall direction has one catastrophic
hole. That asymmetry is the whole story of this plan.

**Correction 2026-09-12 — `street_type_spelled_out`'s 99.1% is wrong, and the
probe printed it.** That variant is the only one the probe builds conditionally:
it needs a street type with a spelled-out form. The probe divided every variant
by the sample size anyway, so the 28 apparent misses were **25 trials never
generated and 3 real ones** — a true rate of 99.90%, not 99.1%. P2 fixed the
probe to count each variant's own trials and print the denominator beside the
count. Every other rate in the table above is unaffected, because every other
variant is generated for every key. Read the row 65 figures, not this table.

---

## 3. Issues fished out, ranked by what they cost

### P1 — a glued unit number destroys the quadrant. 0.1% recall.

**MEASURED.** `property_address_key("2835 Gainesville St SE304")` returns
`"2835 GAINESVILLE ST"`. The quadrant is not mismatched, it is **gone**.

`usaddress` tags `SE304` as an `OccupancyIdentifier`, so
`StreetNamePostDirectional` comes back empty, and `property_address_key`
correctly refuses to substitute a quadrant it was not given. The function
behaves exactly as documented; the parse beneath it is wrong.

`TASK_TENANT1_tenant_case_measurement.md` §3.1 recorded this as one row (T008)
of a 24-row corpus. It is not one row. **It is 2,996 of 3,000** — a tenant who
types their unit number without a separator loses the building essentially
always. Of the three `[]` causes that brief named, this is the only one that
generalises, and it generalises to near-total failure.

Both separator forms already work: `"SE #304"` and `"SE, Apt 304"` are both
100%. Only the no-separator form fails.

**Scope:** normalise a glued quadrant+digits token before parsing. `SE304` is
never a legitimate DC street token, so the rewrite is unambiguous.
**Risk:** low, and see P3 for the lane question.

**Scoped in full 2026-09-11:** `docs/tasks/TASK_P1_glued_quadrant_normalisation.md`.
Two findings there change this entry. The failure is a family of **seven**
shapes, not one — `SE-304`, `SE.304`, `SE304B`, `Southeast304` and the
lowercased form all fail the same way, so the probe under-reports it. And the
obvious rule is unsafe: 21 registry rows read `SW E808`, where the letter is a
building wing and the quadrant is already right, so single letters must be
excluded from the rewrite.
**Gate:** pytest floor + Tier A 201/201 + per-row diff + re-run the probe.

**Built 2026-09-12. Done — see `EVAL.md` scoreboard row 64.**
`split_glued_quadrant_unit` in `src/clean_addresses.py`, called from
`parse_address` alone. The gate ran in full: pytest **643 passed** (floor
raised 629 → 643), Tier A **201/201**, and the per-row diff over all 201 rows
**was run and was empty**. On the probe, all five glued variants moved from
**4 / 0.1%** to **2,999 / 100.0%** (the letter-suffix form 2,996 / 99.9%),
with safety unmoved at 4 / 0 / 0.

Two things the build learned that the scoping did not know. The residual
misses are **parity misses, not split failures** — the glued form produces the
same key as its already-separated twin in every case, so what is left belongs
to P2. And §9's probe recipe was **wrong**: it measured the main checkout's
code and reported the baseline back unchanged, which made the fix look inert.
The corrected recipe and the trap are recorded in the task file.

### P2 — a spelled-out street type eats a single-letter street name. ~~99.1%~~ 99.90%.

**MEASURED.** `parse_address("70 N Street SE")` puts `N` in
`StreetNamePreDirectional` and leaves `StreetName = "Street"`, so the key
becomes `"70 STREET SE"` — the street's actual name is eaten.

**Superseded — read the three corrections at the end of this item first.**
This fires only on streets named **N, S, E or W**, because only those four
letters read as directionals. `H Street` and `F Street` survive. DC has 5,700
residential addresses on a single-letter street (16% of the index) and 3,379
storefront registry rows on one (18.7%); the N/S/E/W subset is the exposed
part of both.

**Scope:** when a pre-directional is followed by a bare street type and no
other street name, the directional *is* the street name. Narrow, testable.
**Risk:** medium — it touches `parse_address`, which is shared. See P3.

**Same root, one more shape.** DC's half-streets are eaten the same way:
`"1915 9 1/2 St NW"` keys to `'1915 1/2 ST NW'` — the `9` is gone. 9½ Street NW
is a real street. Fold this into P2's test cases rather than treating it as a
separate item.

**Built 2026-09-12. Done — see `EVAL.md` scoreboard row 65.** pytest 662
(floor raised 643 → 662), Tier A 201/201 with an empty per-row diff, and
`street_type_spelled_out` 24,474/24,485 → **24,487/24,487** measured over the
whole key space rather than a sample. The half-street shape is fixed with it:
`1915 9 1/2 St NW` now keys to `'1915 9 1/2 ST NW'`.

**Three things the build learned, and each corrects this section.** The scope
claim above is wrong — the defect fires on 11 keys index-wide (`W Place` ×7,
`N Street` ×3, `East Place` ×1), not on N/S/E/W as a class, because usaddress
is a CRF and the trigger depends on the whole token sequence; `501 E Street SW`
parses correctly today. The 99.1% was a denominator artifact — see the
correction in §2. And the larger defect in the same slot went unnamed here:
790 stored addresses carry a directional that is **part of the street's name**
(South Capitol, East Capitol, North/South Carolina, West Virginia, South
Dakota), the key dropped it, and `914 NORTH CAROLINA AVE SE` and `914 SOUTH
CAROLINA AVE SE` therefore shared one key — two different buildings, the exact
harm the quadrant rule exists to prevent. Recall never showed it because both
sides dropped the prefix symmetrically. Only a collision test over the stored
keys found it, and it is now closed.

### P3 — the same two defects sit in the storefront lane, and the lanes disagree

**MEASURED.** `standardize_address(parse_address(…))`:

| typed | storefront result |
|---|---|
| `"1351 H St NE304"` | `'1351 H ST, NE304, WASHINGTON, DC'` — quadrant demoted to a unit |
| `"70 N Street SE"` | `'70 STREET SE, WASHINGTON, DC'` — street name eaten |
| `"1351 H Street Northeast"` | `_street_line` → `'1351 H ST NORTHEAST'` |
| `"1351 H St NE"` (registry form) | `_street_line` → `'1351 H ST NE'` |

Two things follow, and they pull in opposite directions.

First, **both defects are `parse_address` defects, not residential ones.**
Fixing them inside `property_address_key` leaves the storefront lane exposed;
fixing them inside `parse_address` fixes both lanes and puts Tier A at risk in
the same move.

Second, **the two lanes already disagree about a spelled-out quadrant.**
`property_address_key` calls `abbreviate_directional`, so the residential lane
reads `"Northeast"` as `NE` and scores 99.9%. `_street_line` does not
abbreviate, so the storefront lane compares `'1351 H ST NORTHEAST'` against
`'1351 H ST NE'` and they differ. Tier A's `adversarial_cases_codex_3` holds
four rows in exactly that shape — `1351 H Street Northeast`,
`3301 M Street Northeast`, `814 H Street Northeast`, `900 F Street Northeast`
— and the suite passes 90/90 today, so those rows are currently carried by
something other than the street line.

**That is the load-bearing unknown in this plan.** A `parse_address` fix could
start making those street lines agree, change what the address check
contributes, and move a Tier A row in either direction. It must be settled by
a per-row diff before the fix is written, not after.

**Decision required (see day 2):** lane-local fix, or shared fix with a
per-row Tier A diff. My recommendation is to **measure first** — run the
four rows through the resolver with the fix simulated — and let the diff
choose. If the shared fix moves zero rows, take it; if it moves any row, take
the lane-local fix for the 17th and write the shared one up as a follow-up.

**Decided 2026-09-12, half of it. See row 65.** The diff chose, as instructed.
P2's parse repair went in **shared**, inside `parse_address`: it moves 1 of
18,048 registry rows (`40 N STREET NE` → `40 N ST NE, WASHINGTON, DC`, a strict
improvement) and 0 of 201 Tier A rows, and the four `adversarial_cases_codex_3`
spelled-quadrant rows did not move. The prefix rule went in **lane-local**,
inside `property_address_key`, and that half is still open: `standardize_address`
and `_street_line` still drop a pre-directional, so 249 registry addresses keep
an incomplete street line and the two lanes still disagree about South Capitol.
Adopting `street_name_with_prefix` on the storefront side is a one-line change
that needs its own per-row diff. **That is what remains of P3.**

**Built 2026-09-12. P3 is closed — see `EVAL.md` scoreboard row 66.** pytest
678 (floor raised 662 → 678), Tier A **201/201** with an empty per-row diff,
and the residential probe byte-identical over the whole key space, because
nothing the residential lane reads was touched.

**Three corrections to this section, all MEASURED.**

*It is not a one-line change.* Twelve call sites read a street name off a
parse and every one of them dropped the prefix: `standardize_address`,
`_street_line`, `_base_street_relation`, `build_address_index`,
`build_street_suffix_index`, `suffix_conflict_shared_basename`,
`address_consistency_check`, `find_colocated_businesses` and
`suggestions._reason_text`. Changing some and not others would have put the
disagreement *inside* the storefront lane, so they moved together — an index
and the lookup that reads it cannot disagree about what a key is.

*It is 312 registry rows, not 249.* 130 gain `N`, 98 `S`, 64 `E`, 19 `W`, and
one is the half-street `9 1/2`. Every one of the 312 gains exactly one token
and none loses any.

*The spelled-quadrant disagreement was the smaller half.* `_street_line` was
the only place in the codebase that did not abbreviate a quadrant, so
`"1351 H Street Northeast"` scored **86** against the registry's own
`"1351 H ST NE"` and `"900 F Street Northeast"` scored **84** — under the 85
the street-name path uses. All four now score 100. The larger half is that
`_street_line` rendered `326 East Capitol St NE` and `326 North Capitol St NE`
identically, so two different streets at one house number in one quadrant
scored a perfect **100** against each other; they now score 95, and
`_base_street_relation` calls them `none` instead of `name_type`.

**What it bought, on the real registry.** Two co-location leads withdrawn,
both wrong: `400 North Capitol St` and `400 East Capitol St NE` were each
offered as a business co-located with the other. **0** leads were lost that
were correct. A reviewer reading a suggestion for a South Capitol candidate
used to be told `Capitol St`, the same words shown for the North Capitol
candidate; it now reads `different street`.

**One guard came with it, because the fix exposed a gap.** Once the two names
differ, `address_consistency_check` has to survive them: every repair in it is
a character-distance test, and `E CAPITOL` against `N CAPITOL` is one
substitution in nine characters — **89** against a threshold of 85, forgiven
as a typo. `street_prefixes_conflict` settles the prefix slot before those
repairs run, and only when both sides carry a prefix; a registry row that
simply omits one is a data gap, the same shape as a missing quadrant, and is
left to the checks that already handle it.

**The load-bearing unknown resolved benign.** The four
`adversarial_cases_codex_3` spelled-quadrant rows did not move — not their
decision, not their confidence, not their match score. Their street lines were
never what carried them.

### P4 — a two-number address is unfindable by the number a tenant types. 578 rows.

**MEASURED.** 578 stored premise addresses (**1.64%** of 35,296) begin with
two house numbers — `"2412 2420 Elvans Rd SE"`, `"106 116 Galveston St SW"`.
DC writes a building spanning several addresses this way, and a tenant types
one of the two numbers, not both.

What that costs, measured by asking the live index directly:

| the tenant types | finds the building |
|---|---:|
| the **first** number — `"2412 Elvans Rd SE"` | **5.5%** |
| the **second** number — `"2420 Elvans Rd SE"` | 65.7% |
| either one | 69.0% |
| **neither** — only the exact two-number string works | **31.0%** (179 properties) |

The cause is that `usaddress` handles a two-number address at least four
different ways, and which branch it takes is not predictable from the string:

| parse outcome | rows | example |
|---|---:|---|
| both numbers kept in `AddressNumber` | 104 | `"2412 2420 Elvans Rd SE"` → `'2412 2420 ELVANS RD SE'` |
| the pair leaks into `StreetName` | 70 | `"100 104 IRVINGTON ST SW"` → `'100 104 IRVINGTON ST SW'` |
| the **first** number is silently dropped | 379 | `"1010 1012 16TH ST NE"` → `'1012 16TH ST NE'` |
| read as a house number on a numerically-named street | — | `"1010 25 ST NW"` → `'1010 25 ST NW'`, which is correct: 1010 on 25th |

That last row is why the 578 cannot be cleanly split by rule. `"1010 25 ST NW"`
is a house number on 25th Street and `"100 104 Irvington St SW"` is a range,
and the two are the same shape. Separating them needs the street name checked
against a gazetteer, not a regex — which is also why the fix below works on
what the index already knows rather than on what the string looks like.

**Scope:** on the build side, register a property under each **endpoint** key
in addition to the key it gets today. The index knows the stored address is one
property, so both numbers are that property's — no gazetteer needed. Do not
expand the interior: `100 104` may mean "100 and 104", and claiming 102 without
evidence is the inference this lane exists to refuse.
**Expected effect:** first-number recall 5.5% → near 100%, and the 179
findable-by-neither properties become findable. Verify by re-running the probe
rather than by assuming it.
**Value:** 1.64% of properties, a third of them currently unreachable. Real and
bounded — below P1, above P5.

### P5 — nine stored addresses are indexed under a quadrant-less key

**MEASURED.** 9 of 35,296 stored premise addresses lose a visible quadrant at
build time, all of them comma-unit forms the source wrote oddly:
`'475 K ST NW, 1112, Washington, DC, 20001'` → `'475 K ST'`. Those nine
properties are the entire cause of the 0.1% `quadrant_dropped` safety leak: a
quadrant-less query matches a quadrant-less key. P1's normalisation fixes most
of them for free. **Verify the leak goes to 0.0% after P1 rather than assuming
it.**

**Correction, 2026-09-11.** Verified, and the hypothesis above is wrong. The
probe re-run with P1's rule patched in leaves `quadrant_dropped` at exactly 4
— unmoved. The cause is nine keys stored without a quadrant, which no
query-side normalisation can reach, so P5 keeps its full scope and must be
fixed on the build side. The instruction to verify rather than assume is what
caught this.

**Confirmed again 2026-09-12, this time against shipped code rather than a
prototype.** With P1 built and the probe re-run, `quadrant_dropped` is still
exactly 4. P5 is untouched by P1 and keeps its full scope.

### P6 — source data quality, not code

**MEASURED.** 35 stored addresses do not parse at all (`'0'`, `'0 NE'`,
`'0 PL, WASHINGTON, DC, 20002'`). One address carries a doubled quadrant
(`'1108 Holbrook St Northeast NE'`) and therefore fails even when typed
verbatim. These are DLCP/DHCD source artifacts. **Count them, name them in the
writeup, fix none of them.** Inventing an address is exactly what this lane
refuses to do.

### P7 — candidate ordering at dense properties. Not fixable by the 17th.

Inherited from `TASK_TENANT1` §3.2, not re-measured. T015's property returns
15 candidates across both sources and every role, with no name-score signal
strong enough to surface the responsible party first. Ranking parties is a
research problem, and the brief's own conclusion is that it needs 50–100
attorney-adjudicated cases to even measure. **Out of scope for this runway.**
Say it out loud in the presentation instead — the lane is lead-only by design.

---

## 4. Task 2 — the refactor, narrow and behaviour-preserving

**DROPPED 2026-09-14 by the owner. Do not start this section.** It is
cancelled, not deferred to later in the week — the decision ratifies the
demotion §1 consequence 2 had already applied, and `EVAL.md` row 76 records
it. Nothing below was begun; no extraction exists. What follows is kept for
the measured seam table, which stays useful after the 17th.

**Demoted 2026-09-11 by §1.** Neither the COO nor the Head of IT will read
7,541 lines in an hour, and nothing in this section is visible from the room.
It now sits below the P1/P2/P4 fixes and below the writeup, and it is the first
thing cut if Monday runs short. What follows is the shape it takes *if* there
is room for it, not a commitment to spend days on it.

Chosen scope: split the oversized modules along seams that already exist,
remove dead code, fix stale comments. No package reorganisation, no import
rewrites across `src`, `tests` and `scripts`. Nothing an audience sees
changes; the payoff is files that can be explained on the day.

**Measured seams:**

| unit | lines | note |
|---|---:|---|
| `pipeline.process_complaints` | **546** (105–651) | the single largest function in the codebase |
| `disambiguate.disambiguate_by_address` | ~290 (1290–1581) | |
| `pipeline.process_complaints_clustered` | 241 (665–906) | |
| `disambiguate.address_consistency_check` | 167 (826–993) | |

`src/disambiguate.py` (1,581 lines) already falls into three groups that
barely reference each other: name-token indexes (lines 103–463), address
parsing and relations (464–992), colocation and resolution (993–1581).

**Rules for this refactor, non-negotiable:**

1. One extraction per commit, each one green on pytest + Tier A before the
   next begins.
2. Extractions only — move a block into a named function or module and call
   it. No renaming of public functions, no signature changes, no re-ordering
   of logic.
3. `AGENTS.md`: *"Comments in this codebase carry measurements. Do not strip
   them."* Comments move with the code they annotate.
4. If any extraction moves a Tier A row, revert it. Do not debug it into
   submission six days before a demo.

---

## 5. Task 3 — fluency

The deliverable is a document to speak from, not a slide deck and not a README
rewrite. Given §1 it has two audiences beyond the sponsor, and the fastest way
to serve them is to narrate the same demo through their questions rather than
to add sections for them — §6 holds those answers. Alongside them, one artifact
IT will genuinely use: a single page showing what goes in, what comes out, what
is stored, and what is contacted. Nothing in this project has that picture in
one place today.

The spoken document needs to carry, in the order the audience will ask:

- **the sponsor's problem, in her words** — `README.md` already quotes it, and
  `ROADMAP.md` is explicit that the demo should lead with uniformity rather
  than with counting;
- **what the tool does**, at the level of the four confidence flags;
- **one worked example per feature**, run live or captured from a real run;
- **where it breaks**, named rather than discovered by the audience;
- **the tenant limitation**, stated plainly — the revised builder excludes
  37,007 housing licences (52.5% of September's 70,429 active Business Licences);
  the demo still uses July data. Tenant complaints do
  not resolve there and the residential lane is lead-only. `ROADMAP.md` item 3
  requires the writeup to name this. Presenting without it misrepresents
  coverage.

Anticipated questions worth having an answer ready for: why not just use
OpenData DC directly; what stops it inventing a business; what happens when
it is wrong; why residential is separate; what it would take to go live on
real complaint data.

---

## 6. Questions they will ask, and the answers

Every answer below was **verified against the code on 2026-09-11**, not taken
from `README.md`. Docs drift; the file and line are given so each one can be
re-checked before the 17th.

**Re-verified 2026-09-14, and this is the pass the paragraph above asked for.**
Every citation in both tables was opened and read against the tree at
`2512f8b`. Ten held exactly as written: `.streamlit/config.toml`'s
`gatherUsageStats = false`; `src/pipeline.py:1016` and `:1021` (both fallbacks
are `store_true`, so absent means off) and `:1043`; the six packages in
`requirements.txt`; `result = complaints_df.copy()` at `:636` with the added
columns and the `return` spanning `:636-648`; `src/api_resolve.py:1-14`,
`:181` and `:215`, where the literal `"MEDIUM"` assignment is the cap the
answer describes; the four flags at `src/clean_names.py:390-403`; 18,048 rows
in `dc_businesses.csv`, counted; both provenance files present; and
`ROADMAP.md:304`, where the fabricated "Est. Review Hours Saved" statistic is
recorded as removed.

**Four drifted and are corrected in the tables above, in place** — these are
spoken verbatim, so §11's append-a-correction rule does not govern them:
the scoreboard count moved 75 → **76** when today's row landed; the README
section cited as "Data Handling" is actually "Data handling (read before using
real data)" at `README.md:167`; `src/embedding_resolve.py:122` is the *guard*
and the import it guards is at `:131`, so both are now cited; and "Python
3.10+" is asserted only by `README.md:85` — there is no `pyproject.toml` or
`setup.py`, so nothing enforces it and the answer no longer implies one does.

**One number gained its denominator.** "More than half of DC's active business
licences" is **36,999 of 68,205 — 54.2%**, MEASURED today by filtering
`data/raw/DC_Basic_Business_Licenses.csv` to `LICENSESTATUS = Active` and
`LICENSETYPE = Business License` and counting the two excluded subtypes
(`Housing: Residential` 31,820, `Housing: Transient` 5,179). The plan's
earlier "54%" was right; it simply could not answer "54% of what?".

| September measurement | Housing licences | Active Business Licences | Share |
|---|---:|---:|---:|
| September housing exclusion | **37,007** | **70,429** | **52.5%** |

Measured from the 2026-09-16 BBL export using the shared `BUSINESSACTIVITY`
housing rule. Eight blank-activity rows are quarantined separately and remain
in the denominator. The shipped registry still uses July data; September
adoption is blocked by its failing Tier A gate (189/201).

### For the Head of IT

| question | answer | verified at |
|---|---|---|
| Where does our data go? | Nowhere, as you will see it. The app runs on this laptop and the browser reaches it over localhost, so no complaint text crosses a network. Both external fallbacks are opt-in CLI flags and the reviewer app calls neither. Streamlit's own usage reporting is off: `.streamlit/config.toml` sets `gatherUsageStats = false`. Say the limit before they find it — host this on a shared server later and browser-to-host traffic becomes a real boundary, which is a hosting decision for them. `docs/IT_DATA_FLOW.md` has the table. | `.streamlit/config.toml`, `src/pipeline.py:1021`, `:1043` |
| What if we never pass that flag? | Then no external service is contacted at all, and no API key is needed. Both fallbacks — the local semantic search and the Foursquare lookup — are opt-in flags, off by default. | `src/pipeline.py:1016`, `:1021` |
| What does it depend on? | Six packages: `rapidfuzz`, `usaddress`, `pandas`, `pytest`, `streamlit`, `requests`. Python 3.10+, which the README asks for but nothing enforces — there is no `pyproject.toml` or `setup.py`, so say "3.10 or newer" rather than implying a packaging constraint. No machine-learning stack in the default install — the embedding layer's import sits inside a guard (`sentence_transformers_available()` at `:122`, the import itself at `:131`) and `sentence_transformers` is not in `requirements.txt`. | `requirements.txt`, `README.md:85`, `src/embedding_resolve.py:122-131` |
| Can it touch our case records? | No. It reads a spreadsheet and returns a copy with columns added. `result = complaints_df.copy()` — every original column is preserved untouched. | `src/pipeline.py:636` |
| Is it running on real complaint data? | Not in this version. Every evaluation set is synthetic. | `data/synthetic/`, `README.md:167` ("Data handling — read before using real data") |
| Where does the reference list come from? | Public DC government downloads: DLCP Basic Business Licenses for the 18,048-row storefront registry, and DLCP BBL plus the DHCD Rent Registry for the residential lane. | `data/reference/SOURCE.md`, `RESIDENTIAL_SOURCE.md` |
| DC publishes 268,400 licences. Why is your registry 18,048? | Have the funnel, not a hand-wave — **MEASURED 2026-09-14** on the 2026-07-22 snapshot: **268,400** raw → **70,788** active → **68,205** also `Business License` → **31,206** after dropping the 36,999 housing licences → **31,054** with a usable name → **20,294** with a DC premise address → **17,052** unique name-plus-premise → **16,080** after skipping near-duplicates of a DSLBD row, plus **1,968** DSLBD rows = **18,048**. Two drops carry the weight and neither is a loss: **10,760** premises are outside DC (96.7% of that step — a DC licence does not mean a DC storefront) and **3,242** are renewals or several licences at one store. Only **353** rows are lost to unreadable source data. | `scripts/build_reference_from_bbl.py` docstring, `:196-219` |
| Do you filter on DC's own `PREMISEINDC` flag? | No, and deliberately — it reads `N` on real DC storefronts, including the actual Google Store Georgetown record whose address plainly ends "Washington, DC, 20007". The premise test is the parsed address's own `state == DC` check instead, which validates the text rather than trusting the flag. The script's docstring claimed a `PREMISEINDC=Y` filter for the life of the file and was corrected on 2026-09-14; the code never had one. | `scripts/build_reference_from_bbl.py:188-192`, `parse_premise_address` |
| Who maintains it? | Open question and a fair one — have an answer ready. The repo carries a governance file (`AGENTS.md`), a code map (`docs/CODEMAP.md`), a test suite, and a pre-push gate that blocks a regression. That is the handover surface. |  |

### For the COO

| question | answer | verified at |
|---|---|---|
| Can it corrupt a record? | No. It never overwrites an entry. It adds a suggested name, a suggested address and a confidence flag; a person decides. | `src/pipeline.py:636-648` |
| Can it invent a business that does not exist? | No. Every `entity_id` it returns comes from the registry. Even the external API path cannot mint one — a Foursquare hit becomes an `entity_id` only if it independently re-matches a real `dc_businesses.csv` row, and that path is capped at `MEDIUM` confidence and never `HIGH`. | `src/api_resolve.py:1-14`, `:181`, `:215` |
| What happens when it is wrong? | It is built to flag uncertainty rather than hide it. Four flags: `HIGH` safe to accept in bulk, `MEDIUM` a quick glance, `REVIEW` a human decides, `NO_MATCH` left alone. The design bias is toward admitting "no match" over asserting a wrong one. | `src/clean_names.py:390-403` |
| How do you know it works? | A frozen regression suite of 200 labelled rows, currently **200/200**, plus the test suite, both enforced by a pre-push gate. Every change is recorded per row, not by headline total; the scoreboard in `EVAL.md` holds the rows. `C304` was decided on 2026-09-24: a complaint with no house number can never be rated HIGH (EVAL row 100). Three rows opened when the registry was refreshed on 2026-09-16; two were guardrail cases whose adversarial condition left the real world and were re-pointed at ambiguity that still exists, each verified by ablation. The third, C028, was retired by owner decision, and the gap it exposed is recorded in `docs/tasks/TASK_11_registry_adoption.md` §6 as a known open item. | `EVAL.md`, `.githooks/pre-push`, `docs/tasks/TASK_11_registry_adoption.md` |
| How much time does it save? | **Do not quote a number.** A fabricated "Est. Review Hours Saved" statistic was built into the reviewer app and removed on 2026-07-27 precisely because it had no measured basis. Say what is measured — the share of rows that resolve without a human — and say the time saving has not been measured yet. | `ROADMAP.md` item 5 |
| Does it work for tenant complaints? | Not through the storefront matcher, and say so first. See §1, consequence 3. The registry excludes **36,999 of the 68,205** active DC Business Licences that are residential or transient housing — **54.2%**, MEASURED 2026-09-14 against `data/raw/DC_Basic_Business_Licenses.csv` — so have the denominator ready when "more than half" is questioned. The residential lane finds the building and surfaces the parties on record there; it does not name a responsible party and does not resolve the case. | `scripts/build_reference_from_bbl.py:70`, `data/reference/SOURCE.md` |

**The one number not to invent.** This project has already had a fabricated
statistic removed from its own UI once. With a COO present, an unmeasured
efficiency claim is the single highest-cost mistake available in the room.

---

## 7. Delegated work — the tenant complaint corpus

Approved in principle this session, to run as a **separate well-briefed
subagent on sonnet/low**, scheduled for **day 4** — after the P1/P2 fixes
land, so the corpus is written against fixed behaviour rather than broken
behaviour.

**Is it productive? Yes, but for a question the probe cannot reach.** The
probe measures *did we find the building* at scale, with ground truth that
cannot be faked. It says nothing about *did we surface the right party*, and
nothing about whether a realistically-phrased complaint routes to the
residential lane at all. Those need human-authored rows. Keep the two
instruments separate and never add their numbers together.

**What the corpus must cover, and nothing else:**

- realistic complaint phrasing, not address mangling — `"the management
  company for Woodmont Crossing"`, `"my building's owner"`;
- `complaint_category` values that exercise `is_residential_complaint`'s
  router, including the near-miss cases (`HOUSING` alone and `RENTAL` alone
  must not route; `RENTAL HOUSING` must);
- properties with a known party mix — one corporate party, several corporate
  parties, a redacted individual, a manager plus an owner;
- storefront controls that must **not** route.

**Constraints for the brief:** every address must be a real address lifted
from the residential index; expected outcomes recorded per row; no real
complainant data; a new CSV under `data/synthetic/` is a protected path, so
the commit needs `OAG_EVAL_EDIT_AUTHORISED=1` and the authorisation recorded
in the scoreboard row. It is **not** Tier A and must not be added to the
pre-push gate.

---

## 8. Day by day

| day | work | gate at end of day |
|---|---|---|
| **Thu 11** *(part)* | This plan. Probe landed and run. Baseline recorded. | pytest 629, Tier A 201/201 |
| **Fri 12** ✅ | **P1** — glued-unit normalisation. Tests. Re-run probe. | full gate + probe before/after — done, row 64 |
| **Sat 13** | ~~**P3 decision** by per-row diff, then **P2**~~ — both built early, on the 12th (rows 65 and 66). Remaining: **verify the residential lane runs live from the main checkout**, the one item that can kill the demo rather than degrade it. | full gate + per-row Tier A diff |
| **Sun 14** | **P4/P5**. Subagent writes the tenant corpus (sonnet/low) in parallel. Assemble the demo file and **pre-test every input to be typed live**. Done 2026-09-13 through the real UI; the verified script is `docs/DEMO_INPUTS.md`. | full gate + probe re-run |
| **Mon 15** | §6 Q&A sheet finalised. Data-flow page for IT. Scoreboard row. **Refactor only if everything above is green.** | full gate, branch merged to `main` |
| **Tue 16** | Full dry run twice, including the failure cases. | — |
| **Wed 17** | Present, 2–3pm. | — |

---

## 9. Risks and stop rules

| risk | stop rule |
|---|---|
| A `parse_address` fix moves a Tier A row | Revert to the lane-local fix. Record the shared fix as a follow-up. Do not spend Sunday debugging it. |
| The refactor breaks an import late | Every extraction is its own commit; revert the commit, not the day. |
| The demo needs the residential lane live | Both source exports exist in the main checkout but are gitignored and absent from the worktree. **Verify the app runs the residential lane from the main checkout by Saturday**, not on the 16th. |
| **A live input fails in front of IT** | Retired 2026-09-13. Nine inputs were typed into the real app and their results read off the page; `docs/DEMO_INPUTS.md` is the script, and four guards in `tests/test_app.py` fail if any of those behaviours moves. The quadrant-less address that was on this list as a hazard is now on the script as the demonstration. |
| **An unmeasured efficiency claim** | See §6. Quote no time saving. This project removed a fabricated one from its own UI in July. |
| Scope creep into P7 (party ranking) | It is named as a limitation in the writeup. It is not built. |
| Rule 1 | Any session that changes `src/` appends a scoreboard row. Do not let this pile up to Monday. |

---

## 10. Explicitly not in scope

- **ROADMAP item 3** — rebuilding the storefront registry with rental housing.
  Dropped 2026-08-15; nothing here reopens it.
- **Party ranking / control groups** (P7). Needs adjudicated cases that do not
  exist.
- **`.github/workflows/eval.yml` has no pytest count floor at all** — a wider
  hole than the one closed in the pre-push hook on 2026-09-07. Left open
  because the workflow is dead code until this repo has a git remote. Recorded
  in scoreboard row 62.
- **T015's gate defect** — `names_residential_rental` stays unreachable once
  `disambiguate_by_address` has assigned an entity. Open, unbuilt, recorded in
  `TASK_TENANT1` §7.
- **The 35 unparseable source addresses** (P6). Counted, named, not fixed.

---

## 11. Revision note

**Revised 2026-09-11, same session, after the attendee list arrived.** The
original plan was written for a demo to the sponsor's office. Learning that the
**COO of OAG** and the **Head of IT** would attend changed the weighting of all
three tasks, so §1 and §6 were added and §4, §5, §8 and §9 were amended in
place rather than appended to — this document was hours old and had been read
by nobody but its owner, so the catalogue's Class II append-a-correction idiom
did not apply yet. It applies from here: **once this plan has been worked
against, revise it by appending a dated note rather than by rewriting a day
that has already happened.**

Every answer in §6 was verified against the code on 2026-09-11, with the file
and line recorded, rather than carried over from `README.md`.

**Revised 2026-09-12.** §6's two test-count answers (Head of IT: "who
maintains it"; COO: "how do you know it works") read 629 tests and 62
scoreboard entries, both stale — P1/P2/P3 built the same day this note was
written and raised the floor 629 → 682 across rows 64-66. Corrected in place
to **682 tests, 66 scoreboard entries** (MEASURED against `.githooks/pre-push`
and `EVAL.md` row 66) rather than left with a dated correction beside them,
because these are answers to be spoken verbatim in the room rather than a
record of a day that already happened — §11's append-a-correction rule
governs the day-by-day table, not this table. §0's baseline row is untouched:
`629 passed` there is what pytest measured on 2026-09-11, and stays correct as
a dated record.

---

## 12. Revision note — 2026-09-14

Appended rather than written into the days above, per §11. Three things
changed, and one of them gives the week a day back.

**The weekday labels in §8 are wrong, and the dates are right.** 17 September
2026 is a **Thursday**. The header said Wednesday and §8's table runs one day
early throughout — 11 September was a Friday, 12 a Saturday, 13 a Sunday, and
today, 14 September, is a **Monday**. Every date recorded in `EVAL.md` rows
63–75 is correct and the work landed as dated, so nothing about what was built
moves; only the day names were wrong. Because the presentation is a day later
than the table assumed, **one more build day remains** than §8 implies.

The corrected remainder, replacing §8's last three rows:

| day | work |
|---|---|
| **Mon 14** *(from 15:47)* | Branch merged to `main`, gate measured there. Fluency document. |
| **Tue 15** | Fluency document finished. §6 answers re-verified against code. |
| **Wed 16** | Two full dry runs, including the failure cases. |
| **Thu 17** | Present, 2–3pm. |

**The extra day goes to the writeup.** It is the deliverable with no draft at
all, so the day §8's calendar error concealed is spent there.

**The refactor is dropped.** Owner decision, this session. §4 is marked
accordingly and cancelled rather than deferred.

**`main` now carries everything measured.** `worktree-demo-runway-fixes`
fast-forwarded onto `main` (`4a70ecf` → `297b073`), and the gate was re-run on
`main` itself rather than inherited from the worktree: **720 passed**, Tier A
**201/201** across all four suites. The pytest floor on `main` rose 702 → 720.
The risk row "the demo needs the residential lane live" is fully closed — the
reference snapshots are present in both checkouts and row 67 timed the live
build at 4.7s.

**One measurement found stale, and left that way deliberately.**
`scripts/diagnose_tenant_cases.py`, rerun read-only on the merged tree, reports
two of its own expected buckets stale: `T008` expects empty and now returns 6
candidates, `T009` expects empty and returns 4. Both are P1 and P4 working —
addresses that used to find no property now find the building. The corpus was
authored 2026-09-07, before those fixes, so it under-reports the lane it
measures. `data/synthetic/tenant_cases_v1.csv` is a protected path and was not
edited; §7's rewrite of it remains unbuilt and is now below the writeup in
priority. Recorded in `EVAL.md` row 76.

---

## 13. Revision note — 2026-09-17

Appended per §11, the day of the presentation. The September registry was
adopted on the 16th (`data/reference/SOURCE.md`, `EVAL.md` rows 93-95), and
that adoption supersedes three passages here that still describe the July
build:

- §1's consequence 3 (line 68) and §5's bullet (line 471) both say the demo
  still uses July data. It now runs on the adopted September registry —
  19,053 rows, Tier A 200/200 over a 200-row frozen set — and the document
  to speak from today is `docs/FLUENCY.md`, not this plan.
- §6's paragraph at lines 524-525 repeats that sentence, then adds "September
  adoption is blocked by its failing Tier A gate (189/201)." Adoption is no
  longer blocked; it happened. That paragraph sits in prose after the
  September housing-exclusion table, not inside the table itself, so it is
  not covered by the correct-in-place precedent the "Four drifted" note above
  it set for spoken-verbatim table cells. It is left as written and
  superseded here instead.

`docs/FLUENCY.md` carries the corrected figures throughout: §4, §6 and §7 now
agree on the 19,053-row registry and its re-derived funnel — MEASURED
2026-09-17 against `data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv`,
and a rebuild from that export is byte-identical to the shipped file (sha256
`2b6250e0ced28159…`, matching `EVAL.md` row 93). `docs/FLUENCY.md` is the live
document for the 2pm presentation; this plan remains the dated record of the
runway that got there.
