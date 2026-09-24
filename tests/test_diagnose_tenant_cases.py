"""Tests for scripts/diagnose_tenant_cases.py (TASK-TENANT-1).

Two things in that script are load-bearing enough to need a regression test:

- `is_individual_party`/`looks_corporate`: the privacy redaction the brief's
  directive requires ("never write a real landlord's name into a doc, CSV, or
  commit"). RentRegistry leaves `entity_type` blank for every one of its
  45,831 rows (measured directly against
  data/reference/dc_rentregistry_relationships.csv.gz), so the name-shape
  fallback is not a nicety -- it is the only thing standing between this
  script's output and a real name.
- `q1_bucket`: the four-way split the Q1 table reports counts against. A
  wrong bucket boundary here would silently misreport the unsafe rate the
  brief compares to the 15.7% prior.

Each test is written to fail under the specific ablation named in its
docstring, per this repo's verify-diagnosis discipline: a test that would
pass whether or not the logic under test does its job proves nothing.
"""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "diagnose_tenant_cases.py"
_SPEC = importlib.util.spec_from_file_location("diagnose_tenant_cases", _SCRIPT)
dtc = importlib.util.module_from_spec(_SPEC)
sys.path.insert(0, str(_ROOT))
_SPEC.loader.exec_module(dtc)


def _candidate(entity_type="", party_name=""):
    return SimpleNamespace(entity_type=entity_type, party_name=party_name)


# --- looks_corporate ---------------------------------------------------------

def test_looks_corporate_recognizes_common_suffixes():
    assert dtc.looks_corporate("Skyline Apartments Management LLC")
    assert dtc.looks_corporate("EASTGATE FAMILY GP, L.L.C.")
    assert dtc.looks_corporate("Redwood Communities, Inc.")
    assert dtc.looks_corporate("C T Corporation System")


def test_looks_corporate_rejects_plain_personal_names():
    # Ablation: a version of looks_corporate that returns True unconditionally
    # (or that matches on any token at all rather than a real suffix list)
    # would pass this test only by accident. These are exactly the RentRegistry
    # `property_owner` name shapes measured in the corpus (first-name/last-name,
    # no organizational marker).
    assert not dtc.looks_corporate("Alfredo  Cupe")
    assert not dtc.looks_corporate("Nathan Volman")
    assert not dtc.looks_corporate("Patricia McDuffie")


# --- is_individual_party -----------------------------------------------------

def test_bbl_sole_proprietorship_is_always_redacted_even_with_a_corporate_looking_name():
    # entity_type is authoritative for BBL rows -- must win over the name-shape
    # fallback. Ablation: dropping the entity_type check (falling straight to
    # looks_corporate) would show this name because it contains "Realty".
    assert dtc.is_individual_party("Sole Proprietorship", "Jane Realty Doe")


def test_bbl_general_partnership_is_redacted():
    assert dtc.is_individual_party("General Partnership", "Smith and Jones")


def test_bbl_llc_entity_type_is_not_redacted():
    assert not dtc.is_individual_party("Limited Liability Company (LLC)", "C.B. Thornton Realty")


def test_rentregistry_blank_entity_type_corporate_name_is_shown():
    # This is the RentRegistry shape: entity_type is always "". Ablation: a
    # fallback that redacts everything when entity_type is blank (the bug
    # this script fixes relative to the draft measurement script) would wrongly
    # hide "Skyline Apartments Management LLC" here.
    assert not dtc.is_individual_party("", "Skyline Apartments Management LLC")


def test_rentregistry_blank_entity_type_personal_name_is_redacted():
    # The bug this test guards against: a RentRegistry property_owner with no
    # entity_type and no corporate-suffix token is a real person's name and
    # must be redacted. Measured case: T015's "Alfredo Cupe" printed
    # unredacted under the draft script's entity_type-only check.
    assert dtc.is_individual_party("", "Alfredo  Cupe")


def test_unknown_entity_type_falls_back_to_name_shape():
    assert dtc.is_individual_party("Unknown", "John Welch")
    assert not dtc.is_individual_party("Unknown", "XYZ LLC")


def test_redacted_party_name_never_leaks_the_raw_name_for_an_individual():
    c = _candidate(entity_type="Sole Proprietorship", party_name="Real Person Name")
    assert dtc.redacted_party_name(c) == "[REDACTED individual]"
    assert "Real Person Name" not in dtc.redacted_party_name(c)


def test_redacted_party_name_passes_through_a_corporate_name():
    c = _candidate(entity_type="Limited Liability Company (LLC)", party_name="Acme Property Management LLC")
    assert dtc.redacted_party_name(c) == "Acme Property Management LLC"


# --- q1_bucket ----------------------------------------------------------------

def test_q1_bucket_high_is_always_unsafe():
    assert dtc.q1_bucket("HIGH", "Bxxxxx") == "HIGH (unsafe)"


def test_q1_bucket_medium_with_entity_id_is_unsafe():
    # Ablation: treating MEDIUM as always-safe (ignoring entity_id) would
    # collapse this into the same bucket as a MEDIUM the pipeline correctly
    # left with no entity_id, hiding exactly the failure mode T015 measures.
    assert dtc.q1_bucket("MEDIUM", "BL921126000001") == "MEDIUM_with_entity_id (unsafe)"


def test_q1_bucket_medium_without_entity_id_is_not_reported_as_unsafe():
    # A MEDIUM row that never got an entity_id is not one of the two
    # unsafe categories the brief defines (NO_MATCH/REVIEW are safe;
    # only MEDIUM *with* an entity_id and HIGH are unsafe).
    for empty in (None, "", float("nan")):
        result = dtc.q1_bucket("MEDIUM", empty)
        assert result not in ("MEDIUM_with_entity_id (unsafe)", "HIGH (unsafe)")


def test_q1_bucket_review_is_safe():
    assert dtc.q1_bucket("REVIEW", None) == "REVIEW (safe)"


def test_q1_bucket_no_match_is_safe():
    assert dtc.q1_bucket("NO_MATCH", None) == "NO_MATCH (safe)"


# --- CSV shape / wiring -------------------------------------------------------

def test_tenant_cases_csv_has_the_required_eval_columns():
    df = pd.read_csv(dtc.CASES_PATH, keep_default_na=False)
    required = {
        "complaint_id", "entered_business_name", "entered_address",
        "expected_entity_id", "expected_outcome", "test_category",
    }
    assert required.issubset(set(df.columns))
    assert df["expected_outcome"].isin(["HIGH", "MEDIUM", "REVIEW", "NO_MATCH"]).all()
    assert df["complaint_id"].is_unique


def test_tenant_cases_csv_storefront_controls_carry_a_real_registry_id():
    reference_df = pd.read_csv(dtc.REFERENCE_PATH)
    real_ids = set(reference_df["entity_id"])
    df = pd.read_csv(dtc.CASES_PATH, keep_default_na=False)
    controls = df[df["anchor_source"] == "n/a"]
    assert len(controls) >= 2
    for eid in controls["expected_entity_id"]:
        assert eid in real_ids, f"{eid!r} is not in the current dc_businesses.csv -- stale id"


def test_tenant_cases_csv_non_control_rows_never_invent_an_entity_id():
    df = pd.read_csv(dtc.CASES_PATH, keep_default_na=False)
    non_controls = df[df["anchor_source"] != "n/a"]
    assert (non_controls["expected_entity_id"] == "").all()


# --- Q2 table staleness guard -------------------------------------------------

def _q2_row(bucket):
    return {"expected_q2_bucket": bucket}


def test_q2_table_suppresses_every_percentage_when_a_bucket_is_stale():
    """Fails under ablation of the `if mismatches` arm of q2_table_lines.

    The table counts authored buckets, not measured n_candidates, so a stale
    bucket prints a clean-looking percentage that is wrong in the tool's own
    disfavour. T008/T009 held the [] row at 27.8% when 16.7% was measured.
    """
    rows = [_q2_row("correct_useful")] * 13 + [_q2_row("empty_absent")] * 3
    lines = dtc.q2_table_lines(rows, mismatches=1)
    assert any("SUPPRESSED" in line for line in lines)
    assert not any("%" in line for line in lines), (
        "a percentage survived suppression -- it is quotable and may be wrong"
    )


def test_q2_table_renders_percentages_when_no_bucket_is_stale():
    """Fails under ablation that makes q2_table_lines suppress unconditionally.

    A guard that fires always is as useless as one that never fires: it would
    remove the Q2 figures permanently rather than only while they are unsound.
    """
    rows = [_q2_row("correct_useful")] * 13 + [_q2_row("empty_absent")] * 3
    lines = dtc.q2_table_lines(rows, mismatches=0)
    assert not any("SUPPRESSED" in line for line in lines)
    assert any("81.2%" in line for line in lines), lines


def test_every_authored_bucket_is_either_reported_or_explicitly_excluded():
    """Fails if a bucket value in the CSV is in neither Q2 set.

    Such a value still counts toward len(reportable_rows) -- the denominator --
    while matching no label, so it silently deflates every percentage in the
    table instead of raising.
    """
    df = pd.read_csv(dtc.CASES_PATH, keep_default_na=False)
    known = set(dtc.Q2_EXCLUDED)
    for buckets in dtc.Q2_REPORTABLE.values():
        known.update(buckets)
    unknown = set(df["expected_q2_bucket"]) - known
    assert not unknown, f"bucket(s) counted in no table row but in the denominator: {unknown}"

    reportable = [b for b in df["expected_q2_bucket"] if b not in dtc.Q2_EXCLUDED]
    counted = sum(
        1 for b in reportable
        for buckets in dtc.Q2_REPORTABLE.values() if b in buckets
    )
    assert counted == len(reportable), "table rows do not sum to the table's own denominator"
