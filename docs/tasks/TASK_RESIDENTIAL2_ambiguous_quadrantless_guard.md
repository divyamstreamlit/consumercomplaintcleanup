# Residential wrong-property guard

**Status:** implemented and verified in `EVAL.md` row 73. This task changes only
the residential index, its read-only coverage probe, and focused tests. It does
not alter either reference export.

## Finding

The prior probe measured only whether a corrupted address returned its source
property. That question missed the more dangerous result: the same address
could return a different property and expose the wrong landlord or manager.

The inherited count of 21 did not reproduce on commit `9c60880`. A full scan of
all 25,155 quadrant-bearing keys found 25 valid dropped-quadrant trials that
returned a disjoint property. Those trials contain 25 distinct quadrantless
queries and 26 returned properties. Three additional source keys contain a
doubled directional artifact, such as `110 46TH PL NORTHEAST NE`; even their
clean rendering does not return the source property. The probe now excludes
them from safety trials because a corruption experiment without a passing
clean control cannot identify the corruption as the cause.

All 25 queries share one observable shape. The built index contains a surviving
quadrantless key for one property and a quadrant-bearing key with the same stem
for a different property. No complaint-side evidence can choose between them.

## Implementation

`ResidentialIndex._build()` already scans the address map once to identify
properties that have a safer quadrant-bearing sibling. The same pass now also
collects the stems of quadrant-bearing keys. Its filtering pass removes a
quadrantless key when either condition holds:

1. the same property is reachable through a quadrant-bearing key; or
2. a different property occupies a quadrant-bearing key with the same stem.

The second condition is the new fail-closed ambiguity guard. It removes 25
risky keys and leaves 147 non-colliding quadrantless keys searchable. It does
not scan the relationship source again and does not add work to per-complaint
lookup.

Those 25 keys held 26 properties and were each property's only address key.
All 26 therefore lose address-based reachability. Only one also has a MAR or
SSL locator in the assembled export; the other 25 remain in the relationship
data but cannot be selected safely through the current locators. This is the
measured recall cost of withholding the wrong-property suggestions.

The probe now reports two safety directions separately for every corruption
variant: source-property returns and different-property returns. The latter is
diagnostic for wrong-property exposure. A wrong house number or a fully
specified wrong quadrant can legitimately name another real building, so their
nonzero different-property counts are observable risk, not defects this guard
can infer away. This task changes only the detectable dropped-quadrant case.

## Tradeoffs and hurdles

- A complaint that gives one of the 25 incomplete addresses now receives no
  residential party suggestion. That withheld result is the intended safety
  outcome; staff needs the quadrant or a stable MAR/SSL locator.
- A suppressed property remains reachable by MAR or SSL when the source
  supplies one. Only one of the 26 affected properties currently has such a
  locator. If a caller supplies both that stable locator and the ambiguous
  address, the existing intersection rule treats them as conflicting evidence
  and returns nothing.
- Tier A contains no residential rows, so it cannot demonstrate this fix. The
  full residential probe and focused synthetic index cases provide the direct
  evidence; Tier A still runs as the governed regression gate.
- The 148 wrong-property returns from a changed quadrant and 3,043 from a
  changed house number on the pre-change index cannot be recognized from the
  entered address alone. Address validation or reviewer confirmation would be
  a separate product feature, not a safe extension of this rule.
