"""Diagnose the six CVS rows (C002, C003, C036, C037, C107, C131) that
resolved HIGH before the 2026-07-28 registry-rebuild-and-revert (EVAL_ARCHIVE.md
row 4) and now resolve REVIEW (EVAL_ARCHIVE.md row 6, "Residual gap, traced but
not fixed").

This script does not edit or import-patch to *change* behavior — every
patch installed below only records what the real, unmodified pipeline code
does, then removes itself. No production file is modified. No fix is
attempted here; this is diagnosis only.

Structure, matching the five things the diagnosis was asked to establish:
  1. Reproduce eval_against_labels.py's own evaluation exactly, and confirm
     an isolated single-row process_complaints() call matches the batch
     result for each target row (or flag the discrepancy and stop trusting
     that row's trace).
  2. Raw fuzzy_match/RapidFuzz candidate evidence, including the expected
     CVS entity's score even when it falls outside the top-N the pipeline
     actually looks at, and the full list of CVS-brand registry rows.
  3. A guardrail trace captured by monkeypatching the exact functions
     src/pipeline.py and src/disambiguate.py call, in the order they are
     actually called, for the isolated single-row run.
  4. Address comparison: raw vs. standardized/parsed addresses, and how the
     expected CVS location compares against every competing CVS-brand
     candidate address disambiguate_by_address actually scored.

Run: .venv/bin/python scripts/diagnose_cvs_regression.py
"""

import sys
from dataclasses import dataclass, field

import pandas as pd
from rapidfuzz import fuzz

sys.path.insert(0, ".")

import src.disambiguate as disambiguate_mod
import src.pipeline as pipeline_mod
from scripts.eval_against_labels import evaluate
from src.clean_addresses import parse_address, standardize_address
from src.clean_names import (
    fuzzy_match,
    normalize_name,
    token_document_frequency,
)
from src.aliases import expand_business_alias

REFERENCE_PATH = "data/reference/dc_businesses.csv"
LABEL_FILES = [
    "data/synthetic/eval_dirty_cases_1.csv",
    "data/synthetic/eval_dirty_cases_2.csv",
]
TARGET_IDS = ["C002", "C003", "C036", "C037", "C107", "C131"]
DEEP_TOP_N = 10


def hr(title: str) -> None:
    print("\n" + "=" * 100)
    print(title)
    print("=" * 100)


# ---------------------------------------------------------------------------
# Section 1: reproduce eval_against_labels.py exactly, batch vs. isolated
# ---------------------------------------------------------------------------


def run_batch_eval(reference_df: pd.DataFrame) -> pd.DataFrame:
    """Call scripts.eval_against_labels.evaluate() unmodified, over each full
    labeled file, exactly as the normal Tier A run does."""
    frames = []
    for path in LABEL_FILES:
        labels_df = pd.read_csv(path)
        merged = evaluate(labels_df, reference_df)
        merged["source_file"] = path
        frames.append(merged)
    return pd.concat(frames, ignore_index=True)


def run_isolated(complaint_id: str, name: str, address: str, reference_df: pd.DataFrame) -> dict:
    """process_complaints() on a single-row DataFrame carrying exactly the
    three columns evaluate() slices out of the labels CSV, matching
    eval_against_labels.evaluate()'s input preparation."""
    single_df = pd.DataFrame(
        [{"complaint_id": complaint_id, "entered_business_name": name, "entered_address": address}]
    )
    result = pipeline_mod.process_complaints(single_df, reference_df)
    return result.iloc[0].to_dict()


BATCH_VS_ISOLATED_COLUMNS = [
    "entity_id",
    "confidence",
    "resolution_notes",
    "suggested_entity_id",
    "suggested_name",
    "suggested_address",
]


def section_1(labels_by_id: dict, reference_df: pd.DataFrame):
    hr("SECTION 1 — Reproduce evaluation exactly; batch vs. isolated single-row")

    batch_df = run_batch_eval(reference_df)
    batch_by_id = {r["complaint_id"]: r for r in batch_df.to_dict("records")}

    discrepancies = []
    rows = {}
    for cid in TARGET_IDS:
        label = labels_by_id[cid]
        batch_row = batch_by_id[cid]
        isolated_row = run_isolated(cid, label["entered_business_name"], label["entered_address"], reference_df)

        def _norm_for_compare(v):
            # evaluate()'s pd.merge() coerces a column-of-None to NaN when the
            # dtype ends up float/object-mixed; process_complaints() itself
            # always emits Python None. Both mean "no value" — comparing their
            # str() forms directly ("nan" != "None") would flag a false
            # discrepancy that is a pandas dtype artifact of evaluate()'s
            # merge, not a real batch-vs-isolated difference in what
            # process_complaints() computed.
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return None
            return v

        mismatches = [
            col
            for col in BATCH_VS_ISOLATED_COLUMNS
            if _norm_for_compare(batch_row.get(col)) != _norm_for_compare(isolated_row.get(col))
        ]
        print(f"\n{cid}: entered_business_name={label['entered_business_name']!r} "
              f"entered_address={label['entered_address']!r}")
        print(f"  expected_entity_id={label['expected_entity_id']!r} expected_outcome={label['expected_outcome']!r}")
        print(f"  batch    : entity_id={batch_row.get('entity_id')!r} confidence={batch_row.get('confidence')!r} "
              f"resolution_notes={batch_row.get('resolution_notes')!r} pass={batch_row.get('pass')}")
        print(f"  isolated : entity_id={isolated_row.get('entity_id')!r} confidence={isolated_row.get('confidence')!r} "
              f"resolution_notes={isolated_row.get('resolution_notes')!r}")
        if mismatches:
            print(f"  *** DISCREPANCY: batch and isolated single-row runs differ on {mismatches} — "
                  f"this row's guardrail trace (Section 3) is NOT reliable evidence for the batch outcome. ***")
            discrepancies.append((cid, mismatches))
        else:
            print("  MATCH: isolated single-row run reproduces the batch result exactly.")

        rows[cid] = {"label": label, "batch": batch_row, "isolated": isolated_row}

    print(f"\nSummary: {len(TARGET_IDS) - len(discrepancies)}/{len(TARGET_IDS)} rows have isolated == batch. "
          f"Discrepant rows: {[c for c, _ in discrepancies] or 'none'}.")
    return rows, discrepancies


# ---------------------------------------------------------------------------
# Section 2: candidate evidence
# ---------------------------------------------------------------------------


def cvs_registry_rows(reference_df: pd.DataFrame) -> pd.DataFrame:
    """Every registry row whose normalized name contains the token CVS."""
    is_cvs = reference_df["registered_name"].apply(lambda n: "CVS" in normalize_name(n).split())
    return reference_df[is_cvs][["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"]]


def section_2(rows: dict, reference_df: pd.DataFrame):
    hr("SECTION 2 — Candidate evidence (raw fuzzy_match / RapidFuzz)")

    cvs_rows = cvs_registry_rows(reference_df)
    print(f"\nAll {len(cvs_rows)} registry rows whose normalized name contains token 'CVS':")
    print(cvs_rows.to_string(index=False))

    for cid in TARGET_IDS:
        label = rows[cid]["label"]
        name = label["entered_business_name"]
        expected_id = label["expected_entity_id"]
        lookup_name = expand_business_alias(name)

        # Full-registry ranking (top DEEP_TOP_N) — deeper than what the
        # pipeline itself requests (NUM_ALTERNATES=3), to see what's just
        # outside the pipeline's own cutoff.
        deep_candidates = fuzzy_match(lookup_name, reference_df, top_n=DEEP_TOP_N)
        # Exactly what process_complaints() itself asks for.
        pipeline_candidates = fuzzy_match(lookup_name, reference_df, top_n=pipeline_mod.NUM_ALTERNATES)

        print(f"\n{cid}: entered_business_name={name!r} lookup_name (post-alias-expand)={lookup_name!r}")
        print(f"  Top {DEEP_TOP_N} WRatio candidates (fuzzy_match top_n={DEEP_TOP_N}, diagnostic-only depth):")
        for i, c in enumerate(deep_candidates, 1):
            flag = "  <-- expected entity" if c.entity_id == expected_id else ""
            print(f"    {i:>2}. {c.entity_id}  {c.registered_name!r}  score={c.score}{flag}")

        print(f"  Candidates the real pipeline call actually sees (top_n={pipeline_mod.NUM_ALTERNATES}):")
        for i, c in enumerate(pipeline_candidates, 1):
            flag = "  <-- expected entity" if c.entity_id == expected_id else ""
            print(f"    {i}. {c.entity_id}  {c.registered_name!r}  score={c.score}{flag}")

        expected_row = reference_df[reference_df["entity_id"] == expected_id].iloc[0]
        expected_score = fuzz.WRatio(normalize_name(lookup_name), normalize_name(expected_row["registered_name"]))
        in_deep = any(c.entity_id == expected_id for c in deep_candidates)
        in_pipeline_topn = any(c.entity_id == expected_id for c in pipeline_candidates)
        if in_pipeline_topn:
            disposition = "present in the pipeline's own top-N — reached classify_match directly"
        elif in_deep:
            rank = next(i for i, c in enumerate(deep_candidates, 1) if c.entity_id == expected_id)
            disposition = (f"present in top-{DEEP_TOP_N} at rank {rank}, but EXCLUDED by the pipeline's "
                            f"own top_n={pipeline_mod.NUM_ALTERNATES} cutoff before classify_match ever runs")
        else:
            disposition = (f"absent from the top-{DEEP_TOP_N} raw WRatio ranking entirely — "
                            f"excluded by retrieval, not by any later guardrail")
        print(f"  Expected entity {expected_id} ({expected_row['registered_name']!r}) direct WRatio score: "
              f"{expected_score:.1f}. Disposition: {disposition}.")


# ---------------------------------------------------------------------------
# Section 3: guardrail trace via read-only monkeypatch instrumentation
# ---------------------------------------------------------------------------


@dataclass
class CallLog:
    events: list = field(default_factory=list)

    def record(self, fn_name, args_repr, kwargs_repr, result_repr):
        self.events.append(
            {"seq": len(self.events) + 1, "fn": fn_name, "args": args_repr, "kwargs": kwargs_repr, "result": result_repr}
        )


def _short(value, limit=140):
    s = repr(value)
    return s if len(s) <= limit else s[: limit - 3] + "..."


def _wrap(fn, log: CallLog, name, arg_formatter=None):
    def wrapped(*args, **kwargs):
        result = fn(*args, **kwargs)
        if arg_formatter is not None:
            args_repr, kwargs_repr = arg_formatter(args, kwargs)
        else:
            args_repr = [_short(a) for a in args]
            kwargs_repr = {k: _short(v) for k, v in kwargs.items()}
        log.record(name, args_repr, kwargs_repr, _short(result))
        return result

    wrapped.__wrapped__ = fn
    return wrapped


# Formatters that keep the trace readable for the calls that matter most —
# these only reshape what gets *printed*, they never change an argument or
# the real return value passed back to the caller.
def _fmt_distinctive_overlap(args, kwargs):
    input_tokens, ref_tokens = args[0], args[1]
    return [f"input_tokens={sorted(input_tokens)}", f"ref_tokens={sorted(ref_tokens)}"], {}


def _fmt_name_leads(args, kwargs):
    return [f"entered_name={args[0]!r}", f"candidate_name={args[1]!r}"], {}


def _fmt_token_set_ratio(args, kwargs):
    return [f"a={args[0]!r}", f"b={args[1]!r}"], {}


PIPELINE_PATCH_TARGETS = [
    "conflicts_with_entered_address",
    "lacks_distinctive_name_evidence",
    "disambiguate_by_address",
    "address_consistency_check",
    "find_colocated_businesses",
    "references_known_brand",
]
DISAMBIGUATE_PATCH_TARGETS = {
    "_distinctive_overlap": _fmt_distinctive_overlap,
    "_name_leads_candidate": _fmt_name_leads,
}


def traced_process_complaints(name: str, address: str, complaint_id: str, reference_df: pd.DataFrame):
    """Run process_complaints on one isolated row with every guardrail it
    calls (in src.pipeline and src.disambiguate) monkeypatched to a
    recording wrapper around the *real* function, then unpatched
    immediately after. Returns (result_row, CallLog). Only calls that
    actually fire during this single row's real execution appear in the log,
    in the real order they fired."""
    log = CallLog()
    originals = {}

    for attr in PIPELINE_PATCH_TARGETS:
        fn = getattr(pipeline_mod, attr)
        originals[("pipeline", attr)] = fn
        setattr(pipeline_mod, attr, _wrap(fn, log, attr))

    for attr, fmt in DISAMBIGUATE_PATCH_TARGETS.items():
        fn = getattr(disambiguate_mod, attr)
        originals[("disambiguate", attr)] = fn
        setattr(disambiguate_mod, attr, _wrap(fn, log, attr, arg_formatter=fmt))

    original_token_set_ratio = disambiguate_mod.fuzz.token_set_ratio
    disambiguate_mod.fuzz.token_set_ratio = _wrap(
        original_token_set_ratio, log, "fuzz.token_set_ratio (address scoring)", arg_formatter=_fmt_token_set_ratio
    )

    try:
        single_df = pd.DataFrame(
            [{"complaint_id": complaint_id, "entered_business_name": name, "entered_address": address}]
        )
        result = pipeline_mod.process_complaints(single_df, reference_df)
        return result.iloc[0].to_dict(), log
    finally:
        for (module_key, attr), fn in originals.items():
            module = pipeline_mod if module_key == "pipeline" else disambiguate_mod
            setattr(module, attr, fn)
        disambiguate_mod.fuzz.token_set_ratio = original_token_set_ratio


def section_3(rows: dict, reference_df: pd.DataFrame):
    hr("SECTION 3 — Guardrail trace (live monkeypatch capture, real execution order)")

    traces = {}
    for cid in TARGET_IDS:
        label = rows[cid]["label"]
        result, log = traced_process_complaints(
            label["entered_business_name"], label["entered_address"], cid, reference_df
        )
        traces[cid] = log
        print(f"\n{cid}: final entity_id={result.get('entity_id')!r} confidence={result.get('confidence')!r} "
              f"resolution_notes={result.get('resolution_notes')!r}")

        decisive_seq = None
        for ev in log.events:
            if ev["fn"] == "disambiguate_by_address":
                decisive_seq = ev["seq"] if ev["result"] == "None" else decisive_seq

        # Collapse the ~18,000-call _distinctive_overlap flood: report only
        # calls whose result had has_distinctive=True (the ones that actually
        # became a brand_candidate inside disambiguate_by_address), plus a
        # count of the rest, so the log stays legible without hiding evidence.
        overlap_true = [e for e in log.events if e["fn"] == "_distinctive_overlap" and e["result"].startswith("(True")]
        overlap_total = sum(1 for e in log.events if e["fn"] == "_distinctive_overlap")
        print(f"  _distinctive_overlap: {overlap_total} calls total inside disambiguate_by_address's Step 1 scan; "
              f"{len(overlap_true)} returned has_distinctive=True (became a brand_candidate).")

        for ev in log.events:
            if ev["fn"] == "_distinctive_overlap":
                continue  # summarized above; the raw flood adds no per-row signal
            marker = "  *** DECISIVE (first call whose return value changed the outcome) ***" if ev["seq"] == decisive_seq else ""
            print(f"  [{ev['seq']:>3}] {ev['fn']}(args={ev['args']}) -> {ev['result']}{marker}")

    return traces


# ---------------------------------------------------------------------------
# Section 4: address comparison
# ---------------------------------------------------------------------------


def section_4(rows: dict, reference_df: pd.DataFrame):
    hr("SECTION 4 — Address comparison")

    cvs_rows = cvs_registry_rows(reference_df)

    for cid in TARGET_IDS:
        label = rows[cid]["label"]
        entered_address = label["entered_address"]
        expected_id = label["expected_entity_id"]
        expected_row = reference_df[reference_df["entity_id"] == expected_id].iloc[0]

        entered_parsed = parse_address(entered_address)
        entered_std = standardize_address(entered_parsed)

        print(f"\n{cid}: raw entered_address={entered_address!r}")
        print(f"  standardized entered address: {entered_std!r}")
        print(f"  parsed components: {dict(entered_parsed)}")
        print(f"  expected CVS location: {expected_id} {expected_row['registered_name']!r} "
              f"@ {expected_row['address_line1']!r}, {expected_row['city']}, {expected_row['state']} {expected_row['zip']}")

        same_addr = cvs_rows[cvs_rows["address_line1"] == expected_row["address_line1"]]
        if len(same_addr) > 1:
            print(f"  {len(same_addr)} CVS-brand registry rows share this EXACT address_line1 "
                  f"(these are the ones that tie in disambiguate_by_address's address scoring):")
            for _, r in same_addr.iterrows():
                marker = " <-- expected" if r["entity_id"] == expected_id else " <-- competing duplicate"
                print(f"    {r['entity_id']}  {r['registered_name']!r}  business_type={r['business_type']!r}{marker}")
        else:
            print("  Exactly one CVS-brand registry row shares this address — no tie at this location.")

        batch_row = rows[cid]["batch"]
        selected_id = batch_row.get("entity_id") or batch_row.get("suggested_entity_id")
        if selected_id and selected_id != expected_id:
            sel_row = reference_df[reference_df["entity_id"] == selected_id]
            if len(sel_row):
                sel_row = sel_row.iloc[0]
                print(f"  Actual selected/vetoed candidate {selected_id} {sel_row['registered_name']!r} "
                      f"@ {sel_row['address_line1']!r} differs from expected — comparing:")
                ep = parse_address(sel_row["address_line1"])
                print(f"    expected AddressNumber={entered_parsed.get('AddressNumber')!r} vs "
                      f"selected-candidate registry AddressNumber={ep.get('AddressNumber')!r}")
        else:
            print("  No competing (non-expected) entity_id was ever selected or vetoed for this row — "
                  "the run ends with entity_id=None and no address mismatch against a wrong candidate.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    reference_df = pd.read_csv(REFERENCE_PATH)

    labels_by_id = {}
    for path in LABEL_FILES:
        for record in pd.read_csv(path).to_dict("records"):
            labels_by_id[record["complaint_id"]] = record
    missing = [cid for cid in TARGET_IDS if cid not in labels_by_id]
    if missing:
        print(f"FATAL: target complaint_id(s) not found in {LABEL_FILES}: {missing}")
        sys.exit(1)

    rows, discrepancies = section_1(labels_by_id, reference_df)
    section_2(rows, reference_df)
    section_3(rows, reference_df)
    section_4(rows, reference_df)

    hr("DONE")
    if discrepancies:
        print(f"WARNING: {len(discrepancies)} row(s) had a batch-vs-isolated discrepancy — see Section 1. "
              f"Their Section 3/4 traces describe the isolated run only.")
    else:
        print("All 6 rows: isolated single-row execution reproduced the batch evaluation exactly.")


if __name__ == "__main__":
    main()
