# Implementation options — Salesforce-shaped intake and governed results

**Written:** 2026-09-12  
**Status:** code-ready options derived from the public-form evidence and the
current repository; no option is marked complete here  
**Upstream scope:** `PRE_ROADMAP_SALESFORCE_INTEGRATION.md`  
**Unknowns held separately:** `OAG_IT_DISCOVERY_QUESTIONS.md`  
**Status authority:** `EVAL.md`

## 1. Findings from the current code

The existing pipeline already has most of the matching behavior a Salesforce
integration needs. The missing work sits at the boundary around it.

1. `process_complaints()` requires exactly `entered_business_name` and
   `entered_address`. It preserves every input column and adds resolution
   columns, but it has no structured-address adapter or source-field map.
2. `is_out_of_district()` infers jurisdiction from address text. Its safety net
   applies only when a row is already unresolved, because a resolved
   out-of-district case has not been measured. The public form supplies a
   separate, explicit jurisdiction answer that should not be folded silently
   into this parser.
3. `process_complaints_clustered()` groups all rows before registry resolution.
   A non-DC respondent must remain in brand clustering so national-business
   counts still work, while being excluded from DC registry attachment and
   location spot checks.
4. The reviewer's stable key prefers `complaint_id`. Duplicate complaint IDs
   get positional suffixes. This protects rows in one file, but a Salesforce
   integration needs a stable respondent-level key that survives row reordering.
5. The app and batch cleaner export the full input alongside generated fields.
   That behavior is useful for local review, but it is too broad for an
   integration boundary because an upstream export may contain consumer PII,
   narrative or other fields the matcher does not need.
6. `apply_decisions()` already keeps machine output beside the human result and
   records reviewer identity and time. A Salesforce envelope can reuse that
   semantics instead of inventing a second review model.

These findings favor a thin intake and export layer around the current matcher.
They do not support a Salesforce client inside `src/pipeline.py` or a rewrite of
the matching logic in Apex.

## 2. Recommended dependency order

```mermaid
flowchart LR
    A[I1 Stable respondent identity] --> B[I2 Structured intake adapter]
    B --> C[I3 Explicit coverage routing]
    C --> D[I4 Allowlisted result envelope]
    D --> E[I5 Controlled CSV pilot]
    E --> F[I6 Salesforce batch client]
    F --> G[I7 Native staff review surface]
```

I1 through I4 can be designed and tested without OAG's internal schema. I5
needs an approved field map and de-identified sample. I6 and I7 need the
answers in the OAG IT discovery packet.

## 3. I1 — stable respondent identity

**Purpose.** Keep review decisions and later writebacks attached to the correct
respondent when one complaint names several businesses or an export changes row
order.

**Proposed behavior.** Accept an optional `respondent_id`. `review.row_key()`
prefers a nonblank `respondent_id`, then retains the existing `complaint_id` and
positional fallbacks. A new validator rejects duplicate nonblank respondent IDs
before processing. The complaint ID remains available for grouping; it is no
longer forced to serve two different identities.

**Likely files.**

- `src/review.py`: key precedence and duplicate-respondent validation.
- `app.py`: show a blocking input error for duplicate respondent IDs; retain the
  existing warning for repeated complaint IDs when no respondent key exists.
- `scripts/clean_batch.py`: validate the key before a long batch starts.
- `tests/test_review.py`, `tests/test_app.py`, `tests/test_clean_batch.py`.

**Acceptance tests.**

- Two respondents under one complaint retain different stable keys.
- Reordering the rows does not change keys when respondent IDs are present.
- A duplicate respondent ID fails before any decision file or batch output is
  written.
- Files without respondent IDs behave exactly as they do now.

**Risk.** A Salesforce child-record ID is globally unique; an office-created
ordinal may not be. The adapter should permit a composite
`complaint_id:respondent_id` only when the field map declares that scope.

## 4. I2 — mapping-driven structured intake adapter

**Purpose.** Transform a respondent-only Salesforce export into the pipeline's
two required columns without embedding guessed OAG API names in code.

**Proposed module.** Add `src/intake.py` with a small immutable field-map type
and pure functions:

```python
@dataclass(frozen=True)
class RespondentFieldMap:
    complaint_id: str
    respondent_id: str
    business_name: str
    business_located_in_dc: str
    street: str
    city: str
    state: str
    postal_code: str
    country: str
    complaint_category: str | None = None
    source_updated_at: str | None = None

def adapt_respondents(source: pd.DataFrame, fields: RespondentFieldMap) -> pd.DataFrame:
    ...
```

The implementation should copy only declared fields into a new frame. It should
preserve filed business components, add `entered_business_name`, compose
`entered_address` from nonblank business-address components, and normalize the
DC-location answer into a separate nullable boolean. It should never inspect
consumer-name, home-address, narrative, certification or attachment columns.

The composed address remains source-shaped text for the existing parser. The
adapter should join components deterministically and avoid pre-normalizing away
their filed values.

**Likely files.**

- New `src/intake.py` and `tests/test_intake.py`.
- Later, `app.py` and `scripts/clean_batch.py` call the adapter only when the
  operator supplies an approved mapping. Their current two-column input remains
  supported.
- A standard-library JSON mapping file can configure a pilot. No package is
  needed. The mapping belongs under `docs/` or another non-data configuration
  path until OAG supplies real API names.

**Acceptance tests.**

- An API-shaped fixture maps correctly without any hard-coded source label.
- A blank business address produces a blank `entered_address` and still
  processes normally.
- Consumer and case-content columns are absent from the adapted frame.
- A populated home address cannot fill a blank business address.
- A source column named like a generated output field is rejected rather than
  silently overwritten.
- Missing required mapped fields fail with all missing names in one message.
- Input order and source values remain unchanged.

**Efficiency.** Adapt the frame once with vectorized column selection and row
composition. Do not parse addresses or scan the registry in the adapter.

## 5. I3 — explicit coverage routing

**Purpose.** Use the public form's DC-location answer without confusing it with
confidence or discarding national-brand counting.

**Proposed state.** Add `coverage_status` as an independent output. It describes
whether the DC reference can answer the row; `confidence` continues to describe
the matcher result.

Initial states:

| State | Meaning | Registry resolution | Brand clustering |
|---|---|---|---|
| `DC_REFERENCE_ELIGIBLE` | explicit Yes, or no explicit answer and no contrary jurisdiction evidence | allowed | included |
| `OUTSIDE_DC_REFERENCE` | explicit No | blocked | included |
| `JURISDICTION_CONFLICT` | explicit Yes but the business address clearly parses outside DC | blocked pending review | included |
| `INSUFFICIENT_LOCATION` | location answer absent and business address gives no jurisdiction | current conservative behavior | included |
| `RESIDENTIAL_REVIEW` | separate property-first evidence is available | no automatic storefront substitution | included |

The names can change before implementation; the distinctions should not.

**Critical clustered-path rule.** An `OUTSIDE_DC_REFERENCE` row still belongs in
Stage 0a brand clustering. StubHub, DoorDash and other national businesses are
the reason clustering does not depend on DC-registry coverage. The row must be
excluded only when a location sub-cluster is resolved against the registry.
It must also be excluded from spot checks, or its deliberate lack of an entity
could demote an eligible sibling's location sub-cluster.

**Proposed implementation.** Keep the existing `is_out_of_district()` parser
unchanged. Add a tri-state parser for the explicit source answer and one
coverage classifier. In `process_complaints()`, coverage-ineligible rows bypass
fuzzy matching, address leads and reviewer suggestions and receive no entity
identifier. In `process_complaints_clustered()`, all rows enter brand clustering;
only eligible members can supply a location representative or spot check. The
formatter restores excluded members with their brand/sub-cluster labels and an
empty registry result.

The contradiction policy is the one part worth confirming with OAG before
shipping. The safe default above sends an explicit-Yes/out-of-district-address
row to review without attaching a DC entity. An explicit No is unambiguous about
reference coverage and can be implemented independently.

**Likely files.**

- New `src/coverage.py`, or the small classifier in `src/intake.py` if it stays
  independent of matching internals.
- `src/pipeline.py`: early row-level bypass and eligible-member selection in the
  clustered path.
- `app.py` and `scripts/clean_batch.py`: retain and display the status.
- `src/review.py`: explain `JURISDICTION_CONFLICT`; do not put
  `OUTSIDE_DC_REFERENCE` into a candidate-selection queue.
- `tests/test_pipeline.py`, `tests/test_review.py`, `tests/test_clean_batch.py`.

**Acceptance tests.**

- Explicit No plus an exact DC registry name and address never receives an
  entity, candidate or co-location lead.
- That same row still shares a brand cluster with spelling variants of the same
  national business.
- An excluded member does not become a sub-cluster representative and does not
  cause a disagreement demotion for an eligible member.
- Explicit Yes with an ordinary DC address preserves current behavior.
- With the new column absent, every Tier A row remains identical per row.
- All values other than the explicitly supported booleans fail closed to
  unknown; strings are never interpreted through Python truthiness.
- A clear explicit-answer/address conflict reaches review with both source
  values visible and no asserted entity.

**Measurement beyond Tier A.** Add a temporary, non-governed diagnostic fixture
outside protected paths for development, then seek explicit owner authorization
before creating any production-shaped or governed evaluation data under
`data/`. Report decisions separately for explicit Yes, No, blank and conflict.

## 6. I4 — allowlisted integration result envelope

**Purpose.** Produce a safe writeback file without returning every field from an
upstream complaint export.

**Proposed module.** Add `src/integration_export.py` with a pure builder that
takes the adapted identifiers, pipeline result, optional reviewed result, and
explicit run metadata. It returns only an allowlisted schema.

```python
def build_integration_results(
    result: pd.DataFrame,
    *,
    run_id: str,
    pipeline_version: str,
    reference_version: str,
) -> pd.DataFrame:
    ...
```

The builder should emit respondent and complaint keys, source update time,
coverage status, machine result, human result when present, and provenance. It
should not emit names, addresses or contact fields unless the approved OAG
writeback mapping requires them. The local reviewer can continue offering its
full audit CSV; the integration envelope is a separate narrow product.

The pipeline uses `entity_id` for an accepted machine match and
`suggested_entity_id` for a candidate withheld by a safety net. The envelope
must preserve that distinction. A single ambiguous “suggested ID” field would
erase whether the machine asserted or withheld the candidate.

**Proposed idempotency key.** Derive a stable external key from the source
system, respondent ID, source-update marker, pipeline version and reference
version. Keep `run_id` separately for operations. Re-running the same input
with the same versions then upserts the same suggestion; reprocessing changed
source data or a new model/reference version creates an auditable successor.

**Likely files.**

- New `src/integration_export.py` and `tests/test_integration_export.py`.
- `scripts/clean_batch.py`: optional narrow export after an approved field map
  exists. Do not change the existing local cleaned/review-queue files silently.

**Acceptance tests.**

- Consumer PII, narrative, certification and arbitrary extra columns cannot
  leak into the envelope.
- Row count and stable respondent keys match the adapted input one for one.
- Machine-assigned and machine-withheld entities remain distinguishable.
- Identical source/version inputs produce identical idempotency keys across
  runs; a changed source timestamp or version changes the key.
- Unreviewed rows do not masquerade as human-approved rows.
- Empty and reordered inputs produce stable, schema-correct output.

## 7. I5 — controlled CSV pilot runner

This increment wires I1 through I4 into one explicit command after OAG supplies
the field map. A possible interface is:

```text
python -m scripts.clean_salesforce_export \
  --input <approved export> \
  --field-map <approved JSON mapping> \
  --outdir <approved destination> \
  --run-id <operator supplied ID>
```

The command should validate the header and identifiers before loading the
registry or creating output files. It should print counts by coverage status and
confidence, never one blended score. It should produce a narrow integration
result plus a separate local review queue.

This repository's standing instructions require permission before writing under
`data/` or `output/`. A real pilot must therefore name an approved source and
destination before it runs.

**Exit tests.** A synthetic, non-client fixture proves the command end to end.
The OAG pilot then checks record-key round trips, PII exclusion, reviewer
interpretability and per-row correctness on an authorized de-identified sample.

## 8. I6 — Salesforce batch client, after IT discovery

Three feasible deployment shapes remain open:

| Shape | Best fit | Cost and constraint |
|---|---|---|
| OAG-managed CSV exchange | First pilot and environments with strict network controls | Manual or scheduled transfer; easiest rollback and inspection. |
| External Python worker using Salesforce Bulk/REST APIs | Scheduled historical and delta runs | Needs an External Client App, dedicated integration user, secret handling, retries and monitoring. |
| Salesforce-initiated callout to a private service | Later interactive staff workflow | Needs an OAG-hosted endpoint, Named Credential, Apex boundary and latency/error design. |

The Python worker is the likely batch target if OAG permits it. Keep its client
outside the matcher, in a module such as `src/salesforce_client.py`. The client
should handle authentication, query, upsert, pagination, retry and reconciliation;
it should know nothing about fuzzy matching. Conversely, the matcher should know
nothing about OAuth or Salesforce objects.

No client should be built before IT answers object API names, permitted auth,
automation side effects, sandbox availability, volume and retention. Mocking an
invented schema would create code whose apparent completeness hides the only
details that decide whether writeback is safe.

## 9. I7 — native staff review, after workflow discovery

The staff surface can be a Lightning Web Component, Flow screen or existing
managed-package extension. It should show filed respondent values, coverage,
machine-assigned or withheld candidate, reason, alternates, and residential
role/source evidence. Actions map to the existing review semantics: accept,
choose another candidate, dismiss, or retain the filed value.

The first Salesforce UI should read and write governed suggestion records. It
should not invoke the matcher synchronously unless the batch workflow proves too
slow for staff needs. That keeps matching latency and service availability out
of the case page while the review model is still being learned.

## 10. Recommended next build

| Increment | Relative size | Main risk | External dependency |
|---|---|---|---|
| I1 stable identity | Small | changing resumability for old files | None |
| I2 intake adapter | Medium | leaking or substituting the wrong address domain | None for the generic layer; OAG mapping needed to configure it |
| I3 coverage routing | Medium to large | damaging cluster counts or eligible sibling resolution | OAG confirmation only for the contradiction policy |
| I4 result envelope | Medium | exporting excess source data or erasing result semantics | OAG destination map needed before configuration |
| I5 CSV pilot runner | Medium | operational file and reconciliation errors | Approved mapping, sample and file locations |
| I6 Salesforce client | Large | authentication, automation side effects and partial writeback | IT architecture, sandbox and credentials |
| I7 native review UI | Large | fitting the wrong staff workflow | Staff page and permission decisions |

Build I1 first and I2 second, as separate commits. The field-map abstraction
must stay generic, and the stable-key change must remain backward-compatible.
Together they add the data boundary without changing matching decisions. Each
commit should run the full gate and record a zero-row Tier A diff.

Build I3 alone. Its explicit-No branch changes behavior and touches the
clustered path, so it deserves its own before/after evaluation and commit. The
first diagnostic must prove that brand clusters remain intact while registry
attachments disappear only where coverage excludes them.

Build I4 alone after I3 stabilizes. It is a security boundary and should be
reviewed by enumerating every exported column, not by checking only that desired
columns exist.

Then stop until OAG supplies the first seven discovery answers. At that point
I5 can use real API names and record relationships without committing to live
Salesforce access.
