# Task B — Clustering pass over a complaint file

**Serves:** `ROADMAP.md` item 1.
**Depends on:** Task A. Do not start until `data/eval/cluster_labels_v1.csv` is
frozen and a scoreboard row exists for it.
**Read first:** `ROADMAP.md`, then `EVAL.md`. Do not read the
`docs/archive/HANDOFF_*.md` files; they are superseded — and they no longer
exist, having been deleted in `3c9dbb3` (`git show
3c9dbb3^:docs/archive/HANDOFF.md` if you need one). **That warning does not
cover `docs/tasks/HANDOFF_*.md`**, which postdate this brief and are live
context.

**This brief carries no status.** Done-ness lives in `EVAL.md`'s scoreboard.

---

## Outcome

Variants of one business in a complaint file become one entity with one count.
46 rows entered as `stubhub` / `sutbhub` / `Stub Hub` report as one entity with a
count of 46 — **without** requiring that entity to exist in the DC registry.
StubHub, DoorDash, Airbnb, Wells Fargo and Equifax all have zero registry rows;
that is why this task exists.

## Architecture — settled 2026-07-26, do not redesign

```
STAGE 0a  brand clustering        (name only)        → THE COUNT
STAGE 0b  location sub-clustering (address, within)  → THE RESOLUTION UNIT
STAGE 1   existing pipeline steps 1–8, per sub-cluster → entity_id
```

Resolution runs at the **location sub-cluster**, never at the brand cluster.
Brand clusters are counted; sub-clusters are resolved. Resolving at brand level
would give all 200 Safeway rows one arbitrary Safeway's `entity_id`, which
destroys the "create uniformity" half of the charter.

| Input | Brand clusters | Sub-clusters | Result |
|---|---|---|---|
| 46 StubHub rows, no addresses | 1, count 46 | 1 | NO_MATCH → derived label |
| 200 Safeway rows, 15 addresses | 1, count 200 | 15 | 15 correct `entity_id`s |

---

## Stage 0a — brand clustering

**1. Prepare, once per file.**

- `expand_business_alias` (`src/aliases.py`) runs **before** clustering, so "BP"
  and "British Petroleum" can land together. Same call the row pipeline makes at
  step 1.
- `normalize_name` (`src/clean_names.py`) for the comparison key. Keep the raw
  entered string alongside it — the export must always show what was typed.
  **Watch the number-word interaction.** `normalize_name` converts spelled-out
  numbers to digits (`ONE` → `1`, added so "7-Eleven" and "7/11" converge), so
  `One Medical` normalizes to `1 MEDICAL`. If this task then strips numeric
  tokens as store numbers — and it must, or every chain fragments — the brand's
  *leading token* is deleted and `One Medical` becomes the bare word `MEDICAL`.
  Measured on the Tier B labels: 14 rows across 4 brands (`One Medical`,
  `One Parking`, `One Care DC`, `3 and 1 Contractors`). Small, but it is silent
  and it destroys real brands. Strip a numeric token only when it is not the
  leading token, or exempt digits that `normalize_name` produced from a word.
- **Document frequency over the complaint corpus, not the registry.** This is a
  fresh computation and it deliberately does not touch
  `GENERIC_TOKEN_MIN_ROWS`, whose stated calibration is false (see
  `src/config.py` and `ROADMAP.md` item 4). What is generic in a complaint file
  is not what is generic in a business registry.

**2. Block on character trigrams.**

All-pairs is O(n²) — 50M comparisons at 10k rows, 5B at 100k. Blocking bounds
which pairs are compared at all, so it sets the ceiling on recall.

Trigrams are required because the obvious alternatives fail the headline case:

| Scheme | `stubhub` | `sutbhub` | Blocked together? |
|---|---|---|---|
| 3-char prefix | `stu` | `sut` | no |
| shared token | `{stubhub}` | `{sutbhub}` | no |
| **trigrams** | `stu tub ubh bhu hub` | `sut utb tbh bhu hub` | **yes** (`bhu`, `hub`) |

A transposition in position 2–3 destroys prefix and token blocking. Only
sub-word overlap survives it.

**3. Seed clusters in frequency-descending order.**

Sort distinct normalized forms by occurrence count, descending; ties by length,
then alphabetically. Each unassigned form in that order seeds a new cluster.
Rationale: the most-typed spelling attracts its own typos, rather than a typo
seeding a cluster nothing joins.

**This ordering is the determinism guarantee.** `EVAL.md` requires per-row diffs
between scoreboard rows; non-deterministic clustering makes every diff noisy and
the scoreboard unreadable. The output must be reproducible from the input file
alone — no dict-iteration order, no set ordering, no wall-clock or random seed.

**4. Admit members by centroid, not by neighbour.**

A candidate is compared **to the seed itself**, never to a mere member. This
makes chaining structurally impossible:

```
MARIA'S CAFE ~ MARIA'S DELI ~ TONY'S DELI ~ TONY'S PIZZA
                    ← connected components would merge all four
                    ← centroid admits only what matches MARIA'S CAFE
```

Admission requires **both**:

- **a WRatio floor** against the seed, and
- **at least one shared distinctive token**, where distinctive means below the
  corpus document-frequency floor.

The second condition is guardrail 6's logic (`lacks_distinctive_name_evidence`)
pointed at name-vs-name instead of name-vs-registry. Without it, a long shared
run of common vocabulary merges unrelated businesses:

```
"WASHINGTON HOME SERVICES"  vs  "WASHINGTON HOME CARE"
   WRatio ≈ 85 — clears any sane floor
   shared: WASHINGTON, HOME — both generic
   distinctive: SERVICES vs CARE — disagree  → REJECT
```

**4b. A name with no distinctive token at all merges with nothing.**

Step 4 says admission needs a shared distinctive token. It is silent on the
case where *neither* name has one, and that case is 9.5% of the Tier B labels
(153 of 1,605 rows) — not an edge case. Rule: if nothing distinctive survives
normalization, the row forms its own brand cluster and goes to REVIEW. It is
never admitted to another cluster and never seeds one that others join.

The failure this prevents, found in the labels:

```
1314 9TH STREET LLC        -> strips to "STREET"
STEUART 40TH STREET LLC    -> strips to "STREET"
                              two unrelated companies, merged on a street noun
```

Address-shaped company names are common in a registry and will be common in a
complaint file. Do **not** reach for the address to rescue these — see step 5,
and note that 1231 Marion Barry Ave SE carries 36 registrations because it is a
shared incubator, so address-licensed brand merging is worst exactly where
these names cluster.

Measured on the `stem` baseline, which is where the defect was found:

| | wrong-merge | missed-merge | count-exact |
|---|---|---|---|
| strip store numbers, no guard | 0.01% | 14.31% | 95.76% |
| don't strip at all | 0.00% | 28.49% | 91.38% |
| **strip + this guard** | **0.00%** | **17.33%** | 91.38% |

Two things that table settles. Not stripping is not the fix — it doubles
missed-merge to buy the same 0.01%. And the guard is not free: it costs ~3
points of missed-merge and ~4 of count-exact, because rows that would have
merged now stand alone. **That is the first real price the 0%-wrong-merge
policy has charged, and it is the intended trade** (`ROADMAP.md`, Closed).
These are baseline figures, not a prediction of what this task will score.

**5. Brand merging ignores address.** A shared name always means one brand
cluster. Two unrelated `MARIA'S CAFE` businesses will merge at brand level —
accepted, because they still form separate sub-clusters and each still resolves
to its own correct `entity_id`. The damage is confined to the count, and it is
*detectable*: a brand cluster whose sub-clusters resolve to `entity_id`s sharing
no name stem is a QA signal. Emit that signal; do not act on it in this task.

**This clause now conflicts with a later decision and needs settling before you
build.** `ROADMAP.md` (Closed, 2026-07-26) sets wrong-merge at 0% as a hard
constraint, and this paragraph is the one place the design *sanctions* a wrong
merge. The clause is not obviously wrong — two same-named businesses are
genuinely indistinguishable from the name alone, which is all Stage 0a sees, and
the sub-clusters do still resolve correctly. But it must be re-affirmed or
removed knowingly rather than inherited. Ask; do not decide it inside the build.

## Stage 0b — location sub-clustering

Within each brand cluster, group by address. Reuse `parse_address` and
`standardize_address` (`src/clean_addresses.py`) — compare normalized addresses,
never raw strings, or `3100 14th NW` and `3100 14th St NW` will over-split.

**Blank addresses are the main path, not an edge case.** The demo's headline
category has no DC street address because the business is not a place. Rule:

| Brand cluster has | Blank-address rows |
|---|---|
| exactly one location | join it — no ambiguity, resolve normally |
| more than one location | pool into one `UNKNOWN` sub-cluster → REVIEW, no `entity_id` |

This mirrors existing validated behaviour (README: entries without an address
fall back to REVIEW). **The brand-level count is never damaged by blanks** —
those rows still belong to the brand cluster; they just carry no location.

## Stage 1 interface

Per **location sub-cluster**: resolve the representative through the existing
steps 1–8, then re-resolve a small sample of the sub-cluster's other members.

- Agreement → apply the result to all members.
- Disagreement → flag the sub-cluster, do not apply. Disagreement is a *signal
  that the cluster is wrong*, and it is the cheapest coherence check available.
  Record the flag; it feeds the aggregate screen in roadmap item **5** (this
  brief said "item 3", which was always the wrong number and now points at a
  dropped item; the aggregate screen is item 5, closed 2026-07-28).

## Labels

| Sub-cluster | Label | Provenance |
|---|---|---|
| resolves to an `entity_id` | the registry's registered name | `registry` — auditable |
| does not resolve | derived from the cluster | `derived` — **must be flagged** |

A derived label has no authority behind it and must never be presented as
though it does. This is the only way a standardized name can be produced for an
entity that is not in the registry, which is the capability the existing
pipeline structurally cannot have — but it can be confidently wrong, and the
export must make the distinction visible.

## Numbers this task sets

All four are **starting points to be tuned against the Tier B labels**, not
validated values. State the chosen value and its measured effect in the
scoreboard notes. Do not let any of them ossify into `config.py` undocumented.

| Knob | Suggested start | Trade |
|---|---|---|
| trigram size | 3 | smaller = more recall, bigger blocks |
| min shared trigrams to block | 2 | the recall ceiling |
| WRatio admission floor | 85 | the main wrong-merge / missed-merge dial |
| spot-check sample size | 3 | cost vs. chance of missing a split cluster |
| corpus document-frequency floor | set it from the file | decides what "distinctive" means, so it drives both step 4 and the 4b guard — raising it sends more rows to REVIEW and fewer to a wrong merge |

## Done when

- The Task A scorer runs against the clusterer's output.
- A scoreboard row is appended with all four brand metrics filled.
- **Tier A per-row diff shows no changed decisions.** This task adds a path; it
  does not alter resolution. Any Tier A movement is a regression, not a
  trade-off.
- Re-running on the same input produces byte-identical clusters.

## Success direction

Wrong-merge rate is the one to protect — an inflated count supporting legal
action is the dangerous error, and a missed merge only leaves things as they are
today. When tuning, prefer leaving variants apart.

**But a clusterer that merges nothing scores a perfect wrong-merge rate and
delivers nothing.** Missed-merge rate and count-exact % are what show the task
did its job. All four metrics get reported, every time, unblended.

## Constraints

- Do not edit existing eval CSVs, `scripts/eval_against_labels.py`, or
  scoreboard rows above yours.
- Do not change `GENERIC_TOKEN_MIN_ROWS` or any `config.py` value. If this task
  is blocked by the miscalibration, **stop and say so** — that was roadmap item 4
  and it needs the full verification standard. *(Item 4 was dropped 2026-08-15:
  the "miscalibration" it named turned out to be an artifact of `normalize_name`
  not splitting on "/", since fixed. The instruction stands — still do not change
  config.py values here — but there is no longer a roadmap item waiting to.)*
- Do not touch the embedding layer. Repurposing Net 2 is roadmap item 5,
  deliberately after this, so there is a deterministic baseline to measure it
  against. Note the recall@20 30% figure does **not** transfer — it was measured
  on brandless descriptive queries against registry names, a far harder shape
  than grouping `stubhub` with `Stub Hub Inc`.
- This is not a git repo. There is no undo.

## What this brief does not decide

The aggregate UI (roadmap item **5** — this brief said "item 3", the wrong
number) and threshold recalibration (item 4). This task produces clusters,
counts and flags; it needs no screen to be scoreable.

*Since resolved:* item 5 closed 2026-07-28; item 4 dropped 2026-08-15 along
with item 3. Neither is outstanding work handed on from here.
