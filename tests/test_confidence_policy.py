"""The confidence policy holds: ceilings bound every output and label, and the
rule table names every (reason code, tier) the pipeline produces.

See src/confidence_policy.py and ARCHITECTURE.md, "Confidence policy".
"""

import pandas as pd
import pytest

from src.confidence_policy import (
    CEILINGS,
    RULES,
    apply_ceilings,
    ceiling_for,
    rule_for,
    tier_rank,
)
from src.pipeline import process_complaints
from src.review import NOTE_EXPLANATIONS

LABEL_SETS = [
    "data/synthetic/eval_dirty_cases_1.csv",
    "data/synthetic/eval_dirty_cases_2.csv",
    "data/synthetic/eval_dirty_cases_3.csv",
    "data/synthetic/adversarial_cases_codex_3_address_alternates.csv",
    "data/synthetic/adversarial_cases_codex_4_address_alternates_50.csv",
    "data/synthetic/eval_stress_cases_v1_150.csv",
]

# The stress set predates the shared label schema.
_STRESS_COLUMNS = {
    "case_id": "complaint_id",
    "entered_name": "entered_business_name",
    "expected_confidence": "expected_outcome",
    "category": "test_category",
}


@pytest.mark.parametrize(
    "address, tier, ids",
    [
        ("1600 Pennsylvania Ave NW", "HIGH", ()),
        ("", "MEDIUM", ("C1",)),
        (None, "MEDIUM", ("C1",)),
        ("Wisconsin Avenue", "MEDIUM", ("C1",)),
        ("14th and U St NW", "MEDIUM", ("C1", "C2")),
        ("Union Market near 5th and Neal", "REVIEW", ("C1", "C3")),
        ("8400 Lee Hwy, Fairfax VA", "REVIEW", ("C4",)),
    ],
)
def test_ceiling_for(address, tier, ids):
    assert ceiling_for(address) == (tier, ids)


def test_apply_ceilings_only_lowers_high_and_names_the_ceiling():
    assert apply_ceilings("HIGH", "1600 Pennsylvania Ave NW") == ("HIGH", "")
    assert apply_ceilings("HIGH", "Wisconsin Avenue") == ("MEDIUM", "no_house_number")
    assert apply_ceilings("REVIEW", "Wisconsin Avenue") == ("REVIEW", "")
    # C4 sits below MEDIUM, so the pipeline's own net enforces it, not this cap.
    assert apply_ceilings("HIGH", "8400 Lee Hwy, Fairfax VA") == ("HIGH", "")


@pytest.fixture(scope="module", params=LABEL_SETS, ids=lambda p: p.split("/")[-1])
def scored(request, registry_df, registry_indexes):
    labels = pd.read_csv(request.param).rename(columns=_STRESS_COLUMNS)
    complaints = labels[["complaint_id", "entered_business_name", "entered_address"]]
    result = process_complaints(complaints, registry_df, **registry_indexes)
    return result.merge(labels, on="complaint_id", suffixes=("", "_label"))


def test_no_output_exceeds_its_ceiling(scored):
    over = [
        (r.complaint_id, r.confidence, ceiling_for(r.entered_address))
        for r in scored.itertuples()
        if tier_rank(r.confidence) > tier_rank(ceiling_for(r.entered_address)[0])
    ]
    assert over == []


def test_no_label_exceeds_its_ceiling(scored):
    """A label above its ceiling contradicts signed policy, as C304 did.
    List it for the owner; never relabel it to pass."""
    over = [
        (r.complaint_id, r.expected_outcome, ceiling_for(r.entered_address))
        for r in scored.itertuples()
        if tier_rank(r.expected_outcome) > tier_rank(ceiling_for(r.entered_address)[0])
    ]
    assert over == []


def test_every_reason_and_tier_is_in_the_rule_table(scored):
    unlisted = set()
    for r in scored.itertuples():
        rule = rule_for(r.resolution_notes)
        if rule is None or r.confidence not in rule.tiers:
            unlisted.add((r.resolution_notes, r.confidence))
    assert unlisted == set()


def test_every_reviewer_explanation_belongs_to_a_rule():
    assert [code for code in NOTE_EXPLANATIONS if rule_for(code) is None] == []


def test_every_medium_rule_explains_itself_to_the_reviewer():
    """A MEDIUM row waits for a reviewer to confirm it, so its reason must
    reach the reviewer as text, not as the generic fallback."""
    silent = [
        r.id for r in RULES
        if r.tiers == frozenset({"MEDIUM"}) and r.reason_code not in NOTE_EXPLANATIONS
    ]
    assert silent == []


def test_rule_and_ceiling_ids_are_unique():
    assert len({r.id for r in RULES}) == len(RULES)
    assert len({c.id for c in CEILINGS}) == len(CEILINGS)
    assert len({r.reason_code for r in RULES}) == len(RULES)
