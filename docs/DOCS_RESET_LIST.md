# Documentation reset: working list

Temporary. Delete this file once the pruning it describes is done. Git keeps
every archived file's history, so "archive" can mean delete.

The target core is `README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `EVAL.md`,
the two provenance files in `data/reference/`, and the per-CSV notes in
`data/synthetic/`. Everything else below is a candidate. Inventory taken
2026-09-24 by a read-only pass over every planning document.

## Move only together with a test change

`tests/test_data_flow_claims.py` reads these files' contents, notably in
`test_the_tenant_limitation_is_quoted_consistently_across_the_documents`
(about line 301). Moving one breaks the suite unless the test changes in the
same commit.

- `docs/FLUENCY.md`: the September 17 presentation script
- `docs/IT_DATA_FLOW.md`: the data-flow disclosure for IT; fold its
  telemetry-off and offline-by-default facts into `ARCHITECTURE.md` first
- `docs/tasks/PLAN_2026-09-11_presentation_runway.md`

## Fold a decision out, then archive

| File | What must survive |
|---|---|
| `ROADMAP.md` | Housing is excluded from the storefront registry, and why; `GENERIC_TOKEN_MIN_ROWS=15` calibration; `_STREET_NAME_MATCH_THRESHOLD=85` sits on a measured cliff; the aggregate screen was removed on purpose. `src/config.py` comments cite it. |
| `docs/tasks/TASK_INSTR1_merge_evidence.md` | The merge-evidence record schema, which `src/clustering.py:40,309` cites as its spec |
| `docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md` | Column mapping by hand; the run-versioning columns. Cited by `src/pipeline.py` and three tests. |
| `docs/tasks/PLAN_SALESFORCE_IMPLEMENTATION_OPTIONS.md` | Superseded by ARCHITECTURE D4; archive |
| `docs/tasks/STRESS_SET_CONFIDENCE_ALGORITHM.md` | The five-stage confidence assignment |
| `docs/tasks/TASK_ROW_REGISTRY_CHALLENGER_DEMOTION.md` | The challenger demotes only; automatic redirection is deliberately not built |
| `docs/tasks/TASK_RESIDENTIAL1_property_first_research_card.md` | Already captured as ARCHITECTURE D7; archive |
| `docs/tasks/TASK_10_path_agreement_decision_2026-09-16.md` | "Do not wire clustering": captured as D1; archive |
| `docs/tasks/OAG_IT_DISCOVERY_QUESTIONS.md` | Open IT questions; merge with the Salesforce admin questions |
| `docs/tasks/TASK_12_closed_business_coverage.md`, `TASK_INTAKE1_glued_name_address_frequency.md` | Open work; list in ARCHITECTURE "Next" or drop |

## Archive outright

Nothing live is lost; outcomes are in `EVAL.md`.

- `AUTOPSY_2026-07-26.md`, `docs/COO_SUMMARY.md`, `docs/CODEMAP.md`, `docs/DEMO_INPUTS.md`
- `docs/prompts/` (generation artifacts)
- `docs/tasks/HANDOFF_*`, `docs/tasks/SEQUENCING_*`, `docs/tasks/closed/`
- `docs/tasks/TASK_11_*` and the 32-file `TASK_11_registry_refresh_2026-09-16_evidence/`
- `docs/tasks/TASK_A_*`, `TASK_B_*`, `TASK_C122_*`, `TASK_CLUSTER1_*`,
  `TASK_DELEGATED_*`, `TASK_DOCDRIFT1_*`, `TASK_MULTITENANT_*`, `TASK_P1_*`,
  `TASK_PARSE1_*`, `TASK_PERF*`, `TASK_RESIDENTIAL2_*`, `TASK_RESOLVE*`,
  `TASK_RR1_*`, `TASK_TENANT1_*`, `TASK_TIERB_*`
- `docs/tasks/ADJUDICATION_*`, `TIERC_ADJUDICATION_PACKET.md`,
  `STRESS_SET_RULINGS_AS_RECEIVED.md`, `STRESS_SET_ROW_REPORT.csv`

## Keep

`docs/DIAGNOSIS_FAILURE_CATALOGUE.md` (the `verify-diagnosis` skill depends on
it), `docs/tasks/STRESS_SET_DECISIONS.md`, and
`docs/PRODUCT_ARCHITECTURE_AUDIT_2026-09-21.md` (the evidence behind
`ARCHITECTURE.md`).
