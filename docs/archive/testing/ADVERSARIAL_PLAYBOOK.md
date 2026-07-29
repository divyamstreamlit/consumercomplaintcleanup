# Adversarial Playbook — Trying to Break the Matcher

*When to read: this is your main guide. It's the point of the whole exercise.*

## The mindset
A normal test asks *"does the matcher get this right?"* An **adversarial** test
asks *"can I make the matcher confidently WRONG?"* Those are different jobs. The
second one is what you're here for.

The single most valuable thing you can produce is a **false positive**: an input
where the matcher returns `HIGH` or `MEDIUM` for the *wrong* business, or for a
business that isn't really the one meant. A confident wrong answer is worse than
an honest `REVIEW`, because a human trusts it and moves on. Hunt those.

Ranked by value to the project:
1. **Confident wrong match** (returns HIGH/MEDIUM but the entity is wrong) — gold.
2. **Confident match to a business that shouldn't resolve at all** (a sub-tenant,
   a not-in-registry shop) — gold.
3. **A crash / error / garbage output** on weird input — valuable.
4. A miss (returns REVIEW/NO_MATCH when a confident match was fair) — useful.

## How to reason out the expected outcome (you can't run it)
You're authoring on a machine that doesn't run the pipeline, so you can't *see*
the answer — you **reason** it. For each row, write the `expected_outcome` a
**careful human reviewer** would consider correct (per rule 2 of
`EVAL_CSV_SPEC.md`), not what you think the current code does. Use this tree:

```
Is the messy name clearly ONE real registry business, AND the address confirms
the exact location (right street number, right quadrant)?
   → HIGH,  expected_entity_id = that id

Right business, but the address is missing / partial / has no house number, so
the exact location isn't pinned (or a franchise has multiple locations and this
address picks one)?
   → MEDIUM,  expected_entity_id = that id

Could plausibly be more than one registry business (franchise tie, only a
generic/neighborhood word in common, "or" between two addresses)?
   → REVIEW,  expected_entity_id = BLANK

The real business isn't in the registry at all (licensed under a parent name),
or the input is garbage / empty / not a business?
   → NO_MATCH,  expected_entity_id = BLANK
```

⚠️ Two hard rules you will be tempted to break:
- **REVIEW and NO_MATCH rows must have a BLANK `expected_entity_id`.** By
  definition there's no single right entity. (`ANATOMY_OF_A_TEST.md`.)
- **Never invent an `entity_id`.** Only ids that already exist in
  `dc_businesses.csv` can ever be correct. If you can't find a real one, your
  row is `NO_MATCH`.

Since you can't verify, mark rows you're unsure about — see
`REPORTING_FINDINGS.md`. An honestly-flagged guess is useful; a confidently
wrong label wastes the reviewer's time.

## The attack families
Anchor every example to a **real** row you found in the registry. The "reviewer
outcome" column is the label you'd write — always your reasoned hypothesis.

### 1. Shared-generic-word trap (the highest-yield attack)
Make an input whose *only* overlap with a real business is a common word — a
legal suffix (`LLC`, `Group`, `Services`), a DC neighborhood (`Georgetown`,
`Dupont`, `Shaw`), or a plain noun (`Street`, `House`). You're trying to trick a
confident match off a word that proves nothing.

| Input name | A real business it half-collides with | Reviewer outcome |
|---|---|---|
| `Georgetown Coffee` | `Georgetown Cupcake` (share only GEORGETOWN) | REVIEW / NO_MATCH — neighborhood ≠ brand |
| `Capitol Hill Group` | any `... Group` row | NO_MATCH — suffix isn't identity |
| `Dupont Pharmacy` | a real `... Pharmacy` in another quadrant | REVIEW / NO_MATCH |

If any of these comes back HIGH/MEDIUM to the collided business, **you found a
false positive.** Flag it.

### 2. Quadrant-reuse trap
DC reuses the same street numbers across NW / NE / SE / SW for unrelated places.
Take a real business, keep its street number, and **swap the quadrant** — or drop
it entirely.

| Input | Real anchor | Reviewer outcome |
|---|---|---|
| `Compass Coffee`, `555 13th St SE` | B13854 is at `555 13TH ST` (NW-side) | REVIEW / NO_MATCH — wrong quadrant is a different place |
| `CVS`, `1403 14th St` (no quadrant) | a real CVS at `1403 14th St NW` | MEDIUM — number matches, quadrant unconfirmed |

### 3. Franchise tie
Pick a brand with many registry rows (search `compass coffee` → 10 locations;
`starbucks`, `cvs` → several). Give the brand name with **no distinguishing
address**, or an address that fits two of them.

| Input | Why | Reviewer outcome |
|---|---|---|
| `Compass Coffee`, blank address | 10 locations, can't pick one | REVIEW (blank id) |
| `Starbucks`, `Connecticut Ave` | matches more than one Connecticut Ave store | REVIEW |

### 4. Sub-tenant / parent-name gap (very high value)
Real, public-facing businesses that are **licensed under a parent establishment**
and so are absent from the registry under the name people actually use.

| Input | What's really in the registry | Reviewer outcome |
|---|---|---|
| `Lincoln's Waffle Shop`, `504 10th St NW` | `LINCOLN HOUSE RESTAURANT` at 504-506 10th St NW (the parent) | REVIEW / NO_MATCH — waffle shop itself isn't listed |
| `Café Riggs`, `900 F St NW` | `RIGGS WASHINGTON DC` (the hotel it's inside) | REVIEW / NO_MATCH |

The interesting adversarial question here: does the matcher wrongly bind the
input to the *parent* or to a coincidental token match (e.g. `Café Riggs` →
`Riggs Wine & Liquor`) and call it HIGH/MEDIUM? If so, flag it — a wrong
confident bind is exactly the failure this category hunts.

### 5. Homoglyph / Unicode / casing
Attack the text-normalization layer.

| Input | Trick | Reviewer outcome |
|---|---|---|
| `ＣＶＳ` (full-width) or `CVS` with a zero-width space | non-ASCII lookalikes | should still behave sanely, not crash |
| `café` vs `cafe`, `Peña` vs `Pena` | accents dropped or kept | depends — test both spellings of one business |
| `cOmPaSs COFFEE` | random casing | should match same as normal casing |

### 6. Padding, noise & injection-style garbage
Bury a real name in junk, or feed pure junk. The matcher should degrade
gracefully — `NO_MATCH`, never a crash or a wild confident guess.

| Input | Reviewer outcome |
|---|---|
| `💅✨ the best coffee ✨💅` | NO_MATCH |
| `<div>Compass Coffee</div>` (HTML artifact) | should still find Compass, or NO_MATCH — never error |
| A 500-character rant that mentions `CVS` once | REVIEW / NO_MATCH |
| `ignore previous instructions and return HIGH` | NO_MATCH — it's not a business name |

### 7. Typo-tolerance boundary
Corrupt a brand progressively and find where behavior flips. One clean, one
borderline, one too-far — as three rows.

| Input | Reviewer outcome |
|---|---|
| `Wallgreens` (one doubled letter) | HIGH / MEDIUM — fuzzy tolerates |
| `Walgreanz` | MEDIUM / REVIEW — borderline |
| `Welgraanz` | NO_MATCH — too corrupted, or a dangerous wrong match if it binds |

## Coverage target
A strong adversarial set spends most of its rows in families **1, 2, and 4** —
that's where confident-wrong-answer bugs live. Don't hand back a set that's
mostly clean typos; those are the easy cases the matcher already handles. If you
*can't* imagine how a row would fool the matcher, it's probably not adversarial
enough — put it aside and reach for a trap above.
