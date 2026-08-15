# Roadmap — OAG Entity Cleaner

Decided 2026-07-26. Supersedes the scope assumptions in `AUTOPSY_2026-07-26.md` §5,
and with it the eight `HANDOFF_*.md` files. Those, and the rest of
`docs/archive/`, were deleted from the working tree in 3c9dbb3 once they were
superseded — git is their archive: `git show 3c9dbb3^:docs/archive/HANDOFF.md`,
or `git show 3c9dbb3^ --stat` for the full list. `AUTOPSY_2026-07-26.md` quotes
the two that still matter (`HANDOFF_GOAL3.md`, `HANDOFF_NET2.md`) directly.
Read the autopsy for *why* the project circled; read this for what it is now.

`RECOMMENDATIONS.md` was deleted 2026-08-15 — recover with
`git show 9646288:RECOMMENDATIONS.md` (9646288 is the last commit that still
had it). It was a strategic-improvement document
written without running the pipeline, moved into the repo and corrected in
place 2026-08-14, then removed once the correction pass showed how much of it
did not survive contact with measurement. What was wrong with it, so nobody
revives it wholesale:

- **Its central performance diagnosis was backwards.** §2.1 named clustering as
  the bottleneck with four "likely culprits"; clustering is 0.13s of a 450.8s
  run (0.03%) and all four culprits were wrong. See `EVAL.md` rows 9-12 for
  what the cost actually was.
- **It contained fabricated measurements presented as observations.** §6.1's
  "Document observed behavior" step is followed by a confidence-distribution
  table (82% / 10% / 6% / 2% and four more rows) that was never measured —
  the same failure mode as the "Est. Review Hours Saved" statistic removed
  from the reviewer app in item 5 below.
- **Its code snippets were pseudocode wearing a patch's clothes** — §3.1's
  "modify `_corpus_from_reference`" edits the query side, not the reference
  corpus; §5.1 invokes a `similarity()` that does not exist and a `.name`
  attribute that is not what `find_colocated_businesses` returns. Neither
  shell command in §2.1 or §4.1 ran as written.
- **Most of the rest was already done or is covered better here** — §1.2
  (housing) by item 3, §5.2 (threshold calibration) by item 4, §4.2
  (clustering validation set) by `data/eval/cluster_labels_v1.csv` and the
  Open question below it.

Two items in it were real, unstarted, and are not covered elsewhere; they are
worth reviving *as ideas*, from the git history above rather than from memory:
**a CI gate that runs the Tier A suite** (`EVAL.md` Rule 1 mandates the
evaluation every build session, but nothing enforces it — there is no
`.github/`), and **a single tuning guide for the six `src/config.py`
thresholds** that are still marked "placeholders pending empirical tuning".

---

## What this is

A **demo**. Audience: OAG (former employer) and the author's own working fluency
with Claude Code. It argues that a non-technical domain expert plus an AI coding
tool can build something a software engineer without the domain knowledge could
not.

**The outcome it demonstrates:** run the tool over historical complaint registers
— hotline intake spreadsheets, the Salesforce online-complaint export — and
collapse the same business entered many ways into one entity, so complaint counts
per entity are true. If 50 rows entered as `stubhub` / `sutbhub` / `Stub Hub` join
the 1,950 already counted, action against that entity is built on 2,000.

**Not** a daily intake tool. Complaints generally arrive correct; the error is
formatting drift accumulating across employees and years. That is a
retrospective-cleanup problem, not an entry-validation one.

---

## The architectural decision

**Cluster first, resolve second.**

Group complaint rows against *each other* to produce entity clusters and counts.
Then attach a DC registry `entity_id` to the clusters that have one.

This was forced by a fact checked against the repo this session: **StubHub is not
in `data/reference/dc_businesses.csv`.** Neither is Ticketmaster, DoorDash,
Airbnb, Wells Fargo, or Equifax. The registry holds 18,048 licensed *DC* entities.
Since no layer may return anything but a registry row, the current architecture
returns `NO_MATCH` for every complaint in the category that carries the most
volume. No obtainable reference list closes this: SEC EDGAR covers public
companies under legal names only; the CFPB complaint index covers financial
products only. Clustering is indifferent to holes in a reference list.

Resolution stays because it serves the other half of the charter — "create
uniformity" needs a canonical registered name and address, and only the registry
has those.

**Settled 2026-07-26, detailed in `docs/tasks/TASK_B_clustering_pass.md`:** the
clustering stage is two-tier. Brand clusters are the unit of *counting*;
location sub-clusters are the unit of *resolution*. Resolution runs per
sub-cluster, never per brand — otherwise all 200 Safeway rows inherit one
arbitrary Safeway's `entity_id` and the uniformity half is lost.

---

## Decidable now — sequenced

**1. Clustering pass over a complaint file.**
*Outcome:* variants of one business become one entity with one count.
*Signal:* on a file seeded with known variant groups, each group collapses to one
cluster and the per-entity count reaches the true number.

**2. Cluster → registry resolution.**
*Outcome:* DC-registered entities get their canonical name and address; the
existing guardrails keep deciding.
*Signal:* **path agreement** — the five eval sets driven through cluster→resolve
produce the same `entity_id` per row as the row pipeline does today, compared
per row. This is a distinct check from Tier A, which runs the *unchanged* row
pipeline as a regression tripwire; do not conflate them. Also: one resolution per
sub-cluster instead of per row removes redundant 18,048-row scans at 0.28s each.

**3. Rebuild the registry with rental housing included.**
`scripts/build_reference_from_bbl.py` excludes `Housing: Residential` (31,820)
and `Housing: Transient` (5,179) — **36,999 rows, 54% of all active DC business
licenses**, against the 18,048 that were kept. CTR is Consumer and *Tenant*
Response, so the tenant half of the named audience is exactly what was filtered
out. Unlike the national-brand gap, this data is already on disk.
*Outcome:* tenant complaints resolve at all. Landlord as brand, building as
location — the two-tier design's best-fitting case.
*Signal:* a tenant complaint naming a building resolves to a licensed rental
entity; brand clusters aggregate across a landlord's portfolio.
**Must precede item 4**, or thresholds get recalibrated twice against two
different registries.
**Blocked on the `entity_id` re-key below — do not start this without it.**

**Completed then reverted, both 2026-07-28.** Landed same-day as above, then
re-verified per `EVAL.md`'s standard (which the landing session skipped) and
found to regress Tier A hard: 44/45,45/45,21/21,84/90,46/50 → 29/45,25/45,
14/21,60/90,32/50. Root cause was **not** housing-specific — direct tracing
showed WRatio candidate ranking losing to short/generic-shaped names in the
larger, more heterogeneous 57,516-row pool regardless of subtype (e.g.
`"Target on 14th"` ranked `Bet on Gaming Holdings DC, LLC` over Target). The
registry was reverted to its 18,048-row, non-housing state (also cleaning up
~16,033 exact-duplicate rows discovered along the way, an unrelated defect
in `build_reference_from_bbl.py`'s incremental-merge design — it reads the
*current* file as a base and only ever adds, so any re-run risks re-adding
rows already present). Docstring and `SOURCE.md` reverted to match. Item 3
is **open again** — see `EVAL.md` scoreboard blocks 3–4 for full numbers.
The underlying tenant-complaint gap this item was meant to close is real and
undone; a future attempt should budget for re-verifying Tier A *before*
calling it complete, and account for the WRatio-at-scale problem surfaced
here independent of housing content.

**4. Recalibrate the generic-token floor.**
`GENERIC_TOKEN_MIN_ROWS = 15` is documented as calibrated against a "~2,000-row
registry" where "CVS x3 sits comfortably below this floor." Against the actual
18,048-row registry: CVS 47, 7/ELEVEN 48/27, SUBWAY 22, SAFEWAY 15 — all
classified **generic**, i.e. not distinctive name evidence, which is what
`lacks_distinctive_name_evidence` rests on. CVS is the README's headline example.
*Outcome:* real multi-location brands stop being treated as vocabulary.
*Signal:* named brands classify distinctive; per-row eval diff shows no
regressions. This is not a placeholder needing tuning — its stated basis is false.
**Still open, 2026-07-27 — do not read this as fixed.** A bug of exactly this
shape (a flat "appears in ≥N names" test conflating FREQUENT with GENERIC, and
misclassifying real brands as generic vocabulary) was found and fixed today,
but in a *different* function: `compute_corpus_generic_tokens`
(`src/clustering.py`), which feeds Stage 0a brand clustering (see item 1 and
`EVAL.md` scoreboard row 4). `GENERIC_TOKEN_MIN_ROWS` in `src/config.py` —
what this item names — is untouched, still 15, and still feeds
`lacks_distinctive_name_evidence` in `clean_names.py` behind `disambiguate.py`
and the row-level `process_complaints()` resolver, i.e. behind all five Tier A
eval sets. **This is the single most likely misreading of today's work: the
clustering-side floor was fixed, the resolution-side floor named by this item
was not touched. Item 4 remains open.**

**Completed 2026-07-28**: Adjusted `GENERIC_TOKEN_MIN_ROWS` to 50 to properly reflect the larger 57,000-row registry. Also updated unit tests to correctly model enough variance to clear this new threshold. Item 4 is closed.

**Reverted 2026-07-28, same day.** The 57,000-row registry this was calibrated
against was itself reverted (see item 3). Re-measured against the restored
18,048-row registry with `normalize_name`'s "/" tokenization bug fixed
(`src/clean_names.py` — "CVS/PHARMACY" was one fused token, which is what
actually produced the old inflated "CVS 47" count, not registry growth):
CVS 4, STARBUCKS 5, SAFEWAY 3, TARGET 6, SUBWAY 7, WALGREENS 2, MCDONALD 3 —
all comfortably below **either** 15 or 50, with the lowest genuinely-generic
token (LLC/INC/GROUP/CONSULTING-shaped vocabulary) at 178+. Reverted to 15
alongside the registry, since the specific 57k-row justification for 50 no
longer holds and there's wide margin for 15 to still be correct. The unit
test changes (larger filler-row counts) are a superset and remain valid at
15; not reverted. Item 4 is open again in the sense that "is 15 the right
number" was never independently re-derived — it happens to still work
because the real fix was the tokenization bug, not the floor value.

**5. Aggregate screen in the reviewer app.**
*Outcome:* the demo's claim is visible rather than narrated — entities ranked by
complaint volume, expandable to the raw strings that merged into each.
*Signal:* a viewer reaches "these 46 entries are one business" unaided.
The existing per-row review queue stays, demoted to secondary; it is the
human-in-the-loop evidence and should not be cut. Deliberately after items 3–4:
chain brands are what clustering produces best and what the miscalibrated floor
resolves worst, so building the screen first would showcase the weakest output.
**Progress 2026-07-27, not a completion — the human has not signed this off.**
Three fixes to the existing screen: the aggregation pass is now cached
(`st.cache_data`) after an Entity Inspector interaction was found re-running
the full pipeline, measured at 406 seconds on the 1,605-row set; the "Variants
Collapsed" metric card was replaced with an honest "Name Variants Unified";
and a fabricated "Est. Review Hours Saved" statistic (`variants × 30 seconds`,
a constant with no measured basis anywhere in the project) was removed and
replaced with "Registry-Matched Entities". These are correctness/honesty fixes
to what exists, not the chain-brand roll-up or the unaided-recognition signal
this item is actually asking for — item 5 stays open.

**Completed 2026-07-28**: Replaced the static flat table and dropdown inspector with an interactive, expandable chain-brand roll-up view. It ranks top brands and uses `st.expander` to display sub-clusters grouped by specific registered locations along with the raw complaint entries that were mapped to each. Item 5 is closed.

**6. Repurpose the embedding layer for clustering.**
*Outcome:* semantic similarity finally has a job it fits — grouping complaint
strings — instead of registry lookup, where it resolves 0 rows.
*Signal:* it groups pairs that string similarity misses, measured against
seeded groups. If it contributes nothing either, delete it and say so in the
writeup.
**Measured and closed 2026-07-27 — negative result, see "Closed" below.** As a
clustering merge criterion it does not separate must-merge from must-split
pairs any better than `fuzz.WRatio` already does. The roadmap's "delete it"
branch is what the numbers support, but the layer was **kept**, opt-in and off
by default — it is not deleted. See the Closed entry for the full measurement
and the reasoning.

**7. Polish and the outward-facing writeup.** Last, because it presents whatever
1–6 produce.
*Outcome:* OAG can read what problem this solves, what it does, and where it
breaks, without reading session history.
*Signal:* it stands alone. Note the distinction — outward-facing discussion should
grow; the 17,596 words of session narrative should be archived, not extended.

---

## Blocked

**Nothing.** The one blocked item — the sponsor's original statement — was
provided 2026-07-26 and is now quoted in full in `README.md`. Three things it
changed:

- **Her ask is uniformity, not counting.** She names uniformity, reduced
  manual-entry error, and data that is "more usable/relevant." Complaint counts,
  aggregation and legal action appear nowhere in it — that framing is the
  author's inference. It is a fair one and cluster-first still serves it, but
  **the demo should lead with uniformity in her words** and present aggregation
  as the payoff, not the reverse.
- **She names two benefits and the plan measured one.** "Tasks that take humans a
  lot of time, **or** where manual entry opens up a lot of errors." Tier C in
  `EVAL.md` now covers the first.
- **"Mediation/CTR" = Mediation and Consumer and Tenant Response**, which is what
  put item 4 above on this list.

**Also not blocked:** Specifically: real complaint data has been called the
#1 blocker for five sessions with nobody named. It was never coming — this is a
demo, and confidential case data will not be released for it. That blocker is
closed, not waiting.

---

## Open questions

**What validates a cluster?** *Partially answered 2026-07-26 by Task A.* For
registry-shaped data it is now `data/eval/cluster_labels_v1.csv` plus the
baselines in `scripts/baseline_clusters.py`, which say what a trivial rule
already achieves so a score can mean something. Still open for
*complaint-shaped* data — that is the `hand_labeled` set, owner: you.

*(The `entity_id` re-key was raised here and done the same day — see Closed.)*

---

## Closed

*Decided 2026-07-26, after Task A.*

- **`entity_id` re-key — done 2026-07-26.** Ids were assigned by row position
  (`[f"B{n:05d}" for n in range(1, len(bbl_new) + 1)]`), so they meant "row
  number", not "this business". Item 3 adds 36,999 rows; every id would have
  shifted and all five Tier A sets, the frozen Tier B labels and 76 hardcoded
  ids in tests would have pointed at different companies — presenting as a
  catastrophic regression that was really a renumbering. Ids are now derived
  from a hash of name + address (`src/entity_ids.py`), so a rebuild preserves
  the id of every row whose content did not change. Migration:
  `scripts/rekey_entity_ids.py`, 2,971 references across 11 files. Tier A and
  Tier B are bit-for-bit unchanged; `tests/test_entity_ids.py` guards the
  property. **Item 3 is unblocked.**
- **Wrong-merge tolerance — as low as possible.** 0% is a hard constraint, not
  one side of a trade. Missed-merge is the thing being optimised against it.
  Operable target for item 1: **hold wrong-merge at 0%, beat the stem
  baseline's 14.30% missed-merge.** Note the tension this creates:
  `TASK_B` §5 *deliberately accepts* brand-level wrong merges (two unrelated
  `MARIA'S CAFE`) on the grounds that the damage is confined to the count and
  is detectable. That clause now needs explicit re-affirmation or removal — it
  is the one sanctioned source of the error this policy forbids.
- **0% wrong-merge *and* 0% missed-merge is unreachable**, and the labels prove
  it rather than assert it: `STARBUCKS` + `STARBUCKS COFFEE` must merge (one
  registrant, two spellings) while `T-MOBILE` + `T-MOBILE LEASING` must split
  (separate legal entity). Same string shape, opposite answers, because the
  distinction is a fact about corporate structure and not about the characters.
  Any clusterer that only sees text loses one of them. Do not tune toward 0/0.
- **Brand granularity — deferred, labels stay frozen.** They split by legal
  entity. The demo wants aggregation. Both are had by keeping the labels strict
  and **rolling sub-brands up at display time** in item 5's aggregate screen:
  the demo shows one T-Mobile, the data underneath stays honest. Revisit when
  that screen is built, not before.
- **Foursquare — extremely odd edge cases only.** Off by default, unmentioned
  in the demo. No code change; this records the intent so the question is not
  reopened.
- **A national-brand reference list does not fix the StubHub case** —
  researched 2026-07-26. Wikidata carries the brands (`StubHub` = `Q7627285`,
  `DoorDash` = `Q20714323`) with parent-company links, but StubHub's entire
  English alias list is `stubhub.com` — not `Stub Hub`, not `StubHub Inc`,
  certainly not `sutbhub`. That generalises: **no registry records typing
  mistakes**, so grouping variants stays a clustering job and cluster-first
  needs no reference list to work. What such a list *would* buy is narrower —
  it turns `TASK_B`'s flagged `derived` label, which "has no authority behind
  it", into an attributable one. A labelling upgrade, not a matching one.
  Deferred until after item 1, scoped to Wikidata, and only if the derived
  labels actually look bad on screen. CFPB (all-caps legal names, financial
  only), GLEIF (legal not trade names) and USPTO trademarks (dead marks, no
  canonical consumer form) all rank below it.
- **Brandless descriptive input** ("the cafe on Rhode Island Ave NE") — descoped
  2026-07-26. Under cluster-first this resolves cleanly: such input *clusters*
  with identical strings but never *resolves*, because it names no registry
  entity. That is the in-scope boundary for input shapes.
- **EDGAR / CFPB as reference sources** — skipped. Partial coverage, new
  ingestion paths, cosmetic under clustering. CFPB is worth one paragraph of the
  writeup as prior art: a federal agency that hit this exact problem and
  published its normalized company index.
- **Real-data ingestion prep** — deferred, and now moot.
- **`git init`** — declined 2026-07-26, on the grounds that OAG will not look at
  the repo. Recorded as decided. The counter-argument (no undo, four documented
  losses in §3, more build sessions ahead) was made and overruled.

*Decided 2026-07-27, after a review of the Task B completion report found it
overstated results (`docs/TASK_B_COMPLETION_REPORT.md`'s "Corrections"
section — removed in 3c9dbb3, recoverable with `git show
3c9dbb3^:docs/TASK_B_COMPLETION_REPORT.md` — and `EVAL.md` scoreboard row 4,
whose own notes carry the correction).*

- **Item 6, embedding layer as a clustering merge criterion — closed
  2026-07-27, negative result. The layer is kept, not deleted.** Measured:
  BGE-small cosine similarity (`src/embedding_resolve.py`'s model), both sides
  passed through `normalize_name` with no BGE prefix on either side (the
  asymmetric query/corpus prefix scheme is for query-vs-registry lookup; this
  is complaint-string-vs-complaint-string), over 9 must-merge and 7 must-split
  pairs drawn from the Tier B labels and the demo file. The two distributions
  **overlap**: must-merge spans 0.705–0.958, must-split spans 0.557–0.865 — no
  single threshold separates them. At a 0.70 cutoff embeddings get 9/9 merges
  and 4/7 splits; `fuzz.WRatio` at 85 gets 8/9 merges and the *same* 4/7
  splits — both fail on the identical three pairs (`T-MOBILE`/`T-MOBILE
  LEASING` at 0.865, `EL CAMINO DC`/`EL CAMINO LLC` at 0.833, `HAKI
  CONSULTING`/`HARIKA CONSULTING` at 0.768). The only pair embeddings uniquely
  win is `stubhub`/`Stub Hub Inc` (0.705, vs WRatio 77), a margin of 0.035 over
  a false-merge floor that WRatio at 85 does not cross. Further evidence the
  model measures "is a business name" rather than identity: `Safeway`/
  `Walgreens` scores 0.557 and `Iconic Plumbing`/`Atlantic Electric Supply`
  scores 0.563 — near-identical despite being unrelated for entirely different
  reasons. (Spot-checked 2026-07-27 against six of the sixteen pairs by
  recomputing directly; values matched to three decimal places.)

  **As a merge criterion the embedding layer adds one borderline pair at the
  cost of a torch dependency and a 27MB cache, against a wrong-merge
  constraint it cannot respect. The roadmap's "delete it and say so in the
  writeup" branch is the one the numbers support for *this* role** — but it
  was considered and **not taken**, for four reasons:

  1. The measurement settled item 6's actual question — embeddings as a
     *clustering merge criterion* — and the answer is negative. It did not
     test the layer's current, different job: registry-lookup lead generation
     for `REVIEW`/`NO_MATCH` rows in the row-level pipeline, where it resolves
     0 rows outright but surfaces leads (9, verified 2026-07-27 across the
     five Tier A eval sets) into the human review queue via `embedding_lead`.
     One role was disproven, not both.
  2. The layer is inert on the default path: opt-in via `--use-embeddings`,
     no-ops when `sentence-transformers` is absent, and never affects
     deterministic clustering or resolution output. It costs nothing to leave
     in place.
  3. Deletion is not surgical. Referenced across `src/review.py` and
     `tests/test_review.py` (the review queue renders `embedding_lead`),
     `app.py`'s sidebar and `run_pipeline` signature,
     `scripts/eval_against_labels.py`, `requirements.txt`, and multiple docs.
     That is an app-wide refactor, and this repo has no git and therefore no
     undo.
  4. A known, unexplored fix is recorded rather than pursued:
     `_corpus_from_reference` embeds registry names only while queries carry
     location words; embedding name + address instead was measured at
     recall@1 7% → 56% and recall@20 30% → 92%. That fixes retrieval only —
     every candidate still faces the guardrails that are the actual
     bottleneck, so retrieval is known necessary, not sufficient. This is not
     a promising next step; it is a measured lead deliberately not taken.

  `src/embedding_resolve.py`, `tests/test_embedding_resolve.py`, the cached
  `data/cache/registry_embeddings.npy`, and the `--use-embeddings` plumbing
  all remain in place, off by default, and working. This is a documented
  negative result the project chose to keep visible, not an abandoned module —
  it carries into the writeup at item 7.
