# Roadmap — OAG Entity Cleaner

> **Superseded plan (2026-09-24):** the work order now lives in docs/09_24_26CompleteAssessment.md §8; the content below is historical.

Decided 2026-07-26. Supersedes the scope assumptions in `docs/archive/AUTOPSY_2026-07-26.md` §5,
and with it the eight `HANDOFF_*.md` files. Those, and the rest of
`docs/archive/`, were deleted from the working tree in 3c9dbb3 once they were
superseded — git is their archive: `git show 3c9dbb3^:docs/archive/HANDOFF.md`,
or `git show 3c9dbb3^ --stat` for the full list. `docs/archive/AUTOPSY_2026-07-26.md` quotes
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
- **Most of the rest was already done, covered better here, or since dropped**
  — §1.2 (housing) and §5.2 (threshold calibration) were items 3 and 4, both
  **dropped 2026-08-15 as out of scope** (see below); §4.2 (clustering
  validation set) by `data/eval/cluster_labels_v1.csv` and the Open question
  below it. Do not revive §1.2 or §5.2 from the deleted file — the decision
  against them is newer than it is.

Two items in it were real, unstarted, and are not covered elsewhere; they are
worth reviving *as ideas*, from the git history above rather than from memory:
**a CI gate that runs the Tier A suite** (`EVAL.md` Rule 1 mandates the
evaluation every build session, but nothing enforces it — there is no
`.github/`), and **a single tuning guide for the six `src/config.py`
thresholds** that are still marked "placeholders pending empirical tuning".

**Note, 2026-08-27 — both items above are stale as written.** `.github/`
does exist: `.github/workflows/eval.yml` (added 2026-08-24) defines a CI job
over the four counted Tier A suites. It never fires, though — this repo has
no git remote — so the gate that actually enforces Rule 1 is the local
`.githooks/pre-push`, which reproduces `595 passed` and enforces the Tier A
target of `201/201` before allowing a push (`docs/CODEMAP.md`, `AGENTS.md`).
The current tree reproduces `595 passed`; scoreboard row 41's indexed
challenger gate earned C122 under its corrected blank/`REVIEW` target, so the
implementation is again **201/201** and the hook passes. On the second item,
`src/config.py`'s docstring (STATUS 2026-08-15) already retired the
"placeholders pending empirical tuning" framing: with the registry frozen at
18,048 rows the measured margins are wide and the values are documented as
settled. A tuning guide would only be worth writing if the registry is ever
rebuilt. Left in place rather than deleted, per house style.

**Correction, 2026-09-12.** The `595 passed` figure two paragraphs up is stale
by 87 tests. `.githooks/pre-push`'s `PYTEST_BASELINE` is **682**, raised across
rows 62/64/65/66 and the `f5c3938` merge; **MEASURED** this session on the
current tree (`682 passed, 58 warnings`). Tier A is still 201/201 as stated.
Left in place above per house style rather than rewritten.

**Correction, 2026-09-16.** The two `595 passed` claims in the 2026-08-27 note
and the superseding `682 passed` correction are now stale. The live
`.githooks/pre-push` floor is **803**: 595 trails it by 208 tests, and 682
trails it by 121. **MEASURED** this session on the current tree (`803 passed,
62 warnings`). Tier A remains 201/201. The older figures remain above as the
dated audit trail.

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

**Signal measured 2026-08-15 — `scripts/eval_path_agreement.py`, first time this
was run.** It had been a stated acceptance signal with no recorded result either
way since 2026-07-26. **249/251 rows agree (99%)**, per set: 45/45, 44/45, 20/21,
90/90, 50/50. Confidence agrees on the same 249.

Both disagreements run the same way — the clustered path *loses* a row the row
path resolved correctly, demoting a HIGH to REVIEW with no `entity_id`
(`C105` "the Starbucks near GWU", `C319` "Trader Joe's"). Neither is a wrong
merge, and the representative's answer survives in `suggested_entity_id`, so
a reviewer still sees it. One root cause, and it is worth fixing rather than
tolerating:

> Stage 0b keys a sub-cluster by a standardized address, and rows whose own
> address is **unusable** get filed under a sibling's key. `C133`'s address is
> "Massachusetts Ave NE or H St NE" and `C317`'s is "701 Monroe St or 1914 14th
> St NW" — disjunctive, which `disambiguate_by_address` explicitly refuses;
> `C318`'s is blank. Each landed in the sub-cluster keyed by the *one* sibling
> with a clean address, then failed to resolve on its own, tripping the
> spot-check disagreement guard — which blanks `entity_id` for **every** member,
> including the row that was right.

So the guard is behaving as designed; the defect is upstream, in what Stage 0b
is willing to put in one sub-cluster. A row with no parseable address of its own
is not evidence about a location and should not join a location sub-cluster on a
sibling's key. (Second-order, same two cases: the brand key absorbed a
descriptor — `BRAND_STARBUCKS NEAR UNION STATION` also holds "the Starbucks near
GWU", two different locations.)

*Verdict:* the signal passes as stated — 99% agreement, zero wrong merges, and
the 1% is conservative in the safe direction. It is **not** clean, and the cause
above is a live open defect, not a rounding error.

**Fixed 2026-08-15 — `EVAL.md` scoreboard row 14 (TASK_CLUSTER-1).** Stage 0b's
`len(distinct_loc_keys) == 1` branch — the one that attached a brand's
address-less rows to its sole known location's sub-cluster — is deleted;
address-less rows now always pool into `UNKNOWN`, the same treatment every
brand with zero or two-plus known locations already got. That row of no
location evidence can no longer sit in a sibling's address-keyed sub-cluster
and trip the spot-check disagreement guard against it. Path agreement is now
**251/251 (100%)**, both known disagreements (`C105`/`C133`,
`C317`/`C318`/`C319`) resolved correctly, zero wrong merges, and Tier B's four
brand-tier metrics unchanged by construction (Stage 0a runs entirely before
this change's step). Full numbers, the row-level diff, and the two rejected
"fix the spot check instead" alternatives are in
`docs/tasks/TASK_CLUSTER1_blank_address_subcluster.md`. The sub-cluster
admission rule is no longer an open follow-up.

**3. ~~Rebuild the registry with rental housing included.~~ DROPPED 2026-08-15.**

**Out of scope. Not deferred, not blocked, not waiting on a fix — dropped.**
Numbering is kept so the many cross-references to "item 3" still resolve; do
not renumber items 4–7. Nothing anywhere should gate on this item. If you find
a doc that still does, that doc is stale — fix it.

The item was: `scripts/build_reference_from_bbl.py` excludes `Housing:
Residential` (31,820) and `Housing: Transient` (5,179) — 36,999 rows, 54% of
all active DC business licenses, against the 18,048 kept — so tenant
complaints cannot resolve at all.

Why it is dropped, in the order the reasons actually weigh:

1. **This is a demo, and the item's own signal is unmeasurable inside it.** The
   stated signal was "a tenant complaint naming a building resolves to a
   licensed rental entity." There are no tenant complaints. Real complaint data
   was never coming (see "Also not blocked" below) and the synthetic sets are
   storefront-shaped. The item could be *built* and never *shown to work*.
2. **It was tried and it regressed the thing that does work.** Landed and
   reverted the same day, 2026-07-28: Tier A fell 44/45, 45/45, 21/21, 84/90,
   46/50 → 29/45, 25/45, 14/21, 60/90, 32/50.
3. **The matching blocker is closed; the scope decision is not.** Against
   current `main`, the 42,318-row registry with housing (built by
   `scripts/diagnose_housing_pool.py`) scores Tier A 200/200 with 0 rows
   moved (scoreboard row 153). Two fixes produced that: word statistics and
   the generic-word pin read storefront rows only, and address
   disambiguation ignores a candidate whose only shared word is the entered
   street. The July "WRatio ranking" diagnosis does not reproduce; the July
   pool also carried ~16,000 duplicate rows from a builder defect since fixed.
   `docs/research/LARGE_POOL_MATCHING.md` holds the per-row causes. What
   remains is D7: the owner ruled on 2026-10-07 that housing and storefronts
   are shown side by side, not merged, and Tier A holds no tenant-shaped rows
   to show that a merged registry serves tenants.
4. **The trade is bad.** It regresses measured, demonstrable behavior to add a
   capability the demo cannot demonstrate.

**What is lost, and it must be said out loud rather than quietly dropped:**
CTR is Consumer and *Tenant* Response. The tenant half of the sponsor's named
audience is filtered out of the registry, so tenant complaints do not resolve
and will not. This is now a **stated limitation of the demo, not a gap being
worked** — item 7's writeup is required to name it in those terms. Presenting
this tool to OAG without saying so would misrepresent its coverage.

Consequences: item 4 is dropped too (below). `GENERIC_TOKEN_MIN_ROWS` stays 15,
guarded by `tests/test_config_claims.py`. Reopen only on an explicit scope change
from the project owner. If it is reopened, the matcher is ready (reason 3);
the open questions are D7 and a tenant-shaped label set. Full numbers for the attempt: `EVAL.md` scoreboard blocks
3–4 and row 6.

**Note, 2026-09-01 — separate residential lane.** This decision still stands:
the storefront registry is not being rebuilt with rental licenses and the
mixed-registry fuzzy matcher is not being revived. A separate, reviewer-only
property-first lane now reads a locally generated BBL relationship export,
then displays party records at the identified property for an explicit human
selection. It preserves the party role, source, source record, validity fields,
and retrieval time; it does not automatically resolve a complaint or collapse
shell entities. This reopens residential *research support*, not item 3's
dropped mixed-registry approach. See
`docs/archive/tasks/TASK_RESIDENTIAL1_property_first_research_card.md`.

*One unrelated finding worth keeping from the revert:* it cleaned up ~16,033
exact-duplicate rows caused by a real defect in `build_reference_from_bbl.py`'s
incremental-merge design — it reads the *current* file as a base and only ever
adds, so any re-run risks re-adding rows already present. That defect is
independent of housing and is still there.

**Correction, 2026-09-16.** Commit `bb6dc9d` fixed that incremental-merge
defect on 2026-09-05. The builder now deduplicates incoming BBL rows against
the B-prefixed rows already in the kept reference, which makes a second run
idempotent, and records those skips separately as
`skipped_existing_b_duplicates`. The duplicate finding above remains part of
the historical record; the claim that the defect "is still there" does not.

**4. ~~Recalibrate the generic-token floor.~~ DROPPED 2026-08-15.**

**`GENERIC_TOKEN_MIN_ROWS` stays 15. There is no calibration question left at
this registry size.** Dropped as a direct consequence of item 3 — read the two
together.

This item existed on the premise that the constant's documented basis was
false: against the 18,048-row registry it recorded CVS 47, 7/ELEVEN 48/27,
SUBWAY 22, SAFEWAY 15 — real brands landing above a floor of 15 and therefore
classified as generic vocabulary, which is what `lacks_distinctive_name_evidence`
rests on. **That premise turned out to be an artifact of a different bug.**
`normalize_name` was not splitting on "/", so "CVS/PHARMACY" counted as one
fused token; the inflated counts came from the tokenizer, not from registry
size. Re-measured 2026-07-28 against the restored registry with that bug fixed:

| | doc-frequency |
|---|---:|
| CVS | 4 |
| STARBUCKS | 5 |
| SAFEWAY | 3 |
| TARGET | 6 |
| SUBWAY | 7 |
| WALGREENS | 2 |
| MCDONALD | 3 |
| **floor** | **15** |
| lowest genuinely-generic token (LLC/INC/GROUP/CONSULTING-shaped) | 178+ |

Real brands sit at 2–7. Genuine vocabulary starts at 178. The floor sits at 15,
with roughly 2x margin below and 12x above — nothing is near the boundary, so
moving it would change no classification. "Is 15 exactly right" is not a
question this registry can answer or needs to.

The one thing that would reopen it was a change in registry size — which was
item 3, now dropped. **With no registry change coming, the trigger is gone.**
Reopen only if the registry is rebuilt, and then re-derive from measured
doc-frequencies rather than from this table.

*Historical note, since it caused a real misreading once:* an identically-shaped
bug (a flat "appears in ≥N names" test conflating FREQUENT with GENERIC) was
found and fixed 2026-07-27 in `compute_corpus_generic_tokens`
(`src/clustering.py`), which feeds Stage 0a brand clustering. That is a
*different* constant in a *different* function. `GENERIC_TOKEN_MIN_ROWS` in
`src/config.py` — what this item named — feeds `lacks_distinctive_name_evidence`
behind the row-level resolver. Do not read either one's history as the other's.
A brief attempt to set this floor to 50 (2026-07-28, calibrated against the
57k-row registry) was reverted with that registry the same day; the unit-test
changes from it were a superset and remain valid at 15.

**5. Aggregate screen in the reviewer app.**
*Outcome:* the demo's claim is visible rather than narrated — entities ranked by
complaint volume, expandable to the raw strings that merged into each.
*Signal:* a viewer reaches "these 46 entries are one business" unaided.
The existing per-row review queue stays, demoted to secondary; it is the
human-in-the-loop evidence and should not be cut. ~~Deliberately after items
3–4:~~ *that sequencing constraint is void* — items 3 and 4 are dropped, and the
"miscalibrated floor" it rested on was an artifact of the "/" tokenization bug
(see item 4). Item 5 closed 2026-07-28 regardless; this line is kept only so the
ordering rationale is not read as still binding.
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

**Correction, 2026-09-16.** Commit `2c82436` deliberately removed this screen
on 2026-09-01; `EVAL.md` row 51 records the removal of 263 lines comprising
`Entity Aggregation (Demo)`, `Batch summary`, the dashboard-only
`cached_process_complaints_clustered` helper, and both sidebar toggles. The app
now has three modes: `Review a batch`, `Look up one business`, and
`Clean a large file`. Item 5 is therefore **open again**. Reopening it records
a product decision, not a bug: row 51 removed the screen deliberately.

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

**Is `_STREET_NAME_MATCH_THRESHOLD = 85` safe where it sits?** *Raised
2026-08-24 by RESOLVE-6.* **Answered 2026-09-04 — the constant stays at 85, and
it is now instrumented.** It sits one point below a **56-pair ordinal collision
cliff** spanning **3,692 registry rows**, and all 56 pairs score the identical
85.7 — so a one-point move in either direction flips the whole class at once,
not a row at a time. Neither tier would report it: Tier A holds one such row,
Tier B fires none.

Two things reopened the question after RESOLVE-6 closed it. `C122`'s label was
corrected to blank/`REVIEW` on 2026-08-27, so the frozen row RESOLVE-6 declined
to disturb was no longer frozen; and RR1's 19,936 rental registrations put
**28.7%** of the incoming population on a numbered street against the
registry's 24.5%, raising exposure to the collision class exactly as the work
moved toward housing.

`scripts/diagnose_ordinal_guard.py` (read-only, added by the re-measurement)
applies RESOLVE-6's own candidate fix by monkeypatch and reports the
neighbouring behaviour this entry used to call unknown. The guard converts
**291 of 300** correct resolutions into `REVIEW`. On the landlord shape — the
300 true entities removed from the reference, reproducing a residential
complaint's absent answer — it appears to cut wrong assertions 41 → 6, but the
control refutes that: the same rows with the address left **verbatim**, no
collision available, assert **47** wrong entities. The collision produces fewer
wrong assertions than no collision at all, so the apparent gain is generic
suppression of resolution rather than a fix.

So 85 is load-bearing, measured on a population that exercises it, and
**tuned** — its neighbour is worse in both directions and a probe now exists to
re-ask the question cheaply. What the re-measurement did surface is narrower
and genuinely open: `C122`'s outcome is contingent on one registry row
(`B304c8dad0426`), and shipped code asserts the old wrong answer again if that
row is dropped. Full numbers:
`docs/tasks/closed/TASK_RESOLVE6_ordinal_collision_REMEASUREMENT_2026-09-04.md`.

**Should `C122`'s label stand?** **Decided 2026-08-27: no.** The owner
authorized blank / `REVIEW`; `EVAL.md` Block 6 and scoreboard row 40 record the
protected edit and its deliberately red post-label baseline. The detailed
decision is `docs/tasks/TASK_C122_governance_decision.md`.

The old label expected `Trader Joe's 25th NE` @ `1101 25th St NE` to resolve
to `B251170df4f17` (`EAJ 1309 5TH STREET LLC.` @ `1309 5TH ST NE`) at
`MEDIUM` — a different business, house number, and street. The registry also
contains `TRADER JOE'S EAST INC.` at `1101 25TH ST NW`, agreeing on the name,
number, and street while conflicting on quadrant. That evidence supports
ambiguity and REVIEW, not the unrelated 5th Street entity.

This is the **mirror image of the `C028` relabel** (scoreboard row 20): that
correction made a failing row pass, while this correction intentionally makes a
passing row fail. On identical code, current Tier A moves **201/201 → 200/201**
under the corrected target. The benchmark must describe desired safe behavior,
not preserve a wrong attribution to keep its score green.

**Resolution, 2026-08-27:** the sentence above records the label-only state at
scoreboard row 40. Row 41 subsequently earned the corrected C122 target with
the indexed challenger gate, returning the current tree to **201/201** without
reviving either rejected broad fix.

The correction does **not** revive either rejected broad fix (RESOLVE-5 or
RESOLVE-6); both had measured population-level costs beyond C122. A future
resolver fix starts from Block 6 and must earn C122 without moving another
governed row. The denominator is 201 rather than the historical 251 because
Block 5 stopped double-counting the 50 duplicate codex-4 rows.

*(The `entity_id` re-key was raised here and done the same day — see Closed.)*

---

## Closed

*Decided 2026-07-26, after Task A.*

- **`entity_id` re-key — done 2026-07-26.** Ids were assigned by row position
  (`[f"B{n:05d}" for n in range(1, len(bbl_new) + 1)]`), so they meant "row
  number", not "this business". Any registry rebuild that changed the row set
  (item 3 would have added 36,999) shifted every id, so all five Tier A sets,
  the frozen Tier B labels and 76 hardcoded ids in tests would have pointed at
  different companies — presenting as a catastrophic regression that was really
  a renumbering. Ids are now derived from a hash of name + address
  (`src/entity_ids.py`), so a rebuild preserves the id of every row whose
  content did not change. Migration: `scripts/rekey_entity_ids.py`, 2,971
  references across 11 files. Tier A and Tier B are bit-for-bit unchanged;
  `tests/test_entity_ids.py` guards the property. *(This entry used to end
  "Item 3 is unblocked." Item 3 is now dropped — the re-key stands on its own
  merits and is not scaffolding for it.)*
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

- **RESOLVE-5, the wrong-quadrant house-number defect — closed 2026-08-24,
  negative result. Reverted, not shipped.** The defect is real: an entered
  address with a wrong quadrant can resolve to a *different* business on the
  right-quadrant street, because the house number is discarded and only street
  agreement is used, and MEDIUM still writes an `entity_id`. It was implemented
  twice and reverted both times.

  1. **The briefed discriminator was measured on the wrong population.** The
     brief claimed name `WRatio ≥ 85` separates Tier A 16/16 from the wrong
     assertions 0/8; that measurement covered only the `address_alternates`
     sets. Against all five Tier A sets it cost three rows — `C010`, `C122`,
     `C138`. `C122` (`Trader Joe's 25th NE`) scores **44**, below six of the
     eight known wrong assertions, so no threshold orders the two populations.
     `token_set_ratio`, `partial_ratio`, numeric distance (`2200`/`2201` must
     stay, `609`/`604` must move) and `resolution_notes` were each measured and
     each fail the same way. Four signals refuted.
  2. **A threshold-free co-location test reached 250/251** — "is a better-named
     business registered at the number actually entered, ignoring the
     quadrant?" — recovering `C010` and `C138`. It stopped on `C122`, which is
     frozen **twice**: the `eval_dirty_cases_2` label and
     `test_legitimate_fuzzy_matches_unaffected_by_unaccounted_token_guard`.
     Rule 2 puts that decision with the project owner, and the owner declined
     it on 2026-08-24.

  **What settled it was the cost/benefit, not the blocker.** The original
  probe had been lost; rebuilding it as `scripts/diagnose_quadrant_flip.py`
  (300 rows, seed 20260823, N↔S flip) showed **only 1 row in 300 is this
  defect**. Three of the five baseline wrong assertions are *registry
  duplicates* — `WALGREENS #15953`, `Eddings Consulting Firm LLC` and
  `Farmworker Justice` each carry a second, quadrant-less registry row — which
  is **item 3's `build_reference_from_bbl.py` incremental-merge defect, not
  this one.** A fourth is the same brand at a different location. Fixing this
  would have bought one row in three hundred at the cost of one frozen Tier A
  row and one frozen regression test.

  The code is preserved unmerged on branch `archive/resolve-5-colocation`. `src/` was
  never modified on the working branch and Tier A is verified at **251/251**.
  Full measurement, both refuted discriminators and the C122 analysis are in
  `docs/tasks/closed/TASK_RESOLVE5_wrong_quadrant_house_number.md`.

  **One thing found on the way out became its own task:** `C122` resolves
  across two different streets — `1101 25TH ST` and `1309 5TH ST` — because
  `fuzz.ratio("25TH", "5TH")` is **85.7**, just over
  `_STREET_NAME_MATCH_THRESHOLD = 85`. That is a short-ordinal-street collision
  in the street matcher, unrelated to quadrants. It was investigated the same
  day as **RESOLVE-6** and closed — see the next entry.

- **RESOLVE-6, the ordinal-street collision in the street matcher — closed
  2026-08-24, negative result, no `src/` change.** `address_consistency_check`
  compares street names with `fuzz.ratio` against
  `_STREET_NAME_MATCH_THRESHOLD = 85` (`src/disambiguate.py:579`). Every short
  ordinal collides with its teen counterpart and with every longer ordinal
  ending in the same digit at exactly **85.7** — one point over. Across the
  registry's 62 distinct ordinal street names that is **56 colliding pairs**,
  which is why `1101 25TH ST NE` and `1309 5TH ST NE` read as the same street.

  A fix was scoped and reviewed: when both streets are well-formed ordinals,
  require exact equality instead of consulting the ratio. It is correctly
  placed and **provably disjoint from RESOLVE-2's OCR-ordinal repair** — that
  repair fires only when the entered street is *absent* from `suffix_index`,
  and a well-formed ordinal is always present — so `2lst` and `Sth` stay
  untouched. The reasoning was sound; the population was never checked.

  **The measurement inverted it.** `scripts/diagnose_ordinal_collision.py`
  (new, read-only) swapped the ordinal on 300 rows drawn from the **3,692
  registry rows sitting on a colliding ordinal street**, feeding the exact
  registered name back:

  | outcome | rows | |
  |---|---:|---|
  | returned the **same, correct** entity anyway | **295** | 98.3% |
  | held at `REVIEW` | 5 | 1.7% |
  | asserted a **different** entity | **0** | **0.0%** |

  **Zero wrong-entity assertions in 300 trials.** The collision is absorbing
  street typos, not causing misresolutions, and `street_name_mismatch` nulls
  the `entity_id` — so the fix would have converted 295 correct resolutions
  into `REVIEW` to repair none. The probe feeds the exact registered name, so
  295/300 is an upper bound on the helpful behaviour: the direction is not in
  doubt, the magnitude is.

  **Neither tier could have caught this, which is the transferable part.**
  Tier A holds exactly one row on a real ordinal collision — `C122`, already
  frozen twice — and Tier B is 93% `registry_derived`, so no collision fires
  there at all: **zero occurrences, not zero exposure.** A return to 251/251
  after this change would have read as a safety signal and meant nothing. The
  same blindness stopped RESOLVE-5 one task earlier, so the rule it argues for
  is now explicit: *a fix must be measured on a population that can actually
  exercise it, and a flat eval is not evidence until the eval is shown to
  contain the phenomenon.* Brief and independent measurement:
  `docs/tasks/closed/TASK_RESOLVE6_ordinal_street_collision.md` and
  `docs/tasks/closed/TASK_RESOLVE6_ordinal_collision_MEASUREMENT.md`.
