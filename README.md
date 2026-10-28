# OAG Consumer Complaint Entity Cleaner

A tool that standardizes the **business names** and **addresses** that consumers
type into the Consumer Protection / Mediation complaint form, so the office's
case data is consistent, searchable, and easier to act on.

> "I think AI is helpful in case management, and making sure there are uniform
> entries — it is very useful in tasks that take humans a lot of time, or where
> manual entry opens up a lot of errors — for mediation/CTR — this is with the
> manual entry of business names or addresses in the complaint form — I'd like
> to use AI to clean up these entries, create uniformity, and make the data we
> have more usable/relevant."
> — project sponsor, OAG Office of Consumer Protection

**Scope clarification.** The sponsor's office name is Consumer *and Tenant*
Response. Residential rental housing remains deliberately excluded from the
19,053-row storefront registry. The revised builder selects housing through
`BUSINESSACTIVITY`; on September's export it excludes 37,007 of 70,429 active
business licences (52.5%). July's shipped subtype filter excluded 36,999 of
68,205 (54.2%).
They stay out of the storefront registry by scope decision (`ROADMAP.md`
item 3, `ARCHITECTURE.md` D7). The matcher no longer blocks that decision:
with housing added, Tier A still scores 200/200
(`scripts/diagnose_housing_pool.py`).

| September measurement | Housing licences | Active Business Licences | Share |
|---|---:|---:|---:|
| September housing exclusion | **37,007** | **70,429** | **52.5%** |

Measured from the 2026-09-16 BBL export using the shared `BUSINESSACTIVITY`
housing rule. Eight blank-activity rows are quarantined separately and remain
in the denominator. The shipped registry now runs on that September data
(19,053 rows, adopted 2026-09-16), and Tier A is 200/200 over a 200-row
frozen set.

The reviewer app now has a separate, **lead-only residential property lane**
when a locally built `data/reference/dc_residential_relationships.csv.gz` is
present. It finds the complaint property first, then displays the BBL
housing-licensee relationship(s) recorded at that property for an explicit
reviewer choice. It does not add housing records to the storefront registry,
search parties globally, or resolve a case automatically. BBL's named party
and contact fields are license evidence — not a claim that the party is the
OTR owner or property manager.

---

## The problem this solves

The same business shows up in the complaint system a dozen different ways —
"CVS," "cvs pharmacy #402," "the CVS on 14th," "C.V.S." Addresses arrive with
missing ZIPs, abbreviations, and typos. Because entries aren't uniform, the
office can't easily see how many complaints target the same business, and staff
lose time reconciling records by hand.

This tool takes a spreadsheet of raw complaint entries and returns the same
spreadsheet with two columns added: a **suggested standardized name/address**
and a **confidence flag** telling you how sure the tool is.

## What it does

- Cleans obvious formatting noise (capitalization, punctuation, extra spaces).
- Matches messy business names against a reference list of registered DC
  businesses using fuzzy string matching.
- Parses and standardizes addresses into a consistent format.
- For entries too ambiguous for automatic matching, two optional fallbacks can
  propose candidates: a **local semantic search** over the registry (free, runs
  on this machine) and the **Foursquare Places API** — an **experimental,
  opt-in debug fallback** that calls an external service. Both are off by
  default, both are capped at `MEDIUM` confidence, and neither can invent a
  business — every ID they return comes from the registry. **The recommended,
  default operating mode is 100% local, offline, and zero-key**; nothing
  leaves this machine unless `--use-foursquare` is explicitly passed.
- Never overwrites the original entry. It **adds suggestions**; a person decides.

## What it deliberately does NOT do

- It does **not** auto-edit case records. Every suggestion is reviewable.
- It does **not** guarantee correctness. Entity matching is inherently
  imperfect; the tool is tuned to flag uncertainty rather than hide it.
- It does **not** run on real complaint data in this version (see Data Handling).
- It is **not** a database or a portal — it processes a spreadsheet and hands
  one back.

## How to read the confidence flags

| Flag | Meaning | Suggested action |
|------|---------|------------------|
| `HIGH` | Strong exact/near-exact match to the registry | Safe to accept in bulk |
| `MEDIUM` | Probable match, minor differences | Quick human glance |
| `REVIEW` | Ambiguous; candidates may be listed as leads | Human decides before use |
| `NO_MATCH` | No confident candidate found | Leave as-is or research manually |

---

## Setup (one time)

1. Install Python 3.10+.
2. In this folder, run: `pip install -r requirements.txt`
3. Place the reference business list at `data/reference/dc_businesses.csv`.
4. *Only if you want the Foursquare fallback:* create a `.env` file containing
   `FOURSQUARE_API_KEY=...`. (Ask [owner] for the office key; never share it.)
   Everything else runs without any key.

### Optional residential reviewer source

The residential lane is available only after building its separate local
relationship export from office-approved DLCP downloads. Run:

```
PYTHONPATH=. .venv/bin/python scripts/build_residential_reference.py \
    --input data/raw/DC_Basic_Business_Licenses.csv \
    --corporate data/raw/DC_Corporate_Registration_Registry.csv
```

`--corporate` is optional; when supplied, it adds only unique exact legal-name
crosswalks to DC corporate file numbers. The generated
`data/reference/dc_residential_relationships.csv.gz` is intentionally ignored
by Git and must be rebuilt from an approved source snapshot. See
`data/reference/RESIDENTIAL_SOURCE.md` for the role and provenance limits.

Addresses resolve to buildings offline, against a local snapshot of DC's
Master Address Repository. Snapshot it, and OTR's owner-of-record extract,
before building:

```
PYTHONPATH=. .venv/bin/python scripts/fetch_layer_snapshot.py mar
PYTHONPATH=. .venv/bin/python scripts/fetch_layer_snapshot.py itspe
PYTHONPATH=. .venv/bin/python scripts/fetch_layer_snapshot.py condorelate
PYTHONPATH=. .venv/bin/python scripts/build_otr_owner_reference.py
```

Each fetch validates the layer and adopts it under `data/raw/snapshots/`. The
residential builders then fill a missing MAR_ID from the adopted MAR snapshot
(`--no-mar` skips this), and the app geocodes a complaint address that has no
exact key.

## Running it

### The reviewer app (start here)

```
PYTHONPATH=. streamlit run app.py
```

Opens in a browser. The tool matches what it can automatically and leaves the
rest for a person, so the app is built around working that review queue:

- **Review a batch** — upload a complaints file, then work through the rows
  needing a decision. They are ordered cheapest-first, so the rows where the
  tool already has a candidate and just needs a yes/no come before the ones
  you have to research. Every held-back match is explained in plain English.
  Decisions are saved as you go and the queue can be picked up later.
  Download a cleaned CSV when you're done.
  The page also groups the file's complaints by brand ("Brand groups": rows
  and distinct locations per brand; the export gains `brand_cluster` and
  `sub_cluster` columns), and lists the brand pairs the merge veto kept apart
  ("Proposed merges held for review"). Approve joins a pair, now and in later
  files; Reject keeps it apart and stops proposing it. Each answer is saved to
  the store with your name. Matching and confidence for each row are unchanged
  by either answer. `scripts/build_brand_merge_review_queue.py` skips pairs
  already decided here or in `approved_brand_merges.csv`.
- **Look up one business** — type a single messy name/address and see what the
  tool makes of it.
- **Batch summary** — how much of a file matched automatically, how big the
  review queue is, and how much of that queue arrives with something concrete
  to go on.

For a residentially routed, unresolved case with a built local residential
source, the review queue instead shows property-scoped party records. The
reviewer explicitly selects a party; the export preserves the selected party
role and source provenance beside the normal final fields.

**What files it reads.** CSV (comma, semicolon, tab or pipe separated),
Excel (.xlsx, .xlsm, .xls, .xlsb, .ods) and JSON. The reader
(`src/intake.py`) finds the header row even below a title, picks the sheet
that holds complaints, and recognizes common headers ("Name of Business",
"Respondent", "Case #", "Street", "Zip" and so on), joining an address split
across columns. Every cell is read as text, so a case number like 00123
keeps its zeros. Placeholders such as "N/A" or "unknown" count as blank, and
rows with neither a name nor an address are skipped; the page says how many.
When it cannot tell which column is which, it asks once, and it remembers
the answer for the next file with the same headers.

Your decisions are added to the cleaned file as `final_name`, `final_address`,
`final_entity_id` and `review_status`. The tool's own columns are left
untouched alongside them, so the export always shows what was suggested next
to what a person concluded.

### The batch pipeline (no UI)

```
PYTHONPATH=. python -m src.pipeline \
    --input data/synthetic/sample_complaints.csv --output output/cleaned.csv
```

Optional fallbacks, both off unless you ask for them:

```
# local semantic search — free, no key, no network
PYTHONPATH=. python -m src.pipeline --input ... --output ... --use-embeddings

# external Foursquare lookup — needs the key sourced into the environment
set -a && source .env && set +a
PYTHONPATH=. python -m src.pipeline --input ... --output ... --use-foursquare
```

The module form (`-m src.pipeline`) and `PYTHONPATH=.` are both required — the
package uses absolute imports, so running the file directly will fail.

Open `output/cleaned.csv` in Excel. The new columns are
`suggested_name`, `suggested_address`, and `confidence`. Sort by `confidence`
to review the `REVIEW` and `NO_MATCH` rows first.

For a large file left running unattended, `scripts/clean_batch.py --input FILE`
writes a cleaned file and a review queue. Add `--store [PATH]` to also register
the batch and its match results in the reviewer's SQLite store (PATH, else
`OAG_STORE_PATH`, else `output/oag.sqlite`). The batch then appears in the
reviewer app, and the Salesforce sync and `export_labelled_pairs` can find it.
Running the same file again reuses the batch rather than adding it twice.
Without the flag the store is never opened.

### Drift report and spot-check queue

`scripts/drift_report.py` reads the store read-only and prints the override
rate for each registry snapshot: the share of reviewed complaints where the
reviewer's entity differs from the one the pipeline proposed, with the same
figure for rows the pipeline auto-accepted. `--spot-check-out FILE.csv` also
writes the day's random sample of undecided auto-accepted rows (`--sample N`,
default 25; `--day YYYY-MM-DD`, default today UTC). The sample is fixed for a
given day. Reviewing a queued row removes it from later queues and counts it in
the override rate. Export the reviewer decisions as labelled pairs with
`scripts/export_labelled_pairs.py --out-dir DIR`.

### Unified search (opt-in trial)

Off by default. Setting `OAG_UNIFIED_SEARCH=1` makes `process_complaints` add
a ranked candidate list that spans the storefront registry and the housing
index, in the `unified_*` columns. Every candidate passes the same address
vetoes whichever lane it came from, and a storefront business and a housing
party in the same building are shown side by side, never merged.

The pass changes a decision in one case only. An unresolved row can name a
nickname from the office name list, and that nickname can point at one
target that clears the vetoes. The row then becomes MEDIUM, never HIGH:

- A storefront business sets `entity_id`, with the note `office_nickname`.
- A housing property or party sets only `suggested_name` and
  `suggested_address`, with the note `office_nickname_housing`.

The intake paralegal maintains the office name list. It lives at
`data/reference/office_names.csv`, with the columns
`nickname, target_type, target_id, target_label, note`. `target_type` is
`entity` (a registry `entity_id`), `property` (a housing key such as
`MAR:1234`) or `party` (a housing `party_id`). A missing file is an empty
list. `tests/fixtures/office_names_example.csv` shows the shape.

To pilot it in the reviewer app, a paralegal starts the app with
`OAG_UNIFIED_SEARCH=1 .venv/bin/python -m streamlit run app.py`. Each row in
"Review a batch" then has a collapsed section, "Other places this could be".
It lists the row's unified candidates (storefront or housing, name, address
and the evidence behind each) and has no buttons, so it cannot record a
decision. To teach the tool the office's own names, copy
`data/reference/office_names.example.csv` to `data/reference/office_names.csv`
and replace the three fake rows with real ones. Until that file exists, the
app logs "no office list found" once and runs without nicknames. Once it
exists, a row that names a listed nickname can become MEDIUM, as described
above; every other decision stays as it was. With the variable unset, the
reviewer app looks exactly as before.

```
OAG_UNIFIED_SEARCH=1 PYTHONPATH=. .venv/bin/python -m src.pipeline --input ... --output ...
PYTHONPATH=. .venv/bin/python scripts/eval_row.py --tier-b --unified-search   # read-only
PYTHONPATH=. .venv/bin/python scripts/measure_unified_search.py [--tier-b]    # off against on
```

### The LLM shortlist picker

An outside model reads a held row's shortlist. It picks one candidate or
answers "none", and it triages the row. A human still decides.

`OAG_LLM_PROVIDER` chooses the model's provider. The default, `openrouter`,
sends the request to a free model on OpenRouter. The value `anthropic` sends
the same request to the Claude API, with `claude-haiku-5-5` as the default
model. Both providers receive the same allowlisted fields and share one cache.
The model id is part of each cache key, so neither provider serves the other's
answers.

In the reviewer app, a row that is not HIGH shows an **Ask AI for a
suggestion** button when the provider's key is set and
`OAG_ALLOW_EXTERNAL_AI=1`. The key alone is not enough, because the launcher
loads `.env` on every start; set the switch only once the office approves
sending complaint-derived fields to an outside model. Nothing is sent until
the reviewer presses it. The answer reads "AI suggests" when the model is
confident and "AI leans toward" when it cannot confirm the branch or party,
with its evidence for and against. It selects no candidate and records
nothing. `docs/llm_shadow/FINDINGS.md` holds the measurements behind it.

The batch pass and the report script below write `llm_*` columns and change
no other column.

The key goes in the environment, never in a file the repo tracks. The app's
launcher, `.claude/run_reviewer.py`, loads it from `.env`:

```
export OAG_ALLOW_EXTERNAL_AI=1              # required for the app's button

# provider: OpenRouter (the default)
export OPENROUTER_API_KEY=...               # required
export OAG_LLM_MODEL=nvidia/nemotron-3-super-120b-a12b:free   # optional; this is the default

# provider: Claude
export OAG_LLM_PROVIDER=anthropic
export ANTHROPIC_API_KEY=...                # required
export OAG_CLAUDE_MODEL=claude-haiku-5-5    # optional; this is the default

# the batch pipeline, storefront rows only
PYTHONPATH=. python -m src.pipeline --input ... --output ... --use-llm-review

# the shadow report: Tier A, the tenant cases, and (optionally) a positive control
PYTHONPATH=. .venv/bin/python scripts/llm_review_shadow.py --dry-run
PYTHONPATH=. .venv/bin/python scripts/llm_review_shadow.py --include-resolved
```

`--dry-run` needs no key and sends nothing. It prints the first request
payloads and the row counts. The report script writes `results.csv`,
`summary.json` and `REPORT.md` to `docs/llm_shadow/`.

OpenRouter's free tier allows 50 requests a day. The pass spends at most `--max-calls`
(default 50) on uncached rows, waits 3.1 seconds between calls, and stops at the
first HTTP 429. Answers are cached in `data/cache/llm_review_cache.json`, so the
same command run on the next day continues where the last one stopped.

Two lanes share the pass. The storefront lane offers the registry candidates
the reviewer app shows. The housing lane offers the parties on file at the
property. Housing candidates come from the `residential_*` columns that
the reviewer app attaches (`src/residential_evidence.py`); the batch pipeline
does not write them, so `--use-llm-review` runs the storefront lane only.
`scripts/llm_review_shadow.py` attaches them with that module's routing step.

### How reviewers respond to the AI

After an AI answer, the reviewer can press Helpful or Wrong. The store keeps
each verdict beside the reviewer's decision. This report reads both and shows
whether the model is drifting, the signal D11 names for reopening.

```
PYTHONPATH=. .venv/bin/python scripts/ai_feedback_report.py
PYTHONPATH=. .venv/bin/python scripts/ai_feedback_report.py --since 2026-10-01 --out reports/ai.md
```

`--store` names the SQLite file; it defaults to `OAG_STORE_PATH`, then
`output/oag.sqlite`. `--since` keeps verdicts and decisions on or after the
date. `--out` writes the Markdown there and a CSV of one row per verdict,
`<name>_rows.csv`, beside it.

The report opens the store read-only and writes nothing to it. It keeps four
measures apart:

- **Verdicts.** Helpful and wrong counts, overall and by lane, triage and
  (model, prompt version).
- **Agreement.** Where the AI picked a candidate, how often the reviewer
  picked the same one, a different one, or found no match. Where the AI
  answered none, how often the reviewer picked something anyway. A wrong pick
  and a missed pick are separate rows.
- **Coverage.** Decisions with a verdict and decisions without one.
- **Pending.** Complaints with a verdict and no decision yet.

Counts come first. A share over fewer than 20 complaints carries "small n".
With no verdicts yet, the report says so and gives the decision count.

### The Salesforce client (mocked only so far)

`src/salesforce_client.py` upserts decided complaints into Salesforce by an
external-ID field that holds the complaint key. `scripts/salesforce_sync.py`
runs it over a batch in the store or an export CSV. A dry run is the default
and makes no network call. It writes the exact requests for an admin to
review:

```
PYTHONPATH=. .venv/bin/python scripts/salesforce_sync.py \
    --mapping config/salesforce_mapping.example.json \
    --batch <batch_id> --report outputs/salesforce_dry_run.json
```

Each record holds the complaint key, the resolution status, the resolved ID
and an evidence ID. A storefront decision resolves to its business registry
ID. A housing decision resolves to the property (D7): its MAR address ID such
as `mar:77271`, else its SSL parcel, else an address key. The address key is
an opaque hash, so for those rows the party record carries the traceable
reference. The party's role and its licence or registry record (for example
`bbl:500523002368`) go in two optional fields when the mapping names them. The
tool's internal party hash is never sent; a housing decision whose property
cannot be found is skipped with a reason. The evidence ID is derived from the
dataset, the batch ID and the row key; the report's `evidence_index` maps it
back. Rows that export
as `pending` are not sent and are counted. Alternatives, history and complaint
text stay in the store.

Every object and field name comes from the mapping file. The names in
`config/salesforce_mapping.example.json` are placeholders, and a live run
refuses a mapping that still carries its `_example` key. Writes are PATCH
upserts on `/services/data/v66.0/sobjects/{Object}/{ExternalIdField}/{key}`, so
re-sending a batch updates the same records. 429, 5xx and no-response failures
retry with backoff; other 4xx answers fail at once. After each write the client
reads the record back, and a field that is missing or different is reported on
its record as possibly blocked by field-level security.

What remains for a live run:

1. The office's Salesforce admin supplies the object and field API names
   (ARCHITECTURE.md, open owner decision 1), the picklist values for the
   status field, and the external-ID field (unique, external ID).
2. An External Client App with the Client Credentials flow, and a run-as
   integration user with field-level security that grants write access to every
   mapped field.
3. `SF_LOGIN_URL` (the My Domain URL), `SF_CLIENT_ID` and `SF_CLIENT_SECRET` in
   the environment of the machine that runs `--live`.
4. A sandbox round-trip: one small batch, sent twice, with the read-back report
   checked for mismatches. The code has only run against a mocked HTTP layer.

### Measuring a change on a batch

The labelled suites cannot show whether a change matters to a real batch.
`scripts/measure_impact.py` runs one complaints file (CSV or XLSX, read through
`src/intake.py`) through the reviewer app's path twice, then reports what moved.
The two runs differ either by git ref or by one environment variable:

```
PYTHONPATH=. .venv/bin/python scripts/measure_impact.py \
    --input batch.xlsx --base 19d0174 --head HEAD
PYTHONPATH=. .venv/bin/python scripts/measure_impact.py \
    --input batch.csv --env OAG_UNIFIED_SEARCH=1
```

A ref comparison builds a detached worktree per ref and removes it afterward,
even after an error. The report counts rows per bucket, confidence and export
status at each end, with a transition matrix for each. It also counts changes to
the suggested entity and to the housing candidates, and lists the most-changed
rows by entered name and address. `impact_report.md` and `impact_changed_rows.csv`
go to `--out-dir`, a new temp directory by default. The tool never writes to
`data/` or `output/`, and runs one pipeline process at a time.

## Data handling (read before using real data)

This version is built and tested **only on synthetic sample data** in
`data/synthetic/`. Real consumer complaint data is confidential and was not used.

**What leaves this machine, and when:**

| Mode | Network traffic |
|------|-----------------|
| Default | **None.** All matching is local. |
| `--use-embeddings` | **None.** The model runs locally; weights are downloaded once at install. |
| `--use-foursquare` | The *business name and address only* — never full complaint records — for rows the tool could not resolve on its own. |
| `--use-llm-review`, or **Ask AI for a suggestion** in the app | The entered business name and address, the reason the row was held, and each candidate's registry name, address and source. Nothing else: not the complainant, not the complaint ID. A housing party that looks like a person is sent as "Individual (name withheld)". |
| `scripts/salesforce_sync.py --live` | Each decided complaint's key, resolution status, resolved registry or party ID, party role and evidence ID, sent to the office's own Salesforce org. No complaint text, no alternatives, no reviewer history. A dry run, the default, sends nothing. |

So the only modes that transmit anything are `--use-foursquare`,
`--use-llm-review`, the app's AI button and a live Salesforce sync, and only
for rows a person or a flag sends. Before this tool touches live records, the office should
confirm: where cleaned files are stored, who may run it, whether outbound
lookups to a third-party API are permissible for complaint-derived fields, and
that the Foursquare, OpenRouter and Anthropic keys are office-approved accounts.

## How it works (for a technical maintainer)

Four layers, cheapest first. Each one only *proposes* candidate registry rows;
the same address and name guardrails make every actual decision, so no layer can
resolve a row the guardrails reject.

1. **Rules + fuzzy matching** (`clean_names.py`, `clean_addresses.py`) handle the
   large majority of entries with `rapidfuzz` and `usaddress` — no AI, fast, free.
   Terse local nicknames ("BP", "CYM") are expanded first via `aliases.py`.
2. **Address-assisted disambiguation** (`disambiguate.py`) resolves ambiguous
   cases deterministically — brand-token overlap, address scoring, reverse-address
   lookup for sub-tenants, and safety nets for quadrant conflicts and generic-word
   false positives.
3. **Optional fallbacks** for whatever is still `REVIEW`/`NO_MATCH`, in this
   order because the first is free and the second is metered:
   - `embedding_resolve.py` (`--use-embeddings`) ranks the registry by *meaning*
     using a local `bge-small-en-v1.5` model, catching businesses recorded under
     differently-worded names ("drugstore" → "PHARMACY"). Local, free, no key.
   - `api_resolve.py` (`--use-foursquare`) is an **experimental, opt-in debug
     fallback** that asks the Foursquare Places API. External and
     rate-limited (200 calls/day on the free tier); not part of the
     recommended default (local, offline, zero-key) operating mode.

   Both cap their results at `MEDIUM` and surface anything weaker as a lead.
4. **Human review** owns the final call on anything flagged `REVIEW`/`NO_MATCH`.
   `review.py` + `app.py` are that step: they group queued rows by the kind of
   decision each needs, order them so the cheapest come first, and record what
   the reviewer concluded. When a safety net vetoes a match, the rejected
   entity is kept in `suggested_entity_id` with the reason in
   `resolution_notes`, so a veto reaches the reviewer as a yes/no on a named
   business rather than as a dead end.

This ordering keeps cost and error rates low and keeps a person accountable for
the record. Measured results for every change live in `EVAL.md`'s scoreboard.

## Work ahead

The next steps live in `docs/09_24_26CompleteAssessment.md` §8. It lists the
eight planned steps, their dependencies, current code, deliverables, and
acceptance tests.

## Maintainer

Built by Divyam Sharma. Questions: [email]. Handoff notes in `docs/`.