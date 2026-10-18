"""The decision stages: each is pure, and their order matches the rule table."""

from types import SimpleNamespace

import pytest

from src import decision as dec
from src.confidence_policy import RULES
from src.decision import STAGES, Decision, decide

# The reason codes each stage may write; stages with none write R1's "".
STAGE_CODES = {
    dec.address_consistency: (
        "street_name_mismatch", "suffix_conflict", "registry_address_unverifiable",
        "house_number_mismatch", "suite_conflict",
    ),
    dec.lone_word_overlap: ("lone_word_overlap",),
    dec.stronger_challenger: ("stronger_exact_challenger",),
    dec.chain_location: ("chain_branch_by_zip", "chain_without_location"),
    dec.partial_name_no_address: ("partial_name_no_address",),
    dec.partial_name_wrong_number: ("partial_name_wrong_number",),
    dec.ceilings: ("no_house_number", "intersection_address"),
    dec.no_street: ("address_names_no_street",),
    dec.out_of_district: ("out_of_district",),
    dec.colocated_lead: (),
    dec.non_business_name: ("non_business_name",),
    dec.rental_vocabulary_only: ("rental_vocabulary_only",),
    dec.junk_floor: (),
    dec.multiple_businesses: ("multiple_businesses_named",),
}


class StubEvidence:
    """Evidence with every fact set by hand; nothing touches the registry."""

    def __init__(self, address="1600 Pennsylvania Ave NW", *, verdict="ok", challenger=None, **facts):
        self.row = SimpleNamespace(entered_address=address, entered_business_name="Entered Name")
        self.entered_address = "ENTERED ADDRESS"
        self.entered_name = "ENTERED NAME"
        self._verdict = verdict
        self._challenger = challenger
        defaults = dict(
            names_no_street=False, out_of_district=False, colocated_lead="",
            non_business_name=False, residential_rental=False, street_without_number=False,
            exact_name_identity=False, references_known_brand=False, multiple_businesses=False,
            lone_word=False, partial=(False, False), exact_identity=False,
        )
        defaults.update(facts)
        for k, v in defaults.items():
            setattr(self, k, v)

    def address_verdict(self, entity_id):
        return self._verdict

    def registry_address(self, entity_id):
        return "REGISTRY ADDRESS"

    def challenger(self, entity_id):
        return self._challenger

    def lone_word_overlap(self, entity_id):
        return self.lone_word

    def partial_name(self, entity_id):
        return self.partial

    def chain_branches(self, entity_id):
        return {}

    def exact_identity_with(self, entity_id):
        return self.exact_identity


def resolved(confidence="HIGH", note=""):
    return Decision("E1", None, "PROPOSED NAME", "PROPOSED ADDRESS", confidence, note)


def unresolved(confidence="REVIEW", note="", suggested="E9"):
    return Decision(None, suggested, "ENTERED NAME", "ENTERED ADDRESS", confidence, note)


def test_every_stage_is_listed_once():
    assert set(STAGES) == set(STAGE_CODES)
    assert len(STAGES) == len(set(STAGES))


def test_stage_order_follows_the_rule_table():
    position = {r.reason_code: i for i, r in enumerate(RULES)}
    firsts = [min(position[c] for c in codes) for s in STAGES if (codes := STAGE_CODES[s])]
    assert firsts == sorted(firsts)


def test_every_code_a_stage_writes_is_in_the_rule_table():
    table = {r.reason_code for r in RULES}
    assert {c for codes in STAGE_CODES.values() for c in codes} <= table


def test_a_clean_high_match_passes_untouched_except_the_canonical_address():
    d = decide(resolved(), StubEvidence())
    assert (d.entity_id, d.confidence, d.resolution_note) == ("E1", "HIGH", "")
    assert d.suggested_address == "REGISTRY ADDRESS"
    assert d.fired == ()


@pytest.mark.parametrize("verdict", ["street_name_mismatch", "suffix_conflict", "registry_address_unverifiable"])
def test_address_veto_withholds_the_entity_as_a_suggestion(verdict):
    d = dec.address_consistency(resolved(), StubEvidence(verdict=verdict))
    assert (d.entity_id, d.suggested_entity_id, d.confidence, d.resolution_note) == (None, "E1", "REVIEW", verdict)
    assert d.suggested_address == "ENTERED ADDRESS"


def test_house_number_mismatch_caps_high_and_keeps_an_earlier_note():
    d = dec.address_consistency(resolved(note="approved_entity_group_tie_break:G1"),
                                StubEvidence(verdict="house_number_mismatch"))
    assert (d.entity_id, d.confidence, d.resolution_note) == ("E1", "MEDIUM", "approved_entity_group_tie_break:G1")


def test_ceiling_caps_high_without_a_house_number():
    d = decide(resolved(), StubEvidence("Wisconsin Avenue"))
    assert (d.entity_id, d.confidence, d.resolution_note) == ("E1", "MEDIUM", "no_house_number")
    assert "no_house_number" in d.fired


def test_ceiling_names_a_medium_row_that_has_no_reason():
    d = dec.ceilings(resolved("MEDIUM"), StubEvidence("F between 6th and 7th NW"))
    assert (d.confidence, d.resolution_note) == ("MEDIUM", "intersection_address")


def test_ceiling_keeps_an_existing_medium_reason():
    d = dec.ceilings(resolved("MEDIUM", "house_number_mismatch"), StubEvidence("Wisconsin Avenue"))
    assert d.resolution_note == "house_number_mismatch" and d.fired == ()


def test_challenger_withholds_before_the_ceiling_can_name_the_row():
    d = decide(resolved(), StubEvidence("Wisconsin Avenue", challenger="E2", references_known_brand=True))
    assert (d.entity_id, d.confidence, d.resolution_note) == (None, "REVIEW", "stronger_exact_challenger")


def test_out_of_district_holds_a_resolved_row_for_review():
    d = decide(resolved(), StubEvidence(out_of_district=True, references_known_brand=True))
    assert (d.entity_id, d.suggested_entity_id, d.confidence, d.resolution_note) == (None, "E1", "REVIEW", "out_of_district")


def test_out_of_district_clears_an_unresolved_row_to_no_match():
    d = decide(unresolved(), StubEvidence(out_of_district=True, colocated_lead="X [E5]"))
    assert (d.suggested_entity_id, d.confidence, d.address_lead) == (None, "NO_MATCH", "")


def test_colocated_lead_lifts_no_match_to_review():
    d = decide(unresolved("NO_MATCH"), StubEvidence(colocated_lead="X [E5]"))
    assert (d.confidence, d.address_lead) == ("REVIEW", "X [E5]")


def test_non_business_name_clears_a_neutral_review():
    d = decide(unresolved(), StubEvidence(non_business_name=True))
    assert (d.suggested_entity_id, d.confidence, d.resolution_note) == (None, "NO_MATCH", "non_business_name")


def test_non_business_name_leaves_a_contradiction_in_the_queue():
    d = decide(unresolved(note="quadrant_conflict"), StubEvidence(non_business_name=True, references_known_brand=True))
    assert d.confidence == "REVIEW"


@pytest.mark.parametrize("fact", ["street_without_number", "exact_name_identity", "references_known_brand"])
def test_junk_floor_exceptions_keep_review(fact):
    d = dec.junk_floor(unresolved(), StubEvidence(**{fact: True}))
    assert d.confidence == "REVIEW"


def test_junk_floor_clears_unsupported_review():
    d = dec.junk_floor(unresolved(note="quadrant_conflict"), StubEvidence())
    assert (d.suggested_entity_id, d.confidence, d.resolution_note) == (None, "NO_MATCH", "")


def test_junk_floor_ignores_a_lead_for_a_residential_rental():
    lead = unresolved()
    lead = Decision(**{**lead.__dict__, "address_lead": "X [E5]"})
    assert dec.junk_floor(lead, StubEvidence()).confidence == "REVIEW"
    assert dec.junk_floor(lead, StubEvidence(residential_rental=True)).confidence == "NO_MATCH"


def test_multiple_businesses_overrides_everything_and_keeps_the_best_suggestion():
    d = decide(resolved(), StubEvidence(multiple_businesses=True))
    assert (d.entity_id, d.suggested_entity_id, d.confidence, d.resolution_note) == (
        None, "E1", "REVIEW", "multiple_businesses_named")
    d = decide(unresolved(suggested="E9"), StubEvidence(multiple_businesses=True, references_known_brand=True))
    assert d.suggested_entity_id == "E9"


def test_junk_floor_can_clear_a_row_an_earlier_stage_withheld():
    """Order is policy: a challenger veto with no brand evidence behind the
    name is floored to NO_MATCH, and the floor clears the suggestion."""
    d = decide(resolved(), StubEvidence(challenger="E2"))
    assert d.fired == ("stronger_exact_challenger", "junk_floor")
    assert (d.suggested_entity_id, d.confidence) == (None, "NO_MATCH")


# A unit the complainant entered is optional: kept when it reads cleanly and
# the registry names none, otherwise the plain registry address stands.


def _unit_evidence(entered, registry_line="1629 K St NW"):
    reg = SimpleNamespace(address_line1=registry_line, city="Washington", state="DC", zip="20006")
    ctx = SimpleNamespace(reference_by_id={"E1": reg})
    return dec.Evidence(SimpleNamespace(entered_address=entered), "", [], ctx)


@pytest.mark.parametrize("entered, expected", [
    ("1629 K Street Northwest Suite 400", "1629 K ST NW, SUITE 400, WASHINGTON, DC 20006"),
    ("1629 K St NW #201", "1629 K ST NW, # 201, WASHINGTON, DC 20006"),
    # Unreadable unit tagging is ignored, never required.
    ("Apt 719, K St NW", "1629 K ST NW, WASHINGTON, DC 20006"),
    ("1629 K St NW", "1629 K ST NW, WASHINGTON, DC 20006"),
    ("", "1629 K ST NW, WASHINGTON, DC 20006"),
    (None, "1629 K ST NW, WASHINGTON, DC 20006"),
    ("K St NW and 17th St", "1629 K ST NW, WASHINGTON, DC 20006"),
])
def test_registry_address_keeps_entered_unit_when_present(entered, expected):
    assert _unit_evidence(entered).registry_address("E1") == expected


def test_street_only_entry_keeps_its_unit():
    ev = _unit_evidence("Apt 719, Wynton Place Ne", registry_line="1235 Wynton Pl NE")
    assert ev.registry_address("E1") == "1235 WYNTON PL NE, APT 719, WASHINGTON, DC 20006"


def test_registry_unit_wins_over_entered_unit():
    got = _unit_evidence("1629 K St NW Suite 400", registry_line="1629 K St NW Suite 300").registry_address("E1")
    assert "300" in got and "400" not in got


def test_lone_word_overlap_caps_high_at_medium():
    """R8a: a HIGH built on one rare shared word becomes MEDIUM, entity kept.

    Ablation: delete `lone_word_overlap` from STAGES and the tier stays HIGH.
    """
    d = decide(resolved(), StubEvidence(lone_word=True))
    assert (d.entity_id, d.confidence, d.resolution_note) == ("E1", "MEDIUM", "lone_word_overlap")
    assert "lone_word_overlap" in d.fired


def test_lone_word_overlap_leaves_medium_and_unresolved_rows_alone():
    ev = StubEvidence(lone_word=True)
    assert dec.lone_word_overlap(resolved("MEDIUM"), ev).fired == ()
    assert dec.lone_word_overlap(unresolved(), ev).fired == ()


NO_ADDRESS = ""


def test_partial_name_without_address_is_withheld_not_medium():
    """R9c: blank address plus a registry leftover withholds the entity.

    Ablation: delete `partial_name_no_address` from STAGES and the row stays MEDIUM.
    """
    d = dec.partial_name_no_address(resolved("MEDIUM"), StubEvidence(NO_ADDRESS, partial=(True, False)))
    assert (d.entity_id, d.suggested_entity_id, d.confidence) == (None, "E1", "REVIEW")
    assert d.resolution_note == "partial_name_no_address"


def test_typo_only_evidence_without_address_is_withheld():
    d = dec.partial_name_no_address(resolved("MEDIUM"), StubEvidence(NO_ADDRESS, partial=(False, True)))
    assert d.confidence == "REVIEW"


def test_partial_name_rule_spares_exact_identity_and_addressed_rows():
    exact = StubEvidence(NO_ADDRESS, partial=(True, True), exact_identity=True)
    assert dec.partial_name_no_address(resolved("MEDIUM"), exact).fired == ()
    addressed = StubEvidence("1600 Pennsylvania Ave NW", partial=(True, True))
    assert dec.partial_name_no_address(resolved("MEDIUM"), addressed).fired == ()
    assert dec.partial_name_no_address(resolved("MEDIUM"), StubEvidence(NO_ADDRESS)).fired == ()


def test_wrong_number_with_registry_leftover_is_withheld():
    """R9d. Ablation: delete the stage and the MEDIUM stands."""
    ev = StubEvidence(partial=(True, False))
    d = dec.partial_name_wrong_number(resolved("MEDIUM", "house_number_mismatch"), ev)
    assert (d.entity_id, d.suggested_entity_id, d.confidence) == (None, "E1", "REVIEW")
    clean = dec.partial_name_wrong_number(
        resolved("MEDIUM", "house_number_mismatch"), StubEvidence(partial=(False, False)))
    assert clean.fired == ()
    other = dec.partial_name_wrong_number(resolved("MEDIUM", "no_house_number"), ev)
    assert other.fired == ()


def test_decide_runs_both_partial_name_stages():
    """Ablation: remove either stage from STAGES and the matching row stays MEDIUM."""
    no_addr = decide(resolved("MEDIUM"), StubEvidence(NO_ADDRESS, partial=(True, False), references_known_brand=True))
    assert no_addr.confidence == "REVIEW" and no_addr.suggested_entity_id == "E1"
    wrong_num = decide(resolved("HIGH"), StubEvidence(verdict="house_number_mismatch", partial=(True, False), references_known_brand=True))
    assert wrong_num.confidence == "REVIEW" and wrong_num.resolution_note == "partial_name_wrong_number"
