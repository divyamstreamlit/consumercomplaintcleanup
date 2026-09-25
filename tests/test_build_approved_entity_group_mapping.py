"""The mapping builder's address guard, after it was split into three tiers.

Until 2026-08-28 `validate_approved_rows` demanded one identical
`standardize_address` across every source id in an approved group. That is
stricter than the runtime contract it feeds -- `standardized_address` is
provenance only in `load_approved_mapping` and `_resolve_tied_via_approved_mapping`,
and the resolver's tie set is already unit-insensitive -- so it refused pairs
that are demonstrably at one place (`SUITE 107` vs `STE 107`).

The guard is now three tiers: the *street line* must match, always; a
differing `zip` compiles only with `ZIP_VARIANT_ACKNOWLEDGED` in the row's
`risk_flag`; a differing unit within one street line compiles only with
`UNIT_VARIANT_ACKNOWLEDGED`. These tests pin all three, and each uses real
`dc_businesses.csv` ids so a registry change that invalidates the fixture
shows up as a failed precondition rather than a silently vacuous pass.

The zip tier arrived last, on 2026-08-28 (scoreboard row 49). Until then this
file carried `test_zip_column_is_not_compared_and_that_is_deliberate`, which
pinned the *absence* of a zip comparison so it would read as a decision.
That decision has been reversed and the assertion inverted -- see
`test_zip_difference_is_refused_without_reviewer_acknowledgement` below,
which is the same fixture pair asserting the opposite outcome.
"""

import importlib.util
import os

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPT = os.path.join(
    _ROOT, "scripts", "build_approved_entity_group_mapping.py"
)

_spec = importlib.util.spec_from_file_location("_build_mapping", _SCRIPT)
build_mapping = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_mapping)

# Same street line and zip, unit on one side only: Balaton Home Improvement /
# Balaton Builders at 906 Euclid St NW, 20001, unit A on one side.
#
# REPOINTED 2026-09-24. This was the H.E.P. Construction pair at 1227 Marion
# Barry Ave SE; the builder's case-folded address dedup absorbed
# BL410517000013 into Dbbc03abd9b7c, so the pair no longer exists.
HEP_IDS = ["D3488ef598b09", "BL410514000638"]
# Two different street lines -- never admissible, flag or no flag.
# D769044d7a40b (409 12th St SW, 20024) absorbed BL400317002483 on 2026-09-24;
# same street line and zip, so the fixture's shape is unchanged.
DIFFERENT_STREET_IDS = ["BL100225000009", "D769044d7a40b"]
# Same street line, different zip column (20009 vs 20001): two records of the
# Howard University Public Charter Middle School at 2565 Georgia Ave NW, whose
# names differ only by case and a trailing "(THE)". The guard DOES compare
# zips, and a pair like this is the reason it is a token gate rather than a
# hard refusal.
#
# REPOINTED 2026-09-16. This was the CVS#1338 pair, BL70101483 /
# BL910121804319 at 661 Pennsylvania Ave SE, filed 20020 and 20003 -- the pair
# this whole mechanism was built for. DC CORRECTED that cell in the 2026-09-16
# BBL refresh: both rows now read 20003, which is the value
# docs/tasks/ADJUDICATION_zip_column_CVS1338.md concluded was right (203 of the
# 204 rows on the 200-1500 blocks of Pennsylvania Ave SE are 20003). So the
# fixture stopped being a zip mismatch because the adjudication was vindicated
# upstream, not because the guard changed. The pair is gone from this test but
# the reasoning that produced it is still the reasoning behind the token gate.
CVS_ZIP_MISMATCH_IDS = ["BL931219000012", "BL400126000002"]
# Byte-identical street line, zip and unit on both sides: two George Washington
# University records at 1918 F St NW, 20052.
#
# REPOINTED 2026-09-16. This was the MCND Transport pair, B13ea9083af71 /
# BL800126801927, both at 1231 Good Hope Rd SE. DC renamed that street to Marion
# Barry Ave SE and rewrote only ONE of the two licence records, so the pair now
# straddles two street lines and can no longer test what this fixture is for.
MCND_IDS = ["BL301924000001", "BL400321002259"]


@pytest.fixture(scope="module")
def registry():
    return build_mapping.load_registry_index()


def _row(ids, risk_flag=""):
    return {
        "group_id": "GRPtest",
        "standardized_address": "",
        "proposed_canonical_entity_id": ids[0],
        "source_entity_ids": " | ".join(ids),
        "registered_names": "a | b",
        "grouping_evidence": "test",
        "review_status": "APPROVED",
        "reviewer_notes": "test rationale",
        "risk_flag": risk_flag,
        "known_case": "",
    }


def _keys(by_id, ids):
    """(street line, zip, unit) per id -- the three things
    validate_approved_rows compares, with the zip pulled from its own column
    because `address_line1` in this registry does not carry one. (This
    docstring was written for the reverted 2026-08-28 zip gate and was stale
    until row 49 reinstated the comparison; it is accurate again.)"""
    out = []
    for i in ids:
        street, unit = build_mapping.split_address_key(by_id[i]["address_line1"])
        out.append((street, (by_id[i].get("zip") or "").strip(), unit))
    return out


def test_split_address_key_separates_street_from_unit(registry):
    _counts, by_id = registry
    street, unit = build_mapping.split_address_key(
        "1227 Marion Barry Avenue SE, Suite 200"
    )
    assert street == "1227 MARION BARRY AVE SE, WASHINGTON, DC"
    assert unit == "SUITE 200"


def test_unit_variant_is_refused_without_reviewer_acknowledgement(registry):
    """A suite on one side only does not compile on its own say-so."""
    counts, by_id = registry
    keys = _keys(by_id, HEP_IDS)
    # Precondition: this pair is exactly the shape under test.
    assert len({k[:2] for k in keys}) == 1, keys
    assert len({k[2] for k in keys}) == 2, keys

    with pytest.raises(SystemExit) as exc:
        build_mapping.validate_approved_rows([_row(HEP_IDS)], counts, by_id)
    assert build_mapping.UNIT_VARIANT_FLAG in str(exc.value)


def test_unit_variant_compiles_once_a_reviewer_vouches_for_it(registry):
    counts, by_id = registry
    build_mapping.validate_approved_rows(
        [_row(HEP_IDS, risk_flag=build_mapping.UNIT_VARIANT_FLAG)], counts, by_id
    )


def test_street_line_difference_is_refused_even_with_the_flag(registry):
    """The loosening never reaches the street line. Two different street
    lines are still a hard refusal -- neither token may become a way to wave
    through any address disagreement at all."""
    counts, by_id = registry
    keys = _keys(by_id, DIFFERENT_STREET_IDS)
    # Precondition: these two really do differ above the unit.
    assert len({k[0] for k in keys}) == 2, keys

    with pytest.raises(SystemExit) as exc:
        build_mapping.validate_approved_rows(
            [_row(DIFFERENT_STREET_IDS, risk_flag=build_mapping.UNIT_VARIANT_FLAG)],
            counts,
            by_id,
        )
    assert "street-level" in str(exc.value)


def test_a_street_difference_is_reported_ahead_of_a_zip_difference(registry):
    """DIFFERENT_STREET_IDS disagree on zip too (20005 vs 20024), so the
    order of the checks is load-bearing: the message must name the street
    line, the bigger disagreement, and must not be reachable by adding
    ZIP_VARIANT_ACKNOWLEDGED."""
    counts, by_id = registry
    keys = _keys(by_id, DIFFERENT_STREET_IDS)
    # Precondition: this fixture really does differ on both.
    assert len({k[0] for k in keys}) == 2, keys
    assert len({k[1] for k in keys}) == 2, keys

    with pytest.raises(SystemExit) as exc:
        build_mapping.validate_approved_rows(
            [_row(DIFFERENT_STREET_IDS, risk_flag=build_mapping.ZIP_VARIANT_FLAG)],
            counts,
            by_id,
        )
    assert "street-level" in str(exc.value)
    assert build_mapping.ZIP_VARIANT_FLAG not in str(exc.value)


def test_zip_difference_is_refused_without_reviewer_acknowledgement(registry):
    """INVERTED 2026-08-28 (scoreboard row 49). Read the reversal, not just
    the assertion.

    This test used to be `test_zip_column_is_not_compared_and_that_is_
    deliberate` and asserted that this exact pair *compiles* -- it pinned the
    absence of a zip comparison as a decision rather than an oversight. A
    hard zip gate had been written and reverted the same day because it
    refuses GRPd7bc1ae40808, the CVS#1338 / CVS/pharmacy #1338 pair this
    mechanism exists to resolve, whose two rows at 661 Pennsylvania Ave SE
    are filed 20020 and 20003.

    That pair has since been adjudicated and the conclusion was not "the zip
    column is too noisy to gate on". One cell is wrong: `BL70101483`'s
    20020. MEASURED on the registry's own corpus -- 203 of the 204 rows on
    the 200-1500 blocks of Pennsylvania Ave SE are filed 20003, that row is
    the single exception, and the 20020 stretch of the avenue does not begin
    until the 2300 block. So the comparison is now made, and the escape is a
    reviewer token that means "I have identified the bad cell", not "either
    value might be right". See docs/tasks/ADJUDICATION_zip_column_CVS1338.md.
    """
    counts, by_id = registry
    keys = _keys(by_id, CVS_ZIP_MISMATCH_IDS)
    # Preconditions: one street line, two zips -- the exact shape under test.
    assert len({k[0] for k in keys}) == 1, keys
    assert len({k[1] for k in keys}) == 2, keys

    with pytest.raises(SystemExit) as exc:
        build_mapping.validate_approved_rows(
            [_row(CVS_ZIP_MISMATCH_IDS)], counts, by_id
        )
    assert build_mapping.ZIP_VARIANT_FLAG in str(exc.value)


def test_zip_difference_compiles_once_a_reviewer_vouches_for_it(registry):
    """The CVS pair the whole mechanism was built for still compiles -- via
    the token, which is what makes reinstating the comparison safe."""
    counts, by_id = registry
    build_mapping.validate_approved_rows(
        [_row(CVS_ZIP_MISMATCH_IDS, risk_flag=build_mapping.ZIP_VARIANT_FLAG)],
        counts,
        by_id,
    )


def test_unit_token_does_not_wave_through_a_zip_difference(registry):
    """The two tokens are not interchangeable. A reviewer who looked at a
    suite rendering has not thereby adjudicated a zip."""
    counts, by_id = registry
    with pytest.raises(SystemExit) as exc:
        build_mapping.validate_approved_rows(
            [_row(CVS_ZIP_MISMATCH_IDS, risk_flag=build_mapping.UNIT_VARIANT_FLAG)],
            counts,
            by_id,
        )
    assert build_mapping.ZIP_VARIANT_FLAG in str(exc.value)


def test_identical_addresses_still_need_no_flag(registry):
    """The 11 groups approved before this change keep compiling untouched."""
    counts, by_id = registry
    keys = _keys(by_id, MCND_IDS)
    assert len(set(keys)) == 1, keys

    build_mapping.validate_approved_rows([_row(MCND_IDS)], counts, by_id)
