"""Tests for column_mapping.py -- the app-layer adapter that lets a
differently-named export (Salesforce-ish headers, e.g.) reach the pipeline
without a human renaming columns in Excel first.

Losslessness against a real Tier A corpus, and the ablation that
scripts/clean_batch.py still rejects an unmapped renamed file, were verified
by hand per docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md's CHECK section
(scratch-directory diff, not repeated here as a pytest test since it would
pull a Tier A csv into the suite -- see tests/test_clean_batch.py's own
eval-data boundary note). These tests cover the same losslessness property
with small fixtures instead.
"""

import pandas as pd
import pytest

from column_mapping import (
    ADDRESS_COMPONENT_COLUMNS,
    apply_mapping,
    compose_address,
    missing_required_columns,
)


def test_missing_required_columns_reports_both_when_absent():
    assert missing_required_columns(["complaint_id", "foo"]) == (
        "entered_business_name",
        "entered_address",
    )


def test_missing_required_columns_empty_when_present():
    assert missing_required_columns(["entered_business_name", "entered_address", "complaint_id"]) == ()


def test_apply_mapping_single_column_is_a_pure_rename():
    """The common case: one source column per canonical field. Every column
    -- renamed or not -- and every value must be byte-identical to renaming
    the header alone."""
    df = pd.DataFrame(
        {
            "complaint_id": ["C1", "C2"],
            "Business_Name__c": ["CVS Pharmacy", "Tatte Vaker"],
            "Street__c": ["1403 14th St NW", "Wisconsin Ave SE"],
            "expected_entity_id": ["E1", None],
        }
    )

    mapped = apply_mapping(df, "Business_Name__c", ("Street__c",))

    expected = df.rename(
        columns={"Business_Name__c": "entered_business_name", "Street__c": "entered_address"}
    )
    pd.testing.assert_frame_equal(mapped, expected)


def test_apply_mapping_single_column_noop_when_already_canonical():
    """A file whose address column is already named entered_address (only
    the business-name column is nonstandard) must not gain a duplicate
    column or lose the original name."""
    df = pd.DataFrame(
        {
            "Business_Name__c": ["CVS Pharmacy"],
            "entered_address": ["1403 14th St NW"],
        }
    )

    mapped = apply_mapping(df, "Business_Name__c", ("entered_address",))

    assert list(mapped.columns) == ["entered_business_name", "entered_address"]
    assert mapped["entered_address"].tolist() == ["1403 14th St NW"]


def test_apply_mapping_composes_multiple_address_columns_and_preserves_them():
    """The adapter contract's business_street..business_country row: preserve
    the structured components separately rather than deleting them once
    they're joined into entered_address."""
    df = pd.DataFrame(
        {
            "Name__c": ["CVS Pharmacy"],
            "business_street": ["1403 14th St NW"],
            "business_city": ["Washington"],
            "business_state": ["DC"],
        }
    )

    mapped = apply_mapping(df, "Name__c", ("business_street", "business_city", "business_state"))

    assert mapped["entered_address"].tolist() == ["1403 14th St NW, Washington, DC"]
    # Source columns survive -- this is additive, not a rename, when there's
    # more than one address column.
    assert "business_street" in mapped.columns
    assert "business_city" in mapped.columns
    assert "entered_business_name" in mapped.columns
    assert "Name__c" not in mapped.columns


def test_apply_mapping_raises_without_any_address_column():
    df = pd.DataFrame({"Name__c": ["CVS Pharmacy"]})
    with pytest.raises(ValueError):
        apply_mapping(df, "Name__c", ())


def test_compose_address_drops_blank_and_missing_components():
    row = pd.Series(
        {
            "business_street": "1403 14th St NW",
            "business_city": "",
            "business_state": None,
        }
    )
    assert compose_address(row, ADDRESS_COMPONENT_COLUMNS) == "1403 14th St NW"


def test_compose_address_ignores_columns_absent_from_the_row():
    row = pd.Series({"business_street": "1403 14th St NW"})
    assert compose_address(row, ADDRESS_COMPONENT_COLUMNS) == "1403 14th St NW"
