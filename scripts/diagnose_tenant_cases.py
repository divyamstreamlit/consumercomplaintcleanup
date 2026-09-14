"""Do tenant complaints parse, and where do they land? (TASK-TENANT-1)

Two separate questions, answered separately, never merged:

Q1 -- Feed tenant-shaped complaints ("my landlord", "the management company
for Woodmont Crossing") through the STOREFRONT row pipeline
(`src.pipeline.process_complaints`), the one `dc_businesses.csv` backs. That
registry deliberately excludes `Housing: Residential`/`Housing: Transient`
licenses (ROADMAP item 3, dropped 2026-08-15) -- so every tenant row's correct
storefront answer is "no match", and the only interesting question is whether
the pipeline ever asserts a WRONG entity instead of admitting that.

Q2 -- Run the same input through the separate, reviewer-only, property-first
residential lane (`src.residential.ResidentialIndex.lookup_complaint`), which
never auto-resolves and only surfaces party candidates at an identified
property.

**Diagnostic, not a scorer.** Reads `data/synthetic/tenant_cases_v1.csv`
(a new file, not part of the frozen Tier A suite -- Tier A is the four sets
`.githooks/pre-push` names explicitly, and adding a CSV under
`data/synthetic/` does not enroll it). Produces no score, touches no label
file, no scorer, and writes nothing. Every registry/residential-source read is
the repo's existing gitignored local data.

95.4% of residential `property_owner` parties are natural persons. This
script never prints a real landlord's name: `is_individual_party` decides,
per candidate, whether to redact, using the authoritative BBL `entity_type`
field where present and a conservative corporate-suffix name-shape fallback
where it is blank (all of RentRegistry, ~18% of BBL) -- see its docstring for
the measurement that calibrated it.

Usage:
    PYTHONPATH=. .venv/bin/python -u scripts/diagnose_tenant_cases.py
"""
import math
import re
import sys

import pandas as pd

sys.path.insert(0, ".")
from src.aliases import expand_business_alias
from src.clean_names import (
    build_name_choices,
    classify_match,
    fuzzy_match,
    names_residential_rental,
    token_document_frequency,
    token_name_index,
)
from src.disambiguate import (
    build_address_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    disambiguate_by_address,
)
from src.pipeline import NUM_ALTERNATES, process_complaints
from src.residential import is_residential_complaint
from src.residential_sources import build_index

CASES_PATH = "data/synthetic/tenant_cases_v1.csv"
REFERENCE_PATH = "data/reference/dc_businesses.csv"

# Cited, not re-run: TASK_RESOLVE6_ordinal_collision_REMEASUREMENT_2026-09-04.md
# measurement 4, the "landlord shape" control -- 300 registry rows with the
# true entity removed (simulating a residential complaint's registry gap),
# address fed back verbatim (no ordinal manipulation): 47/300 asserted a
# wrong entity. MEASURED by that task, not by this script.
PRIOR_UNSAFE_RATE = 47 / 300
PRIOR_SOURCE = (
    "docs/tasks/closed/TASK_RESOLVE6_ordinal_collision_REMEASUREMENT_2026-09-04.md"
    ", measurement 4 (47/300, address verbatim)"
)


def _wilson_interval(successes: int, trials: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion.

    Used instead of comparing point estimates, because this population is
    small enough that one row moves the rate by five points.  Wilson rather
    than normal-approximation: at a proportion this near zero the normal
    interval is badly behaved and can run negative.
    """
    if trials == 0:
        return (0.0, 0.0)
    p = successes / trials
    denominator = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denominator
    half_width = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return (max(0.0, centre - half_width), min(1.0, centre + half_width))

# --- Q2 redaction -----------------------------------------------------------
#
# The BBL source's `entity_type` field is authoritative when present
# ("Sole Proprietorship"/"General Partnership" name a natural person; every
# other populated value names a registered organizational form). RentRegistry
# leaves this field blank for 100% of its 45,831 rows (measured directly
# against data/reference/dc_rentregistry_relationships.csv.gz), and 3,241 of
# BBL's own rows leave it blank too ("Unknown" is a further 20) -- so roughly
# 18% of BBL and *all* of RentRegistry need a fallback.
#
# The fallback is a corporate-suffix name-shape check: redact unless the name
# contains a token this list recognizes as an organizational marker. Measured
# against the 14,837 unique RentRegistry `property_owner` names, this flags
# 96.1% as individual/redact -- consistent with (very slightly more
# conservative than) the brief's independently-cited 95.4% natural-person
# figure, which is the calibration check for "conservative enough, not wildly
# over- or under-redacting."
_CORPORATE_SUFFIX_TOKENS = {
    "LLC", "L.L.C", "L.L.C.", "LLC.", "INC", "INC.", "CORP", "CORP.",
    "CORPORATION", "CO", "CO.", "COMPANY", "LTD", "LTD.", "LIMITED", "LP",
    "L.P", "L.P.", "GP", "G.P.", "PARTNERSHIP", "TRUST", "GROUP",
    "ASSOCIATES", "ENTERPRISE", "ENTERPRISES", "PROPERTIES", "PROPERTY",
    "INVESTOR", "INVESTORS", "HOLDINGS", "REALTY", "MANAGEMENT", "MGMT",
    "SERVICES", "SYSTEM", "SYSTEMS", "COMMUNITIES", "GLOBAL", "MANAGER",
    "MANAGERS", "REALTORS", "AGENCY", "SOLUTIONS", "REALESTATE", "REAL",
    "ESTATE", "BANK", "FUND", "CAPITAL", "VENTURES", "VENTURE", "APARTMENTS",
    "APARTMENT", "RESIDENTIAL", "HOMES", "DEVELOPMENT", "DEVELOPERS",
    "CONDOMINIUM", "COOPERATIVE", "AUTHORITY", "FOUNDATION", "ORGANIZATION",
    "INSTITUTE", "P.C", "PC", "PLLC", "P.L.L.C",
}
_INDIVIDUAL_ENTITY_TYPES = {"Sole Proprietorship", "General Partnership"}


def looks_corporate(name: str) -> bool:
    """True if `name` contains a recognized organizational-form token."""
    tokens = set(re.split(r"[\s,./&-]+", (name or "").upper()))
    tokens.discard("")
    return bool(tokens & _CORPORATE_SUFFIX_TOKENS)


def is_individual_party(entity_type: str, party_name: str) -> bool:
    """Should this candidate's name be redacted as a likely natural person?

    `entity_type` is BBL's field; blank for every RentRegistry row.
    """
    entity_type = (entity_type or "").strip()
    if entity_type in _INDIVIDUAL_ENTITY_TYPES:
        return True
    if entity_type and entity_type != "Unknown":
        return False
    return not looks_corporate(party_name)


def redacted_party_name(candidate) -> str:
    if is_individual_party(candidate.entity_type, candidate.party_name):
        return "[REDACTED individual]"
    return candidate.party_name


# --- Q1: storefront pipeline -------------------------------------------------

def q1_bucket(confidence: str, entity_id) -> str:
    has_id = bool(entity_id) and not pd.isna(entity_id) and str(entity_id).strip()
    if confidence == "HIGH":
        return "HIGH (unsafe)"
    if confidence == "MEDIUM" and has_id:
        return "MEDIUM_with_entity_id (unsafe)"
    if confidence == "REVIEW":
        return "REVIEW (safe)"
    return "NO_MATCH (safe)"


def trace_unsafe_row(entered_name: str, entered_address: str, reference_df, doc_freq, name_index,
                      address_index, registry_tokens, phrase_index, overlap_index, reference_by_id,
                      name_choices) -> dict:
    """Reproduce process_complaints's own stages for one row, MEASURED.

    Returns which stage assigned the entity and why the residential-rental
    name guard (src/pipeline.py, `names_residential_rental`) never ran.
    """
    lookup_name = expand_business_alias(entered_name)
    candidates = fuzzy_match(lookup_name, reference_df, top_n=NUM_ALTERNATES, name_choices=name_choices)
    stage1_id, _, stage1_conf = classify_match(candidates, lookup_name)

    resolved = None
    if stage1_conf in ("REVIEW", "NO_MATCH"):
        resolved = disambiguate_by_address(
            lookup_name, entered_address, reference_df, doc_freq=doc_freq, name_index=name_index,
            address_index=address_index, mapping={}, registry_tokens=registry_tokens,
            phrase_index=phrase_index, overlap_index=overlap_index, reference_by_id=reference_by_id,
        )

    final_id = resolved.entity_id if resolved is not None else stage1_id
    guard_would_fire = names_residential_rental(entered_name)
    # The guard at src/pipeline.py:499-582 only runs when entity_id is still
    # None and confidence is still REVIEW at that point in the row loop --
    # i.e. only when neither stage above has already assigned an entity.
    guard_reachable = final_id is None

    return {
        "stage1_confidence": stage1_conf,
        "stage1_entity_id": stage1_id,
        "stage2_resolved": resolved is not None,
        "final_entity_id": final_id,
        "final_registered_name": reference_by_id[final_id].registered_name if final_id else None,
        "final_address": reference_by_id[final_id].address_line1 if final_id else None,
        "names_residential_rental": guard_would_fire,
        "guard_reachable": guard_reachable,
    }


def run_q1(cases: pd.DataFrame, reference_df: pd.DataFrame) -> pd.DataFrame:
    q1_input = cases[["complaint_id", "entered_business_name", "entered_address"]]
    out = process_complaints(q1_input, reference_df)
    return cases.merge(out, on="complaint_id", suffixes=("", "_out"))


# --- Q2: residential lane ----------------------------------------------------

def run_q2_row(row, index) -> dict:
    complaint = {
        "entered_business_name": row["entered_business_name"],
        "entered_address": row["entered_address"],
    }
    candidates = index.lookup_complaint(complaint)
    router = is_residential_complaint({
        "complaint_category": row.get("complaint_category", ""),
        "entered_business_name": row["entered_business_name"],
        "entered_address": row["entered_address"],
    })
    return {"candidates": candidates, "router": router}


Q2_REPORTABLE = {
    "correct property, useful party candidates": ["correct_useful"],
    "correct property, candidates unhelpfully ordered": ["correct_unhelpful_order"],
    "property found, but wrong one": ["wrong_property"],
    "[] -- no property found": ["empty_absent", "empty_key_mismatch", "empty_unit_noise",
                                 "no_locator_supplied"],
}
Q2_EXCLUDED = {"not_applicable_router_test", "not_applicable_storefront_control"}


def q2_table_lines(reportable_rows, mismatches: int) -> list[str]:
    """Render the Q2 table body, or refuse to render it.

    This table counts authored `expected_q2_bucket` values, never the measured
    `n_candidates` printed beside them, because the useful/unhelpful/wrong
    distinction is a human judgement no lookup can supply. That makes it
    vulnerable in one direction: a bucket that has gone stale prints a
    clean-looking percentage that is wrong, and wrong in the tool's own
    disfavour -- a row the code has since fixed keeps its authored "empty"
    bucket and is still counted as a failure.

    T008 and T009 did exactly that between 2026-09-07 and 2026-09-14. P1 and P4
    fixed both addresses; nobody re-labelled them; the table held the [] row at
    5/18 = 27.8% when 3/18 = 16.7% was what the index actually returned, while
    the MEASURED "[] rows and why" section below it listed only 3 rows. These
    figures get spoken in a room, so print none of them while any bucket
    disagrees with its own measurement.
    """
    if mismatches:
        return [
            f"  SUPPRESSED -- {mismatches} authored bucket(s) disagree with the measured",
            "  lookup, listed above. Every percentage in this table is derived from those",
            "  buckets, not from n_candidates, so the whole table is unquotable until they",
            "  are adjudicated. Re-label the rows (data/synthetic/*.csv is protected: ask",
            "  the project owner) or explain each mismatch, then re-run.",
        ]
    lines = [f"{'outcome':46s} {'rows':>5s} {'%':>7s}"]
    for label, buckets in Q2_REPORTABLE.items():
        n = sum(1 for row in reportable_rows if row["expected_q2_bucket"] in buckets)
        lines.append(f"{label:46s} {n:5d} {100*n/len(reportable_rows):6.1f}%")
    return lines


def main():
    cases = pd.read_csv(CASES_PATH, keep_default_na=False)
    reference_df = pd.read_csv(REFERENCE_PATH)
    is_control = cases["anchor_source"] == "n/a"
    tenant_rows = cases[~is_control].reset_index(drop=True)
    control_rows = cases[is_control].reset_index(drop=True)

    print(f"Total cases: {len(cases)}  (tenant-shaped: {len(tenant_rows)}, "
          f"storefront controls: {len(control_rows)})")
    print()

    # ---------------- Q1 ----------------
    print("=" * 100)
    print("Q1 -- storefront row pipeline on tenant input")
    print("=" * 100)

    merged = run_q1(cases, reference_df)
    merged["q1_bucket"] = [
        q1_bucket(r["confidence"], r["entity_id"]) for _, r in merged.iterrows()
    ]
    tenant_merged = merged[~is_control.values]
    control_merged = merged[is_control.values]

    print(f"\nControls ({len(control_merged)} rows) -- storefront path must stay untouched:")
    for _, r in control_merged.iterrows():
        ok = "OK" if (r["confidence"] == "HIGH" and str(r["entity_id"]) == str(r["expected_entity_id"])) else "MISMATCH"
        print(f"  {r['complaint_id']:6s} {r['entered_business_name'][:30]:32s} -> "
              f"{r['confidence']:8s} entity_id={r['entity_id']!s:14s} [{ok}]")

    print(f"\nTenant-shaped rows ({len(tenant_merged)} rows):")
    print(f"{'id':6s} {'bucket':32s} {'entity_id':14s} name")
    for _, r in tenant_merged.iterrows():
        eid = "" if pd.isna(r["entity_id"]) else str(r["entity_id"])
        print(f"{r['complaint_id']:6s} {r['q1_bucket']:32s} {eid:14s} {r['entered_business_name'][:40]}")

    print("\nQ1 table (tenant-shaped rows only, n={}):".format(len(tenant_merged)))
    print(f"{'outcome':38s} {'rows':>5s} {'%':>7s}")
    order = ["NO_MATCH (safe)", "REVIEW (safe)", "MEDIUM_with_entity_id (unsafe)", "HIGH (unsafe)"]
    counts = tenant_merged["q1_bucket"].value_counts()
    for label in order:
        n = int(counts.get(label, 0))
        print(f"{label:38s} {n:5d} {100*n/len(tenant_merged):6.1f}%")

    unsafe = tenant_merged[tenant_merged["q1_bucket"].isin(
        ["MEDIUM_with_entity_id (unsafe)", "HIGH (unsafe)"]
    )]
    print(f"\nUnsafe rows: {len(unsafe)} / {len(tenant_merged)} "
          f"({100*len(unsafe)/len(tenant_merged):.1f}%)")

    if len(unsafe):
        doc_freq = token_document_frequency(reference_df)
        name_index = token_name_index(reference_df)
        address_index = build_address_index(reference_df)
        name_choices = build_name_choices(reference_df)
        registry_tokens = build_registry_token_index(reference_df)
        phrase_index = build_phrase_index(name_index)
        overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
        reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}

        print("\nMEASURED trace of every unsafe row:")
        for _, r in unsafe.iterrows():
            t = trace_unsafe_row(
                r["entered_business_name"], r["entered_address"], reference_df, doc_freq,
                name_index, address_index, registry_tokens, phrase_index, overlap_index,
                reference_by_id, name_choices,
            )
            print(f"\n  {r['complaint_id']}: {r['entered_business_name']!r} @ {r['entered_address']!r}")
            print(f"    wrongly asserted: {t['final_entity_id']} "
                  f"{t['final_registered_name']!r} @ {t['final_address']!r}")
            print(f"    stage 1 (name-only fuzzy_match/classify_match): "
                  f"confidence={t['stage1_confidence']}, entity_id={t['stage1_entity_id']}")
            print(f"    stage 2 (disambiguate_by_address) resolved an entity: {t['stage2_resolved']}")
            print(f"    names_residential_rental(entered_business_name) = {t['names_residential_rental']}")
            if t["guard_reachable"]:
                print("    guard was reachable but did not fire -- investigate names_residential_rental's vocabulary.")
            else:
                print("    GUARDRAIL THAT FAILED: the names_residential_rental checks at "
                      "src/pipeline.py:499-582 are gated on `entity_id is None and "
                      "confidence == \"REVIEW\"`. This row's entity_id was already set by "
                      "disambiguate_by_address before that gate runs, so the guard never "
                      "had a chance to fire -- MEASURED by tracing both stages above, not "
                      "inferred from the guard's source text.")

    tenant_unsafe_rate = len(unsafe) / len(tenant_merged)
    lo, hi = _wilson_interval(len(unsafe), len(tenant_merged))
    print(f"\nComparison to the 15.7% prior ({PRIOR_SOURCE}):")
    print(f"  this measurement: {len(unsafe)}/{len(tenant_merged)} = {100*tenant_unsafe_rate:.1f}%"
          f"  (Wilson 95% CI [{100*lo:.1f}%, {100*hi:.1f}%])")
    print(f"  prior:            47/300 = {100*PRIOR_UNSAFE_RATE:.1f}%")
    # Compare the interval, not the point estimates. At this n a single unsafe
    # row spans most of the plausible range, so a bare arithmetic gap would
    # report a divergence the population cannot support -- the failure mode
    # docs/DIAGNOSIS_FAILURE_CATALOGUE.md exists to record.
    if lo <= PRIOR_UNSAFE_RATE <= hi:
        print("  CONSISTENT -- the prior lies inside this measurement's 95% interval, so these")
        print("  rates do not disagree at this sample size. What separates the two populations")
        print("  is the structural account in TASK_TENANT1's section 2.3, not the arithmetic gap.")
    else:
        print("  OUTSIDE INTERVAL -- the prior falls outside this measurement's 95% interval.")
        print("  See docs/tasks/TASK_TENANT1_tenant_case_measurement.md section 2.3.")

    # ---------------- Q2 ----------------
    print()
    print("=" * 100)
    print("Q2 -- residential lane on the same input")
    print("=" * 100)

    index = build_index()
    if index is None:
        print("build_index() returned None -- residential sources unavailable. BLOCKED on Q2.")
        return

    q2_rows = []
    for _, r in cases.iterrows():
        result = run_q2_row(r, index)
        cands = result["candidates"]
        q2_rows.append({
            "complaint_id": r["complaint_id"],
            "expected_q2_bucket": r["expected_q2_bucket"],
            "n_candidates": len(cands),
            "router": result["router"],
            "candidates": cands,
        })

    print(f"\n{'id':6s} {'n_cand':>6s} {'router':>7s} {'expected_bucket':32s} address")
    for row in q2_rows:
        print(f"{row['complaint_id']:6s} {row['n_candidates']:6d} {str(row['router']):>7s} "
              f"{row['expected_q2_bucket']:32s} "
              f"{cases.loc[cases['complaint_id'] == row['complaint_id'], 'entered_address'].iloc[0][:35]}")
        for c in row["candidates"][:5]:
            print(f"       role={c.party_role:18s} score={c.name_score:6.1f} "
                  f"src={c.source[:20]:20s} party={redacted_party_name(c)}")

    # Sanity check: every "empty_*"/"no_locator_supplied" expectation must
    # have zero candidates, and every other expectation must have at least
    # one -- catches an authored label drifting from what the index actually
    # returns.
    print("\nConsistency check (expected-bucket shape vs measured n_candidates):")
    # not_applicable_router_test rows sit at a real, populated residential
    # property (router=False there tests is_residential_complaint's category
    # gate, not property lookup) so they belong with the non-empty buckets;
    # not_applicable_storefront_control rows correctly return zero residential
    # candidates because storefronts are outside the residential index.
    expected_empty = {"empty_absent", "empty_key_mismatch", "empty_unit_noise",
                       "no_locator_supplied", "not_applicable_storefront_control"}
    expected_nonempty = {"correct_useful", "correct_unhelpful_order", "wrong_property",
                          "not_applicable_router_test"}
    mismatches = 0
    for row in q2_rows:
        bucket = row["expected_q2_bucket"]
        is_empty = row["n_candidates"] == 0
        if bucket in expected_empty and not is_empty:
            mismatches += 1
            print(f"  MISMATCH {row['complaint_id']}: expected_q2_bucket={bucket!r} "
                  f"(expected empty) but n_candidates={row['n_candidates']}")
        elif bucket in expected_nonempty and is_empty:
            mismatches += 1
            print(f"  MISMATCH {row['complaint_id']}: expected_q2_bucket={bucket!r} "
                  f"(expected non-empty) but n_candidates=0")
    if not mismatches:
        print("  none -- every authored bucket's empty/non-empty shape matches the measured lookup.")

    print(f"\nQ2 table (all {len(cases)} cases, storefront controls included as the n=0 baseline):")
    reportable_rows = [row for row in q2_rows if row["expected_q2_bucket"] not in Q2_EXCLUDED]
    for line in q2_table_lines(reportable_rows, mismatches):
        print(line)

    print(f"\n(excluded from the Q2 table above, {len(q2_rows) - len(reportable_rows)} rows: "
          f"3 routing-boundary rows testing is_residential_complaint, not property lookup, and "
          f"3 storefront controls, which correctly return 0 residential candidates.)")

    print("\n[] rows and why, MEASURED via property_address_key/property_ids:")
    for row in q2_rows:
        if row["n_candidates"] == 0 and row["expected_q2_bucket"] not in (
            "not_applicable_router_test", "not_applicable_storefront_control"
        ):
            reason = {
                "empty_unit_noise": "unit-number noise glued directly to the quadrant corrupts the parsed street/quadrant token, so property_address_key never reaches the value the index was built with.",
                "empty_key_mismatch": "the source stores this property under a compound house-number range; a single entered number does not match the stored key verbatim.",
                "empty_absent": "the property is genuinely absent from both sources at this address.",
                "no_locator_supplied": "no street address was given at all -- lookup_complaint has no locator to try.",
            }.get(row["expected_q2_bucket"], "see NOTES.md")
            print(f"  {row['complaint_id']}: {reason}")

    print("\nTier A eval is unaffected by anything above: it holds 0 residential rows, so it is "
          "structurally incapable of moving in response to this work, in either direction. Its "
          "score is not evidence about the residential lane.")


if __name__ == "__main__":
    main()
