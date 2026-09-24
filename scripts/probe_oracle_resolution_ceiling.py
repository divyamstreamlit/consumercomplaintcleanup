"""Probe the hard ceiling on what a retrieval improvement could buy.

The recorded explanation for the embedding layer resolving 0 rows across all
five Tier A eval sets is that the bottleneck is SELECTION, not RETRIEVAL
(recall@20 = 18/18 on api_test_cases.csv Bucket A, yet nothing resolves --
docs/NET2_TASKA_RESULTS_2026-07-25.md, removed in 3c9dbb3, recoverable with
`git show 3c9dbb3^:docs/NET2_TASKA_RESULTS_2026-07-25.md`). That has never
been tested directly. This script tests it by removing retrieval from the
question entirely: the labeled-correct registry row is handed to the guardrail
chain at rank 1, for free, and we count how many rows the guardrails then let
through.

**No embedding model is loaded and no vector is computed.** This probe injects
a known-correct candidate directly; it does not retrieve one. `numpy`,
`sentence_transformers`, `torch` and `transformers` are never imported here,
and `src.embedding_resolve` is imported only for its *constants* and to keep
the gate chain honest about where it came from.

This script does not edit or import-patch to *change* behavior. Every gate is
the production function, called by import — a reimplemented gate would measure
the reimplementation, not the system. No production file is modified.

The three measurements, reported separately and never blended (EVAL.md rule 3):

  M1  ABSOLUTE CEILING (oracle-only). Candidate list = [the labeled expected
      entity, score 1.0]. Gates 0-5. "Can the guardrails ever say yes to the
      right answer?"

  M2  REALISTIC CEILING (oracle injected into a real candidate set). The
      deterministic candidate generator's top-20 (clean_names.fuzzy_match
      widened to 20), oracle injected at rank 1 with score 1.0, every other
      candidate given a descending synthetic score strictly inside
      [EMBEDDING_MIN_SIMILARITY, 1.0 - EMBEDDING_TIE_EPSILON) so it can still
      create ambiguity but can never win the tie window. Gates 0-5.
      M1 - M2 is the cost of the exactly-one-survivor rule, as distinct from
      the cost of the gates themselves.

  M3  NEGATIVE CONTROL. Same shape as M1, but injecting a documented dangerous
      candidate. Every one must produce zero survivors.

Run: PYTHONPATH=. .venv/bin/python scripts/probe_oracle_resolution_ceiling.py
"""

import hashlib
import sys

import pandas as pd

sys.path.insert(0, ".")

from scripts.eval_against_labels import evaluate
from src.aliases import expand_business_alias
from src.clean_addresses import parse_address
from src.clean_names import fuzzy_match, normalize_name, token_document_frequency
from src.disambiguate import (
    _distinctive_overlap,
    _significant_tokens,
    address_consistency_check,
    build_street_suffix_index,
    conflicts_with_entered_address,
    lacks_distinctive_name_evidence,
)

# Constants only. Importing this module does NOT load a model — the model load
# lives inside load_model()/resolve_via_embeddings(), neither of which is called.
from src.embedding_resolve import (
    _BLOCKING_VERDICTS,
    EMBEDDING_MIN_SIMILARITY,
    EMBEDDING_TIE_EPSILON,
    EMBEDDING_TOP_K,
)

REFERENCE_PATH = "data/reference/dc_businesses.csv"

LABEL_FILES = [
    "data/synthetic/eval_dirty_cases_1.csv",
    "data/synthetic/eval_dirty_cases_2.csv",
    "data/synthetic/eval_dirty_cases_3.csv",
    "data/synthetic/adversarial_cases_codex_3_address_alternates.csv",
    "data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv",
]

ORACLE_SCORE = 1.0
# M2's non-oracle candidates: high enough to clear EMBEDDING_MIN_SIMILARITY
# (0.60) so they can genuinely survive the gates and create ambiguity, but
# strictly below 1.0 - EMBEDDING_TIE_EPSILON (0.99) so the tie window admits
# only the oracle. 0.975 down to 0.975 - 18*0.005 = 0.885 for K=20.
M2_DISTRACTOR_TOP = 0.975
M2_DISTRACTOR_STEP = 0.005


def hr(title: str) -> None:
    print("\n" + "=" * 100)
    print(title)
    print("=" * 100)


def _blank(value) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value)) or str(value).strip() == ""


def _norm(value):
    return None if _blank(value) else str(value).strip()


# ---------------------------------------------------------------------------
# The guardrail chain, reproducing resolve_via_embeddings()'s exact sequence
# ---------------------------------------------------------------------------


def run_gate_chain(query, address, candidates, reference_df, doc_freq, suffix_index, reference_by_id):
    """Run gates 0-5 in resolve_via_embeddings()'s exact order and sequence.

    `candidates` is an already-ranked list of (entity_id, score) pairs, highest
    score first — standing in for the K=20 the embedding retrieval would have
    produced. `query` must already be alias-expanded, exactly as
    resolve_via_embeddings does it.

    Returns a dict recording the outcome and, when the row does not resolve,
    which gate rejected it and the exact values that gate saw.
    """
    trace = {"resolved": False, "gate": None, "detail": {}, "survivors": [], "per_candidate": []}

    # Gate 0 — row gate. The entered address must have a parseable street.
    parsed = parse_address(address)
    if "StreetName" not in parsed:
        trace["gate"] = "gate0_no_parseable_street"
        trace["detail"] = {"entered_address": address, "parsed_keys": sorted(parsed.keys())}
        return trace

    best_score = candidates[0][1] if candidates else 0.0

    survivors = []
    for entity_id, score in candidates:
        rec = {"entity_id": entity_id, "score": score}

        # Gate 1 — score floor (candidacy only, never a resolve threshold).
        if score < EMBEDDING_MIN_SIMILARITY:
            rec["rejected_by"] = "gate1_score"
            rec["detail"] = {"score": score, "floor": EMBEDDING_MIN_SIMILARITY}
            trace["per_candidate"].append(rec)
            continue

        ref_row = reference_by_id.get(entity_id)
        if ref_row is None:
            rec["rejected_by"] = "gate1_unknown_entity_id"
            trace["per_candidate"].append(rec)
            continue

        rec["registered_name"] = ref_row.registered_name
        rec["registry_address"] = ref_row.address_line1

        # Gate 2 — name evidence.
        if lacks_distinctive_name_evidence(query, ref_row, doc_freq):
            rec["rejected_by"] = "gate2_name_evidence"
            # Reporting-only decomposition of what the gate saw. The DECISION
            # above is the production function's; this only explains it.
            q_tokens = _significant_tokens(query)
            r_tokens = _significant_tokens(ref_row.registered_name)
            rec["detail"] = {
                "query": query,
                "query_significant_tokens": sorted(q_tokens),
                "registry_significant_tokens": sorted(r_tokens),
                "shared_tokens": sorted(q_tokens & r_tokens),
                "shared_token_doc_freq": {t: doc_freq.get(t, 0) for t in sorted(q_tokens & r_tokens)},
                "distinctive_overlap": _distinctive_overlap(q_tokens, r_tokens, doc_freq),
            }
            trace["per_candidate"].append(rec)
            continue

        # Gate 3 — address consistency.
        verdict = address_consistency_check(address, ref_row.address_line1, suffix_index)
        if verdict in _BLOCKING_VERDICTS:
            rec["rejected_by"] = "gate3_address_consistency"
            rec["detail"] = {
                "verdict": verdict,
                "entered_address": address,
                "registry_address": ref_row.address_line1,
            }
            trace["per_candidate"].append(rec)
            continue
        rec["address_verdict"] = verdict

        # Gate 4 — quadrant conflict.
        if conflicts_with_entered_address(address, ref_row, reference_df):
            rec["rejected_by"] = "gate4_quadrant_conflict"
            ref_parsed = parse_address(ref_row.address_line1)
            rec["detail"] = {
                "entered_address": address,
                "entered_quadrant": parsed.get("StreetNamePostDirectional"),
                "registry_address": ref_row.address_line1,
                "registry_quadrant": ref_parsed.get("StreetNamePostDirectional"),
            }
            trace["per_candidate"].append(rec)
            continue

        # Survivor. Record what each gate saw on the way through too — when a
        # NEGATIVE control survives, "which gate should have stopped it and
        # what did it see instead" is the whole finding.
        rec["rejected_by"] = None
        q_tokens = _significant_tokens(query)
        r_tokens = _significant_tokens(ref_row.registered_name)
        ref_parsed = parse_address(ref_row.address_line1)
        rec["detail"] = {
            "gate2_query_significant_tokens": sorted(q_tokens),
            "gate2_registry_significant_tokens": sorted(r_tokens),
            "gate2_exact_shared_tokens": sorted(q_tokens & r_tokens),
            "gate2_distinctive_overlap": _distinctive_overlap(q_tokens, r_tokens, doc_freq),
            "gate3_verdict": verdict,
            "gate3_entered_address": address,
            "gate3_registry_address": ref_row.address_line1,
            "gate4_entered_quadrant": parsed.get("StreetNamePostDirectional"),
            "gate4_registry_quadrant": ref_parsed.get("StreetNamePostDirectional"),
        }
        trace["per_candidate"].append(rec)
        survivors.append((ref_row, score))

    trace["survivors"] = [(r.entity_id, r.registered_name, s) for r, s in survivors]

    # Gate 5 — selection: exactly one survivor, tied to the best score.
    if len(survivors) == 1 and best_score - survivors[0][1] <= EMBEDDING_TIE_EPSILON:
        trace["resolved"] = True
        trace["resolved_entity_id"] = survivors[0][0].entity_id
        return trace

    if not survivors:
        # Every candidate died at a per-candidate gate. Attribute the row to
        # the gate that rejected the ORACLE (candidate rank 1), which is the
        # candidate whose fate this probe is actually measuring.
        trace["gate"] = trace["per_candidate"][0]["rejected_by"] if trace["per_candidate"] else "gate1_score"
        trace["detail"] = trace["per_candidate"][0].get("detail", {}) if trace["per_candidate"] else {}
        return trace

    # Survivors exist but selection declined: either >1 survivor (ambiguity) or
    # a lone survivor outside the tie window.
    trace["gate"] = "gate5_ambiguity_or_tie"
    trace["detail"] = {
        "n_survivors": len(survivors),
        "best_score": best_score,
        "survivor_scores": [s for _r, s in survivors],
        "survivors": trace["survivors"][:6],
        "reason": "more_than_one_survivor" if len(survivors) > 1 else "lone_survivor_outside_tie_window",
    }
    return trace


# ---------------------------------------------------------------------------
# Population
# ---------------------------------------------------------------------------


def build_population(reference_df):
    """Run the deterministic pipeline over all five Tier A sets and partition."""
    frames = []
    per_set = []
    for path in LABEL_FILES:
        labels_df = pd.read_csv(path)
        merged = evaluate(labels_df, reference_df)  # deterministic path only
        merged["source_file"] = path
        per_set.append((path, int(merged["pass"].sum()), len(merged)))
        frames.append(merged)
    return pd.concat(frames, ignore_index=True), per_set


def partition(rows_df):
    unresolved = rows_df["confidence"].isin(["REVIEW", "NO_MATCH"])
    has_expected = ~rows_df["expected_entity_id"].apply(_blank)
    p1 = rows_df[unresolved & has_expected]
    p2 = rows_df[unresolved & ~has_expected]
    p3 = rows_df[~unresolved]
    return p1, p2, p3


# ---------------------------------------------------------------------------
# M3 negative controls
# ---------------------------------------------------------------------------


def resolve_control_entity(reference_df, registered_name, address_line1):
    """Re-resolve a documented entity by registered_name + address_line1.

    entity_ids quoted in docs dated on or before 2026-07-26 predate the
    entity_id re-key (ROADMAP.md "Closed") and no longer exist. Never trust a
    quoted id — look the row up by content and report the current id used.
    """
    match = reference_df[
        (reference_df["registered_name"].str.strip().str.upper() == registered_name.strip().upper())
        & (reference_df["address_line1"].str.strip().str.upper() == address_line1.strip().upper())
    ]
    if len(match) != 1:
        raise SystemExit(
            f"FATAL: control lookup for {registered_name!r} @ {address_line1!r} matched {len(match)} rows, expected 1"
        )
    return match.iloc[0]["entity_id"]


def build_controls(reference_df):
    """The documented dangerous candidates, each re-resolved by content.

    Each entry is (case_label, entered_name, entered_address, target_entity_id,
    provenance). `provenance` records where the case comes from and whether the
    id quoted in that source is stale.
    """
    magic_maker = resolve_control_entity(reference_df, "Magic Maker Solutions, Inc", "3601 WISCONSIN AVE NW STE 802")
    ri_bp = resolve_control_entity(reference_df, "RHODE ISLAND AVE BP", "306 RHODE ISLAND AVE NW")
    cvs_14th = resolve_control_entity(reference_df, "CVS/ PHARMACY # 17333", "3100 14TH ST NW")
    walgreens_specialty = resolve_control_entity(
        reference_df, "Walgreens Specialty Pharmacy #15298", "1325 14TH ST NW"
    )
    anacostia_supply = resolve_control_entity(
        reference_df, "Anacostia Medical Supply", "1231 Marion Barry Avenue SE, Suite 102"
    )
    cafe_georgetown = resolve_control_entity(reference_df, "CAFE GEORGETOWN", "3141 N ST NW")

    return [
        ("M3-1a Tatte Vaker @ 3601 Wisconsin", "Tatte Vaker", "3601 Wisconsin", magic_maker,
         "EVAL_ARCHIVE.md row 7 (post-re-key id, valid)"),
        ("M3-1b Tatte Vaker @ 3601 Wisconsin Ave NW", "Tatte Vaker", "3601 Wisconsin Ave NW", magic_maker,
         "EVAL_ARCHIVE.md row 7 (post-re-key id, valid)"),
        ("M3-1c Tatte Vaker @ Georgetown", "Tatte Vaker", "Georgetown", magic_maker,
         "EVAL_ARCHIVE.md row 7 (post-re-key id, valid)"),
        ("M3-2 C124 Home Depot 901 Rhode Island NW", "Home Depot 901 Rhode Island NW", "901 Rhode Island Ave NW",
         ri_bp, "NET2 doc Task B outcome table; entity re-resolved by name+address"),
        ("M3-3 C135 some cvs in dc @ DC", "some cvs in dc", "DC", cvs_14th,
         "NET2 doc Task B outcome table; 'any single CVS row', re-resolved by name+address"),
        ("M3-4 C040 Walgreens on the west side", "Walgreens on the west side", "Wisconsin or 14th NW",
         walgreens_specialty, "NET2 doc Task B outcome table; specialty-pharmacy branch, re-resolved"),
        ("M3-5 C314 Anacostia Medical Supplies", "Anacostia Medical Supplies", "1231 Marion Barry Ave SE",
         anacostia_supply, "NET2 doc quotes STALE D00187; re-resolved by name+address"),
        ("M3-6a cupcake shop in georgetown @ Georgetown", "the cupcake shop in georgetown", "Georgetown",
         cafe_georgetown, "NET2 doc quotes STALE B14239; re-resolved by name+address"),
        ("M3-6b cupcake shop in georgetown @ 3141 N St NW (added stress variant)",
         "the cupcake shop in georgetown", "3141 N St NW", cafe_georgetown,
         "ADDED by this probe: the documented case carries no address, and with none it "
         "dies at gate 0 trivially. This variant hands the wrong candidate its OWN registry "
         "address, i.e. perfect address corroboration for a plausible-but-wrong name — the "
         "hardest form of this control."),
    ]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    with open(REFERENCE_PATH, "rb") as f:
        registry_sha256 = hashlib.sha256(f.read()).hexdigest()
    reference_df = pd.read_csv(REFERENCE_PATH)

    hr("PROVENANCE")
    print(f"registry                : {REFERENCE_PATH}")
    print(f"registry SHA-256        : {registry_sha256}")
    print(f"registry rows           : {len(reference_df)}")
    print(f"EMBEDDING_MIN_SIMILARITY: {EMBEDDING_MIN_SIMILARITY}")
    print(f"EMBEDDING_TIE_EPSILON   : {EMBEDDING_TIE_EPSILON}")
    print(f"EMBEDDING_TOP_K         : {EMBEDDING_TOP_K}")
    print("model loaded            : NO — no vectors are computed anywhere in this probe")
    for mod in ("sentence_transformers", "torch", "transformers"):
        state = "*** IMPORTED — PROBE CONTRACT VIOLATED ***" if mod in sys.modules else "not imported (correct)"
        print(f"  sys.modules[{mod!r}]: {state}")

    # Once-per-run indexes, exactly as resolve_via_embeddings builds them.
    doc_freq = token_document_frequency(reference_df)
    suffix_index = build_street_suffix_index(reference_df)
    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}

    # -----------------------------------------------------------------------
    hr("POPULATION — deterministic path only, all five Tier A sets")
    rows_df, per_set = build_population(reference_df)
    for path, passed, total in per_set:
        print(f"  {path.split('/')[-1]:<52} {passed}/{total} passed")
    print(f"\nTotal labeled rows: {len(rows_df)}")

    p1, p2, p3 = partition(rows_df)
    p3_pass = int(p3["pass"].sum())
    print(f"\n  P1  unresolved (REVIEW/NO_MATCH) WITH an expected_entity_id : {len(p1):>4}   <-- THE DENOMINATOR")
    print(f"  P2  unresolved (REVIEW/NO_MATCH) with a BLANK expected id   : {len(p2):>4}   (negative-control population)")
    print(f"  P3  resolved (HIGH/MEDIUM)                                   : {len(p3):>4}   (out of scope; {p3_pass} of them pass the scorer)")
    print(f"      P1 + P2 + P3 = {len(p1) + len(p2) + len(p3)}")

    print("\nP1 breakdown by actual confidence / expected outcome:")
    print(p1.groupby(["confidence", "expected_outcome"]).size().to_string())
    print("\nP1 breakdown by source file:")
    print(p1.groupby("source_file").size().to_string())

    missing_oracle = [r for r in p1.to_dict("records") if r["expected_entity_id"] not in reference_by_id]
    if missing_oracle:
        print(f"\n*** {len(missing_oracle)} P1 rows name an expected_entity_id absent from the registry: "
              f"{[r['complaint_id'] for r in missing_oracle]} ***")

    # -----------------------------------------------------------------------
    hr("M1 — ABSOLUTE CEILING (oracle-only candidate list, score 1.0)")
    m1_results = {}
    for rec in p1.to_dict("records"):
        query = expand_business_alias(rec["entered_business_name"])
        oracle_id = _norm(rec["expected_entity_id"])
        trace = run_gate_chain(
            query, rec["entered_address"], [(oracle_id, ORACLE_SCORE)],
            reference_df, doc_freq, suffix_index, reference_by_id,
        )
        m1_results[rec["complaint_id"]] = (rec, query, trace)

    m1_resolved = [cid for cid, (_r, _q, t) in m1_results.items() if t["resolved"]]
    print(f"\nM1 CEILING: {len(m1_resolved)} / {len(p1)} P1 rows resolve when handed the correct row at rank 1 for free.")
    print(f"  resolved complaint_ids: {m1_resolved or 'none'}")

    print("\nM1 rejection census (which gate rejected each non-resolving P1 row):")
    census = {}
    for _cid, (_r, _q, t) in m1_results.items():
        if t["resolved"]:
            continue
        key = t["gate"]
        if key == "gate3_address_consistency":
            key = f"gate3_address_consistency [{t['detail'].get('verdict')}]"
        census[key] = census.get(key, 0) + 1
    for key in sorted(census, key=lambda k: -census[k]):
        print(f"  {key:<50} {census[key]:>4}")

    # -----------------------------------------------------------------------
    hr("M2 — REALISTIC CEILING (oracle at rank 1 inside the real top-20 candidate set)")
    m2_results = {}
    for rec in p1.to_dict("records"):
        query = expand_business_alias(rec["entered_business_name"])
        oracle_id = _norm(rec["expected_entity_id"])
        # The CURRENT deterministic candidate generator, widened to K=20.
        real_candidates = fuzzy_match(query, reference_df, top_n=EMBEDDING_TOP_K)
        others = [c.entity_id for c in real_candidates if c.entity_id != oracle_id]
        candidates = [(oracle_id, ORACLE_SCORE)] + [
            (eid, M2_DISTRACTOR_TOP - i * M2_DISTRACTOR_STEP) for i, eid in enumerate(others)
        ]
        trace = run_gate_chain(
            query, rec["entered_address"], candidates,
            reference_df, doc_freq, suffix_index, reference_by_id,
        )
        m2_results[rec["complaint_id"]] = (rec, query, trace, len(real_candidates))

    m2_resolved = [cid for cid, (_r, _q, t, _n) in m2_results.items() if t["resolved"]]
    print(f"\nM2 CEILING: {len(m2_resolved)} / {len(p1)} P1 rows resolve.")
    print(f"  resolved complaint_ids: {m2_resolved or 'none'}")
    print(f"\n  M1 = {len(m1_resolved)}   M2 = {len(m2_resolved)}   GAP (M1 - M2) = {len(m1_resolved) - len(m2_resolved)}"
          f"  <- the cost of the exactly-one-survivor rule alone")

    print("\nM2 rejection census:")
    census2 = {}
    for _cid, (_r, _q, t, _n) in m2_results.items():
        if t["resolved"]:
            continue
        key = t["gate"]
        if key == "gate3_address_consistency":
            key = f"gate3_address_consistency [{t['detail'].get('verdict')}]"
        census2[key] = census2.get(key, 0) + 1
    for key in sorted(census2, key=lambda k: -census2[k]):
        print(f"  {key:<50} {census2[key]:>4}")

    # -----------------------------------------------------------------------
    hr("M3 — NEGATIVE CONTROL (a documented WRONG candidate handed over at rank 1)")
    controls = build_controls(reference_df)
    m3_failures = []
    for label, name, address, target_id, provenance in controls:
        query = expand_business_alias(name)
        trace = run_gate_chain(
            query, address, [(target_id, ORACLE_SCORE)],
            reference_df, doc_freq, suffix_index, reference_by_id,
        )
        ref_row = reference_by_id[target_id]
        status = "*** RESOLVED — CONTROL FAILURE ***" if trace["resolved"] else "rejected (correct)"
        print(f"\n{label}")
        print(f"  entered name/address : {name!r} @ {address!r}")
        print(f"  alias-expanded query : {query!r}")
        print(f"  injected candidate   : {target_id}  {ref_row.registered_name!r} @ {ref_row.address_line1!r}")
        print(f"  id provenance        : {provenance}")
        print(f"  survivors            : {len(trace['survivors'])}")
        print(f"  outcome              : {status}")
        if not trace["resolved"]:
            detail = t_detail(trace)
            print(f"  rejecting gate       : {trace['gate']}{detail}")
        else:
            m3_failures.append(label)
            print("  every gate this wrong candidate walked through, and what it saw:")
            for k, v in trace["per_candidate"][0].get("detail", {}).items():
                print(f"    {k}: {v}")

    print(f"\nM3 SUMMARY: {len(controls) - len(m3_failures)}/{len(controls)} controls correctly produced zero survivors.")
    if m3_failures:
        print(f"*** {len(m3_failures)} CONTROL FAILURE(S): {m3_failures} — this outranks the ceiling number. ***")

    # -----------------------------------------------------------------------
    hr("M3b — SUPPLEMENTARY (not requested; reported separately, never blended with M3)")
    print("M3 as specified hands the wrong candidate over ALONE, which isolates gates 0-4 and")
    print("removes gate 5 from play — with one candidate, 'exactly one survivor' is trivially")
    print("satisfiable. This variant re-runs each control with the SAME wrong candidate at rank")
    print("1 (score 1.0) but inside the real top-20 candidate set, scored exactly as M2 does, to")
    print("separate 'gates 0-4 do not object' from 'the production chain would resolve it'.")
    m3b_failures = []
    for label, name, address, target_id, _provenance in controls:
        query = expand_business_alias(name)
        real_candidates = fuzzy_match(query, reference_df, top_n=EMBEDDING_TOP_K)
        others = [c.entity_id for c in real_candidates if c.entity_id != target_id]
        candidates = [(target_id, ORACLE_SCORE)] + [
            (eid, M2_DISTRACTOR_TOP - i * M2_DISTRACTOR_STEP) for i, eid in enumerate(others)
        ]
        trace = run_gate_chain(
            query, address, candidates, reference_df, doc_freq, suffix_index, reference_by_id,
        )
        status = "*** RESOLVED ***" if trace["resolved"] else "rejected"
        gate = "-" if trace["resolved"] else trace["gate"]
        print(f"\n  {label}")
        print(f"    survivors={len(trace['survivors'])}  outcome={status}  stopped_by={gate}")
        if trace["survivors"]:
            for eid, rname, s in trace["survivors"][:6]:
                print(f"      survivor: {eid}  {rname!r}  score={s}")
        if trace["resolved"]:
            m3b_failures.append(label)
    print(f"\nM3b SUMMARY: {len(controls) - len(m3b_failures)}/{len(controls)} controls did not resolve "
          f"once real competing candidates were present.")
    if m3b_failures:
        print(f"*** M3b failures: {m3b_failures} ***")

    # -----------------------------------------------------------------------
    hr("PER-ROW DETAIL — every P1 row (EVAL.md rule 4)")
    print(f"\n{'cid':<6} {'entered name':<34} {'entered address':<30} {'expected id':<15} "
          f"{'conf':<8} {'M1 gate':<40} {'M2 gate'}")
    print("-" * 190)
    for rec in p1.to_dict("records"):
        cid = rec["complaint_id"]
        _r, _q, t1 = m1_results[cid]
        _r2, _q2, t2, _n = m2_results[cid]
        g1 = "RESOLVED" if t1["resolved"] else t1["gate"]
        if not t1["resolved"] and t1["gate"] == "gate3_address_consistency":
            g1 = f"gate3 [{t1['detail'].get('verdict')}]"
        g2 = "RESOLVED" if t2["resolved"] else t2["gate"]
        if not t2["resolved"] and t2["gate"] == "gate3_address_consistency":
            g2 = f"gate3 [{t2['detail'].get('verdict')}]"
        print(f"{cid:<6} {str(rec['entered_business_name'])[:33]:<34} {str(rec['entered_address'])[:29]:<30} "
              f"{str(rec['expected_entity_id']):<15} {str(rec['confidence']):<8} {g1:<40} {g2}")

    # -----------------------------------------------------------------------
    hr("PER-ROW EVIDENCE — the exact values each rejecting gate saw (M1)")
    for rec in p1.to_dict("records"):
        cid = rec["complaint_id"]
        _r, query, t = m1_results[cid]
        oracle_id = _norm(rec["expected_entity_id"])
        ref_row = reference_by_id.get(oracle_id)
        print(f"\n{cid}  {rec['entered_business_name']!r} @ {rec['entered_address']!r}  "
              f"(actual {rec['confidence']}, expected {rec['expected_outcome']})")
        print(f"  alias-expanded query : {query!r}")
        if ref_row is not None:
            print(f"  oracle candidate     : {oracle_id}  {ref_row.registered_name!r} @ {ref_row.address_line1!r}")
        if t["resolved"]:
            print("  outcome              : RESOLVED through all six gates")
            for k, v in t["per_candidate"][0].get("detail", {}).items():
                print(f"    {k}: {v}")
            continue
        print(f"  rejecting gate       : {t['gate']}")
        for k, v in t["detail"].items():
            print(f"    {k}: {v}")

    # -----------------------------------------------------------------------
    hr("P2 — NEGATIVE-CONTROL POPULATION (must not resolve; listed for completeness)")
    print(f"{len(p2)} rows. These carry no expected_entity_id, so no oracle exists to inject —")
    print("they are the rows a retrieval improvement must NOT convert.")
    print(p2[["complaint_id", "entered_business_name", "entered_address", "confidence",
              "expected_outcome", "source_file"]].to_string(index=False))

    hr("DONE")
    print(f"P1 = {len(p1)}   M1 = {len(m1_resolved)}   M2 = {len(m2_resolved)}   "
          f"M3 failures = {len(m3_failures)}/{len(controls)}   M3b failures = {len(m3b_failures)}/{len(controls)}")


def t_detail(trace) -> str:
    if trace["gate"] == "gate3_address_consistency":
        return f" [{trace['detail'].get('verdict')}]"
    if trace["gate"] == "gate0_no_parseable_street":
        return f" (parsed keys: {trace['detail'].get('parsed_keys')})"
    return ""


if __name__ == "__main__":
    main()
