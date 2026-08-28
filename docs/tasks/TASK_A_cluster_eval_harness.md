# Task A — Clustering eval harness and frozen label set

**Serves:** `ROADMAP.md` item 1's *signal* — it is what makes item 1 checkable.
**Read first:** `ROADMAP.md`, then `EVAL.md`. Do not read the
`docs/archive/HANDOFF_*.md` files; they are superseded — and they no longer
exist, having been deleted in `3c9dbb3` (`git show
3c9dbb3^:docs/archive/HANDOFF.md` if you need one). **That warning does not
cover `docs/tasks/HANDOFF_*.md`**, which postdate this brief and are live
context.

**This brief carries no status.** Done-ness lives in `EVAL.md`'s scoreboard.

---

## Why this is first

The autopsy's central finding is that work was measured against a proxy nobody
chose. Clustering currently has no measurement at all. Building the clusterer
first would repeat the pattern exactly — build, discover you cannot measure it,
freeze — which is what happened to Net 2. So the ruler comes before the thing
measured.

## Outcome

A frozen label set and a scorer that together answer one question: **if the tool
groups complaint rows, does it get the per-entity complaint count right, and
which direction does it err in?**

## What the labels must express

The architecture settled 2026-07-26 is two-tier — brand is the unit of counting,
location is the unit of resolution. The label file must carry both, or half the
design is unmeasurable.

```
row_id, entered_name, entered_address, true_brand_id, true_location_entity_id, source
```

| Column | Meaning |
|---|---|
| `true_brand_id` | Generated brand key, e.g. `BRAND_SAFEWAY`. No registry field holds brand — this is the label being created. |
| `true_location_entity_id` | Registry `entity_id`, or **blank** where the row genuinely has no determinable location. |
| `source` | `registry_derived` \| `hand_labeled` \| `synthetic`. Metrics break out by source because the sources have different weaknesses. |

**Blank `true_location_entity_id` is a real case, not missing data.** A brand
with several locations and a row with no address is genuinely unresolvable, and
`TASK_B` routes those to an `UNKNOWN` sub-cluster expecting REVIEW. The label set
must contain such rows or that path is never tested.

## Spec

**1. Derive candidate brand groups from the registry.**

`data/reference/dc_businesses.csv`, 18,048 rows. Real found variation exists:

```
SAFEWAY 1177 · SAFEWAY 1276 · SAFEWAY 1445 · SAFEWAY 2737
STARBUCKS · STARBUCKS COFFEE · STARBUCKS COFFEE 13641 · STARBUCKS AMERICAN UNIVERSITY
CHIPOTLE MEXICAN GRILL · CHIPOTLE MEXICAN GRILL 2543 · CHIPOTLE MEXICAN GRILL OF COLORADO LLC
```

627 normalized names are exactly duplicated across 1,808 rows; 2,168 lead-token
groups hold more than one distinct name.

**2. Human-review the groups before freezing. Hard requirement.**

Generated groups go to the project author for confirmation, and only the
confirmed set is written. **A label set derived by the same rule the clusterer
uses proves only that the rule equals itself** — that is the circularity the
roadmap flagged, reappearing one layer up. Expect to discard groups; a shared
lead token is not a shared brand.

Do not derive groups using trigram blocking, centroid admission, or corpus
document frequency — those are `TASK_B`'s mechanisms. Use a different rule, then
have a human fix it.

**3. Write the label file** to `data/eval/cluster_labels_v1.csv`
(`source = registry_derived`). Once written it is frozen; regenerating it
invalidates every scoreboard row above it.

**4. Write the scorer** as a new script under `scripts/`. It emits, broken out by
`source` and **never blended into a single number**:

| Metric | Definition |
|---|---|
| Wrong-merge rate | 1 − pairwise precision on `true_brand_id`. The dangerous direction. |
| Missed-merge rate | 1 − pairwise recall on `true_brand_id`. The do-nothing direction. |
| Count-exact % | brands whose reported count equals the true count. The demo-legible number. |
| Max overcount | largest single `reported − true`. Worst-case wrong merge. |
| Location accuracy | within correct brand clusters, rows carrying the right `entity_id`. |
| Unknown-bucket rate | rows routed to `UNKNOWN` rather than a location. |

**5. Do not modify `scripts/eval_against_labels.py`.** Tier A is the regression
guard and must keep reporting exactly what it reports today.

## Known gap, to be recorded not solved

`registry_derived` rows contain **no typos** — registry names are professionally
entered. This set tests brand grouping and formatting drift; it does not test
misspellings, and `sutbhub` is the case that matters most. Tier A covers typo
tolerance at row level. Closing the gap properly needs a `hand_labeled` set,
which is an open question in `ROADMAP.md` owned by the project author. Note it
in the scoreboard; do not attempt to synthesise typos to fill it.

## Done when

- The label file exists, is human-confirmed, and its brand count, row count and
  blank-location count are recorded in the scoreboard notes.
- The scorer runs against it and produces every metric above.
- A scoreboard row is appended with **Tier A unchanged from baseline** — this
  task touches no resolution logic, so any Tier A movement is a bug in this task.

## Constraints

- Two-tier granularity is settled: brand counts, location resolves. A
  `SAFEWAY 1177` row and a `Safeway on Georgia Ave` row share a `true_brand_id`
  and differ in `true_location_entity_id`.
- Do not edit `src/`, `app.py`, or existing eval CSVs. New files only.
- This is not a git repo. There is no undo.

## What this brief does not decide

The clustering algorithm. This task builds the ruler, not the thing measured.
Resist inferring the implementation from the label-generation rule — that is the
circularity this brief exists to prevent.
