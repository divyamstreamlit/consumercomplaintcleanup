# Plan — six days to the 17 September presentation

**Written:** 2026-09-11
**Presentation:** Wednesday 17 September, 2–3pm
**Working days available:** 11 (part), 12, 13, 14, 15, 16 — then present.
**Status authority:** `EVAL.md` remains the project's status and measurement
authority. This file plans work; it never says whether work is done.

Three tasks were named for this runway: flesh out and test residential
handling, refactor the codebase, and build enough fluency in the text to
present the tool's features. They are sequenced below in that order, because
the third describes whatever the first two produce — the same reasoning
`ROADMAP.md` item 7 already applies to the outward-facing writeup.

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

## 1. What the probe found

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
| `street_type_spelled_out` — `"… Street SE"` | 2,972 | 99.1% |
| **`unit_glued_to_quadrant` — `"… SE304"`** | **4** | **0.1%** |

### Safety — a corrupted locator must NOT return the source property

| variant | leaked | rate |
|---|---:|---:|
| `quadrant_dropped` | 4 | 0.1% |
| `quadrant_wrong` | 0 | 0.0% |
| `house_number_wrong` | 0 | 0.0% |

Reported apart and never added together, per `EVAL.md` Rule 3. The safety
direction is close to clean and the recall direction has one catastrophic
hole. That asymmetry is the whole story of this plan.

---

## 2. Issues fished out, ranked by what they cost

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
**Gate:** pytest floor + Tier A 201/201 + per-row diff + re-run the probe.

### P2 — a spelled-out street type eats a single-letter street name. 99.1%.

**MEASURED.** `parse_address("70 N Street SE")` puts `N` in
`StreetNamePreDirectional` and leaves `StreetName = "Street"`, so the key
becomes `"70 STREET SE"` — the street's actual name is eaten.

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

## 3. Task 2 — the refactor, narrow and behaviour-preserving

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

## 4. Task 3 — fluency

The deliverable is a document to speak from, not a slide deck and not a README
rewrite. It needs to carry, in the order the audience will ask:

- **the sponsor's problem, in her words** — `README.md` already quotes it, and
  `ROADMAP.md` is explicit that the demo should lead with uniformity rather
  than with counting;
- **what the tool does**, at the level of the four confidence flags;
- **one worked example per feature**, run live or captured from a real run;
- **where it breaks**, named rather than discovered by the audience;
- **the tenant limitation**, stated plainly — the storefront registry excludes
  36,999 residential and transient housing licences, so tenant complaints do
  not resolve there and the residential lane is lead-only. `ROADMAP.md` item 3
  requires the writeup to name this. Presenting without it misrepresents
  coverage.

Anticipated questions worth having an answer ready for: why not just use
OpenData DC directly; what stops it inventing a business; what happens when
it is wrong; why residential is separate; what it would take to go live on
real complaint data.

---

## 5. Delegated work — the tenant complaint corpus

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

## 6. Day by day

| day | work | gate at end of day |
|---|---|---|
| **Thu 11** *(part)* | This plan. Probe landed and run. Baseline recorded. | pytest 629, Tier A 201/201 |
| **Fri 12** | **P1** — glued-unit normalisation. Tests. Re-run probe. | full gate + probe before/after |
| **Sat 13** | **P3 decision** by per-row diff, then **P2**. Then **P4/P5** if the day holds. | full gate + per-row Tier A diff |
| **Sun 14** | Subagent writes the tenant corpus (sonnet/low). In parallel: **refactor 1**, extract from `process_complaints`. | full gate per extraction |
| **Mon 15** | **Refactor 2**, `disambiguate.py` split. Scoreboard row. **Code freeze 18:00.** | full gate, branch merged to `main` |
| **Tue 16** | Presentation material only. Dry run end to end on a real file. | no code changes |
| **Wed 17** | Present, 2–3pm. | — |

**The code freeze on Monday is the most important line in this table.**
Everything after it is rehearsal. A fix that is not green by Monday evening
does not go in — it goes in the writeup as a known gap, which is a position
this project is comfortable taking and has taken before.

---

## 7. Risks and stop rules

| risk | stop rule |
|---|---|
| A `parse_address` fix moves a Tier A row | Revert to the lane-local fix. Record the shared fix as a follow-up. Do not spend Sunday debugging it. |
| The refactor breaks an import late | Every extraction is its own commit; revert the commit, not the day. |
| The demo needs the residential lane live | Both source exports exist in the main checkout but are gitignored and absent from the worktree. **Verify the app runs the residential lane from the main checkout by Saturday**, not on the 16th. |
| Scope creep into P7 (party ranking) | It is named as a limitation in the writeup. It is not built. |
| Rule 1 | Any session that changes `src/` appends a scoreboard row. Do not let this pile up to Monday. |

---

## 8. Explicitly not in scope

- **ROADMAP item 3** — rebuilding the storefront registry with rental housing.
  Dropped 2026-08-15; nothing here reopens it.
- **Party ranking / control groups** (P7). Needs adjudicated cases that do not
  exist.
- **`.github/workflows/eval.yml` has no pytest count floor at all** — a wider
  hole than the one closed in the pre-push hook on 2026-09-07. Left open
  because the workflow is dead code until this repo has a git remote. Recorded
  in scoreboard row 60.
- **T015's gate defect** — `names_residential_rental` stays unreachable once
  `disambiguate_by_address` has assigned an entity. Open, unbuilt, recorded in
  `TASK_TENANT1` §7.
- **The 35 unparseable source addresses** (P6). Counted, named, not fixed.
