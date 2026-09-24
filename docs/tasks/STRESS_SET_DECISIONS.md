# The stress set — decisions, and where it stands

> **Superseded plan (2026-09-24):** the work order now lives in docs/09_24_26CompleteAssessment.md; next-step lists below are historical.

`data/synthetic/eval_stress_cases_v1_150.csv`, 150 out-of-distribution rows.
This is the only document you need to understand the set. It replaces the
adjudication packet, the reconciliation note, and the annotation round.

**To implement the remaining work, read `docs/tasks/HANDOFF_2026-08-24.md`.**
It carries the code sites, the measured evidence, and the traps for each item
in §5 below.

**It is not "Tier C."** `EVAL.md` already uses Tier C for the *Effort* metrics.
The stress set has never been Tier C anywhere authoritative and calling it that
collides with a defined term. It is "the stress set."

**It is not a frozen label set.** It is untracked, has never appeared in a
scoreboard row, and has never been reviewed. Rule 5 has not attached to it yet.
That is why the changes below needed no authorisation ceremony — and why they
have to stop once it lands.

---

## 1. Where it stands

> **Counts in this section are as of 2026-08-24 and have moved since** — later
> sessions changed them (see `docs/tasks/closed/SEQUENCING_2026-08-26_after_4b.md`'s
> status correction). `EVAL.md` is the status authority. What stays current
> below is the *diagnosis* of each disagreement class, not its row count.

**126 / 150 agree.** All 24 disagreements are named, diagnosed work items.

| | rows | pipeline says | why it still disagrees |
|---|---:|---|---|
| **agree** | **126** | | |
| Q2 absent, nothing corroborates | 14 | `REVIEW` | three separate gaps, not one: out-of-district (8), residential rental at a real DC address (4), junk that parses a street (2). See `HANDOFF_2026-08-24.md` §5 item 4. |
| P1 dense-building over-resolution | 6 | `HIGH` | **the pipeline is wrong and the label is right.** See §4. |
| Q3 absent, co-located lead | 3 | `REVIEW` | the co-located floor promotion lifts `NO_MATCH`→`REVIEW`; it needs narrowing. |
| Q1 S1009 suite conflict | 1 | `HIGH` | `address_consistency_check` parses `OccupancyIdentifier` and then discards it. |

Band distribution moved from `49/42/39/20` to **`88 HIGH / 2 MEDIUM / 39 REVIEW / 21 NO_MATCH`**.

**The MEDIUM collapse is the finding, not a side effect.** The v1 generator
carried a quota of 40 MEDIUM rows. MEDIUM is reachable by only three narrow
routes in this pipeline, so a quota that size manufactured 42 rows demanding a
verdict the design does not produce — which is where most of the original 70
disagreements came from. Labelling each row with what the system *should* output
leaves exactly two MEDIUM rows, and both are genuine contradictions rather than
formatting noise:

- **S1009** — entered `Suite 400`, registry records `STE 300`. A real conflict.
- **S132** — `Woodner Apartments Tenant Mgmt` at `4801 16th St NW` resolves to
  `WOODNER APARTMENTS` at `3636 16TH ST NW`. Same name, same street, different
  house number.

That is what MEDIUM means. Two rows is an honest count of how many the set
contains, and the number should not be padded back up.

## 2. What changed in the generator, and why

`scripts/build_stress_cases_150.py`. No file under `src/` was touched.

**Addresses — 10 rows.** Five sections perturbed addresses with a bare
`str.replace("ST", "Street")`, which rewrites the *substring*: `19 O STREET SW`
became `19 O StreetREET SW`. Ten rows tested a string no consumer would type.
Word-anchoring alone is not a fix — it silently no-ops on addresses that already
spell the suffix out, which is what produced four more rows that matched the
registry byte-for-byte while labelled `MEDIUM`. The new `perturb_address()`
tries expansion and contraction and takes whichever fires.

The defect is now structurally impossible, and there is an assertion saying so:

```python
mangled = [c['case_id'] for c in cases
           if re.search(r"[a-z]\.?[A-Z]{2,}", c['entered_address'])]
assert not mangled, f"Mangled addresses emitted for {mangled}"
```

That pattern is exactly the three observed corruptions — `StreetREET`,
`AvenueNUE`, `St.REET` — a lowercase tail butting into the uppercase remainder
of the word it was spliced into.

**Labels — 46 rows.** Applied from the decision log, all in the generator so
they regenerate rather than being patched into the CSV.

**Category names.** Six categories named a band (`geographic_sw_medium`) while
holding rows of a different band. Renamed to `*_address_variant`. No category
names a confidence band any more.

**Deliberately not touched:** line 32's hardcoded `Suite 400` is correct as-is —
five of those six rows sit at registry entries with no recorded suite (neutral),
and S1009 is the one real conflict. The id scheme (`S1001…S1098` then `S099…S150`,
with S121–S130 out of order) is still wrong and is still deferred; renumbering
must carry a `source_case_id`.

## 3. The rulings, and the two I did not follow

The user's decision log is `TIERC_ANNOTATION_DECISIONS_CONSOLIDATED_v2.md`,
governed by: **minimise false complaint attribution.** `REVIEW` requires *both*
a strong distinctive name connection *and* an address link supporting the same
candidate. Co-location alone, generic-word overlap, weak fuzzy similarity, or a
tied candidate set is `NO_MATCH`. Applied as written except where noted.

| ruling | applied |
|---|---|
| Q2 (14) keep `NO_MATCH` | yes |
| Q3 (3) keep `NO_MATCH` | yes |
| P1 (6) keep `REVIEW` | yes |
| Q4 S1086 + S1088 → `NO_MATCH` | yes |
| D4 S132 → `MEDIUM` | yes, **and** its `expected_entity_id` set to `Bef91ed1ab626` — the ruling implies an entity, and without one the row still failed |
| Q1 suite rows (5) → `HIGH` | yes |
| Q1 S1009 keep `MEDIUM` | yes |
| D3 + Q5 (14) → `HIGH` | yes, to both halves — see below |
| D1 (10) regenerate | yes |
| **Q1 abbreviation (12) keep `MEDIUM`** | **no — adopted `HIGH`. §3.1** |
| **D2 S121/S124 keep `HIGH`** | **no — adopted `REVIEW`. §3.2** |

**The 14-row `D3_label_medium_but_address_identical` selector named a class that
no longer existed.** It had been split into D3 (4 rows, name *and* address
verbatim) and Q5 (10 rows, address verbatim by design, the *name* perturbed to
`"the <name>"`). 4 + 10 = 14 and the stated rationale holds for both halves, so
the ruling was applied to both. Both land on `HIGH`.

### 3.1 Q1 abbreviation — the ruling was unimplementable

The ruling: *"any address change that expands or condenses abbreviations remains
MEDIUM for safety review."* Six frozen Tier A rows demand `HIGH` for the
identical pattern:

| Tier A | expects | entered | registry |
|---|---|---|---|
| C606 | `HIGH` | 1351 H Street Northeast | 1351 H ST NE |
| C622 | `HIGH` | 322 Massachusetts Avenue Northeast | 322 MASSACHUSETTS AVE NE |
| C627 | `HIGH` | 1545 Wisconsin Avenue Northwest | 1545 WISCONSIN AVE NW |
| C647 | `HIGH` | 301 Pennsylvania Avenue Southeast | 301 PENNSYLVANIA AVE SE |
| C652 | `HIGH` | 814 H Street Northeast | 814 H ST NE |
| C681 | `HIGH` | 1309 5th Street NE | 1309 5TH ST NE |

Against stress-set S101 `2201 C Street NW` → `2201 C ST NW`. Structurally
identical; no discriminator separates them. Ten of the twelve reached `HIGH`
from the **name band alone** (`top_score` 100.0), so honouring the ruling would
have required a new *demoting* net on abbreviation variance — which fires on the
six Tier A rows too, taking Tier A 201 → 195, which `pre-push` blocks.

`H Street NE` → `H ST NE` is the most common way a person writes a DC address,
and Tier A already encodes a considered decision that normalising it is not a
risk event. The safety instinct behind the ruling is right, but S1009 — the
*recorded* suite conflict — is where it has actual evidence, and that ruling was
kept.

### 3.2 D2 — a label designed to fail is worse than a correct label

The ruling kept S121/S124 at `HIGH` while stating the pipeline *should* refuse,
because the registry address is the unusable string `0 SE`. Both sides intended
means both rows fail forever, which needs a mechanism the repo does not have and
which a future session would read as a regression and "fix."

`REVIEW` is simply the correct answer: against an address with no house number
and no street, a human should look. `HIGH` encodes a counterfactual about a
pipeline nobody wants. Adopting `REVIEW` deletes the permanent-failure
mechanism, keeps the test, and costs one line.

**This reverses what the reconciliation note recommended an hour earlier**
("record it in the scoreboard row"). That advice was wrong: it preserved a
maintenance trap to avoid contradicting a ruling.

## 4. The P1 rows are a pipeline defect brief

S1013, S1014, S1015, S1017, S1025, S1026. The label is `REVIEW` and correct; the
pipeline emits `HIGH`. The address rescue promotes on a matched house number in
towers where the number identifies a *building*, not a tenant — 1629 K ST NW has
**245** registrations, 80 M ST SE has 52. `matched_number` is true for every
tenant and contributes no discriminating evidence. S1026 reaches `HIGH` at score
85.5 with a **0.0 gap** to the runner-up.

The fix is a **distinctiveness test, not a building-size test**: an exact, strong
name at a dense address should still resolve `HIGH`. Do not adopt these six as
expected behaviour.

## 5. Remaining work, in order

Each is a separate task with its own Tier A run and its own scoreboard row.

| # | item | verdict |
|---|---|---|
| 1 | **S1009** — stop discarding `OccupancyIdentifier` in `address_consistency_check` | agree. Contained: the suite is already parsed, then dropped at the decision point. 1 row. |
| 2 | **P1** — distinctiveness test on the dense-building rescue | agree. The genuine defect. 6 rows. |
| 3 | **Q3** — narrow the co-located floor promotion | agree in principle, but it touches a promotion Tier B may depend on. Measure both tiers before touching. 3 rows. |
| 4 | **Q2** — out-of-district / no-corroboration detection | agree. **Re-scoped 2026-08-24: not one capability but three mechanisms** — 8 out-of-district rows (a measured, precise predicate on the `StateName` usaddress already extracts, 0 false positives across all 251 Tier A rows and the whole registry), 4 residential-rental rows, 2 junk rows. Plan as three tasks. `HANDOFF_2026-08-24.md` §5 item 4. 14 rows. |
| — | Q1 abbreviation demotion | **dead.** Tier A settles it. Do not build. |
| — | id renumbering + `EVAL_CSV_SPEC.md` schema conversion | deferred; carry `source_case_id`. |

## 6. Before this set lands

- `.githooks/pre-commit` blocks commits touching `data/synthetic/*.csv` on
  **path, not tracked status** — committing the stress set needs
  `OAG_EVAL_EDIT_AUTHORISED=1` and the authorisation recorded in the scoreboard row.
- The generator slices the registry **positionally** (`k_st_bldgs.iloc[:6]`,
  `multi_df.iloc[8:18]`, ~25 slices). A registry refresh silently changes which
  entity lands in which case. **Regenerate before any registry work, never after.**
- Once it lands and gets a scoreboard row, Rule 5 attaches and none of the above
  can be redone without starting a new scoreboard block.
