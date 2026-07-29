# Pattern Catalog — Sparks for Inventive Tests

*When to read: when you need ideas. Pick a pattern, anchor it to a real
business (`PICKING_A_REAL_BUSINESS.md`), then verify the outcome by running it.*

The `test_category` column exists so failures group by pattern. Reuse these
names or invent your own. The "outcome tendency" is a *hint* — always verify.

## 1. Typos & phonetics
| Pattern | Example input | Outcome tendency |
|---|---|---|
| Transposed letters | `Starbcuks` | HIGH/MEDIUM (fuzzy tolerates) |
| Doubled/dropped letter | `Wallgreens`, `Safway` | HIGH/MEDIUM |
| Phonetic misspelling | `Klydes` for Clyde's | MEDIUM |

## 2. Colloquial / conversational
| Pattern | Example | Tendency |
|---|---|---|
| "the X on Yth" | `the CVS on 14th` | MEDIUM/HIGH if address narrows it |
| Neighborhood chatter | `that coffee place in Shaw` | REVIEW |
| Natural sentence | `auto shop over in Ivy City` | REVIEW/NO_MATCH |

## 3. Address messiness
| Pattern | Example | Tendency |
|---|---|---|
| Missing quadrant | `1403 14th St` (no NW) | MEDIUM |
| Quadrant swap | right number, wrong NW/SE | REVIEW/NO_MATCH (DC reuses numbers across quadrants) |
| Bare street, no number | `13th St NW` | usable, but caps confidence |
| Bare neighborhood | `Georgetown` | weak signal |
| Landmark reference | `near GWU` | REVIEW |

## 4. Hard-but-real (the valuable ones)
| Pattern | Example | Why it's hard |
|---|---|---|
| Multi-tenant building | `Cafe Riggs` @ `900 F St NW` | business licensed under parent (Riggs hotel) — often REVIEW/NO_MATCH |
| Generic-vocabulary name | `Compass Coffee`, `Smoke Shop` | every word is individually common |
| Franchise tie | `Starbucks` no address | which of N locations? → REVIEW |
| Truly absent | `Lincoln's Waffle Shop` | not in any registry source → NO_MATCH |

## 5. Adversarial / garbage
| Pattern | Example | Tendency |
|---|---|---|
| Emoji-only | `💅✨ best place ✨💅` | NO_MATCH |
| Non-English characters | `Café Réal` | depends |
| Empty address | name only, blank address | forces name-only path |
| Disjunctive | `X Ave or Y St` | REVIEW (refuses to guess) |

## Coverage tip
A strong test set spreads across all five groups. Groups 4 and 5 are where real
bugs hide — lean into them. If a whole new set passes 100% on the first run,
it's probably too easy; add harder rows.
