# OAG Entity Cleaner — data flow for IT

The demo reads complaint entries and proposes consistent business names and
addresses. A reviewer can record a decision and download the result. The tool
has no case-management writeback integration. Its default matching runs on the
Python host against local reference files; it needs no external matching API.

```mermaid
flowchart LR
    A[Complaint CSV or single entry] --> B[Python host: local matching]
    R[Local storefront registry] --> B
    B --> C[Suggestions, confidence and reasons]
    H[Local residential references] --> D[Property-scoped reviewer leads]
    C --> D
    D --> E[Human review]
    E --> F[Downloaded CSV with final fields]
    E --> G[Local decision JSON]
    C --> O[CLI CSV output]
```

| Boundary | What crosses it or remains there |
|---|---|
| Input | Batch CSVs contain `entered_business_name` and `entered_address`; original columns travel with the output. The app also supports a single-entry lookup. Uploading a CSV sends its full contents to the Streamlit host, including any extra columns. |
| Local references | The storefront matcher reads `data/reference/dc_businesses.csv` and an approved entity-group mapping. The residential reviewer separately loads available `dc_residential_relationships.csv.gz` and `dc_rentregistry_relationships.csv.gz` files from `data/reference/`. These are locally prepared public-government reference snapshots, not live registry queries. |
| Processing | The app holds uploaded bytes and results in its Streamlit cache/session state. The pipeline copies input columns and adds suggested names, addresses, identifiers, confidence and reasons. Existing input columns that collide with generated output names are not a preservation guarantee. |
| Review storage | Decisions persist on the host in `output/review_decisions/<source-name>.json`, including reviewer information and selected values. Each decision write updates that file through a temporary file and replacement. Resuming a batch reads this store. |
| Output | The app offers a CSV download with machine suggestions plus `final_name`, `final_address`, `final_entity_id` and `review_status`. Residential selections also retain role and source provenance. The pipeline CLI writes a CSV at the operator's `--output` path; operators must choose a path distinct from the input. |

**Residential coverage.** The revised storefront builder excludes 37,007 housing
licences from September's 70,429 active Business Licences (52.5%).
The separate residential
lane finds a property and presents recorded party relationships for review.
Those relationships are leads, not an automatic finding of responsibility or
proof of ownership or common control.

| September measurement | Housing licences | Active Business Licences | Share |
|---|---:|---:|---:|
| September housing exclusion | **37,007** | **70,429** | **52.5%** |

Measured from the 2026-09-16 BBL export using the shared `BUSINESSACTIVITY`
housing rule. Eight blank-activity rows are quarantined separately and remain
in the denominator. The shipped registry now runs on that September data
(19,053 rows, adopted 2026-09-16), and Tier A is 200/200 over a 200-row
frozen set.

**External contacts.** Default matching makes no third-party lookup. The CLI's
optional `--use-foursquare` fallback sends an unresolved business name and address
to `places-api.foursquare.com`, authenticated with an API key. It stores responses
in `data/cache/foursquare_cache.json` and logs names, addresses and lookup outcomes
in `output/api_log.csv`. The optional `--use-embeddings` fallback runs inference
locally but model loading can require a model download; its registry vectors,
IDs and fingerprint persist under `data/cache/registry_embeddings*`. Both flags
are off by default, and the reviewer app calls neither fallback.

**Deployment boundary.** A browser and Python host on different machines exchange
uploads and results over their connection. “Local matching” therefore does not
mean “no network traffic” in a hosted deployment. This page describes application
code, not a packet-capture audit: model downloads, server exposure and transport
controls still need deployment verification. Streamlit's own usage reporting is
settled in the repository rather than left to its collecting default --
`.streamlit/config.toml` sets `gatherUsageStats = false`, and
`tests/test_data_flow_claims.py` fails if that file and this sentence ever stop
agreeing. A deployment can still override it, which is a hosting decision to
verify rather than an application one.

Before live complaint use, IT must assign a system owner and decide hosting,
access, transport protection, retention/deletion, backups and permitted outbound
services. The current evaluation uses synthetic complaints; it does not establish
production readiness or staff time savings.

*Code basis: `app.py` (`run_pipeline`, `review_batch`, decision/download
paths), `src/pipeline.py`, `src/review.py::DecisionStore`,
`src/residential_sources.py`, `src/api_resolve.py`, `src/embedding_resolve.py`
and `.streamlit/config.toml`. Reference scope: `README.md`. This is a code-reviewed
data-flow draft and deployment traffic was not exercised. The residential UI was
exercised against the real reference snapshots on 2026-09-13 through
`tests/test_app.py`.*
