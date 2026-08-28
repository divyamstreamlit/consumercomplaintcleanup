"""The mapping builder's address guard, after it was split into two tiers.

Until 2026-08-28 `validate_approved_rows` demanded one identical
`standardize_address` across every source id in an approved group. That is
stricter than the runtime contract it feeds -- `standardized_address` is
provenance only in `load_approved_mapping` and `_resolve_tied_via_approved_mapping`,
and the resolver's tie set is already unit-insensitive -- so it refused pairs
that are demonstrably at one place (`SUITE 107` vs `STE 107`).

The guard is now: the *street line* must match, always; a differing unit
within that one street line compiles only if a reviewer put
`UNIT_VARIANT_ACKNOWLEDGED` in the row's `risk_flag`. These tests pin both
halves, and each uses real `dc_businesses.csv` ids so a registry change that
invalidates the fixture shows up as a failed precondition rather than a
silently vacuous pass.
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

# Same street line, unit on one side only: 1227 Marion Barry Ave SE.
HEP_IDS = ["Dbbc03abd9b7c", "B19384c24b901"]
# Two different street lines -- never admissible, flag or no flag.
DIFFERENT_STREET_IDS = ["Bc6f148891841", "B449eb9869b04"]
# Same street line, different zip column (20003 vs 20020): the CVS#1338 pair
# this mechanism was built for. The guard does NOT compare zips -- see the
# comment in validate_approved_rows -- and this test pins that as a known,
# deliberate gap rather than letting a future change assume it is covered.
CVS_ZIP_MISMATCH_IDS = ["Bfcc0473e7b66", "Baf6d3e21d9a7"]
# Byte-identical addresses on both sides: 1231 Good Hope Rd SE (MCND Transport).
MCND_IDS = ["B13ea9083af71", "Bd491a8e69932"]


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
    """(street line, zip, unit) per id -- the tuple validate_approved_rows
    compares, with the zip pulled from its own column because address_line1
    in this registry does not carry one."""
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
    """The loosening is unit-only. Two different street lines are still a
    hard refusal -- the flag must not become a way to wave through any
    address disagreement at all."""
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


def test_zip_column_is_not_compared_and_that_is_deliberate(registry):
    """Pins a known gap, so a future session reads it as a decision.

    A hard zip gate was written on 2026-08-28 and reverted the same day: it
    refuses GRPd7bc1ae40808, the CVS#1338 / CVS/pharmacy #1338 pair that this
    mechanism exists to resolve, whose two rows at 661 Pennsylvania Ave SE
    are filed under 20003 and 20020. If zip validation is ever wanted, that
    pair has to be adjudicated first."""
    counts, by_id = registry
    zips = {(by_id[i].get("zip") or "").strip() for i in CVS_ZIP_MISMATCH_IDS}
    # Precondition: the fixture still exhibits the mismatch it is here for.
    assert len(zips) == 2, zips
    assert len({k[:2] for k in _keys(by_id, CVS_ZIP_MISMATCH_IDS)}) == 2, "zips agree now"

    build_mapping.validate_approved_rows(
        [_row(CVS_ZIP_MISMATCH_IDS)], counts, by_id
    )


def test_identical_addresses_still_need_no_flag(registry):
    """The 11 groups approved before this change keep compiling untouched."""
    counts, by_id = registry
    keys = _keys(by_id, MCND_IDS)
    assert len(set(keys)) == 1, keys

    build_mapping.validate_approved_rows([_row(MCND_IDS)], counts, by_id)
