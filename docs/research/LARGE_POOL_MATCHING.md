# Matching against a large, mixed registry: research notes

This document is for an agent picking up the housing-in-the-registry problem
(ROADMAP item 3, dropped 2026-08-15). It sets out what the failure was, what
the code does today, how established entity-resolution systems handle the
same problem, and an ordered set of experiments. Nothing here is decided. A
change to `src/` still needs a scoreboard row, and a new governed suite still
needs an Owner-Decision trailer (see `AGENTS.md`).

## 1. The problem

The storefront registry holds 19,053 rows. On 2026-07-28 housing licences
were added to it, and the pool grew to 57,516 rows. Tier A fell the same day,
from 240/251 to 160/251 across the five suites of that time:

| Suite | Before | With housing |
|---|---:|---:|
| 1 | 44/45 | 29/45 |
| 2 | 45/45 | 25/45 |
| 3 | 21/21 | 14/21 |
| 4 | 84/90 | 60/90 |
| 5 | 46/50 | 32/50 |

The change was reverted that day (`ROADMAP.md` item 3; `data/reference/SOURCE.md`).
The cost of the exclusion is plain: the sponsor's office is Consumer *and
Tenant* Response, and tenant complaints do not resolve automatically. The
residential lane offers property-scoped leads instead.

## 2. What we know, and how well

**MEASURED 2026-10-27.** `scripts/diagnose_housing_pool.py` builds the housing
lane with the shipped builder's parsing, dedup and licence ids. It adds
23,353 housing rows to the 18,965-row registry, a 42,318-row pool, and runs
every Tier A suite against both. Before the fixes below, the pool cost 3 of
200 rows, all in `eval_dirty_cases_1`. No lost row picked a housing licence.
Each cause was confirmed by ablation:

| Row | Entered | Cause |
|---|---|---|
| C007 | Starbucks at the train station | Housing names push STATION past the generic floor, so the row resolves HIGH where REVIEW is expected |
| C030 | Speedy Tax and Accounting | Any registry change re-keys the generic-word pin and switches it off |
| C011 | Safeway Corcoran, Corcoran St NW & 17th | The housing licence "1339 Corcoran" on Corcoran St NW qualifies on the street name and ties Safeway #923 |

Two fixes close all three (scoreboard row 153). Word statistics and the pin
hash read storefront rows only (`src/registry_lanes.py`,
`_distinct_names` in `src/clean_names.py`). Address disambiguation drops a
candidate whose only shared word is the entered street
(`_drop_street_echo_candidates` in `src/disambiguate.py`). The pool now
scores 200/200, and the shipped registry moved 0 rows.

The July drop (240/251 to 160/251) does not reproduce. Its pool held 57,516
rows, about 16,000 of them duplicates from a builder defect fixed
2026-09-05. Its "WRatio ranking" trace does not reproduce on today's
scorers either: WRatio ranks Target first for "Target on 14th".

The script also scores two tenant label sets, neither part of Tier A.
`tenant_cases_v1` encodes the shipped design: a housing landlord is NO_MATCH
in the matcher and reaches the reviewer through the residential lane. It
passes 24/24 on the shipped registry and 12/24 on the pool, where nine rows
resolve to the landlord's own housing licence and three generic manager
names fall to REVIEW. Those failures are D7 showing in the data, not
matcher defects. `tenant_cases_v2_housing_pool` (five rows on large owners
and managers) expects the housing licence and passes 4/5 on the pool. Its
one failure is by design: T103 resolves HIGH on a licence address that has
no quadrant.

Adding expired licences as well costs 14 rows: 11 from expired storefronts,
none from expired housing. None of the 14 picks an expired row; most fall
to REVIEW. Expired licences therefore stay in the reviewer-triggered lane
(`src/expired_lane.py`).

## 3. How the matcher works today

Name candidates come from one call, `fuzzy_match` in `src/clean_names.py`.
That call runs `process.extract` with `fuzz.WRatio` over every registry name.
It overfetches 20 extra candidates, and `_is_containment_only_match` drops
bare fragments. Address disambiguation, the generic-token checks and the
eight safety-net vetoes then act on that short list.

Two facts matter for anything built next:

- **Rarity already exists, but not in ranking.** `token_document_frequency`,
  `is_generic_token` and `partial_name_evidence` use per-token document
  frequency to veto and downgrade. Ranking itself is pure WRatio, so a common
  token like DC or HOLDINGS counts as much as TARGET while candidates are
  chosen.
- **WRatio's containment plateau is known.** It scores any substring match at
  90, however short (`fuzz.WRatio("MAKETTO", "M") == 90`, recorded in
  `src/clean_names.py`). The guard patches the worst cases. In clustering, the
  same plateau sat behind 46 of 48 Tier B wrong merges.

## 4. How other systems handle this

Three patterns recur across the systems surveyed. Each answers a different
part of this problem.

### 4.1 Blocking: never compare against the whole pool

Mature record-linkage tools split the problem in two. A cheap blocking step
picks a small candidate set, and an expensive comparison step scores only that
set. The point is speed and quality at once: a scorer that only ever sees
plausible candidates has fewer chances to rank a wrong one first.

- **dedupe** (Python) learns its blocking rules from labelled pairs. Its docs
  describe choosing a small set of rules that covers every labelled duplicate
  while keeping comparisons few, and they name the trade directly: less
  blocking runs faster but risks losing true pairs.
- **ING's Entity Matching Model** and the **name-matching** package both block
  with TF-IDF cosine over character n-grams. name-matching keeps the top N by
  cosine, then applies several fuzzy metrics to choose among them. EMM adds a
  sorted-neighbourhood indexer as a second candidate source.
- **TF-IDF via sparse matrix multiplication** (`sparse_dot_topn`) makes this
  fast at the scale we need. Every complaint is matched against every
  registry name in one sparse product, keeping the top K per row.

For us, blocking can mean two different things, and both are worth testing:
blocking *by kind* (storefront versus housing, §5.1) and blocking *by text*
(n-gram retrieval feeding the existing scorers, §5.3).

### 4.2 Weight evidence by how rare it is

**Cohen, Ravikumar and Fienberg (2003)** compared string metrics on
name-matching tasks. Their best performer was a hybrid: TF-IDF token weights,
with Jaro-Winkler deciding when two tokens count as the same. They called it
SoftTFIDF. The intuition carries over directly. A shared rare token (TARGET)
is strong evidence, and a shared common one (DC, LLC, HOLDINGS, ON) is almost
none.

**Splink** (UK Ministry of Justice) builds this into a Fellegi-Sunter model.
Its term-frequency adjustment makes agreement on a rare value worth more than
agreement on a common one. Two caveats from its docs and discussions apply
here. First, the adjustment works on exact matches of a column, so multi-token
company names are an awkward fit. Second, Splink performs best with several
weakly correlated columns, and it is not designed for a single "bag of words"
column. Our inputs are a name and an address, so Splink as a library is a poor
fit. Its weighting idea is still the right one.

### 4.3 Learned re-rankers and language models

- **Ditto** (Li et al., VLDB 2021) treats a candidate pair as a sentence pair
  and fine-tunes a BERT-family model to classify it. It reports up to 29% F1
  over the prior state of the art, and 96.5% F1 matching two company datasets
  of 789K and 412K records. It needs labelled pairs and a GPU-class training
  step.
- **Peeters, Steiner and Bizer** (EDBT 2025, arXiv 2310.11244) found that the
  best generative LLMs match fine-tuned models with few or no examples, and
  hold up better on unseen entities. They also found that prompts must be
  tuned per model and dataset, and that GPT-4 could explain its decisions.

Both are re-rankers. Neither replaces blocking; each scores a short candidate
list. The repo already has an opt-in LLM review lane (`src/llm_review.py`,
`docs/llm_shadow/`), and the README's default mode is local, offline and
keyless. A model in the default ranking path would break that. A model as an
opt-in tiebreaker on REVIEW rows would not.

### 4.4 Name cleaning

**cleanco** strips legal-form suffixes ("Some Big Pharma, LLC" → "Some Big
Pharma") and can classify the entity type. The repo's `normalize_name`
already strips suffixes. cleanco's own docs advise running it twice for
stacked suffixes, so check that our normalizer handles stacking too.

## 5. Experiments, in order

Each step lists what it would show. Step 5.1 is done and §2 holds its
result; with the pool at 200/200, steps 5.3–5.5 have no measured loss to
fix. The open work is a tenant-shaped label set, without which no step can
show that housing helps tenants.

### 5.1 Build the shadow suite first (done)

Add a script that runs Tier A against the storefront registry plus housing,
the July setup, and reports per-suite counts. It should be a diagnostic, not a
gate, until the owner decides otherwise. Without it, none of the steps below
can show progress. It also settles §2: does the July drop still exist on
`main`, and which rows carry it?

### 5.2 Route before matching

Decide storefront, tenant or unknown before candidates are drawn. Tenant
signals include words such as landlord, apartment, unit, rent and lease, and
any complaint-category field the intake has. A storefront query never sees
housing rows, so storefront Tier A should not move. The risk is the
misrouted complaint. Measure how many Tier A rows the router sends to housing;
that number should be zero.

### 5.3 Add a retrieval stage

Retrieve the top 50–200 candidates by TF-IDF cosine over character 2–3-grams,
then score only those with the current WRatio pipeline. This is the
name-matching package's design. Measure Tier A on both registries, and check
the recall of the retrieval stage on its own: in what share of Tier A rows is
the right entity inside the retrieved set? If that recall is below 100%, the
retrieval stage, not the scorer, is the new limit.

### 5.4 Make rarity count in ranking

Add an IDF-weighted token score, SoftTFIDF-style, and rank on a blend of it
and WRatio. Reuse `token_document_frequency`; do not compute frequency twice.
Pair it with a margin rule: promote to HIGH only when the top candidate beats
the runner-up by a set gap. Calibrate the gap on Tier A and report the review
share it costs.

### 5.5 Only then, a learned or LLM re-ranker

If 5.2–5.4 plateau, train a small re-ranker on Tier A and reviewer decisions,
or test an LLM tiebreaker on REVIEW rows only. Keep it opt-in so the default
stays offline.

## 6. Rules that apply throughout

- Report wrong-merge and missed-merge apart (EVAL.md rule 3).
- Do not relabel Tier A rows to green. The label sets are protected paths.
- Ablate before claiming a cause: delete the competitor and confirm the row
  flips.
- Record per-step numbers with `scripts/eval_row.py`, so the next agent
  inherits measurements rather than stories.

## Sources

- Cohen, Ravikumar, Fienberg, "A comparison of string distance metrics for
  name-matching tasks" (2003):
  https://www.cs.utexas.edu/~ai-lab/pubs/kdd03.pdf
- Splink: https://pypi.org/project/splink ; term-frequency discussion:
  https://github.com/moj-analytical-services/splink/discussions/2022 ;
  case study: https://realworlddatascience.net/case-studies/posts/2023/11/22/splink.html
- dedupe: https://docs.dedupe.io/en/stable/Troubleshooting.html
- ING Entity Matching Model: https://entitymatchingmodel.readthedocs.io/en/latest/
- name-matching: https://name-matching.readthedocs.io/en/latest/name_matching.html
- Li et al., "Deep Entity Matching with Pre-Trained Language Models" (Ditto):
  https://arxiv.org/abs/2004.00584
- Peeters, Steiner, Bizer, "Entity Matching using Large Language Models":
  https://arxiv.org/pdf/2310.11244v2
- cleanco: https://pypi.org/project/cleanco
- RapidFuzz: https://github.com/rapidfuzz/RapidFuzz
