import warnings

import pandas as pd
import pytest

from src.clean_names import token_document_frequency, token_name_index
from src.disambiguate import (
    _is_exact_name_identity,
    build_address_index,
    find_colocated_businesses,
    references_known_brand,
)
from src.review import BUCKET_DISCARD, ReviewContext, classify_row
from src.entity_group_mapping import ApprovedMappingLoadWarning
from src.pipeline import (
    _resolution_cols,
    enhance_with_api,
    process_complaints,
    process_complaints_clustered,
)


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "E006",
                "registered_name": "Starbucks Coffee",
                "address_line1": "1801 Connecticut Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
            {
                "entity_id": "Dfa025039034e",
                "registered_name": "Dupont Circle Pharmacy",
                "address_line1": "1506 21st St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20036,
            },
            {
                "entity_id": "E009",
                "registered_name": "Whole Foods Market",
                "address_line1": "1440 P St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20005,
            },
        ]
    )


def test_output_includes_runner_up_alternates(reference_df):
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Dupont", "entered_address": "1801 Connecticut Ave NW"}]
    )
    result = process_complaints(complaints, reference_df).iloc[0]

    # The generic-word safety net (lacks_distinctive_name_evidence) should
    # now resolve this correctly to the real Starbucks — "Dupont" alone
    # isn't brand evidence, it's just shared with an unrelated real
    # business ("Dupont Circle Pharmacy") purely because of the
    # neighborhood name. Before that fix, WRatio confidently and
    # un-tie-ably picked the pharmacy instead.
    assert result["suggested_name"] == "Starbucks Coffee"
    assert result["entity_id"] == "E006"
    # The wrong pick should still be visible as a runner-up regardless.
    alternates = {result["alt_name_2"], result["alt_name_3"]}
    assert "Dupont Circle Pharmacy" in alternates


def test_alternate_columns_include_address(reference_df):
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Dupont", "entered_address": "1801 Connecticut Ave NW"}]
    )
    result = process_complaints(complaints, reference_df).iloc[0]
    for col in ("alt_address_2", "alt_address_3", "alt_entity_id_2", "alt_entity_id_3"):
        assert col in result.index
    assert result["alt_address_2"] == "1506 21st St NW" or result["alt_address_3"] == "1506 21st St NW"


def test_alternate_columns_present_for_every_row(reference_df):
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "Whole Foods", "entered_address": "1440 P St NW"},
            {"entered_business_name": "", "entered_address": ""},
        ]
    )
    result = process_complaints(complaints, reference_df)
    for col in ("alt_name_2", "alt_score_2", "alt_name_3", "alt_score_3"):
        assert col in result.columns

    # A blank name has no candidates at all, so alternates should be null
    # rather than crashing or fabricating a value.
    blank_row = result.iloc[1]
    assert pd.isna(blank_row["alt_name_2"])
    assert pd.isna(blank_row["alt_name_3"])


def test_dense_premise_rescue_requires_a_name_that_leads_the_tenant(registry_indexes):
    """A shared tower's house number identifies the building, not a tenant.

    The six P1 rows used to resolve HIGH from one shared distinctive token plus
    a house number at 1629 K St NW / 80 M St SE.  The strong-name controls pin
    the other half of the owner's ruling: exact/leading names may still resolve
    HIGH at those same dense premises.  S1076 also pins stopword normalization,
    so this cannot narrow back to literal whole-string identity.
    """
    reference = pd.read_csv("data/reference/dc_businesses.csv")
    stress = pd.read_csv("data/synthetic/eval_stress_cases_v1_150.csv").rename(
        columns={
            "case_id": "complaint_id",
            "entered_name": "entered_business_name",
        }
    )
    p1_ids = {"S1013", "S1014", "S1015", "S1017", "S1025", "S1026"}
    high_controls = {"S1022", "S1023", "S1076"}
    selected = stress[stress["complaint_id"].isin(p1_ids | high_controls)]

    result = process_complaints(
        selected[["complaint_id", "entered_business_name", "entered_address"]],
        reference, **registry_indexes,
    ).set_index("complaint_id")

    assert set(result.loc[sorted(p1_ids), "confidence"]) == {"REVIEW"}
    assert result.loc[sorted(p1_ids), "entity_id"].isna().all()
    assert set(result.loc[sorted(high_controls), "confidence"]) == {"HIGH"}
    assert result.loc[sorted(high_controls), "entity_id"].notna().all()


@pytest.fixture
def subtenant_reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "Bd39cb9667ce8",
                "registered_name": "Lincoln House Restaurant",
                "address_line1": "504 506 10TH ST NW",
                "city": "Washington", "state": "DC", "zip": 20004,
            },
            {
                "entity_id": "E006",
                "registered_name": "Starbucks Coffee",
                "address_line1": "1801 Connecticut Ave NW",
                "city": "Washington", "state": "DC", "zip": 20009,
            },
        ]
    )


def test_subtenant_surfaces_colocated_business_as_lead(subtenant_reference_df):
    # "Lincoln's Waffle Shop" is absent under its public name but is licensed
    # under the co-located "Lincoln House Restaurant". Name matching finds
    # nothing real, so the reverse-address fallback should surface the parent
    # as a lead — without ever asserting it as the matched entity.
    complaints = pd.DataFrame(
        [{"entered_business_name": "Lincoln's Waffle Shop", "entered_address": "504 10th St NW"}]
    )
    result = process_complaints(complaints, subtenant_reference_df).iloc[0]

    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["confidence"] == "REVIEW"
    assert "Lincoln House Restaurant [Bd39cb9667ce8]" in result["address_registered_businesses"]


def test_address_lead_blank_when_no_colocated_business(subtenant_reference_df):
    # A name+address that resolves cleanly should carry no address lead — the
    # column exists but stays empty when the fallback doesn't fire.
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave NW"}]
    )
    result = process_complaints(complaints, subtenant_reference_df).iloc[0]
    assert result["entity_id"] == "E006"
    assert result["address_registered_businesses"] == ""


def test_addressless_garbage_shortcircuits_to_no_match(subtenant_reference_df):
    # Junk with no address and no real brand token only grazes generic
    # vocabulary — there's nothing for a human to review, so it's NO_MATCH,
    # not REVIEW.
    complaints = pd.DataFrame(
        [{"entered_business_name": "🍕🍕 the best 🍕🍕", "entered_address": ""}]
    )
    result = process_complaints(complaints, subtenant_reference_df).iloc[0]
    assert result["confidence"] == "NO_MATCH"


def test_franchise_tie_without_address_stays_review():
    # A real brand with several locations and no distinguishing address is a
    # genuine tie — it must stay REVIEW, not get swept into the garbage
    # NO_MATCH short-circuit.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Trader Joe's #819",
             "address_line1": "5335 Wisconsin Ave NW", "city": "Washington", "state": "DC", "zip": 20015},
            {"entity_id": "B2", "registered_name": "Trader Joe's #820",
             "address_line1": "701 Monroe St NE", "city": "Washington", "state": "DC", "zip": 20017},
        ]
    )
    result = process_complaints(
        pd.DataFrame([{"entered_business_name": "Trader Joe's", "entered_address": ""}]), ref
    ).iloc[0]
    assert result["confidence"] == "REVIEW"


def test_misspelled_brand_without_address_stays_review():
    # "Starbux" is a typo of a real brand, not garbage — exact token
    # membership can't see it, but the fuzzy candidate check must, so it stays
    # REVIEW rather than being swept into the garbage NO_MATCH short-circuit.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Starbucks Coffee Company",
             "address_line1": "1501 Connecticut Ave NW", "city": "Washington", "state": "DC", "zip": 20036},
            {"entity_id": "B2", "registered_name": "Starbucks Coffee",
             "address_line1": "50 Massachusetts Ave NE", "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    result = process_complaints(
        pd.DataFrame([{"entered_business_name": "Starbux", "entered_address": ""}]), ref
    ).iloc[0]
    assert result["confidence"] == "REVIEW"


def test_colloquial_determiner_is_not_brand_evidence(subtenant_reference_df):
    # "some grocery store" is a category description, not a brand. "SOME"
    # happens to exist in the registry (business "SOME INC") but in this
    # context it's a colloquial determiner — should be NO_MATCH when no
    # address is given.
    complaints = pd.DataFrame(
        [{"entered_business_name": "some grocery store", "entered_address": "DC"}]
    )
    result = process_complaints(complaints, subtenant_reference_df).iloc[0]
    assert result["confidence"] == "NO_MATCH"


@pytest.fixture
def suffix_variant_reference_df():
    return pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Adilas Tech LLC",
             "address_line1": "916 PENNSYLVANIA AVE SE",
             "city": "Washington", "state": "DC", "zip": 20003},
            {"entity_id": "B2", "registered_name": "Some Other LLC",
             "address_line1": "200 PENNSYLVANIA ST NW",
             "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )


def test_suffix_conflict_shared_basename_downgrades_to_review(suffix_variant_reference_df):
    complaints = pd.DataFrame(
        [{"entered_business_name": "Adilas Tech", "entered_address": "916 Pennsylvania St SE"}]
    )
    result = process_complaints(complaints, suffix_variant_reference_df).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["resolution_notes"] == "suffix_conflict"
    assert "ST" in result["suggested_address"]


def test_single_variant_suffix_mismatch_downgrades_to_review(suffix_variant_reference_df):
    # Even when only one suffix variant is on file, an entered "Wisconsin St"
    # against a registered "Wisconsin Ave" is a wrong-suffix discrepancy: the
    # complainant may be describing a different location, so force REVIEW rather
    # than silently resolving. Mirrors adversarial wrong_street_suffix cases.
    ref = pd.DataFrame(
        [
            {"entity_id": "B3", "registered_name": "Wisconsin Bakery",
             "address_line1": "1545 WISCONSIN AVE NW",
             "city": "Washington", "state": "DC", "zip": 20007},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Wisconsin Bakery", "entered_address": "1545 Wisconsin St NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["resolution_notes"] == "suffix_conflict"
    assert "ST" in result["suggested_address"]


def test_junk_registry_address_downgrades_to_review():
    # Deterministic-path twin of the API junk-address guard: a name match to a
    # registry entry whose own address is unparseable ("NW") has nothing to
    # corroborate it, so it must not resolve on the name alone. Reproduces the
    # C839 "CAVA MEZZE GRILL" -> "MEZ General Services" @ "NW" false positive.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "MEZ General Services",
             "address_line1": "NW", "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "MEZ General", "entered_address": "50 Massachusetts Ave NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["resolution_notes"] == "registry_address_unverifiable"


def test_vague_entered_address_still_resolves_against_real_registry_street():
    # The guard is one-sided: a *vague entered* address (no house number) must
    # still resolve when the registry side has a real street, so we don't break
    # the intersection/neighborhood cases the API layer relies on.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Compass Coffee",
             "address_line1": "1535 7TH ST NW", "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Compass Coffee", "entered_address": "7th St NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["resolution_notes"] != "registry_address_unverifiable"


def test_resolved_match_uses_registry_address():
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Unique Bistro",
             "address_line1": "100 MAIN ST NW",
             "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Unique Bistro", "entered_address": "100 Main Stret NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert "MAIN ST NW" in result["suggested_address"]
    assert "STRET" not in result["suggested_address"]


def test_wrong_street_name_downgrades_to_review_with_suggestion():
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Cafe Berlin",
             "address_line1": "322 MASSACHUSETTS AVE NE",
             "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Cafe Berlin", "entered_address": "322 Maryland Ave NE"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["suggested_entity_id"] == "B1"
    assert result["resolution_notes"] == "street_name_mismatch"


def test_quadrant_veto_records_what_it_rejected():
    """A veto is not the same as having found nothing.

    The quadrant safety net used to discard a perfect name match silently, so
    a row where the pipeline scored PUPATELLA PIZZA at 100 and rejected it
    over NW-vs-NE reached the human review queue looking like a dead end,
    with nothing for the reviewer to accept or reject. The rejected entity is
    now recorded alongside the reason. entity_id and confidence are
    unaffected — this feeds a human, never an automated decision.
    """
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Pupatella Pizza",
             "address_line1": "301 MASSACHUSETTS AVE NE",
             "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Pupatella Pizza", "entered_address": "301 Massachusetts Ave NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["suggested_entity_id"] == "B1"
    assert result["resolution_notes"] == "quadrant_conflict"


def test_generic_name_veto_records_nothing_to_confirm():
    """The counterpart guard must stay silent.

    lacks_distinctive_name_evidence fires when the only thing shared with a
    candidate is generic vocabulary. There is no defensible business to put
    in front of a reviewer in that case, and offering one would reintroduce
    exactly the coincidental matches the guard exists to suppress.
    """
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Dupont Circle Pharmacy",
             "address_line1": "1500 CONNECTICUT AVE NW",
             "city": "Washington", "state": "DC", "zip": 20036},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Dupont", "entered_address": "1500 Connecticut Ave NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["confidence"] in ("REVIEW", "NO_MATCH")
    assert not result["suggested_entity_id"]


def test_wrong_adjacent_street_downgrades_to_review():
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Maketto LLC",
             "address_line1": "1351 H ST NE",
             "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Maketto", "entered_address": "1351 I St NE"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert result["suggested_entity_id"] == "B1"
    assert result["resolution_notes"] == "street_name_mismatch"


def test_transposed_house_number_downgrades_high_to_medium():
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Pupatella Pizza",
             "address_line1": "301 MASSACHUSETTS AVE NE",
             "city": "Washington", "state": "DC", "zip": 20003},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Pupatella Pizza", "entered_address": "310 Massachusetts Ave NE"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "MEDIUM"


def test_ocr_house_number_resolves_high():
    # An exact name match resolves HIGH straight from the primary WRatio
    # path, unrelated to the OCR fix. Without the OCR correction, the
    # address-consistency safety net would see entered "135" (only the clean
    # digit run before the OCR'd "I") fail to fall in registry range 1351 and
    # downgrade HIGH -> MEDIUM (house_number_mismatch) even though the address
    # is actually correct. With the fix, "135I" -> "1351" matches exactly and
    # the downgrade never fires.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Maketto",
             "address_line1": "1351 H ST NE",
             "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Maketto", "entered_address": "135I H St NE"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "HIGH"
    assert "1351" in result["suggested_address"]


def test_intersection_address_caps_exact_name_match_at_medium():
    # "Pennsylvania Ave SE at 3rd" parses cleanly as a street (usaddress
    # shoves "at 3rd" into an ignored OccupancyType/Identifier pair), so an
    # otherwise-unique exact name match resolves via the primary WRatio path
    # directly at HIGH — bypassing every address-based confidence check,
    # which only run for REVIEW/NO_MATCH rows. The intersection-address cap
    # must catch this one directly in the pipeline.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Santa Rosa Taqueria",
             "address_line1": "301 PENNSYLVANIA AVE SE",
             "city": "Washington", "state": "DC", "zip": 20003},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Santa Rosa Taqueria", "entered_address": "Pennsylvania Ave SE at 3rd"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "MEDIUM"


def test_bare_street_without_house_number_caps_at_medium():
    # Inverted 2026-09-24. This test used to guard that a bare street stayed
    # HIGH. The owner ruled "A complaint with no house number can never be
    # rated HIGH.": HIGH exports without review, and only a house number
    # confirms which premises the consumer meant. The entity still resolves.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Annie's Hardware",
             "address_line1": "1200 8TH ST NE",
             "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Annie's Hardware", "entered_address": "8th St NE"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "MEDIUM"


def test_corner_of_address_resolves_via_disambiguation():
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Georgetown Cupcake LLC",
             "address_line1": "3301 M ST NW",
             "city": "Washington", "state": "DC", "zip": 20007},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Georgetown Cupcake", "entered_address": "corner of M and 33rd NW"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "MEDIUM"


def test_generic_adjective_phrase_is_not_brand_evidence(subtenant_reference_df):
    # "best place ever" uses words that individually appear in the registry
    # and co-occur rarely, but the phrase is generic English, not a brand.
    complaints = pd.DataFrame(
        [{"entered_business_name": "💅✨ best place ever ✨💅", "entered_address": ""}]
    )
    result = process_complaints(complaints, subtenant_reference_df).iloc[0]
    assert result["confidence"] == "NO_MATCH"


def test_enhance_with_api_is_noop_without_key(reference_df):
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave NW"},
            {"entered_business_name": "some random pop-up", "entered_address": "Random Pl NW"},
        ]
    )
    base = process_complaints(complaints, reference_df)
    enhanced = enhance_with_api(base, reference_df, api_key=None)
    pd.testing.assert_frame_equal(base, enhanced)


def test_enhance_with_api_upgrades_unresolved_row_without_touching_resolved_row(reference_df, monkeypatch):
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave NW"},
            {"entered_business_name": "some random pop-up shop", "entered_address": "Random Pl NW"},
        ]
    )
    base = process_complaints(complaints, reference_df)
    assert base.loc[0, "confidence"] == "HIGH"
    assert base.loc[1, "confidence"] in ("REVIEW", "NO_MATCH")

    def fake_resolve(unresolved_rows, ref_df, api_key):
        return pd.DataFrame(
            {
                "entity_id": {1: "E009"},
                "suggested_name": {1: "Whole Foods Market"},
                "suggested_address": {1: "1440 P St NW"},
                "confidence": {1: "MEDIUM"},
                "resolution_notes": {1: "foursquare"},
            }
        )

    monkeypatch.setattr("src.api_resolve.resolve_via_foursquare", fake_resolve)
    enhanced = enhance_with_api(base, reference_df, api_key="fake-key")

    assert enhanced.loc[0, "confidence"] == "HIGH"
    assert enhanced.loc[0, "entity_id"] == base.loc[0, "entity_id"]
    assert enhanced.loc[1, "entity_id"] == "E009"
    assert enhanced.loc[1, "confidence"] == "MEDIUM"
    assert enhanced.loc[1, "resolution_notes"] == "foursquare"


def test_enhancement_pass_clears_the_veto_it_supersedes(reference_df, monkeypatch):
    """A pass that resolves a vetoed row must not leave the rejected entity in
    suggested_entity_id.

    The pass overwrites resolution_notes with its own note, so a surviving
    suggested_entity_id would be a veto with no stated reason — and the review
    queue offers a withheld entity *above* the actual match, pre-selected. On
    legal case data that is one click from recording the wrong-quadrant
    business the safety net exists to reject.
    """
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave SE"}]
    )
    base = process_complaints(complaints, reference_df)
    assert base.loc[0, "suggested_entity_id"] == "E006", "expected the quadrant veto to fire"
    assert base.loc[0, "resolution_notes"] == "quadrant_conflict"
    assert pd.isna(base.loc[0, "entity_id"]) or not base.loc[0, "entity_id"]

    def fake_resolve(unresolved_rows, ref_df, api_key):
        return pd.DataFrame(
            {
                "entity_id": {0: "E009"},
                "suggested_name": {0: "Whole Foods Market"},
                "confidence": {0: "MEDIUM"},
                "resolution_notes": {0: "foursquare"},
            }
        )

    monkeypatch.setattr("src.api_resolve.resolve_via_foursquare", fake_resolve)
    enhanced = enhance_with_api(base, reference_df, api_key="k")

    assert enhanced.loc[0, "entity_id"] == "E009"
    assert not enhanced.loc[0, "suggested_entity_id"] or pd.isna(enhanced.loc[0, "suggested_entity_id"])


def test_enhancement_pass_leaves_a_veto_it_did_not_resolve(reference_df, monkeypatch):
    """The clearing above is scoped to rows the pass actually resolved: a row
    it passes over keeps the held-back match the reviewer needs."""
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave SE"}]
    )
    base = process_complaints(complaints, reference_df)
    assert base.loc[0, "suggested_entity_id"] == "E006"

    monkeypatch.setattr(
        "src.api_resolve.resolve_via_foursquare",
        lambda unresolved_rows, ref_df, api_key: pd.DataFrame({"entity_id": {}}),
    )
    enhanced = enhance_with_api(base, reference_df, api_key="k")
    assert enhanced.loc[0, "suggested_entity_id"] == "E006"


# Group D: a landmark-only address cannot corroborate a name match


def test_landmark_only_address_is_held_for_review(reference_df):
    """An address naming no street leaves the match resting on the name alone.

    address_consistency_check returns "ok" here — correctly, since a vague
    address can't contradict anything — so without this net an exact name match
    resolves HIGH off an address that pins nothing a registry entry could be
    checked against.
    """
    complaints = pd.DataFrame(
        [{"entered_business_name": "Whole Foods Market", "entered_address": "Union Market near 5th and Neal"}]
    )
    result = process_complaints(complaints, reference_df).iloc[0]

    assert result["confidence"] == "REVIEW"
    assert not result["entity_id"] or pd.isna(result["entity_id"])
    # Held back, not discarded: the reviewer gets a named business to judge.
    assert result["suggested_entity_id"] == "E009"
    assert result["resolution_notes"] == "address_names_no_street"
    # Not the candidate's registry address — this net declined to confirm that
    # location, and suggested_address becomes final_address on export.
    assert "1440 P ST NW" not in result["suggested_address"]


def test_a_precise_address_is_unaffected_by_the_landmark_net(reference_df):
    complaints = pd.DataFrame(
        [{"entered_business_name": "Whole Foods Market", "entered_address": "1440 P St NW"}]
    )
    result = process_complaints(complaints, reference_df).iloc[0]
    assert result["entity_id"] == "E009"
    assert result["confidence"] == "HIGH"


def test_cross_street_address_caps_at_medium_but_still_resolves(reference_df):
    """"near 14th" can't confirm a house number, but it does pin the street —
    weaker than a full address, stronger than a landmark. MEDIUM, not REVIEW."""
    complaints = pd.DataFrame(
        [{"entered_business_name": "Whole Foods Market", "entered_address": "P St NW near 14th"}]
    )
    result = process_complaints(complaints, reference_df).iloc[0]
    assert result["entity_id"] == "E009"
    assert result["confidence"] == "MEDIUM"


# Group G: a bare category name plus an address is not an identification


def _medical_supply_reference_df():
    """Two medical supply businesses in one shared building, as the real
    registry has (1231 Marion Barry Ave SE hosts 36 registrations, two of them
    medical supply outfits), plus enough filler to make MEDICAL and SUPPLY each
    individually generic."""
    rows = [
        {
            "entity_id": "D19a8c9ddc3bd",
            "registered_name": "Anacostia Medical Supply",
            "address_line1": "1231 Marion Barry Avenue SE, Suite 102",
            "city": "Washington",
            "state": "DC",
            "zip": 20020,
        },
        {
            "entity_id": "BL400313900714",
            "registered_name": "Emergency Medical Supply and Training",
            "address_line1": "1231 Marion Barry Ave SE",
            "city": "Washington",
            "state": "DC",
            "zip": 20020,
        },
    ]
    rows += [
        {
            "entity_id": f"M{i:03d}",
            "registered_name": f"{w} Medical Supply",
            "address_line1": f"{100 + i} K St NW",
            "city": "Washington",
            "state": "DC",
            "zip": 20005,
        }
        for i, w in enumerate(("Brightstar", "Lenox", "Kestrel"))
    ]
    rows += [
        {
            "entity_id": f"F{i:03d}",
            "registered_name": f"Medical {w} Center",
            "address_line1": f"{200 + i} L St NW",
            "city": "Washington",
            "state": "DC",
            "zip": 20005,
        }
        for i, w in enumerate(range(15))
    ]
    rows += [
        {
            "entity_id": f"S{i:03d}",
            "registered_name": f"Office Supply {w}",
            "address_line1": f"{300 + i} M St NW",
            "city": "Washington",
            "state": "DC",
            "zip": 20005,
        }
        for i, w in enumerate(range(15))
    ]
    return pd.DataFrame(rows)


def test_bare_category_name_does_not_resolve_off_a_matching_address():
    """The phrase rescue's safety argument is that the address independently
    confirms the match. It doesn't here: the entered address is a shared
    building hosting two medical supply businesses, so an exact house-number
    match picks one of them arbitrarily and calls it HIGH."""
    complaints = pd.DataFrame(
        [{"entered_business_name": "Medical Supply", "entered_address": "1231 Marion Barry Ave SE"}]
    )
    result = process_complaints(complaints, _medical_supply_reference_df()).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert not result["entity_id"] or pd.isna(result["entity_id"])


def test_the_qualified_business_still_resolves_at_the_same_address():
    """The same entity failed in both directions before this: unreachable by
    its real name, reachable by the bare category. Naming it must still work."""
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Anacostia Medical Supply",
                "entered_address": "1231 Marion Barry Ave SE",
            }
        ]
    )
    result = process_complaints(complaints, _medical_supply_reference_df()).iloc[0]
    assert result["entity_id"] == "D19a8c9ddc3bd"
    assert result["confidence"] == "HIGH"


def test_process_complaints_clustered(reference_df):
    complaints = pd.DataFrame([
        {"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave NW"},
        {"entered_business_name": "Starbucks", "entered_address": "1801 Connecticut Ave NW"},
        {"entered_business_name": "StubHub", "entered_address": ""},
    ])
    result = process_complaints_clustered(complaints, reference_df)
    assert len(result) == 3
    assert "brand_cluster" in result.columns
    assert "sub_cluster" in result.columns
    assert result.iloc[0]["entity_id"] == "E006"
    assert result.iloc[1]["entity_id"] == "E006"
    assert result.iloc[2]["resolution_notes"] == "derived_brand"


def test_clustered_members_keep_their_own_identity_not_the_representatives(reference_df):
    """Regression test for the clone bug: process_complaints_clustered() used
    to do `row_dict = rep_res.copy()` for every member of a sub-cluster,
    which overwrote each member's own entered_business_name/complaint_id
    (and any other original input column) with the representative's. All
    three rows below land in the same brand/location sub-cluster and should
    share the representative's resolved entity_id, but each must keep its
    own raw complaint identity — that raw-string-to-entity mapping is the
    entire point of the tool."""
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "X1",
                "entered_business_name": "Starbucks Coffee",
                "entered_address": "1801 Connecticut Ave NW",
            },
            {
                "complaint_id": "X2",
                "entered_business_name": "STARBUCKS COFFEE",
                "entered_address": "1801 Connecticut Ave NW",
            },
            {
                "complaint_id": "X3",
                "entered_business_name": "Starbucks",
                "entered_address": "1801 Connecticut Ave NW",
            },
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)

    # Own identity preserved per row -- this is what the clone bug destroyed.
    assert result["complaint_id"].tolist() == ["X1", "X2", "X3"]
    assert result["entered_business_name"].tolist() == [
        "Starbucks Coffee",
        "STARBUCKS COFFEE",
        "Starbucks",
    ]

    # All three still resolve to the same sub-cluster's representative entity.
    assert result["entity_id"].tolist() == ["E006", "E006", "E006"]
    assert (result["sub_cluster"] == result["sub_cluster"].iloc[0]).all()


def test_clustered_member_without_house_number_is_never_high(reference_df):
    """The clustered path obeys the owner's rule "A complaint with no house
    number can never be rated HIGH." (2026-09-24). Both rows resolve to the
    same entity; only the one with a house number may stay HIGH."""
    complaints = pd.DataFrame(
        [
            {"complaint_id": "H1", "entered_business_name": "Starbucks Coffee",
             "entered_address": "1801 Connecticut Ave NW"},
            {"complaint_id": "H2", "entered_business_name": "Starbucks Coffee",
             "entered_address": "Connecticut Ave NW"},
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)
    assert result["entity_id"].tolist() == ["E006", "E006"]
    assert result["confidence"].tolist() == ["HIGH", "MEDIUM"]


def test_clustered_output_preserves_row_count_and_order(reference_df):
    """The result of process_complaints_clustered() must line up 1:1 with the
    input: same number of rows, same order, regardless of how clustering
    happens to group/reorder internally while resolving."""
    complaints = pd.DataFrame(
        [
            {"complaint_id": "A1", "entered_business_name": "Whole Foods Market", "entered_address": "1440 P St NW"},
            {"complaint_id": "A2", "entered_business_name": "StubHub", "entered_address": ""},
            {"complaint_id": "A3", "entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave NW"},
            {"complaint_id": "A4", "entered_business_name": "Dupont Circle Pharmacy", "entered_address": "1506 21st St NW"},
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)
    assert len(result) == len(complaints)
    assert result["complaint_id"].tolist() == complaints["complaint_id"].tolist()
    assert result["entered_business_name"].tolist() == complaints["entered_business_name"].tolist()


def test_use_clustering_flag_can_be_disabled(tmp_path, monkeypatch):
    """Regression test for the CLI flag bug: --use-clustering used to be
    `action="store_true", default=True`, which pins the value permanently to
    True no matter what's passed on the command line -- there was no way to
    reach the row-level pipeline from the CLI. Runs main() in-process (no
    subprocess) against the real sample data and checks which code path ran
    by whether the clustering-only columns (brand_cluster/sub_cluster) show
    up in the output -- process_complaints() never adds them,
    process_complaints_clustered() always does."""
    import sys

    from src.pipeline import main

    input_csv = tmp_path / "in.csv"
    input_csv.write_text(
        "complaint_id,entered_business_name,entered_address\n"
        "Z1,Starbucks Coffee,1801 Connecticut Ave NW\n"
    )
    reference_csv = tmp_path / "ref.csv"
    reference_csv.write_text(
        "entity_id,registered_name,address_line1,city,state,zip\n"
        "E006,Starbucks Coffee,1801 Connecticut Ave NW,Washington,DC,20009\n"
    )

    clustered_out = tmp_path / "clustered.csv"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pipeline.py",
            "--input",
            str(input_csv),
            "--output",
            str(clustered_out),
            "--reference",
            str(reference_csv),
        ],
    )
    main()  # default: clustering on
    clustered_result = pd.read_csv(clustered_out)
    assert "brand_cluster" in clustered_result.columns

    row_level_out = tmp_path / "row_level.csv"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pipeline.py",
            "--input",
            str(input_csv),
            "--output",
            str(row_level_out),
            "--reference",
            str(reference_csv),
            "--no-use-clustering",
        ],
    )
    main()  # explicitly disabled -- this is exactly what the bug made impossible
    row_level_result = pd.read_csv(row_level_out)
    assert "brand_cluster" not in row_level_result.columns



@pytest.fixture
def tied_no_name_lead_reference_df():
    """Two same-brand rows at one address that neither _name_leads_candidate
    nor plain address scoring can separate (same shape as
    tests/test_disambiguate.py's tied_no_name_lead_df)."""
    return pd.DataFrame(
        [
            {
                "entity_id": "BL65004728",
                "registered_name": "BUSBOYS AND POETS-14 & V",
                "address_line1": "1390 V ST NW",
                "city": "Washington", "state": "DC", "zip": 20009,
            },
            {
                "entity_id": "B4bc33ba517ab",
                "registered_name": "TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE",
                "address_line1": "1390 V ST NW",
                "city": "Washington", "state": "DC", "zip": 20009,
            },
        ]
    )


_MAPPING_COLUMNS = [
    "source_entity_id", "canonical_entity_id", "group_id",
    "standardized_address", "source_entity_ids", "registered_names",
    "grouping_evidence", "reviewer_notes", "approved_at_build",
]


def _write_mapping_csv(path, group_id="GRP-TEST"):
    rows = [
        {
            "source_entity_id": "BL65004728",
            "canonical_entity_id": "B4bc33ba517ab",
            "group_id": group_id,
            "standardized_address": "1390 V ST NW, WASHINGTON, DC",
            "source_entity_ids": "BL65004728 | B4bc33ba517ab",
            "registered_names": "BUSBOYS AND POETS-14 & V | TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE",
            "grouping_evidence": "same_storefront",
            "reviewer_notes": "test fixture",
            "approved_at_build": "2026-07-28T00:00:00",
        },
        {
            "source_entity_id": "B4bc33ba517ab",
            "canonical_entity_id": "B4bc33ba517ab",
            "group_id": group_id,
            "standardized_address": "1390 V ST NW, WASHINGTON, DC",
            "source_entity_ids": "BL65004728 | B4bc33ba517ab",
            "registered_names": "BUSBOYS AND POETS-14 & V | TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE",
            "grouping_evidence": "same_storefront",
            "reviewer_notes": "test fixture",
            "approved_at_build": "2026-07-28T00:00:00",
        },
    ]
    pd.DataFrame(rows)[_MAPPING_COLUMNS].to_csv(path, index=False)


def test_process_complaints_resolves_tie_via_approved_mapping(tied_no_name_lead_reference_df, tmp_path):
    mapping_path = tmp_path / "approved_mapping.csv"
    _write_mapping_csv(mapping_path)

    # Deliberately not the plain "Busboys and Poets" used in the
    # disambiguate.py-level tests: against this tiny 2-row reference_df, that
    # phrasing already resolves confidently through classify_match's
    # name-only WRatio path (no genuine tie among only two rows), so it never
    # reaches disambiguate_by_address at all. This looser phrasing scores
    # below MEDIUM_SCORE_THRESHOLD against both rows -- entering the pipeline
    # at NO_MATCH, same as the real CVS cases entering at REVIEW -- so the row
    # actually reaches the address-tie tie-break this test exercises.
    complaints = pd.DataFrame(
        [{"entered_business_name": "the busboys and poets on V street", "entered_address": "1390 V St NW"}]
    )
    result = process_complaints(
        complaints, tied_no_name_lead_reference_df, mapping_path=str(mapping_path)
    ).iloc[0]

    assert result["entity_id"] == "B4bc33ba517ab"
    assert result["suggested_name"] == "TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE"
    assert result["confidence"] == "HIGH"  # exact house number entered
    assert result["resolution_notes"] == "approved_entity_group_tie_break:GRP-TEST"
    assert pd.isna(result["suggested_entity_id"]) or result["suggested_entity_id"] is None


def test_process_complaints_falls_closed_when_mapping_file_absent(tied_no_name_lead_reference_df, tmp_path):
    missing_path = tmp_path / "does_not_exist.csv"
    complaints = pd.DataFrame(
        [{"entered_business_name": "the busboys and poets on V street", "entered_address": "1390 V St NW"}]
    )
    with pytest.warns(ApprovedMappingLoadWarning, match="file not found"):
        result = process_complaints(
            complaints, tied_no_name_lead_reference_df, mapping_path=str(missing_path)
        ).iloc[0]

    # Byte-identical to the zero-mapping baseline: still ambiguous, still REVIEW.
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["confidence"] == "REVIEW"


def test_process_complaints_default_mapping_path_resolves_real_cvs_case(registry_indexes):
    """End-to-end sanity check against the real tracked registry and mapping
    file (read-only), with no mapping_path override -- proves the default
    parameter is what scripts/eval_against_labels.py's unmodified call to
    process_complaints(complaints_df, reference_df) relies on."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [{
            "complaint_id": "C002",
            "entered_business_name": "CVS Connecticut Ave",
            "entered_address": "5013 Conn Ave NW",
        }]
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", ApprovedMappingLoadWarning)
        result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert result["entity_id"] == "BL70100309"
    assert result["confidence"] == "HIGH"
    assert result["resolution_notes"] == "approved_entity_group_tie_break:GRP277a8c7a15ae"


def test_lowercased_quadrant_resolves_the_same_as_an_uppercased_one(registry_indexes):
    """Ablation for the lowercase-quadrant demotion (fixed 2026-09-15).

    Against the old `abbreviate_directional`, the second row here returned no
    entity_id and confidence REVIEW while the first resolved HIGH, although
    `standardize_address` renders both entered strings to the byte-identical
    '5013 CONNECTICUT AVE NW, WASHINGTON, DC 20008'. The difference was the
    quadrant token alone: 'nw' missed the NORTHWEST -> NW table and reached
    disambiguate.py's direction comparison un-normalized, where it read as a
    conflict against the registry's 'NW'.

    MEASURED 2026-09-15 across the four Tier A sets, lowercasing every
    entered_address: 95 of 161 rows changed confidence and 87 lost entity_id
    before the fix, 5 and 0 after. Casing is not a content difference and must
    not move a decision."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "C002U",
                "entered_business_name": "CVS Connecticut Ave",
                "entered_address": "5013 Conn Ave NW",
            },
            {
                "complaint_id": "C002L",
                "entered_business_name": "cvs connecticut ave",
                "entered_address": "5013 conn ave nw",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)
    upper = result[result["complaint_id"] == "C002U"].iloc[0]
    lower = result[result["complaint_id"] == "C002L"].iloc[0]

    assert upper["entity_id"] == "BL70100309"
    assert upper["confidence"] == "HIGH"
    assert lower["entity_id"] == upper["entity_id"]
    assert lower["confidence"] == upper["confidence"]


def test_process_complaints_clustered_propagates_approved_mapping_through_subcluster(
    tied_no_name_lead_reference_df, tmp_path
):
    """process_complaints_clustered() must thread mapping_path into both its
    internal process_complaints() calls (representative resolution and
    spot-check), not just fall back to DEFAULT_MAPPING_PATH -- otherwise a
    caller that passes a non-default mapping_path (e.g. a build under test)
    would see representative rows resolve against the wrong mapping. Uses a
    temporary mapping CSV and the tiny synthetic tied_no_name_lead_reference_df
    fixture (two address-tied Busboys and Poets rows), not the live registry
    or live approved mapping file."""
    mapping_path = tmp_path / "approved_mapping.csv"
    _write_mapping_csv(mapping_path, group_id="GRP-CLUSTERED-TEST")

    # Both rows share the same entered_business_name/entered_address, so
    # clustering places them in one brand_cluster/sub_cluster together, with
    # the first row (X1) as that sub-cluster's representative and the second
    # (X2) resolved only via the spot check.
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "X1",
                "entered_business_name": "the busboys and poets on V street",
                "entered_address": "1390 V St NW",
            },
            {
                "complaint_id": "X2",
                "entered_business_name": "the busboys and poets on V street",
                "entered_address": "1390 V St NW",
            },
        ]
    )

    result = process_complaints_clustered(
        complaints, tied_no_name_lead_reference_df, mapping_path=str(mapping_path)
    )

    assert (result["sub_cluster"] == result["sub_cluster"].iloc[0]).all()

    rep_row = result[result["complaint_id"] == "X1"].iloc[0]
    member_row = result[result["complaint_id"] == "X2"].iloc[0]

    assert rep_row["entity_id"] == "B4bc33ba517ab"
    assert rep_row["confidence"] == "HIGH"
    assert rep_row["resolution_notes"] == "approved_entity_group_tie_break:GRP-CLUSTERED-TEST"

    # Fan-out: the non-representative member gets the same computed result.
    assert member_row["entity_id"] == rep_row["entity_id"]
    assert member_row["confidence"] == rep_row["confidence"]
    assert member_row["resolution_notes"] == rep_row["resolution_notes"]

    # The spot check agreed with the representative, so neither row was
    # downgraded to the disagreement path.
    assert rep_row["resolution_notes"] != "subcluster_disagreement"
    assert member_row["resolution_notes"] != "subcluster_disagreement"


# --- Tatte Vaker diagnostic: exact-overlap tie-break (Design A) --------------
#
# End-to-end sanity checks against the real tracked registry (read-only),
# mirroring test_process_complaints_default_mapping_path_resolves_real_cvs_case
# above. "Tatte Vaker" name-only matches three real Tatte Bakery & Cafe rows
# at an identical WRatio (85.5) and REVIEWs before ever reaching
# disambiguate_by_address; the entered address is what narrows it down.


def test_tatte_vaker_wisconsin_avenue_resolves_via_exact_overlap_tie_break(registry_indexes):
    """"Wisconsin Avenue" (no house number) ties on address between the real
    Tatte Bakery & Cafe location (exact TATTE token overlap) and an unrelated
    "Magic Maker Solutions, Inc" row admitted as a brand candidate only via
    the fuzzy-typo fallback (VAKER/MAKER). The new is_exact tie-break in
    disambiguate_by_address resolves it to the exact candidate at MEDIUM
    (no house number entered, so not fully confirmed), noted as
    no_house_number -- not the approved-mapping tie-break's marker."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "TATTE1",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "Wisconsin Avenue",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert result["entity_id"] == "BL931324000201"
    assert result["confidence"] == "MEDIUM"
    assert result["resolution_notes"] == "no_house_number"


def test_tatte_vaker_wisconsin_avenue_clustered_path_no_subcluster_disagreement():
    """Same case run through process_complaints_clustered with two identical
    rows (so the sub-cluster has a spot-check member, not just a
    representative) -- confirms the newly-resolved representative doesn't
    disagree with the member it's copied onto, which is the amplification
    risk the diagnostic flagged for the clustered path."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "TATTE1",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "Wisconsin Avenue",
            },
            {
                "complaint_id": "TATTE2",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "Wisconsin Avenue",
            },
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)
    assert (result["entity_id"] == "BL931324000201").all()
    assert (result["confidence"] == "MEDIUM").all()
    assert not (result["resolution_notes"] == "subcluster_disagreement").any()


def test_tatte_vaker_wrong_house_number_never_resolves_to_tatte(registry_indexes):
    """Inverse guard (unaccounted-known-distinctive-token, Design A): entering
    the fuzzy candidate's OWN house number (3601, Magic Maker Solutions' real
    address) must never resolve to Tatte, AND must not resolve to Magic Maker
    at HIGH either -- Magic Maker is admitted only via the VAKER~MAKER typo
    fallback and leaves TATTE (a real, registry-known brand word) completely
    unaccounted for. An exact house-number match can't rescue that; the row
    must stay REVIEW with no entity_id."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "TATTE3",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "3601 Wisconsin Ave NW",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert result["entity_id"] != "BL931324000201"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["confidence"] == "REVIEW"


def test_tatte_vaker_house_number_no_street_type_stays_review(registry_indexes):
    """Same false positive with a bare street number and no street-type
    suffix ("3601 Wisconsin", no "Ave NW") -- confirms the guard fires
    regardless of how fully the entered address is spelled out."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "TATTE5",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "3601 Wisconsin",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["confidence"] == "REVIEW"


def test_tatte_vaker_own_exact_house_number_still_resolves_high(registry_indexes):
    """Positive control: at Tatte's OWN address (1545 Wisconsin Ave NW), the
    exact TATTE token overlap makes top_is_exact True, so the new guard's
    precondition never applies and the match still resolves HIGH."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "TATTE6",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "1545 Wisconsin Ave NW",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert result["entity_id"] == "BL931324000201"
    assert result["confidence"] == "HIGH"


@pytest.mark.parametrize(
    "name,address,expected_entity_id,expected_confidence",
    [
        ("Wallgreens", "1325 14th St NW", "BL400325809893", "HIGH"),
        ("Targett", "3100 14th St NW", "BL400322000085", "HIGH"),
        ("Starbcuks", "1501 Connecticut Ave NW", "BL39304069", "HIGH"),
        ("Grubbs Pharmacy", "326 E Capitol St NE", "D81f452a5e366", "HIGH"),
    ],
)
def test_legitimate_fuzzy_matches_unaffected_by_unaccounted_token_guard(
    name, address, expected_entity_id, expected_confidence, registry_indexes
):
    """Legitimate fuzzy/typo-tolerant matches (single-typo brand names whose
    candidate fully accounts for every known entered token, per the guard's
    own helper) must resolve exactly as before the guard was added."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "GUARD_CTRL",
                "entered_business_name": name,
                "entered_address": address,
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert result["entity_id"] == expected_entity_id
    assert result["confidence"] == expected_confidence


def test_c122_demotes_wrong_cross_ordinal_assignment_for_exact_challenger(registry_indexes):
    """C122 is REVIEW because both sides of the safety test are present.

    The selected landlord has typo-only name support plus mismatching house
    number and base street. Trader Joe's has exact distinctive-name support and
    matching number/street, but its quadrant conflicts, so the result is
    demotion-only rather than automatic redirection.
    """
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "C122",
                "entered_business_name": "Trader Joe's 25th NE",
                "entered_address": "1101 25th St NE",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["confidence"] == "REVIEW"
    # Inverted: the typo fallback no longer admits the landlord, because the
    # entered token 25TH is already a registry word (25TH~5TH is a different
    # word, not a typo), so the stronger-challenger demotion has nothing to
    # demote. The row stays REVIEW and Trader Joe's stays the first suggestion.
    assert result["suggested_entity_id"] is None
    assert result["resolution_notes"] == ""
    assert result["sugg_1_entity_id"] == "BL930817000011"


def test_tatte_vaker_wrong_quadrant_stays_review(registry_indexes):
    """Quadrant guard: "Wisconsin Ave SE" conflicts with every real Tatte/
    Magic-Maker candidate (all filed NW), so both are dropped by the
    existing _directional_conflict filter before the tie branch is ever
    reached -- must stay REVIEW, not resolve to Tatte or anything else."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "complaint_id": "TATTE4",
                "entered_business_name": "Tatte Vaker",
                "entered_address": "Wisconsin Ave SE",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]
    assert result["confidence"] == "REVIEW"
    assert result["entity_id"] != "BL931324000201"


# --- Reviewer suggestions (src/suggestions.py wiring) -----------------------


def test_compass_coffee_review_row_gets_address_aware_branch_without_rebuilding_indexes(
    monkeypatch,
):
    """C308 reaches the serialized sugg_* columns through precomputed indexes.

    Making suggestions.token_name_index fail proves process_complaints passes
    its already-built name/phrase indexes instead of rescanning the registry in
    the reviewer-only fallback.
    """
    import src.suggestions as suggestions_module

    def fail_if_rebuilt(_reference_df):
        raise AssertionError("reviewer phrase rescue rebuilt the name index")

    monkeypatch.setattr(suggestions_module, "token_name_index", fail_if_rebuilt)
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [{
            "complaint_id": "C308",
            "entered_business_name": "Compass Coffee",
            "entered_address": "13th St NW",
        }]
    )
    result = process_complaints(complaints, reference_df).iloc[0]

    assert result["confidence"] == "REVIEW"
    assert result["sugg_1_entity_id"] == "BL931325000191"
    assert "555 13TH ST" in result["sugg_1_address"]


def test_trader_joes_disjunctive_review_row_gets_both_address_aware_branches(registry_indexes):
    """C317 remains REVIEW but serializes both locations it explicitly names."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [{
            "complaint_id": "C317",
            "entered_business_name": "Trader Joe's",
            "entered_address": "701 Monroe St or 1914 14th St NW",
        }]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert pd.isna(result["entity_id"]) or not result["entity_id"]
    assert result["confidence"] == "REVIEW"
    assert {result["sugg_1_entity_id"], result["sugg_2_entity_id"]} == {
        "BL930825000026",
        "BL930814000016",
    }


_SUGG_COLS = [f"sugg_{n}_{field}" for n in (1, 2, 3) for field in ("entity_id", "name", "address", "reason", "rank_evidence")]


def test_sugg_columns_populated_only_for_review(reference_df, subtenant_reference_df, registry_indexes):
    # HIGH: Starbucks Coffee @ its own address.
    high = process_complaints(
        pd.DataFrame([{"entered_business_name": "Starbucks Coffee", "entered_address": "1801 Connecticut Ave NW"}]),
        reference_df,
    ).iloc[0]
    assert high["confidence"] == "HIGH"
    for col in _SUGG_COLS:
        assert pd.isna(high[col]) or high[col] is None

    # MEDIUM: house-number transposition downgrade.
    medium_ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Pupatella Pizza",
             "address_line1": "301 MASSACHUSETTS AVE NE",
             "city": "Washington", "state": "DC", "zip": 20003},
        ]
    )
    medium = process_complaints(
        pd.DataFrame([{"entered_business_name": "Pupatella Pizza", "entered_address": "310 Massachusetts Ave NE"}]),
        medium_ref,
    ).iloc[0]
    assert medium["confidence"] == "MEDIUM"
    for col in _SUGG_COLS:
        assert pd.isna(medium[col]) or medium[col] is None

    # NO_MATCH: address-less garbage.
    no_match = process_complaints(
        pd.DataFrame([{"entered_business_name": "🍕🍕 the best 🍕🍕", "entered_address": ""}]),
        subtenant_reference_df,
    ).iloc[0]
    assert no_match["confidence"] == "NO_MATCH"
    for col in _SUGG_COLS:
        assert pd.isna(no_match[col]) or no_match[col] is None

    # REVIEW with a real street: sugg_1 must actually be populated.
    review_ref = pd.read_csv("data/reference/dc_businesses.csv")
    review = process_complaints(
        pd.DataFrame([{"entered_business_name": "Tatte Bakery", "entered_address": "Wisconsin Ave SE"}]),
        review_ref, **registry_indexes,
    ).iloc[0]
    assert review["confidence"] == "REVIEW"
    assert review["sugg_1_entity_id"] == "BL931324000201"


def test_suggestion_wiring_leaves_automatic_fields_and_legacy_alt_unchanged(reference_df):
    """Pinned against the same values test_output_includes_runner_up_alternates
    and test_alternate_columns_include_address already asserted before sugg_*
    existed -- if suggestion generation touched any of these, this fixture
    would catch it."""
    complaints = pd.DataFrame(
        [{"entered_business_name": "Starbucks Dupont", "entered_address": "1801 Connecticut Ave NW"}]
    )
    result = process_complaints(complaints, reference_df).iloc[0]

    assert result["entity_id"] == "E006"
    assert result["suggested_name"] == "Starbucks Coffee"
    assert result["confidence"] == "HIGH"
    assert result["resolution_notes"] == ""
    assert result["address_registered_businesses"] == ""
    alternates = {result["alt_name_2"], result["alt_name_3"]}
    assert "Dupont Circle Pharmacy" in alternates
    assert result["alt_address_2"] == "1506 21st St NW" or result["alt_address_3"] == "1506 21st St NW"

    # HIGH row: no suggestions, consistent with the REVIEW-only contract.
    for col in _SUGG_COLS:
        assert pd.isna(result[col]) or result[col] is None


def test_tatte_bakery_wisconsin_ave_se_top_suggestion_is_pinned(registry_indexes):
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [{"complaint_id": "SUGG1", "entered_business_name": "Tatte Bakery", "entered_address": "Wisconsin Ave SE"}]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    assert result["sugg_1_entity_id"] == "BL931324000201"
    assert result["sugg_1_name"] == "Tatte Bakery & Café"
    assert "1545 WISCONSIN AVE NW" in result["sugg_1_address"]
    assert "direction conflict" in result["sugg_1_reason"]
    assert "entered SE" in result["sugg_1_reason"]
    assert "registry NW" in result["sugg_1_reason"]


def test_tatte_vaker_3601_wisconsin_never_lists_magic_maker_in_any_slot(registry_indexes):
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [{"complaint_id": "SUGG3", "entered_business_name": "Tatte Vaker", "entered_address": "3601 Wisconsin"}]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    slot_ids = {result["sugg_1_entity_id"], result["sugg_2_entity_id"], result["sugg_3_entity_id"]}
    assert "Be9dcf4e1d10c" not in slot_ids


def test_tatte_vaker_georgetown_has_null_suggestions(registry_indexes):
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [{"complaint_id": "SUGG2", "entered_business_name": "Tatte Vaker", "entered_address": "Georgetown"}]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert result["confidence"] == "REVIEW"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
    for col in _SUGG_COLS:
        assert pd.isna(result[col]) or result[col] is None


def test_resolution_cols_excludes_suggestion_columns():
    """Mechanism-level test: sugg_* must never appear in the column list a
    sub-cluster representative's result hands down to its members, whether or
    not a later step happens to overwrite it -- see _resolution_cols."""
    rep_res_columns = [
        "entered_business_name", "entered_address", "entity_id", "suggested_entity_id",
        "suggested_name", "suggested_address", "confidence", "resolution_notes",
        "address_registered_businesses", "sugg_1_entity_id", "sugg_1_name", "sugg_1_address",
        "sugg_1_reason", "sugg_1_rank_evidence", "sugg_2_entity_id",
    ]
    complaints_columns = ["entered_business_name", "entered_address"]
    cols = _resolution_cols(rep_res_columns, complaints_columns)

    assert "entity_id" in cols
    assert "confidence" in cols
    assert "resolution_notes" in cols
    assert not any(c.startswith("sugg_") for c in cols)


def test_blank_address_member_isolated_in_unknown_gets_no_address_suggestions():
    """A blank-address row and an addressed row of the same brand no longer
    share a sub-cluster (TASK_CLUSTER-1: Stage 0b's `len(distinct_loc_keys) ==
    1` attachment was deleted -- an address-less row always pools into
    UNKNOWN, never into a sibling's location key). This test used to rely on
    that attachment to construct a shared sub-cluster as scaffolding for a
    different property (that a member computes its own sugg_* columns rather
    than inheriting the representative's -- the "Bug 1" clone-corruption
    guard). That property is unaffected by TASK_CLUSTER-1 and remains covered
    by test_member_review_via_subcluster_disagreement_gets_its_own_suggestions
    directly below, which builds its shared sub-cluster via a monkeypatched
    process_complaints and so does not depend on address-blanking at all.

    What this test asserts now is the new, correct partition: the blank row
    is isolated in its brand's UNKNOWN sub-cluster and gets no address-derived
    suggestions, while the addressed row keeps its own sub-cluster and its own
    real suggestions."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"complaint_id": "REP", "entered_business_name": "Tatte Vaker", "entered_address": ""},
            {"complaint_id": "MEMBER", "entered_business_name": "Tatte Vaker", "entered_address": "Wisconsin Ave SE"},
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)
    blank_row = result[result["complaint_id"] == "REP"].iloc[0]
    addressed_row = result[result["complaint_id"] == "MEMBER"].iloc[0]

    assert blank_row["sub_cluster"] == "UNKNOWN"
    assert addressed_row["sub_cluster"] != "UNKNOWN"
    assert blank_row["brand_cluster"] == addressed_row["brand_cluster"]

    assert addressed_row["sugg_1_entity_id"] == "BL931324000201"
    for col in _SUGG_COLS:
        assert pd.isna(blank_row[col]) or blank_row[col] is None


def test_addressed_row_resolution_survives_a_blank_sibling_appended_after_it():
    """TASK_CLUSTER-1 regression, sub-case 1 shape (C105/C133 in
    eval_dirty_cases_2): before the fix, an address-less row of a
    single-location brand attached to that brand's one located sub-cluster,
    resolved to None on its own, and tripped the spot-check disagreement
    guard -- which blanked entity_id for the WHOLE sub-cluster, including the
    addressed row that had resolved correctly. After the fix the blank row is
    isolated in UNKNOWN and can never veto its addressed sibling. The
    addressed row appears FIRST here (file order), so it is the sub-cluster's
    representative -- the more forgiving of the two orderings; see the next
    test for the one a naive fix misses."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"complaint_id": "TATTE_ADDR", "entered_business_name": "Tatte Vaker", "entered_address": "Wisconsin Avenue"},
            {"complaint_id": "TATTE_BLANK", "entered_business_name": "Tatte Vaker", "entered_address": ""},
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)
    addressed_row = result[result["complaint_id"] == "TATTE_ADDR"].iloc[0]

    assert addressed_row["entity_id"] == "BL931324000201"
    assert addressed_row["resolution_notes"] != "subcluster_disagreement"


def test_addressed_row_resolution_survives_a_blank_sibling_appended_before_it():
    """TASK_CLUSTER-1 regression, sub-case 2 shape (C317/C318/C319 in
    eval_dirty_cases_3): the address-less row appears FIRST in file order, so
    before the fix it would have been the sub-cluster's representative --
    itself resolving to None -- while the addressed row was sampled by the
    spot check and disagreed with it, blanking the whole sub-cluster
    including the addressed row. This is the ordering a fix that only
    excludes blank members from the spot check (see the "Rejected
    alternatives" section of the task brief) does NOT cover, because there
    the representative itself has nothing to say. After this fix the blank
    row never shares a sub-cluster with the addressed row at all, so
    representative order can't matter here anymore -- which is exactly what
    this test pins."""
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"complaint_id": "TATTE_BLANK", "entered_business_name": "Tatte Vaker", "entered_address": ""},
            {"complaint_id": "TATTE_ADDR", "entered_business_name": "Tatte Vaker", "entered_address": "Wisconsin Avenue"},
        ]
    )
    result = process_complaints_clustered(complaints, reference_df)
    addressed_row = result[result["complaint_id"] == "TATTE_ADDR"].iloc[0]

    assert addressed_row["entity_id"] == "BL931324000201"
    assert addressed_row["resolution_notes"] != "subcluster_disagreement"


def test_member_review_via_subcluster_disagreement_gets_its_own_suggestions(monkeypatch):
    """A row forced to REVIEW purely by subcluster_disagreement (a spot-check
    member disagreeing with the representative's own would-be-HIGH result,
    not by its own resolution) must still get suggestions computed from its
    own entered name/address."""
    import src.pipeline as pipeline_module

    def fake_process_complaints(df, reference_df, mapping_path=None, **_hoisted_indexes):
        cid = df["complaint_id"].iloc[0]
        entity_id = "FAKE_B1" if cid == "REP1" else "FAKE_B2"
        n = len(df)
        return pd.DataFrame(
            {
                "complaint_id": df["complaint_id"].values,
                "entered_business_name": df["entered_business_name"].values,
                "entered_address": df["entered_address"].values,
                "entity_id": [entity_id] * n,
                "suggested_entity_id": [None] * n,
                "suggested_name": ["Fake Name"] * n,
                "suggested_address": ["Fake Address"] * n,
                "confidence": ["HIGH"] * n,
                "resolution_notes": [""] * n,
                "address_registered_businesses": [""] * n,
            }
        )

    monkeypatch.setattr(pipeline_module, "process_complaints", fake_process_complaints)

    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"complaint_id": "REP1", "entered_business_name": "Tatte Vaker", "entered_address": "Wisconsin Ave SE"},
            {"complaint_id": "MEM1", "entered_business_name": "Tatte Vaker", "entered_address": "Wisconsin Ave SE"},
        ]
    )
    result = pipeline_module.process_complaints_clustered(complaints, reference_df)

    member_row = result[result["complaint_id"] == "MEM1"].iloc[0]

    # has_disagreement applies to the whole sub-cluster, including the
    # representative's own displayed row -- both flip to REVIEW/
    # subcluster_disagreement once the spot check disagrees with it.
    assert member_row["confidence"] == "REVIEW"
    assert member_row["resolution_notes"] == "subcluster_disagreement"
    assert pd.isna(member_row["entity_id"]) or member_row["entity_id"] is None
    assert member_row["suggested_entity_id"] == "FAKE_B1"

    # Computed fresh from the member's own name/address via the real (not
    # mocked) suggest_for_row -- not copied from the fake representative.
    assert member_row["sugg_1_entity_id"] == "BL931324000201"


def test_aliased_name_produces_identical_suggestions_through_both_paths():
    reference_df = pd.DataFrame(
        [
            {"entity_id": "BP1", "registered_name": "Busboys and Poets",
             "address_line1": "2021 14TH ST NW", "city": "Washington", "state": "DC", "zip": 20009},
            {"entity_id": "BP2", "registered_name": "Busboys and Poets",
             "address_line1": "5331 GEORGIA AVE NW", "city": "Washington", "state": "DC", "zip": 20011},
        ]
    )
    complaints = pd.DataFrame(
        [{"complaint_id": "AL1", "entered_business_name": "BP", "entered_address": "14th St SE"}]
    )

    row_level = process_complaints(complaints, reference_df).iloc[0]
    clustered = process_complaints_clustered(complaints, reference_df).iloc[0]

    assert row_level["confidence"] == "REVIEW"
    assert clustered["confidence"] == "REVIEW"
    # Sanity: the alias must actually have expanded to something with a real
    # suggestion family -- otherwise this test would pass vacuously on two
    # rows of nulls.
    assert row_level["sugg_1_entity_id"] == "BP1"

    for col in _SUGG_COLS:
        a, b = row_level[col], clustered[col]
        if pd.isna(a):
            assert pd.isna(b)
        else:
            assert a == b


def test_process_complaints_accepts_precomputed_indexes(reference_df):
    """process_complaints's once-per-run indexes are optional
    keyword-only params (build-if-None fallback), so process_complaints_
    clustered can build them once and hand them down instead of every one
    of its two internal process_complaints() calls rebuilding every index
    from scratch. A caller supplying its own precomputed copies must get
    output identical to the default build-it-yourself path."""
    from src.clean_names import build_name_choices, token_document_frequency, token_name_index
    from src.disambiguate import (
        build_address_index,
        build_exact_token_entity_index,
        build_overlap_index,
        build_phrase_index,
        build_registry_token_index,
        build_street_suffix_index,
    )
    from src.entity_group_mapping import DEFAULT_MAPPING_PATH, load_approved_mapping

    complaints = pd.DataFrame(
        [
            {"entered_business_name": "Starbucks Dupont", "entered_address": "1801 Connecticut Ave NW"},
            {"entered_business_name": "Whole Foods", "entered_address": "1440 P St NW"},
        ]
    )

    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)
    address_index = build_address_index(reference_df)
    suffix_index = build_street_suffix_index(reference_df)
    name_choices = build_name_choices(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    phrase_index = build_phrase_index(name_index)
    overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    exact_token_entity_index = build_exact_token_entity_index(registry_tokens)
    approved_mapping = load_approved_mapping(DEFAULT_MAPPING_PATH, reference_df)

    baseline = process_complaints(complaints, reference_df)
    precomputed = process_complaints(
        complaints,
        reference_df,
        reference_by_id=reference_by_id,
        doc_freq=doc_freq,
        name_index=name_index,
        address_index=address_index,
        suffix_index=suffix_index,
        name_choices=name_choices,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
        overlap_index=overlap_index,
        approved_mapping=approved_mapping,
        exact_token_entity_index=exact_token_entity_index,
    )
    # run_id is a fresh uuid4 per call by design (see tests/test_run_versioning.py)
    # so it is excluded here on purpose -- this test's job is proving the
    # precomputed-index path computes the same *resolution*, not the same run.
    pd.testing.assert_frame_equal(
        baseline.drop(columns=["run_id"]), precomputed.drop(columns=["run_id"])
    )


def test_process_complaints_clustered_builds_each_index_exactly_once(reference_df, monkeypatch):
    """Regression guard for the fix itself: process_complaints_clustered
    calls process_complaints twice internally (representatives pass, then
    the spot-check pass), so before this fix every one of the once-per-run
    indexes was built twice (three times for doc_freq/registry_tokens, which
    process_complaints_clustered's own member-suggestion loop also built
    separately). Each builder must now run exactly once per
    process_complaints_clustered call, regardless of whether the spot-check
    pass runs. The exact-token inversion added for challenger retrieval is the
    newest such builder and must follow the same contract."""
    import src.pipeline as pipeline_module

    counts = {}
    for fname in (
        "token_document_frequency",
        "token_name_index",
        "build_address_index",
        "build_street_suffix_index",
        "build_name_choices",
        "build_registry_token_index",
        "build_phrase_index",
        "build_overlap_index",
        "build_exact_token_entity_index",
        "load_approved_mapping",
    ):
        counts[fname] = 0
        real_fn = getattr(pipeline_module, fname)

        def make_wrapper(real_fn=real_fn, fname=fname):
            def wrapper(*args, **kwargs):
                counts[fname] += 1
                return real_fn(*args, **kwargs)
            return wrapper

        monkeypatch.setattr(pipeline_module, fname, make_wrapper())

    # Two identical complaints share a sub-cluster, so members > 1 and the
    # default spot_check_sample_size (3) triggers the spot-check pass --
    # both of process_complaints_clustered's internal process_complaints()
    # calls must run for this to exercise the double-build defect.
    complaints = pd.DataFrame(
        [
            {"complaint_id": "C1", "entered_business_name": "Whole Foods", "entered_address": "1440 P St NW"},
            {"complaint_id": "C2", "entered_business_name": "Whole Foods", "entered_address": "1440 P St NW"},
        ]
    )
    pipeline_module.process_complaints_clustered(complaints, reference_df)

    for fname, n in counts.items():
        assert n == 1, f"{fname} was called {n} times, expected exactly 1"


def test_suite_conflict_demotes_high_to_medium():
    """Stress set S1009. The row earns HIGH from the name band at top_score
    100.0; the entered Suite 400 contradicts the registry's STE 300 in the same
    tower. The building still corroborates the name, so the row stays resolved
    at MEDIUM rather than being discarded to REVIEW."""
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Velora Consulting Group",
             "address_line1": "1629 K ST NW STE 300",
             "city": "Washington", "state": "DC", "zip": 20006},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Velora Consulting Group",
          "entered_address": "1629 K Street Northwest Suite 400"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "MEDIUM"


def test_entered_suite_against_silent_registry_stays_high():
    """The sibling rows S1007/S1008/S1010/S1011/S1012 enter a suite against
    registry rows recording none. An absent registry suite is neutral, not a
    conflict — 15,000+ of the 18,048 registry rows carry no identifier at all,
    so the opposite reading would demote most of the corpus."""
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Velora Consulting Group",
             "address_line1": "1629 K ST NW",
             "city": "Washington", "state": "DC", "zip": 20006},
        ]
    )
    complaints = pd.DataFrame(
        [{"entered_business_name": "Velora Consulting Group",
          "entered_address": "1629 K Street Northwest Suite 400"}]
    )
    result = process_complaints(complaints, ref).iloc[0]
    assert result["entity_id"] == "B1"
    assert result["confidence"] == "HIGH"



def test_out_of_district_address_lands_no_match(reference_df):
    # A Virginia address cannot be any row in a DC registry, so the outcome is
    # NO_MATCH rather than REVIEW: REVIEW means a reviewer has something
    # concrete to weigh, and here the registry has nothing to offer.
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Fairfax Towing & Recovery Inc",
                "entered_address": "8400 Lee Hwy, Fairfax VA",
            }
        ]
    )
    result = process_complaints(complaints, reference_df).iloc[0]

    assert result["confidence"] == "NO_MATCH"
    assert result["resolution_notes"] == "out_of_district"
    # Both entity fields empty: a NO_MATCH row reaches no reviewer, so carrying
    # a vetoed DC candidate on it would assert the one thing this net denies.
    assert not result["entity_id"]
    assert not result["suggested_entity_id"]
    # The user-visible output of this net. It must echo the complaint's own
    # address with its real jurisdiction intact -- standardize_address fills a
    # missing city/state from DEFAULT_CITY/DEFAULT_STATE, and stamping
    # "WASHINGTON, DC" onto a Fairfax address would assert in the export the
    # exact registration these eight rows exist to deny.
    assert result["suggested_address"] == "8400 LEE HWY, FAIRFAX, VA"


def test_out_of_district_no_match_is_not_promoted_by_a_colocated_lead():
    # The hazard the out-of-district net creates for itself. The reverse-address
    # fallback promotes a NO_MATCH back to REVIEW whenever some registry row
    # shares the entered street address -- and two jurisdictions number their
    # streets independently, so a DC business really can sit at "8400 Lee Hwy".
    # That co-location is a coincidence, not a lead, so the fallback is skipped
    # entirely for these rows: no promotion, and no misleading lead either.
    reference_df = pd.DataFrame(
        [
            {
                "entity_id": "E200",
                "registered_name": "Potomac Print Shop",
                "address_line1": "8400 Lee Hwy",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            }
        ]
    )
    # Asserted, not assumed: without this the test would pass vacuously if the
    # reverse lookup simply failed to match the address for some other reason.
    assert find_colocated_businesses(
        "8400 Lee Hwy, Fairfax VA", build_address_index(reference_df)
    )

    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Fairfax Towing & Recovery Inc",
                "entered_address": "8400 Lee Hwy, Fairfax VA",
            }
        ]
    )
    result = process_complaints(complaints, reference_df).iloc[0]

    assert result["confidence"] == "NO_MATCH"
    assert not result["address_registered_businesses"]


def test_junk_floor_fires_on_a_complete_address_the_registry_has_nothing_at(registry_indexes):
    # The floor's gate used to be "no street at all", which let through every
    # row carrying a full address the registry simply has no row at. Those are
    # not ambiguous: the reverse-address lookup ran, found nothing, and the name
    # matched only on generic vocabulary. S135 and S147 of the stress set.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Capitol Hill Residential Flat 301",
                "entered_address": "300 Constitution Ave NE",
            },
            {
                "entered_business_name": "asdfkjh qwerty enterprise",
                "entered_address": "9999 Unknown Blvd NW",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert list(result["confidence"]) == ["NO_MATCH", "NO_MATCH"]
    # Both entity fields empty on both rows, and no lead: the floor's whole
    # claim is that there is nothing here for a human, so it must not leave a
    # named business behind for one to act on.
    assert not result["entity_id"].any()
    assert not result["suggested_entity_id"].any()
    assert not result["address_registered_businesses"].any()


def test_non_business_names_land_no_match_when_nothing_supports_them(registry_indexes):
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "202-555-0143", "entered_address": ""},
            {
                "entered_business_name": "complaints@starbucks.com",
                "entered_address": "",
            },
            {"entered_business_name": "www.starbucks.com", "entered_address": ""},
            {"entered_business_name": "asdkjhasd kjhasd", "entered_address": ""},
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert list(result["confidence"]) == ["NO_MATCH"] * 4
    assert not result["entity_id"].any()
    assert not result["suggested_entity_id"].any()
    assert not result["address_registered_businesses"].any()


def test_non_business_name_net_closes_stress_row_s149(registry_indexes):
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Random Internet Online Seller",
                "entered_address": "Online Purchase / No Physical Premise",
            }
        ]
    )
    result = process_complaints(
        complaints, reference_df, **registry_indexes
    ).iloc[0]

    assert result["confidence"] == "NO_MATCH"
    assert not result["entity_id"]
    assert not result["suggested_entity_id"]
    assert result["resolution_notes"] == "non_business_name"


def test_non_business_name_net_preserves_corroborating_address_evidence(registry_indexes):
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "www.starbucks.com",
                "entered_address": "901 Massachusetts Ave NW",
            },
            {
                "entered_business_name": "complaints@starbucks.com",
                "entered_address": "901 Massachusetts Ave NW",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert result.iloc[0]["confidence"] == "HIGH"
    assert result.iloc[0]["entity_id"] == "BL931314000150"
    assert result.iloc[1]["confidence"] == "REVIEW"
    assert result.iloc[1]["address_registered_businesses"]

    contradiction_reference = pd.DataFrame(
        [
            {
                "entity_id": "E1",
                "registered_name": "STARBUCKS",
                "address_line1": "901 MASSACHUSETTS AVE NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            }
        ]
    )
    contradicted = process_complaints(
        pd.DataFrame(
            [
                {
                    "entered_business_name": "www.starbucks.com",
                    "entered_address": "901 Massachusetts Ave SE",
                }
            ]
        ),
        contradiction_reference,
    ).iloc[0]
    assert contradicted["confidence"] == "REVIEW"
    assert contradicted["suggested_entity_id"] == "E1"
    assert contradicted["resolution_notes"] == "quadrant_conflict"


def test_junk_floor_clears_the_vetoed_candidate_and_its_note(registry_indexes):
    # S135 arrives at the floor already carrying a quadrant_conflict veto and
    # the entity it vetoed. Left attached, review.classify_row reads the named
    # entity and files the row under "confirm" -- the cheapest, most actionable
    # reviewer bucket -- on the strength of a match the floor just called junk,
    # and explain_row renders the note as "The name matches a registered
    # business", the exact claim being withdrawn. Both are dropped so the row
    # reads as what it is.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Capitol Hill Residential Flat 301",
                "entered_address": "300 Constitution Ave NE",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert result["confidence"] == "NO_MATCH"
    assert not result["suggested_entity_id"]
    assert not result["resolution_notes"]
    assert classify_row(result, ReviewContext.build(reference_df)) == BUCKET_DISCARD


def test_junk_floor_leaves_a_partial_address_at_review(registry_indexes):
    # The regression the widened gate would otherwise cause, and the reason the
    # gate is "partial address" rather than "any address". A street with no
    # house number was never checkable -- find_colocated_businesses refuses it
    # by design -- so its silence proves nothing and the row stays REVIEW.
    # C143 (dirty2) and C313 (dirty3), both labelled REVIEW in Tier A.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "EL Studio yelp fave", "entered_address": "Naylor Ct NW"},
            {"entered_business_name": "Cafe Riggs", "entered_address": "F St NW"},
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert list(result["confidence"]) == ["REVIEW", "REVIEW"]


def test_junk_floor_never_contradicts_an_exact_registry_name_identity(registry_indexes):
    # The other half of the regression guard. These two carry complete
    # addresses, so the widened gate admits them, and RIGGS/WASHINGTON/DC are
    # all generic tokens, so the brand gate does not save them either. What
    # keeps them at REVIEW is that the registry holds a row whose whole name IS
    # the entered name -- the strongest name evidence there is. They are at
    # REVIEW because an address veto put them there, not because the name was
    # weak. C668 and C670 (codex3), both labelled REVIEW in Tier A.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "Riggs Washington DC", "entered_address": "900 E St NW"},
            {
                "entered_business_name": "Riggs Washington DC",
                "entered_address": "900 F Street Northeast",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert list(result["confidence"]) == ["REVIEW", "REVIEW"]
    # Not a vacuous pass: the guard only means anything if the brand gate is
    # genuinely not the thing holding these rows, and if an identity really is
    # present among the candidates.
    assert not references_known_brand(
        "Riggs Washington DC",
        token_document_frequency(reference_df),
        token_name_index(reference_df),
    )
    assert _is_exact_name_identity("Riggs Washington DC", "RIGGS WASHINGTON DC")


def test_junk_floor_fires_on_a_residential_rental_complaint(registry_indexes):
    # Scoreboard row 27. These three carry a complete DC address the registry
    # has no row at, and reach the floor holding only "brand" evidence that is
    # category vocabulary -- APARTMENTS (8 registry names), LEASING (5),
    # RENTALS (6). Those words are rare in this registry because the registry
    # dropped the 36,999 Housing: Residential/Transient licences that use them,
    # so their rarity is the scope filter's shadow, not a brand.
    # S131, S133 and S137 of the stress set.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Park Crest Apartments LLC",
                "entered_address": "2075 Park Rd NW Apt 402",
            },
            {
                "entered_business_name": "Colchester Residential Leasing",
                "entered_address": "1435 N St NW Unit 12",
            },
            {
                "entered_business_name": "Dupont Circle Apartment Rentals",
                "entered_address": "1500 20th St NW Unit 4B",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert list(result["confidence"]) == ["NO_MATCH", "NO_MATCH", "NO_MATCH"]
    assert not result["entity_id"].any()
    assert not result["suggested_entity_id"].any()


def test_residential_rental_scope_does_not_reach_a_row_that_resolved(registry_indexes):
    # The guard that makes the vocabulary usable as a signal at all, and the
    # row that refuted it as route (e) in scoreboard row 26. "Woodner
    # Apartments Tenant Mgmt" carries two of the trigger words and is labelled
    # MEDIUM: it resolves to the real WOODNER APARTMENTS, so it never reaches
    # the floor. The scope exception lives inside a branch already conditioned
    # on entity_id being None; it can only ever speak about a row nothing
    # matched. S132 of the stress set.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Woodner Apartments Tenant Mgmt",
                "entered_address": "4801 16th St NW",
            }
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes).iloc[0]

    assert result["confidence"] == "MEDIUM"
    assert result["entity_id"] == "BL50004282"


def test_residential_rental_scope_does_not_override_an_exact_registry_identity(registry_indexes):
    # A registered business whose own name contains the vocabulary is still a
    # registered business. GWC DISTRICT RESIDENTIAL LLC is a real registry row
    # whose recorded address is the unusable string "0 NW", so it lands at
    # REVIEW with registry_address_unverifiable rather than resolving -- the
    # one shape in the whole registry that reaches this floor at all. Entered
    # verbatim, the identity guard above the scope exception holds it.
    #
    # Entered degraded, it is not held, and the second row below pins that as
    # the accepted cost rather than leaving it to be rediscovered: it is the
    # single false negative the 160-row degraded-name probe found, and the
    # registry cannot corroborate an address it records as "0 NW" for any
    # entered name at all. Nothing is lost that a reviewer could have used.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "GWC DISTRICT RESIDENTIAL LLC",
                "entered_address": "0 NW",
            },
            {
                "entered_business_name": "gwc district residential",
                "entered_address": "0 NW",
            },
        ]
    )
    results = process_complaints(complaints, reference_df, **registry_indexes)

    verbatim = results.iloc[0]
    assert verbatim["confidence"] == "REVIEW"
    assert verbatim["resolution_notes"] == "registry_address_unverifiable"
    assert verbatim["suggested_entity_id"] == "BL400326808693"

    degraded = results.iloc[1]
    assert degraded["confidence"] == "NO_MATCH"
    assert pd.isna(degraded["suggested_entity_id"])


def test_residential_rental_scope_reaches_a_row_with_a_colocated_lead(registry_indexes):
    # ASSERTION INVERTED at scoreboard row 28, deliberately. Until row 28 this
    # was test_residential_rental_scope_does_not_reach_a_row_with_a_colocated_lead
    # and asserted REVIEW on these rows, with its own comment saying why:
    # "withholding it is item 3's decision to make, not this one's." Row 27
    # deferred that decision; docket item 3/Q3 takes it, so the test that
    # recorded the deferral now records the ruling.
    #
    # The ruling, put to the owner on 2026-08-26 and adopted, is about
    # eligibility rather than evidence strength: a co-located business is a
    # legitimate lead in general, except where the complaint's subject belongs
    # to a category the registry deliberately excludes -- there it cannot
    # possibly be the subject. build_reference_from_bbl.py drops every
    # Housing: Residential/Transient licence, so a residential-rental complaint
    # has no correct registry answer and the co-located hit is guaranteed
    # wrong, not merely unproven.
    #
    # S134, S136 and S138 are the three stress rows in that shape. The lead
    # column survives on all three -- withhold the promotion, keep the fact.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Unlicensed Private Landlord Rental",
                "entered_address": "1200 Florida Ave NE Apt 3",
            },
            {
                "entered_business_name": "Columbia Heights Tenant Property",
                "entered_address": "1400 Irving St NW Apt 501",
            },
            {
                "entered_business_name": "Anacostia Residential Housing LLC",
                "entered_address": "2100 Martin Luther King Jr Ave SE",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert list(result["confidence"]) == ["NO_MATCH", "NO_MATCH", "NO_MATCH"]
    assert result["address_registered_businesses"].all()


def test_a_non_residential_colocated_lead_still_holds_the_junk_floor_off(registry_indexes):
    # The replacement for the ablation evidence the inversion above destroys.
    # Before row 28, the test above was row 27's third guard ablation: drop the
    # floor's `not address_lead` conjunct and it, and only it, failed. Row 28
    # widens that conjunct with an `or names_residential_rental(...)` arm, so
    # the residential rows no longer prove the conjunct is load-bearing -- they
    # now prove the *exception* is. Something still has to prove the conjunct.
    #
    # C311 does. Lincoln's Waffle Shop is Tier A (eval_dirty_cases_3, labelled
    # REVIEW, category subtenant_reverse_address) and is the canonical
    # co-located case: nothing resolves by name, and LINCOLN HOUSE RESTAURANT
    # is registered at 504 10th St NW -- plausibly the parent establishment the
    # shop is licensed under. Nothing residential about it, so the row-28 arm
    # does not fire and the bare conjunct is all that holds the junk floor off.
    # Delete the conjunct and this row goes NO_MATCH, taking ~13 Tier A rows
    # with it; that measurement is what closed the literal reading of the
    # ruling. See EVAL_ARCHIVE.md row 28.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {
                "entered_business_name": "Lincoln's Waffle Shop",
                "entered_address": "504 10th St NW",
            },
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert result.iloc[0]["confidence"] == "REVIEW"
    assert "LINCOLN HOUSE RESTAURANT" in result.iloc[0]["address_registered_businesses"]


def test_a_real_registered_apartment_building_still_resolves(registry_indexes):
    # The false-negative direction, pinned. The registry holds 80 rows carrying
    # this vocabulary; a complaint naming one of them must resolve rather than
    # be floored by the category it belongs to. Run verbatim and with the last
    # token dropped -- the degraded arm this repo has been bitten by before.
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    complaints = pd.DataFrame(
        [
            {"entered_business_name": "LYRIC APARTMENTS", "entered_address": "440 K ST NW"},
            {"entered_business_name": "park naylor", "entered_address": "2562 NAYLOR RD SE"},
            {"entered_business_name": "Casa Iris Apartments", "entered_address": "2201 12TH ST NW"},
        ]
    )
    result = process_complaints(complaints, reference_df, **registry_indexes)

    assert not (result["confidence"] == "NO_MATCH").any()
    assert result["entity_id"].all()


# A placeholder address means no address was given. Each entry below must
# resolve exactly as an empty address does (same confidence, entity and
# suggestion), not as a street that happens to be named "N/A".
PLACEHOLDER_ADDRESSES = [
    "N/A", "n/a", "NA", "N.A.", "None", "NULL", "unknown", "UNK", "TBD",
    "-", "--", "?", "NOT PROVIDED", "no address", "  N/A  ",
]

RESOLUTION_COLUMNS = ("confidence", "entity_id", "suggested_name", "suggested_address", "resolution_notes")


@pytest.fixture
def maketto_reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "BL930322000018",
                "registered_name": "Maketto",
                "address_line1": "1351 H ST NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20002,
                "business_type": "Caterers",
            }
        ]
    )


def _maketto_complaint(address):
    return pd.DataFrame([{"entered_business_name": "Maketto", "entered_address": address}])


@pytest.mark.parametrize("placeholder", PLACEHOLDER_ADDRESSES)
def test_placeholder_address_resolves_like_blank(maketto_reference_df, placeholder):
    blank = process_complaints(_maketto_complaint(""), maketto_reference_df).iloc[0]
    placed = process_complaints(_maketto_complaint(placeholder), maketto_reference_df).iloc[0]

    for col in RESOLUTION_COLUMNS:
        assert placed[col] == blank[col], col


def test_blank_maketto_stays_medium_and_placeholder_matches_it(maketto_reference_df):
    # The reported defect: the blank address gives MEDIUM, and so must every
    # placeholder. Pinning the blank value keeps the comparison above honest.
    blank = process_complaints(_maketto_complaint(""), maketto_reference_df).iloc[0]
    placed = process_complaints(_maketto_complaint("N/A"), maketto_reference_df).iloc[0]

    assert blank["confidence"] == "MEDIUM"
    assert placed["confidence"] == "MEDIUM"


def test_placeholder_leaves_input_frame_unchanged(maketto_reference_df):
    complaints = _maketto_complaint("N/A")
    process_complaints(complaints, maketto_reference_df)

    assert complaints.loc[0, "entered_address"] == "N/A"



@pytest.mark.parametrize("placeholder", ["N/A", "-", "unknown"])
def test_clustered_placeholder_shares_the_blank_address_sub_cluster(maketto_reference_df, placeholder):
    """Clustering keys location sub-clusters on the parsed address. A placeholder
    must key like a blank one, or "N/A" becomes its own location."""
    complaints = pd.DataFrame([
        {"complaint_id": "1", "entered_business_name": "Maketto", "entered_address": ""},
        {"complaint_id": "2", "entered_business_name": "Maketto", "entered_address": placeholder},
    ])
    result = process_complaints_clustered(complaints, maketto_reference_df)
    assert result.iloc[0]["sub_cluster"] == result.iloc[1]["sub_cluster"]
    assert result.iloc[0]["confidence"] == result.iloc[1]["confidence"]



def test_unresolved_duplicates_do_not_flag_subcluster_disagreement():
    """Two identical unresolved rows agree: both resolve to no entity.

    Unresolved rows hold NaN entity ids, and NaN != NaN is true, so a plain
    inequality flagged every such sub-cluster. Ablation: restore
    `s_row.get("entity_id") != rep_entity` in process_complaints_clustered and
    the notes read subcluster_disagreement.
    """
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    # The resolved Tatte pair makes the spot-check batch hold strings and
    # missing values together, which pandas 3 stores as str dtype with NaN;
    # a batch of only unresolved rows keeps None and never trips the bug.
    rows = [("TATTE1", "Tatte Vaker", "Wisconsin Avenue"),
            ("TATTE2", "Tatte Vaker", "Wisconsin Avenue")]
    rows += [(f"NOMATCH{i}", "Zzqx Nonexistent Holdings", "999 Nowhere Pkwy")
             for i in (1, 2, 3)]
    complaints = pd.DataFrame(
        [{"complaint_id": c, "entered_business_name": n, "entered_address": a}
         for c, n, a in rows]
    )
    result = process_complaints_clustered(complaints, reference_df)
    unresolved = result[result["complaint_id"].str.startswith("NOMATCH")]
    assert unresolved["entity_id"].isna().all()
    assert not (result["resolution_notes"] == "subcluster_disagreement").any()


@pytest.mark.parametrize("name", ["Midland Credit Management, Inc.", "Ocwen Mortgage Servicing"])
def test_financial_services_vocabulary_alone_is_not_brand_evidence(name):
    """CREDIT and MORTGAGE are rare in a storefront registry but name an
    industry. With a blank address and no other brand word, the row is
    NO_MATCH, not a REVIEW row with nothing to review.

    Ablation: empty FINANCIAL_SERVICES_WORDS and both rows return to REVIEW.
    """
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    frame = pd.DataFrame([{"complaint_id": "FIN1", "entered_business_name": name,
                           "entered_address": ""}])
    result = process_complaints(frame, reference_df).iloc[0]
    assert result["confidence"] == "NO_MATCH"
    assert pd.isna(result["entity_id"]) or result["entity_id"] is None
