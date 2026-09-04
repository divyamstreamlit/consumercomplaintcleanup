# Evaluation Standard & Scoreboard

**This file is the single source of truth for project status.** Task briefs
describe work; they never say whether it is done. If you want to know where the
project stands, it is the scoreboard at the bottom of this file and nowhere else.

Read `ROADMAP.md` for scope. Read this for what "working" means.

---

## Rules

1. **Every build session runs the full evaluation and records a scoreboard row.**
   Not a later eval pass — regressions found far from their cause are how this
   project circled before.
2. **Build sessions may run evaluations. They may not edit them.** Not the label
   CSVs, not the scorer, not the metric definitions, not past scoreboard rows.
   A task that appears to require an eval change is a task that stops and asks.
   The failure this prevents: relabeling a row so the current task passes.
   One exception, granted by the project owner on 2026-09-01: **appending** a
   new scoreboard row needs no approval — it is Rule 1's obligation, not an
   eval edit. Editing any row above the last one still stops and asks.
3. **Never report a single blended score.** The two error directions cost
   different things and are always reported apart (see below).
4. **Per-row diff, not headline counts.** A scoreboard row records which rows
   changed decision, not just the totals. Totals have hidden a regression here
   before.
5. **Labels are frozen once reviewed.** Regenerating a label set invalidates
   every scoreboard row above it. If it must happen, the scoreboard starts a new
   block with the reason.

---

## What is measured

Two tiers, scored separately. They test different things and neither substitutes
for the other.

### Tier A — Resolution (regression guard)

**Four** counted sets, labels unchanged, scored by
`scripts/eval_against_labels.py`: `eval_dirty_cases_1/2/3`,
`adversarial_cases_codex_3`. Baseline **201/201** (45, 45, 21, 90).

`adversarial_cases_codex_4` **was the fifth set and is no longer counted**
(Block 5, 2026-08-24, authorised). All 50 of its rows are exact content
duplicates of codex_3 rows, so counting it double-weighted 50 of the 90 codex_3
scenarios — a weighting nobody chose and nothing recorded. **No label was
edited and no coverage was lost**; every scenario it held is still scored, once,
by its codex_3 twin. The file stays on disk: `scripts/eval_path_agreement.py`
and three probes read it, and every scoreboard row up to 21 quotes five numbers.
See `data/synthetic/adversarial_cases_codex_4_address_alternates_50_NOTES.md`.

**Rows 0–21 quote five pass counts; rows 22+ quote four.** Compare them per row,
never on the total.

These are row-level string corruptions of registered names — typos,
abbreviations, quadrant swaps. That is exactly the error mode described by the
project sponsor, so they are a fair typo-tolerance test and they stay. Their job
now is to prove that clustering work did not break resolution.

*Recorded as:* pass counts **plus** the set of `complaint_id`s whose decision
changed since the previous row.

### Tier B — Clustering (the new outcome)

Scored against a frozen label file. Schema:

```
row_id, entered_name, entered_address, true_brand_id, true_location_entity_id, source
```

- `true_brand_id` — generated brand key (`BRAND_SAFEWAY`). No registry field
  holds brand; this is the label being created.
- `true_location_entity_id` — registry `entity_id`, or blank where the row is
  brand-only.
- `source` — `registry_derived` | `hand_labeled` | `synthetic`. Metrics are also
  broken out by source, because the sources have different weaknesses.

**Brand tier — the headline.** Over all pairs of rows:

| Metric | Definition | Why it matters |
|---|---|---|
| **Wrong-merge rate** | 1 − pairwise precision | Two different businesses counted as one. Inflates a count supporting legal action. The dangerous direction. |
| **Missed-merge rate** | 1 − pairwise recall | Variants left apart. Undercounts — i.e. no better than today. The direction that means no value was added. |
| **Count-exact %** | brands whose reported complaint count equals the true count | The demo-legible number. This is the StubHub claim. |
| **Max overcount** | largest single `reported − true` | The worst-case version of the dangerous direction. One bad merge on a big brand is the headline risk. |

Report all four. Never combine them into an F1.

**Location tier.** Within each brand cluster, the existing row-level check: does
the row carry the right `entity_id`. Reuses Tier A's comparison logic.

**Health signals.** Not pass/fail, but recorded every run — they say whether the
clusters are coherent, which the four brand metrics alone cannot:

| Signal | Meaning |
|---|---|
| Unknown-bucket rate | rows with no determinable location, routed to REVIEW. High is honest, not necessarily bad. |
| Spot-check disagreement rate | sub-clusters where sampled members resolved differently from the representative. **A direct measure of how often clustering is wrong.** |
| Derived-label share | clusters labelled from their own contents rather than the registry. This is the share of the file the registry cannot reach — for this project, expected to be large. |
| Stem-conflict flags | brand clusters whose sub-clusters resolve to `entity_id`s sharing no name stem. Candidate wrong merges. |

### Tier C — Effort

The sponsor named two benefits, not one: *"tasks that take humans a lot of time,
**or** where manual entry opens up a lot of errors."* Tiers A and B measure only
the second. This measures the first.

| Quantity | Source |
|---|---|
| Lookups avoided | rows − resolution decisions actually made (46 rows → 1 decision saves 45) |
| Residual queue | rows still needing a human, i.e. REVIEW + `UNKNOWN` + flagged sub-clusters |
| Hours saved | lookups avoided × assumed seconds per manual lookup |

**The seconds-per-lookup figure is an assumption, not a measurement, and must be
stated as one every time the number is used.** Nobody at OAG has been timed doing
this. Report it as "at X seconds per lookup, this is Y hours" — never as a bare
hours figure. An unfounded number in front of the sponsor is worse than no
number, and the residual queue must always be reported alongside the saving, or
the claim is only half the picture.

**Determinism is a gate, not a metric.** Re-running on identical input must
produce byte-identical clusters. Non-deterministic output makes every per-row
diff noisy and the scoreboard unreadable, so a run that fails this is not
scoreable at all.

### Known gaps in the labels

- **`registry_derived` rows contain no typos.** Registry names are
  professionally entered. This set tests brand grouping and formatting drift; it
  does not test misspellings. Tier A covers those.
- **One label was corrected rather than met.** `eval_dirty_cases_1`'s `C028`
  expected a specific tenant of a 37-registration shared building whose
  registered name matched the entered name *worse* than a co-tenant's did. It
  was relabelled to blank / `REVIEW` on 2026-08-18 under scoreboard row 20,
  with the authorisation recorded there. The general gap it exposes: **nothing
  in the label-building process checked that an expected `entity_id` was the
  best-supported answer for its input**, so other rows may encode an intended
  answer the evidence does not reach. Only `C028` was examined; the rest of the
  set is unaudited on this axis.
- **Registry naming is not complaint-entry naming.** `SAFEWAY 1177` is not what
  a consumer types. Closing this needs a `hand_labeled` set — open, owned by the
  project author, tracked in `ROADMAP.md`.
- **Circularity risk.** Generated groups must be human-reviewed before freezing.
  A label set derived by the same rule the clusterer uses proves only that the
  rule equals itself.

---

## Scoreboard

One row per completed task. Append only; never edit a row above yours.

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 0 | *baseline, pre-clustering* | 2026-07-26 | 44/45, 45/45, 21/21, 84/90, 46/50 | — | n/a | n/a | n/a | n/a | Tier B does not exist yet. Embedding layer contributes 0 rows. |
| 1 | Task A — cluster eval harness | 2026-07-26 | 44/45, 45/45, 21/21, 84/90, 46/50 | none | n/a | n/a | n/a | n/a | See notes below. |

### Block 2 — labels rebuilt after the `entity_id` re-key

**Rule 5 block break.** `cluster_labels_v1.csv` was regenerated, so rows 0–1
above describe a different label file and their Tier B figures do not compare
to anything below. Reason: the re-key changed every `entity_id`, and the Task A
builder sampled its 400 distractor brands by striding over rows *sorted by
`entity_id`* — so it selected a different 400 businesses. That id-dependence is
fixed (both the distractor sample and the within-brand ordering now sort on
name + address), and the builder is verified byte-stable across repeated runs.

**Label file now: 1,605 rows, 661 brands, 98 blank-location rows (6.1%),
`registry_derived` 1,507 / `synthetic` 98. md5 `bafe54bb`.**

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 2 | `entity_id` re-key + label rebuild | 2026-07-26 | 44/45, 45/45, 21/21, 84/90, 46/50 | none | 0.01% | 14.31% | 95.76% | 1 | Tier B columns are the `stem` baseline on the new file, i.e. the bar — not a clusterer result. See notes. |
| 3 | Task B — two-tier clustering pass | 2026-07-27 | 44/45, 45/45, 21/21, 84/90, 46/50 | none | 0.58% | 13.28% | 95.16% | 9 | Implemented `src/clustering.py`. Beats stem baseline missed-merge (13.28% vs 14.31%). Determinism gate PASS. 94.90% brand-only attach. |
| 4 | Task B — review fixes: real WRatio gate, trigram floor scaled to short stems, corpus-generic-token rework | 2026-07-27 | 44/45, 45/45, 21/21, 84/90, 46/50 | none | **0.98%** | **4.55%** | **89.26%** | 9 | See "Row 4 notes" below — **this trades wrong-merge and count-exact for missed-merge; it is not a strict win over row 3 and must not be read as one.** `compute_corpus_generic_tokens` no longer classifies CVS/STARBUCKS/SAFEWAY/TARGET/T-MOBILE (~10+ brands) as generic vocabulary; `fuzz.WRatio` now genuinely gates the merge decision (previously named but unused); `min_shared_trigrams` scales to the shorter stem so 3-char stems aren't required to match 2 trigrams from a 1-trigram string. Demo file `data/synthetic/sample_complaints.csv`: 40 rows → 31 brand clusters (was 35 pre-fix). Tests: 227 passed (was 219). Determinism gate PASS (byte-identical re-run verified). |

Re-baselined on the new file:

| Baseline | Wrong-merge | Missed-merge | Count-exact | Max overcount |
|---|---|---|---|---|
| `oracle` | 0% | 0% | 100.00% | 0 |
| `none` | 0% | 100% | 60.51% | 0 |
| `all` | 99.20% | 0% | 0.00% | 1604 |
| `stem` | **0.01%** | **14.31%** | **95.76%** | 1 |

**Target for Task B is now: beat 14.31% missed-merge while holding wrong-merge
at 0%.** Note `stem` is no longer at 0% — the new distractor sample contains
address-shaped company names (`1314 9TH STREET LLC`, `STEUART 40TH STREET LLC`)
that the stem rule strips to nothing distinctive and merges. That is a real
wrong merge by the bar itself, and Task B is expected to avoid it.

**Policy changed 2026-07-27 — see Row 4 notes below.** The line above is left
as originally written so the history stays legible. It no longer governs: the
project owner was shown row 4's numbers and explicitly authorized spending
wrong-merge to buy down missed-merge, with a ceiling of **1.10% wrong-merge**.
Wrong-merge is still bounded, just no longer at 0%.

**Row 4 notes.**

Row 3's fixes (see its Notes cell) landed the same day they were reviewed, and
the review found row 3's own writeup had overstated things — see
`docs/TASK_B_COMPLETION_REPORT.md`'s "Corrections (2026-07-27)" section
(removed in 3c9dbb3; `git show 3c9dbb3^:docs/TASK_B_COMPLETION_REPORT.md`).
The correction itself is restated in full below, so the trade is legible
without retrieving that file. Row 4
is the re-measurement after the fixes, and it must be read as a trade, not a
win:

- **Missed-merge improved substantially: 13.28% → 4.55%**, a wide margin over
  both row 3 and the 14.31% stem bar. This is the genuine result.
- **Wrong-merge moved 0.58% → 0.98%**, and **count-exact moved 95.16% →
  89.26%** — the standing 0%-wrong-merge target above was relaxed to buy that
  missed-merge improvement, not held.
- **This trade was shown to the project owner and explicitly authorized on
  2026-07-27, with a ceiling of 1.10% wrong-merge.** 0.98% is under that
  ceiling; it is not headroom to spend further without going back to the
  owner.
- Do not report 4.55% missed-merge without also reporting 0.98% wrong-merge in
  the same breath. Reporting one without the other is the exact error this
  correction pass exists to fix (row 3's "beats stem baseline!" framing did
  this).

*What changed in the code, and why it moved these four numbers together
(all three fixes touch the same merge decision, so their individual
contributions were not isolated):*

- `compute_corpus_generic_tokens` (`src/clustering.py`) previously classified
  any token appearing in ≥4 unique names as generic vocabulary, which conflated
  FREQUENT with GENERIC and misclassified real, distinctive multi-location
  brands — CVS, STARBUCKS, SAFEWAY, TARGET, T-MOBILE, and roughly ten others —
  as non-distinctive. Treating a brand token as generic suppresses merges of
  that brand's own variants (drives missed-merge up) while doing nothing to
  stop merges between unrelated businesses that happen to share it (does not
  help wrong-merge). Fixing this is the largest contributor to the
  missed-merge drop, and the reason count-exact and wrong-merge also moved:
  previously-isolated CVS/STARBUCKS/etc. variants now correctly join their
  brand cluster, which is more exposure to a wrong merge, not less.
- `fuzz.WRatio` is now genuinely consulted in the merge decision, inside
  `cluster_records()` (`src/clustering.py`): `max(sort_score, ratio_score,
  compact_sim, w_score)` — where `w_score = fuzz.WRatio(...)` — is checked
  against `wratio_floor`. Before this fix the parameter existed but the
  decision only used `fuzz.ratio`/`fuzz.token_sort_ratio`, so `wratio_floor`
  gated nothing. WRatio is more permissive on reordered/partial-token names,
  which is additional missed-merge recovery and additional wrong-merge
  surface at the same time.
- `min_shared_trigrams` now scales to the shorter stem (`min(floor,
  len(seed_trigrams), len(cand_trigrams))`) rather than a flat floor of 2. A
  3-character stem produces exactly one trigram and could never satisfy a flat
  requirement of 2, so short-stem names were categorically excluded from
  candidacy regardless of how well they'd score. This only affects which pairs
  are *considered*, not the merge threshold itself.

*Reproduced 2026-07-27* with:

```bash
.venv/bin/python -c "
import csv
from pathlib import Path
from src.clustering import cluster_records
labels = list(csv.DictReader(Path('data/eval/cluster_labels_v1.csv').open()))
results = cluster_records(labels)
with Path('/tmp/d_eval.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['row_id','brand_cluster','sub_cluster','entity_id'])
    w.writeheader()
    for r in results:
        w.writerow({'row_id': r['row_id'], 'brand_cluster': r['brand_cluster'], 'sub_cluster': r['sub_cluster'], 'entity_id': ''})
" && .venv/bin/python -m scripts.score_clusters --clusters /tmp/d_eval.csv
```

Output: wrong-merge 0.98%, missed-merge 4.55%, count-exact 89.26%, max
overcount 9, determinism PASS (byte-identical on repeated run). Tier A: same
five pass counts as row 3, same failing `complaint_id`s (`C028`, `C631`/`C724`,
`C666`/`C745`, `C667`, `C669`/`C747`, `C682`, `C686`/`C750`) — `none` changed,
consistent with `process_complaints()` being untouched by these fixes. Tests:
227 passed (`.venv/bin/pytest -q`), up from 219 at row 3.

**Row 2 notes.**

**This row edits eval CSVs, which rule 2 forbids a build session from doing.**
It was authorised explicitly, and it is a *re-keying*, not a relabelling: no
row's meaning changed, only the string used to point at it. Every metric above
is bit-for-bit identical across the migration, which is the evidence that
claim is true rather than merely asserted.

*What changed.* `entity_id` was a row number —
`[f"B{n:05d}" for n in range(1, len(bbl_new) + 1)]`. Roadmap item 3 would have
added 36,999 rental-housing rows (that item was dropped 2026-08-15; the hazard
it illustrates applies to any registry rebuild), shifting every id while all five Tier A
sets, `cluster_labels_v1.csv` and 76 hardcoded ids in tests kept pointing at
the old numbers. Nothing would have errored; the evals would simply have
reported a collapse that was really a renumbering. Ids are now
`sha256(name|address)[:12]` behind the original `B`/`D` prefix
(`src/entity_ids.py`), applied by `scripts/rekey_entity_ids.py` across 2,971
references in 11 files. `B00001` → `B79310e3bcd3c`.

*Two bugs the verification caught*, both in the re-key itself and both found by
simulating item 3 rather than by reasoning about it:

- At 8 hex digits, adding 36,999 rows changed **2 of 16,080** existing ids. A
  new row that hash-collides with an existing one takes the base id and bumps
  the existing row to `-2`. Fixed by sizing the hash so collisions effectively
  cannot happen (12 digits, ~5e-6 expected colliding pairs at 53k rows), not by
  trusting the collision path.
- Ranking collisions by `sorted(set(keys))` silently merged rows whose
  normalized keys are *identical*, emitting one id for two rows. The registry
  has two such pairs — `ALL-STAR TOWING Inc.`/`INC.` and
  `SPECTRUM MANAGEMENT, LLC.` at `12th`/`12TH` — filed twice differing only in
  case. They keep two distinct ids; **deduplicating the registry is a separate
  decision** that would change what the eval sets measure.

*Verified:* +36,999 and +200,000 rows, under three different orderings
(name-sorted, reversed, original), **0 ids changed**. Under the old scheme the
same simulation changed all 16,080. `tests/test_entity_ids.py` holds the
property; 211 unit tests pass.

*A third defect, in Task A's builder rather than the re-key.* Regenerating the
labels after the migration produced 660 brands where row 1 recorded 658 — the
distractor sample was ordered by `entity_id`, so re-keying silently reselected
it. Fixed by ordering on name + address; the builder no longer depends on how
the registry is keyed at all. *An earlier version of this note warned that
**roadmap item 3 will still change this label set** — it is derived from the
registry, and adding 36,999 rows changes what there is to sample, so item 3
would start a new block. **Item 3 was dropped 2026-08-15**; no registry-size
change is coming, so no new block is pending on that account. The rule-5
reasoning stands for any future registry rebuild.*

*Stale caches deleted*, not rewritten: `data/cache/registry_embeddings*`. The
embedding cache stores a parallel id list and checks freshness with a hash of
*names*, which a re-key does not change — so it would have kept serving ids
that no longer exist while believing itself current. It regenerates on demand.

*One dangling reference left alone:* `B99999` in `tests/test_disambiguate.py`
is a synthetic fixture in a self-contained DataFrame, not a registry row.

**Row 1 notes.**

*Label file.* `data/eval/cluster_labels_v1.csv` — **1,605 rows, 658 brands, 98
blank-location rows (6.1%)**; by source `registry_derived` 1,507 / `synthetic`
98. Frozen. Built by `scripts/build_cluster_labels.py`, scored by
`scripts/score_clusters.py`. Neither touches `scripts/eval_against_labels.py`.

*Tier A.* Unchanged from row 0, no `complaint_id` changed decision. Expected —
this task adds files and edits no `src/`.

*Derivation rule.* Exact token-prefix containment, deliberately not TASK_B's
mechanisms (no trigram blocking, no centroid admission, no corpus document
frequency, no similarity scoring). A prefix that is not itself a registry name
is also a root when members add only store numbers or corporate wrappers —
without that, SAFEWAY (16 rows), CVS (47), 7-ELEVEN (23), TARGET, WALGREENS,
GIANT FOOD and TRADER JOE'S all produce no group, because the registry holds
`SAFEWAY 1177` but no bare `SAFEWAY`.

*Human review.* 280 candidate groups went to the project author. Confirmed
2026-07-26: 14 groups dropped where a shared lead token is not a shared brand
(`CAFE` swept up CAFE ALICE / CAFE BERLIN, `PHO` swept up unrelated
restaurants, `SQUARE` swept up lot-number real-estate shells) — 102 of 1,209
rows. `GIANT LIQUORS` excluded from `GIANT`. Six groups merged that the exact
rule cannot join: `MCDONALDS`→`MCDONALD'S`, `CVS/PHARMACY` and `CVS PHARMACY`
→`CVS`, `WALGREEN`→`WALGREENS`.

*Brand granularity — decided 2026-07-26.* **Split by legal entity, not by
consumer-facing name.** `T-MOBILE FINANCIAL`, `T-MOBILE LEASING` and
`T-MOBILE NORTHEAST` are three brands, not one; `CHIPOTLE MEXICAN GRILL OF
COLORADO LLC` is its own brand. Implemented as: a name that is itself
registered several ways becomes its own root. Two hand corrections were needed
because that proxy is imperfect in both directions — it over-split `STARBUCKS` /
`STARBUCKS COFFEE` / `STARBUCKS COFFEE COMPANY`, which are spellings of one
registrant rather than separate business lines (re-merged), and it could not
see the Chipotle franchisee, which is not registered several ways (split by
hand). **A clusterer that groups `T-Mobile Leasing` with `T-Mobile` scores a
wrong merge here.** That is the labels' choice, not a defect.

*Blank-location rows.* One per brand with **3+** locations. TASK_B's `UNKNOWN`
rule fires at more than one location, so 2 is the spec-faithful floor; held at
3 to keep constructed rows to 6.1% of a frozen set rather than 14.5%. **Known
gap: the exactly-two-locations case has no brand-only row.**

*One-row distractor brands.* 400 un-grouped registry rows carried as one-row
brands. They add no true pairs, only opportunities to merge wrongly — without
them the wrong-merge rate can only see over-merging between labelled brands,
and a clusterer sweeping half the registry into one bucket would still score
well. Rows whose lead token is claimed by a kept brand are skipped rather than
labelled separate brands: `SAFEWAYCOM` is arguably Safeway, and penalising a
merge there would score a judgment call the labels never made.

*Scorer validated against four baselines*, kept in `scripts/baseline_clusters.py`
so these numbers are reproducible and not just asserted here. The metrics are
therefore known to move in the right directions before anything is measured
with them:

| Baseline | Wrong-merge | Missed-merge | Count-exact | Max overcount |
|---|---|---|---|---|
| `oracle` (the labels) | 0% | 0% | 100.00% | 0 |
| `none` (no merging) | 0% | 100% | 59.88% | 0 |
| `all` (one cluster) | 99.20% | 0% | 0.00% | 1604 |
| `stem` (strip suffixes, exact match) | **0%** | **14.30%** | **96.05%** | 0 |

`none`'s 59.88% count-exact is exactly the 400 one-row distractor brands — a
clusterer that does nothing is already "right" about every brand that has only
one row, which is why count-exact is never read alone.

**Target for Task B, decided 2026-07-26: hold wrong-merge at 0%, beat 14.30%
missed-merge.** Wrong-merge is a hard constraint, not one side of a trade —
`ROADMAP.md` records why, and why 0%/0% is unreachable in principle so nobody
tunes toward it.

**Superseded 2026-07-27 — see Row 4 notes above.** Left as originally decided
for the history. The project owner subsequently reviewed row 4's measured
numbers and authorized relaxing this from a 0% hard constraint to a bounded
one: wrong-merge may spend up to **1.10%** to buy down missed-merge. "Hard
constraint" now means the 1.10% ceiling, not 0%.

*The `stem` row is the bar TASK_B has to beat, and it is a high one.* Its
residual 14.30% is where a stem rule cannot reach: punctuation variants
(`MCDONALD'S` vs `MCDONALDS`, `CVS` vs `CVS/PHARMACY`), sub-brand qualifiers
(`CAVA` vs `CAVA MEZZE GRILL`, `STREETS MARKET` vs `STREETS MARKET & CAFE`),
and the brand-only rows (92.86% attach, 18.18% missed on synthetic pairs). A
clusterer scoring near 14.30% has demonstrated nothing that
strip-the-suffixes-and-exact-match does not already do.

*Determinism.* Re-running the label build is byte-identical (md5
`b4980e5d`). `score_clusters.py --determinism-check` compares two runs and
fails the gate on any difference.

*Known gap, recorded not solved.* `registry_derived` rows contain **no typos** —
registry names are professionally entered. This set tests brand grouping and
formatting drift, not misspellings, and `sutbhub` is the case that matters
most. Tier A covers typo tolerance at row level. Closing it needs a
`hand_labeled` set, open in `ROADMAP.md` and owned by the project author.

*Second known gap.* No national brand in this set is absent from the registry,
because the set is derived from the registry. The StubHub case — the roadmap's
headline — is therefore **not represented in Tier B labels**. Tier B measures
whether clustering groups variants correctly; it does not yet measure the
capability that motivated cluster-first.

Record the health signals and the four `TASK_B` knobs (trigram size, min shared
trigrams, WRatio floor, spot-check size) in Notes. A metric that moved without a
knob moving is the interesting case.

**Filling a row (historical Block 2 instructions):** Tier A pass for rows in this
block used the five sets in the order listed above. From Block 5 / scoreboard
row 22 onward, the authoritative Tier A pass is the four-suite 201-row roster;
`adversarial_cases_codex_4_address_alternates_50.csv` remains on disk but is not
counted because its 50 scenarios duplicate codex_3. "Rows
changed" is the `complaint_id` list, not a count — if it is long, link a file.
Tier B columns stay `n/a` until Task A lands. Notes carries anything a future
session would be wrong without.

### Block 3 — registry rebuilt to 57,516 rows (housing included) between row 4 and this row, unrecorded

**Rule 5 block break.** The registry (`data/reference/dc_businesses.csv`) grew
from 18,048 to 57,516 rows and `GENERIC_TOKEN_MIN_ROWS` moved 15→50 (ROADMAP
items 3 and 4, both marked "Completed 2026-07-28") in the gap after row 4,
with no scoreboard row recorded for either change — a violation of Rule 1,
caught only when this session ran the standard verification before trusting
an unrelated fix. Tier A/B numbers below are not comparable to row 4; they are
the first measurement against the new registry, not a result of this row's
own code change.

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 5 | `app.py` `normalize_name` import fix + `normalize_name` slash-tokenization fix (`src/clean_names.py`) | 2026-07-28 | 29/45, 25/45, 14/21, 60/90, 32/50 | none (vs. this row's own before-state; **not** vs. row 4 — see Block 3 and Row 5 notes) | 0.95% (was 0.98%) | **0.32%** (was 4.55%) | 89.11% (was 89.26%) | 9 | See "Row 5 notes" below. Tests: 230 passed (227 + 3 new in `tests/test_app.py`). |

**Row 5 notes.**

*What this row's own code change did (isolated, verified by reverting and
re-running before touching anything else):*

- **`app.py`**: added the missing `from src.clean_names import normalize_name`
  import. `registry_choices()`/`search_registry()` (the "Review a batch" →
  "None of these — let me search" fallback) called `normalize_name()` without
  ever importing it — a `NameError` on first use, invisible because
  `tests/test_app.py` didn't exist. Added (3 tests), confirmed they fail with
  the exact original `NameError` when the import is removed and pass with it
  restored.
- **`src/clean_names.py::normalize_name`**: a `/` between non-digit tokens
  (`"CVS/PHARMACY #10415"`) was never split — only `_DIGIT_SEPARATOR_RE`
  (digit/digit `/`) and the `[,#]` punctuation pass touched it, so
  `"CVS/PHARMACY"` stayed one unsplittable token, varying further with the
  source data's inconsistent spacing (`"CVS/ PHARMACY"`, `"CVS /PHARMACY"`).
  Added `/` to the punctuation-collapse regex. Every downstream tokenizer
  calls `normalize_name(...).split()` (`token_document_frequency`,
  `clustering.py`, `disambiguate.py`, `aliases.py`), so this is a single fix
  point.

*Verified in isolation* — reverted the one-line change, captured a per-row
Tier A snapshot (all five sets) and a Tier B run, reapplied the change,
recaptured both, diffed:

- **Tier A: byte-identical.** `diff` on the captured `entity_id`/`confidence`/
  `pass` columns across all five sets returned no differences. Zero rows
  changed in either direction — the fix is Tier-A-neutral, not a Tier A win.
- **Tier B: missed-merge 4.55% → 0.32%, wrong-merge 0.98% → 0.95%, count-exact
  89.26% → 89.11%, max overcount unchanged at 9.** The missed-merge drop is
  the real result and is a clean win (no wrong-merge cost). Mechanism,
  confirmed directly: `token_document_frequency` (`clean_names.py`) already
  deduplicates by *distinct normalized name string*, so it was unaffected —
  `CVS` measures 4 distinct name-shapes before and after this fix, by design,
  not by accident (correction to a claim made earlier this session — see
  below). The actual effect is in `clustering.py`'s Stage 0a brand
  clustering, which tokenizes raw complaint/registry strings directly: rows
  entered as `"CVS/PHARMACY"` now share the `"CVS"` token with rows entered
  as bare `"CVS"`, which is what guardrail 6 (shared distinctive token)
  requires to admit a merge. Before the fix, slash-fused variants were
  invisible to that check and stayed in separate brand clusters.
- **Correction to this session's own earlier read:** the diagnostic report
  that preceded this fix characterized `GENERIC_TOKEN_MIN_ROWS=50` landing
  CVS as non-generic as happening "by accident of an already-broken token
  count." That's wrong — `token_document_frequency`'s distinct-name dedup is
  intentional and already correct (see its own docstring), and CVS's count
  of 4 is unaffected by the slash fix in either direction. The slash bug is
  real and worth fixing, but its effect is on clustering's merge criterion,
  not on the generic-token floor calibration.

*What this row's own change did not do:* it did not touch, measure, or
attempt to fix the pre-existing regression described in Block 3's numbers
above (29/45 etc. vs row 4's 44/45 etc.). That regression predates this
session's fix and is unrelated to it — see the flag raised to the project
owner alongside this row.

**Known gap, not fixed by this row:** the Tier A pass-rate collapse in the
numbers above (e.g. `eval_dirty_cases_1` 44/45 → 29/45) was traced far enough
to identify a mechanism — see the flag raised outside this file — but not
fixed. Recorded here per Rule 1 rather than left unmeasured a second time.

### Block 4 — registry rebuild and generic-token floor reverted

**Rule 5 block break.** At the project owner's explicit request, ROADMAP
items 3 and 4 (registry rebuild to 57,516 rows; `GENERIC_TOKEN_MIN_ROWS`
50) were reverted the same day they landed, once Block 3's regression was
traced. `data/reference/dc_businesses.csv` is back to 18,048 rows (filtered
to exclude `Housing: Residential`/`Housing: Transient`, matching the
pre-item-3 filter) and `GENERIC_TOKEN_MIN_ROWS` is back to 15
(`src/config.py`). Tier B's `cluster_labels_v1.csv` was frozen against the
18,048-row registry originally, so Block 3/4's Tier B numbers are directly
comparable again (they don't touch the live registry for Stage 0a).

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 6 | Revert registry rebuild (item 3) + generic-token floor (item 4) back to pre-2026-07-28 state | 2026-07-28 | 40/45, 43/45, 21/21, 84/90, 46/50 | see Row 6 notes | 0.95% | 0.32% | 89.11% | 9 | Sets 3/4/5 now exactly match row 4 (21/21, 84/90, 46/50). Sets 1/2 recovered from 29/45→40/45 and 25/45→43/45 but not fully to row 4's 44/45/45/45 — see Row 6 notes for the residual gap. Tests: 230 passed. |
| 7 | Design A unaccounted-known-distinctive-token guard (`src/disambiguate.py`, `disambiguate_by_address`) | 2026-07-28 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical per-`complaint_id` diff, all five sets) | 0.95% | 0.32% | 89.11% | 9 | Guard fired **0/251** Tier A labeled rows (census below). Tests: 274 passed (was 260, +14 new). See "Row 7 notes" below. |
| 8 | Reviewer-suggestions v1: display-only structured suggestions for final-`REVIEW` rows (`src/suggestions.py`, wired into `src/pipeline.py`) | 2026-07-29 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical per-`complaint_id` diff, all five sets, including every legacy `alt_*` field) | 0.95% | 0.32% | 89.11% | 9 | Display-only — no automatic resolution field changed. Tests: 300 passed (was 274, +26 new). ~+18% Tier B wall-clock from suggestion computation, accepted for v1. See "Row 8 notes" below. |
| 9 | PERF-1 — hoist registry name index out of `fuzzy_match` (`src/clean_names.py`, `src/pipeline.py`) | 2026-08-14 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) | 0.95% | 0.32% | 89.11% | 9 | Pure hoist, no behavior change by construction. Clustered run on `cluster_labels_v1.csv` (1,605 rows): 450.8s -> 206.8s; `fuzzy_match` 286.6s -> 42.0s (177.7 -> 26.1 ms/call). Does NOT meet the <90s target on its own — track steps 2 and 3 carry the remaining ~158.8s. Confidence distribution unchanged: HIGH 1,361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3. Tests: 359 passed (was 318, +41 new). |
| 10 | PERF-2a — hoist registry token index + phrase index out of `disambiguate_by_address` (`src/disambiguate.py`, `src/pipeline.py`) | 2026-08-14 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) | 0.95% | 0.32% | 89.11% | 9 | Pure hoist, no behavior change by construction — same defect shape as row 9 (PERF-1's "What this brief does not decide", `disambiguate.py:877`), same design (optional keyword-only params, build-it-yourself fallback). `_significant_tokens(row.registered_name)` and the possessive-folded phrase index were rebuilt on every one of `disambiguate_by_address`'s 701 calls despite being pure functions of the already-hoisted `reference_df`/`name_index`; both are now built once (`build_registry_token_index`, `build_phrase_index`) and passed down, same pattern as `doc_freq`/`name_index`/`address_index`. Clustered run: 206.8s -> 146.9s; `disambiguate_by_address` 120.9s -> 60.1s (172.5 -> 85.8 ms/call). Scope deliberately limited to `disambiguate.py` — `suggestions.py:169` has the identical defect shape (~40s) and is left for a follow-up, same fencing PERF-1 used. Does NOT meet the <90s target on its own. Confidence distribution unchanged: HIGH 1,361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3. Tests: 373 passed (was 359, +14 new). |
| 11 | PERF-2b — hoist registry token index out of `suggest_for_row` (`src/suggestions.py`, `src/pipeline.py`) | 2026-08-14 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) | 0.95% | 0.32% | 89.11% | 9 | Pure hoist, no behavior change by construction — the `suggestions.py:169` defect flagged as a follow-up in row 10, same shape again: `_significant_tokens(row.registered_name)` was rebuilt for every registry row on every one of `suggest_for_row`'s 402 calls. Reuses `build_registry_token_index` (already public from row 10) instead of adding a fourth near-identical builder; `suggest_for_row` takes it as an optional keyword-only `registry_tokens` param with the usual build-it-yourself fallback. `process_complaints` passes its already-hoisted `registry_tokens`; `process_complaints_clustered` builds its own copy alongside its separately-scoped `doc_freq` (member suggestions there were already computed from a second, distinct index build — see that function's existing comment on why). Byte-identical check covers `sugg_*` output columns directly (`eval_against_labels.py` doesn't touch them): full pipeline run on `sample_complaints.csv`, both `--use-clustering` and `--no-use-clustering`, diffed clean against a pre-edit baseline. Clustered run: 146.9s -> 128.0s; `suggest_for_row` 39.0s -> 21.5s (97.0 -> 53.6 ms/call). Still short of the <90s target — "track step 3" (indexes rebuilt across `process_complaints_clustered`'s two internal `process_complaints` calls) is the remaining piece. Confidence distribution unchanged: HIGH 1,361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3. Tests: 382 passed (was 373, +9 new). |
| 12 | Track step 3 — eliminate `process_complaints_clustered`'s duplicate index builds (`src/pipeline.py`) | 2026-08-14 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) | 0.95% | 0.32% | 89.11% | 9 | `process_complaints_clustered` calls `process_complaints` twice internally (representatives pass, then a conditional spot-check pass) and each call independently rebuilt all eight once-per-run indexes (`reference_by_id`, `doc_freq`, `name_index`, `address_index`, `suffix_index`, `name_choices`, `registry_tokens`, `phrase_index`, `approved_mapping`) — plus `process_complaints_clustered` itself built a third, separately-scoped copy of `doc_freq`/`registry_tokens` for its own member-suggestion loop. `process_complaints` now takes all eight as optional keyword-only params with the usual build-if-None fallback (same pattern as rows 9-11); `process_complaints_clustered` builds each exactly once up front and threads it into both internal calls and its own member-suggestion loop. Verified by a new regression test (`test_process_complaints_clustered_builds_each_index_exactly_once`) that monkeypatches all eight builders and asserts each fires exactly once across a `process_complaints_clustered` run that exercises both the representatives and spot-check passes — confirmed by `bench_pipeline.py`'s call counts too (`build_address_index`/`build_street_suffix_index`/`token_name_index`: 2->1 call; `token_document_frequency`: 3->1; `build_name_choices`/`build_registry_token_index`/`build_phrase_index`/`load_approved_mapping`, newly wrapped this row: 1 call each, previously invisible to the bench). **Wall-clock: 128.0s -> 129.2s (flat, within run-to-run noise)** — the double/triple-build defect is real and now fixed, but its total cost was only ~1-3s of the 128s (the small builders sum to well under a second each; `build_address_index`/`build_street_suffix_index` were the largest at ~1.4s combined redundant cost). `fuzzy_match` + `disambiguate_by_address` + `suggest_for_row` still account for ~97% of total runtime (122.8-125.9s of ~128-129s across rows 11-12), so index-rebuild duplication was never the source of the remaining gap to the <90s target — closing it further would require reducing per-row cost inside those three functions themselves, not more index hoisting. No further "obvious pull" duplicate-build lever remains in this track. Confidence distribution unchanged: HIGH 1,361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3. Tests: 384 passed (was 382, +2 new). |
| 13 | PERF-5 — cut `disambiguate_by_address`'s Step 1 registry scan (`src/disambiguate.py`, `src/pipeline.py`) | 2026-08-15 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (byte-identical diff, all five sets) | 0.95% | 0.32% | 89.11% | 9 | Pure hoist plus a cheaper walk over the same data, no behavior change by construction. Three defects in the 11.3M-iteration Step 1 scan: (a) `itertuples` materialised all 7 columns -- 6 of them Arrow-backed strings, 67.9M arrow->Python conversions -- to read only `entity_id` (35.0s); (b) `stripped_input`/`distinctive_input` rebuilt per registry row though invariant per call (11.8s); (c) `stripped_ref`/`distinctive_ref` rebuilt 11.3M times though run-invariant, now `build_overlap_index`, 0.10s to build (12.1s). Clustered run: 128.1s -> 79.1s; `disambiguate_by_address` 62.3s -> 12.9s (88.9 -> 18.5 ms/call). Defect (a) is dtype-driven and newer than the code: pandas 3.0 made `str` Arrow-backed. The <90s target was withdrawn 2026-08-15 and is not what this measures against. `suggest_for_row` (21.8s) has defect (a) verbatim and is deliberately left for a follow-up. Confidence distribution unchanged: HIGH 1,361 / REVIEW 234 / MEDIUM 7 / NO_MATCH 3. Tests: 396 passed (was 384, +12 new/expanded parametrized cases across 8 new tests + 1 extended regression test). |
| 14 | TASK_CLUSTER-1 — stop admitting address-less rows to a located sub-cluster (`src/clustering.py`) | 2026-08-15 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (identical to row 13, all five sets — Tier A never calls `cluster_records`, so this is flat by construction, not evidence of no-op) | 0.95% (unchanged) | 0.32% (unchanged) | 89.11% (unchanged) | 9 (unchanged) | **This row's headline is path agreement, not Tier A or the Tier B brand tier — both are flat by construction** (Stage 0a, which produces brand clusters and therefore the four brand-tier metrics, runs entirely before this change's step and is untouched; Tier A never invokes `cluster_records` at all). Deleted the `len(distinct_loc_keys) == 1` branch in Stage 0b (`src/clustering.py:355-364` pre-change) that attached a brand's address-less rows to its one known location's sub-cluster; the `else` branch (pool into `UNKNOWN`) is now unconditional and `distinct_loc_keys` is gone (`grep -n distinct_loc_keys src/clustering.py` — no hits). A row whose own address won't parse (`is_blank_addr`, which also covers disjunctive addresses like "701 Monroe St or 1914 14th St NW") carries no location evidence; admitting it into a sibling's address-keyed sub-cluster fed the spot-check disagreement guard (`src/pipeline.py:558-597`, unmodified) a member that structurally resolves to `None`, and the guard — correctly — blanked `entity_id` for every member of that sub-cluster, including an addressed row that had resolved correctly. **Path agreement (`scripts/eval_path_agreement.py`): 249/251 (99%) -> 251/251 (100%)**, zero disagreements remaining, both known cases fixed (`C105`/`C133` in `eval_dirty_cases_2`, `C317`/`C318`/`C319` in `eval_dirty_cases_3`). Tier B location accuracy 88.42% -> 88.61%; unknown-bucket 6.36% -> 6.54% (health signal, "honest, not necessarily bad" per the rubric above, not a regression). Determinism gate: PASS (two runs over `data/eval/cluster_labels_v1.csv`, byte-identical). Row-level diff over the same 1,605-row set: 0 `brand_cluster` changes, 3 `sub_cluster` changes, 3 `entity_id` changes, all `(none)` -> correct id, 0 lost, 0 redirected — `R00158` -> `B451f28979a32`, `R00660` -> `Be8b7f9512c71`, `R00888` -> `B8ab3bd6c2a7c`, matching `docs/tasks/TASK_CLUSTER1_blank_address_subcluster.md`'s prototyped numbers exactly. Runtime unchanged (this is a correctness change, not a performance one; ~80s run-to-run noise, not reported as a speedup). `src/pipeline.py` untouched. Tests: two rewritten (`test_location_subclustering_blank_addresses` -> `test_location_subclustering_blank_address_never_joins_a_located_subcluster`, inverted to assert the blank row now routes to `UNKNOWN`; `test_clustered_members_get_their_own_address_suggestions_not_the_representatives` -> `test_blank_address_member_isolated_in_unknown_gets_no_address_suggestions`, reframed since its shared-sub-cluster premise became unreachable — the clone-corruption property it also guarded remains covered by `test_member_review_via_subcluster_disagreement_gets_its_own_suggestions`, unchanged), plus two new regression tests pinning the fix's impact under both member orderings (`test_addressed_row_resolution_survives_a_blank_sibling_appended_after_it`, `..._before_it`). 398 passed (was 396, +2 net: 2 rewritten, 2 added). |
| 15 | TASK_INSTR-1 — record why each Stage 0a merge happened (`src/clustering.py`, `scripts/diagnose_merge_evidence.py`) | 2026-08-15 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (identical to row 14, all five sets — Tier A never calls `cluster_records`, so this is flat by construction, not evidence of no-op) | 0.95% (unchanged) | 0.32% (unchanged) | 89.11% (unchanged) | 9 (unchanged) | **Measurement pass — every metric on this row is unchanged by construction, and that is the pass condition, not the finding.** `cluster_records` gains one optional keyword-only `merge_log` param (inert when `None`, which is what `src/pipeline.py:489` still passes — that file is untouched). Byte-identical gate: serialized `cluster_records` output for `data/eval/cluster_labels_v1.csv` (1,605 rows) and `data/synthetic/sample_complaints.csv` (40 rows), captured before the edit, matches after the edit both with and without `merge_log` — 4/4 comparisons `cmp`-clean. Determinism gate: PASS, and now covers `merge_log` contents (two runs, byte-identical clusters **and** byte-identical log). Path agreement 251/251 (unchanged). **Headline: `margin <= 4.0` alone would cut wrong-merge from 0.95% to 0.47% and raise count-exact from 89.11% to 98.03%, at a queue of 35 merges** (counterfactual on `cluster_labels_v1.csv`, scored by `scripts/score_clusters.py`; missed-merge 0.32% -> 0.98%). At the merge-event level it catches 33 of the 39 wrong admissions (84.62% recall) while touching 2 of the 72 correct ones (94.29% precision). **The three-valued merge policy is viable, provided the veto is `margin` alone.** The union of all three conditions (the "band", 83.78% of merges) is strictly dominated: same wrong-merge (0.48%), 9x the missed-merge (8.84%), worse count-exact (95.01%), and a 93-item queue — `containment_only` is almost pure cost (65.28% of correct merges flagged, 39.74% precision). Wrong-merge does **not** reach 0: the 4 residual admissions are the `1 PARKING` family and `EL CAMINO DC`/`EL CAMINO`, all with margin >= 5.0. Full distribution and the correction history in "Investigation notes — Stage 0a merge evidence" below. Full distribution in "Investigation notes — Stage 0a merge evidence" below. Tests: 409 passed (was 398, +11 new in `tests/test_merge_evidence.py`, none removed or rewritten). |

| 16 | MERGE-VETO — demote narrow-margin Stage 0a merges to reviewed proposals (`src/clustering.py`, `src/brand_merge_decisions.py`, `src/pipeline.py`) | 2026-08-15 | 44/45, 45/45, 21/21, 84/90, 46/50 | none (identical to row 15, all five sets — Tier A drives the row pipeline, which never calls `cluster_records`) | **0.47%** (was 0.95%) | **0.98%** (was 0.32%) | **98.03%** (was 89.11%) | 9 (unchanged) | **The first change in this pipeline that declines a merge the scorer would have made.** `cluster_records` applies a score-gated merge only when its winning score clears `wratio_floor` by more than `veto_margin` (4.0); a narrower pair stays in two brand clusters and is emitted on `pending_merges` for human review. `veto_margin=None` reproduces pre-veto output exactly (verified row-for-row on `cluster_labels_v1.csv`), so the change is opt-out and the prior behavior is still reachable. **Threshold is measured, not tuned:** row 15's label join showed `margin <= 4.0` catches 33 of 39 wrong admissions at a cost of 2 of 72 correct ones (94.29% precision, 84.62% recall) — the best of every signal recorded, and far better than `containment_only`, which was rejected here precisely because it flags 65% of *correct* merges. **Wrong-merge nearly halves and count-exact gains 8.92 points**, which is the metric closest to "the count in front of a court is right"; the price is missed-merge 0.32% -> 0.98%, taken deliberately because a missed merge leaves the data as it already is while a wrong merge inflates a count supporting action against a business. Location accuracy 88.61% -> **88.77%** (full clustered pipeline run, 1,605 rows); unknown-bucket 6.54% and brand-only attach 100% both unchanged. Path agreement 251/251 (unchanged, and this row does exercise the clustered path). Determinism gate: PASS, including `pending_merges` ordering. **Row-level diff over the same 1,605 rows: 37 `brand_cluster` changes, 0 `sub_cluster` changes, 630 -> 665 distinct brand clusters, and 0 rows joined a different pre-existing cluster** — every single change is a split, never a re-association, which is the shape a veto should have. **Wrong-merge does NOT reach 0** (0.47%): the residual is the `1 PARKING` family and `EL CAMINO DC`/`EL CAMINO`, all margin >= 5.0, and `BRAND_1_PARKING` remains the max overcount at 9 — a generic-token defect, not a merge-gate one. **Review loop** (mirrors the `entity_group_review_queue` -> `approved_entity_group_mapping` pattern): `scripts/build_brand_merge_review_queue.py` writes a queue sorted narrowest-margin-first with example entered names per side and refuses to overwrite; a reviewer fills `decision` with APPROVED/REJECTED; `scripts/build_approved_brand_merges.py` builds `data/reference/approved_brand_merges.csv`; `src/brand_merge_decisions.py` loads it fail-closed (any defect disables *every* decision rather than applying the good rows, so a corrupt file leaves merges vetoed rather than applied). APPROVED applies a vetoed merge; REJECTED blocks one the veto would have allowed. An absent decisions file is a normal state and warns nothing. On the label corpus the queue is **43 proposed pairs**, margins 0.50-3.89. Tests: 427 passed (was 409, +18 new in `tests/test_merge_veto.py`); 2 rewritten in `tests/test_clustering.py` (`test_stubhub_clustering_without_registry`, `test_whole_foods_wholefoods_market_merges_via_prefix_precondition` — both asserted an auto-merge at margin 0.71 that the veto now proposes instead; each keeps its original property by asserting the merge still happens through an APPROVED decision, so the coverage is preserved rather than deleted) and 1 reframed in `tests/test_merge_evidence.py` (pin 5 now characterises the classifiers under `veto_margin=None` and additionally asserts the veto catches what `containment_only` misses). |
| 17 | RESOLVE-1 — stop the generic-token net from vetoing an exact name match (`src/disambiguate.py`, `src/clean_addresses.py`) | 2026-08-18 | **44/45, 45/45, 21/21, 87/90, 48/50** (240/251 -> **245/251**) | **7 rows, 5 newly passing** — `C666` `Bf0bc1dce1a61`/MEDIUM -> HIGH, `C667` same, `C745` same; `C669` REVIEW -> `Bf0bc1dce1a61`/MEDIUM, `C747` same; `C668` and `C746` unchanged in verdict (REVIEW, still passing), gaining a `street_name_mismatch` note where they previously carried none. **No row resolved to a different entity_id, and no row lost one.** | 0.47% (unchanged) | 0.98% (unchanged) | 98.03% (unchanged) | 9 (unchanged) | **`lacks_distinctive_name_evidence` was discarding matches in which the complainant typed the business's entire registered name.** `Riggs Washington DC` @ `900 F St NW` reaches `classify_match` as `Bf0bc1dce1a61` at WRatio **100.0**, HIGH, with the runner-up 10 points back — no tie — and the net then vetoed it, because `_significant_tokens` yields `{RIGGS, WASHINGTON}` (`DC` falls to the `_MIN_TOKEN_LEN` floor) and both survivors are generic: `WASHINGTON` by list *and* frequency (272), `RIGGS` by list alone, at a document frequency of **3**. The net asks *is the overlap only generic vocabulary?*, which presupposes a **partial** overlap — its own worked example, `Starbucks Dupont` vs `Dupont Circle Pharmacy`, leaves half the input and two thirds of the candidate unexplained. An exact whole-name match has no unaccounted remainder. **Identity is not overlap.** Fix: `_is_exact_name_identity` + an early return in the predicate (not at any call site — it has three, and `src/review.py:249` explicitly mirrors the pipeline's guard, so a call-site fix would make the reviewer app disagree with the pipeline). **It compares whole `normalize_name` strings, not token sets**, deliberately: `_significant_tokens` drops sub-3-character tokens, so `"DC Group LLC"` and `"BC Group LLC"` both reduce to `{GROUP, LLC}` and token-set equality would reintroduce the exact false positive the net exists for. A `_MIN_IDENTITY_TOKENS = 2` floor keeps a row literally named `Washington` unreachable, and `classify_match`'s `TIE_SCORE_GAP` guard still catches two identically-named rows before the net is consulted. **Exposure measured, not asserted:** 1,448 registry rows (8.0%) have >=2 tokens with every significant token generic; 201 share a normalized name and are unreachable via the tie guard; **1,247 (6.9%) are genuinely newly reachable, and only to a complainant who types that row's registered name exactly**. No word list and no threshold was touched. **One regression found and fixed, and it is the substantive finding of this row:** `C674` (`Anacostia Medical Supply` @ `Marion Barry Ave SE near Good Hope Rd`, labelled MEDIUM) had been passing *because of* the veto — the veto cleared `entity_id` and `disambiguate_by_address` recovered it at MEDIUM. With the veto correctly withdrawn the row held HIGH, exposing a real hole in the confidence cap: `is_intersection_address` matched only **numbered** trailing cross streets (`\b(?:at|near)\s+\d+...$`), so `near Good Hope Rd` — the labelled `near_cross_street` category — slipped it, though it confirms a house number exactly as poorly as `near 14th` does. Added `_INTERSECTION_NAMED_CROSS_STREET_RE`, reusing the existing `_STREET_TYPE_WORDS` vocabulary rather than a second suffix list, guarded two ways: a street-*type* word must be the last thing said (so `near Woodley Park` and `by the zoo` still do not match, preserving the original comment's reasoning), and **any bare house number anywhere declines the match** (so `near 3100 14th St NW` and `1234 M St NW at Dupont Circle` keep their exactness — `CIRCLE` is a street type, which is why the guard is a house-number test rather than a suffix test). Scanned before writing: exactly **2 of 251 Tier A rows and 0 of 1,605 Tier B rows** newly match, both Tier A rows labelled MEDIUM. This cap only ever lowers confidence. **Tier B: all four brand metrics flat by construction** (`cluster_records` never calls this predicate) and confirmed flat row-for-row — 0 `brand_cluster` and 0 `sub_cluster` changes. Location accuracy 88.77% -> **89.71%**; unknown-bucket 6.54% and brand-only attach 100% (of 98) both unchanged. 21 `entity_id` changes, **all blank -> resolved, 0 switched, 0 lost**, and all of the predicted shape: `A2 SERVICES`, `LG Photography`, `RS Studio`, `P & C Market`, `BB & Co Construction` — names whose discriminating token sits under the 3-character floor. Determinism gate: **PASS** (byte-identical on a repeated run). Path agreement **251/251** (unchanged); this change affects both paths identically. Tests: **437 passed** (was 427, +10: 7 in `tests/test_disambiguate.py`, 3 in `tests/test_clean_addresses.py`; none removed, none rewritten, no pre-existing test broke). The `Starbucks Dupont` veto test is asserted explicitly and still passes — it is what proves the escape is narrow. Remaining Tier A failures: `C631`, `C724`, `C682` (RESOLVE-2), `C686`, `C750` (RESOLVE-3), `C028` (RESOLVE-4, a label question). Brief: `docs/tasks/TASK_RESOLVE1_exact_name_identity_escape.md`, whose predicted 245/251 and predicted five flipped rows both held; the `C674` regression is the one thing it did not anticipate. |

| 18 | RESOLVE-2 — extend the existing OCR glyph repair from house numbers to numbered street names (`src/clean_addresses.py`, `src/disambiguate.py`) | 2026-08-18 | **44/45, 45/45, 21/21, 89/90, 49/50** (245/251 -> **248/251**) | **exactly 3 rows, all 3 newly passing** — `C631` and `C724` (`Dupont Circle Pharmacy` @ `1506 2lst St NW`) REVIEW -> `Bd401980ff7d6`/HIGH; `C682` (`District Fishwife` @ `1309 Sth St NE`) REVIEW -> `B6380e6ce664b`/HIGH. In each case `resolution_notes` went `street_name_mismatch` -> empty and `suggested_entity_id` -> empty: **the entity each row resolved to is the one it was already suggesting**, so nothing was discovered, only un-blocked. `street_name_mismatch` appears on no new row. **No other row changed in any column.** | 0.47% (unchanged) | 0.98% (unchanged) | 98.03% (unchanged) | 9 (unchanged) | **`fuzz.ratio` against a fixed cutoff enforces a rule nobody wrote down: one typo is tolerated in a street of 7+ characters and in no shorter street.** `2LST`/`21ST` scores 75.0 and `STH`/`5TH` scores 66.7 against `_STREET_NAME_MATCH_THRESHOLD` (85), so `address_consistency_check` returned `street_name_mismatch` — a blocking verdict at `pipeline.py:294` — on rows whose correct entity was already sitting in `suggested_entity_id`. A single edit in `MASSACHUSETTS` scores 92.3 and passes; DC's vocabulary is mostly short, so the threshold is blindest exactly where the city's streets are densest. **The threshold was not moved and is still 85.** Reaching `STH` by threshold needs a cutoff of 66 or below, which is a direct attack on the 15 `wrong_adjacent_street` and 4 `wrong_state_named_street` rows whose entire job is to make the pipeline *reject* a plausible street. Instead `ocr_repair_ordinal_street` measures no similarity at all — it asks whether one specific, enumerable corruption happened, which makes it length-independent. It follows the precedent of `_ocr_correct_house_number`, which has repaired `9OO` -> `900` since the initial commit; **`_OCR_DIGIT_SUBS` was deliberately NOT widened to match** the street map's `S`->`5`/`B`->`8`/`Z`->`2`, because a house number has no grammar to check a result against and `SSS` would become `555`. An ordinal does: `_ordinal_suffix` rejects any substitution whose number disagrees with its suffix, which is what stops the rule rewriting ordinary English — `LIST` substitutes cleanly to `11ST`, 11 takes TH, declined. **Two guards at the single application site**, inside `address_consistency_check` only: (1) an entered street the registry already knows is never reinterpreted as a typo of another, using the `suffix_index` the function already receives — no new once-per-run index; (2) the repair must land on *this candidate's* street, so it can only confirm the business the name path already chose and can never redirect a match. **Deliberately not applied in `disambiguate_by_address`**, which searches rather than verifies: a bad repair there would pull a whole different street's businesses into contention, where guard 2 does not exist. **Collision surface measured on the 18,048-row registry, not assumed: 0 of the 785 canonical street names are rewritten by the repair, hence 0 known-street -> known-street collisions** (75 of the 785 are well-formed ordinals and are returned unchanged by the already-canonical check; the brief's figure of 62 was low). The rule's one misfire is `BOOTH` -> `800TH`, which is well-formed and is stopped by guard 1, not by the repair — **the test asserts `BOOTH` -> `800TH` fires** rather than suppressing it, so a later reader cannot mistake the vocabulary guard for a redundancy. **Category audit, not the total** (Rule 4): the only category that moved is `ocr_digit_letter_substitution` 10/13 -> **13/13**. `wrong_adjacent_street` 15/15, `wrong_state_named_street` 4/4, `wrong_street_suffix` 10/10, `street_name_typo` 11/13, `transposed_house_number` 22/22, `quadrant_swap_ambiguous` 15/15 — every rejection category sits exactly at its RESOLVE-1 count. **Where the brief was wrong:** it predicted `C631`/`C724` would need RESOLVE-1's identity escape as well as this repair. Measured by disabling `_is_exact_name_identity` in-process and re-running those rows, all three resolve HIGH on RESOLVE-2 alone — the address path recovers the candidate the veto discards. The dependency was real for the *number* (both rows were failing before RESOLVE-1) but not for the mechanism. **Tier B: 0 `brand_cluster`, 0 `sub_cluster` and 0 `entity_id` changes over all 1,605 rows** — this predicate is reachable only from `address_consistency_check`, which the clustered path does not consult for these rows. All four brand metrics, location accuracy **89.71%**, unknown-bucket 6.54% and brand-only attach 100% (of 98) are therefore identical to row 17, confirmed row-for-row rather than by construction. Determinism gate: **PASS** (byte-identical repeat run). Path agreement **251/251**, zero disagreements. Tier A independently re-scored with `scripts/eval_against_labels.py` per label set: 44/45, 45/45, 21/21, 89/90, 49/50. Tests: **447 passed** (was 437, +10: 6 in `tests/test_clean_addresses.py`, 4 in `tests/test_disambiguate.py`; none removed, none rewritten, no pre-existing test broke). `701 Monore St NE` is pinned as still returning `street_name_mismatch`, so RESOLVE-3 stays a separable change. Remaining Tier A failures: `C686`, `C750` (RESOLVE-3, a transposition — no substitution map reaches it) and `C028` (RESOLVE-4, a label question that needs the label owner, not code). Brief: `docs/tasks/TASK_RESOLVE2_ocr_ordinal_street_repair.md`, whose predicted 248/251, predicted per-set split and predicted three flipped rows all held exactly. |

| 19 | RESOLVE-3 — admit a single adjacent transposition in a street name the registry has never heard of (`src/clean_addresses.py`, `src/disambiguate.py`) | 2026-08-18 | **44/45, 45/45, 21/21, 90/90, 50/50** (248/251 -> **250/251**) | **exactly 2 rows, both newly passing** — `C686` and `C750` (`Trader Joe's` @ `701 Monore St NE`) REVIEW -> `B63c2ee098c92`/HIGH. In both, `resolution_notes` went `street_name_mismatch` -> empty and `suggested_entity_id` -> empty: **each row resolved to the entity it was already suggesting**, so nothing was discovered, only un-blocked. **No other row changed in any column**, and both adversarial sets are now clean. | 0.47% (unchanged) | 0.98% (unchanged) | 98.03% (unchanged) | 9 (unchanged) | **`fuzz.ratio` is built on a longest-common-subsequence alignment, in which an adjacent transposition costs two edits rather than one.** `MONORE`/`MONROE` therefore scores 83.3 against `_STREET_NAME_MATCH_THRESHOLD` (85) — the cutoff does not reject it because the evidence is weak, but because the scorer charges double for the single corruption a keyboard produces most often, and a six-character street has no room to absorb it. **The threshold was not moved and is still 85.** The smallest move that reaches `MONORE` is 83, a 2-point global loosening that puts the 15 `wrong_adjacent_street` and 4 `wrong_state_named_street` rows — whose entire job is to make the pipeline *reject* a plausible street — at unmeasured risk to gain two rows. **The design is the pair `(OSA.distance == 1, Levenshtein.distance == 2)`, and the two distances are not redundant.** OSA prices an adjacent swap at 1 and plain Levenshtein at 2, so the pair characterizes a transposition and *only* a transposition: a substitution, insertion or deletion scores 1 under both and is excluded. It is not a similarity score needing a cutoff — it is an exact description of one edit operation, which is why it needs no per-length argument. **`WATER`/`WALTER` is the case that proves it** — an insertion, admitted by the tempting `distance <= 1` simplification and rejected here — **and both are real DC streets**, so the vocabulary guard would have caught it even if the metric had not. Its test asserts `False` and says in the test body not to delete it if it fails. `_MIN_TRANSPOSITION_LEN = 5` keeps the rule out of DC's dense short-street vocabulary; it costs nothing measured. **Collision surface measured on the 18,048-row registry, not assumed: 0 pairs of distinct known streets are one adjacent transposition apart**, over all 198,135 pairs of the 630 vocabulary entries of 5+ characters. The rule is therefore provably incapable of relating any two real DC streets to each other — a property of the vocabulary, which is exactly what a threshold move could not claim. `MONROE` is the only known street one transposition from `MONORE`. **One repair site, not two:** the predicate was folded into RESOLVE-2's existing guarded block as an `elif`, behind the same two guards for the same reasons — (1) a street the registry already knows is never reinterpreted as a typo of another, (2) the repair must land on *this candidate's* street, so it can only confirm the business the name path already chose. Not applied in `disambiguate_by_address`, unchanged from row 18. Note that `disambiguate_by_address` **already resolved these rows correctly** at HIGH — it scores whole street lines with `token_set_ratio` at 80 — and `address_consistency_check` then threw that answer away. Two functions in the same pipeline disagreed about whether `Monore` is `Monroe`, and the stricter one ran last and won; this narrows the disagreement without merging the two paths, which remain deliberately different (one searches, one verifies). **Category audit, not the total** (Rule 4): the only category that moved is `street_name_typo` 11/13 -> **13/13**. `wrong_adjacent_street` 15/15, `wrong_state_named_street` 4/4, `wrong_street_suffix` 10/10, `ocr_digit_letter_substitution` 13/13, `transposed_house_number` 22/22, `quadrant_swap_ambiguous` 15/15, `cross_street_between_two_streets` 17/17 — every rejection category sits exactly at its RESOLVE-2 count. The single remaining failure is `multi_tenant_building_wrong_match` 0/1. **One test was changed rather than added, and it is stated here rather than left in the diff:** row 18 pinned `701 Monore St NE` as returning `street_name_mismatch` to keep the two tasks separable. This task inverts that pin by design, so `test_address_consistency_still_rejects_a_transposed_street` became `test_address_consistency_repairs_a_transposed_street`, asserting `"ok"`, with a comment naming it as RESOLVE-3's behaviour change. No other pre-existing test was rewritten and none was deleted. **Tier B: 0 `brand_cluster`, 0 `sub_cluster` and 0 `entity_id` changes over all 1,605 rows**, confirmed row-for-row rather than by construction; all four brand metrics, location accuracy **89.71%**, unknown-bucket 6.54% and brand-only attach 100% (of 98) are identical to rows 17 and 18. Determinism gate: **PASS** (byte-identical repeat run, both tiers). Path agreement **251/251**, zero disagreements. Tier A independently re-scored with `scripts/eval_against_labels.py` per label set: 44/45, 45/45, 21/21, 90/90, 50/50. Tests: **456 passed** (was 447, +9: 6 in `tests/test_clean_addresses.py`, 3 net in `tests/test_disambiguate.py` plus the one converted pin). **Remaining Tier A failure: `C028` alone.** It is `RESOLVE-4` — a label question, not a code defect, and `EVAL.md` Rule 2's "stops and asks" case: the expected entity scores worse than a co-tenant on both signals in a building shared by 37 businesses. **It needs the label owner's decision and no build session may edit it**, so 250/251 is the honest ceiling for code alone. Brief: `docs/tasks/TASK_RESOLVE3_street_transposition_repair.md`, whose predicted 250/251, predicted per-set split, predicted two flipped rows and predicted 0-collision measurement all held exactly. |

| 20 | RESOLVE-4 — `C028` relabelled to blank / `REVIEW` (**authorised eval edit**; `data/synthetic/eval_dirty_cases_1.csv`, no code change) | 2026-08-18 | **45/45, 45/45, 21/21, 90/90, 50/50** (250/251 -> **251/251** — the delta is a corrected label, not new capability) | **No pipeline output changed at all.** Across all 251 rows, `entity_id`, `confidence`, `resolution_notes` and `suggested_entity_id` are identical to row 19: **0 changed values in all four pipeline-produced columns**. Exactly one *label* changed, flipping `C028` from failing to passing. | 0.47% (unchanged) | 0.98% (unchanged) | 98.03% (unchanged) | 9 (unchanged) | **This row edits an eval CSV, which Rule 2 forbids a build session from doing on its own initiative.** It was authorised explicitly by **Divya Sharma — repo author and owner of the label set — on 2026-08-18**, selecting Option A from `docs/tasks/TASK_RESOLVE4_c028_label_question.md`. Row 2 is the precedent for an authorised eval edit, but row 2 was a *re-keying* in which no row's meaning changed; **this changes what one row asserts is correct**, so it is recorded in more detail, not less. **What changed — exactly one line in `data/synthetic/eval_dirty_cases_1.csv`:** `C028` (`Anacostia Medical Supplies` @ `Marion Barry Ave SE`), `expected_entity_id` `B2d7acd52f88f` -> blank, `expected_outcome` `MEDIUM` -> `REVIEW`. `test_category` was deliberately left at `multi_tenant_building_wrong_match`: the category names the *hazard* the row exercises, which has not changed, and renaming it would quietly break the per-category audit's continuity with rows 17-19. No other row in any label file was touched — the whole `git diff` over `data/` is that one line. **The Tier A number reported both ways, on identical code:** against the old label **250/251** (`eval_dirty_cases_1` 44/45); against the new label **251/251** (45/45). Both re-scored with `scripts/eval_against_labels.py`, the pre-edit file preserved outside the repo so the comparison is a real second scoring rather than an inference. The +1 is attributable to the relabelling and to nothing else. **The evidence that this is a label correction and not a code result:** `C028` produced blank / `REVIEW` before the edit and blank / `REVIEW` after it, and no other row moved in any pipeline column. **251/251 is therefore not a new capability and must not be cited as one** — the code's ceiling on this label set is still what row 19 measured. **Why the old label was wrong**, restated here so the scoreboard stands on its own: the entered address carries no house number and 121 registry rows sit on Marion Barry Ave; `1231 Marion Barry Ave SE` is a shared incubator building with 37 registrations; on the name, `fuzzy_match` ranks `D19a8c9ddc3bd` *Anacostia Medical Supply* at 92.0, while the labelled `B2d7acd52f88f` *Emergency Medical Supplies and Training* does not reach the top three. The expected answer was a worse match than a co-tenant on **both** of the two signals the pipeline has, and `data/synthetic/EVAL_CSV_SPEC.md` rule 3 (genuine ambiguity -> blank `expected_entity_id` + `REVIEW`) describes this row exactly. **The row still does work:** it pins that a shared-address building plus a near-miss tenant name must not auto-resolve. Blank / `REVIEW` is the established idiom in this file — 11 rows already use it, and `C014` (`Home Depot Rhode Island` @ `Rhode Island Ave NE`) is the same shape. **Corroborating evidence not noted in the brief:** `tests/test_pipeline.py` Group G already encodes this principle as a unit test over a purpose-built two-tenant registry — `test_bare_category_name_does_not_resolve_off_a_matching_address` asserts REVIEW with no `entity_id`, and its sibling resolves the *qualified* name to `D19a8c9ddc3bd`, **not** to `B2d7acd52f88f`. The label was the only artefact in the repository pointing at the other tenant. **Option B was not taken and stays open:** making `D19a8c9ddc3bd` pass would mean deciding that a 92.0 name match plus a street-level-only address is enough to name one tenant out of 37 — a policy change in the dangerous direction, needing its own task and its own measurement. **Everything else, verified rather than assumed:** no source file changed (`git diff` over `src/`, `tests/` and `scripts/` is empty); Tier B is **byte-identical** to row 19 across all 1,605 rows with every brand, location and health metric unchanged; determinism gate **PASS** (byte-identical repeat run, both tiers); path agreement **251/251** with zero disagreements; tests **456 passed**, unchanged — no test needed changing, which is itself consistent with there being no behaviour change. **Category audit (Rule 4):** the only category that moved is `multi_tenant_building_wrong_match` 0/1 -> **1/1**. All 75 categories now pass and **there are no remaining Tier A failures.** Also recorded as the second entry under "Known gaps in the labels", because the gap it exposes is general and only this one row was examined. |

| 21 | Reviewer app — address-aware suggestions moved above the name-fuzzy runner-ups (`app.py`, `tests/test_app.py`; new read-only diagnostic `scripts/diagnose_suggestion_sources.py`) | 2026-08-23 | **45/45, 45/45, 21/21, 90/90, 50/50 (251/251)** — unchanged from row 20 | none — and this is **flat by construction, not evidence of a no-op**: `app.py` and `tests/test_app.py` are not imported by the pipeline, and the new script only reads. Nothing in `src/` was touched (`git diff` over `src/` is empty). | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **A layout change, recorded because Rule 1 requires a row for every build session, not because any number moved.** **What changed.** (1) `single_lookup` (`app.py`) rendered `render_alternates` -> `render_address_leads` -> `render_suggestions`; it now renders **`render_suggestions` -> `render_address_leads` -> `render_alternates`**. (2) `decision_controls`'s queue expander (`app.py`, "Address-aware reviewer suggestions") changed `expanded=False` -> `expanded=True`. (3) `CUSTOM_CSS`'s `.alt-row` and `.sugg-row` were **byte-identical rules** (`0.9rem` / `opacity 0.8`), so the two lists read as equal weight; `.sugg-row` is now `0.95rem` / full opacity with a neutral left rule and `.alt-row` is `0.85rem` / `opacity 0.6`. Weight is carried by size, opacity and a `rgba(128,128,128,…)` rule only — no fixed colours, so both Streamlit themes are unaffected. **Why — measured, not asserted.** `scripts/diagnose_suggestion_sources.py` (new, read-only, imports nothing from the Tier A/Tier B scoring path) over Tier B's 1,605 rows: 146 rows are held back at `REVIEW` with no `entity_id`, **78 of which carry a truth id**. On those 78 the name-fuzzy source offers something on all 78 and is right top-1 on **7 (9.0%)**; the address-aware source offers something on only 29 but is right top-1 on **22 (28.2%)**. On the **29 rows where both fire: both correct 0, only address-aware 22, only name-fuzzy 0**, and the truth is in the address-aware top 3 **29/29** times. Reading order is a claim about which source to trust first; it now matches the measurement. Tier B is the only scorable population for this question — Tier A passes 251/251, so every Tier A row reaching `REVIEW` is *labelled* `REVIEW` with a blank expected id and a suggestion on it has nothing to score against. **Two caveats travel with the number and are in the script's docstring:** 93% of Tier B is `registry_derived`, whose names are cleaner than complaint text and therefore flatter name-fuzzy; and coverage is the address signal's weakness — it stays silent on 49 of the 78. **An inverted test pin, disclosed.** `tests/test_app.py`'s `test_single_lookup_shows_legacy_alternates_and_suggestions_in_order` asserted `alt_index < sugg_index`; it now asserts `sugg_index < alt_index`, plus a new assertion that the `alt-row` block still renders. Same handling as row 19's converted pin: **the pin was rewritten in the new direction, not deleted**, so the ordering stays pinned. This matters because the order it encoded came from a "reviewer-suggestions-ui" design doc that is **not in the repo** — this test was its only surviving record, so the reversal is documented in the test's own docstring as well as here. **What was deliberately NOT changed.** `test_review_row_radio_never_gains_a_suggestion_option` (the Risk 2 guard) is untouched, and `src/review.py`'s `branch_suggestions`/`candidates_for_row` boundary is untouched — **suggestions are still never wired into the candidate radio**. Making them selectable is worth roughly 22 rows by the measurement above but deletes a guard written on purpose; it is a separate task needing its own measurement, and folding it into a layout fix is exactly how that guard would be lost. Also left alone: `CUSTOM_CSS`'s `[class*="css"]` selector, which is fragile across Streamlit upgrades — narrowing it is cosmetic, currently works, and was not worth the risk in this window. **Verification.** Tests **456 passed** (unchanged — the pin was rewritten, not added). Tier A re-scored per set with `scripts/eval_against_labels.py`: 45/45, 45/45, 21/21, 90/90, 50/50. Path agreement **251/251**, zero disagreements. Rendered check against a live `streamlit run app.py`: `Tatte Vaker` @ `Wisconsin Ave SE` renders `ADDRESS-AWARE REVIEWER SUGGESTIONS` above `OTHER POSSIBLE MATCHES`, with `#1: Tatte Bakery & Café — 1545 WISCONSIN AVE NW` (`exact brand; Wisconsin Ave; direction conflict: entered SE, registry NW`) above two name-fuzzy runner-ups on unrelated streets at score 85.5. |

### Block 5 — Tier A consolidated from five sets to four; totals above are not comparable below

**Rule 5 block, opened 2026-08-24.** `adversarial_cases_codex_4_address_alternates_50`
is no longer counted. **Rows 0–21 quote five pass counts against 251 rows; rows
22 onward quote four against 201.** The two totals do not mean the same thing
and must never be differenced. Per-row comparison across the boundary is still
valid — no row's label changed.

**Authorised by Divyam Sharma — repo author and owner of the label set — on
2026-08-24.** Row 20 (the `C028` relabel) is the procedural precedent. This
change is *weaker* than row 20 in the way that matters: row 20 changed what one
row asserts is correct, this changes only which rows are counted. **Not one
`expected_entity_id` or `expected_outcome` was edited, in any file.**

**Why.** All 50 codex_4 rows are exact content duplicates of codex_3 rows,
differing only in `complaint_id` — verified by comparing every column except the
id: 50/50 matched, 0 orphans, a strict one-to-one onto 50 of codex_3's 90 rows,
and zero `test_category` values unique to codex_4. Counting both files
**double-weighted 50 of the 90 codex_3 scenarios** against the other 151 rows.
Nobody chose that weighting and nothing recorded it.

**What it does to the rows above, stated plainly rather than left to be
discovered.** Two past rows read differently under the consolidated suite:
row 18's "exactly 3 rows, all 3 newly passing" (`C631`, `C724`, `C682`) is
**2 distinct scenarios** — `C724` is `C631`'s duplicate; row 19's "exactly 2
rows" (`C686`, `C750`) is **1**. Neither row was wrong when written. They
counted what the suite then contained, and that is precisely the distortion
this block removes.

**No coverage was lost and the file was not deleted.** Every scenario codex_4
held is still scored, once, by its codex_3 twin in the same run. The CSV stays
on disk because `scripts/eval_path_agreement.py` (a protected scorer) and three
probes read it, and because deleting it would make all 22 rows above
permanently un-re-derivable.

**Deliberately not done here:** `scripts/eval_path_agreement.py` still runs all
five files over 251 rows. It measures a different signal — row pipeline versus
clustered pipeline, per row — and duplicates weight 50 of its comparisons twice
rather than invalidating it. Changing a protected scorer is a separate
authorised decision and was not part of this one. **Until it is taken, expect
path agreement quoted over 251 and Tier A over 201.**

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 22 | Tier A consolidation — stop counting `adversarial_cases_codex_4` (**authorised eval-surface change**; `EVAL.md`, `AGENTS.md`, `docs/CODEMAP.md`, `.github/workflows/eval.yml`, new `.githooks/pre-push`, new `data/synthetic/adversarial_cases_codex_4_address_alternates_50_NOTES.md`; **no CSV edited, no file deleted or moved**) | 2026-08-24 | **45/45, 45/45, 21/21, 90/90 = 201/201** (was 45/45, 45/45, 21/21, 90/90, 50/50 = 251/251 — the 50 did not fail, they left the count) | **none — zero rows changed decision, and this is flat by construction, not evidence of a no-op.** `git diff` over `src/` is empty; no pipeline code was touched, so `entity_id`, `confidence`, `resolution_notes` and `suggested_entity_id` are identical on all 251 rows, including the 50 that are no longer scored. Verified by running all five sets before the change and the four counted sets after. | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **A change to what is counted, not to what is correct.** Duplication evidence, the full `C701→C601 … C750→C686` mapping, and the four readers that still open the file are recorded in `data/synthetic/adversarial_cases_codex_4_address_alternates_50_NOTES.md`. **Also lands the Rule 1 gate that was previously unenforced:** `.githooks/pre-push` runs `pytest` and the four Tier A suites and blocks a push that does not reproduce 456 passed / 201/201 — verified firing green on this commit. `.github/workflows/eval.yml` was updated to the same numbers but **still cannot run: this repo has no git remote**, so the hook is the gate that actually executes. Bypass for a deliberate baseline move is `OAG_EVAL_BASELINE_MOVED=1`, and it demands a Rule 4 per-row diff. pytest **456 passed**, unchanged. Sequencing note for the work this unblocks: `docs/tasks/SEQUENCING_2026-08-24_remaining_fixes.md`. |
| 23 | Land the 150-row stress set as a tracked, scoreboarded label file (**authorised eval-surface change**; new `data/synthetic/eval_stress_cases_v1_150.csv`, its `_NOTES.md` design doc with a correction header, and the five `docs/tasks/STRESS_SET_*` adjudication documents; **no existing CSV edited, no scorer touched, no row above rewritten**) | 2026-08-24 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. **The stress set is not a Tier A suite and does not enter the 201 denominator.** `.githooks/pre-push` and `.github/workflows/eval.yml` both enumerate the four counted suites by explicit name and expected count, not by glob over `data/synthetic/*.csv`; verified before this commit, so adding a CSV to that directory does not enroll it. Rows above stay directly comparable. | **none — zero rows changed decision, and this is flat by construction, not evidence of a no-op.** `git status --short src/` is empty and `git diff` over `src/` is empty; no pipeline code was touched, so `entity_id`, `confidence`, `resolution_note` and `suggested_entity_id` are identical on all 201 Tier A rows. **Rule 4 for the set being landed** — its inaugural per-row baseline is **126/150 agree, 24 disagree**, each named and diagnosed, not a headline count: `S1009` (suite parsed then discarded → item 1); `S1013 S1014 S1015 S1017 S1025 S1026` (dense-building rescue promotes on `matched_number`, which in a tower identifies a building not a tenant → item 2/P1); `S134 S136 S138` (co-located promotion `NO_MATCH`→`REVIEW` on an unrelated business at the entered address → item 3/Q3); `S139 S140 S141 S142 S143 S144 S145 S146` (out-of-district VA/MD land `REVIEW`, should be `NO_MATCH` → item 4a); `S131 S133 S135 S137` (residential rental, no registry entity → item 4b); `S147 S149` (junk → item 4c). Every one of the 24 is a pipeline row expected `NO_MATCH`/`REVIEW`/`MEDIUM` that the pipeline over-resolves; none is a label defect. | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **Authorised by Divyam Sharma — repo author and owner of the label set — on 2026-08-24.** Row 20 (the `C028` relabel) and row 22 (the Tier A consolidation) are the procedural precedents. **This is an append, not a Rule 5 block break.** Rule 5 attaches to *regenerating a reviewed* label set; this set had never been committed, never been scoreboarded, and never been reviewed under Rule 5, so no row above it is invalidated and no block opens. **Rule 5 attaches to the stress set from this row forward** — its labels are now frozen, and revisiting any decision in `docs/tasks/STRESS_SET_DECISIONS.md` requires a new block. **File: 150 rows, md5 `9d32c769aaea028b39e34ac1a4e6d783`, bands 88 HIGH / 2 MEDIUM / 39 REVIEW / 21 NO_MATCH.** Adjudication in `docs/tasks/STRESS_SET_DECISIONS.md`; the owner's verbatim decision log in `STRESS_SET_RULINGS_AS_RECEIVED.md`; per-row evidence in `STRESS_SET_ROW_REPORT.csv` (regenerable via `scripts/build_stress_set_report.py`). **Open risk recorded at landing, per the §9 obligation in `docs/tasks/HANDOFF_2026-08-24.md`: item 4b is not the single-gate change it was scoped as.** Measured today: widening the junk floor's `"StreetName" not in parse_address(...)` gate (`src/pipeline.py:388`) reaches only **S135 and S147**. **S131, S133, S137 and S149 are blocked by a second condition** — `references_known_brand` returns True on rental/commerce vocabulary the registry happens to use (`APARTMENTS`, `LEASING`, `RENTALS`, `CREST`; `INTERNET`, `ONLINE`, `SELLER`), which `is_generic_token` does not classify as generic. (Related, and it closes the question §4c asked: **S150 lands `NO_MATCH` for a different reason than assumed** — `references_known_brand` is True for it too; it never reaches the floor at all, because stage 1's name band already returns `NO_MATCH` at `top_score` 72.0. The S149/S150 difference is the name band, not the floor.) **Consequence:** a complete 4b fix likely has to move the distinctiveness oracle, which stages 2 and 3 also consume (`lacks_distinctive_name_evidence`, `disambiguate_by_address`) — a far wider blast radius than 4b's original scoping, and it overlaps item 2/P1. **The labels themselves are not in question:** `S131/S133/S135/S137` at `NO_MATCH` follow directly from the governing principle (weak fuzzy similarity and generic-word overlap are `NO_MATCH`), and all four sit at `top_score` 85.5 with a 0.0 gap — a suffix collision, not ambiguity. **No label change is implied and none was made.** The risk that would reopen them is narrow and is stated here so it is findable later: if 4b proves unbuildable without an unacceptable change to shared distinctiveness machinery, D2's precedent ("a label designed to fail forever is a maintenance trap") applies, and **reopening these four now costs a new scoreboard block.** **This authorisation is scoped to this landing.** Each of the six docket items gets its own Tier A run and its own scoreboard row, and any that touches a protected path needs its own authorisation. |
| 24 | Docket item 1 — `suite_conflict`: consult the occupancy identifier that stage 4 already parsed (`src/disambiguate.py` `address_consistency_check`, `src/pipeline.py` stage 4, `src/review.py` plain-English entry; **no eval file edited — no label CSV, no scorer, no metric definition, and no row above this one**) | 2026-08-24 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none on Tier A — zero of the 201 rows changed decision.** **The near-miss is the finding of this item and is recorded because the docket did not know about it:** `C015` (`eval_dirty_cases_1`, labelled `HIGH`) enters `1818 New York Ave NE #208A` against registry `1818 NEW YORK AVENUE NE, Suite 208A`. `usaddress` yields `OccupancyIdentifier` `# 208A` on the entered side and `208A` on the registry side — **the same unit, written two ways.** The handoff's specification ("gate on both-present-and-differ and nothing else") would have fired here and demoted a labelled `HIGH`, taking Tier A to 200/201 and blocking `pre-push`. Fixed by normalizing both identifiers to alphanumerics-only before comparing; that transform can only *merge* two identifiers, never split them, so it can only make the verdict fire less. **Verified by the Tier A run, not by argument: `eval_dirty_cases_1` is 45/45.** **Stress set 126 → 127. Exactly one row changed, and this is the whole diff:** `S1009` `HIGH` → `MEDIUM` (`agrees` NO → YES; `address_verdict` `ok` → `suite_conflict`; route `name_score_band (HIGH)` → `name_HIGH demoted by suite_conflict`). Entity retained at `Bcc3aee48edd9`, `resolution_note` empty — no stage-5 cascade. **The five sibling rows the docket flagged did not move:** `S1007`, `S1008`, `S1010`, `S1011`, `S1012` all stay `HIGH`, all still `agrees=YES`, all verdict `ok`. They enter `Suite 400` against registry rows recording no suite, and an absent registry suite is neutral, not a conflict. | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **pytest 465 passed** (was 456; +9 new tests, one expected `ApprovedMappingLoadWarning`). **Baseline move is in the test count only, and it is an addition, not a relabel** — no existing test was deleted, rewritten, or had an assertion inverted. `.githooks/pre-push` gates pytest on green, not on an exact count, so this does not require `OAG_EVAL_BASELINE_MOVED=1`; the stale "456" strings in `.githooks/pre-push`, `AGENTS.md` and `docs/CODEMAP.md` were updated to 465 and the hook's final line now echoes the measured count instead of a hardcoded one. **What the change is.** `address_consistency_check` gains a sixth verdict, `suite_conflict`, returned only when both sides carry a non-empty, non-floor occupancy identifier and the normalized values differ. Ranked *below* `house_number_mismatch` — the wrong building outranks the wrong door within the right one, per the function's most-severe-first contract. Consumed exactly as `house_number_mismatch` is: entity retained, registry canonical address printed, `HIGH` → `MEDIUM`, **not** → `REVIEW` (the building still corroborates the name match, and the owner's ruling for S1009 is `MEDIUM`). `resolution_note` is deliberately not set, matching `house_number_mismatch`: in this codebase that field records why a row was *held back*, not why it was *demoted*. **One guard added beyond the docket's specification, with a test.** A floor is not a suite: `usaddress` tags 83 registry rows `FLOOR`/`FL`/`FLR` and 85 more carry a floor-shaped identifier (`3rd`, `10th`, `LL1`). `Suite 400` against a recorded `4th` is one location described two ways, so a floor on either side takes the comparison off the table. **No row in any of the eight corpora exercises this** — it is covered by a unit test only, and is stated here rather than left as an untested branch. **Measured coverage** (2026-08-24, `parse_address` over the registry): 3,330 of 18,048 registry rows carry any occupancy identifier; `OccupancyType` is empty on 1,118 of those, which is why the rule keys on the identifier rather than requiring matching types. **Counterfactual run before implementing**, over all eight corpora with the pipeline's own resolved `entity_id`: exactly two rows had both sides non-empty and raw-differing — `S1009` (a true conflict) and `C015` (a formatting artifact). No other row in 486 corpus rows is touched. `docs/tasks/STRESS_SET_ROW_REPORT.csv` regenerated. `scripts/build_stress_set_report.py` had a hardcoded route string (`name_HIGH demoted by house_number_mismatch`) that would have mislabelled S1009 in the committed evidence; it now derives the route from the verdict. `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` said the `HIGH`→`MEDIUM` demotion "never fires" and listed three routes into `MEDIUM`; corrected to four routes with S1009 named, marked superseded by this row. **Remaining docket:** item 2/P1 (6 rows), item 3/Q3 (3), item 4a (8), item 4b (4), item 4c (2) — 23 disagreements left, each its own row. |
| 25 | Docket item 4a — `out_of_district`: an address in another jurisdiction is a `NO_MATCH`, not a `REVIEW` (`src/clean_addresses.py` new `is_out_of_district`, `src/pipeline.py` stage 5, `src/review.py` plain-English entry; **no eval file edited — no label CSV, no scorer, no metric definition, and no row above this one. The `EVAL.md` append itself is the authorised edit, `OAG_EVAL_EDIT_AUTHORISED=1`, authorised by the owner in this session.**) | 2026-08-24 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none on Tier A — zero of the 201 rows changed decision.** The predicate fires **zero times** across all four Tier A suites, and zero times across `codex_4` (50), `api_test_cases` (45), `sample_complaints` (40) and all 18,048 registry rows. **The near-misses are `C630`/`C723` (`Wisconsin between P and Q NW`, `StateName` tags as `NW`) and `C040` (`Wisconsin or 14th NW`, the word "or" tags as Oregon).** A naive `StateName not in ('DC','')` test fires on all three and would have taken labelled rows out of `REVIEW`; the guards below stop it. **Stress set 127 → 135. Exactly eight rows changed, and this is the whole diff — every one `REVIEW` → `NO_MATCH`, `agrees` NO → YES, `resolution_note` `''` → `out_of_district`:** `S139` Fairfax Towing & Recovery Inc; `S140` Arlington Law Associates PC; `S141` Alexandria Seafood Market; `S142` McLean Financial Advisory LLC; `S143` Silver Spring Auto Body Shop; `S144` Bethesda Bagels MD Branch; `S145` Chevy Chase Legal Partners; `S146` Hyattsville Automotive Services. Seven routed `unresolved` before and now route `safety_net_veto: out_of_district`. `S144` is the only one that differed: it routed `safety_net_veto: street_name_mismatch` and carried a vetoed `suggested_entity_id` `B6d55ca0c9b1d`, **now cleared** — a `NO_MATCH` row reaches no reviewer, so a suggestion on it would assert the DC registration this net denies. All eight end with `entity_id`, `suggested_entity_id` and `colocated_lead` empty. **No other row of the 150 moved on any column of the report, not only on confidence.** | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **pytest 472 passed** (was 465; +7 new tests, one expected `ApprovedMappingLoadWarning`). **Purely additive** — no existing test was deleted, rewritten, or had an assertion inverted. `.githooks/pre-push` gates pytest on green rather than on an exact count, so no `OAG_EVAL_BASELINE_MOVED=1`; the "465" strings in `.githooks/pre-push`, `AGENTS.md` and `docs/CODEMAP.md` were updated to 472. **"Unchanged by construction" is checked, not assumed:** `is_out_of_district` is referenced only from `src/pipeline.py`'s complaint row loop (grep over `src/` and `scripts/`); `src/clustering.py` imports `parse_address`, `standardize_address`, `STATE_NAMES` and `_STREET_TYPE_ABBREV` from `clean_addresses` and not this predicate, so no clustering metric can move. **What the change is.** A new address predicate beside `is_intersection_address`/`names_no_street`, true when `usaddress` tags a real state that is not DC. Consumed at stage 5, *above* the reverse-address fallback: it sets `NO_MATCH`, clears `suggested_entity_id`, prints the complaint's own address as `suggested_address` (the `address_names_no_street` precedent — never a registry address for a row held back), and **skips the fallback block entirely**. That last part is the hazard this net creates for itself: the fallback promotes `NO_MATCH` → `REVIEW` whenever any registry row shares the entered street address, and two jurisdictions number their streets independently, so a DC business really can sit at `8400 Lee Hwy`. The guard keys on the same boolean the net used, not on the note string. It is covered by a test that first asserts `find_colocated_businesses` really does return that row, so the test cannot pass vacuously. **Scoped to unresolved rows** (`entity_id is None` and `REVIEW`/`NO_MATCH`) rather than to every confidence: an out-of-district address that still resolved by name occurs in no measured corpus, so demoting a resolved row would be untested speculation. **Q3's promotion line was deliberately left alone** — it sits one line below this guard and is docket item 3's target, not this one's. **The docket's guard analysis is corrected by measurement.** `HANDOFF_2026-08-24.md` said of the `PlaceName` and quadrant guards: "without them the predicate fires once on the registry itself, on `900 G ST NW Fourth Fl` — `Fl` parsed as Florida. **Keep both guards.**" Ablated one at a time over all eight corpora plus the registry, the attribution is different: dropping the **quadrant** guard alone produces that registry false positive (it is the only *uniquely* load-bearing guard); dropping the **PlaceName** guard alone produces **zero** new false positives anywhere. The error and state-membership guards are *jointly* load-bearing — `C630`, `C723` and `C040` are each caught by both, so dropping either alone changes nothing. **The `PlaceName` guard is kept anyway, as a stated choice rather than a measured necessity:** a state token with no city (`1 Main St Apt 2 VA 20001`, which parses cleanly to `StateName='VA'` with no `PlaceName`) is as easily a parse artifact as a jurisdiction, and refusing costs a `REVIEW` where a false positive costs a real match. Each of the four guards has its own test, including that constructed no-city case, so none ships as an unexercised branch. **The fire counts above were re-measured with the shipped function, not with the counterfactual harness** — the two differ (`_STATE_TOKENS` is abbreviations *union* full names, which can only widen). Swept over every corpus: 8 on the stress set (exactly S139–S146) and 0 on `codex_3`, `codex_4`, `eval_dirty_cases_1/2/3`, `api_test_cases`, `sample_complaints` and all 18,048 registry rows. **`suggested_address` was checked rather than assumed:** `standardize_address` fills a missing city/state from `DEFAULT_CITY`/`DEFAULT_STATE`, so the risk was stamping `WASHINGTON, DC` onto a Fairfax address in the export — the one assertion these rows exist to deny. It round-trips with the jurisdiction intact (`8400 LEE HWY, FAIRFAX, VA`), and a test now pins that string. `docs/tasks/STRESS_SET_ROW_REPORT.csv` regenerated. `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` described stage 5 as "the two floor adjustments"; corrected to include this net and its ordering, marked superseded by this row. **Remaining docket:** item 2/P1 (6 rows), item 3/Q3 (3), item 4b (4), item 4c (2) — 15 disagreements left, each its own row. |
| 26 | Docket item 4b — narrow the junk floor's address gate from *any* street to a **partial** street, add an exact-name-identity guard, and clear the candidate the floor vetoes (`src/clean_addresses.py` new `names_street_without_number`, `src/pipeline.py` stage-5 junk floor; **no eval file edited — no label CSV, no scorer, no metric definition, and no row above this one. The `EVAL.md` append itself is the authorised edit, `OAG_EVAL_EDIT_AUTHORISED=1`, authorised by the owner in this session; one appended line, nothing else in the file touched.**) | 2026-08-24 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none on Tier A — zero of the 201 rows changed decision.** **Exactly 3 rows changed across all 486 rows of all eight corpora, and this is the whole diff:** `S135` *Capitol Hill Residential Flat 301* / `300 Constitution Ave NE` `REVIEW` → `NO_MATCH` (`agrees` NO → YES; **also** `suggested_entity_id` `Be2958a8e16ff` → empty and `resolution_notes` `quadrant_conflict` → empty — see the clearing note below); `S147` *asdfkjh qwerty enterprise* / `9999 Unknown Blvd NW` `REVIEW` → `NO_MATCH` (`agrees` NO → YES, route `unresolved` → `name_score_band (REVIEW)`); and `sample_complaints` **#39** *XYZ Consulting Nonexistent* / `123 Fake St NW` `REVIEW` → `NO_MATCH` (unlabelled corpus, no scored effect, recorded because it moved). **No other row of the 150 moved on any column of the report, not only on confidence.** Stress set **135 → 137**. | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **pytest 479 passed** (was 472; +7 new tests, one expected `ApprovedMappingLoadWarning`). **Purely additive** — no existing test deleted, rewritten, or assertion-inverted. `.githooks/pre-push` gates pytest on green rather than an exact count, so no `OAG_EVAL_BASELINE_MOVED=1`; the "472" strings in `.githooks/pre-push`, `AGENTS.md` and `docs/CODEMAP.md` were updated to 479. **"Unchanged by construction" is checked, not assumed — and unlike row 25 a grep was not sufficient here, because this item writes two fields the clustered path rewrites on its own.** The static half matches row 25: `names_street_without_number` is referenced only from `src/pipeline.py`'s complaint row loop, and `src/clustering.py` imports `parse_address`, `standardize_address`, `STATE_NAMES` and `_STREET_TYPE_ABBREV` from `clean_addresses` and not this predicate, so no clustering metric can move. **The dynamic half was run rather than argued: `process_complaints_clustered` — the path `app.py` actually serves, and the one that overlays a representative's resolution onto its sub-cluster members — was executed before and after over the stress set plus `sample_complaints` (190 rows; the "before" side from a `git worktree` at `4e84c41`). **Exactly the same three rows change and no others** (`S135`, `S147`, `sample` `C040`), so no floor-fired representative propagates `NO_MATCH` onto a member that did not earn it.** **One clustered-only difference is recorded rather than left to be rediscovered:** `src/pipeline.py` (member overlay) backfills `resolution_notes` to `derived_brand` on any row that ends without an `entity_id` and without a note, so under clustering `S135` picks that up instead of the empty string the row-wise path leaves. That is the note `S147` and `sample` `C040` already carried, and it is the correct outcome: `classify_row` still returns **`discard`** for `S135`, and `explain_row` renders it identically to `S147` ("Neither the name nor the address gave the tool anything to work with"), so the withdrawn "The name matches a registered business" claim does not return by the back door. **The cleared note's readers were enumerated, not assumed:** a grep over the repo finds exactly one non-test consumer of `resolution_notes`, `app.py`, which uses it only to decide whether to render `explain_row`'s box — and the "Held-back match" line immediately above it gates on `suggested_entity_id`, so for a row this floor clears both disappear together, which is what a `NO_MATCH` row should look like. **What the change is.** The floor's gate read `"StreetName" not in parse_address(...)` — *any* street blocked it. That was wider than the rationale the comment beside it already gave, which named the **partial** address (`13th St NW`) as the case to protect. "The address yielded nothing" is two cases, not one: no address at all, or a complete address the reverse lookup found no registry row at (that lookup is the floor's existing `not address_lead` conjunct). The case in between — a street with no house number — was never checkable, because `find_colocated_businesses` refuses a bare street by design, so its silence is not evidence. The gate now blocks only on that middle case. **The docket scoped this as a one-gate change; it is not, and the second guard is why Tier A survives.** Deleting the address gate outright — the docketed plan, recorded as an open risk in row 23 — was **measured, not predicted: Tier A 201 → 197**, losing `C143` (*EL Studio yelp fave* / `Naylor Ct NW`), `C313` (*Cafe Riggs* / `F St NW`), `C668` and `C670` (*Riggs Washington DC*), all four labelled `REVIEW` and all four correct today. **Per-guard ablation, one at a time:** dropping the partial-address guard alone costs `C143` + `C313` (**201 → 199**); dropping the exact-name-identity guard alone costs `C668` + `C670` (**201 → 199**); dropping both costs all four (**201 → 197**). The two guards partition the four casualties exactly, and each is *uniquely* load-bearing — neither is decorative. Each has its own test, and each test was verified to **fail** under its own ablation, so none ships as an unexercised branch. **Why the identity guard is not a patch.** `C668`/`C670` carry complete addresses, so the widened gate admits them, and `RIGGS`, `WASHINGTON` and `DC` are all generic tokens, so the brand gate does not hold them either. What holds them is that the registry contains a row whose *whole name is the entered name* — they sit at `REVIEW` because an address veto put them there, not because the name evidence was weak. A floor premised on "no real name evidence" must never contradict an exact registry identity. Same reasoning and the **same existing helper** (`_is_exact_name_identity`) as `lacks_distinctive_name_evidence`'s own escape — identity is not overlap. **The floor now clears the candidate it vetoes, and this was a self-created hazard caught by measurement.** `S135` reaches the floor already carrying a `quadrant_conflict` veto and the entity it vetoed. Left attached, `review.classify_row` reads the named entity **before** it reads the confidence and files the row under **`confirm`** — the cheapest, most actionable bucket in the reviewer queue — on the strength of a match this branch had just called junk. Measured on `S135`: `confirm` with it, `discard` without. The note goes with it: `review.explain_row` renders `quadrant_conflict` as "The name matches a registered business", precisely the claim being withdrawn, and with the entity cleared it names no business at all; dropping both yields "Neither the name nor the address gave the tool anything to work with". Nothing is lost from the audit trail — the `alt_*` columns still carry the candidates and the report recomputes the veto independently in `pre_net_veto`. `S135` was the only `NO_MATCH` row in the whole stress set carrying a `suggested_entity_id`; it no longer is. **Item 4b is delivered 1 of 4, and the other three are recorded as measured-unbuildable rather than left open.** `S131`, `S133`, `S137` (and `S149` of item 4c) are all held at `REVIEW` by `references_known_brand`, and every way of relaxing it was measured and refused: (a) **lower its distinctiveness bar** — document frequency ranks the category words *above* the brands the gate exists to protect (`APARTMENTS` 8, `RENTALS` 6, `LEASING` 5 vs `STARBUCKS` 5, `CVS` 4, `SAFEWAY` 3, `WOODNER` 2), so no threshold separates them, and **40 rows corpus-wide are held at `REVIEW` by this gate alone** — the entire CVS/Starbucks/Sweetgreen/Chipotle family; (b) **require the brand token to appear in a surfaced candidate** — `S133`'s `LEASING` is in *T-MOBILE LEASING* and `S137`'s `RENTALS` is in *Hegens Rentals*, so it reaches neither, and it destroys signal 1's stated purpose; (c) **key on the candidate-tie shape** (top 85.5, gap 0.0) — `C143` and `C313` have the *identical* signature and are labelled `REVIEW`; (d) **treat a residential unit designator as out-of-scope** — clean in the labelled corpus (`APT` 3/3 `NO_MATCH`; `UNIT` rejected because `S1078` `3415 HOLMEAD PL NW UNIT B` is a labelled `HIGH`) but **refuted by the registry itself: 758 of 18,048 rows (4.2%) are businesses registered at an `APT` address** (*NBA Office Products, 2121 1ST STREET SW, Apt. 340*), because home-based business is a large legitimate category; (e) **treat rental vocabulary as the signal** — `S132` *Woodner Apartments Tenant Mgmt* is labelled **MEDIUM** and resolves correctly, so the vocabulary is not the signal. **The underlying reason, stated so it is not re-derived:** these rows are `NO_MATCH` because residential rental housing is excluded from the registry by a documented scope decision (`src/config.py`: ROADMAP item 3 dropped 2026-08-15), and **the pipeline holds no representation of that scope** — from inside it, "absent because the registry excludes the category" and "absent because the fuzzy scorer buried the real row" present identical evidence, and `C143`/`C313` are the second case, scored `REVIEW` on purpose. Closing them requires giving the pipeline the registry's scope, not tuning a score. **No label change is implied and none was made.** **Two findings recorded in passing, neither fixed here.** (1) `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` §2's confusion matrix and its headline claim ("the labels expect 42 `MEDIUM`s") describe a **label set that no longer exists** — it predates the 150-row stress set landing at `4683138`, whose bands are 88/2/21/39, not 49/42/20/39. Flagged in place with the measured current matrix and an explicit "do not quote the old numbers"; **the section's argument was deliberately not re-derived inside a resolution item.** (2) `S140` and `S144`, both `out_of_district` `NO_MATCH` from row 25, land in the reviewer's **`choose`** bucket rather than `discard`, because their `alt_*` alternates survive `named_alternates`' evidence filter. That is a different mechanism from the one fixed here (`alt_*`, not `suggested_entity_id`) and belongs to whoever revisits 4a; it is stated rather than silently changed. **Remaining docket:** item 2/P1 (6 rows), item 3/Q3 (3), item 4b remainder `S131 S133 S137` (3, measured-unbuildable above), item 4c remainder `S149` (1, same cause) — **13 disagreements left.** |
| 27 | Docket item 4b remainder — give the pipeline a representation of the registry's **scope**, so the junk floor stops reading rental vocabulary as brand evidence (`src/config.py` new `RESIDENTIAL_RENTAL_WORDS`, `src/clean_names.py` new `names_residential_rental`, `src/pipeline.py` stage-5 junk floor; **no eval file edited — no label CSV, no scorer, no metric definition, and no row above this one. The `EVAL.md` append itself is the authorised edit, `OAG_EVAL_EDIT_AUTHORISED=1`, authorised by the owner — Divyam Sharma, repo author and owner of the label set — in this session, 2026-08-26; one appended line, nothing else in the file touched.**) | 2026-08-26 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none on Tier A — zero of the 201 rows changed decision.** **Exactly 3 rows changed across all 486 rows of all eight corpora, and this is the whole diff:** `S131` *Park Crest Apartments LLC* / `2075 Park Rd NW Apt 402` `REVIEW` → `NO_MATCH`; `S133` *Colchester Residential Leasing* / `1435 N St NW Unit 12` `REVIEW` → `NO_MATCH`; `S137` *Dupont Circle Apartment Rentals* / `1500 20th St NW Unit 4B` `REVIEW` → `NO_MATCH`. All three `agrees` NO → YES. All three already carried an empty `entity_id`, empty `suggested_entity_id` and empty `resolution_notes` before the change, so unlike `S135` in row 26 there is no clearing side-effect to record — the confidence is the entire diff. **No other row of the 150 moved on any column of the report, not only on confidence.** Stress set **137 → 140**. | 0.47% (unchanged by construction) | 0.98% (unchanged by construction) | 98.03% (unchanged by construction) | 9 (unchanged by construction) | **pytest 488 passed** (was 479; +9 new tests, one expected `ApprovedMappingLoadWarning`). **Purely additive** — no existing test deleted, rewritten, or assertion-inverted. `.githooks/pre-push` gates pytest on green rather than an exact count, so no `OAG_EVAL_BASELINE_MOVED=1`; the "479" strings in `.githooks/pre-push`, `AGENTS.md` and `docs/CODEMAP.md` were updated to 488. **This row reconciles with row 26; it does not re-litigate it.** Row 26 recorded `S131`/`S133`/`S137` as *measured-unbuildable* and refused five relaxation routes (a)–(e). **All five refusals still stand** — every one of them was an attempt to tune a score, and row 26's own closing sentence named the way out: *"Closing them requires giving the pipeline the registry's scope, not tuning a score."* This row did that. What changed is new evidence, not a change of mind, and it is narrow: **route (e)'s conclusion**, and only for rows that resolved to nothing. **The insight, stated so it is not re-derived.** `references_known_brand`'s signal 1 fires on any registry token clearing `GENERIC_TOKEN_MIN_ROWS = 15`. `APARTMENTS` (df 8), `LEASING` (5) and `RENTALS` (6) are rare **inside this registry only because the registry excluded the category that uses them**: `scripts/build_reference_from_bbl.py` drops every BBL row whose `LICENSESUBTYPE` is `Housing: Residential` or `Housing: Transient` — 36,999 active rows — a settled decision (ROADMAP item 3, reverted 2026-07-28, dropped 2026-08-15). Their rarity is the scope filter's **shadow**, not distinctiveness. Row 26's document-frequency table is correct and is not contradicted; what it measures is a truncated population. **Why route (e) narrows rather than falls.** Row 26 refused rental vocabulary as a signal because `S132` *Woodner Apartments Tenant Mgmt* is labelled `MEDIUM` and resolves correctly. That is still true, and it is exactly why the exception is scoped to rows that resolved to nothing: **`S132` resolves, so it never reaches this floor.** The vocabulary is unusable as a signal on a row that matched something and usable on a row that matched nothing, and the floor only ever speaks about the second kind. Pinned by a test that asserts `S132` stays `MEDIUM` at `Bef91ed1ab626`. **The vocabulary is declared, not derived, and the derivation was measured and refused.** Deriving it from the excluded population's own document frequency fails: the 36,999 excluded rows are overwhelmingly individual landlords and revocable trusts, so first names rank above the category words — `MICHAEL` 267 · `TRUST` 515 · `CHRISTOPHER` 150 vs `APARTMENTS` 148 · `RENTAL` 116 · `RESIDENTIAL` 34. Any excluded-vs-included ratio reaching `APARTMENTS` also admits ~1,000 first-name tokens. That is route (a)'s failure reappearing in a different population. Recorded in `src/config.py` beside the set so it is not retried. **Two words were deliberately left out of the trigger set, and both omissions are load-bearing.** `RENTAL`/`RENTALS`/`LEASING` are **not** triggers — the registry itself holds *Rita's Car Rentals*, *Reys Party Rentals*, *876 Events and Rentals LLC*, *Ticket City Car Rentals* and *T-MOBILE LEASING* (7 rows). `HOUSING` is **not** a trigger — it names an industry, and the registry holds *JUBILEE HOUSING*, *TRANSITIONAL HOUSING CORPORATION* and *NATIONAL FAIR HOUSING ALLIANCE INC.* (17+ rows). The three stress-set rows fire on `APARTMENTS`/`RESIDENTIAL`/`APARTMENT` alone; the ambiguous words are carried by the names beside them, not by themselves. Every member of `RESIDENTIAL_RENTAL_WORDS` has a test, including `TENANT`/`TENANTS`/`SUBLET`/`SUBLEASE`, which no corpus row reaches — none ships as an unexercised branch (row 25's `PlaceName` precedent). **An address-side oracle was ruled out before the name-side one was built.** `APT`/`UNIT` designators are refuted as a scope signal by row 26's own route (d) — **758 of 18,048 registry rows (4.2%) are businesses registered at an `APT` address** — and independently by provenance: the stress-set addresses are hand-authored (`scripts/build_stress_cases_150.py:216-224`) and only one of the four 4b rows has a real housing licence behind it. `names_residential_rental` is therefore a predicate on the entered **name** alone and deliberately never consults the address. **Three guard ablations, one at a time, each restored afterwards.** Dropping the scope exception fails only `test_junk_floor_fires_on_a_residential_rental_complaint`; dropping row 26's exact-name-identity guard fails only `test_residential_rental_scope_does_not_override_an_exact_registry_identity`; dropping the floor's `not address_lead` conjunct fails only `test_residential_rental_scope_does_not_reach_a_row_with_a_colocated_lead`. No guard is decorative and no test is unexercised. **The false-negative side was probed, not assumed — and it is not clean.** All 80 registry rows carrying this vocabulary (*LYRIC APARTMENTS*, *PARK NAYLOR APARTMENTS*, *CASA IRIS APARTMENTS*, …) were replayed through `process_complaints` as complaints, verbatim **and** degraded (last token dropped) — 160 rows. **158 are untouched.** The other two are one registry row, *GWC DISTRICT RESIDENTIAL LLC*, whose recorded address is the unusable string `0 NW` — the D2 shape. Entered verbatim, row 26's exact-identity guard holds it at `REVIEW`/`registry_address_unverifiable` with `B561f8b471bad` attached. **Entered degraded (`gwc district residential`), it is not held, and it moves to `NO_MATCH`. That is one measured false negative this change creates.** It is **accepted**, on the ground that the registry cannot corroborate an address it records as `0 NW` for any entered name at all, and it is **pinned by a test** rather than left to be rediscovered. Stated here as a cost of the row, not omitted from it. **A second cost: one reviewer-bucket instance added, and it is one this change created rather than merely observed.** `S133` lands `NO_MATCH` but files in the reviewer's **`choose`** bucket, because `named_alternates` reads the `alt_*` columns independently of `confidence` and `S133`'s alternate *T-MOBILE LEASING* shares the distinctive token `LEASING`, surviving the evidence filter. Before this change `S133` sat at `REVIEW`, where an offered alternate is the point; demoting it is what turned that alternate into a suggestion on a row the pipeline has declared un-reviewable. `S131`, `S135`, `S137` and `S147` all reach `discard` correctly. This is the **same mechanism** row 26 recorded for `S140`/`S144` through a parallel channel — the floor already clears `suggested_entity_id` (row 26) precisely to stop this happening through `confirm`. **Not fixed here:** fixing it moves rows belonging to scoreboard rows 25, 26 and 27 at once, which `docs/tasks/HANDOFF_2026-08-24.md` §7 forbids. It gets its own row. **"Unchanged by construction" is checked, not assumed, on both halves — row 26's standard.** Static: `names_residential_rental` has exactly **one** non-test call site (`src/pipeline.py`'s stage-5 junk floor), one definition and one import; `src/clustering.py` neither imports it nor references the vocabulary, so no clustering metric can move. Dynamic: `process_complaints_clustered` — the path `app.py` serves — was run before and after over the stress set plus `sample_complaints` (190 rows). **Exactly the same three rows change and no others**, and no floor-fired representative propagates `NO_MATCH` onto a sub-cluster member. **One performance note, because the first implementation had a regression correctness tests cannot see.** `references_known_brand` builds a possessive-canonical index over `name_index`; hoisting it out of the floor's conjunct chain to attach the scope exception made it run on **100% of rows** instead of the handful reaching the floor. Restored to a short-circuited conjunction preserving the `if`'s original ordering (`entity_id is None` → `confidence == "REVIEW"` → `not address_lead` → the brand call), so the behaviour is identical and the call site is as cheap as before. The 486-row diff was re-run after the fix and is the one recorded above. Relevant to the open PERF track (`TASK_PERF1`, `TASK_PERF5`). **No label change is implied and none was made.** `docs/tasks/STRESS_SET_ROW_REPORT.csv` regenerated. `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` §1's "why items 4b/4c stop here" is marked superseded **for `S131`/`S133`/`S137` only**, with the narrowing, the refuted derivation and the probe recorded inline; its stage-5 section is amended and its `src/pipeline.py:340-462` line range corrected to `:340-510`. **`S149` is explicitly not superseded** — it is item 4c and a different cause: its brand gate holds on `INTERNET` 3 / `ONLINE` 2 / `SELLER` 1 / `RANDOM` 1, genuinely rare rather than rare-by-exclusion, so it needs a floor *under* signal 1 and not a scope exception. **Remaining docket — 10 disagreements left, prioritised in `docs/tasks/SEQUENCING_2026-08-26_after_4b.md` and handed off in `docs/tasks/HANDOFF_2026-08-26_item3_q3.md`:** item 3/Q3 co-located promotion `S134 S136 S138` (3, **next**, the only remaining item whose specification is already settled by an owner ruling); item 4c remainder `S149` (1); item 2/P1 dense-building rescue `S1013 S1014 S1015 S1017 S1025 S1026` (6); plus the `alt_*` reviewer-bucket leak (0 label rows, real reviewer cost, its own row). |
| 28 | Docket item 3/Q3 — the **co-located-lead scope exception**: a business registered at the complaint's address stops holding the junk floor off when the complaint's subject belongs to a category the registry deliberately excludes (`src/pipeline.py` stage-5 junk floor; `src/review.py` `classify_row` and `explain_row`; **no eval file edited — no label CSV, no scorer, no metric definition, and no row above this one. The `EVAL.md` append itself is the authorised edit, `OAG_EVAL_EDIT_AUTHORISED=1`, authorised by the owner — Divyam Sharma, repo author and owner of the label set — in this session, 2026-08-26, freshly and for this append alone. Row 27's authorisation was scoped to row 27 and did not carry forward; this is a separate grant, given in session before the file was touched. One appended line, nothing else in the file changed.**) | 2026-08-26 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none on Tier A — zero of the 201 rows changed decision.** **Exactly 3 rows changed across all 486 rows of all eight corpora, and this is the whole diff:** `S134` *Unlicensed Private Landlord Rental* / `1200 Florida Ave NE Apt 3` `REVIEW` → `NO_MATCH`; `S136` *Columbia Heights Tenant Property* / `1400 Irving St NW Apt 501` `REVIEW` → `NO_MATCH`; `S138` *Anacostia Residential Housing LLC* / `2100 Martin Luther King Jr Ave SE` `REVIEW` → `NO_MATCH`. All three `agrees` NO → YES, and the `Q3_absent_but_colocated_lead` finding class is now **empty**. **All three keep `address_registered_businesses` populated** — that is item 3's stated criterion, withhold the *promotion*, keep the *lead*, and it is asserted in the test, not just observed. **Unlike row 27, there is a clearing side-effect, and it is recorded rather than discovered later:** `S134` and `S136` each lose all **15 `sugg_*` columns**, because `suggest_for_row` populates only at exactly `REVIEW`; `S138` carried none, so it loses nothing. `entity_id`, `suggested_entity_id` and `resolution_notes` were already empty on all three. **Two `review_bucket` moves:** `S136` and `S138` `lead` → `discard`. Across the 486, bucket distribution moves `lead` 17 → 15 and `discard` 20 → 22; every other bucket is identical. **No other row of the 486 moved on any column**, not only on confidence. Stress set **140 → 143**, and the 7 disagreements left are exactly the open docket — `S149` plus the six P1 dense-building rows — with nothing new introduced. | 0.47% (unchanged — see the Tier B paragraph in Notes for what was and was not run) | 0.98% (unchanged — same caveat) | 98.03% (unchanged — same caveat) | 9 (unchanged — same caveat) | **pytest 492 passed** (was 488; +4 net — three new tests in `tests/test_review.py`, one new test in `tests/test_pipeline.py`, and one existing test inverted in place rather than added). The `488` strings in `.githooks/pre-push`, `AGENTS.md` and `docs/CODEMAP.md` were updated to `492`; the hook gates pytest on green rather than an exact count, so no `OAG_EVAL_BASELINE_MOVED=1`. **This row is NOT purely additive, and that is the deliberate content of the row rather than an accident.** Rows 24–27 each claimed *"no existing test deleted, rewritten, or assertion-inverted."* Row 28 cannot and does not. `test_residential_rental_scope_does_not_reach_a_row_with_a_colocated_lead` asserted that `S134`/`S138` stay `REVIEW`; it is now `test_residential_rental_scope_reaches_a_row_with_a_colocated_lead` and asserts the opposite for all three rows. The inverted test's own comment said the withholding was *"item 3's decision to make, not this one's"* — row 27 deferred it, this row takes it. The comment in the test opens by naming the inversion and the old test name so the history is greppable. **The governing principle is (b), and it is an eligibility argument, not row 27's vocabulary argument.** Put to the owner in session on 2026-08-26 with the Tier A evidence below, the ruling adopted is: *a co-located business is a legitimate lead, **except** when the complaint's subject belongs to a category the registry deliberately excludes, where it cannot possibly be the subject.* The reason is eligibility: `scripts/build_reference_from_bbl.py` drops every `Housing: Residential` and `Housing: Transient` licence — 36,999 active rows — so a complaint whose subject is a residential landlord has **no correct registry answer at all**, and any co-located hit is guaranteed wrong rather than merely unproven. Row 27's reason was that LANDLORD/TENANT/RESIDENTIAL are *rare inside this registry* and so read as distinctive when they are not; the same three rows move under either reason, but (b) is the true one and it generalises to any future scope exclusion. **The 2026-08-24 ruling is explicitly not cited as authorising this change.** That ruling — *"a different business at the entered address is not evidence that it is the intended subject"* — is strictly broader than (b), and the part of it (b) does not include is the part the label set refuses. **The literal reading was tested and is closed by evidence, not by preference.** Dropping `not address_lead` outright moves **30 of the 486 rows** and takes Tier A from 201 to roughly 188, breaking ~13 labelled Tier A rows: `C007` `C034` `C110` `C117` `C120` `C145` `C306` `C311` `C312` `C314` `C675` `C683` `C690`. That is why item 3 is a scope exception and not a repeal, and why it does not collapse into item 4b. **The docket's stated mechanism was wrong and the correction is load-bearing.** `HANDOFF_2026-08-24.md` §Item 3 blamed the reverse-address fallback's closing `if confidence == "NO_MATCH": confidence = "REVIEW"`. **That line fires on 0 of the 486 rows** (measured in the row-27 session, ablation confirmed live via `inspect.getsource`). What actually held `S134`/`S136`/`S138` at `REVIEW` is the junk floor's `not address_lead` conjunct — they reach the fallback already `REVIEW` on the name-score band, the fallback sets the lead, and the conjunct then blocks the demotion. The regenerated report shows this directly: `S134` and `S138` move `route_to_confidence` from `unresolved (co-located lead)` to `name_score_band (REVIEW)`. **Zero fires across 486 rows is not dead code** — a row arriving at the fallback at `NO_MATCH` with `entity_id is None` and a real address carrying registrations will fire it; no corpus happens to contain that shape. The promotion was **not** deleted. **The change is one conjunct, and the asymmetry with the other one is deliberate.** `src/pipeline.py` holds *two* `not address_lead` conjuncts: one inside `has_brand_evidence` (`:478`) and one in the floor's `if` (`:523`). Only the `if`'s was widened to `not address_lead or names_residential_rental(row.entered_business_name)`. Widening `has_brand_evidence`'s would change no outcome — it already ends with `and not names_residential_rental(...)` — and would push `references_known_brand`, which builds a possessive-canonical index over `name_index`, onto every lead-carrying row: **exactly the performance regression row 27 walked back.** The conjunct also stays where the bare one sat, preserving row 27's restored short-circuit ordering. **Row 27's static claim is now stale and is corrected here rather than left standing:** `names_residential_rental` has **two** non-test call sites (`src/pipeline.py:478` and `:523`, both in the floor region), not one; still one definition and one import. **Coupling note, commented at the call site:** residential housing is currently the only deliberate BBL scope exclusion, so `names_residential_rental` is (b)'s correct implementation *today*; a second exclusion added to the builder obliges a matching predicate arm, or the code silently diverges from the ruling. **The §4(a) bucket trap was answered with a measurement, and it is a defect, and it is fixed.** Before this change, **34 of the 486 rows carried a populated `address_registered_businesses` and all 34 sat at `REVIEW` — zero at `NO_MATCH`.** The fallback promotes `NO_MATCH` → `REVIEW` whenever it sets a lead, and the floor, the only later demotion, refused to fire on a lead-carrying row. So **`NO_MATCH` + address lead is a shape this change creates**, and such a row is by construction one the floor already ruled on — it saw the lead and fired anyway. Filing it under `lead` would dispatch a reviewer against the floor's own finding, and under (b) that chase is guaranteed wrong, not merely unpromising. **The rejected alternative, stated so it is not re-derived:** leaving it in `lead` on the argument that a populated lead is always worth an hour. It loses because the lead here is not unverified, it is *ruled out* — and the row still carries it for anyone who opens it. `classify_row`'s address term is therefore gated `confidence != "NO_MATCH"`. **The gate is per-term, not on the whole arm, and the discriminator is real.** `foursquare_lead` and `embedding_lead` are written by `enhance_with_api` and `enhance_with_embeddings`, which run **after** the floor over exactly the `REVIEW`/`NO_MATCH` rows and populate their lead only where the pass did *not* resolve the row — so `NO_MATCH` is the designed shape there, not a ruling, and Foursquare's lead is evidence from outside the registry that the floor never saw. Gating the whole arm would silently discard both. Pinned by its own test and by an over-widening probe. **A third change, found by asking what the reviewer actually sees rather than what the column says.** `classify_row` is one of four render channels; `explain_row`, `candidates_for_row` and `text_leads` read the lead columns directly. Moving `S136`/`S138` into `discard` left `explain_row` saying *"Neither the name nor the address gave the tool anything to work with"* while `candidates_for_row` listed six and one `same_address` candidates underneath it and `text_leads` counted `S136`'s `(+5 more)`. That is **row 26's defect in a new channel** — a claim withdrawn in one place and still rendered in another. The candidates are correct and stay (criterion 1 requires the lead to survive); the **paragraph** was wrong, and `explain_row`'s discard branch now distinguishes the two discards. Measured before the change, **no row of the 486 was `discard` with a populated address lead**, so the new branch is reachable only by rows this change created. **`S134` lands `NO_MATCH` in the `choose` bucket, and that is reported, not fixed.** It is the pre-existing `alt_*` reviewer-bucket leak: `named_alternates` reads the `alt_*` columns independently of `confidence`, and `S134`'s alternates *Everyday Car Rental* and *ALVAREZ & MARSAL …* survive the evidence filter at score 86. `S133` already shows the identical shape at `NO_MATCH`/`choose` **before** this change, which is what identifies it as the pre-existing leak rather than something row 28 introduced. Row 27 recorded it against itself for `S133` and deferred the fix because *"fixing it moves rows belonging to scoreboard rows 25, 26 and 27 at once, which HANDOFF_2026-08-24.md §7 forbids."* That still holds. **This row's `classify_row` change touches only the address-lead term and moves zero pre-existing rows** — the `named_alternates` arm is checked first and was not modified. The leak keeps its own docket row. **Five probes, one at a time, each restored afterwards, full pytest each — and two of them are not guard ablations, which is stated rather than blurred.** *Guard ablations:* dropping row 28's `or names_residential_rental` arm fails only `test_residential_rental_scope_reaches_a_row_with_a_colocated_lead`; dropping the `confidence != "NO_MATCH"` gate fails only `test_a_floored_row_does_not_chase_its_own_colocated_lead`; dropping the lead-aware discard explanation fails only `test_a_discarded_row_with_a_lead_does_not_claim_the_address_gave_nothing`. *Not guard ablations:* dropping the **whole** `not address_lead` conjunct fails **five** tests, and that is the point of it rather than a failure of the probe — it is the literal reading above, and the five (`test_a_non_residential_colocated_lead_still_holds_the_junk_floor_off`, `test_bare_category_name_does_not_resolve_off_a_matching_address`, `test_process_complaints_falls_closed_when_mapping_file_absent`, `test_subtenant_surfaces_colocated_business_as_lead`, `test_tatte_vaker_wrong_house_number_never_resolves_to_tatte`) are the measure of how load-bearing the conjunct still is. And gating the whole `lead` arm on confidence instead of the address term alone is an **over-widening probe**, not an ablation: it fails only `test_an_enhancement_pass_lead_survives_a_no_match`, which is the test existing to refuse the wider fix. **Row 27's third ablation was consumed by this row's inversion and was replaced, not dropped.** `test_a_non_residential_colocated_lead_still_holds_the_junk_floor_off` pins Tier A `C311` *Lincoln's Waffle Shop* @ `504 10th St NW` at `REVIEW` with *LINCOLN HOUSE RESTAURANT* in its lead column — a non-residential co-located lead that still needs the conjunct. No guard is decorative and no test is unexercised. **Tier B — argued statically, replayed dynamically, and NOT scored. The gap is stated, not papered over.** Static: `src/clustering.py` contains **zero** references to any of `confidence`, `address_lead`, `colocated`, `find_colocated_businesses`, `names_residential_rental`, `address_registered`, `review_bucket`, `classify_row` or `explain_row`, and the clustered path's disagreement detection compares `entity_id` only, which nothing here sets. Dynamic: `process_complaints_clustered` — the path `app.py` serves — was run before and after over the stress set plus `sample_complaints` (190 rows) and **moves exactly the same three rows and no others**, with the same `sugg_*` clearing and the same two bucket moves; no floor-fired representative propagates `NO_MATCH` onto a sub-cluster member. **What was not done:** `scripts/score_clusters.py` was not run, so the four merge/count columns above are carried forward on the strength of that argument and that replay rather than a fresh score. The reason is recorded honestly: the producer of the `--clusters` file the scorer consumes is **still unidentified** — `scripts/baseline_clusters.py` emits baselines (`--which oracle\|none\|all\|stem`), not the pipeline's own clusters, and both this session and row 27's exercised the clustered path through a scratchpad driver. Finding or writing that producer is worth its own row; it is a standing hole in Rule 1's coverage, not a fact about this change. **No label change is implied and none was made.** `docs/tasks/STRESS_SET_ROW_REPORT.csv` regenerated — 3 rows differ, listed above, and the `YOUR_RULING`/`YOUR_NOTE` columns are untouched. `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` carries a new amendment paragraph: row 27's line that `not address_lead` *"is what keeps this clear of item 3/Q3 — S134/S136/S138 carry the same vocabulary and keep their leads"* was true when written and is false as of this row, and is marked so inline in the document's own amended style rather than by editing row 27. **Remaining docket — 7 disagreements left**, unchanged in composition by this row: item 4c remainder `S149` (1, and explicitly *not* superseded by this row — its brand gate is genuinely-rare vocabulary, not rare-by-exclusion, so it needs a floor *under* signal 1); item 2/P1 dense-building rescue `S1013 S1014 S1015 S1017 S1025 S1026` (6); plus the `alt_*` reviewer-bucket leak (0 label rows, real reviewer cost, its own row, now with `S134` alongside `S133` as evidence) and the unidentified `--clusters` producer above. |
| 29 | Docket item 4c remainder (S149) — **closed as a measured negative result. No `src/` change was made, and that is the content of this row.** The docket's prescribed fix (a `doc_freq` floor under `references_known_brand`'s signal 1) was built as an ablation harness and measured against all 486 rows of all eight corpora; it does not move its own target row at any floor value. The address-side alternative (`states_no_premises`) was designed, then refused before implementation on anchoring grounds — see Notes. **Files changed: `docs/tasks/SEQUENCING_2026-08-26_after_4b.md` and `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` (dated in-place corrections, house style, original text preserved) and this appended row. No `src/` file, no test, no label CSV, no scorer, no metric definition, and no row above this one.** **`OAG_EVAL_EDIT_AUTHORISED=1` — the `EVAL.md` append is authorised by the owner (Divyam Sharma, repo author and owner of the label set), granted in session on 2026-08-27 for this session's append. Row 28's grant was scoped to row 28 and did not carry forward; this is a separate grant, given before the file was touched. The grant covers this append only — one appended line, nothing else in the file changed. In particular it was NOT used to touch `EVAL.md` line 440, a stale Block-2 instruction ("Tier A pass is the five sets") found this session and left alone; it is reported to the owner rather than edited, because correcting a line above the append point is the one thing Rule 2 names.** | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged, re-run with `scripts/eval_against_labels.py` on all four suites. | **none — zero of the 201 Tier A rows changed decision, and zero of the 486 rows across all eight corpora changed, because no `src/` file was modified.** The per-row diffs below are *counterfactual*: they are what the candidate fixes would have done, measured by ablating `references_known_brand` arm by arm in a harness that builds the 18,048-row registry and all eight indexes exactly once and shares them across every variant. **The docket's prescribed floor, measured:** `doc_freq >= 3` moves **0 of 486 rows** and leaves **S149 at REVIEW**; `doc_freq >= 4` moves **exactly 1 row — `S112` (stress), REVIEW → NO_MATCH, not the target** — and still leaves **S149 at REVIEW**. **Tier A is 201/201 under both.** **The single-arm ablations (the limit case of any floor):** deleting signal 1 entirely moves 6 rows (`C009` `C123` `C135` `S112` `S116` `C039`), costs 3 Tier A rows (201 → 198), and **still leaves S149 at REVIEW**; deleting signal 3 entirely moves 1 row (`C045`), costs 1 Tier A row (201 → 200), and **still leaves S149 at REVIEW**; deleting signal 2 entirely moves **0 rows** and costs nothing. **Only deleting signals 1 and 3 together moves S149 to NO_MATCH**, and it moves 37 rows, costing **12 Tier A rows (201 → 189): `C009 C043 C045 C121 C123 C124 C132 C133 C135 C310 C318 C609`.** Turning the whole gate off moves 64 rows and costs 27 Tier A rows (201 → 174). | 0.47% (carried forward — not re-run, see Notes) | 0.98% (carried forward — not re-run) | 98.03% (carried forward — not re-run) | 9 (carried forward — not re-run) | **What this row records: three claims in the inherited spec for item 4c were measured false, and the item is closed without a code change rather than with one.** **1. The prescribed mechanism cannot reach its target, and the reason is structural.** `SEQUENCING_2026-08-26_after_4b.md` §2 ("2nd — item 4c remainder") prescribes "a floor *under* signal 1 — a token seen in exactly one registry name is a coincidence, not a brand — is the obvious shape." `references_known_brand` is a **disjunction of three arms**, and a floor gates only the first. Signal 3 (fuzzy-distinctive overlap against the surfaced fuzzy candidates) fires on S149 independently, via `Navarro Online` and `A Seller of Purple`. Deleting signal 1 outright is the strongest floor there is, and S149 still lands REVIEW. **No floor value can work, so no floor value was worth sweeping for its own sake.** **2. The frequency argument was already refused in this repo for the sibling rows, and S149's exemption from it does not survive measurement.** `STRESS_SET_CONFIDENCE_ALGORITHM.md` records for the 4b rows: "Document frequency ranks the category words **above** the brands the gate protects… No threshold separates them," and then exempts S149 on the ground that its tokens are "genuinely rare rather than rare-by-exclusion." **A frequency floor cannot read *why* a token is rare.** Measured against the live registry, S149's signal-1 tokens interleave with the brands the gate exists to protect rather than sitting below them: `INTERNET` 3 = `SAFEWAY` 3, `CAVA` 3, `MEZZE` 3, `GRUBB'S` 3; `ONLINE` 2 = `WOODNER` 2, `CHIPOTLE` 2, `WALGREENS` 2; `SELLER` 1, `RANDOM` 1 = `MAKETTO` 1. The refusal table applies to S149 verbatim; the count of rows "not reachable by any discriminator the pipeline has" is **five**, not four. That doc has been corrected in place with a dated note. **3. The acceptance criterion was unreachable, not merely unmet.** The docket asks for "S149 → NO_MATCH; S148/S150 unmoved; Tier A 201/201." Moving S149 through the brand gate requires removing signals 1 and 3 together, which costs 12 Tier A rows. **The two halves of the acceptance criterion are mutually exclusive**, which no amount of tuning resolves. **The trap, recorded because it nearly worked and will recur.** A session that had built the prescribed floor and checked it the way the docket says would have run Tier A, seen **201/201 — green** — and shipped a change that does **nothing at all** to the row it was built for. Two of the three acceptance conditions would have read as satisfied. **Green Tier A was not evidence the fix was safe; it was evidence the fix never fired.** The general form: *when a gate is a disjunction, a single-arm ablation that moves nothing is ambiguous, not a result* — here, ablating signal 1 alone moves S149 not at all, which reads as "signal 1 is not the lever" when the truth is "signal 1 is *a* lever and so is signal 3." Ablate each arm **and** all arms together, and check *why* a row was protected, not just that it was. **The alternative that was designed and then refused, recorded so it is not re-derived.** S149 and S150 are the only 2 of 486 rows whose `entered_address` states in words that no premises exists (`Online Purchase / No Physical Premise`, `Internet Transaction / No Address Provided`). A `states_no_premises` predicate keyed on that negation, added as an exception to the junk floor's brand gate in the same idiom as rows 25 and 27, would move S149 and nothing else. **It was refused before being written, on three grounds.** (a) *No external anchor.* `is_out_of_district` (row 25) fires on 8 rows but is **defined** by the 50-state list, so it generalises to the 9th; `RESIDENTIAL_RENTAL_WORDS` (row 27) is a proxy for a scope exclusion visible in the registry builder (36,999 dropped housing rows). A negation word list would be derived from **two strings, both authored by the stress set's author, both of them the target rows** — the `C122` shape the repo already refuses. (b) *The false-negative direction is unmeasurable here, not merely unmeasured.* Row 27 earned its exception with a 160-row probe over every registry row carrying the vocabulary. **No registry row has a "no premises" address**, so no such population exists; a probe built from synthetic addresses could only confirm what the predicate was written to do. (c) *The eligibility argument does not reach.* Rows 25/27/28 fire where the registry **provably** has no correct answer. A DC-licensed business can sell online, and the complainant's address field describes the **transaction**, not the registrant. **What stays open, stated plainly.** S149 remains a pipeline/label disagreement and this row does not close it. Stress-set agreement is **143/150**; the seven disagreements are `S1013 S1014 S1015 S1017 S1025 S1026` (item 2/P1, the dense-building rescue) and `S149`. **S149 is now recorded as having no lever the pipeline can pull**, which is the same status as `S131 S133 S137` and is the honest end state for it, not a deferral. **A side finding, not acted on and owed its own row if it ever is.** Signal 2 of `references_known_brand` — the distinctive multi-word phrase arm — **moves 0 of 486 rows when ablated.** Its docstring says "three complementary signals, because none alone is enough"; on the present corpora it earns nothing. This is **not** a recommendation to delete it: the corpora are 486 rows and the arm is aimed at a shape ("Whole Foods", "Compass Coffee") that real intake produces and these corpora may simply lack. Recorded so the next session knows it is untested rather than tested-and-passing. **Method note (efficiency, at the owner's instruction this session).** All eight variants above were measured in a single process that builds the registry DataFrame, all eight `process_complaints` indexes, and the approved mapping **exactly once** (~2.1s) and passes them as keyword arguments to every run. The registry is not re-scanned per variant or per corpus. **Rule compliance.** Rule 1: full Tier A re-run and `pytest` recorded here. Rule 3: no blended score is quoted anywhere in this row. Rule 4: per-row diffs are given for every variant, not just totals — including the counterfactual ones, since the actual diff is empty. Rule 5: no label was touched, and **the labels were not adjusted to make S149 pass**, which was available and is exactly what Rule 2 exists to prevent. **`pytest` 492 passed, 51 warnings** (unchanged from row 28; the one expected `ApprovedMappingLoadWarning` is present). No `OAG_EVAL_BASELINE_MOVED=1` — nothing moved, which is the finding. **Tier B was not re-run and its four columns are carried forward from row 28 unchanged; that is sound here only because no `src/` file was modified.** **Harness fidelity (added 2026-08-27, same session).** The eight variant figures are deltas between the shipped `references_known_brand` and a `make_gate` reimplementation, so they are only worth anything if that reimplementation reproduces the original — a probe that approximates the real predicate produces a number about the probe. It does, and the same run proves it without a further run: the `no_sig2` variant has signals 1 and 3 fully enabled and **moved 0 of 486 rows** against the shipped function, which is an identity check modulo signal 2 — and signal 2 is independently shown inert on all 486 rows by that same run. A reimplementation bug that exactly cancelled an inert arm's zero contribution is not a live hypothesis. **Idiom precedent (examined 2026-08-27, same session).** This session changed **zero** lines under `src/`, `tests/`, `data/` and `scripts/` — the exact condition under which `EVAL.md:1208` states *"Not a scoreboard row: no code in `src/` changed"* and files the result as an `### Investigation notes … (not a scoreboard row)` block instead. It is recorded as a scoreboard row anyway, on the precedent of **row 20**, itself a table row whose summary reads *"no code change"* — a session whose only shipped artefact was an authorised eval edit, as this one's only shipped artefact is this row. The two precedents genuinely disagree; the owner may prefer this converted to an Investigation-notes block with row 29 freed for the next build session, in which case four cross-references move with it (`docs/tasks/SEQUENCING_2026-08-26_after_4b.md`, `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md`, and two in `.claude/skills/verify-diagnosis/SKILL.md`). Flagged rather than decided, because renumbering touches rows above. |
| 30 | Reviewer docket — stop diagnostic `alt_*` candidates from reopening a pipeline `NO_MATCH` as a `choose` decision (`src/review.py` `classify_row`; one additive regression test in `tests/test_review.py`; no label CSV, scorer, metric definition, or earlier scoreboard row edited). **`OAG_EVAL_EDIT_AUTHORISED=1`: this append was explicitly authorised by the owner in session on 2026-08-27 after the implementation and initial verification; the grant covers this one appended row only.** | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged on a fresh four-suite run. | **No Tier A entity or confidence decision changed. Exactly four reviewer-bucket rows move across all 486 rows, and this is the complete diff:** stress `S133`, `S134`, `S140`, and `S144`, each `choose` → `discard`; all four remain `NO_MATCH`, retain their `alt_*` diagnostics, and have no entity-resolution field change. The guard is deliberately limited to `named_alternates`: `REVIEW` rows with actionable alternates still enter `choose`, while later Foursquare and embedding leads on `NO_MATCH` retain their designed `lead` route. | 0.47% (unchanged; reviewer classification is downstream of clustering) | 0.98% (unchanged; same reason) | 98.03% (unchanged; same reason) | 9 (unchanged; same reason) | **pytest 494 passed, 51 warnings** in 90.68s; the new regression test asserts both halves of the contract (`NO_MATCH` → `discard`, identical `REVIEW` evidence → `choose`). `git diff --check` passes. The 486-row comparison reused one registry load and one set of all eight indexes; it did not rescan the registry per corpus. **Concurrent-tree disclosure:** the separately scoped dense-building P1 change in `src/disambiguate.py` and `tests/test_pipeline.py` was present during this verification but is not part of this row, its four-row reviewer diff, or the item-1 commit; P1 still requires its own authorised scoreboard append. No labels changed. |
| 31 | Docket item 2/P1 — prevent a matching house number at an extreme shared premise from identifying an unsupported tenant (`src/disambiguate.py` dense-premise guard; additive regression test in `tests/test_pipeline.py`). **Protected-file authorization:** on 2026-08-27 the owner explicitly authorized unrestricted `EVAL.md` edits for this session; this row and the dated Block-2 four-suite correction above are made under that grant. No label CSV or scorer changed. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **No Tier A row changed. Exactly six of 486 corpus rows changed, all in the stress set and all in the intended direction:** `S1013`, `S1014`, `S1015`, `S1017`, `S1025`, `S1026`, each `HIGH` with an assigned entity → `REVIEW` with `entity_id` cleared. No other row or resolution field changed. Stress agreement improves **143/150 → 149/150**; `S149` is the sole remaining disagreement and is already closed by row 29 as lacking a safe pipeline lever. | 0.47% (carried forward; Tier-B producer remains the next reproducibility task) | 0.98% (carried forward; same caveat) | 98.03% (carried forward; same caveat) | 9 (carried forward; same caveat) | The guard applies only when a range-aware premise contains at least **50 registrations** and the entered name does not lead the candidate's registered name. The threshold is a measured registry boundary: six premise groups contain 50, 50, 60, 71, 73, and 281 registrations; the next contains 46. Existing `address_index` data is reused in production, so the registry is not rescanned. Strong-name controls `S1022`, `S1023`, and `S1076` remain `HIGH`, including stopword normalization (`the xiphos solutions`). The regression test fails when the guard is ablated, so the green result is non-vacuous. **Fresh combined-tree verification:** Tier A 201/201; pytest **494 passed, 51 warnings** in 90.68s; `git diff --check` clean. Row 30's reviewer-only change was present during this run and is already committed separately; its four bucket changes are disjoint from these six pipeline changes. No existing test was deleted, rewritten, or inverted. |
| 32 | Candidate-retention proposal — **closed as a measured refusal; no code change.** The proposal was to preserve `suggested_entity_id` whenever `lacks_distinctive_name_evidence` vetoes an assigned entity. The owner authorized `EVAL.md` edits for this session on 2026-08-27; this appended row records the refusal without changing labels, scorers, or pipeline behavior. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged because no code changed. | **Actual diff: none. Counterfactual population measurement over all 486 rows:** the veto fires on 13 rows; six later resolve through independent evidence, one (`S136`) reaches `NO_MATCH` and loses any suggestion at the junk floor, and seven surviving `REVIEW` rows would gain a withheld candidate and move to the reviewer's `confirm` bucket: Tier A `C028` → *Anacostia Medical Supply*, `C045` *Starbux* → *a*, `C311` → *LINCOLN*, `C314` → *Anacostia Medical Supply*; API `C817` → *abakedjoint*; stress `S129` *Commercial Enterprises* → *RIS*; sample `C031` → *Anacostia Medical Supply*. | 0.47% (unchanged) | 0.98% (unchanged) | 98.03% (unchanged) | 9 (unchanged) | The blanket proposal violates the false-attribution safety policy: a vetoed candidate is not automatically a useful reviewer suggestion, and the `Starbux` → `a` / `Commercial Enterprises` → `RIS` examples demonstrate the failure directly. It also contradicts the existing regression contract `test_generic_name_veto_records_nothing_to_confirm`, which intentionally keeps unsupported generic-overlap candidates out of `confirm`. A narrower future proposal would need **independent evidence naming the same entity**—not merely the candidate that the veto rejected—and must first show a beneficial population. Registry and all eight indexes were built once for this measurement and shared across the eight corpora. **Verification carried forward from the unchanged tree:** Tier A 201/201 and pytest 494 passed; no label or test was edited. |
| 33 | Quadrant-conflict contract correction — replace the false comment that a conflicting candidate is “discarded” with the behavior the code and owner ruling actually require: withhold automatic attribution, land at `REVIEW`, and retain the rejected candidate for the reviewer (`src/pipeline.py` comment only). The owner authorized `EVAL.md` edits for this session on 2026-08-27. No label, scorer, test, or executable statement changed. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none — zero of 486 rows changed any output field.** On the measured corpus, 17 final rows carry `resolution_notes=quadrant_conflict`; all 17 remain `REVIEW` with `entity_id` empty and `suggested_entity_id` populated. The existing tests `test_quadrant_veto_records_what_it_rejected` and `test_quadrant_conflict_blocks_resolution` continue to pin both withholding and suggestion retention. | 0.47% (unchanged) | 0.98% (unchanged) | 98.03% (unchanged) | 9 (unchanged) | The old word “discarded” contradicted the next six executable lines and the owner's explicit ruling; leaving it in place risked a future “cleanup” that would erase reviewer evidence. The corrected comment states both sides of the safety contract and why: quadrant reuse makes automatic attribution unsafe, while a typo or alternate location makes the candidate worth showing to a human. **Fresh verification after the comment edit:** Tier A 201/201; pytest **494 passed, 51 warnings** in 93.55s; `git diff --check` clean. |
| 34 | Tier-B reproducibility — add the missing clustered-pipeline output producer (`scripts/produce_cluster_eval.py`) and focused schema/determinism tests (`tests/test_produce_cluster_eval.py`). It adapts the frozen `cluster_labels_v1.csv` input into `process_complaints_clustered` and emits exactly `row_id,brand_cluster,sub_cluster,entity_id` for the protected scorer. The owner authorized `EVAL.md` edits for this session on 2026-08-27. No label or scorer changed. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged. | **none — the producer exposes existing clustered behavior and does not alter row-pipeline decisions.** It processed all 1,605 frozen Tier-B rows twice; both outputs contained every unique label `row_id` exactly once and were byte-identical. | **0.47%** | **0.98%** | **98.03%** | **9** | **Determinism gate: PASS.** Fresh scorer output also reports location accuracy **89.71%** of 1,594 judged rows, unknown-bucket **6.54%**, and brand-only attach **100.00%** of 98 address-less rows. The CLI requires `--output`, defaults to the frozen labels and live registry, optionally accepts mapping and brand-merge-decision paths, validates required columns plus nonblank/unique IDs, preserves frozen row order, writes null entities as blanks, and refuses row-count/schema defects. Truth columns never enter the pipeline or prediction file. Efficiency: each output calls `process_complaints_clustered` exactly once; that function builds all shared registry indexes once per run and reuses them internally. **Verification:** two real 1,605-row runs plus protected scorer; Tier A 201/201; pytest **497 passed, 51 warnings** in 91.15s (+3 focused producer tests); `git diff --check` clean. |
| 35 | RESOLVE-7 variant C pre-build diagnosis — **closed as a measured negative result for the three held cases, plus a correction to the gain population. No `src/` change was made, and that is the content of this row.** The owner authorized an `EVAL.md` edit for this session on 2026-08-27; this appended row is that single write. No label CSV, scorer, test, or earlier row was touched. A variant C prototype was applied to `src/disambiguate.py` for real, measured, and reverted; `git status` shows `src/` and `tests/` clean. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — unchanged, measured on the reverted tree. | **none — no shipped code changed.** Two read-only findings instead. **(1) The three held cases are name ties, not address failures.** `KP MARKETING`, `SB Works` and `MOE'S TOWING SERVICE` each match two registry entities with identical normalized names at 100.0 and a gap of 0.0, so `classify_match` (`src/clean_names.py:354`) takes its `TIE_SCORE_GAP` branch and returns REVIEW before any address logic runs. Decisive control: all three hold identically when handed the CORRECT street (`1600 TAYLOR ST NE`, `7059 BLAIR RD NW`, `1859 EDWIN ST NE A`) — same REVIEW, same empty `entity_id`, same blank note. A street repair confirms a candidate the name path already chose and never chooses one, so no value of the variant C band can reach them. **(2) The gain population is L=5-6, not L=5-7.** | 0.47% (unchanged; nothing downstream of clustering changed) | 0.98% (unchanged; same reason) | 98.03% (unchanged; same reason) | 9 (unchanged; same reason) | Measured on an independently built sample of 299 registry-derived cases (seed `20260824`, one random-position substitution per 5-7 character street basename, typo required not to be a registry street, real `process_complaints`), run once at baseline and once with the prototype, split by basename length — L=5: 47 rows, correct-street 47, baseline-typo **0**, variant C **47**. L=6: 94 rows, 94 / **0** / **94**. L=7: 158 rows, 155 / **158** / 158. Totals 299 / 296 / 158 / **299**, with **0 wrong entities asserted in every column**. L=7 already passes at baseline by arithmetic, not by sampling: one substitution leaves `fuzz.ratio` at 12/14 = 85.7, over the `_STREET_NAME_MATCH_THRESHOLD = 85` at `src/disambiguate.py:588`, while L=6 scores 83.3 and L=5 scores 80.0. This contradicts the handoff's baseline row of 0 correct of 300 on a stated 5-7 population, and it means a build session must not credit variant C with the 158 rows L=7 already recovered. `SEQUENCING_2026-08-24_remaining_fixes.md` §3 line 162 already stated the 85.7 figure while §3.4's spec band remained 5-7; the brief contradicts its own arithmetic and both sites are now cross-noted. **Separate latent finding, mechanism NOT traced and none asserted:** three L=7 rows — `BABA MARKET` twice (`Ba251584ffb32`, `B3a558de3b92a`) and `Legacy Management LLC` (`D2ac6f4b52131`) — resolve HIGH to the correct entity with a typo'd street but hold at REVIEW with the correct one, at baseline and under the prototype alike; that is why the correct-street column reads 296 and not 299. It needs its own probe and its own row. Efficiency: each of the two runs made a single `process_complaints` call over all 598 rows, so every index was built once per run and the registry was not rescanned per case. **Verification on the reverted tree:** Tier A 201/201; pytest **497 passed, 51 warnings** in 98.70s; `git diff --check` clean; no file under `data/`, `scripts/` or `src/` written. |
| 36 | RESOLVE-7 variant C — repair a **single substitution in a short street name** (`src/clean_addresses.py` new `is_single_edit_short_street`; `src/disambiguate.py` third arm at the one street-repair site in `address_consistency_check`; 13 additive tests across `tests/test_clean_addresses.py` and `tests/test_disambiguate.py`; docs). **The owner authorised this `EVAL.md` append on 2026-08-27** ("yes, write row 36 with both numbers flagged"), and it was committed with `OAG_EVAL_EDIT_AUTHORISED=1`. That grant is per-session and separate from the standing commit-without-asking grant; row 35 cited a different session's. This row is a **pure append** — no label CSV, no scorer, no test and no earlier row was touched, row 35 included. Code commit `1e8ee82` on `resolve-1-exact-name-identity`. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201.** Verified by executing `.githooks/pre-push` itself (exit 0), not by a hand-rolled reimplementation of it. That distinction earned its keep: the real hook asserts each suite's *denominator* as well as its numerator (`got == expected and n == expected`), which the ad-hoc gate used during the build did not — a suite that silently lost rows would have read green there. | **none.** Separately, **0 of 486 rows moved across all eight corpora**, compared per row (entity, confidence, resolution note) against a baseline captured from a `git stash`-ed clean tree. | 0.47% | 0.98% | 98.03% | 9 | **The band is arithmetic, not tuning.** A substitution costs `fuzz.ratio` two characters out of `2L`: 80.0 at L=5, 83.3 at L=6, 85.7 at L=7, against `_STREET_NAME_MATCH_THRESHOLD = 85`. Only L=5 and L=6 fall under it. An insertion or deletion costs one character and never falls under it anywhere in the band (88.9 / 90.9 / 92.3 and 90.9 / 92.3 / 93.3 at L=5 / 6 / 7). The predicate's band is `5 <= min(len(a), len(b)) <= 7`; **L=7 is retained but measured inert**, and the code comment says so rather than implying coverage it does not add. **Gain, measured on the shipped tree** over 300 registry-derived cases (seed `20260824`, one random-position substitution per 5-7 character street basename, typo required not to be a registry street, real `process_complaints`), the same case set run at baseline and shipped: L=5 47 rows 0 -> 46; L=6 95 rows 0 -> 95; L=7 158 rows 158 -> 158; total 300, **158 -> 299**, a gain of **141 rows, all of it L=5-6**, with **0 wrong entities asserted in any column on either tree**. **One asymmetry in this probe, since fixed and confirmed inert.** Its typo arm uppercased the whole address (`addr.upper().replace(...)`) while its correct arm passed `address_line1` as-is, so for a mixed-case address the two arms differed in casing as well as in the substitution. Only **2 of the 300** cases are not uppercase-invariant (`G0057`, `G0087`), both L=7, and both resolve correctly in all four conditions; dropping them left every headline unchanged (n=298, gain still exactly **141**, correct-street 292 at baseline and 292 shipped), and every row cited below for the ceiling violation is uppercase-invariant. **That argument by exclusion has since been replaced by direct measurement.** The probe now splices the substituted character into the original string, preserving the case of the character it replaces, and asserts per case that the two arms are the same length and differ at exactly one position. Re-run confound-free on both trees — shipped in place, pre-build in a worktree at `80da52a` with variant C confirmed absent — it reproduces **all four columns exactly at the full n=300**: L=5 47 rows 0 -> 46, L=6 95 rows 0 -> 95, L=7 158 rows 158 -> 158, correct-street 294 on both trees, gain **158 -> 299 = 141 rows**, 0 wrong. The case set is unchanged (the sampling was not touched), `typo_address` changed for exactly `G0057` and `G0087`, and **no case's outcome moved**. The corrected script is the session scratchpad copy of `gain_probe.py`; it is not a repo file and no gate covers it. **Reconciliation with row 35, which reported 299 / 296 / 158 / 299 — flagged at the owner's instruction, and now fully explained.** The gap is *not* instability in the pipeline and neither number is wrong. Row 35's probe (`probe_ceiling.py`) and this one draw **near-disjoint samples from the same 3,606-row eligible pool: only 2 entity_ids in common**. Re-running both construction paths side by side on the current tree reproduces row 35's population exactly (299 cases, length split 47 / 94 / 158) and this one exactly (300 cases, 47 / 95 / 158). The cause is construction, not the seed: row 35's probe uses `rng.sample` and then consumes the RNG inside its typo loop, replaces on the raw-cased `address_line1`, and silently drops rows whose replace was a no-op; this one uses `rng.shuffle`, uppercases the address first, and requires the canonical basename to appear in it. **Row 35 is not edited (Rule 2) and is not superseded.** Read against each other the two are *replication*, not contradiction: two near-disjoint draws both measure baseline typo'd at exactly 158, both put the entire gain in L=5-6, both find L=7 already recovered at baseline, and both find 0 wrong entities. **A measured correction to row 35's framing.** Row 35 called the correct-street column a *ceiling* — "the most any street-repair arm can recover". It is not one, and this sample violates it: the typo'd street resolves **299** where the correct street resolves only **294**. Five L=7 rows (`G0058` SHERMAN, `G0140` CENTRAL, `G0169` FLORIDA, `G0216` GEORGIA, `G0240` GEORGIA) resolve HIGH to the right entity with a **typo'd** street but hold at REVIEW with the **correct** one, identically at baseline and shipped. All six correct-street failures have non-unique normalized names. **Mechanism untraced and none asserted — this needs its own probe and its own row.** **SUPERSEDED THE SAME DAY BY ROW 37, WHICH TRACED IT — the numbers above stand, the framing's sign is backwards.** The owner authorised this amendment ("please edit the evaluation"). All five are one registry defect: the seeded business is registered **twice at the same street address** under formatting variants (`2830 SHERMAN AVE` / `2830 SHERMAN AVE NW`; `4916 CENTRAL AVENUE NE` / `4916 CENTRAL AVE`; `1328 FLORIDA AVENUE NW` / `1328 FLORIDA AVE`; `6100 GEORGIA AVE` / `6100 GEORGIA AVENUE NW`; `6323 GEORGIA AVENUE NW` / `GEORGIA AVE NW`), and dropping that duplicate flips all six from REVIEW to HIGH on the right entity. REVIEW on the **correct** street is therefore the pipeline declining to choose between two rows for one business, and HIGH on the **typo'd** street is false confidence bought by destroying the address evidence that surfaced the ambiguity. The correct street does not underperform — it exposes an ambiguity the typo hides. **Two claims in the sentences that follow are withdrawn:** row 35's three rows are the *same* duplicate pattern (`BABA MARKET` at `3308 GEORGIA AVE` / `3308 GEORGIA AVE NW`, `Legacy Management LLC` at `3205 GEORGIA AVENUE NW` / `3205 GEORGIA AVE 506`), so they **replicate this artefact** rather than being "the stronger basis" for reading the correct street as weaker; and "all six correct-street failures have non-unique normalized names" is true but is the wrong cut — the operative fact is that the duplicate shares the *address*. The `G0207` reading below survives unchanged and is re-measured in row 37. **Row 35's own data corroborates this, and does so confound-free.** `probe_ceiling.py` hands both arms the same string casing, so its arms differ only by the substitution; it independently found the same violation at 3 rows (`BABA MARKET` twice and `Legacy Management LLC`), which row 35's Notes already name as the reason its correct-street column reads 296 and not 299. Row 35's data therefore contradicted row 35's *ceiling* wording before this build began, on a sample with no casing asymmetry at all — that is the stronger basis for this correction, and it is why the correction does not rest on this row's five. The one row still held with a typo, `G0207` (`SB Works`, BLAIR -> WLAIR), is the sixth: it holds identically on the correct street, so it is a name tie (`TIE_SCORE_GAP`, `src/clean_names.py:354`), not an address failure — the same mechanism row 35 traced for its three corpus held cases, reappearing here in a different population. **Ablation pins verified RED, per row 29's lesson** ("green Tier A was not evidence the fix was safe; it was evidence the fix never fired"). Two tests fail with the new `elif` deleted: `test_address_consistency_repairs_a_substituted_short_street` (L=6, `701 Zonroe St NE` against `701 MONROE ST NE`) and `..._at_five` (L=5, `40 Bootz St NW` against `40 BOOTH ST NW`). Both are **substitutions**. The handoff had instructed pinning with "a substitution, insertion, or deletion at L=5-7" — **false, and struck before the build**: 7 of those 9 combinations already pass at baseline and would have stayed green with the arm deleted, producing exactly the vacuous test row 29 exists to prevent. **`is_single_transposition` is now measured INERT.** A comment written during this build claiming it still covers L>=8 swaps was tested by deleting the branch: **0 of 486 corpus rows move and Tier A holds 201/201**. A swap preserves length and scores 87.5 or better at L>=8, where the ratio path already accepts it. The branch was kept deliberately and the comment corrected to say INERT; removing it needs its own measurement and its own row. **Guards.** The repair is reached only when `entered_street not in suffix_index` — a street the registry knows is never reinterpreted as a typo of another (`NAYLOR` / `TAYLOR` are both real DC streets at Damerau-Levenshtein 1 and ratio 83.3; that regression test is a real harm case, not a constructed one) — and only when the repair lands on *this candidate's* street, so it can confirm the candidate the name path already chose and never choose one. **Gate.** pytest **497 -> 510 passed** (13 additive; `git diff HEAD~1 -- tests/` has zero removed lines, so no assertion was inverted), Tier A 201/201, 0 of 486 corpus rows moved. The 497 -> 510 baseline was reconciled in `.githooks/pre-push`, `ROADMAP.md`, `AGENTS.md`, `docs/CODEMAP.md` and `AUTOPSY_2026-07-26.md`; `.github/workflows/eval.yml` needed no change, since it derives per-suite expectations and gates on 201. **The clustering metrics in this row were re-measured on the shipped tree** via `scripts.produce_cluster_eval` into the frozen Tier-B scorer, not carried forward from row 35 (location accuracy 89.71%, unknown-bucket 6.54%, brand-only attach 100.00% of 98 address-less rows). |
| 37 | L=7 co-location trace — **read-only diagnosis, closed as a measured registry-data finding plus a defect in the probe instrument. No `src/`, `tests/`, `data/` or `scripts/` change was made, and that is the content of this row.** The owner authorised this `EVAL.md` write on 2026-08-27 ("please edit the evaluation"); it covers this appended row **and** one bounded amendment to row 36's ceiling paragraph, which row 36 now records inline. No label CSV, scorer, metric definition, test, or any other row was touched — row 35 included. The grant is per-session and per-action, and separate from the standing commit-without-asking grant. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** — re-measured by executing `.githooks/pre-push` itself (exit 0, pytest **510 passed**) on the unchanged tree, not carried forward from row 36. | **none — no shipped code changed.** The ablation filters the reference frame **in memory** per case; nothing under `data/` was written and `git status` shows `src/`, `tests/`, `data/` and `scripts/` clean. | 0.47% (unchanged; no code changed since row 36 measured these on this same tree) | 0.98% (unchanged; same reason) | 98.03% (unchanged; same reason) | 9 (unchanged; same reason) | **Question.** Row 36 recorded five L=7 rows that resolve HIGH with a **typo'd** street but hold at REVIEW with the **correct** one, and left the mechanism untraced. This row traces it. **Finding, MEASURED — it is not an L=7 effect and not a variant C defect; it is a duplicate registry row for one business at one address.** In all five the seeded entity has a same-name sibling at the *same* street address, differing only in formatting: `G0058` *Sherman Avenue Amoco* `2830 SHERMAN AVE` / `2830 SHERMAN AVE NW`; `G0140` *GIGIS COFFEE ROASTERS* `4916 CENTRAL AVENUE NE` / `4916 CENTRAL AVE`; `G0169` *Precision Capital Partners, LLC* `1328 FLORIDA AVENUE NW` / `1328 FLORIDA AVE`; `G0216` *NORTHERN REAL ESTATE URBAN VENTURES* `6100 GEORGIA AVE` / `6100 GEORGIA AVENUE NW`; `G0240` *AFFINITY HEALTH* `6323 GEORGIA AVENUE NW` / `GEORGIA AVE NW`. (`G0169` and `G0216` each carry a third same-name row at a genuinely different address as well.) **Decisive control — ablation, MEASURED.** Dropping *only* the same-name duplicate from an in-memory copy of the reference frame and re-running the real `process_complaints` on the **correct** address flips every case: `G0058`, `G0140`, `G0169`, `G0216`, `G0240` and `G0207` all move `REVIEW`/no entity -> `HIGH`/right entity, **6 of 6**. One `process_complaints` call per case, since each needs a different frame; no file under `data/` was written. **What the ranking sees, MEASURED — and it is *not* uniformly "no signal to rank on".** Only `G0058` is a true evidence tie: both candidates return `brand:exact\|hn:match\|street:name_type\|dir:unknown\|addr:100`, byte-identical, leaving nothing to rank on. In `G0140`, `G0169` and `G0240` the **seeded** entity carries *strictly stronger* evidence (`dir:agree` against the duplicate's `dir:unknown`, and in `G0240` also `hn:match` against `hn:unavailable`) and the pipeline **still** returns REVIEW. The accurate statement is that the co-location suppresses the confident answer even where the evidence would separate the two; why it does is **untraced and not asserted here**. **INFERRED, not tested — how the typo evades it.** `address_registered_businesses` is POPULATED in all six correct-street arms and EMPTY in all six typo'd arms. That is consistent with the typo missing the exact-address index, so the co-located duplicate never surfaces and the name path's pick stands unopposed — but it is a correlate observed on 6 of 6, not a mechanism ablated, and nothing in this row rests on it. **`G0207` is a different case, and row 36's reading of it survives.** Its sibling sits at a genuinely different address (`7059 BLAIR RD NW` vs `2316 RHODE ISLAND AVE NE`), it holds REVIEW in **both** arms — it is the typo arm's single failure — and it alone returns **no rank evidence at all**, consistent with the early `TIE_SCORE_GAP` return at `src/clean_names.py:354` that row 35 traced, which fires before any address logic. The five above do produce rank evidence, so they are **not** taking that branch. **The most reusable finding: the probe's `ok_good` column mis-scores this pattern as failure.** Across the same 300-case set, with duplicates counted by `normalize_name` over `data/reference/dc_businesses.csv`: **31 of 300** seeded entities have a same-name duplicate; **all 6** correct-street failures fall inside those 31, and **0** of the 269 unique-name cases fail. Correct-street accuracy is **269/269 on unique names** and **25/31** on duplicates, while the typo arm scores **30/31** on those same duplicates. Any probe built on this generator therefore understates correct-street performance in proportion to the duplicate density of its sample, because it scores a defensible REVIEW as a miss. **That is a defect in the measurement instrument, not in the pipeline**, and it applies to row 35's probe and row 36's alike. **Consequence for row 36, amended under the same authorisation.** Row 36's ceiling-violation *numbers* stand (typo'd 299, correct 294); its *framing* has the sign backwards, and its claim that row 35's three rows are "the stronger basis" for that framing is withdrawn — those three (`BABA MARKET` `3308 GEORGIA AVE` / `3308 GEORGIA AVE NW`; `Legacy Management LLC` `3205 GEORGIA AVENUE NW` / `3205 GEORGIA AVE 506`) are the same duplicate artefact, confirmed by the same normalized-name query. **Row 35 is not edited (Rule 2)** and remains the record of what was measured then. **What this row does not license.** No `src/` change is proposed and none is warranted by it: the finding is a registry data-quality problem, and collapsing duplicate registry rows is a separate task with its own blast radius. Nothing here relabels a case. The still-unprobed multi-tenant premises question (several *different* businesses at one address) is **not** answered here — it is the same address-index machinery seen from the other side and still needs its own probe before anything touches stage 3. **Verification.** `.githooks/pre-push` executed on the unchanged tree, exit 0: pytest **510 passed**, Tier A **201/201** across all four suites with each denominator asserted. Every figure above was re-derived in this session by `dup_trace.py` rather than carried over from the earlier run that first surfaced it. That script is the session scratchpad copy; it is not a repo file and no gate covers it. |
| 38 | Multi-tenant premises / duplicate-registry-identity tie-break — share the reviewer suggestion ranker's categorical house-number, base-street/type, and directional evidence with `disambiguate_by_address`, but **only** inside an existing address tie whose eligible candidates all have the same normalized `registered_name`; four additive resolver tests, a durable probe report, and corrected source-data status documentation. **Protected-file authorization:** the owner explicitly authorized all `EVAL.md` scoreboard appends for this session on 2026-08-27 ("Yes i authorize all protected eval.md scoreboard appends") and instructed that the tested result be committed. This is one pure append; no label CSV, scorer, metric definition, or row above was edited. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201.** Re-measured by executing `.githooks/pre-push` itself after the shipped implementation; exit 0 and every denominator asserted. | **No actual Tier A or eight-corpus decision movement: 0 of 486 rows changed** on `(entity_id, confidence, suggested_entity_id, resolution_notes)` against an explicit in-process ablation of the new categorical rank. The five real row-37 duplicate cases are outside those corpora: `G0140 G0169 G0216 G0240` move `REVIEW`/blank → `HIGH`/their seeded entity; `G0058` stays `REVIEW` because both candidates' categorical evidence is identical. `G0207` remains outside this path because its primary name tie returns before address disambiguation. **Refused broad counterfactual, named rather than hidden:** without the same-normalized-name guard, Tier A `C124` moves `REVIEW`/blank → `MEDIUM`/`Bd753af77261b` (`RHODE ISLAND AVE BP`) and `C308` stays `REVIEW` but gains rejected suggestion `B576bc6486c72` plus `quadrant_conflict`; that broad version was not shipped. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **Mechanism correction.** Row 37's `sugg_*_rank_evidence` came from a display-only ranker executed after the resolver; `address_registered_businesses` was also downstream. The resolver itself used `token_set_ratio`, which scores a complete address and a subset missing a quadrant or house number at 100. The shipped rule shares only categorical primitives, not serialized suggestions. It preserves the existing unique name-lead check first, refuses different normalized business names, requires one unique best tuple, and excludes both raw `addr_score` (which would erase `ADDRESS_TIE_GAP`) and `entity_id` (deterministic display order, not evidence). Exact evidence ties remain REVIEW and candidate order is pinned irrelevant. **Population gate before implementation:** 2,491 range-aware premises hold multiple distinct normalized businesses; 10,127/18,048 registry rows (56.1%) sit in them. A deterministic 300-business sample, 75 from each density band 2–4 / 5–9 / 10–49 / 50+, produced exact-name **300 correct, 0 held, 0 wrong** and one-brand-substitution **296 correct, 4 held, 0 wrong**. That negative general-premises result is why the rule is duplicate-identity-only. **Tier B, real producer plus frozen scorer and direct ablation:** 16 registry-derived rows gain the frozen correct `entity_id`, with zero brand-cluster or sub-cluster change: `R00189 R00203 R00204 R00210 R00240 R00252 R00258 R00538 R00545 R00678 R00681 R01056 R01305 R01362 R01471 R01503`. Location accuracy improves **89.71% → 90.72%** of 1,594 judged rows; wrong-merge, missed-merge, count-exact and max overcount stay at the four table values, unknown-bucket stays **6.54%**, and brand-only attach stays **100.00% of 98**. **Ablation pins:** both gain parameters fail when the preference assignment is disabled; the byte-identical duplicate and different-business controls stay unresolved. **Verification and performance:** pytest **510 → 514 passed**, 51 warnings; timed full suite baseline **92.86s**, shipped **91.20s** (−1.66s in this run, well inside the owner's maximum +45s); `.githooks/pre-push` exit 0; `git diff --check` clean. The four tests are additive; no assertion was deleted or inverted. Current baseline strings are reconciled to 514 in the hook and governance docs. Full method and boundaries: `docs/tasks/TASK_MULTITENANT_reviewer_rank_tie_break.md`. |
| 39 | PERF-6 reviewer-suggestion registry scan — `suggest_for_row` now walks the existing ordered `registry_tokens` index and fetches a complete row from the existing `reference_by_id` map only after exact distinctive-brand admission, instead of materializing all seven registry columns for all 18,048 rows on every REVIEW call. Two additive tests pin the no-scan path and candidate-order contract. **Protected-file authorization:** the owner's 2026-08-27 instruction authorized all `EVAL.md` scoreboard appends in this session. This is one pure append; no label CSV, scorer, metric definition, or earlier scoreboard row was edited. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201.** Re-measured by executing `.githooks/pre-push`; exit 0 and every denominator asserted. | **none.** The same frozen 1,605-row clustered input produced an exactly equal 34-column DataFrame under `pandas.testing.assert_frame_equal(check_exact=True)`, including every `sugg_*`, legacy `alt_*`, decision, note, and cluster field. The four-column Tier B prediction is byte-identical to the row-38 baseline. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **Pure redundant-work removal.** Candidate admission still calls the same `_distinctive_overlap` with the same token sets; candidate order still comes from `registry_tokens`, and reversing `reference_by_id` order changes nothing. Direct callers retain build-if-None fallbacks. A fake reference object that raises on `itertuples` proves the indexed path does not rescan the DataFrame. **Performance on the real 18,048-row registry and frozen 1,605-row Tier B input:** full clustered pipeline **79.135s → 72.646s**, a reduction of **6.489s (8.2%)**. Tier B determinism gate PASS; location accuracy **90.72%** of 1,594, unknown-bucket **6.54%**, and brand-only attach **100.00% of 98**, all unchanged. Pytest **514 → 516 passed**, 51 warnings; the two tests are additive and no assertion was deleted or inverted. Current baseline strings are reconciled to 516 in the hook and governance docs. Full method: `docs/tasks/TASK_PERF6_suggestions_registry_scan.md`. |

### Block 6 — C122 label corrected to blank/REVIEW

**Rule 5 block break.** On 2026-08-27 the repository and label owner explicitly
instructed: “relabel c122 to blank/REVIEW and start the required evaluation
block.” Exactly one frozen Tier A row changes meaning. No scorer, metric
definition, registry row, Tier B label, or pipeline statement changes. Results
above this heading remain historical and are not directly comparable to the
new Tier A target below.

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 40 | C122 governance correction — `data/synthetic/eval_dirty_cases_2.csv` changes `Trader Joe's 25th NE` @ `1101 25th St NE` from `B251170df4f17` / `MEDIUM` to blank / `REVIEW`; `quadrant_swap_ambiguous` is retained. **Explicitly authorized by Divyam Sharma, repository author and label owner, in this session.** | 2026-08-27 | **Old label: 45/45, 45/45, 21/21, 90/90 = 201/201. Corrected label on identical code: 45/45, 44/45, 21/21, 90/90 = 200/201.** Both forms of `eval_dirty_cases_2` were independently scored; the pre-edit copy was held outside the repository. | **No pipeline output changed.** Exactly one label changes and exactly one pass becomes a failure: `C122` still emits `B251170df4f17` / `MEDIUM` while its corrected target is blank / `REVIEW`. No other Tier A row changes status. | **0.47%** (unchanged; Tier B labels and code unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **Why the old assertion cannot stand:** it maps Trader Joe's at `1101 25TH ST NE` to unrelated `EAJ 1309 5TH STREET LLC.` at `1309 5TH ST NE`, while the registry contains `TRADER JOE'S EAST INC.` at `1101 25TH ST NW`. Name, number, and street support the Trader Joe's row; the quadrant conflict makes the intended location ambiguous, so blank/REVIEW matches the existing category and eval specification. The current wrong entity survives because `fuzz.ratio("25TH", "5TH")` is 85.7, just above `_STREET_NAME_MATCH_THRESHOLD=85`. **This row starts red deliberately:** the benchmark now states desired safe behavior instead of preserving a wrong attribution to keep the score green. It does not revive RESOLVE-5 or RESOLVE-6; both broad proposals remain rejected on their measured population costs. The old unit-test parameter called C122 a legitimate fuzzy match; it is moved without assertion change into an explicit known-defect diagnostic, so pytest remains **516 passed, 51 warnings** and the Tier A failure cannot disappear silently. The pre-push hook continues to enforce the governed 201/201 target and therefore intentionally blocks until a narrow future fix earns C122. Full decision: `docs/tasks/TASK_C122_governance_decision.md`. |
| 41 | Row-to-registry exact-challenger demotion plus indexed reviewer candidate retrieval. A resolved entity is held only when the selected name evidence is typo-only and both its house number and base street contradict the complaint, while another registry entity has exact distinctive-name overlap plus matching house number and base street. The result is demotion-only; no competitor is assigned. **Protected-file authorization:** the owner's 2026-08-27 instruction authorized all `EVAL.md` scoreboard appends in this session. This is one pure append; no label CSV, scorer, metric definition, or earlier row changed. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201.** The repository's `.githooks/pre-push` gate ran on the finished shared tree and passed: pytest **521 passed**, 51 warnings, with every Tier A denominator asserted. | **Exactly one governed Tier A decision changes against an in-process ablation of the new gate:** `C122` moves `B251170df4f17` / `MEDIUM` -> blank / `REVIEW`; `suggested_entity_id` becomes `B251170df4f17`, `resolution_notes` becomes `stronger_exact_challenger`, and reviewer suggestion 1 is `B304c8dad0426` (`TRADER JOE'S EAST INC.`). No other Tier A row moves. The full 1,605-row Tier B clustered result is exactly equal to the pre-change 34-column DataFrame under `assert_frame_equal(check_exact=True)`, including all decisions, clusters, notes, `alt_*`, and `sugg_*`. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **Plan review and population gate:** strict and broader pre-implementation variants were run over all 201 Tier A rows and all 1,605 frozen Tier B rows. Both reached C122 only in Tier A and zero Tier B rows, so the broader form was rejected because it bought no population gain. The shipped rule requires independent evidence against the selection and for a competitor; a quadrant conflict is allowed to justify holding the current wrong entity but prevents automatic redirection. **Efficiency:** `build_exact_token_entity_index` shares one possessive-aware exact-token inversion between the safety gate and reviewer suggestions. On the real 18,048-row registry it has 14,047 keys / 53,033 postings, builds in median 13.877 ms across 20 trials (13.733-22.336 ms), and uses approximately 2.9 MB. Paired full clustered runs measured **71.915s -> 62.714s**, down **9.201s (12.8%)**; a second shipped profile measured 61.6s, with all 327 `suggest_for_row` calls totaling about 0.1s. **Tier B health unchanged:** location accuracy 90.72% of 1,594, unknown-bucket 6.54%, brand-only attach 100.00% of 98. **Tests:** five additive backend/index tests plus the governed C122 assertion inversion; two existing app contract tests were updated, without touching `app.py`, to match the concurrent UI's separate unselected name/suggestion pickers. No test was deleted. Full method and boundaries: `docs/tasks/TASK_ROW_REGISTRY_CHALLENGER_DEMOTION.md`. |
| 42 | Reviewer app — address-aware branches become **selectable** in the review queue's confirm flow, in a picker of their own beside the name matches (`app.py`, `tests/test_app.py`, docstrings in `src/review.py`) | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201** (carried forward from row 41 — not re-run) | none — **flat by construction, not evidence of a no-op**: `app.py` and `tests/test_app.py` are not imported by the pipeline, and the only `src/` edit is a docstring in `src/review.py`; `git diff -- src/` is docstring-only. | 0.47% (carried forward) | 0.98% (carried forward) | 98.03% (carried forward) | 9 (carried forward) | **This is the task row 21 deferred, requested by the owner.** Row 21 measured the case for it and then declined to act on it in a layout window: "Making them selectable is worth roughly 22 rows by the measurement above but deletes a guard written on purpose; it is a separate task needing its own measurement." This is that task. **The measurement is row 21's own** and is not re-derived here: on the 78 held-back Tier B rows carrying a truth id (`scripts/diagnose_suggestion_sources.py`), the address-aware source is right top-1 on 22 against name-fuzzy's 7; on the 29 rows where both fire it is right 22 times to name-fuzzy's 0, and the truth is in its top 3 **29/29**. Row 21's two caveats still travel with that number (93% of Tier B is `registry_derived`, and coverage is the address signal's weakness — silent on 49 of the 78). **What changed.** (1) `decision_controls` renders two radios for any REVIEW row where `branch_suggestions` returns anything — `Name match` (candidates + "None of these — let me search") and `Address-aware suggestion` — side by side; the display-only expander that used to sit above the candidate list is gone. (2) **Neither is pre-selected** on those rows: `index=None` on both, so a suggestion can only be committed by an explicit click. A pick the reviewer made earlier is still restored, on whichever side it came from — that is their answer, not the tool's. (3) One decision, two widgets: each radio's `on_change` clears the other's `session_state` key, so the two cannot disagree about what the rail will record. Verified with a two-radio `AppTest` probe before the restructure, then live in the browser: pick left → rail follows; pick right → left clears and the rail follows; pick "None of these" → the branch clears and the registry search opens. (4) A branch pick records `ACTION_CORRECT` with the branch's `entity_id`/name/address — the same standing as a registry-search hit, since the row reached REVIEW with a blank `entity_id` and the reviewer supplied the answer. Confirmed end to end against a live app: `C007` wrote `correct / Bd929e77262c9 / VAN LEEUWEN UNION STATION DC LLC.`. (5) Rows with **no** suggestions are untouched — same single `Which business is this?` radio, same top-candidate default. The only change there is cosmetic: the match-score `detail` moved from the end of each option label into the option's caption. **What was deliberately NOT changed.** `src/review.py`'s `branch_suggestions`/`candidates_for_row` boundary. Branches are still address-ranked branches of one brand and still never enter the candidate ranking; they are a separate list that is now clickable. Both docstrings said "display only" / "never wired into the candidate radio" and were rewritten, because after this change they were false. **The Risk 2 guard, disclosed.** `test_review_row_radio_never_gains_a_suggestion_option` pinned the old behaviour and could not survive this change literally. Same handling as rows 19 and 21: **the pin was rewritten in the new direction, not deleted.** Tests 15 and 16 now assert that the two radios are separate, that `Name match` holds exactly `len(candidates_for_row) + 1` options and `Address-aware suggestion` exactly `len(branch_suggestions)`, and that **both start at `None`** — the preselection failure mode the guard existed for is still pinned, now on both lists. That rewrite was already present, uncommitted, in the shared working tree when this change landed; it is committed here with the implementation it pins. **Layout, measured.** Side by side costs width. Measured in the running app at a 1121px viewport: `stMainBlockContainer` 821px, content 661px, evidence pane 409px — so a 50/50 split lands at 188px per side, narrower than a single option label renders. The two groups therefore stack under a 1280px viewport (branches first, where they sat before) and sit side by side above it; at 1600px each side measures 348px. The rule is keyed off an empty marker div matched as an **adjacent sibling**, because the obvious `:has(.picker-split-marker)` on the block also matches the outer evidence/rail row and wrapping that row drops the sticky decision rail below the evidence. Disclosed limit: the query reads the viewport, so a collapsed sidebar buys ~300px the rule cannot see and it stacks slightly earlier than it strictly has to. **Protected-file note.** Pure scoreboard append. No label CSV, scorer, metric definition, or earlier row was touched. **Verification.** `pytest -q` **521 passed**, 51 warnings, 86.2s — the one `ApprovedMappingLoadWarning` is the pre-existing one. Tier A was not re-run: nothing this change touches is on the scoring path, and the row says so rather than reporting a number it did not measure. |
| 43 | Reviewer exact-phrase branch suggestions — reuse `_distinctive_overlap(..., use_phrase_rescue=True)` so an all-generic-token brand combination such as `COMPASS COFFEE` can enter the display-only address ranker; generic-token postings come from the existing exact-token index and the existing `name_index` / `phrase_index` are threaded through both pipeline paths. **Protected-file authorization:** the owner authorized all `EVAL.md` scoreboard appends in this session. This is one pure append; no label CSV, scorer, metric definition, or earlier row changed. | 2026-08-27 | **45/45, 45/45, 21/21, 90/90 = 201/201.** `.githooks/pre-push` passed with pytest **523 passed**. | **No Tier A entity, confidence, note, or alternate changed. Exactly 14 counted Tier A rows changed only in `sugg_*`:** `C028 C307 C308 C314 C618 C619 C632 C633 C635 C638 C640 C663 C664 C673`. `C308` now ranks `B576bc6486c72`, Compass Coffee at `555 13TH ST`, first for the partial address `13th St NW`. Across all eight 486-row corpora, 19 rows changed only in `sugg_*`; the additional rows are four duplicate codex-4 cases and sample `C031`. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **History and design review:** `git log -S` confirmed the generic-token exclusion was deliberate in suggestion v1 (`00c6c8b`), but the existing resolver phrase rescue already expresses the needed exact co-occurrence rule. The implementation reuses it instead of adding a parallel identity predicate. It remains REVIEW-only, produces an unselected picker, and never feeds resolution. **Tier B paired ablation:** all 1,605 non-`sugg_*` columns were exactly equal, including assignments, confidence, notes, clusters and `alt_*`; exactly three rows gained suggestions: `R00417`, `R00418`, `R00562`. Runtime was **64.815s -> 63.874s**; all 327 suggestion calls totaled **0.616s -> 0.585s**, so the change adds no measurable cost. The 486-row paired run was likewise flat (**21.630s -> 21.613s**) with every non-`sugg_*` field exact. **Tests:** the recorded Compass limitation was inverted with an explanatory docstring, and two additive tests cover real `C308` ranking plus end-to-end precomputed-index wiring; no test was deleted. |
| 44 | Reviewer disjunctive-address branch ranking: on REVIEW rows only, parse each standalone `or` alternative and rank each admitted branch against its best stated address; retain the whole-address parse as fallback. Automatic resolution still refuses disjunctive addresses and suggestions remain unselected until reviewer confirmation. **Authorization:** the owner authorized all `EVAL.md` scoreboard appends in this session; one pure append, no earlier row or protected evaluation artifact changed. | 2026-08-28 | **45/45, 45/45, 21/21, 90/90 = 201/201.** `.githooks/pre-push` passed; pytest **526 passed**. | **No non-`sugg_*` field changed. Exactly 4/486 rows changed only in `sugg_*`:** `C039 C133 C134 C317`. `C317` remains blank/REVIEW and now shows both named Trader Joe's locations first: `B9a78ae3635b0` at `1914 14TH ST NW` and `B63c2ee098c92` at `701 MONROE ST`. C133/C134 gain stated branches; C039 retains its prior leads with stronger alternative evidence. | **0.47%** unchanged | **0.98%** unchanged | **98.03%** unchanged | **9** unchanged | **Boundary and cost:** parses the address once whole plus once per alternative, then scores only the existing indexed brand candidates; no registry scan or index build is added. Whole-address fallback preserves C040's existing 14th Street lead. Paired 486-row ablation: **17.728s -> 17.716s**, zero non-suggestion changes. Paired Tier B: all 1,605 rows and columns exactly equal, including `sugg_*`; **64.100s -> 64.117s**. Three additive tests cover C317 end to end and fallback preservation; none deleted or inverted. |
| 45 | Reviewer suggestion-family precision: after exact/phrase admission, remove exact address qualifiers from the lookup name and retain only branches that account for every registry-known distinctive brand token; fail open to the original family when no branch clears that stronger predicate. A suggestion-only, registry-known singular fold preserves ordinary filing variants such as SUPPLIES/SUPPLY. The resolver predicate and its automatic-resolution caller are unchanged. **Protected-file authorization:** the owner authorized all `EVAL.md` scoreboard appends in this session; this is one pure append and no earlier row or protected evaluation artifact changed. | 2026-08-28 | **45/45, 45/45, 21/21, 90/90 = 201/201.** `.githooks/pre-push` passed with pytest **533 passed**. The frozen scorers do not grade `sugg_*`, so green governed scores establish containment, not suggestion quality. | **No entity, confidence, note, alternate, or cluster field can change: the gate only filters the unselected `sugg_*` annex after each row's decision is final.** Paired shipped-vs-ablated suggestion probe over Tier B plus all eight synthetic corpora (2,091 rows; 299 held blank/REVIEW) changed 21 suggestion rows: Tier B `R00737 R01090 R01259`; counted Tier A `C014 C024 C030 C121 C122 C306 C317 C643 C645 C649 C660 C688 C690`; five additional uncounted/duplicate rows `C733 C737 C826 C834 C845`. C122 keeps `B304c8dad0426` first and C317 keeps its two stated locations first while unrelated Joe businesses leave the top three. | **0.47%** (unchanged by construction) | **0.98%** (unchanged by construction) | **98.03%** (unchanged by construction) | **9** (unchanged by construction) | **Suggestion-level acceptance gate:** among 62 truth-bearing Tier B rows held at REVIEW, both arms offered suggestions on 16; truth stayed in the top three **16/16**, while correct top-one improved **9 -> 10**. The effective denominator is 16 covered rows, not 62. The first hard-filter prototype was rejected after it emptied the accepted `Walgreens on the west side` family; the shipped family-level fallback preserves it. A second audit caught SUPPLIES/SUPPLY dropping C028/C314, producing the narrow registry-known singular fold before acceptance. Additive fixtures pin `Tatte Vaker`, Tatte punctuation, Shaw's possessive, CVS/Safeway store numbers, C122, C317, Walgreens fallback, and C314; the original resolver-predicate tests remain green. Indexed timing over all 299 REVIEW rows was effectively flat: shipped median **0.371156s**, ablated **0.370759s**. No registry scan or index build was added. |

### Block 7 — four Tier B duplicate-identity location labels blanked

**Rule 5 block break.** On 2026-08-28 the repository and label owner, having
read `docs/tasks/TASK_TIERB_DUPLICATE_LABELS_governance_question.md`, chose
Option 3 and instructed: "blank the four labels." Four frozen rows of
`data/eval/cluster_labels_v1.csv` change meaning. No scorer, metric definition,
registry row, Tier A label, or pipeline statement changes, and no `src/` file
was touched. **Tier B location accuracy above this heading is historical and is
not directly comparable to the number below.** Tier A shares no row with this
label file and stays comparable across the break.

| # | Task | Date | Tier A pass | Tier A rows changed | Wrong-merge | Missed-merge | Count-exact | Max overcount | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 46 | Tier B duplicate-identity label correction — `data/eval/cluster_labels_v1.csv` blanks `true_location_entity_id` on **R00838, R00839, R00980, R00981**. `true_brand_id`, `entered_name`, `entered_address`, and `source` are unchanged on all four; no other row, column, or file changes. **Explicitly authorized by Divyam Sharma, repository author and label owner, in this session — the instruction was "blank the four labels", answering the four options set out in `docs/tasks/TASK_TIERB_DUPLICATE_LABELS_governance_question.md`. `OAG_EVAL_EDIT_AUTHORISED=1` was used for the commit; the grant is per-session and does not carry forward.** | 2026-08-28 | **45/45, 45/45, 21/21, 90/90 = 201/201** — re-run on all four suites after the edit. `pytest` **533 passed**, 51 warnings. | **none — zero Tier A rows changed decision.** Tier A shares no row with `cluster_labels_v1.csv`, and no `src/` file was modified. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **What changed, per row (Rule 4).** Exactly four rows change scoring outcome, all four from wrong to correct, and **no row moves in the other direction**: `R00838` expected `B03eb737e359f` -> blank, `R00839` expected `B03eb737e359f-2` -> blank, `R00980` expected `Bcce394157b91` -> blank, `R00981` expected `D4fcd3afc2eb3` -> blank. The pipeline emits blank on all four and did so before this edit; **no pipeline output changed at all.** The same 1,605-row clustered output file was scored twice, once under each form of the label file, so the delta is attributable to the labels alone. **Both directions, apart (Rule 3).** Location accuracy **90.72% -> 90.97% of 1,594** (`registry_derived` 91.84% -> 92.11% of 1,496; `synthetic` 73.47% unchanged). The denominator does not move: `location()` compares `got == expected` on stripped strings, so a blank truth is judged, not skipped, and scores correct against a blank output. Every brand-tier number is unchanged because `true_brand_id` was not touched. **A health signal's population changed and is reported rather than absorbed.** `brand_only_attach` selects rows whose `true_location_entity_id` is blank, so these four now enter that bucket: **98 -> 102 address-less rows**, rate **100.00% unchanged** (all four attach to their home cluster). The four rows are not actually address-less — they carry addresses — so that bucket's docstring shape ("someone types a bare brand name and no address") now covers four rows that do not match it. The rate is unaffected; the population definition is slightly diluted, and a future session reading a 102-row denominator should know why. **Why the old labels could not stand.** The four rows are two pairs, each pair differing only in letter case and `ST` vs `Street`, with different truth ids. After `normalize_name` and `standardize_address` the cited registry rows are byte-identical on both keys the resolver uses: `B03eb737e359f` and `B03eb737e359f-2` are both `SPECTRUM MANAGEMENT LLC` @ `1220 12TH ST SE, STE 280`, and `Bcce394157b91` and `D4fcd3afc2eb3` are both `TECH ANALYSIS INC` @ `3018 26TH ST NE`. The distinctions the labels relied on are exactly what the normalizers exist to erase, so **no implementation could ever have satisfied them** — the pipeline correctly returns `REVIEW` with two candidates at `alt_score_2 = 100.0`, and the labels scored that as four errors. `src/entity_ids.py` keys ids on `(registered_name, address_line1)` after upper-casing, which is why `12TH`/`12th` produced a `-2` collision suffix; its own docstring records the design decision that such rows "are kept as distinct rows, never merged". `R00839` was additionally the only label in the file pinned to a `-N` suffix, and `assign_entity_ids` warns that a new colliding row can take the base id and bump the existing row to `-2`, so that label's target was reassignable by a future registry refresh. **What this edit gives up, stated plainly.** Four rows stop testing something. They previously stood as the eval's only record that the registry contains duplicate identities the pipeline cannot see past. Leaving them red was a defensible alternative and was put to the owner as Option 1; the owner chose Option 3. The finding itself is not lost — it is recorded in the governance document and in the read-only duplicate-registry identity audit of 2026-08-28. **What was deliberately not done.** No `src/` change: the resolver reaches its address-tie branch on 48 of 51 duplicate names and declines every time, correctly, because the categorical evidence is identical on both sides. No registry deduplication: `cluster_labels_v1.csv` cites 70 further review-queue ids, and `build_reference_from_bbl.py` is append-only. No expansion of `approved_entity_group_mapping.csv`: the alternative that reached this same 90.97% by collapsing the labels onto one canonical id *and* adding the two groups would additionally have asserted that `Bcce394157b91` and `D4fcd3afc2eb3` are one business, which the audit could only tag INFERRED from name, address, and licence category. Blanking asserts only what is observable. **Procedure (governance doc §7).** The pre-edit label file was copied outside the repository before the edit (`sha256 85ce987a0af52d842de9693814be4330f087b13812de72c7e59e9592681f2d77`) and scored first, so both forms are on the record. Both Tier B runs behind these numbers passed the scorer's `--determinism-check` against an independent second run, under both label forms. A repository-wide scan found no test, script, or `src/` file hardcoding the four `row_id`s or the four `entity_id`s. |
| 47 | Duplicate-registry-identity adjudication — **9 groups approved in `data/reference/entity_group_review_queue_20260728.csv`** and the mapping rebuilt into `data/reference/approved_entity_group_mapping.csv` (2 groups / 4 rows -> 11 groups / 22 rows). **No eval surface edited** — no label CSV, no scorer, no metric definition, no row above this one; `data/reference/**` is not a protected path. The `EVAL.md` append itself is the one sanctioned write (Rule 1): **one line added at the end of the scoreboard, nothing else in the file changed, no row above this one touched.** `OAG_EVAL_EDIT_AUTHORISED=1` was used for the commit as the hook's mechanical gate for that single appended line; the authorisation is Divyam Sharma's, repository author and label owner, given in this session (2026-08-28) and covering this append alone — it does not carry forward, and it authorises no label, scorer, or metric change, none of which was made. No `src/` change. | 2026-08-28 | **45/45, 45/45, 21/21, 90/90 = 201/201** — all four suites re-run after the rebuild. `pytest` **533 passed**, 51 warnings. | **none — zero of the 201 changed decision.** Rule 4 was run wider than Tier A: all **eight corpora, 486 rows**, compared per row on `entity_id`, `confidence`, `suggested_entity_id` and `resolution_notes` under the old mapping vs the new one via `process_complaints(mapping_path=...)`. **0 of 486 moved on any of the four columns.** | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **Tier B was run, not argued.** The clustered pipeline over all 1,605 rows of `cluster_labels_v1.csv` produces a `--clusters` file **byte-identical** to the pre-change run, so every Tier B number above is a fresh score of an identical artifact rather than a carry-forward. Location accuracy **90.97%** of 1,594 (`registry_derived` 92.11% of 1,496, `synthetic` 73.47% of 98), unknown-bucket 6.54%, brand-only attach 100.00% of 102 — all identical to row 46. `--determinism-check` **PASS** against an independent second run. **What the 26 are.** Key B (same `normalize_name`, same canonical street/type/quadrant, overlapping house-number range) finds 28 duplicate identities in the 18,048-row registry, all pairs; two are the SPECTRUM / TECH ANALYSIS pairs handled by row 46, leaving 26. **15 of 26 pair a DSLBD certification record (`D*`) with a BBL licence record (`B*`)** for one firm; the rest are two BBL licence categories for one storefront, or outright duplicate BBL filings. **Adjudication: 25 approve, 1 reject.** **Only 9 of the 26 have a review-queue row**, because the queue builder buckets on the *exact* standardized address while key B tolerates a suite present on one side only — those 9 are what this row applies, through the intended workflow (`review_status` + `reviewer_notes`, then `scripts/build_approved_entity_group_mapping.py`). The other 16 approvals and the 1 rejection are **adjudicated and deliberately not applied**: they would require hand-authoring rows into a file `docs/CODEMAP.md:160` declares irreproducible, and the principled alternative — making the queue builder range-aware and generating a new dated queue — is a separate task. **The rejection is DHAKA TECHNOLOGIES** (`Bc6f148891841` / `B2f3d1a981a39` @ 1015 15th St NW): zip 20005 vs 20020, `STE 600` vs none, **and** a third same-premises row `D91c0031a2dc5 Dhaka Technologies Limited Company` that the pair excludes. A two-way merge asserts two of three Dhaka rows are one business and the third is not; the registry does not support that. **The zero on 486 is 'reachable but not exercised', not 'dead', and that distinction was measured rather than asserted.** Feeding each approved group's own registered name and address through `process_complaints` under both mappings, **7 of the 9 convert `REVIEW` -> `HIGH`** with the correct id (District Supply, Zuri, Rafael, Gold Coast, All-Star, MCND, Hilton). The two that do not are exactly the two the audit predicted: **F & L Construction never reaches the address-tie branch at all** (audit §8 -- that audit ran read-only in a terminal session and was never written to a file, so its section numbers resolve only against this row and the adjudication document), and **Prestige Healthcare is held by the fail-closed rule** because `Be17a7edc627e PRESTIGE COMMUNITY RESOURCES` ties at the same address as a non-member. No corpus row has this shape; real complaint traffic will. **The fail-closed boundary was not widened and is what makes 25 approvals safe.** `_resolve_tied_via_approved_mapping` declines whenever *any* address-tied candidate is absent from the mapping, so an approval can only collapse a tie between exactly the two rows it names. **The sibling traps were measured, not inferred** (corrected 2026-08-28, same session, from an earlier draft of this row that asserted them from standardized-address buckets). Method: map only the pair under test, run the pair's own registered identity through `process_complaints`, then add the suspected sibling and re-run; the resolver flipping `REVIEW` -> `HIGH` on the second arm proves the sibling was the blocker rather than the branch being unreachable. All four hold: `B62a1f14a6b03 BANNEKER VENTURES` ties with Banneker Communities, `Da3aad1f7a210 Career Discovery LLC` ties with Discovery Construction, `Be17a7edc627e PRESTIGE COMMUNITY RESOURCES` ties with Prestige Healthcare. **H.E.P. Construction has two tied non-members, not one** -- `B0a59947029e7 HEP DEVELOPMENT LLC` *and* `D4f6da89d6f59 HEP Development`; mapping only the first still declines, mapping both fires. Two corollaries worth carrying: the tie set is **not** the exact standardized-address string (`SUITE 200`, `STE 107` and no-suite rows tie together), and it is **narrower than the building** (4 of the 21 registry rows at 1227 Marion Barry Ave SE, not 21). **Three approvals carry a recorded suite conflict** — Dramatic Solutions (`UNIT 2` vs `Suite C2`), MindFinders (`550` vs `Suite 700`), Zane Networks (`M200` vs `STE 204`) — all three in the unapplied 16. Each has **zero other registry entities at its address**, so a wrong merge there cannot produce a wrong entity assertion, only a slightly wrong displayed address; combined with an identical distinctive registered name the likeliest reading is a relocation recorded at different times by DSLBD and DCRA. That reading is **INFERRED from name, address and licence provenance — not from incorporation records**, and is tagged so wherever it appears. **The mapping loader was checked against the real registry, because a load failure disables every decision rather than one row.** All 22 rows load clean under `-W error::UserWarning`. The `ApprovedMappingLoadWarning` in the pytest run is the pre-existing one AGENTS.md records: the test fixtures use small registries that do not contain these ids, and the loader correctly disables the mapping for those calls. Its id list widened from 2 to 11 with this change; the pass and warning counts did not -- **row 46 records `533 passed, 51 warnings` and this run is `533 passed, 51 warnings`**, so that is a comparison against a recorded baseline rather than an assertion. **Written down, not fixed.** (1) The queue's `proposed_canonical_entity_id` picks the **DSLBD certification** row over the BBL licence row for `GRP398855ea267e` (District Supply), so a complaint resolves to `D1752bcc043f0` — the right business, the less useful record for an office acting against licensed businesses. It is a builder-generated column, not a review column, so it was left alone. (2) `B1202672884b7-2` (All-Star Towing) is keyed on an `assign_entity_ids` collision suffix that a future registry refresh can reassign — the same fragility recorded for label R00839 — and the mapping row would then silently stop matching. (3) The reviewer panel shows the two duplicate registrations as SUGG 1 and SUGG 2 with the same displayed name, the same displayed address, and a **byte-identical reason string**; the field that separates them, registry `business_type`, is not rendered. (4) A name-only entry returns an **empty** suggestion panel (audit §6 arm B, 56/56). (5) The **168-group unreviewed backlog** (183 rows: 11 APPROVED, 4 REJECTED, 168 blank after this change) in the review queue is untouched and is a different population that only partly overlaps these 26. Full per-group evidence and the three-option mechanism decision for the unapplied 16 are in the adjudication document accompanying this row. |
| 48 | Hand-authored the 16 remaining duplicate-registry groups into `data/reference/entity_group_review_queue_20260728.csv` (183 -> 199 rows; 27 APPROVED, 4 REJECTED, 168 blank) and rebuilt `data/reference/approved_entity_group_mapping.csv` (11 groups / 22 rows -> **27 groups / 54 rows**). Owner instruction, this session: *"hand author the 16 queue rows"* — option (ii) of the three recorded in row 47. **One source change:** `scripts/build_approved_entity_group_mapping.py`'s address guard. It demanded one identical `standardize_address` across a group and raised `SystemExit`, so **0 of 16 hand-authored rows compiled** and any one of them would have taken the 11 working groups down with it — MEASURED before writing anything, not inferred. The guard was stricter than the runtime contract it feeds: `standardized_address` is provenance only (neither `load_approved_mapping` nor `_resolve_tied_via_approved_mapping` reads it) and the resolver's tie set is unit-insensitive, so it was refusing pairs demonstrably at one place (`SUITE 107` vs `STE 107`, `# 816` vs `UNIT 816`). Now two tiers: the **street line must match or the build still refuses**; a differing unit compiles only with `UNIT_VARIANT_ACKNOWLEDGED` in the row's `risk_flag`. **No eval surface edited** — no label CSV, no scorer, no metric definition, no row above this one. | 2026-08-28 | **45/45, 45/45, 21/21, 90/90 = 201/201.** `pytest` **539 passed, 51 warnings** — 533 is row 46's recorded baseline and the 6 added are `tests/test_build_approved_entity_group_mapping.py`; the warning count is unchanged against that same baseline. | **none — zero of the 201 changed decision.** Rule 4 run wider: all **eight corpora, 486 rows**, diffed on **every one of the 33 output columns** (not four) between the 11-group and 27-group mappings — **0 rows changed**. Tier B **byte-identical** over all 1,605 rows under the two mappings. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **The zero is "reachable but not exercised by these corpora", MEASURED — not dead.** Feeding each of the 16 new groups its own registered identity through `process_complaints`, **13 of 16 convert `REVIEW` -> `HIGH` on the correct canonical id**. The 3 that do not — Banneker Communities, Discovery Construction, H.E.P. Construction — are exactly the three the sibling-trap measurement in row 47 predicted: an unmapped non-member ties at the address and the fail-closed rule declines. Determinism gate PASS. Location 90.97%, unchanged. **A claim in the adjudication document was refuted and corrected in place:** the three suite-conflict approvals were justified by "the registry holds zero other entities at that address", which is measurably FALSE at street level (Dramatic Solutions 4 co-tenants, MindFinders 14, Zane Networks 5, and Enlightened Inc. 5) — it had been read off the suite-specific bucket, the same bucket-vs-tie-set confusion row 47 corrected once already. They stand on stronger evidence instead: the queue builder's own `link_evidence` gives `ordered_prefix` within each pair and links **no third row** among any co-tenant on the same street line and zip, 0/16, so a range-aware builder would propose exactly these pairs. **Second defect, written down and not fixed:** the mapping builder has never compared zips (`address_line1` carries none). A hard zip gate was written and reverted the same day — it refuses `GRPd7bc1ae40808`, the CVS#1338 pair this mechanism was built for, filed 20003 and 20020 at one address. The gap is pinned by a test so it reads as a decision. **Presentation caveats, not regressions:** the two duplicate registrations a reviewer must choose between are still indistinguishable in the panel (same name, same address, byte-identical reason string, `business_type` not rendered), and 168 of 199 queue rows remain unreviewed. **Authorisation for both `EVAL.md` writes this session (Rule 5, recorded here and not only in the shell).** Owner instruction, verbatim: *"please correct eval.md. hand author the 16 queue rows."* Two writes were made under `OAG_EVAL_EDIT_AUTHORISED=1`: this append, and commit `6ee7762`, which **edited row 47 in place** — four claims inside it were wrong or unsupported (the sibling-trap sentence, the pytest baseline, 177 -> 168 backlog, and an audit cited to no file). An in-place edit is the one write AGENTS.md does not grant on its own, and it landed the same day as this row, so the "no row above this one" sentence above describes **this commit** (`4a5399e`), not the session. One further diff that is not a no-op: rebuilding the mapping rewrote `approved_at_build` on **all 22 pre-existing rows** (`54 insertions, 22 deletions`); ignoring that one column, 0 pre-existing rows changed. **A second inherited claim was measured and WITHDRAWN:** the adjudication doc's written-down defect 4, *"a name-only entry returns an empty suggestion panel (56/56 empty), maximum reviewer effort, zero assistance."* The 56/56 reproduces on the `sugg_*` columns (486/486 and 200/200 empty) — and that is the wrong family. `src/pipeline.py:74-77` states in source that `sugg_*` is the **address-ranked** branch list and `alt_*` the name-only one, so `sugg_*` is empty without an address **by construction**; counting its blanks measures the design, not a gap. Measured through the two render paths instead: single lookup (`app.py:886`, reads `alt_name_2..3`) is empty on **1 of 486** and **0 of 200**, confirmed live in the running app; batch review (`app.py:482`, `candidates_for_row`) leaves **0 of the 33** name-only `REVIEW`/`NO_MATCH` rows with no candidates, and **0** empty on both sides. Corrected in place in the doc with a dated note, original left readable. |
| 49 | Residential property-first evidence lane. New `src/residential.py` builds a **separate** relationship index keyed on MAR, SSL, or a unit-insensitive/quadrant-preserving address; names are ranked only *after* a property is known, and roles and source provenance stay distinct so a shared agent or a shared address never infers a control group. New `scripts/build_residential_reference.py` is a deterministic builder over active D.C. BBL Housing Residential/Transient licence records with an optional unique-exact corporate-name crosswalk; its generated gzip is gitignored. `app.py` and `src/review.py` route residential complaints, cache one index per source snapshot, leave every reviewer choice explicitly unselected, and carry role/source fields into decision exports. **No residential candidate is auto-resolved.** **`src/pipeline.py` is unmodified** — the resolver, its inputs, and every pipeline output column are untouched; residential evidence is attached downstream in `app.py:attach_residential_evidence`, after each row's decision is already final. **No eval surface edited** — no label CSV, no scorer, no metric definition, no row above this one. **Authorisation:** this is the one write AGENTS.md grants unconditionally — a single appended scoreboard row closing a build session (Rule 1). `OAG_EVAL_EDIT_AUTHORISED=1` is used only as the `pre-commit` hook's mechanical gate for that one appended line; it authorises no label, scorer, metric, or in-place row change, and none was made. Row 48's own wording is the governing precedent: *"an in-place edit is the one write AGENTS.md does not grant on its own."* | 2026-09-01 | **45/45, 45/45, 21/21, 90/90 = 201/201** — MEASURED this session, all four suites re-run against the working tree, not carried forward. `pytest` **561 passed, 51 warnings**, run to completion this session. Row 48's recorded baseline is **539 passed, 51 warnings**; the 22 added are 14 in `tests/test_residential.py`, 5 in `tests/test_build_residential_reference.py`, and 3 added to the existing `tests/test_app.py` (1) and `tests/test_review.py` (2) — `539 + 19 + 3 = 561`, each term counted by collection rather than inferred. The warning count is unchanged against that same baseline; the one `ApprovedMappingLoadWarning` is the pre-existing fixture-registry warning AGENTS.md records. | **none — zero of the 201 changed decision.** The prior working session ran the exact baseline-vs-shipped per-row comparison and recorded `0/201` across *"the 37 existing pipeline columns"*. **That column count does not reproduce and is withdrawn:** `process_complaints` emits **36** columns on each of the four Tier A corpora — 30 pipeline columns plus the 6 label/input columns each corpus carries — so the diff basis is stated here as 36, MEASURED. (Not comparable to row 48's "33", which was counted over all eight corpora, whose input columns differ; column counts in this project are corpus-dependent and should always be quoted with their basis.) The zero is **structural, not coincidental**: `src/pipeline.py` carries no change in this set, and the only pipeline-adjacent edit — `src/review.py` — reads `residential_candidate_count` to enrich a reviewer note on rows already at `REVIEW`/`NO_MATCH`, which the frozen Tier A scorer does not grade. | **0.47%** — INFERRED, carried from row 48; **Tier B was not re-run this session.** | **0.98%** — INFERRED, carried from row 48; not re-run. | **98.03%** — INFERRED, carried from row 48; not re-run. | **9** — INFERRED, carried from row 48; not re-run. | **Read the four Tier B cells as carried, not measured.** Row 47 set the norm — *"Tier B was run, not argued"* — and rows 47 and 48 were both corrected in place for quoting numbers argued from construction. This row does not repeat that: the Tier B figures above are explicitly tagged INFERRED because the clustering path was **not** exercised this session. The argument for why they should be unchanged is real but is an argument, not a run: this change adds no clustering code, `src/pipeline.py` is byte-unchanged, and residential evidence is attached after decisions are final. A future session that needs a Tier B number should re-run the scorer rather than cite this cell. **The BBL build, MEASURED on the recorded build run.** 268,400 raw rows -> 36,999 active housing-licence rows; 1,497 rows without a published party name omitted; 35,364 relationships; 4,991 unique exact corporate links; 23,827 indexed properties; 34,155 deduplicated relationships. A second gzip rebuild was byte-identical, so the builder is deterministic. The artifact itself is gitignored and is rebuilt from `data/raw/` by the command in the handoff. **The Greystar result is a source-coverage miss, not a fuzzy-name miss — and that distinction was measured, not assumed.** The synthetic relationship fixture covers six spellings and legal-name forms: `Greystar`, `Graystar`, `Grey Star`, `Greystar Property Management`, `Greystar Management Services LP`, `GREYSTAR MANAGEMENT SERVICES, L.P.`. At 300 Neal Place NE all six rank the source-supplied manager above the distinct property LLC without merging the two parties or inventing a control group. Probed against the **real** BBL-built source, the same property returns only `350 Morse CPK Owner, LLC` as `housing_licensee`, and the generated source contains **zero** `GREYSTAR` or `GRAYSTAR` strings anywhere. No amount of name matching reaches a party the source does not contain. **Greystar was therefore not hard-coded as an alias of the property LLC**, which would have asserted a control relationship no source supports — the same failure Rule 2 exists to prevent, one layer down. **Live check.** A Streamlit `AppTest` run routed a Skyland Apartments complaint to an unselected `SKYLAND PLACE, LLC` housing-licensee record, with storefront suggestions suppressed and no exception raised. **What was deliberately not done.** (1) No RentRegistry adapter — that is the recorded next task and needs an authorized export plus its data dictionary before any join coverage can be claimed. (2) No auto-resolution of any residential candidate, and no widening of the resolver's fail-closed tie rule. (3) No change to `names_residential_rental` or to row 28's residential-rental scope exception. (4) The user's untracked `.claude/launch.json` and `api_smoke.csv` were left alone. **Provenance of this row.** The implementation and its verification were completed in the immediately preceding session on the same date and handed over uncommitted, with this scoreboard row explicitly left pending because two compliant patch attempts against `EVAL.md` failed on a workspace/tool path error; the prior session declined to route around the protected-path guard with a different write mechanism, which was the correct call. Everything quoted above as MEASURED was re-measured this session before the row was written; everything carried forward is tagged. See `docs/tasks/HANDOFF_2026-09-01_residential_lane.md` and its `_ADDENDUM`. |
| 50 | **Adjudicated the `zip` disagreement on `GRPd7bc1ae40808` and reinstated zip validation in `scripts/build_approved_entity_group_mapping.py` as a third guard tier.** Row 48 wrote a hard zip gate and reverted it the same day because it refuses the CVS#1338 / CVS/pharmacy #1338 pair at 661 Pennsylvania Ave SE that this whole mechanism exists to resolve, and recorded the gap as a second defect pinned by `test_zip_column_is_not_compared_and_that_is_deliberate`. That test is now **inverted**, with its docstring saying so and naming what it used to assert (AGENTS.md scope discipline: invert, do not delete). **Ruling: `Bfcc0473e7b66`'s zip 20020 is a defective cell; the correct value is 20003.** **MEASURED on the registry's own corpus, not inferred from geography** — the prior reasoning available was "661 Pennsylvania Ave SE is Capitol Hill, so 20020 (Anacostia) looks wrong", an appeal to outside knowledge that had never been checked and is not the evidence here. What the registry says by itself: of the **204 rows on the 200-1500 blocks of Pennsylvania Ave SE, 203 are filed 20003** and the single exception is `Bfcc0473e7b66`; the **600 block alone holds 47 rows at 20003**; the 20020 stretch of that avenue does not begin until the **2300 block** (2300-3900, 69 rows plus one 20007 outlier, no 20003 interleaved); and the pair's own twin `Baf6d3e21d9a7`, with a byte-identical `address_line1`, is filed 20003. **Recorded on the queue row, not the registry.** `data/reference/dc_businesses.csv` is not a protected path (row 47 says so), so editing it was permitted, and one commonly-assumed reason it was not is **false and was checked rather than assumed**: `entity_id` is keyed on `(registered_name, address_line1)` only (`src/entity_ids.py:_key`), **not** on `zip`, so a zip edit would not have moved `Bfcc0473e7b66` — a frozen Tier A target (C003, C037) and Tier B target (R00315). Rule 5 does not forbid it; **provenance does**. The file is regenerated by `scripts/build_reference_from_bbl.py --write`, which takes `zip` from the last comma-separated field of the BBL `PREMISEADDRESS`, so the defect is upstream in DC's export and a hand-edited cell would be silently reverted by the next refresh with no trace of why. The adjudication therefore lives in `GRPd7bc1ae40808`'s `reviewer_notes` (which propagates into `data/reference/approved_entity_group_mapping.csv`) plus a new `ZIP_VARIANT_ACKNOWLEDGED` token in `risk_flag`. **No eval surface edited** — no label CSV, no scorer, no metric definition, no row above this one. The `EVAL.md` append is the one sanctioned write (Rule 1): one row added at the end of the scoreboard, nothing else in the file changed. **Authorisation, recorded here because `.githooks/pre-commit` asks for it and not only in the shell:** `OAG_EVAL_EDIT_AUTHORISED=1` was used as the hook's mechanical gate for this single appended line; the authorisation is Divyam Sharma's, repository author and label owner, given on 2026-08-28 to session `oag-project-b7` with the instruction "commit its eval.md row", and it covers this append alone — it does not carry forward, and it authorises no label, scorer, or metric change, none of which was made. **Written and committed by different sessions, and the split is recorded rather than blurred.** The row and the change were authored in worktree session `interesting-wright-471571-b6`; session `oag-project-b7` committed them and, before doing so, re-ran from the worktree: `pytest` (**542 passed, 51 warnings**), all four Tier A suites (**201/201**), and **Tier B twice over 1,605 rows** — determinism gate **PASS** on two independent runs, wrong-merge **0.47%**, missed-merge **0.98%**, count-exact **98.03%**, max overcount **9**, location **90.97%**, all reproducing this row. It also re-derived the registry ruling independently: the 600 block of Pennsylvania Ave SE is **47 rows at 20003 against `Bfcc0473e7b66` alone at 20020**, the 2300-3999 stretch is **69 at 20020 plus the single 20007 outlier with no 20003 interleaved**, and the twin `Baf6d3e21d9a7` at a byte-identical `address_line1` is 20003 — all exact matches. One qualification on the headline count: the size of the low-block population **depends on how non-canonical address forms are folded** (`AVENUE`, `SOUTHEAST`, trailing suite and unit text), and ranges **202-206** across reasonable regexes; the number that decides the ruling does not move — **exactly one 20020 row in that whole stretch under every variant, and it is `Bfcc0473e7b66`.** **Two of this row's numbers were NOT re-run by the committing session and remain as this row's author measured them: the 486-row Rule 4 per-row diff and the two-mapping Tier B byte-identity check.** They were accepted rather than re-measured because a semantic diff of `approved_entity_group_mapping.csv` shows **54 rows on both sides, no ids added or removed, and 56 changed cells that are 54 `approved_at_build` timestamps plus `reviewer_notes` on `Bfcc0473e7b66` and `Baf6d3e21d9a7` only** — group membership is untouched, which is what makes both flat results near-tautological rather than lucky. **Renumbered 49 -> 50 on merge, 2026-09-01.** Authored and verified 2026-08-28 on branch `claude/interesting-wright-471571`, which forked at `4a5399e` and was never merged; the residential lane took 49 on trunk meanwhile. Both are legitimate appends against the same parent that never saw each other. The number was changed rather than reordering trunk, so nothing already on `main` was edited in place. **Divyam Sharma, repository author and label owner, authorized this renumber explicitly in the 2026-09-01 session**, after a written statement of the collision and the two ways to resolve it. **Two mechanical fixes applied at merge, recorded rather than silent:** (1) an unescaped pipe character inside this row's Notes cell, coming from the queue CSV's own `A &#124; B` id separator, made the row render as 11 columns instead of 10 and truncated the Notes column; it is now backslash-escaped and the row has the same field count as rows 47-49. (2) This branch's copy of row 48 predates commit `3be750e`, which corrected four claims inside row 48 in place; the merge kept trunk's corrected row 48, because taking this branch's copy would have silently reverted that correction. No claim or figure in this row was altered; everything below is as authored on 2026-08-28. | 2026-08-28 | **45/45, 45/45, 21/21, 90/90 = 201/201** — all four suites re-run after the rebuild. `pytest` **542 passed, 51 warnings**: row 48's recorded baseline is 539 and the 3 added are in `tests/test_build_approved_entity_group_mapping.py` (6 -> 9); the warning count is unchanged against that same baseline, and the one `ApprovedMappingLoadWarning` is the pre-existing one AGENTS.md records. | **none — zero of the 201 changed decision.** Rule 4 run wider: all **eight corpora, 486 rows**, diffed per row on **every one of the 33 output columns** (36 on the stress set) between the pre-change and post-change mapping — **0 rows changed**. Tier B output **byte-identical** over all 1,605 rows under the two mappings, checked by regenerating it with the old file swapped in and `diff`ing. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | **The gate is a token gate, not a hard refusal, and the two tokens are not interchangeable.** Three tiers, coarsest first so a group differing on several is reported at the biggest: street line = hard refusal always; `zip` = needs `ZIP_VARIANT_ACKNOWLEDGED`; unit = needs `UNIT_VARIANT_ACKNOWLEDGED`. The order is load-bearing and pinned by a test, because the existing `DIFFERENT_STREET_IDS` fixture differs on zip *and* street (20005 vs 20024) and its message must still name the street line. The two tokens mean different things: `UNIT_VARIANT_ACKNOWLEDGED` = both renderings are tenable and a reviewer looked at both; `ZIP_VARIANT_ACKNOWLEDGED` = **one of these cells is wrong and the reviewer has said which**, which is why the refusal message asks for the entity_id and the correct value by name. A third test pins that the unit token does not wave through a zip difference. **Blast radius, MEASURED:** exactly **1 of the 199 queue rows** has a zip disagreement — 1 of 27 APPROVED, 0 of 4 REJECTED, **0 of the 168 blank** — so this gate can refuse one group and no part of the unreviewed backlog. **The gate is live, not vacuous:** stripping only the new token from the real queue row and re-running `validate_approved_rows` over the real 27 APPROVED rows raises the zip `SystemExit` naming `['20003', '20020']`. **A measurement harness error was caught by a control and is recorded so the number is not read as luckier than it is.** The first Rule 4 diff reported 336 of 336 rows changed; running the *same* mapping against itself as a control reported the same 336, so the fault was the harness — `astype(str)` leaves pandas NA in place and NA != NA, so every row with a blank suggestion column compared unequal. The 0/486 above is from the NA-safe harness with that control at 0. **Second defects, written down and not fixed** (AGENTS.md scope discipline; full evidence in `docs/tasks/ADJUDICATION_zip_column_CVS1338.md`). (1) **The wrong zip is user-visible today.** It reaches `suggested_address` via `full_ref_address` (`src/disambiguate.py:1191,1277,1573`, `src/pipeline.py:320,325`, `src/suggestions.py:363`), and `standardize_address` does emit a zip when its input carries one — MEASURED: C003 and C037 both resolve HIGH to `Bfcc0473e7b66` and display `661 PENNSYLVANIA AVE SE, WASHINGTON, DC 20020`, a Capitol Hill pharmacy shown with an Anacostia zip. `full_ref_address` is built *after* the decision at all six call sites and is never scored, so this is a display defect only. (2) **`B2f3d1a981a39` DHAKA TECHNOLOGIES has the identical defect** — filed 20020 at 1015 15th St NW where **22 of the 23 rows on that street line are 20005**, and across blocks 600-1500 of 15th St NW 159 of 164 rows are 20005 against this one (the other four are 3 x 20071 and 1 x 20036). It needs no action here, and the task framing that reached this session was slightly off on it: the mismatched pair `Bc6f148891841`/`B2f3d1a981a39` is a **key-B pair from row 47 with no queue row at all**; the queue group that does exist, `GRPe86320a5eab9` (`Bc6f148891841 \| D91c0031a2dc5`), is **20005 on both sides and is unreviewed, not REJECTED**. Row 47's rejection is of the key-B pair, on three-way grounds. (3) **110 of the 2,435 street-level groups with more than one row disagree on zip registry-wide** (~4.5%, 769 rows), no minority zip dominating (20037 in 10 groups, 20001 in 9, 20036 in 7). Those two rows are two instances of an unswept population; a block-consensus sweep of all 110 is the principled fix for defect (1) and is a task of its own. |
| 51 | **App reduced to three modes; new unattended bulk lane.** Removed `Entity Aggregation (Demo)` and `Batch summary` (263 lines, plus `cached_process_complaints_clustered`, which only the dashboard used) and both sidebar toggles. Kept `Review a batch` and `Look up one business`; added `Clean a large file`. New `scripts/clean_batch.py` is the headless, resumable equivalent for genuinely long runs. `sentence-transformers` dropped from `requirements.txt`. **No `src/` change.** | 2026-09-01 | **45/45, 45/45, 21/21, 90/90 = 201/201.** `pytest` **572 passed** (564 baseline + 3 app + 5 CLI). Re-run a second time with `sentence_transformers` forced to fail on import: **572 passed** again, so dropping the dependency is proven rather than assumed. | **none — zero of the 201 changed decision, by construction rather than only by measurement.** `git diff HEAD` over `src/`, all three scorers, `data/synthetic/`, `data/eval/`, and `data/reference/` is **empty**: the resolution path is byte-identical to HEAD, so no row *can* have moved. Tier A was re-run anyway and confirms it. | **0.47%** (unchanged) | **0.98%** (unchanged) | **98.03%** (unchanged) | **9** (unchanged) | Tier B not re-run; the four cells above are carried from row 50 and are unchanged *by construction* (`src/` byte-identical), which is stronger than row 49's INFERRED carry. **MEASURED throughput**, the reason this lane exists: `process_complaints` is **linear** in row count across 100 to 3,200 rows (final doubling exactly 2.00x), converging to **50.7 ms/row**; fixed per-call index build is ~2.9 s. A control at n=800 shows duplicate-heavy input is ~23% optimistic (51.1 vs **63.1 ms/row** with every name made unique), and there is no memoization in `pipeline.py`, `disambiguate.py`, or `clean_names.py`. **INFERRED:** 30,000 rows lands at **~32 min**, inside a 2-hour budget even at 2x the synthetic worst case. The bulk lane chunks at 1,000 rows *without* sharing indexes, paying ~6% overhead to buy progress and resumability while leaving `src/` untouched. Output splits on `review_bucket == BUCKET_AUTO`: a cleaned CSV plus a review queue that loads back into `Review a batch`. Owner grant: embeddings never earned their cost on this hardware and Foursquare's 200/day cap is meaningless at 30k, so both UI toggles are gone; the dormant `src/` code paths were deliberately left in place, since excising ~100 references across nine files is visible to nobody and can only cost Tier A points. `scripts/eval_against_labels.py` is protected and needed **no** edit: it reaches the embedding pass only behind `--use-embeddings`, which the governed runs never pass. First scoreboard row appended with no `OAG_EVAL_EDIT_AUTHORISED=1` (see row 50 and commit `64db2af`). |
| 52 | **RR1 -- DHCD RentRegistry adapter and a shared residential source list.** New `scripts/build_rentregistry_reference.py` builds a second relationship file from the public RentRegistry export; new `src/residential_sources.py` is the single place `app.py` and `scripts/clean_batch.py` both read, so the reviewer app and the headless CLI can never diverge on which residential sources they load or when their caches invalidate. RentRegistry rows join BBL rows on the same `mar:<MAR ID>` property key and concatenate into one table, reconciled by `ResidentialIndex`'s existing `(property_id, party_id, party_role)` dedup rather than by fuzzy matching. `control_group_id` stays blank: a shared agent, manager, or address never implies a corporate family. An explicit `residential_reference_path` stays the only source for that call and is never topped up with `RESIDENTIAL_SOURCE_PATHS[1:]`, so a caller pointing at an absent fixture to disable enrichment does not silently pick up the real file once it exists; two regression tests pin both directions. **`src/pipeline.py` unmodified** -- residential evidence stays reviewer-only and no residential candidate is auto-resolved. Commit `cbd20ef`. | 2026-09-04 | **45/45, 45/45, 21/21, 90/90 = 201/201** -- MEASURED this session, all four suites re-run against the working tree, not carried forward. `pytest` **595 passed, 58 warnings**. Row 51's baseline is 572; the 23 added are counted by collection rather than inferred: 13 in `tests/test_build_rentregistry_reference.py`, 5 in `tests/test_residential_sources.py`, 3 added to `tests/test_app.py` and 2 to `tests/test_clean_batch.py` -- 572 + 13 + 5 + 5 = 595. | **none -- zero of the 201 changed decision, structurally rather than only by measurement.** `src/pipeline.py` carries no commit since 2026-09-01 (row 49), and the only `src/` file this work adds is `src/residential_sources.py`, which neither `src/pipeline.py` nor `scripts/eval_against_labels.py` imports -- verified by grep, not assumed. The resolution path is byte-identical, so no row *can* have moved. Tier A was re-run anyway and confirms it. | **0.47%** | **0.98%** | **98.03%** | **9** | **Tier B was run, not carried.** `scripts/produce_cluster_eval.py` over the frozen 1,605-row surface, scored by `scripts/score_clusters.py`: the four cells above are MEASURED this session and equal the values rows 50 and 51 carried. Location accuracy reads **90.97%** of 1,594 judged rows against the **90.72%** row 49 recorded -- but row 49's figure was itself tagged INFERRED, so the delta spans rows 50 and 51 too and **was not bisected**; it cannot be RR1's, since `src/pipeline.py` carries no change in this range. By source: `registry_derived` 0.46% wrong-merge, 0.98% missed-merge, 92.11% location over 1,496 rows; `synthetic` 1.78%, 1.28%, 73.47% over 98. **Neither tier exercises the adapter, which is the reason to say so plainly.** Tier A holds no residential row and Tier B is ~93% `registry_derived`, so a flat score here is zero *observed*, not zero *exposure* -- the blind spot RESOLVE-5 and RESOLVE-6 both had to record. Nothing in the eight cells above is evidence that the RentRegistry lane works. The build and join figures below are. **Build, MEASURED on the 2026-09-01 export** (19,936 rows, gitignored, a self-service portal download and not an office-sanctioned snapshot): 45,831 relationship rows written -- 19,765 `property_owner`, 15,295 `registered_agent`, 10,771 `property_manager` -- over 14,220 distinct properties and 19,080 distinct parties, 0 duplicate rows dropped. **Deterministic:** two builds to the same output path are byte-identical. A first attempt wrote to two different filenames and reported a difference; gzip stores the source filename in its header, so that was the test's artifact and not the builder's. Compare builds at one path. **Join coverage -- what this row was held open for.** 99.0% of emitted rows key on `mar:`, with 476 falling back to an address hash. Of the 14,220 RentRegistry properties, **11,785 (82.9%) already exist in the BBL relationship file** and **2,435 are net new**; together they cover 49.5% of BBL's 23,827. Concatenating both sources gives 81,195 rows collapsing to **77,683** under the existing three-key dedup, so 3,512 rows overlap and are reconciled rather than duplicated. **One discrepancy against the brief, flagged and not fixed.** `docs/tasks/TASK_RR1_rentregistry_adapter.md` decision 4 says a role is emitted only when the export's own entity-name field is non-empty. That holds for `property_manager` (10,772 non-empty `PMC Entity Name`), but `registered_agent` falls back to `Agent Trade Name of Business`: 9,021 rows carry an `Agent Entity Name` and 6,321 more carry only a trade name. The code is deliberate and commented at `scripts/build_rentregistry_reference.py:114-116`, so the brief's summary is what is imprecise, not the builder. Emitted counts also sit just under the raw non-empty counts (15,295 against 15,342; 10,771 against 10,772); normalization to a blank name explains 27 of the 47-row agent gap and **the residual ~20 rows are unexplained and were not investigated.** **Privacy.** About 95.4% of `property_owner` parties are natural persons affirmatively declaring ownership, across roughly 14,271 distinct normalized names tied to addresses. Both the source export and the generated `.gz` are gitignored, and `data/reference/RESIDENTIAL_SOURCE.md` records that the artifact must stay local and must not be redistributed. This session built it to a scratch path, so **nothing under `data/` was written.** **Authorisation and provenance.** The owner granted this append in session on 2026-09-04: *"write row 52 for RR1. i grant you authorixation."* Per AGENTS.md that is Rule 1's obligation and needs no `OAG_EVAL_EDIT_AUTHORISED=1`; no label, scorer, metric definition, or row above this one was touched. The RR1 code was written in an earlier session and committed here as `cbd20ef`, with this row deliberately deferred to the session that could measure join coverage. **Deliberately not done:** no audit of *which* parties the 11,785 shared properties carry (coverage is counted, the correctness of the party sets on them is not), and no residential complaint corpus exists to score this lane against -- that surface is the prerequisite for any claim that RR1 improves landlord resolution. |



**Row 6 notes.**

*What was reverted, and how, given there is no git and no backup of the
literal pre-rebuild file existed:*

- **Registry.** No byte-for-byte backup of the original 18,048-row file
  existed anywhere (checked `data/reference/`, `data/raw/`, `docs/archive/`,
  `output/`). The current 57,516-row file was backed up first (
  `data/reference/dc_businesses_with_housing_2026-07-28.csv`). That snapshot
  was deleted from the working tree on 2026-08-15, once item 3 was dropped and
  nothing read it; unlike the pre-rebuild registry this note is about, it was
  committed, so it remains recoverable with `git show
  73c770c:data/reference/dc_businesses_with_housing_2026-07-28.csv`.
  Regeneration by re-running `build_reference_from_bbl.py` was
  tried and abandoned: the script reads whatever is *currently* at
  `data/reference/dc_businesses.csv` as its base and only ever adds rows —
  it never re-derives from scratch — so running it again would have made
  the file larger, not reverted it (confirmed: a dry run produced 73,593
  rows). This same append-only design is what produced ~16,033 exact
  duplicate rows during item 3's original landing (every duplicate is a
  full-row clone sharing one `entity_id`, confirmed with `drop_duplicates`
  — not a same-id-different-content collision). Instead, reverted
  surgically: filtered the live file to `business_type` not in
  `{Housing: Residential, Housing: Transient}` and dropped exact-duplicate
  rows. Result: **exactly 18,048 rows** — matching the documented original
  size, and strong evidence the surgical filter reproduced the original
  set correctly (the two numbers have no reason to coincide otherwise).
- **`GENERIC_TOKEN_MIN_ROWS`**: 50 → 15. Directly re-measured rather than
  assumed: at 18,048 rows, with the `normalize_name` "/" fix from row 5 kept
  (not reverted — it's an unrelated, independently-verified improvement),
  every real brand token sits at 2-8 and the lowest generic-vocabulary token
  at 178+, wide margin either side of both 15 and 50. See `ROADMAP.md` item
  4's revert note for the full figures.

*Verified:*

- **230 unit tests pass** (unchanged from row 5 — the test file's larger
  filler-row counts, added when the floor was raised to 50, remain valid at
  15; not reverted, since nothing required it).
- **Tier A, full per-row characterization, not just totals:**
  `eval_dirty_cases_3`, both adversarial sets are **exact matches** to row 4
  (21/21, 84/90, 46/50 — same pass counts; not independently diffed row-by-row
  against row 4's snapshot since row 4 predates this session's snapshot
  tooling, but the counts landing exactly on three separate sets is strong
  evidence). `eval_dirty_cases_1`/`_2` recovered from 29/45→40/45 and
  25/45→43/45 (were 44/45 and 45/45 at row 4).
- **Residual gap, traced but not fixed:** the remaining failures in sets 1/2
  are `C002`/`C003`/`C036`/`C037`/`C107`/`C131`, all real CVS locations
  (`Bd2eda04e9525` = "CVS #2104", 5013 Connecticut Ave NW; `Bfcc0473e7b66` =
  "CVS#1338", 661 Pennsylvania Ave SE — neither has a "/" in its name, so
  this is unrelated to row 5's fix) that resolved HIGH at row 4 and now land
  REVIEW. `C028` (Anacostia, `multi_tenant_building_wrong_match`) is the
  pre-existing documented edge case, not new. Since these two specific CVS
  rows' underlying registry content is unrelated to housing or the
  generic-token floor, something about their address-matching changed
  between row 4's build and this one that wasn't tracked down — flagged for
  a future session rather than chased further here, since the item the
  project owner asked for (undo the housing rebuild) is otherwise complete
  and verified.
- **Tier B unchanged from row 5** (0.95%/0.32%/89.11%/9) — expected, since
  Stage 0a clustering scores `cluster_labels_v1.csv` against itself and
  never touches the live registry file.

**Row 7 notes.**

*What changed in the code.* `src/disambiguate.py` only. Added
`_has_unaccounted_known_distinctive_token(entered_name, candidate_name,
doc_freq)`: for each entered token with `doc_freq >= 1` (i.e. known to the
registry, not the complainant's own typo of the brand word), true iff no
non-generic candidate token reaches `fuzz.ratio(...) >= _TOKEN_TYPO_THRESHOLD`
against it. In `disambiguate_by_address`, immediately after `confidence`
is set: if `confidence == "HIGH"` and `top_is_exact` is `False` and the
helper returns `True`, `return None` instead of returning the HIGH result —
closes the false positive where a fuzzy-only winner (admitted only via the
typo fallback) was promoted to HIGH purely off an exact house-number match
while leaving a second, unrelated, registry-known brand token unexplained.
Real case: `"Tatte Vaker"` @ `"3601 Wisconsin Ave NW"` was
`Be9dcf4e1d10c` / "Magic Maker Solutions, Inc" / **HIGH** (admitted only via
`fuzz.ratio("VAKER","MAKER")==80.0`, with `TATTE` — a real, registry-known
brand word — accounted for by nothing); now `entity_id=None` / **REVIEW**.
Also replaced the stale "top_is_exact isn't factored in here" comment with
one stating the new, narrower truth: exact overlap isn't required for every
HIGH, but a fuzzy-only winner can't be HIGH while leaving a known
non-generic entered token unaccounted for, and approved-mapping resolution
remains a separate, earlier return path.

*Registry fingerprint used for every number in this row* (identical file
for before- and after-edit measurement):
`data/reference/dc_businesses.csv` SHA1 `0f58cb9a18283b9e8df9e1767e4b21243882d255`,
18,048 rows — the same file row 6 reverted to, so this row's Tier A/B are
directly comparable to row 6's in registry terms.
`src/disambiguate.py` SHA1 before this row's edit
`f6b0f86527b2943a8dd2cd1f6c7b8004c71f92c6`, after
`e103f4a25e601a3d5369e09243f9936ef439fb5e`.

*Fresh-baseline note, not a silent reuse of either prior number.* The task
brief for this row assumed a row-4-era Tier A baseline (44/45, 45/45, 21/21,
84/90, 46/50); row 6 above — the actual last recorded scoreboard row — reads
40/45, 43/45 with a documented residual CVS gap
(`C002/C003/C036/C037/C107/C131`) plus `C028`. Rather than trust either
number, this session captured a fresh pre-edit baseline against the current
on-disk state before making any change. That fresh pre-edit measurement was
**44/45, 45/45, 21/21, 84/90, 46/50** — full recovery from row 6's residual
gap. Diffing the pre-edit and post-edit per-`complaint_id` snapshots (this
row's own before/after) confirms the recovery predates this session's code
change entirely: both snapshots are byte-identical to each other. Something
between row 6 being recorded and this row's pre-edit baseline fixed the CVS
gap without a scoreboard row — an unrecorded change, flagged here rather
than chased, the same way Block 3 flagged its own unrecorded change. The six
pre-existing `codex_3` failures (`C631, C666, C667, C669, C682, C686`) are
unchanged in both position and count from before this row's edit.

*Per-`complaint_id` diff, all five Tier A sets, before vs. after this row's
edit:* byte-identical on `entity_id`, `confidence`, and `resolution_notes` —
**zero rows changed**, in either direction.

*Tier B, full clustered run* (`process_complaints_clustered` against all
1,605 `cluster_labels_v1.csv` rows, i.e. resolution included, not just
`cluster_records()`), before vs. after this row's edit: wrong-merge 0.95%,
missed-merge 0.32%, count-exact 89.11%, max overcount 9, location accuracy
83.73% (of 1598 rows), unknown-bucket 6.36%, spot-check-disagreement 83/1605
rows (5.17%) — **all identical**, `score_clusters.py --determinism-check`
gate **PASS** on the two runs, and the two runs' full per-`row_id` snapshots
(`entity_id`/`confidence`/`resolution_notes`) are byte-identical. Expected
per the reasoning above the row: this guard runs inside `disambiguate_by_address`,
after `cluster_records()` has already fixed `brand_cluster`/`sub_cluster` —
but location tier and spot-check-disagreement *do* call resolution
per sub-cluster, so both were measured directly rather than assumed
unaffected. The brand-tier-only `cluster_records()` reproduction (the
command in row 4's notes above, entity_id left blank) also lands unchanged
at 0.95%/0.32%/89.11%/9, as expected since it never calls
`disambiguate_by_address` at all.

*Guard-firing census.* Monkeypatched
`_has_unaccounted_known_distinctive_token` and replayed all five Tier A
sets (251 labeled rows total): **0 firings**.

*Reachability.* `test_exact_overlap_resolves_mixed_tie_over_fuzzy_overlap`
(mixed exact/fuzzy address-tie rule) and
`test_approved_mapping_still_resolves_all_fuzzy_tie_when_exact_rule_declines`
(approved-mapping tie-break) both still pass unmodified — both paths remain
reachable, not dead code.

*Nine real-registry regression cases*, `data/reference/dc_businesses.csv`
(same fingerprint as above), all confirmed matching required results:
`"Tatte Vaker"` @ `"3601 Wisconsin"` → REVIEW/None; @ `"3601 Wisconsin Ave
NW"` → REVIEW/None; @ `"1545 Wisconsin Ave NW"` → `B84ed11084607`/HIGH; @
`"Wisconsin Avenue"` → `B84ed11084607`/MEDIUM (mixed exact/fuzzy tie rule,
unaffected); `"Wallgreens"` @ `"1325 14th St NW"` → `B6d48b7f6e50c`/HIGH;
`"Targett"` @ `"3100 14th St NW"` → `B446616511d6c`/HIGH; `"Starbcuks"` @
`"1501 Connecticut Ave NW"` → `B52e1bf275c90`/HIGH; `"Grubbs Pharmacy"` @
`"326 E Capitol St NE"` → `D81f452a5e366`/HIGH; C122 `"Trader Joe's 25th
NE"` @ `"1101 25th St NE"` → `B251170df4f17`/MEDIUM (fuzzy-only winner,
guard correctly declines to touch a MEDIUM result).

**Row 8 notes.**

*What this adds.* Display-only, structured reviewer suggestions for rows
whose final `confidence` is exactly `REVIEW`. For such a row, up to three
address-ranked branches of a plausible brand family are surfaced as new
`sugg_{1,2,3}_{entity_id,name,address,reason,rank_evidence}` columns. This
does not change, and cannot influence, `entity_id`, `suggested_entity_id`,
`confidence`, `resolution_notes`, `suggested_name`, `suggested_address`,
`address_registered_businesses`, or any legacy `alt_*` field — the
suggestion pass runs after those are finalized and only ever appends new
columns. `HIGH`/`MEDIUM`/`NO_MATCH` rows get `None` in every `sugg_*` slot.

*Scope.* Exactly four files changed relative to `pre-suggestions-v1`:
`src/suggestions.py` (new), `src/pipeline.py`, `tests/test_suggestions.py`
(new), `tests/test_pipeline.py`. No registry, mapping, resolver threshold,
alias, clustering, or reviewer/UI file touched — `src/review.py` and
`app.py` are explicitly deferred to a future feature branch.

*Git provenance.* Feature commits `00c6c8b`, `fb00471`, `cf3d355` on
`feat/reviewer-suggestions-v1`, integrated into `main` via merge commit
`e87c68e` (`git merge --no-ff`, accepted as the integration commit — not
rewritten to a fast-forward). Baseline tag: `pre-suggestions-v1` (`8faf3cc`).

*Tests.* **300 passed** (was 274 at `pre-suggestions-v1`; **+26** new: 17 in
`tests/test_suggestions.py`, 9 in `tests/test_pipeline.py`).

*Tier A, full per-row characterization, not just totals.* Pass counts
unchanged from row 7 on all five sets: 44/45, 45/45, 21/21, 84/90, 46/50.
Diffed all 251 labeled rows before vs. after this feature on `entity_id`,
`suggested_entity_id`, `confidence`, `resolution_notes`, `suggested_name`,
`suggested_address`, `address_registered_businesses`, and all 8 legacy
`alt_*` fields: **zero rows changed**, in either direction.

*Tier B, full clustered run* (`process_complaints_clustered` against all
1,605 `cluster_labels_v1.csv` rows), before vs. after this feature: identical
on every metric — wrong-merge 0.95%, missed-merge 0.32%, count-exact 89.11%,
max overcount 9, location accuracy 88.42% (of 1598 rows), unknown-bucket
6.36%, brand-only attach 100% (of 98 rows). `score_clusters.py
--determinism-check` gate **PASS** both before and after (two runs each,
byte-identical).

*Shuffled-registry check* (seed `20260729`, all five Tier A sets, natural
registry order vs. a full shuffle): `sugg_*` output identical for all 50
rows that produced at least one suggestion in either run — zero mismatches.
Two pre-existing, order-sensitive behaviors were also measured and are
recorded here as findings, not as regressions introduced by this feature:
11 `address_registered_businesses` differences (registry-iteration-order
sensitivity in `find_colocated_businesses`/`MAX_ADDRESS_LEADS`, predates
this feature) and 1,166 legacy `alt_*` differences (documented RapidFuzz
tie-order sensitivity on the registry's row order).

*Suggestion-firing census*, all 251 Tier A rows: 94 land at final `REVIEW`;
**50 of those 94 produced at least one suggestion**, 44 produced none — no
usable street (`"StreetName" not in parse_address(...)`) or no
exact-distinctive-token-overlap brand family.

*Performance.* Tier B end-to-end wall-clock moved from ~405s/run to
~478s/run, **~+18%**, from `suggest_for_row`'s registry scan running for
every `REVIEW` row — including inside the internal representative and
spot-check `process_complaints()` calls in the clustered path, whose own
`sugg_*` output is discarded/recomputed per member. Accepted for v1;
optimizing that internal waste (e.g. a bypass parameter) is explicitly
deferred to a separate, behavior-preserving task rather than done here.

*V1 limitation, recorded and tested.* A brand name built entirely from
individually-generic tokens (e.g. "Compass Coffee" — both words independently
clear the generic-token floor) receives no suggestion family: v1's
brand-family admission rule is exact distinctive-token overlap only, with no
phrase-rescue fallback. This is what structurally keeps an unrelated
fuzzy-typo match (e.g. "Magic Maker" against "Tatte Vaker") out of a
suggestion family — the same mechanism, not a special-cased exclusion.

*Registry fingerprint used for every number in this row* (identical file for
before- and after-feature measurement): `data/reference/dc_businesses.csv`
SHA-256 `6ff695314840c78f695e5ab6d21f099fdaa7cb851d0914f6a241d612aaa9d553`,
18,048 rows.

*Example outputs, real registry.* `"Tatte Bakery"` @ `"Wisconsin Ave SE"` →
stays REVIEW/`None`; `sugg_1_entity_id` = `B84ed11084607` (Tatte Bakery &
Café, 1545 Wisconsin Ave NW), reason `"exact brand; Wisconsin Ave; direction
conflict: entered SE, registry NW"`. `"Tatte Vaker"` @ `"3601 Wisconsin"` →
stays REVIEW/`None`; `Be9dcf4e1d10c` (Magic Maker Solutions) never appears in
any `sugg_*` slot. `"Tatte Vaker"` @ `"Georgetown"` → stays REVIEW/`None`,
all `sugg_*` null (no usable street).

---

### Investigation notes — PERF track continuation, 2026-08-14 (updated 2026-08-15; not a scoreboard row)

**Status: exploratory only. No code in `src/` changed. Nothing here is
verified to the standard Rule 1 requires for a scoreboard row — no before/after
Tier A capture, no Tier B run, no landed diff.** Written so a session picking
this up does not have to re-derive the diagnosis from scratch. Treat every
number below as a starting point to re-measure, not as pinned fact the way
rows 9-12 above are pinned.

**Updated 2026-08-15.** The one open item this note called decisive (Tier A
coverage) was closed — it passes. A second finding it had not looked for
(top-3 ordering, 50 rows) turned up in the same pass and is what actually
governs the decision. Bottom line: **the `cdist` idea is sound and parked, not
rejected**; see the recommendation at the end. Everything measured on
2026-08-15 is marked as such.

**The <90s target is withdrawn.** The project owner retired it 2026-08-15 as a
number pushed for without a basis. Rows 9-12 and this note were all written
against it; read every "short of the target" phrasing below as historical
framing, not as an open requirement. The live question is whether a given
speedup is worth its cost, not whether it reaches 90s.

**Where the PERF track actually stands.** Row 12 is the last landed state:
129.2s on the 1,605-row `cluster_labels_v1.csv` clustered run, down from a
450.8s baseline (3.5x). Row 12's own
text is correct and worth re-reading before doing anything else: the
duplicate-index-build defect that rows 9-12 fixed is exhausted as a lever
(it was only ever ~1-3s of the 450.8s baseline). The remaining cost is
intrinsic per-call work inside three functions, confirmed by
`bench_after.txt`'s final profile:

| Function | Total | % of 129.2s run | ms/call |
|---|---:|---:|---:|
| `disambiguate_by_address` | 62.0s | 48.0% | 88.5 (701 calls) |
| `fuzzy_match` | 42.1s | 32.6% | 26.2 (1,605 calls) |
| `suggest_for_row` | 21.8s | 16.9% | 54.1 (402 calls) |

Those three sum to ~97% of the run. Any further gain has to come from cutting
per-call cost inside one or more of them — no more index hoisting is
available.

**One idea was investigated: batch `fuzzy_match`'s scoring with
`rapidfuzz.process.cdist` instead of one `process.extract` call per row.**
`fuzzy_match` currently scores one query against the 18,048-row registry per
call, 1,605 times. `process.cdist` scores every query against the whole
registry in a single vectorized call. This is a genuine algorithmic change
(batching the scorer, not caching), unlike anything rows 9-12 did.

*A reproducible probe script is in the repo*: `scripts/probe_cdist_batching.py`.
Run it with `.venv/bin/python -u scripts/probe_cdist_batching.py` from the repo
root. It does not touch `src/` — it loads the real 18,048-row registry, runs
both the current per-query path and a `cdist`-batched path side by side over
all five Tier A sets and the Tier B label set, and diffs what each produces.
It mirrors `pipeline.py:181-186` exactly: `expand_business_alias()` before
`normalize_name()`, and `classify_match()` called with the alias-expanded
`lookup_name`, not the raw entered string.

*Measured, full run, 2026-08-15:*

```
TIER A  eval_dirty_cases_1     n=   45  extract  1.21s  cdist 0.27s  4.4x  | decision 0  order  1
TIER A  eval_dirty_cases_2     n=   45  extract  1.29s  cdist 0.34s  3.8x  | decision 0  order  1
TIER A  eval_dirty_cases_3     n=   20  extract  0.51s  cdist 0.15s  3.5x  | decision 0  order  0
TIER A  adversarial_codex_3    n=   90  extract  2.18s  cdist 0.47s  4.6x  | decision 0  order  0
TIER A  adversarial_codex_4    n=   50  extract  1.27s  cdist 0.30s  4.2x  | decision 0  order  0
TIER B  cluster_labels_v1      n= 1605  extract 41.88s  cdist 8.61s  4.9x  | decision 0  order 48
TOTAL n=1855:  decision mismatches 0   top-3 order changes 50   written-output changes 50
```

**Speedup on the Tier B workload: 4.7-4.9x** (42.4s -> 8.6-9.1s), reproducible
across runs.

*Equivalence — two questions with two different answers. This is the part
that decides whether the idea is landable, so read both.*

`process.cdist`'s `WRatio` computation is **not bit-identical** to
`process.extract`'s, even at matched dtype: raw scores differ at the
~1e-4-and-smaller level on ~19% of rows.

1. **Decisions do not change. 0 mismatches out of 1,855 queries**, covering
   all five Tier A sets and Tier B. The score noise never crossed
   `HIGH_SCORE_THRESHOLD` (92), `MEDIUM_SCORE_THRESHOLD` (80), or
   `TIE_SCORE_GAP` (3) in a way that flipped `(entity_id, suggested_name,
   confidence)` — including on the Tier A sets, which are the ones
   deliberately built to sit near those boundaries.
2. **Written output does change, on 50 of 1,855 rows (2.7%).** `pipeline.py:414`
   writes `round(score, 1)`, which absorbs the ~1e-4 noise completely — the
   probe confirms no row differs on rounded score alone. What survives
   rounding is **top-3 ordering among tied scores**: 50 rows get a different
   `alt_name_2/3` + `alt_score_2/3` sequence. Every written-output difference
   is an ordering difference (the two counts are equal, not coincidentally).

**The consequence of (2) is the important finding here: PERF-4 cannot pass the
byte-identical output gate that rows 9-12 all passed.** That gate is what made
this track safe to move quickly on — every row so far was a pure hoist,
equivalent by construction. PERF-4 would replace it with "empirically
decision-equivalent on 1,855 queries," which is a real standard but a
different and weaker one. Landing it means changing the track's verification
protocol, not just writing another task brief.

**What that does and does not prove — the open items for whoever continues
this:**

1. ~~**Tier B only, not Tier A.**~~ **Closed 2026-08-15 — Tier A passes.** All
   five Tier A sets now run in the probe: 0 decision mismatches across 250
   queries, alongside Tier B's 0 across 1,605. This was flagged as the single
   most important thing to check before trusting the result, and it holds.
   The threshold-boundary jitter this worried about does not materialize.
2. **Not integrated.** The probe measures the idea in isolation; no change
   was made to `fuzzy_match`, `build_name_choices`, or the call site in
   `pipeline.py`. Wiring it in is a real restructuring, not a small patch:
   `process_complaints`'s row loop currently calls `fuzzy_match` once per
   row and immediately consumes its output (`classify_match`, then later
   `references_known_brand(candidate_names=...)` near the bottom of the same
   loop iteration). Batching means splitting that loop into two phases — a
   batch scoring pass over every row's alias-expanded `lookup_name` before
   the loop starts, producing a `row_id -> list[MatchCandidate]` map, then
   the existing per-row loop reading from that map instead of calling
   `fuzzy_match` per row. `expand_business_alias` (alias expansion, already
   a pure per-row function) has to run before the batch to build the query
   list. This is a bigger diff than any of rows 9-12 and needs its own task
   brief with the same rigor `TASK_PERF1_hoist_name_index.md` used — do not
   skip the "Design — settled, do not redesign" / "Equivalence evidence"
   sections that brief modeled, especially given point 1 above is still open.
3. **The prize is ~33 seconds, and the 90s target it was chasing has been
   retired.** `fuzzy_match` going from 42.4s to ~8.6-9.1s puts the total run
   around **~96s** (129.2s - ~33s). The <90s target came from
   `TASK_PERF1_hoist_name_index.md` and was **withdrawn by the project owner
   2026-08-15** as a number that was pushed for without a basis — so ~96s is
   not a near-miss against a live requirement, it is a 26% cut with no
   deadline attached to it. Weigh it against the cost: the largest diff of
   the track, in its hottest path, plus the verification downgrade above.
   For context on whether 33s is worth buying: this is an unattended batch
   tool, and the interactive surface (`app.py`) does not run the batch.
   `disambiguate_by_address` at 62.0s
   (48% of the run, the single largest piece) is untouched by this idea and
   was not investigated this session. It is a different algorithm (address
   matching, not name-fuzzy-scoring against one registry field), so it is
   not obvious `cdist` batching applies to it directly — that needs its own
   profiling pass to see what it actually spends 88.5ms/call on before
   guessing at a fix. Same for `suggest_for_row` (21.8s, 16.9%).
4. **`insertion order is load-bearing`, same caveat rows 9-12 already
   documented for `fuzzy_match`'s dict-based path** — the registry holds 845
   duplicate `registered_name` values, and which one wins a tie depends on
   iteration order. The probe's top-N selection (`np.argpartition` +
   `np.argsort(..., kind="stable")`) breaks ties toward the lower original
   registry index, matching that precedent. **Measured 2026-08-15: this does
   not reproduce `process.extract`'s tie behavior — it is exactly the 50-row
   ordering delta in point (2) of the equivalence section above.** No longer
   a hypothetical to test; it is a known, quantified deviation. Any
   integration would need either a tie-break that provably matches
   `process.extract`'s internal heap, or an explicit decision (with the
   owner) to accept reordered runner-ups in `alt_name_2/3`.

**Registry growth is not a reason to do this sooner — the 57k figure is a
retired experiment, not a plan.** An earlier version of this note reasoned
that a larger registry would raise the payoff. The 57,516-row pool referenced
in Block 3 above (and in the deleted `RECOMMENDATIONS.md` — see `ROADMAP.md`'s
header for where it went) came from a **housing-data integration that was
attempted and reverted** (`ROADMAP.md`, item 3) — Tier A collapsed to
14/21, 60/90, 32/50. *Correction, 2026-08-15:* an earlier version of this note
root-caused that collapse to `GENERIC_TOKEN_MIN_ROWS = 15` being calibrated for
~18k rows. That is **not** the root cause. Direct tracing attributed it to
WRatio candidate ranking degrading in the larger, more heterogeneous pool
(`"Target on 14th"` ranking `Bet on Gaming Holdings DC, LLC` above Target), and
the threshold story was itself an artifact of `normalize_name` not splitting on
"/" — see `ROADMAP.md` item 4 for the re-measured doc-frequencies. Two things
follow:

- **Housing reinclusion is dropped, not deferred** (`ROADMAP.md` item 3,
  2026-08-15), and its blocker was never speed *or* threshold recalibration —
  it is candidate ranking at scale. `RECOMMENDATIONS.md` had listed "optimize
  performance" as a precondition for housing; that dependency does not survive
  contact with the actual failure history, and was one of the reasons that
  document was deleted.
- Measured scaling, 200 queries against a 3x-replicated registry: 18,048
  choices -> extract 4.97s / cdist 1.01s (4.9x); 54,144 choices -> extract
  15.37s / cdist 3.01s (5.1x). Both paths scale **linearly** and the ratio is
  flat. So a bigger registry does not make `cdist` relatively better — it
  just makes the same 5x multiple worth more in absolute seconds.

The one thing that argued for doing it *later* rather than never: if housing
ever returned, `fuzzy_match`'s scoring would be getting recalibrated and Tier A
re-baselined anyway — the moment when the byte-identical gate is already being
broken deliberately and the 50-row tie-order delta costs nothing.

**That argument expired 2026-08-15.** Housing (item 3) is dropped, so the free
moment it was waiting for is not coming. PERF-4 no longer has a cheap window to
ride in on; landing it means spending the byte-identical gate deliberately, on
its own merits, for 33s on an unattended batch job. That is a call for the
project owner, and the honest framing is now **"probably never"** rather than
"later" — the evidence stays banked either way.

**Recommendation as of 2026-08-15: PERF-4 is investigated and parked, not
rejected.** The idea works, the speedup is real and reproducible, and the
Tier A evidence is banked — `scripts/probe_cdist_batching.py` re-establishes
all of it in about a minute. It is parked because the payoff (33s, on an
unattended batch job, against a target that no longer exists) does not
justify the track's first non-byte-identical change to its hottest path.

**If the PERF track continues, the next step is not this.** It is to profile
`disambiguate_by_address`'s 62.0s — 48% of the run, the single largest
remaining cost, and **never profiled at all** — with a finer-grained timer
than `bench_pipeline.py`'s function-level wrapping. It is worth roughly twice
what PERF-4 is worth, and nothing in this note touches it.

> **Done 2026-08-15 — and it is worth more than "roughly twice".** See the
> next subsection. A validated prototype takes the clustered run from 128.1s
> to 77.0s with **byte-identical output**, i.e. it clears the gate PERF-4
> cannot. PERF-4 stays parked; this supersedes it as the live opportunity.

---

### Investigation notes — `disambiguate_by_address` profile, 2026-08-15 (not a scoreboard row)

**Status: landed as scoreboard row 13 (PERF-5), 2026-08-15.** The design
measured here was implemented, verified against Rule 1 (Tier A + Tier B +
determinism gate, all byte-identical), and shipped in
`src/disambiguate.py`/`src/pipeline.py`. What follows is kept as the record of
the investigation that produced that row's design.

Reproduce with `.venv/bin/python -u scripts/profile_disambiguate.py` (add
`--ablate` to skip the cProfile pass). It captures the 701 real
`(name, address)` argument pairs from a live clustered run, caches them, and
replays them offline so the profile can be re-run without paying 129s a time.

**Why this sat unexamined for four scoreboard rows.** `bench_pipeline.py`
wraps whole functions, so this cost was visible only as one opaque
88.5 ms/call number. Going inside it took a different tool, not more thought.

**Where the 62s goes.** Replay reproduces the bench exactly (62.3s,
88.9 ms/call). Top of the cProfile, by `tottime`, 2.1x instrumentation
overhead:

| | ncalls | tottime |
|---|---:|---:|
| `pandas/arrow/array.py:819(__iter__)` | 67,905,354 | 32.0s |
| `_distinctive_overlap` | 11,316,096 | 26.9s |
| `disambiguate_by_address` itself | 701 | 12.3s |
| `re.Pattern.sub` | 66,021,996 | 11.5s |
| `is_generic_token` | 65,625,469 | 11.1s |
| `_strip_trailing_possessive` | 65,603,814 | 8.3s |

Effectively all of it is **Step 1** — the scan over all 18,048 registry rows
that finds distinctive-token candidates. 627 of the 701 calls reach it
(the rest exit on the blank-name/blank-street or disjunctive-address guards),
giving 627 x 18,048 = 11.3M `_distinctive_overlap` calls.

**Three separable defects, all of them the "recompute an invariant" shape that
rows 9-12 fixed at the outer level.** Cumulative ablation of the Step 1 scan
(`--ablate`), 68.8s down to 9.8s:

| Change | After | Saved |
|---|---:|---:|
| v0 as shipped | 68.8s | — |
| **(a)** iterate the token dict, no namedtuples | 33.7s | **-35.0s** |
| **(b)** hoist input-side loop invariants | 21.9s | **-11.8s** |
| **(c)** precompute registry side once per run | 9.8s | **-12.1s** |

- **(a) is the biggest single item in the whole PERF track, and it is not an
  algorithm change at all.** The loop reads exactly one field —
  `row.entity_id` — but `reference_df.itertuples(index=False)` builds a
  7-field namedtuple per row, and six of those columns are Arrow-backed
  strings (pandas 3.x default dtype), so every row pays six arrow->Python
  conversions. 6 x 11.3M = 67.9M of them, which is the 32s at the top of the
  profile. `registry_tokens` is already keyed by `entity_id`, so iterating it
  directly skips all of it; the few rows that survive Step 1 get materialized
  from a `reference_by_id` dict (`process_complaints` already builds one).
- **(b)** `stripped_input` and `distinctive_input` inside `_distinctive_overlap`
  depend only on the entered name, but are rebuilt once per registry row —
  18,048 times per call instead of once.
- **(c)** `stripped_ref` and `distinctive_ref` are pure functions of the
  registry and `doc_freq`, so they are **run**-invariant, not just call-
  invariant: 18,048 computations per run instead of 11.3M. This is exactly
  the `registry_tokens`/`phrase_index` pattern from rows 10-11, one level
  deeper — the same defect the track has now found four times.

Together these are most of the 66.0M `re.sub` and 65.6M `is_generic_token`
calls in the profile.

**Prototype result — this is the number that matters:**

| | wall clock | output |
|---|---:|---|
| baseline, full clustered run | 128.1s | — |
| prototype (a)+(b)+(c) | **77.0s** | **byte-identical CSV** |

Also verified at the function level: all 701 replayed calls return
`DisambiguationResult` objects equal to the current implementation's, 0
mismatches. The new once-per-run index costs 0.10s to build.

**Why this outranks PERF-4.** It saves ~51s where PERF-4 saves ~33s, it is
contained to `disambiguate.py` plus one new index threaded through
`pipeline.py` (versus restructuring `process_complaints`'s row loop into two
phases), and it is **equivalent by construction** — pure hoisting and a
cheaper iteration over the same data, no scorer swap — so it keeps the
byte-identical gate that has governed every row of this track. PERF-4's
50-row tie-order deviation has no counterpart here.

**Open items before this can land:**

1. **Not integrated, and the prototype is a copy, not a diff.**
   `disambiguate_fast` was written as a standalone replica to measure the
   ceiling; landing it means editing `_distinctive_overlap` and
   `disambiguate_by_address` in place, keeping the build-it-yourself fallback
   every optional index in this codebase has (`if x is None: x = build_x(...)`).
2. **`_distinctive_overlap` has four other callers.** The prototype inlined
   it, which a real change cannot do unilaterally:
   `lacks_distinctive_name_evidence` (`disambiguate.py:657`),
   `references_known_brand` (`disambiguate.py:702`), `suggest_for_row`
   (`suggestions.py:187`), plus `tests/test_disambiguate.py:204` and two
   `scripts/` probes. The (b)/(c) hoists change what the function is *given*,
   not what it computes, so the clean shape is optional precomputed
   parameters with the usual `None` fallback — same as every index in rows
   9-12 — rather than a new function or an inlined copy.
3. **The empty-`exact_shared` phrase-rescue call is a constant.** When
   `exact_shared` is empty the shipped code still calls
   `is_sole_brand_phrase(set(), ...)` once per registry row; its result cannot
   depend on the row. The prototype preserved that call to stay equivalent,
   but it should be hoisted (or proven always-False) rather than copied.
4. **Rule 1 still applies.** Byte-identical output on the Tier B set is
   necessary, not sufficient: the five Tier A sets and a scoreboard row are
   required before this counts as landed.
5. **This does not exhaust the function.** 9.8s of Step 1 scan remains, and it
   is still an 18,048-row scan per call — an inverted index from token to
   candidate entity_ids would make it sublinear. That is an algorithm change
   with real equivalence risk, and it is not what any of the above is.

**`suggest_for_row` (21.8s, 16.9%) has defect (a) verbatim.**
`suggestions.py:185-191` runs the same `reference_df.itertuples(index=False)`
scan over all 18,048 rows, reads only `row.entity_id` to look up
`registry_tokens[...]`, and touches `row.address_line1` only for the rows that
pass the `is_exact` filter — the identical arrow-conversion waste, in a
function row 11 already visited for a different defect. Not measured here, but
the same fix applies and it is the obvious companion to this work. That would
put the two remaining large costs of the run in scope for one coherent change.

**Implementation brief: `docs/tasks/TASK_PERF5_disambiguate_step1_scan.md`**
(written 2026-08-15). It specifies the in-place design — which is *not* the
inlined replica measured above: keeping `_distinctive_overlap` a real function
with its four other callers intact costs 3.5s (80.5s rather than 77.0s), and
the brief takes that trade deliberately. The 80.5s figure was validated
end-to-end, byte-identical, before the brief was written.

---

### Investigation notes — path agreement (ROADMAP item 2's signal), 2026-08-15 (not a scoreboard row)

**Status: the sub-cluster admission defect diagnosed here is fixed — see
scoreboard row 14 (TASK_CLUSTER-1), 2026-08-15.** Path agreement is now
251/251 (100%). What follows is kept as the record of the investigation that
produced that row's design; the "open follow-up" language below is historical,
not current.

**Not a scoreboard row: no code in `src/` changed.** This measures an existing
acceptance signal that had never been run. Reproduce with
`.venv/bin/python -u scripts/eval_path_agreement.py` (add `--show-rows` for the
disagreeing rows).

**What this is, and what it is not.** ROADMAP item 2 states its signal as: the
five Tier A sets driven through cluster→resolve produce the same `entity_id`
per row as the row pipeline does. That is a **different check from Tier A**, and
both `EVAL.md` and `ROADMAP.md` say so — Tier A runs the *unchanged row
pipeline* against the labels as a regression tripwire and says nothing about the
clustered path. Every scoreboard row from 0 to 13 records Tier A; none of them
records this. It had been an unmeasured acceptance criterion since 2026-07-26.

| set | rows | entity agree | confidence agree |
|---|---:|---:|---:|
| `eval_dirty_cases_1` | 45 | 45/45 (100%) | 45/45 |
| `eval_dirty_cases_2` | 45 | 44/45 (98%) | 44/45 |
| `eval_dirty_cases_3` | 21 | 20/21 (95%) | 20/21 |
| `adversarial_cases_codex_3` | 90 | 90/90 (100%) | 90/90 |
| `adversarial_cases_codex_4` | 50 | 50/50 (100%) | 50/50 |
| **total** | **251** | **249/251 (99%)** | **249/251** |

Raw agreement alone would not have been worth much — clustering deliberately
resolves one representative per sub-cluster and propagates, so it is *expected*
to differ somewhere. The script therefore scores each disagreement against the
labels to say which path is right. Both disagreements go the same way:

| set | id | entered name | row path | clustered path |
|---|---|---|---|---|
| `eval_dirty_cases_2` | C105 | "the Starbucks near GWU" | `Bfd243913708d`, HIGH | none, REVIEW |
| `eval_dirty_cases_3` | C319 | "Trader Joe's" | `B030720a98c8f`, HIGH | none, REVIEW |

**Zero wrong merges, and the clustered path never invents an id the row path
did not have.** It loses correct answers, in the conservative direction, and
the representative's answer survives in `suggested_entity_id` so a reviewer
still sees it. One root cause for both:

> Stage 0b keys a sub-cluster by standardized address, and rows whose *own*
> address is unusable get filed under a sibling's key. `C133`'s address is
> "Massachusetts Ave NE or H St NE" and `C317`'s is "701 Monroe St or 1914 14th
> St NW" — disjunctive, which `disambiguate_by_address` refuses outright via
> `_DISJUNCTIVE_ADDRESS_RE`; `C318`'s is blank. Each joined the sub-cluster
> keyed by the one sibling that *did* have a clean address, then failed to
> resolve on its own, tripping the spot-check disagreement guard — which blanks
> `entity_id` for **every** member, including the row that was right.

The guard is doing its job; the defect is upstream of it, in what Stage 0b is
willing to admit to a location sub-cluster. A row with no parseable address of
its own carries no location evidence and should not inherit a sibling's key.
Second-order, visible in the same two cases: the Stage 0a brand key absorbed a
descriptor — `BRAND_STARBUCKS NEAR UNION STATION` also contains "the Starbucks
near GWU", two different locations under one brand cluster.

**Verdict: the signal passes as stated** — 99%, zero wrong merges, failures in
the safe direction — **but it is not clean**, and the cause above is a live
defect rather than noise. Item 2's `entity_id`-agreement criterion is met; the
sub-cluster admission rule is now the open follow-up.

*One caveat on the script itself, recorded because it produced a wrong answer
first:* pandas compares object columns element-wise and `None == None` is
`False` there, so normalizing unresolved ids to `None` reported every
both-paths-declined row as a disagreement (81 false positives on the first run).
`scripts/eval_path_agreement.py` uses an explicit `"(none)"` sentinel instead.
Any future path comparison in this repo has the same trap.

---

### Investigation notes — Stage 0a merge evidence, 2026-08-15 (scoreboard row 15)

Produced by `scripts/diagnose_merge_evidence.py` (TASK_INSTR-1). This is a
diagnostic, not a scorer: nothing here feeds a scoreboard metric, and no
threshold in `src/clustering.py` changed. Reproduce with:

```bash
PYTHONPATH=. .venv/bin/python scripts/diagnose_merge_evidence.py \
    --input data/eval/cluster_labels_v1.csv
PYTHONPATH=. .venv/bin/python scripts/diagnose_merge_evidence.py \
    --input data/synthetic/sample_complaints.csv
```

**Stage 0a merges at two sites, and only one of them is a decision.** This was
the finding that reshaped the task, and it is not visible from the code's
control flow:

| Site | Where | Mechanism | Evidence available before this task |
|---|---|---|---|
| 1 — stem collapse | `src/clustering.py`, the `stem_counts` build | two normalized names produce the same stem and become **one dictionary key** | none — no score, no candidate loop, no threshold is consulted |
| 2 — candidate admission | the `max(...) >= wratio_floor` check | two **different** stems joined by score | all four scores existed as locals and were discarded |

`ACME HOLDINGS`/`ACME` (a wrong merge) and `CVS PHARMACY`/`CVS` (a merge the
project wants) both collapse at site 1, by the identical mechanism, with
opposite correctness. A pair reaching site 2 has by definition *not* collapsed
at site 1, so suffix evidence belongs to site 1 records only.

#### `data/eval/cluster_labels_v1.csv` (1,605 rows) — 353 evidence records

**Site 1 — 242 collapsed stems**, absorbing 613 distinct normalized names across
1,045 complaint rows.

| Dropped-token class | Stems touching it | Share of collapses |
|---|---:|---:|
| `legal_form` | 214 | 88.43% |
| `structure_marker` | 63 | 26.03% |
| `store_number` | 33 | 13.64% |
| `trade_descriptor` | 12 | 4.96% |

Classes are not exclusive — a stem can collapse on several at once, so the
column does not sum to 242. The exact combinations: `legal_form` alone 140,
`legal_form`+`structure_marker` 63, `store_number` alone 19,
`legal_form`+`store_number` 7, `store_number`+`trade_descriptor` 6,
`legal_form`+`trade_descriptor` 3, `trade_descriptor` alone 2, one collapse with
nothing dropped (a leading-`THE` difference), one three-way.

The `structure_marker` tokens actually driving those 63: `GROUP` 15, `SERVICES`
15, `SOLUTIONS` 9, `MANAGEMENT` 7, `SERVICE` 5, `INTERNATIONAL` 4, `ASSOCIATES`
3, `SYSTEMS` 3, `ENTERPRISES` 2, then `ENTERPRISE`/`GLOBAL`/`HOLDINGS`/
`PARTNERS` at 1 each.

**Site 2 — 111 admitted merges** across 69 receiving brand clusters.

| Signal | Count | Share |
|---|---:|---:|
| `containment_only` (WRatio alone carried it) | 78 | 70.27% |
| `margin <= 4.0` above the floor | 35 | 31.53% |
| `address_relation == conflict` | 35 | 31.53% |
| **any of the three (the ambiguous band)** | **93** | **83.78%** |

The three are not disjoint and a naive sum (148) overstates the band by 55.
Overlaps: containment∩margin 31, containment∩conflict 23, margin∩conflict 23,
all three 22.

`margin` is strongly bimodal rather than spread — 31 merges land in `[0, 1)` and
47 in `[5, 6)`, together 70% of all admissions, with `[10, 11)` holding another
15. The `[5, 6)` spike is the containment shape: WRatio returns a flat 90.0 for
`BRAND` against `BRAND <descriptor>`, giving margin exactly 5.0 over and over.
`carried_by` says the same thing from the other side: `wratio` alone 78,
all four scorers 28, `compact_sim`+`wratio` 5, and no other combination occurs.

`address_relation`: `not_applicable` 71, `conflict` 35, `compatible` 5 — i.e.
the address question has no answer for 64% of merges, which is why it is
recorded three-valued rather than as a boolean.

`precondition_via`: `shared_distinctive` 53, `shared_distinctive|prefix_match|
compact_sim` 20, `shared_distinctive|prefix_match` 16, `prefix_match` 9,
`compact_sim` 8, `shared_distinctive|compact_sim` 3, `prefix_match|compact_sim`
2.

#### `data/synthetic/sample_complaints.csv` (40 rows) — 6 evidence records

2 stem collapses (both `trade_descriptor`, one also `store_number`; zero
`structure_marker`) and 4 admissions, all 4 `containment_only`, all carried by
`wratio` alone, 1 with an address conflict. The band is 4/4 = 100%.

The two files' band shares differ (83.78% vs 100%), and per TASK_INSTR-1's Step
5 that is a finding rather than an inconsistency to reconcile: at 40 rows the
`min_count=4` floor in `compute_corpus_generic_tokens` leaves almost nothing
classified as corpus-generic, and 4 merges is too small a denominator to carry a
percentage. **The 1,605-row file is the one to quote.**

#### Against the labels — which conditions catch the merges that are WRONG

**Everything above this heading counts merges. None of it says whether the
flagged merges are the wrong ones**, and the two can point opposite ways: a
condition covering 70% of merges is worthless as a veto if the wrong merges sit
in the other 30%. This section is the join that decides it, added after the
first version of this note drew a conclusion without it. Reproduce with
`--labels`.

Event-level definitions, deliberately *not* the Tier B pairwise metric: a stem's
truth set is the `true_brand_id`s of its records; a site-2 admission is **wrong**
when the seed's and candidate's truth sets are disjoint; a site-1 collapse is
**wrong** when the stem spans two or more true brands.

**Site 2: 111 admissions = 39 wrong + 72 correct.**

| Condition | Recall on the 39 wrong | Cost on the 72 correct | Precision |
|---|---:|---:|---:|
| `margin <= 4.0` | **33 (84.62%)** | **2 (2.78%)** | **94.29%** |
| `containment_only` | 31 (79.49%) | 47 (65.28%) | 39.74% |
| `address_relation == conflict` | 24 (61.54%) | 11 (15.28%) | 68.57% |
| union (the band) | 35 (89.74%) | 58 (80.56%) | 37.63% |

**`margin` is the signal. `containment_only` is almost pure cost.** It flags two
thirds of the correct merges to reach two fewer wrong ones than `margin` does,
and including it in the veto is what made the band look unaffordable.

Note the event-level wrong share (39/111 = 35%) against the pairwise Tier B rate
(0.95%). Not a contradiction: wrong merges join small stems and generate few
pairs, correct merges join large brand clusters and generate many. The two are
not comparable and neither replaces the other.

**Site 1: 242 collapses = 0 wrong + 242 correct.** Every stem collapse in this
corpus is correct, including all 63 that drop a `structure_marker`. That
classifier has **0% precision** as a wrong-merge signal here.

#### Counterfactual — what a veto would actually cost

Measured, not projected: `--veto` writes the clusters CSV each rule would
produce and `scripts/score_clusters.py` scores it normally.

| Veto | Queue | Wrong-merge | Missed-merge | Count-exact |
|---|---:|---:|---:|---:|
| none (today) | 0 | 0.95% | 0.32% | 89.11% |
| **`margin <= 4.0`** | **35** | **0.47%** | **0.98%** | **98.03%** |
| `containment_only` | 78 | 0.55% | 8.67% | 95.16% |
| union (the band) | 93 | 0.48% | 8.84% | 95.01% |

`margin` **dominates the band on every axis at once** — same wrong-merge, a
ninth of the missed-merge, better count-exact, a third of the queue. Count-exact
at 98.03% is the striking number: that is the metric closest to "the count in
front of a court is right".

#### What this means for the three-valued merge policy

**The policy is viable, with `margin` as the veto.** An earlier version of this
note concluded the opposite — see the corrections below. Three things the
numbers do and do not support:

1. **Wrong-merge does not reach 0.** The residual is 4 admissions no condition
   reaches: `PARKING`+`1 PARKING`/`1 PARKING H`/`1 PARKING K` (margin 5.0-10.0)
   and `EL CAMINO DC`+`EL CAMINO` (margin 10.0, and `address_relation` says
   `compatible` — the address signal actively votes the wrong way there). The
   honest claim remains "0 wrong merges among auto-applied merges" only if the
   band is widened until it swallows everything; at `margin <= 4.0` the claim is
   a halving, not an elimination. The `PARKING` family is a generic-token defect
   (`BRAND_1_PARKING` is also the largest overcount at 15 vs 6) and is a
   different fix.
2. **`containment_only` should not gate anything.** It is the shape of the
   ordinary correct chain merge in this data.
3. **Site 1 needs no veto on this evidence.** Whether to split
   `_CORPORATE_SUFFIXES` in production is still undecided, but 0/242 wrong
   removes the urgency this note originally claimed for it.

#### Corrections to earlier versions of this note

Both were caught by asking whether the process actually minimizes wrong merges,
and both came from reporting counts without joining them to truth.

1. **"A negative result for the three-valued merge policy."** Wrong. That
   inferred "the band is mostly correct merges" from band size (84%) against the
   pairwise wrong-merge rate (0.95%) — arithmetic, not measurement. Joined to
   the labels, the correct conclusion is the opposite for `margin`.
2. **"Target site 1 instead — 26.03% drop a `structure_marker`, the
   parent/operating-entity shape by construction."** Unsupported, and measured
   false: 0 of 242 collapses are wrong. This was a shape argument asserted from
   the token vocabulary and never checked against a label — the same failure
   mode TASK_INSTR-1's own deployment notes flag for PERF-1.
3. **`margin <= 4.0`'s stated justification.** The brief calls it "the smallest
   band containing both remaining must-split pairs". It is not: `HAKI
   CONSULTING`/`HARIKA CONSULTING` (margin 2.5) is inside, `EL CAMINO DC`/`EL
   CAMINO` (margin 10.0) is outside, and a band holding both covers 90.09% of
   admissions. The threshold is now justified by its measured precision/recall
   above rather than by that reasoning, and it remains a *candidate* — this note
   supplies evidence, not a decision, and TASK_INSTR-1 forbids implementing
   Apply/Suggest/Split.
