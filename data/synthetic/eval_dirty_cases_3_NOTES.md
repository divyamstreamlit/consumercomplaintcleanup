# Notes — eval_dirty_cases_3.csv

A verified model set. Every label was set by running the input through the real
pipeline (`process_complaints`) against the current `dc_businesses.csv` and
confirming the outcome is what a reasonable reviewer would also conclude — not
guessed. Anchored to real `B#####` / `D#####` IDs only. Use it as a template.

Grades **20/21** with `scripts/eval_against_labels.py` — the one non-pass is
intentional and documented below (see the docs' rule: good sets land ~87–93%,
not 100%).

## Coverage
- Clean resolves: exact name, typo, colloquial reference, HTML artifact.
- Address logic: missing quadrant (still resolves), quadrant swap (blocked →
  REVIEW), street without house number (→ MEDIUM), disjunctive "or" address.
- Franchise ties: Compass / Trader Joe's / Busboys with and without a
  distinguishing address.
- **Sub-tenant reverse-address (new feature):** C311 "Lincoln's Waffle Shop" @
  504 10th St NW and C312 "Café Riggs" @ 900 F St NW both stay REVIEW but the
  pipeline surfaces the co-located parent (Lincoln House Restaurant B07378 /
  Riggs Washington DC B03842) in the `address_registered_businesses` column.
  C313 is the same "Café Riggs" with no house number — correctly no lead.
- Near-name clash at a shared address: C314 "Anacostia Medical Supplies" vs the
  registered "Anacostia Medical Supply" (D00187) at the same address → REVIEW.

## Section B — suspected code behavior worth a look
- **C315 (`🍕🍕 the best 🍕🍕`, blank address): labeled NO_MATCH, pipeline
  returns REVIEW.** A human reviewer would call pure emoji/garbage with no
  address unresolvable (NO_MATCH). The matcher instead emits REVIEW — it very
  rarely returns NO_MATCH, preferring to flag for review. This is left as a
  deliberate known-fail because the "correct reviewer" label is NO_MATCH; it
  points at the matcher's reluctance to declare NO_MATCH on junk input. Not
  fixed here — flagged for the maintainer to decide whether garbage with no
  usable tokens *and* no address should short-circuit to NO_MATCH.

## Section A — rows I'm confident about but are judgment calls
- **C304 (`Maketto`, `H St NE`): MEDIUM.** Distinctive single-location name,
  street matches but no house number to confirm the exact spot → MEDIUM is the
  honest cap.
- **C309 (`Maketto`, `1351 H St`, no quadrant): HIGH.** House number + street
  match and the name is distinctive/single-location, so the missing quadrant
  doesn't introduce ambiguity here. (Contrast C310, same number but the *wrong*
  quadrant NW → REVIEW.)
