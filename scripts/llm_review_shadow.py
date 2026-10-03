"""Run the LLM shortlist picker in shadow and report. Changes no shipped outcome.

    PYTHONPATH=. .venv/bin/python scripts/llm_review_shadow.py [--out-dir docs/llm_shadow] \
        [--max-calls 50] [--model M] [--include-resolved] [--no-housing] \
        [--sections tenant,held,control,decisions] [--decisions PAIRS.csv ...] [--dry-run]

It runs `process_complaints` on the four Tier A files in eval/targets.json
against data/reference/dc_businesses.csv, then asks the model (src/llm_review.py)
to pick from the shortlist of every held row. Writes

    results.csv   one row per complaint sent: ids, expected outcome, the
                  pipeline's confidence, the shortlist ids and the llm_* columns
    summary.json  the measurements below
    REPORT.md     the same in prose; written only after a real run

Measurements, kept apart and never blended:

  held      Tier A rows expected REVIEW/NO_MATCH that the pipeline also held.
            None of them carries an expected_entity_id (they are ambiguous by
            design), so the right answer is "none" and any pick is an
            UNSUPPORTED PICK. Reports pick rate and the triage mix.
  control   (--include-resolved) Tier A rows expected HIGH/MEDIUM with an
            expected_entity_id. Reports correct pick, wrong pick, none, and
            whether the expected entity was on the shortlist at all. Rows the
            pipeline resolved are sent with the pipeline's answer hidden.
  tenant    data/synthetic/tenant_cases_v1.csv (read-only, not Tier A) through
            the housing lane. It has no expected party, so triage is reported
            against its `expected_q2_bucket`, with pick vs none counts. The
            storefront controls T019-T021 count apart, under --include-resolved.
  decisions (--decisions PAIRS.csv ...) pairs from scripts/export_labelled_pairs.py:
            agreement of the model's pick with the reviewer's choice.

Housing candidates need app.py's residential columns. `attach_housing_evidence`
below reproduces app.py's routing (attach_residential_evidence, without its
MEDIUM promotion) because app.py cannot be imported without Streamlit. It
duplicates that routing; the open app.py split should replace the copy.

Privacy: housing parties that look like natural persons are withheld from the
request (src.residential.is_individual_party) and shown as "[REDACTED
individual]" in every output file. Before anything is written, the script
checks the outputs for those names and refuses to write if one appears.

The key is OPENROUTER_API_KEY. Free accounts allow 50 requests a day, and
answers are cached in data/cache/llm_review_cache.json, so the same command
run on several days finishes the set at no extra cost: each run spends its
--max-calls on rows with no cached answer. `--dry-run` needs no key and makes
no network call; it prints the first two request payloads and the counts.
"""

import argparse
import json
import os
import sys
from collections import Counter

import pandas as pd

sys.path.insert(0, ".")
from src import llm_review as lr  # noqa: E402
from src.pipeline import process_complaints  # noqa: E402
from src.residential import is_residential_complaint  # noqa: E402
from src.residential_sources import build_index, sources_version  # noqa: E402
from src.review import ReviewContext  # noqa: E402

REFERENCE_PATH = "data/reference/dc_businesses.csv"
TARGETS_PATH = "eval/targets.json"
TENANT_PATH = "data/synthetic/tenant_cases_v1.csv"
EXTRA_POOL = ("data/synthetic/eval_stress_cases_v1_150.csv", "data/synthetic/sample_complaints.csv")
HELD = set(lr.HELD_CONFIDENCE)
RESOLVED = {"HIGH", "MEDIUM"}
SECTIONS = ("tenant", "held", "control", "decisions")


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


def _read(path: str) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    return frame.rename(columns={"case_id": "complaint_id", "entered_name": "entered_business_name"})


def _has_entity(value) -> bool:
    return value is not None and pd.notna(value) and str(value).strip() != ""


def attach_housing_evidence(result: pd.DataFrame, index) -> pd.DataFrame:
    """Add app.py's residential_* columns to pipeline output.

    Same routing as app.py::attach_residential_evidence: a residential
    complaint with no resolved entity gets the property's parties (and the
    other-quadrant forms of its address when it has none); a held storefront
    row gets the parties on file at its address as leads. Unlike app.py this
    never promotes a row's confidence.
    """
    from src.residential import candidates_to_json

    out = result.copy()
    routed, candidates_json, alternatives, leads_json = [], [], [], []
    for _, row in out.iterrows():
        resolved = _has_entity(row.get("entity_id"))
        is_residential = is_residential_complaint(row) and not resolved
        candidates = index.lookup_complaint(row) if is_residential and index is not None else []
        quadrants = ()
        if is_residential and index is not None and not candidates:
            quadrants = index.quadrant_alternatives(row.get("entered_address", row.get("premise_address", "")))
        leads = []
        if not is_residential and not resolved and str(row.get("confidence", "")) in HELD and index is not None:
            leads = index.lookup_complaint(row)
        routed.append(is_residential)
        candidates_json.append(candidates_to_json(candidates))
        alternatives.append("; ".join(quadrants))
        leads_json.append(candidates_to_json(leads))
    out["residential_routed"] = routed
    out["residential_candidates"] = candidates_json
    out["residential_quadrant_alternatives"] = alternatives
    out["residential_address_leads"] = leads_json
    return out


def _run_pipeline(frame: pd.DataFrame, reference: pd.DataFrame, index) -> pd.DataFrame:
    columns = ["complaint_id", "entered_business_name", "entered_address"]
    if "complaint_category" in frame.columns:
        columns.append("complaint_category")
    result = process_complaints(frame[columns].reset_index(drop=True), reference)
    return attach_housing_evidence(result, index)


def build_inputs(args, reference: pd.DataFrame, index):
    """The frame to send and, per row, the expectation it is measured against."""
    sections = set(args.sections)
    send_rows, meta = [], {}
    notes = {"expected_held_resolved_by_pipeline": 0, "tenant_resolved_not_sent": []}

    def add(section, result_row, expected):
        key = f"{section}|{expected['suite']}:{expected['complaint_id']}"
        send_rows.append(result_row.rename(key))
        meta[key] = {"section": section, **expected}

    if "tenant" in sections and not args.no_housing:
        tenant = _read(TENANT_PATH)
        result = _run_pipeline(tenant, reference, index)
        for (_, exp), (_, res) in zip(tenant.iterrows(), result.iterrows()):
            confidence = str(res["confidence"])
            expected = {
                "suite": "tenant_cases_v1",
                "complaint_id": exp["complaint_id"],
                "expected_outcome": exp["expected_outcome"],
                "expected_entity_id": exp["expected_entity_id"],
                "expected_q2_bucket": exp["expected_q2_bucket"],
            }
            if confidence in HELD:
                add("tenant", res, expected)
            elif exp["expected_entity_id"] and args.include_resolved:
                add("tenant_control", res, expected)
            else:
                notes["tenant_resolved_not_sent"].append(f"{exp['complaint_id']}:{confidence}")

    if sections & {"held", "control"}:
        with open(TARGETS_PATH, encoding="utf-8") as handle:
            tier_a_paths = json.load(handle)["tier_a"]
        tier = pd.concat(
            [pd.read_csv(p, dtype=str, keep_default_na=False).assign(suite=os.path.splitext(os.path.basename(p))[0])
             for p in tier_a_paths],
            ignore_index=True,
        )
        raw_ids = tier["complaint_id"].copy()
        tier["complaint_id"] = tier["suite"] + ":" + tier["complaint_id"]
        result = _run_pipeline(tier, reference, index)
        for i in range(len(tier)):
            exp, res = tier.iloc[i], result.iloc[i]
            expected = {
                "suite": exp["suite"],
                "complaint_id": raw_ids.iloc[i],
                "expected_outcome": exp["expected_outcome"],
                "expected_entity_id": exp["expected_entity_id"],
                "expected_q2_bucket": "",
            }
            if exp["expected_outcome"] in HELD:
                if str(res["confidence"]) in HELD:
                    if "held" in sections:
                        add("held", res, expected)
                else:
                    notes["expected_held_resolved_by_pipeline"] += 1
            elif "control" in sections and args.include_resolved and exp["expected_entity_id"]:
                add("control", res, expected)

    if "decisions" in sections and args.decisions:
        decisions = pd.concat([pd.read_csv(p, dtype=str, keep_default_na=False) for p in args.decisions])
        decisions = decisions[decisions["label"] == "1"]
        with open(TARGETS_PATH, encoding="utf-8") as handle:
            sources = {os.path.splitext(os.path.basename(p))[0]: p for p in json.load(handle)["tier_a"] + list(EXTRA_POOL)}
        picked = []
        for d in decisions.itertuples(index=False):
            if d.dataset not in sources:
                continue
            source = _read(sources[d.dataset])
            match = source[source["complaint_id"] == d.row_key]
            if len(match):
                picked.append({"complaint_id": d.row_key, "suite": d.dataset,
                               "entered_business_name": match.iloc[0]["entered_business_name"],
                               "entered_address": match.iloc[0]["entered_address"],
                               "expected_entity_id": d.candidate_entity_id})
        if picked:
            frame = pd.DataFrame(picked)
            result = _run_pipeline(frame, reference, index)
            for (_, exp), (_, res) in zip(frame.iterrows(), result.iterrows()):
                if str(res["confidence"]) in HELD:
                    add("decisions", res, {"suite": exp["suite"], "complaint_id": exp["complaint_id"],
                                           "expected_outcome": "REVIEWER",
                                           "expected_entity_id": exp["expected_entity_id"],
                                           "expected_q2_bucket": ""})

    send = pd.DataFrame(send_rows) if send_rows else pd.DataFrame()
    return send, meta, notes


# --------------------------------------------------------------------------
# Measurements
# --------------------------------------------------------------------------


def _pick(record) -> bool:
    return bool(record["llm_choice_entity_id"] or record["llm_choice_party_id"])


def _status_counts(records) -> dict:
    return dict(Counter(r["llm_status"] for r in records))


def _picked_expected(record, expected_id: str) -> bool:
    return bool(expected_id) and record["llm_choice_entity_id"] == expected_id


def summarise_held(rows) -> dict:
    """Held rows. With no expected entity the only right answer is "none"."""
    answered = [r for r in rows if r["llm_status"] == lr.STATUS_OK]
    picks = [r for r in answered if _pick(r)]
    with_expected = [r for r in answered if r["expected_entity_id"]]
    return {
        "rows": len(rows),
        "status": _status_counts(rows),
        "answered": len(answered),
        "picks": len(picks),
        "none": len(answered) - len(picks),
        "pick_rate": round(len(picks) / len(answered), 3) if answered else None,
        "unsupported_picks": len([r for r in picks if not r["expected_entity_id"]]),
        "rows_with_expected_entity": len(with_expected),
        "triage": dict(Counter(r["llm_triage"] for r in answered)),
    }


def summarise_control(rows) -> dict:
    """Positive control. Wrong picks and missed picks are separate numbers."""
    answered = [r for r in rows if r["llm_status"] == lr.STATUS_OK]
    on_list = [r for r in answered if r["expected_on_shortlist"]]
    correct = [r for r in answered if _picked_expected(r, r["expected_entity_id"])]
    wrong = [r for r in answered if _pick(r) and not _picked_expected(r, r["expected_entity_id"])]
    none = [r for r in answered if not _pick(r)]
    return {
        "rows": len(rows),
        "status": _status_counts(rows),
        "answered": len(answered),
        "expected_on_shortlist": len(on_list),
        "correct_pick": len(correct),
        "wrong_pick": len(wrong),
        "none": len(none),
        "missed_pick": len([r for r in none if r["expected_on_shortlist"]]),
        "none_expected_not_on_shortlist": len([r for r in none if not r["expected_on_shortlist"]]),
        "triage": dict(Counter(r["llm_triage"] for r in answered)),
    }


def summarise_tenant(rows) -> dict:
    """Housing lane against `expected_q2_bucket`; no party is expected."""
    by_bucket = {}
    for bucket in sorted({r["expected_q2_bucket"] for r in rows}):
        part = [r for r in rows if r["expected_q2_bucket"] == bucket]
        answered = [r for r in part if r["llm_status"] == lr.STATUS_OK]
        by_bucket[bucket] = {
            "rows": len(part),
            "status": _status_counts(part),
            "picks": len([r for r in answered if _pick(r)]),
            "none": len([r for r in answered if not _pick(r)]),
            "triage": dict(Counter(r["llm_triage"] for r in answered)),
            "complaints": {r["complaint_id"]: r["llm_triage"] or r["llm_status"] for r in part},
        }
    return by_bucket


def summarise_decisions(rows) -> dict:
    answered = [r for r in rows if r["llm_status"] == lr.STATUS_OK]
    agree = [r for r in answered if _picked_expected(r, r["expected_entity_id"])]
    wrong = [r for r in answered if _pick(r) and not _picked_expected(r, r["expected_entity_id"])]
    return {
        "rows": len(rows),
        "status": _status_counts(rows),
        "answered": len(answered),
        "agree_with_reviewer": len(agree),
        "picked_a_different_entity": len(wrong),
        "answered_none": len(answered) - len(agree) - len(wrong),
        "reviewer_choice_on_shortlist": len([r for r in rows if r["expected_on_shortlist"]]),
    }


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------


def report_markdown(summary: dict) -> str:
    def block(title, data):
        return f"## {title}\n\n```json\n{json.dumps(data, indent=2)}\n```\n"

    lines = [
        "# LLM shortlist picker, shadow run\n",
        f"Model `{summary['model']}`, prompt `{summary['prompt_version']}`. The pass writes llm_* columns only; "
        "no pipeline decision changed.\n",
        "Held-row picks, wrong picks and missed picks are separate numbers. Storefront and housing are never blended.\n",
    ]
    for title, key in (
        ("Held rows (storefront; every pick is unsupported)", "held"),
        ("Positive control (storefront)", "control"),
        ("Housing lane, tenant_cases_v1, by expected_q2_bucket", "tenant"),
        ("Storefront controls inside tenant_cases_v1", "tenant_control"),
        ("Agreement with reviewer decisions", "decisions"),
    ):
        if summary.get(key):
            lines.append(block(title, summary[key]))
    lines.append(block("Run", summary["run"]))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", default="docs/llm_shadow")
    parser.add_argument("--max-calls", type=int, default=lr.DEFAULT_MAX_CALLS,
                        help="Cap on uncached requests this run (free tier: 50 a day)")
    parser.add_argument("--model", default=None, help="Default: OAG_LLM_MODEL, else " + lr.DEFAULT_MODEL)
    parser.add_argument("--include-resolved", action="store_true",
                        help="Also send rows expected HIGH/MEDIUM with an expected entity (positive control)")
    parser.add_argument("--no-housing", action="store_true", help="Skip the tenant_cases_v1 housing section")
    parser.add_argument("--sections", default=",".join(SECTIONS),
                        help="Comma list of: " + ", ".join(SECTIONS) + ". Order sets which rows spend the daily quota first")
    parser.add_argument("--decisions", nargs="*", default=[], help="pairs CSVs from export_labelled_pairs.py")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the first two request payloads and the row counts; no network call, no key")
    args = parser.parse_args()
    args.sections = [s.strip() for s in args.sections.split(",") if s.strip()]
    unknown = set(args.sections) - set(SECTIONS)
    if unknown:
        parser.error(f"unknown section(s): {sorted(unknown)}")

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not args.dry_run and not api_key:
        print("OPENROUTER_API_KEY is not set. Export it and re-run, or use --dry-run to inspect the requests.")
        return 2
    model = args.model or os.environ.get("OAG_LLM_MODEL") or lr.DEFAULT_MODEL

    reference = pd.read_csv(REFERENCE_PATH)
    print("Building the residential index ...", flush=True)
    index = build_index()
    if index is None:
        print("No residential source files found; the housing lane and address leads are empty.")
    stat = os.stat(REFERENCE_PATH)
    snapshot_id = f"{REFERENCE_PATH}:{stat.st_size}:{stat.st_mtime_ns}|{sources_version()}"

    send, meta, notes = build_inputs(args, reference, index)
    context = ReviewContext.build(reference)
    prepared = {p.idx: p for p in lr.prepare_rows(send, reference, model, context, True, snapshot_id)} if len(send) else {}
    all_redacted = sorted({n for p in prepared.values() for n in p.held_names})
    bodies = "\n".join(json.dumps(p.body) for p in prepared.values())
    leaks = lr.leaked_names(bodies, all_redacted)
    if leaks:
        print(f"Privacy check failed: {len(leaks)} redacted name(s) appear in a request. Nothing sent.")
        return 3

    cache = lr._load_cache()
    sendable = [p for p in prepared.values() if p.sendable]
    cached = [p for p in sendable if p.key in cache]
    counts = {
        "rows_considered": len(prepared),
        "by_section": dict(Counter(meta[k]["section"] for k in prepared)),
        "by_lane": dict(Counter(p.lane for p in prepared.values())),
        "no_candidates": len(prepared) - len(sendable),
        "sendable": len(sendable),
        "cached": len(cached),
        "uncached": len(sendable) - len(cached),
        "uncached_this_run": min(len(sendable) - len(cached), args.max_calls),
        **notes,
    }

    if args.dry_run:
        shown = [p for p in sendable][:2]
        housing = next((p for p in sendable if p.lane == lr.LANE_HOUSING and p not in shown), None)
        printed_system = set()
        for label, p in [(f"payload {i + 1}", p) for i, p in enumerate(shown)] + ([("first housing payload", housing)] if housing else []):
            print(f"\n=== {label}: {meta[p.idx]['section']} {meta[p.idx]['suite']}:{meta[p.idx]['complaint_id']} lane={p.lane} "
                  f"shortlist={len(p.items)} of {p.total} ===")
            print({k: v for k, v in p.body.items() if k != "messages"})
            for message in p.body["messages"]:
                if message["role"] == "system":
                    if message["content"] in printed_system:
                        print(f"--- system --- (same {p.lane} prompt as above)")
                        continue
                    printed_system.add(message["content"])
                print(f"--- {message['role']} ---\n{message['content']}")
        print("\nAllowed fields only: entered name, entered address, held reason, and per candidate "
              "its name, address, source and role (individuals: role and source only).")
        print(f"Privacy check: {len(all_redacted)} redacted name(s) found across {len(prepared)} requests; 0 appear in any request body.")
        print("\nCounts:\n" + json.dumps(counts, indent=2))
        return 0

    reviewed = lr.review_shortlists(
        send, reference, api_key=api_key, model=model, max_calls=args.max_calls, context=context,
        snapshot_id=snapshot_id, include_resolved=True,
    ) if len(send) else pd.DataFrame(columns=lr.OUTPUT_COLUMNS)

    records = []
    for key in send.index:
        p, m = prepared[key], meta[key]
        llm = reviewed.loc[key].to_dict() if key in reviewed.index else {c: "" for c in lr.OUTPUT_COLUMNS}
        if not llm["llm_status"]:
            llm["llm_status"] = lr.STATUS_NOT_SENT
        ids = [i.candidate_id for i in p.items]
        records.append({
            **m,
            "pipeline_confidence": send.loc[key, "confidence"],
            "shortlist_ids": ";".join(ids),
            "shortlist_size": len(ids),
            "shortlist_total": p.total,
            "expected_on_shortlist": bool(m["expected_entity_id"]) and m["expected_entity_id"] in {i.entity_id for i in p.items},
            **llm,
        })

    def part(*sections):
        return [r for r in records if r["section"] in sections]

    summary = {
        "model": model,
        "prompt_version": lr.PROMPT_VERSION,
        "held": summarise_held(part("held")) if part("held") else None,
        "control": summarise_control(part("control")) if part("control") else None,
        "tenant": summarise_tenant(part("tenant")) if part("tenant") else None,
        "tenant_control": summarise_control(part("tenant_control")) if part("tenant_control") else None,
        "decisions": summarise_decisions(part("decisions")) if part("decisions") else None,
        "run": {**counts, "status": _status_counts(records), "max_calls": args.max_calls,
                "complete": all(r["llm_status"] in (lr.STATUS_OK, lr.STATUS_INVALID, lr.STATUS_NO_CANDIDATES) for r in records)},
    }
    results = pd.DataFrame(records)
    csv_text = results.to_csv(index=False)
    real_run = any(r["llm_status"] in (lr.STATUS_OK, lr.STATUS_INVALID) for r in records)
    report = report_markdown(summary) if real_run else ""
    outputs = csv_text + json.dumps(summary) + report
    leaks = lr.leaked_names(outputs, all_redacted)
    if leaks:
        print(f"Privacy check failed: {len(leaks)} redacted name(s) appear in the outputs. Nothing written.")
        return 3

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "results.csv"), "w", encoding="utf-8", newline="") as handle:
        handle.write(csv_text)
    with open(os.path.join(args.out_dir, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    if real_run:
        with open(os.path.join(args.out_dir, "REPORT.md"), "w", encoding="utf-8") as handle:
            handle.write(report)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
