"""Build the stress-set per-row report from data/synthetic/eval_stress_cases_v1_150.csv.

Read-only against every protected path. Runs the pipeline over the 150 stress
rows and records, per row, not just what confidence came out but *which route
produced it* -- so a reviewer ruling on a disagreement is ruling on the
algorithm's actual behaviour rather than on a summary of it.

    PYTHONPATH=. .venv/bin/python scripts/build_stress_set_report.py

Writes docs/tasks/STRESS_SET_ROW_REPORT.csv, which is regenerable output, not
source. docs/tasks/HANDOFF_2026-08-24.md is the docket that consumes it and
says to regenerate after every item so the per-row evidence stays current;
docs/tasks/STRESS_SET_DECISIONS.md explains how the set got its labels and what
each finding_class asks of the reviewer.

Regenerate only from a clean tree. This runs the live pipeline, so running it
over uncommitted src/ changes bakes an uncommitted state into a tracked file.

The set is not "Tier C" -- EVAL.md uses Tier C for the Effort metrics. The
docstring this replaces named a `build_tierc_worksheet.py` and a
`TIERC_CONFIDENCE_RUBRIC_AND_ADJUDICATION.md`; neither has ever existed in this
repo's history.
"""

import re
from collections import Counter

import pandas as pd

from src.aliases import expand_business_alias
from src.clean_names import (
    build_name_choices,
    classify_match,
    fuzzy_match,
    token_document_frequency,
    token_name_index,
)
from src.disambiguate import (
    address_consistency_check,
    build_address_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    build_street_suffix_index,
    conflicts_with_entered_address,
    disambiguate_by_address,
    lacks_distinctive_name_evidence,
)
from src.entity_group_mapping import DEFAULT_MAPPING_PATH, load_approved_mapping
from src.pipeline import process_complaints

LABELS = "data/synthetic/eval_stress_cases_v1_150.csv"
REFERENCE = "data/reference/dc_businesses.csv"
OUT = "docs/tasks/STRESS_SET_ROW_REPORT.csv"


def _s(value) -> str:
    """'' for None/NaN, str otherwise. A None written into a pandas object
    column comes back as NaN, which is *truthy* -- `value or ""` silently keeps
    it and every by_id lookup downstream misses."""
    if value is None or (isinstance(value, float) and value != value):
        return ""
    return str(value)

# scripts/build_stress_cases_150.py builds its "minor address imperfection" with
# unanchored str.replace("ST", "Street") / ("AVE", "Avenue") / ("ST", "St."),
# which fires *inside* STREET and AVENUE. No consumer types these.
MANGLED = re.compile(r"StreetREET|AvenueNUE|St\.REET", re.IGNORECASE)

_PUNCT = re.compile(r"[^A-Z0-9]")
_ABBREV = {
    "NORTHWEST": "NW", "NORTHEAST": "NE", "SOUTHEAST": "SE", "SOUTHWEST": "SW",
    "STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "PLACE": "PL",
    "BOULEVARD": "BLVD", "DRIVE": "DR", "TERRACE": "TER", "COURT": "CT",
    "LANE": "LN", "CIRCLE": "CIR", "SUITE": "STE",
}


def address_delta(entered: str, registry: str) -> str:
    """How the entered address differs from the registry's, as a reviewer would
    describe it. This is the evidence the 'is cosmetic variance grounds for
    MEDIUM?' ruling rests on, so it reports the difference rather than the
    pipeline's verdict on the difference."""
    e, g = entered.upper().strip(), registry.upper().strip()
    if e == g:
        return "identical"
    if MANGLED.search(entered):
        return "MANGLED by the generator"
    if _PUNCT.sub("", e) == _PUNCT.sub("", g):
        return "punctuation/spacing only"
    # Fold *both* sides: the registry is not consistently abbreviated either
    # ("300 NEW JERSEY AVENUE NW" alongside "1629 K ST NW"), so folding only the
    # entered side reports a spelled-out quadrant as a material difference.
    def fold(text: str) -> str:
        for long_form, short in _ABBREV.items():
            text = re.sub(rf"\b{long_form}\b", short, text)
        return _PUNCT.sub("", text)

    fn, gn = fold(e), fold(g)
    if fn == gn:
        return "abbreviation spelled out"
    if gn and gn in fn:
        return "extra token (suite/floor/noise)"
    if fn and fn in gn:
        return "token dropped"
    return "differs materially"


def classify_finding(row) -> tuple[str, str]:
    """(finding_class, what the class asks of the reviewer).

    Order matters: a defect in the *input row* is diagnosed before any question
    about the rubric, because a reviewer should never be asked to rule on
    '19 O StreetREET SW'.
    """
    if row["agrees"] == "YES":
        return "agree", ""
    lab, got = row["label_confidence"], row["pipeline_confidence"]

    if row["address_delta"] == "MANGLED by the generator":
        return "D1_generator_mangled_address", "no ruling - fix the generator, regenerate the row"
    if row["resolution_note"] == "registry_address_unverifiable":
        return "D2_registry_address_is_junk", "no ruling - the registry row has no usable address"
    if lab == "MEDIUM" and row["address_delta"] in ("identical", "punctuation/spacing only"):
        if row["name_is_verbatim"] == "YES":
            return "D3_label_medium_but_nothing_perturbed", "no ruling - name and address are both verbatim"
        return "Q5_conversational_name", "RULE: does conversational phrasing of an exact name justify MEDIUM?"
    if lab == "NO_MATCH" and row["pipeline_entity_id"]:
        return "D4_label_says_absent_but_pipeline_resolved_it", "RULE: the label's premise is false - is this out of scope, or MEDIUM?"

    if lab == "REVIEW" and got == "HIGH":
        return "P1_pipeline_over_resolves", "pipeline defect - do not adopt as expected"

    if lab == "MEDIUM" and got == "HIGH":
        return "Q1_cosmetic_variance", "RULE: does correctly-normalised formatting variance justify MEDIUM?"
    if lab == "NO_MATCH" and got in ("REVIEW", "MEDIUM"):
        if row["colocated_lead"]:
            return "Q3_absent_but_colocated_lead", "RULE: does a real business at the entered address make it REVIEW?"
        return "Q2_absent_no_corroboration", "RULE: NO_MATCH or REVIEW when nothing corroborates and nothing contradicts?"
    if lab == "REVIEW" and got == "NO_MATCH":
        return "Q4_bare_word_no_street", "RULE: is a bare category word with a neighbourhood REVIEW or NO_MATCH?"
    return "U_unclassified", "needs a look"


def main():
    labels = pd.read_csv(LABELS, keep_default_na=False)
    reference = pd.read_csv(REFERENCE)

    # The stress set does not follow data/synthetic/EVAL_CSV_SPEC.md, so its
    # columns are translated here rather than in the (protected) scorer.
    complaints = pd.DataFrame({
        "complaint_id": labels["case_id"],
        "entered_business_name": labels["entered_name"],
        "entered_address": labels["entered_address"],
    })
    result = process_complaints(complaints, reference)

    by_id = {r.entity_id: r for r in reference.itertuples(index=False)}
    name_choices = build_name_choices(reference)
    doc_freq = token_document_frequency(reference)
    name_index = token_name_index(reference)
    suffix_index = build_street_suffix_index(reference)
    address_index = build_address_index(reference)
    registry_tokens = build_registry_token_index(reference)
    phrase_index = build_phrase_index(name_index)
    overlap_index = build_overlap_index(reference, doc_freq, registry_tokens)
    mapping = load_approved_mapping(DEFAULT_MAPPING_PATH, reference)

    rows = []
    for lab, res in zip(labels.itertuples(index=False), result.itertuples(index=False)):
        lookup = expand_business_alias(lab.entered_name)
        candidates = fuzzy_match(lookup, reference, top_n=5, name_choices=name_choices)
        _, _, name_band = classify_match(candidates, lookup)
        top = candidates[0] if candidates else None
        second = candidates[1] if len(candidates) > 1 else None

        # Replicate pipeline.py's two pre-nets, because both can knock a
        # HIGH/MEDIUM name band down to REVIEW and thereby *open* the address
        # rescue. Without this the worksheet reports S1025 as reaching HIGH
        # straight off a MEDIUM name band, which no route can do.
        pre_net = ""
        working_band = name_band
        top_row = by_id.get(top.entity_id) if top else None
        if name_band in ("HIGH", "MEDIUM") and top_row is not None:
            if conflicts_with_entered_address(lab.entered_address, top_row, reference):
                pre_net, working_band = "quadrant_conflict", "REVIEW"
            elif lacks_distinctive_name_evidence(lookup, top_row, doc_freq):
                pre_net, working_band = "lacks_distinctive_name_evidence", "REVIEW"

        # Re-run the address rescue on its own so the worksheet can say whether
        # a row's confidence came from the name score or from the address --
        # pipeline.py:253 assigns resolved.confidence wholesale, so the rescue
        # can *raise* confidence, which the name-band column alone would hide.
        rescue = None
        if working_band in ("REVIEW", "NO_MATCH"):
            rescue = disambiguate_by_address(
                lookup, lab.entered_address, reference,
                doc_freq=doc_freq, name_index=name_index, address_index=address_index,
                mapping=mapping, registry_tokens=registry_tokens, phrase_index=phrase_index,
                overlap_index=overlap_index, reference_by_id=by_id,
            )

        final_id = _s(res.entity_id)
        vetoed_id = _s(res.suggested_entity_id)
        # Whose address `registry_address` is matters: on a row where nothing
        # resolved and nothing was vetoed, the only address available belongs to
        # a fuzzy candidate the pipeline never accepted, and an address_delta
        # against it reads as a finding about the row when it is not one.
        if final_id:
            probe_id, probe_kind = final_id, "resolved"
        elif vetoed_id:
            probe_id, probe_kind = vetoed_id, "vetoed"
        elif top is not None:
            probe_id, probe_kind = top.entity_id, "top_rejected_candidate"
        else:
            probe_id, probe_kind = "", ""
        matched = by_id.get(probe_id)
        registry_address = matched.address_line1 if matched is not None else ""
        verdict = (
            address_consistency_check(lab.entered_address, registry_address, suffix_index)
            if matched is not None else ""
        )

        if rescue is not None:
            route = f"address_rescue -> {rescue.confidence}"
            if pre_net:
                route = f"veto:{pre_net} then " + route
            if _s(res.resolution_notes):
                # A safety net after the rescue can still take the row back
                # down; reporting only the rescue's output would read as though
                # the rescue's confidence survived.
                route += f" then veto:{_s(res.resolution_notes)}"
        elif pre_net:
            route = f"veto:{pre_net}"
        elif _s(res.resolution_notes):
            route = f"safety_net_veto: {_s(res.resolution_notes)}"
        elif name_band == "HIGH" and res.confidence == "MEDIUM":
            # Derived from the verdict rather than named: two verdicts now
            # demote HIGH -> MEDIUM (house_number_mismatch and suite_conflict),
            # and the stage-5 intersection cap reaches this branch with an "ok"
            # verdict. Hardcoding one of them mislabels the other two.
            if verdict in ("house_number_mismatch", "suite_conflict"):
                route = f"name_HIGH demoted by {verdict}"
            else:
                route = "name_HIGH demoted after address check returned "
                route += verdict or "no verdict"
        elif res.confidence == "REVIEW" and not final_id and working_band in ("REVIEW", "NO_MATCH"):
            route = "unresolved (co-located lead)" if _s(res.address_registered_businesses) else "unresolved"
        else:
            route = f"name_score_band ({name_band})"

        label_conf = lab.expected_confidence
        label_id = lab.expected_entity_id or ""
        conf_ok = res.confidence == label_conf
        # Mirrors scripts/eval_against_labels.py: entity is only judged on rows
        # whose label asserts one.
        id_ok = True if label_conf in ("REVIEW", "NO_MATCH") else (final_id == label_id)

        row = {
            "case_id": lab.case_id,
            "category": lab.category,
            "entered_name": lab.entered_name,
            "entered_address": lab.entered_address,
            "label_confidence": label_conf,
            "pipeline_confidence": res.confidence,
            "agrees": "YES" if (conf_ok and id_ok) else "NO",
            "route_to_confidence": route,
            "name_band_before_address": name_band,
            "pre_net_veto": pre_net,
            "top_candidate_name": top.registered_name if top else "",
            "top_score": round(top.score, 1) if top else "",
            "second_candidate_name": second.registered_name if second else "",
            "score_gap_to_2nd": round(top.score - second.score, 1) if (top and second) else "",
            "address_verdict": verdict,
            "address_delta": (
                address_delta(lab.entered_address, registry_address)
                if registry_address and probe_kind != "top_rejected_candidate" else ""
            ),
            "label_entity_id": label_id,
            "pipeline_entity_id": final_id,
            "pipeline_matched_name": _s(res.suggested_name),
            "registry_address": registry_address,
            "registry_address_is_for": probe_kind,
            # Did the generator perturb the *name* at all? A verbatim name beside a
            # verbatim address means the row tests nothing.
            "name_is_verbatim": (
                "YES" if matched is not None
                and str(lab.entered_name).strip().upper() == str(matched.registered_name).strip().upper()
                else "NO"
            ),
            "suggested_entity_id": vetoed_id,
            "resolution_note": _s(res.resolution_notes),
            "colocated_lead": _s(res.address_registered_businesses)[:160],
        }
        row["finding_class"], row["asks_of_reviewer"] = classify_finding(row)
        row["YOUR_RULING"] = ""       # KEEP_LABEL | ADOPT_PIPELINE | DROP_ROW | REGENERATE
        row["YOUR_NOTE"] = ""
        rows.append(row)

    out = pd.DataFrame(rows)
    # Disagreements first, grouped by what they ask -- the worksheet is meant to
    # be worked top-down, and a class is meant to be ruled on as a class.
    out["_order"] = out["finding_class"].map(lambda c: (c == "agree", c))
    out = out.sort_values(["_order", "case_id"]).drop(columns="_order")
    out.to_csv(OUT, index=False)

    agree = int((out["agrees"] == "YES").sum())
    print(f"{OUT}\n  {agree}/150 agree, {150 - agree} disagree\n")
    print(pd.crosstab(out["label_confidence"], out["pipeline_confidence"], margins=True).to_string())
    print("\nfinding_class:")
    for cls, n in Counter(out["finding_class"]).most_common():
        ask = out.loc[out["finding_class"] == cls, "asks_of_reviewer"].iloc[0]
        print(f"  {n:4d}  {cls:42s} {ask}")


if __name__ == "__main__":
    main()
