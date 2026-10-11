# Approved mapping against the expired table: the 6 skipped entries

Status: diagnosed, not fixed. No change to `src/`, `scripts/` or `data/`.
Tags: MEASURED, INHERITED, INFERRED. Run on the 2026-10-10 checkout:
active registry 18,965 rows, expired registry (expired plus lapsed DSLBD)
19,956 rows, mapping 50 rows.

## Result

All six skipped entries are active merges whose ids live only in the active
registry, so the expired load can never apply them. Loading the mapping against
the expired table is an accident of a default argument, and it changes no
decision. The active load skips nothing.

## The six

MEASURED (`validate_entries` over each registry). The mapping holds 50 rows:
44 `retired` (skipped silently by design) and 6 `active`, all `merge`. The
warning names exactly the six active rows, because the loader treats a retired
row as quiet and every other failure as noisy.

| source | canonical | name | street in the registry |
|---|---|---|---|
| BL800626000001 | BL800626000001 | MCND Transport LLC. | 1231 MARION BARRY AVE SE |
| BL800126801927 | BL800626000001 | MCND Transport LLC | 1231 GOOD HOPE RD SE |
| BL70100306 | BL70100309 | CVS/PHARMACY #2104 | 5013 CONNECTICUT AVE NW |
| BL70100309 | BL70100309 | CVS #2104 | 5013 CONNECTICUT AVE NW |
| BL70101483 | BL70101483 | CVS#1338 | 661 PENNSYLVANIA AVE SE |
| BL910121804319 | BL70101483 | CVS/pharmacy #1338 | 661 PENNSYLVANIA AVE SE |

The loader reports the canonical id as the failing one for all six, because it
tests the canonical id first; the source id is missing from the expired table
too, so each pair fails twice.

## Why each is absent

- MEASURED: none of the six ids appears in the expired table (0 of 6), and all
  six appear in the active registry (6 of 6). No MCND row exists in the expired
  table at all.
- MEASURED: against the active registry the same validation returns an empty
  problem list for every active row. The ids are therefore current licence-keyed
  ids, so the licence re-key (`scripts/rekey_to_licence_ids.py`) did not strand
  them. The stale-id hypothesis is refuted.
- MEASURED: the mapping holds no entry whose id is in the expired table. The
  table was authored against the active registry, from CVS and MCND duplicate
  rows that are both live BBL licences.
- INFERRED, not tested: an expired storefront and its active duplicate would
  not both carry a live licence, so the duplicate-row shape the mapping fixes is
  an active-registry shape. The 44 retired rows were not checked against the
  expired table, since a retired row never applies.

## Is loading the mapping against the expired table intended?

INHERITED from the code, checked against history: no. Before commit 61e2c18,
`search_expired` called `process_complaints(frame, expired_df)` and took the
default, which loads `DEFAULT_MAPPING_PATH` against whatever registry it is
given (`git show 61e2c18^:src/expired_lane.py`, line 97). That commit
preserved the behaviour when it added explicit index reuse and put the mapping
file into the cache key. No document in `ARCHITECTURE.md`, `expired_lane.py` or
the mapping loader says the expired lane should consult the mapping. INFERRED
that the load was never a decision.

## Consequence for resolution

The mapping acts in one place, `_resolve_tied_via_approved_mapping`
(`src/disambiguate.py:1220`). It resolves an address tie only when every tied
candidate id is a key of the mapping. Tied candidates come from the table being
searched, so an id absent from the expired table can never be a candidate there.

- MEASURED: 285 complaints (the four Tier A suites plus `api_test_cases.csv`;
  `eval_stress_cases_v1_150.csv` uses other column names and was skipped)
  through the expired table give identical entity id and confidence in three
  settings: default load (0 entries applied), an explicit empty mapping, and the
  six active entries injected. 0 differences in each comparison.
- MEASURED, for contrast: the same 285 against the active registry change on 6
  complaints when the mapping is removed (eval_dirty_cases_1 C002, C003, C036,
  C037; eval_dirty_cases_2 C107, C131). The mapping is load-bearing there and
  inert on the expired table. I read the first four as the CVS 5013
  Connecticut and 661 Pennsylvania addresses; I did not inspect C107 and C131.
- No complaint behaves differently. The only observable effect of the skip is
  the `ApprovedMappingLoadWarning`, which names six entries that are healthy.

The warning has a cost beyond noise. `AGENTS.md` says one such warning is
expected in pytest, and a reviewer reading it could take the active mapping to
be broken. INFERRED: that expected warning comes from this expired load; I did
not run pytest to attribute it.

## Does the active load skip anything?

MEASURED: no. `build_reference_indexes(active)` applies all 6 active merges and
emits no `ApprovedMappingLoadWarning`.

## Recommended fix (unapplied)

Make the expired lane not load the mapping, as an explicit choice:

1. Let `build_reference_indexes` accept `mapping_path=None` and return an empty
   `approved_mapping` without reading the file. Have `_prepared_expired` pass
   `None` and drop `DEFAULT_MAPPING_PATH` from its cache key.
2. Pass `approved_mapping={}` through to `process_complaints`, which treats only
   `None` as "load it".
3. Add a test that the expired lane emits no `ApprovedMappingLoadWarning`, and
   that it fails on the current code.

Rejected: filtering absent ids quietly in the loader. That would hide the signal
the warning exists to give when a refresh strands an id on the active registry.

Needs an eval row only if the owner counts it as a `src/` change; the 285-complaint
diff above predicts an empty per-row diff. Not run through `scripts/eval_row.py`.

## Found and not fixed

- `ARCHITECTURE.md` (near line 301) says the loader "disables the whole table
  when any ID is missing". The loader now skips per entry, so that line is stale.
  INHERITED claim, contradicted by `src/entity_group_mapping.py`.
- The two MCND entries pair a Good Hope Rd row with a Marion Barry Ave row,
  though the mapping note says "identical ... address". INFERRED that the tie
  they target would not form on the street strings; MEASURED that none of the
  moved complaints above is an MCND case, so no suite exercises them.

## Reproduce

Scratch scripts only (not committed): `validate_entries` per registry; then
`process_complaints` over the 285 complaints with `approved_mapping` set to the
default, `{}`, and the active mapping, on each registry.
