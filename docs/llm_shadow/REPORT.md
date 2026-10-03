# LLM shortlist picker, shadow run

Model `nvidia/nemotron-3-super-120b-a12b:free`, prompt `v1`. The pass writes llm_* columns only; no pipeline decision changed.

Held-row picks, wrong picks and missed picks are separate numbers. Storefront and housing are never blended.

## Held rows (storefront; every pick is unsupported)

```json
{
  "rows": 76,
  "status": {
    "ok": 56,
    "no_candidates": 20
  },
  "answered": 56,
  "picks": 19,
  "none": 37,
  "pick_rate": 0.339,
  "unsupported_picks": 19,
  "rows_with_expected_entity": 0,
  "triage": {
    "needs_research": 22,
    "ambiguous_branch": 15,
    "likely_accept": 12,
    "not_a_dc_business": 7
  }
}
```

## Positive control (storefront)

```json
{
  "rows": 124,
  "status": {
    "ok": 124
  },
  "answered": 124,
  "expected_on_shortlist": 124,
  "correct_pick": 103,
  "wrong_pick": 0,
  "none": 21,
  "missed_pick": 21,
  "none_expected_not_on_shortlist": 0,
  "triage": {
    "likely_accept": 79,
    "needs_research": 17,
    "ambiguous_branch": 28
  }
}
```

## Housing lane, tenant_cases_v1, by expected_q2_bucket

```json
{
  "correct_useful": {
    "rows": 13,
    "status": {
      "ok": 13
    },
    "picks": 11,
    "none": 2,
    "triage": {
      "likely_accept": 10,
      "ambiguous_party": 3
    },
    "complaints": {
      "T001": "likely_accept",
      "T002": "likely_accept",
      "T003": "likely_accept",
      "T004": "likely_accept",
      "T005": "likely_accept",
      "T006": "ambiguous_party",
      "T007": "ambiguous_party",
      "T008": "ambiguous_party",
      "T009": "likely_accept",
      "T010": "likely_accept",
      "T022": "likely_accept",
      "T023": "likely_accept",
      "T024": "likely_accept"
    }
  },
  "empty_absent": {
    "rows": 2,
    "status": {
      "ok": 1,
      "no_candidates": 1
    },
    "picks": 1,
    "none": 0,
    "triage": {
      "likely_accept": 1
    },
    "complaints": {
      "T011": "likely_accept",
      "T012": "no_candidates"
    }
  },
  "no_locator_supplied": {
    "rows": 1,
    "status": {
      "no_candidates": 1
    },
    "picks": 0,
    "none": 0,
    "triage": {},
    "complaints": {
      "T013": "no_candidates"
    }
  },
  "not_applicable_router_test": {
    "rows": 3,
    "status": {
      "ok": 3
    },
    "picks": 0,
    "none": 3,
    "triage": {
      "needs_research": 2,
      "wrong_property": 1
    },
    "complaints": {
      "T016": "needs_research",
      "T017": "needs_research",
      "T018": "wrong_property"
    }
  },
  "wrong_property": {
    "rows": 1,
    "status": {
      "ok": 1
    },
    "picks": 0,
    "none": 1,
    "triage": {
      "wrong_property": 1
    },
    "complaints": {
      "T014": "wrong_property"
    }
  }
}
```

## Storefront controls inside tenant_cases_v1

```json
{
  "rows": 3,
  "status": {
    "ok": 3
  },
  "answered": 3,
  "expected_on_shortlist": 3,
  "correct_pick": 3,
  "wrong_pick": 0,
  "none": 0,
  "missed_pick": 0,
  "none_expected_not_on_shortlist": 0,
  "triage": {
    "likely_accept": 3
  }
}
```

## Run

```json
{
  "rows_considered": 223,
  "by_section": {
    "tenant": 20,
    "tenant_control": 3,
    "control": 124,
    "held": 76
  },
  "by_lane": {
    "housing": 18,
    "storefront": 205
  },
  "no_candidates": 22,
  "sendable": 201,
  "cached": 65,
  "uncached": 136,
  "uncached_this_run": 136,
  "expected_held_resolved_by_pipeline": 0,
  "tenant_resolved_not_sent": [
    "T015:MEDIUM"
  ],
  "status": {
    "ok": 201,
    "no_candidates": 22
  },
  "max_calls": 200,
  "complete": true
}
```
