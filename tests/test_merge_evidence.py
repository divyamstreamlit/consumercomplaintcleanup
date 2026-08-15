"""Pins for the Stage 0a merge-evidence log (docs/tasks/TASK_INSTR1_merge_evidence.md).

These are the only defence this instrumentation has. The byte-identical gate
proves `merge_log` changed no cluster assignment; it proves nothing about
whether the evidence recorded is *correct*, and a subtly wrong predicate would
produce a plausible distribution that nobody could tell was wrong.

Two pins exist specifically to prove the classifiers do not fire on everything:
`test_cvs_pharmacy_collapse_is_flagged_as_trade_descriptor` (a merge the project
WANTS, flagged at site 1) and `test_haki_harika_is_a_wrong_merge_containment_only_misses`
(a wrong merge `containment_only` does NOT catch). The second will look like a
bug. It is not -- see its docstring.
"""

import csv
from pathlib import Path

from src.clustering import (
    _CORPORATE_SUFFIXES,
    address_relation,
    classify_dropped_token,
    cluster_records,
    dropped_stem_tokens,
    extract_stem,
)


def _log(records: list[dict], **kwargs) -> list[dict]:
    merge_log: list[dict] = []
    cluster_records(records, merge_log=merge_log, **kwargs)
    return merge_log


def _site(merge_log: list[dict], site: str) -> list[dict]:
    return [m for m in merge_log if m["site"] == site]


def _find_pair(merge_log: list[dict], a: str, b: str) -> dict:
    """The site 2 record for {a, b}, whichever way round seed/cand fell."""
    matches = [
        m for m in _site(merge_log, "candidate_admission")
        if {m["seed_stem"], m["cand_stem"]} == {a, b}
    ]
    assert len(matches) == 1, f"expected one {a}/{b} admission, got {matches}"
    return matches[0]


# --- Pin 1 -------------------------------------------------------------------

def test_acme_holdings_collapses_at_site_1_not_site_2():
    """The parent/operating-entity merge that scores nothing at all.

    "ACME HOLDINGS" and "ACME" produce the same stem, so they are one key in
    stem_counts before the candidate loop ever runs. There is no site 2 record
    to find because no score was ever computed.
    """
    log = _log([
        {"row_id": "1", "entered_name": "ACME Holdings", "entered_address": ""},
        {"row_id": "2", "entered_name": "ACME", "entered_address": ""},
    ])

    collapses = _site(log, "stem_collapse")
    assert len(collapses) == 1
    rec = collapses[0]
    assert rec["stem"] == "ACME"
    assert rec["contributing_names"] == ["ACME", "ACME HOLDINGS"]
    assert rec["dropped_tokens"] == ["HOLDINGS"]
    assert rec["dropped_classes"] == ["structure_marker"]
    assert rec["record_count"] == 2

    assert _site(log, "candidate_admission") == []


# --- Pin 2 -------------------------------------------------------------------

def test_cvs_pharmacy_collapse_is_flagged_as_trade_descriptor():
    """Flagged is not the same as wrong.

    "CVS PHARMACY"/"CVS" collapses by the identical mechanism as pin 1 and is a
    merge the project wants. The class is what separates them; the site-1 record
    itself does not judge.
    """
    log = _log([
        {"row_id": "1", "entered_name": "CVS Pharmacy", "entered_address": ""},
        {"row_id": "2", "entered_name": "CVS", "entered_address": ""},
    ])

    collapses = _site(log, "stem_collapse")
    assert len(collapses) == 1
    rec = collapses[0]
    assert rec["stem"] == "CVS"
    assert rec["contributing_names"] == ["CVS", "CVS PHARMACY"]
    assert rec["dropped_classes"] == ["trade_descriptor"]


# --- Pins 3 and 4 ------------------------------------------------------------
#
# The important pair, and they must BOTH assert containment_only is True.
# STARBUCKS COFFEE/STARBUCKS must merge and T-MOBILE LEASING/T-MOBILE must
# split (EVAL.md, Tier B frozen labels), and their score vectors are
# near-identical -- both carried by WRatio alone. A classifier that returned
# True only for the wrong one would have been fitted to the answer.

def test_starbucks_coffee_admission_is_containment_only():
    log = _log([
        {"row_id": "1", "entered_name": "Starbucks", "entered_address": ""},
        {"row_id": "2", "entered_name": "Starbucks", "entered_address": ""},
        {"row_id": "3", "entered_name": "Starbucks Coffee", "entered_address": ""},
    ])

    rec = _find_pair(log, "STARBUCKS", "STARBUCKS COFFEE")
    assert (rec["ratio"], rec["token_sort"], rec["compact_sim"], rec["wratio"]) == (
        72.0, 72.0, 75.0, 90.0
    )
    assert rec["max_score"] == 90.0
    assert rec["margin"] == 5.0
    assert rec["carried_by"] == ["wratio"]
    assert rec["containment_only"] is True
    assert rec["shared_distinctive"] == ["STARBUCKS"]
    # Both arms hold: the pair shares STARBUCKS, and "STARBUCKS" is also a
    # strict prefix of "STARBUCKSCOFFEE". precondition_via records every arm
    # that held, in fixed order, not just the first.
    assert rec["precondition_via"] == "shared_distinctive|prefix_match"


def test_t_mobile_leasing_admission_is_containment_only():
    """The wrong merge with the same shape as the right one above.

    No threshold on these four numbers separates this pair from the Starbucks
    pair. That is the finding, not a tuning failure to fix here.
    """
    log = _log([
        {"row_id": "1", "entered_name": "T-Mobile", "entered_address": ""},
        {"row_id": "2", "entered_name": "T-Mobile", "entered_address": ""},
        {"row_id": "3", "entered_name": "T-Mobile Leasing", "entered_address": ""},
    ])

    rec = _find_pair(log, "T-MOBILE", "T-MOBILE LEASING")
    assert round(rec["ratio"], 2) == 66.67
    assert round(rec["token_sort"], 2) == 66.67
    assert round(rec["compact_sim"], 2) == 69.57
    assert rec["wratio"] == 90.0
    assert rec["margin"] == 5.0
    assert rec["carried_by"] == ["wratio"]
    assert rec["containment_only"] is True


# --- Pin 5 -------------------------------------------------------------------

def test_haki_harika_is_a_wrong_merge_containment_only_misses():
    """`containment_only` FAILS to catch this wrong merge, and that is correct.

    HAKI/HARIKA is typo-shaped, not containment-shaped: all four scorers clear
    the floor, so only the margin signal (2.5 above it) reaches it. Do not
    "fix" the classifier to make this flag -- that would be fitting the
    predicate to the answer, and it would then also fire on every ordinary
    high-scoring merge.

    `veto_margin=None` because this pin characterises the *classifiers*, which
    live beneath the veto. In production the veto now declines this merge
    outright, so there is no admission record to inspect -- which is the point,
    and is pinned by the assertion at the end and by
    tests/test_merge_veto.py::test_narrow_margin_merge_is_vetoed_and_queued.
    """
    records = [
        {"row_id": "1", "entered_name": "Haki Consulting", "entered_address": ""},
        {"row_id": "2", "entered_name": "Harika Consulting", "entered_address": ""},
    ]
    log = _log(records, veto_margin=None)

    rec = _find_pair(log, "HAKI CONSULTING", "HARIKA CONSULTING")
    assert rec["ratio"] == 87.5
    assert rec["token_sort"] == 87.5
    assert round(rec["compact_sim"], 2) == 86.67
    assert rec["wratio"] == 87.5
    assert rec["max_score"] == 87.5
    assert rec["margin"] == 2.5
    assert rec["carried_by"] == ["compact_sim", "ratio", "token_sort", "wratio"]
    assert rec["containment_only"] is False
    # CONSULTING is an industry noun, so the pair shares no distinctive token;
    # compact similarity is what let it past the precondition.
    assert rec["shared_distinctive"] == []
    assert rec["precondition_via"] == "compact_sim"

    # What containment_only misses, the margin veto catches. This is the pair
    # that motivated preferring margin over the score-vector signals.
    assert _log(records) == [], "the veto should decline this merge in production"


# --- Pin 6 -------------------------------------------------------------------

def test_address_relation_is_conflict_only_single_location_vs_single_location():
    """Two unrelated businesses sharing a name (the MARIA'S CAFE shape)."""
    one_each = [
        {"row_id": "1", "entered_name": "Marias Cafe", "entered_address": "1200 14th St NW"},
        {"row_id": "2", "entered_name": "Maria Cafe", "entered_address": "800 Rhode Island Ave NE"},
    ]
    rec = _find_pair(_log(one_each), "MARIAS CAFE", "MARIA CAFE")
    assert rec["address_relation"] == "conflict"

    # Give one side a second address and the signal stops meaning anything: a
    # multi-location entity has differing addresses by definition.
    multi = one_each + [
        {"row_id": "3", "entered_name": "Marias Cafe", "entered_address": "1500 P St NW"},
    ]
    rec = _find_pair(_log(multi), "MARIAS CAFE", "MARIA CAFE")
    assert rec["address_relation"] == "not_applicable"


def test_address_relation_unit_cases():
    assert address_relation(set(), {"A"}) == "not_applicable"
    assert address_relation({"A"}, set()) == "not_applicable"
    assert address_relation({"A", "B"}, {"A"}) == "not_applicable"
    assert address_relation({"A"}, {"A"}) == "compatible"
    assert address_relation({"A"}, {"B"}) == "conflict"


# --- Inertness ---------------------------------------------------------------

def test_merge_log_none_leaves_output_identical():
    records = [
        {"row_id": "1", "entered_name": "CVS Pharmacy #402", "entered_address": "14th St NW"},
        {"row_id": "2", "entered_name": "CVS", "entered_address": "14th St NW"},
        {"row_id": "3", "entered_name": "Starbucks Coffee", "entered_address": "M St NW"},
        {"row_id": "4", "entered_name": "Starbucks", "entered_address": ""},
        {"row_id": "5", "entered_name": "Target", "entered_address": "M St NW"},
    ]
    without = cluster_records(records)
    with_log = cluster_records(records, merge_log=[])
    explicit_none = cluster_records(records, merge_log=None)
    assert without == with_log == explicit_none


def test_merge_log_is_deterministic_and_site_1_precedes_site_2():
    records = [
        {"row_id": str(i), "entered_name": n, "entered_address": a}
        for i, (n, a) in enumerate([
            ("CVS Pharmacy", "14th St NW"), ("CVS", "14th St NW"),
            ("Starbucks", "M St NW"), ("Starbucks", ""), ("Starbucks Coffee", "M St NW"),
            ("ACME Holdings", ""), ("ACME", ""),
        ])
    ]
    run1, run2 = _log(records), _log(records)
    assert run1 == run2

    sites = [m["site"] for m in run1]
    assert sites == sorted(sites, key=lambda s: s != "stem_collapse")
    stems = [m["stem"] for m in run1 if m["site"] == "stem_collapse"]
    assert stems == sorted(stems)


# --- Classifier invariants ---------------------------------------------------

def test_dropped_stem_tokens_mirrors_extract_stem_over_the_label_corpus():
    """The mirror cannot drift from extract_stem without this failing.

    dropped_stem_tokens duplicates extract_stem's loop because extract_stem is
    frozen. Over the whole label corpus, dropping the reported tokens from the
    name must reconstruct the stem exactly.
    """
    path = Path("data/eval/cluster_labels_v1.csv")
    if not path.exists():  # pragma: no cover - corpus is checked in
        return
    from src.clean_names import normalize_name

    names = {normalize_name(r["entered_name"]) for r in csv.DictReader(path.open())}
    for name in names:
        stem = extract_stem(name)
        dropped = list(dropped_stem_tokens(name))
        rebuilt = []
        for token in name.split():
            if token in dropped:
                dropped.remove(token)
            else:
                rebuilt.append(token)
        if rebuilt and rebuilt[:1] == ["THE"]:
            rebuilt = rebuilt[1:]
        assert " ".join(rebuilt) == stem, f"mirror drifted on {name!r}"


def test_every_corporate_suffix_classifies_into_exactly_one_class():
    labels = {t: classify_dropped_token(t) for t in _CORPORATE_SUFFIXES}
    assert set(labels.values()) <= {"legal_form", "structure_marker", "trade_descriptor"}
    assert len(labels) == len(_CORPORATE_SUFFIXES)
    assert classify_dropped_token("402") == "store_number"
