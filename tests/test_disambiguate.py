import pandas as pd
import pytest
from rapidfuzz import fuzz

from src.clean_addresses import parse_address
from src.clean_names import token_document_frequency, token_name_index
from src.disambiguate import (
    OverlapTokens,
    _base_street_relation,
    _distinctive_overlap,
    _is_exact_name_identity,
    _has_unaccounted_known_distinctive_token,
    _name_leads_candidate,
    _possessive_canonical_index,
    _significant_tokens,
    _street_line,
    address_consistency_check,
    build_address_index,
    build_exact_token_entity_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    build_street_suffix_index,
    conflicts_with_entered_address,
    disambiguate_by_address,
    find_colocated_businesses,
    find_stronger_assignment_challenger,
    lacks_distinctive_name_evidence,
    precompute_overlap,
    suffix_conflict_shared_basename,
)
from src.entity_group_mapping import MappingEntry


def _challenger_probe(reference_df, entered_name, entered_address, selected_entity_id):
    doc_freq = token_document_frequency(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    reference_by_id = {
        row.entity_id: row for row in reference_df.itertuples(index=False)
    }
    return find_stronger_assignment_challenger(
        entered_name,
        entered_address,
        selected_entity_id,
        doc_freq=doc_freq,
        registry_tokens=registry_tokens,
        exact_token_entity_index=build_exact_token_entity_index(registry_tokens),
        reference_by_id=reference_by_id,
        overlap_index=build_overlap_index(reference_df, doc_freq, registry_tokens),
    )


@pytest.fixture
def challenger_reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "WRONG",
                "registered_name": "EAJ 1309 5TH STREET LLC",
                "address_line1": "1309 5TH ST NE",
                "city": "Washington", "state": "DC", "zip": 20002,
            },
            {
                "entity_id": "BETTER",
                "registered_name": "BRIGHTSTAR DENTAL EAST INC",
                "address_line1": "1101 25TH ST NW",
                "city": "Washington", "state": "DC", "zip": 20002,
            },
        ]
    )


def test_stronger_assignment_challenger_requires_paired_evidence(challenger_reference_df):
    """A fuzzy-only wrong building loses to exact brand + matching premises.

    The competitor's quadrant conflict deliberately remains: this proves the
    helper supplies grounds to demote WRONG, not grounds to assign BETTER.
    """
    assert _challenger_probe(
        challenger_reference_df,
        "Brightstar Dental 25th NE",
        "1101 25th St NE",
        "WRONG",
    ) == "BETTER"


def test_stronger_assignment_challenger_refuses_weak_competitor_address(
    challenger_reference_df,
):
    weak = challenger_reference_df.copy()
    weak.loc[weak["entity_id"] == "BETTER", "address_line1"] = "1200 25TH ST NW"
    assert _challenger_probe(
        weak, "Brightstar Dental 25th NE", "1101 25th St NE", "WRONG"
    ) is None


def test_stronger_assignment_challenger_refuses_exact_selected_name(
    challenger_reference_df,
):
    exact_selected = challenger_reference_df.copy()
    exact_selected.loc[
        exact_selected["entity_id"] == "WRONG", "registered_name"
    ] = "BRIGHTSTAR DENTAL WEST"
    assert _challenger_probe(
        exact_selected,
        "Brightstar Dental 25th NE",
        "1101 25th St NE",
        "WRONG",
    ) is None


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "E001",
                "registered_name": "CVS Pharmacy",
                "address_line1": "1403 14th St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20005,
            },
            {
                "entity_id": "E002",
                "registered_name": "CVS Pharmacy",
                "address_line1": "3401 Connecticut Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20008,
            },
            {
                "entity_id": "E006",
                "registered_name": "Starbucks Coffee",
                "address_line1": "1801 Connecticut Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
            {
                "entity_id": "E008",
                "registered_name": "Starbucks Coffee",
                "address_line1": "2221 I St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20037,
            },
        ]
    )


def test_colloquial_name_resolved_by_street_name(reference_df):
    # "the CVS on 14th" doesn't fuzzy-match "CVS Pharmacy" well as a whole
    # string, but the street name narrows it to the one CVS on 14th St.
    result = disambiguate_by_address("the CVS on 14th", "14th St NW", reference_df)
    assert result is not None
    assert result.entity_id == "E001"
    assert result.confidence == "MEDIUM"  # no street number entered, so not fully confirmed


def test_colloquial_name_resolved_with_street_number_is_high(reference_df):
    result = disambiguate_by_address("the CVS on 14th", "1403 14th St NW", reference_df)
    assert result is not None
    assert result.entity_id == "E001"
    assert result.confidence == "HIGH"


def test_landmark_reference_resolved_for_starbucks(reference_df):
    result = disambiguate_by_address("the Starbucks near GWU", "2221 I St NW", reference_df)
    assert result is not None
    assert result.entity_id == "E008"


def test_still_ambiguous_when_address_does_not_narrow_it_down(reference_df):
    # No address information that distinguishes between the two CVS locations.
    result = disambiguate_by_address("CVS", "", reference_df)
    assert result is None


def test_no_brand_match_returns_none(reference_df):
    result = disambiguate_by_address("Totally Unrelated Business", "1403 14th St NW", reference_df)
    assert result is None


def test_typo_in_brand_word_still_resolves(reference_df):
    # "Starbux" is a typo, not an extra word — exact token overlap alone
    # would miss it, so this needs the fuzzy per-token comparison.
    result = disambiguate_by_address("Starbux", "1801 Connecticut Ave NW", reference_df)
    assert result is not None
    assert result.entity_id == "E006"


def test_quadrant_conflict_blocks_resolution(reference_df):
    # There's only one CVS on Connecticut Ave, but it's NW; entering SE for
    # the same street/number should not be silently corrected to NW — DC
    # reuses street numbers across quadrants for unrelated addresses.
    result = disambiguate_by_address("CVS", "3401 Connecticut Ave SE", reference_df)
    assert result is None


def test_disjunctive_address_is_not_resolved(reference_df):
    # An explicit "or" in the address means the complainant named two
    # possible locations — refuse to silently pick one.
    result = disambiguate_by_address(
        "Starbucks", "1801 Connecticut Ave NW or 2221 I St NW", reference_df
    )
    assert result is None


def test_possessive_stripping_resolves_unambiguous_apostrophe_variant():
    # "Grubb Pharmacy" (entered) vs "Grubb's Care Pharmacy" (registry):
    # neither the literal apostrophe form nor the generic "PHARMACY" token
    # alone is enough evidence; possessive-stripped "GRUBB" is the real
    # distinctive overlap.
    ref = pd.DataFrame(
        [
            {
                "entity_id": "G001",
                "registered_name": "Grubb's Care Pharmacy",
                "address_line1": "326 East Capitol St NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20003,
            }
        ]
    )
    result = disambiguate_by_address("Grubb Pharmacy", "326 East Capitol St NE", ref)
    assert result is not None
    assert result.entity_id == "G001"


def test_possessive_phrase_resolves_when_both_words_generic():
    # "Shaw Tavern" vs registry "Shaw's Tavern": SHAW is a DC neighborhood word
    # and TAVERN clears the generic-token floor, so neither word alone is brand
    # evidence and possessive-stripping can't surface a non-generic token. But
    # {SHAW, TAVERN} co-occurs in only one registry name, so the possessive-
    # aware phrase rescue recognizes the combination as distinctive. The ranged
    # registry address ("512 520 ...") covers the entered 512 → HIGH.
    ref = pd.DataFrame(
        [
            {
                "entity_id": "B0c7569c3635f",
                "registered_name": "Shaw's Tavern",
                "address_line1": "512 520 Florida Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            }
        ]
    )
    result = disambiguate_by_address("Shaw Tavern", "512 Florida Ave NW", ref)
    assert result is not None
    assert result.entity_id == "B0c7569c3635f"
    assert result.confidence == "HIGH"


def test_possessive_phrase_does_not_collide_on_shared_neighborhood_word():
    # Guard: the possessive-aware phrase rescue must not treat two unrelated
    # businesses that share only the neighborhood word "Shaw" as the same brand.
    # "Shaw Tavern" vs "Shaw's Barbershop" share SHAW (generic) but the pair
    # {SHAW, TAVERN} never co-occurs with the barbershop, so no phrase credit.
    ref = pd.DataFrame(
        [
            {
                "entity_id": "Z001",
                "registered_name": "Shaw's Barbershop",
                "address_line1": "1900 7th St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            }
        ]
    )
    result = disambiguate_by_address("Shaw Tavern", "1900 7th St NW", ref)
    assert result is None


def test_possessive_stripping_does_not_enable_fuzzy_typo_collision():
    # Regression guard: stripping "JOE'S" -> "JOE" must not feed into the
    # fuzzy per-token typo check, where it would collide with "JOSE"
    # (fuzz.ratio("JOE", "JOSE") == 85.7, above the typo threshold). This is
    # the same failure mode as the reverted normalize_name-level attempt,
    # now guarded at the narrower _significant_tokens/_distinctive_overlap
    # scope.
    input_tokens = _significant_tokens("Trader Joe's")
    ref_tokens = _significant_tokens("San Jose Construction Group, Inc.")
    from src.clean_names import token_document_frequency

    doc_freq = token_document_frequency(
        pd.DataFrame([{"registered_name": "San Jose Construction Group, Inc."}])
    )
    has_distinctive, _ = _distinctive_overlap(input_tokens, ref_tokens, doc_freq)
    assert has_distinctive is False


def test_generic_word_only_overlap_is_not_resolved():
    # "Clyde's Georgetown" isn't in the registry at all; two unrelated real
    # businesses happen to share only the neighborhood name "Georgetown" —
    # that's not brand evidence, and shouldn't get resolved to either one,
    # even when one of them has a matching house number.
    georgetown_df = pd.DataFrame(
        [
            {
                "entity_id": "D001",
                "registered_name": "Georgetown Technologies LLC DBA The Georgetown Firm",
                "address_line1": "3006 P Street NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
            {
                "entity_id": "D002",
                "registered_name": "NPB Group LLC t/a Georgetown Piano Bar",
                "address_line1": "3287 M Street NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
        ]
    )
    result = disambiguate_by_address("Clyde's Georgetown", "3287 M St NW", georgetown_df)
    assert result is None


def test_multiword_brand_of_individually_common_words_resolves():
    # "Compass Coffee" is a real brand whose every word is individually
    # common: "COMPASS" and "COFFEE" each recur across many unrelated
    # businesses, so a per-token generic check blocks the match entirely.
    # But the two words *co-occur* in only a couple of distinct names, so the
    # combination is distinctive brand evidence and should still resolve.
    # Distinct filler words, so each name is a genuinely distinct
    # registered_name (numbered variants collapse under _strip_numeric_tokens).
    filler = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf",
              "Hotel", "India", "Juliet", "Kilo", "Lima", "Mike", "November", "Oscar"]
    unrelated = [f"Compass Group {w}" for w in filler] + [f"{w} Beans Coffee" for w in filler]
    compass_df = pd.DataFrame(
        [
            # The real brand, plus enough unrelated "COMPASS"/"COFFEE" users to
            # push each word individually over the generic-token floor.
            {"entity_id": "B001", "registered_name": "Compass Coffee",
             "address_line1": "1401 Okie St NE", "city": "Washington", "state": "DC", "zip": 20002},
            *[
                {"entity_id": f"X{i:03d}", "registered_name": name,
                 "address_line1": f"{100 + i} K St NW", "city": "Washington", "state": "DC", "zip": 20001}
                for i, name in enumerate(unrelated)
            ],
        ]
    )
    result = disambiguate_by_address("Compass Coffee", "1401 Okie St NE", compass_df)
    assert result is not None
    assert result.entity_id == "B001"


# --- All-generic name resolved by address uniqueness -------------------------


@pytest.fixture
def generic_name_df():
    return pd.DataFrame(
        [
            # An all-generic name (neighborhood word + neighborhood word +
            # category word) that can never clear the distinctive-token bar.
            {"entity_id": "G100", "registered_name": "Dupont Circle Pharmacy",
             "address_line1": "1506 21st St NW", "city": "Washington", "state": "DC", "zip": 20009},
            # Unrelated business elsewhere — the address is what disambiguates.
            {"entity_id": "G200", "registered_name": "Georgetown Auto Repair LLC",
             "address_line1": "3500 M St NW", "city": "Washington", "state": "DC", "zip": 20007},
        ]
    )


def test_all_generic_name_resolves_by_unique_colocation(generic_name_df):
    # "Dupont Circle" is entirely generic (two DC neighborhood words), so no
    # distinctive token and no phrase rescue (all-neighborhood phrases are
    # vetoed). But the entered address pins down exactly one registry business
    # whose name contains both entered tokens — the address does the
    # identifying work. Capped at MEDIUM: the name evidence is weak.
    result = disambiguate_by_address("Dupont Circle", "1506 21st St NW", generic_name_df)
    assert result is not None
    assert result.entity_id == "G100"
    assert result.confidence == "MEDIUM"


def test_all_generic_name_not_resolved_without_house_number(generic_name_df):
    # A bare street with no house number can't pin down a single co-located
    # business, so an all-generic name stays unresolved.
    result = disambiguate_by_address("Dupont Circle", "21st St NW", generic_name_df)
    assert result is None


def test_all_generic_name_not_resolved_when_tokens_not_subset(generic_name_df):
    # The single co-located business at the entered address is a different
    # business ("Georgetown Auto Repair") — the entered generic tokens are not
    # a subset of its name, so this is a neighbor/landlord, not a match.
    result = disambiguate_by_address("Dupont Circle Pharmacy", "3500 M St NW", generic_name_df)
    assert result is None


def test_single_generic_token_name_is_not_resolved_by_colocation():
    # A lone generic word ("Georgetown", a DC neighborhood) at an address is too
    # vague to auto-resolve even when one business whose name contains it is
    # registered there — it must stay REVIEW (returns None) for a human to
    # confirm. Enforces the two-token generic-phrase floor.
    ref = pd.DataFrame(
        [
            {"entity_id": "S001", "registered_name": "Georgetown Cafe LLC",
             "address_line1": "3500 O St NW", "city": "Washington", "state": "DC", "zip": 20007},
        ]
    )
    result = disambiguate_by_address("Georgetown", "3500 O St NW", ref)
    assert result is None


def test_all_generic_name_not_resolved_when_colocation_not_unique():
    # Two businesses share the entered address, so co-location proves nothing
    # (landlord, neighbor, prior tenant) — an all-generic name stays REVIEW.
    ref = pd.DataFrame(
        [
            {"entity_id": "M001", "registered_name": "Dupont Circle Pharmacy",
             "address_line1": "1500 21st St NW", "city": "Washington", "state": "DC", "zip": 20009},
            {"entity_id": "M002", "registered_name": "Dupont Circle Wellness Group",
             "address_line1": "1500 21st St NW", "city": "Washington", "state": "DC", "zip": 20009},
        ]
    )
    result = disambiguate_by_address("Dupont Circle", "1500 21st St NW", ref)
    assert result is None


# --- Reverse-address (sub-tenant) fallback ------------------------------------


@pytest.fixture
def colocation_df():
    return pd.DataFrame(
        [
            # A double-lot address, as the registry stores it — the sub-tenant's
            # parent (a waffle shop licensed under a restaurant's name).
            {
                "entity_id": "Bd39cb9667ce8",
                "registered_name": "Lincoln House Restaurant",
                "address_line1": "504 506 10TH ST NW",
                "city": "Washington", "state": "DC", "zip": 20004,
            },
            # Same street, different number — must NOT come back for 504.
            {
                "entity_id": "BL400215000371",
                "registered_name": "Ford's Theatre Society",
                "address_line1": "514 10TH ST NW",
                "city": "Washington", "state": "DC", "zip": 20004,
            },
            # Same number and street, opposite quadrant — a different place in DC.
            {
                "entity_id": "B99999",
                "registered_name": "Some SE Business",
                "address_line1": "504 10TH ST SE",
                "city": "Washington", "state": "DC", "zip": 20003,
            },
        ]
    )


def test_reverse_lookup_finds_parent_at_ranged_address(colocation_df):
    index = build_address_index(colocation_df)
    hits = find_colocated_businesses("504 10th st NW", index)
    assert [r.entity_id for r in hits] == ["Bd39cb9667ce8"]  # 504 falls inside 504-506


def test_reverse_lookup_requires_a_house_number(colocation_df):
    # A bare street spans too many unrelated businesses to be a usable lead.
    index = build_address_index(colocation_df)
    assert find_colocated_businesses("10th St NW", index) == []


def test_reverse_lookup_respects_quadrant(colocation_df):
    # 504 10th St NW must not pull in the SE registration at the same number.
    index = build_address_index(colocation_df)
    hits = find_colocated_businesses("504 10th St NW", index)
    assert "B99999" not in {r.entity_id for r in hits}


def test_reverse_lookup_returns_empty_when_street_absent(colocation_df):
    index = build_address_index(colocation_df)
    assert find_colocated_businesses("900 F St NW", index) == []


# --- Geographic-phrase guard -------------------------------------------------


def test_geographic_phrase_does_not_earn_brand_credit():
    # "Ivy City" is a DC neighborhood — two geographic words that co-occur
    # rarely in registry names. Without the guard, the phrase rescue treats
    # it as a distinctive brand (like "Compass Coffee"), creating spurious
    # brand candidates that tie against the real match.
    ivy_df = pd.DataFrame(
        [
            {"entity_id": "D001", "registered_name": "Americas Auto Parts inc",
             "address_line1": "1200 FLORIDA AVE NE", "city": "Washington", "state": "DC", "zip": 20002},
            {"entity_id": "B001", "registered_name": "Ivy City Valet",
             "address_line1": "418 FLORIDA AVE NE", "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )
    result = disambiguate_by_address(
        "auto parts place over in ivy city", "Florida Ave NE near 12th", ivy_df
    )
    assert result is not None
    assert result.entity_id == "D001"


# --- Competitor-aware quadrant-missing check ---------------------------------


def test_missing_quadrant_blocked_when_competitor_exists():
    # A franchise row with no quadrant on file should still be blocked
    # when a competing same-brand row exists in the entered quadrant.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Brand X #1",
             "address_line1": "100 MAIN ST", "city": "Washington", "state": "DC", "zip": 20001},
            {"entity_id": "B2", "registered_name": "Brand X #2",
             "address_line1": "200 OAK ST NW", "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    row = ref.iloc[0]
    assert conflicts_with_entered_address("100 Main St NW", row, ref) is True


def test_missing_quadrant_allowed_when_no_competitor():
    # A single-location business with no quadrant on file should not be
    # blocked when no same-brand competitor exists in the entered quadrant.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Unique Bistro",
             "address_line1": "100 MAIN ST", "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    row = ref.iloc[0]
    assert conflicts_with_entered_address("100 Main St NW", row, ref) is False


def test_missing_quadrant_conservative_without_reference_df():
    # Without reference_df to check, missing-quadrant defaults to conflict.
    ref = pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Unique Bistro",
             "address_line1": "100 MAIN ST", "city": "Washington", "state": "DC", "zip": 20001},
        ]
    )
    row = ref.iloc[0]
    assert conflicts_with_entered_address("100 Main St NW", row) is True


# --- Suffix-conflict shared-basename rule ------------------------------------


@pytest.fixture
def suffix_variant_df():
    return pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Adilas Tech",
             "address_line1": "916 PENNSYLVANIA AVE SE", "city": "Washington", "state": "DC", "zip": 20003},
            {"entity_id": "B2", "registered_name": "Some Repair Shop",
             "address_line1": "200 PENNSYLVANIA ST NW", "city": "Washington", "state": "DC", "zip": 20001},
            {"entity_id": "B3", "registered_name": "Wisconsin Bakery",
             "address_line1": "1545 WISCONSIN AVE NW", "city": "Washington", "state": "DC", "zip": 20007},
        ]
    )


def test_suffix_conflict_fires_when_both_variants_exist(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert suffix_conflict_shared_basename(
        "916 Pennsylvania St SE", "916 PENNSYLVANIA AVE SE", suffix_idx
    ) is True


def test_suffix_conflict_silent_when_only_one_variant_exists(suffix_variant_df):
    # suffix_conflict_shared_basename stays narrow: it only reports the
    # genuine both-variants-exist ambiguity, so a single-variant mismatch is
    # False here. The broader "any suffix mismatch is a discrepancy" rule lives
    # in address_consistency_check (see
    # test_address_consistency_flags_single_variant_suffix_mismatch).
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert suffix_conflict_shared_basename(
        "1545 Wisconsin St NW", "1545 WISCONSIN AVE NW", suffix_idx
    ) is False


def test_address_consistency_flags_single_variant_suffix_mismatch(suffix_variant_df):
    # Registry has only "Wisconsin Ave" on file; an entered "Wisconsin St" is a
    # wrong-suffix discrepancy that must force REVIEW rather than resolve HIGH
    # (adversarial wrong_street_suffix cases C703/C714/C722/C725).
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1545 Wisconsin St NW", "1545 WISCONSIN AVE NW", suffix_idx
    ) == "suffix_conflict"


def test_suffix_conflict_silent_when_suffixes_match(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert suffix_conflict_shared_basename(
        "916 Pennsylvania Ave SE", "916 PENNSYLVANIA AVE SE", suffix_idx
    ) is False


# --- Address-consistency check -----------------------------------------------


def test_address_consistency_catches_wrong_state_street(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "322 Maryland Ave NE", "322 MASSACHUSETTS AVE NE", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_catches_wrong_adjacent_letter(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1351 I St NE", "1351 H ST NE", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_catches_transposed_house_number(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "310 Massachusetts Ave NE", "301 MASSACHUSETTS AVE NE", suffix_idx
    ) == "house_number_mismatch"


def test_address_consistency_ok_on_street_name_typo(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "301 Massachusets Ave NE", "301 MASSACHUSETTS AVE NE", suffix_idx
    ) == "ok"


def test_address_consistency_ok_on_exact_match(suffix_variant_df):
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "916 Pennsylvania Ave SE", "916 PENNSYLVANIA AVE SE", suffix_idx
    ) == "ok"


# --- OCR repair of numbered streets, under its two guards --------------------


@pytest.fixture
def ordinal_street_df():
    # The vocabulary the guards check against is whatever this fixture puts on
    # file, which is what makes the BOOTH/800TH pair below testable: no real
    # registry street is rewritten by the repair (measured 0 of 785), so the
    # guard-1 case has to be constructed.
    return pd.DataFrame(
        [
            {"entity_id": "B1", "registered_name": "Cafe Twenty One",
             "address_line1": "1504 1506 21ST ST NW", "city": "Washington", "state": "DC", "zip": 20036},
            {"entity_id": "B2", "registered_name": "Fifth Street Deli",
             "address_line1": "1309 5TH ST NE", "city": "Washington", "state": "DC", "zip": 20002},
            {"entity_id": "B3", "registered_name": "Fourteenth Street Books",
             "address_line1": "1500 14TH ST NW", "city": "Washington", "state": "DC", "zip": 20005},
            {"entity_id": "B4", "registered_name": "Monroe Grocery",
             "address_line1": "701 MONROE ST NE", "city": "Washington", "state": "DC", "zip": 20017},
            {"entity_id": "B5", "registered_name": "Booth Street Hardware",
             "address_line1": "40 BOOTH ST NW", "city": "Washington", "state": "DC", "zip": 20011},
            {"entity_id": "B6", "registered_name": "Eight Hundredth Street Cleaners",
             "address_line1": "40 800TH ST NW", "city": "Washington", "state": "DC", "zip": 20011},
        ]
    )


def test_address_consistency_repairs_ocr_damage_in_a_numbered_street(ordinal_street_df):
    # "2lst" scores 75.0 against "21ST" and "Sth" scores 66.7 against "5TH",
    # both far under _STREET_NAME_MATCH_THRESHOLD, so the fuzzy path cannot
    # reach either. C682, C631 and C724.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "1506 2lst St NW", "1504 1506 21ST ST NW", suffix_idx
    ) == "ok"
    assert address_consistency_check(
        "1309 Sth St NE", "1309 5TH ST NE", suffix_idx
    ) == "ok"


def test_address_consistency_ocr_repair_cannot_redirect_a_match(ordinal_street_df):
    # Guard 2. "2lst" repairs to a street the registry knows — but not to this
    # candidate's street, so the candidate stays rejected. The repair may only
    # confirm the business the name path already chose.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "1506 2lst St NW", "1500 14TH ST NW", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_never_repairs_a_street_the_registry_knows(ordinal_street_df):
    # Guard 1, and the reason ocr_repair_ordinal_street is allowed to return
    # "800TH" for "BOOTH". Both streets are on file here, so the repair would
    # otherwise land: the entered street being a real street is what stops it.
    # A street the registry knows is never reinterpreted as a typo of another.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert "BOOTH" in suffix_idx and "800TH" in suffix_idx
    assert address_consistency_check(
        "40 Booth St NW", "40 800TH ST NW", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_repairs_a_transposed_street(ordinal_street_df):
    # Was RESOLVE-2's pin asserting "street_name_mismatch", inverted by
    # RESOLVE-3 — this is the behaviour change, stated in one place. "Monore"
    # scores 83.3 under fuzz.ratio against a threshold of 85, so the fuzzy path
    # below cannot reach it; the transposition rule can, and only because
    # "MONORE" is a street the registry has never heard of.
    #
    # Note added 2026-08-27: this assertion no longer isolates the transposition
    # rule. MONORE/MONROE is L=6 and distance 1, so the variant C arm now
    # reaches it first and this test stays green with is_single_transposition
    # deleted. It is still a correct statement of the repair site's contract,
    # which is why it stands — but do not read a green here as evidence that
    # the transposition rule fires.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "701 Monore St NE", "701 MONROE ST NE", suffix_idx
    ) == "ok"


def test_address_consistency_transposition_cannot_redirect_a_match(ordinal_street_df):
    # Guard 2, for the transposition repair as for the OCR one. "Monore"
    # transposes to a street the registry knows, but not to this candidate's,
    # so the candidate stays rejected.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "701 Monore St NE", "701 14TH ST NW", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_never_transposes_a_street_the_registry_knows():
    # Guard 1 for the transposition repair. No two real DC streets are one
    # transposition apart (measured: 0 collisions over all 198,135 pairs of the
    # 630 vocabulary entries >= 5 characters), so this case has to be built:
    # both "MONORE" and "MONROE" are put on file. The entered street being a
    # real street is what stops the repair, exactly as "BOOTH" stops the other.
    df = pd.DataFrame([
        {"entity_id": "B1", "business_name": "A", "address_line1": "701 MONROE ST NE",
         "city": "WASHINGTON", "state": "DC", "zip": "20017"},
        {"entity_id": "B2", "business_name": "B", "address_line1": "701 MONORE ST NE",
         "city": "WASHINGTON", "state": "DC", "zip": "20017"},
    ])
    suffix_idx = build_street_suffix_index(df)
    assert "MONORE" in suffix_idx and "MONROE" in suffix_idx
    assert address_consistency_check(
        "701 Monore St NE", "701 MONROE ST NE", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_still_rejects_a_short_street_transposition(ordinal_street_df):
    # The length floor, enforced through the pipeline rather than only in the
    # predicate: a four-character street is inside DC's dense short vocabulary
    # and is not repaired even though the swap is a genuine transposition.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "900 Tfat St NW", "900 TAFT ST NW", suffix_idx
    ) == "street_name_mismatch"


# --- Single-edit repair in a short street (RESOLVE-7 variant C) ---


def test_address_consistency_repairs_a_substituted_short_street(ordinal_street_df):
    # THE ablation pin for the variant C arm, at L=6. "ZONROE" is a plain
    # substitution: fuzz.ratio scores it 83.3 against a threshold of 85, and
    # neither existing repair reaches it — ocr_repair_ordinal_street returns
    # None (no ordinal grammar) and is_single_transposition is False (a
    # substitution is distance 1 under both its metrics, failing the == 2 leg).
    # Delete the arm and this returns "street_name_mismatch".
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "701 Zonroe St NE", "701 MONROE ST NE", suffix_idx
    ) == "ok"


def test_address_consistency_repairs_a_substituted_short_street_at_five(ordinal_street_df):
    # The same pin at the bottom of the band, where the ratio is furthest from
    # the threshold (80.0). Five and six are the only lengths with a live gain:
    # a substitution scores 85.7 at L=7 and already passes without this arm, so
    # a test written at L=7 would go green with the arm deleted and prove
    # nothing. The trailing-character typo also keeps ocr_repair_ordinal_street
    # out of it — "ZOOTH" would glyph-repair to "200TH", "BOOTZ" repairs to
    # nothing.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "40 Bootz St NW", "40 BOOTH ST NW", suffix_idx
    ) == "ok"


def test_address_consistency_never_single_edits_a_street_the_registry_knows():
    # Guard 1 for the variant C arm, and unlike the transposition case this one
    # did not have to be constructed: NAYLOR and TAYLOR are both real DC
    # streets, one substitution apart, scoring 83.3 — under the threshold and
    # inside the band. Without the suffix_index guard the arm would silently
    # relate them. This is the harm population the guard exists to exclude, and
    # it is why variant C was chosen over the ungated variant B'.
    df = pd.DataFrame([
        {"entity_id": "B1", "registered_name": "Taylor Street Cafe",
         "address_line1": "800 TAYLOR ST NE", "city": "Washington", "state": "DC", "zip": 20017},
        {"entity_id": "B2", "registered_name": "Naylor Road Market",
         "address_line1": "800 NAYLOR RD SE", "city": "Washington", "state": "DC", "zip": 20020},
    ])
    suffix_idx = build_street_suffix_index(df)
    assert "NAYLOR" in suffix_idx and "TAYLOR" in suffix_idx
    assert address_consistency_check(
        "800 Naylor St NE", "800 TAYLOR ST NE", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_single_edit_cannot_redirect_a_match(ordinal_street_df):
    # Guard 2, for this repair as for the other two. "ZONROE" is one edit from
    # MONROE, but this candidate is on 14th, so the repair has nothing to
    # confirm and the candidate stays rejected. The repair may only confirm the
    # candidate the name path already chose.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "701 Zonroe St NE", "701 14TH ST NW", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_rejects_two_edits_in_a_short_street(ordinal_street_df):
    # The band admits one edit, not "short and roughly similar". Two edits is a
    # different street (ratio 66.7), and no repair should reach it.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "701 Zqnroe St NE", "701 MONROE ST NE", suffix_idx
    ) == "street_name_mismatch"


def test_address_consistency_still_rejects_a_substitution_below_the_band(ordinal_street_df):
    # Below L=5 the arm declines, for the same reason is_single_transposition
    # does: DC's four-character street vocabulary is dense enough that a single
    # edit is as likely to name a different street as to be a typo.
    suffix_idx = build_street_suffix_index(ordinal_street_df)
    assert address_consistency_check(
        "900 Zaft St NW", "900 TAFT ST NW", suffix_idx
    ) == "street_name_mismatch"


# Group C: two same-brand candidates at one address, separated by name shape


@pytest.fixture
def colocated_same_brand_df():
    """Two pharmacies sharing a street address, as the real registry has them:
    "Grubb's Pharmacy of DC, Inc." and "GRUBB'S CARE PHARMACY" are both filed at
    326 East Capitol St NE, so address overlap cannot tell them apart."""
    return pd.DataFrame(
        [
            {
                "entity_id": "D81f452a5e366",
                "registered_name": "Grubb's Pharmacy of DC, Inc.",
                "address_line1": "326 EAST CAPITOL STREET NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20003,
            },
            {
                "entity_id": "BL400316000130",
                "registered_name": "GRUBB'S CARE PHARMACY",
                "address_line1": "326 EAST CAPITOL ST NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20003,
            },
        ]
    )


def test_name_leads_candidate_accepts_trailing_boilerplate():
    assert _name_leads_candidate("Grubb's Pharmacy", "Grubb's Pharmacy of DC, Inc.") is True
    # Apostrophe style must not matter: one word typed two ways.
    assert _name_leads_candidate("Grubbs Pharmacy", "Grubb's Pharmacy of DC, Inc.") is True


def test_name_leads_candidate_rejects_an_inserted_word():
    assert _name_leads_candidate("Grubb's Pharmacy", "GRUBB'S CARE PHARMACY") is False


def test_name_leads_candidate_rejects_another_organizations_prefix():
    # The regression that anchoring at the start exists to prevent: the entered
    # phrase runs uninterrupted through the *middle* of this name, but the
    # business is a different organization's bookstore inside the restaurant,
    # registered at the same address as the restaurant itself.
    assert (
        _name_leads_candidate(
            "Busboys and Poets", "TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE"
        )
        is False
    )


def test_colocated_same_brand_tie_resolves_to_the_leading_name(colocated_same_brand_df):
    result = disambiguate_by_address(
        "Grubb's Pharmacy", "326 East Capitol St NE", colocated_same_brand_df
    )
    assert result is not None
    assert result.entity_id == "D81f452a5e366"
    # The house number is confirmed, so the existing evidence check still decides
    # HIGH on its own terms — the tie-break only chose which candidate.
    assert result.confidence == "HIGH"


def test_colocated_same_brand_tie_without_a_house_number_stays_medium(colocated_same_brand_df):
    result = disambiguate_by_address(
        "Grubb's Pharmacy", "East Capitol St NE between 3rd and 4th", colocated_same_brand_df
    )
    assert result is not None
    assert result.entity_id == "D81f452a5e366"
    assert result.confidence == "MEDIUM"


@pytest.mark.parametrize(
    "entered_address,preferred_address,weaker_address",
    [
        (
            "4916 Central Ave NE",
            "4916 CENTRAL AVENUE NE",
            "4916 CENTRAL AVE",
        ),
        (
            "6323 Georgia Ave NW",
            "6323 GEORGIA AVENUE NW",
            "GEORGIA AVE NW",
        ),
    ],
)
def test_reviewer_address_dimensions_resolve_same_name_registry_duplicates(
    entered_address, preferred_address, weaker_address
):
    """Direction agreement and a real number match can separate duplicates.

    token_set_ratio scores both rows at 100 in each case, and both registered
    names lead the entered name, so deleting the reviewer-dimension tie-break
    makes this test return None. The two parameters pin the distinct measured
    dimensions from scoreboard row 37 rather than two copies of one branch.
    """
    df = pd.DataFrame(
        [
            {
                "entity_id": "PREFERRED",
                "registered_name": "Affinity Health Partners",
                "address_line1": preferred_address,
                "city": "Washington",
                "state": "DC",
                "zip": 20011,
            },
            {
                "entity_id": "WEAKER",
                "registered_name": "AFFINITY HEALTH PARTNERS",
                "address_line1": weaker_address,
                "city": "Washington",
                "state": "DC",
                "zip": 20011,
            },
        ]
    )
    for candidate_order in (df, df.iloc[::-1].reset_index(drop=True)):
        result = disambiguate_by_address(
            "Affinity Health Partners", entered_address, candidate_order
        )
        assert result is not None
        assert result.entity_id == "PREFERRED"
        assert result.confidence == "HIGH"


def test_reviewer_address_dimensions_do_not_resolve_a_true_evidence_tie():
    """Entity-id ordering is deterministic display order, never evidence."""
    df = pd.DataFrame(
        [
            {
                "entity_id": "A_FIRST",
                "registered_name": "Sherman Avenue Amoco",
                "address_line1": "2830 SHERMAN AVE",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            },
            {
                "entity_id": "Z_LAST",
                "registered_name": "SHERMAN AVENUE AMOCO",
                "address_line1": "2830 SHERMAN AVENUE",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            },
        ]
    )
    assert disambiguate_by_address(
        "Sherman Avenue Amoco", "2830 Sherman Ave", df
    ) is None


def test_reviewer_address_dimensions_do_not_choose_between_different_businesses():
    """A more complete filing cannot identify a tenant at shared premises."""
    df = pd.DataFrame(
        [
            {
                "entity_id": "ALPHA",
                "registered_name": "Alpha Services",
                "address_line1": "100 MAIN ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            },
            {
                "entity_id": "BETA",
                "registered_name": "Beta Services",
                "address_line1": "MAIN ST",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            },
        ]
    )
    assert disambiguate_by_address(
        "Alpha Beta", "100 Main St NW", df
    ) is None


def test_colocated_tie_stays_ambiguous_when_neither_name_leads():
    """Two businesses at one address, neither of which the entered name leads —
    the row is genuinely ambiguous and must stay that way."""
    df = pd.DataFrame(
        [
            {
                "entity_id": "BL65004728",
                "registered_name": "BUSBOYS AND POETS-14 & V",
                "address_line1": "1390 V ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
            {
                "entity_id": "B4bc33ba517ab",
                "registered_name": "TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE",
                "address_line1": "1390 V ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
        ]
    )
    assert disambiguate_by_address("Busboys and Poets", "1390 V St NW", df) is None


@pytest.fixture
def tied_no_name_lead_df():
    """Two same-brand rows at one address that _name_leads_candidate cannot
    separate (mirrors test_colocated_tie_stays_ambiguous_when_neither_name_leads,
    factored into a fixture so the approved-mapping tests below can reuse it)."""
    return pd.DataFrame(
        [
            {
                "entity_id": "BL65004728",
                "registered_name": "BUSBOYS AND POETS-14 & V",
                "address_line1": "1390 V ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
            {
                "entity_id": "B4bc33ba517ab",
                "registered_name": "TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE",
                "address_line1": "1390 V ST NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
        ]
    )


def test_approved_mapping_resolves_tie_when_no_name_lead(tied_no_name_lead_df):
    # Both tied candidates are reviewer-approved aliases of the same canonical
    # id -- the resolver may now pick the canonical entity even though neither
    # registered name led the entered phrase. No house number is entered here
    # (cross-street form), so confidence follows the existing matched_number
    # rule unchanged -- MEDIUM, not invented as HIGH (see the companion
    # HIGH-confidence test below for the exact-house-number case).
    mapping = {
        "BL65004728": MappingEntry(canonical_entity_id="B4bc33ba517ab", group_id="GRP-TEST"),
        "B4bc33ba517ab": MappingEntry(canonical_entity_id="B4bc33ba517ab", group_id="GRP-TEST"),
    }
    result = disambiguate_by_address(
        "Busboys and Poets", "V St NW between 13th and 14th", tied_no_name_lead_df, mapping=mapping
    )
    assert result is not None
    assert result.entity_id == "B4bc33ba517ab"
    assert result.suggested_name == "TEACHING FOR CHANGE'S BUSBOYS AND POETS BOOKSTORE"
    assert result.resolution_note == "approved_entity_group_tie_break:GRP-TEST"
    assert result.confidence == "MEDIUM"


def test_approved_mapping_resolves_tie_with_house_number_is_high(tied_no_name_lead_df):
    mapping = {
        "BL65004728": MappingEntry(canonical_entity_id="B4bc33ba517ab", group_id="GRP-TEST"),
        "B4bc33ba517ab": MappingEntry(canonical_entity_id="B4bc33ba517ab", group_id="GRP-TEST"),
    }
    result = disambiguate_by_address(
        "Busboys and Poets", "1390 V St NW", tied_no_name_lead_df, mapping=mapping
    )
    assert result is not None
    assert result.confidence == "HIGH"


def test_approved_mapping_does_not_fire_when_one_tied_candidate_is_unmapped(tied_no_name_lead_df):
    # Only one of the two tied candidates is in the mapping -- the other is an
    # unreviewed entity that could be the complainant's actual business, so
    # this must stay exactly as ambiguous as it was before the mapping existed.
    mapping = {
        "B4bc33ba517ab": MappingEntry(canonical_entity_id="B4bc33ba517ab", group_id="GRP-TEST"),
    }
    result = disambiguate_by_address(
        "Busboys and Poets", "1390 V St NW", tied_no_name_lead_df, mapping=mapping
    )
    assert result is None


def test_approved_mapping_does_not_fire_when_tied_candidates_split_canonical_ids(tied_no_name_lead_df):
    # The two tied candidates map to two DIFFERENT canonical ids -- coincidentally
    # tied unrelated approved groups. Not the single-group case this exists for.
    mapping = {
        "BL65004728": MappingEntry(canonical_entity_id="BL65004728", group_id="GRP-A"),
        "B4bc33ba517ab": MappingEntry(canonical_entity_id="B4bc33ba517ab", group_id="GRP-B"),
    }
    result = disambiguate_by_address(
        "Busboys and Poets", "1390 V St NW", tied_no_name_lead_df, mapping=mapping
    )
    assert result is None


def test_approved_mapping_none_preserves_current_behavior(tied_no_name_lead_df):
    # No mapping passed at all (the default) -- byte-identical to the
    # zero-mapping baseline this function had before the tie-break existed.
    assert disambiguate_by_address("Busboys and Poets", "1390 V St NW", tied_no_name_lead_df) is None


def test_approved_mapping_empty_dict_preserves_current_behavior(tied_no_name_lead_df):
    # An empty mapping (e.g. src/entity_group_mapping.py failed closed) must
    # behave identically to no mapping at all.
    result = disambiguate_by_address(
        "Busboys and Poets", "1390 V St NW", tied_no_name_lead_df, mapping={}
    )
    assert result is None


def test_name_lead_tie_break_takes_precedence_over_approved_mapping(colocated_same_brand_df):
    # _name_leads_candidate already picks a unique winner here (see
    # test_colocated_same_brand_tie_resolves_to_the_leading_name). Even when a
    # mapping is *also* supplied and would resolve the tie to the OTHER
    # candidate, the existing name-lead tie-break must still win -- the
    # approved-mapping check is a last resort, tried only when name-lead
    # already failed to pick exactly one candidate.
    mapping = {
        "D81f452a5e366": MappingEntry(canonical_entity_id="BL400316000130", group_id="GRP-TEST"),
        "BL400316000130": MappingEntry(canonical_entity_id="BL400316000130", group_id="GRP-TEST"),
    }
    result = disambiguate_by_address(
        "Grubb's Pharmacy", "326 East Capitol St NE", colocated_same_brand_df, mapping=mapping
    )
    assert result is not None
    assert result.entity_id == "D81f452a5e366"  # the name-lead answer, not the mapping's
    assert result.resolution_note == ""  # not the approved-mapping provenance marker


# --- Exact-overlap vs. fuzzy-overlap tie-break (Design A) --------------------
#
# Mirrors the real "Tatte Vaker" diagnostic: "1545 Wisconsin Ave NW" (Tatte
# Bakery & Cafe, exact TATTE token overlap) and "3601 Wisconsin Ave NW"
# (Magic Maker Solutions, Inc, admitted only via the fuzzy-typo fallback:
# fuzz.ratio("VAKER", "MAKER") == 80.0 >= _TOKEN_TYPO_THRESHOLD). Entered
# without a house number, both score 100 on address overlap and neither name
# leads the entered phrase, so this used to be an unresolved tie.


@pytest.fixture
def tatte_wisconsin_style_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "T_EXACT",
                "registered_name": "Tatte Bakery & Cafe",
                "address_line1": "1545 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
            {
                "entity_id": "T_FUZZY",
                "registered_name": "Magic Maker Solutions, Inc",
                "address_line1": "3601 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20016,
            },
        ]
    )


def test_exact_overlap_resolves_mixed_tie_over_fuzzy_overlap(tatte_wisconsin_style_df):
    result = disambiguate_by_address("Tatte Vaker", "Wisconsin Avenue", tatte_wisconsin_style_df)
    assert result is not None
    assert result.entity_id == "T_EXACT"
    assert result.confidence == "MEDIUM"  # no house number entered
    assert result.resolution_note == ""  # ordinary disambiguation, not the mapping tie-break


@pytest.fixture
def two_exact_tied_df():
    """Two candidates both admitted via EXACT distinctive-token overlap
    (both literally contain TATTE), tied on address, neither name-leading the
    entered phrase. More than one exact candidate is exactly as ambiguous as
    before -- this must not resolve."""
    return pd.DataFrame(
        [
            {
                "entity_id": "E1",
                "registered_name": "Tatte Bakery Cafe",
                "address_line1": "1545 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
            {
                "entity_id": "E2",
                "registered_name": "Tatte Express Kitchen",
                "address_line1": "1600 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
        ]
    )


def test_two_exact_candidates_stay_unresolved_without_approved_mapping(two_exact_tied_df):
    result = disambiguate_by_address("Tatte Vaker", "Wisconsin Avenue", two_exact_tied_df)
    assert result is None


@pytest.fixture
def all_fuzzy_tied_df():
    """Two candidates both admitted only via the fuzzy-typo fallback (neither
    shares an exact distinctive token with the entered name), tied on
    address. Zero exact candidates is exactly as ambiguous as before."""
    return pd.DataFrame(
        [
            {
                "entity_id": "F1",
                "registered_name": "Magic Maker Solutions",
                "address_line1": "1600 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
            {
                "entity_id": "F2",
                "registered_name": "Faker Bakery Company",
                "address_line1": "1700 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
        ]
    )


def test_all_fuzzy_candidates_stay_unresolved_without_approved_mapping(all_fuzzy_tied_df):
    result = disambiguate_by_address("Tatte Vaker", "Wisconsin Avenue", all_fuzzy_tied_df)
    assert result is None


def test_approved_mapping_still_resolves_all_fuzzy_tie_when_exact_rule_declines(all_fuzzy_tied_df):
    # The new exact-overlap rule sees zero exact candidates here and declines
    # (see test_all_fuzzy_candidates_stay_unresolved_without_approved_mapping) --
    # confirm the approved-mapping tie-break, tried after it, still fires on
    # this all-fuzzy shape exactly as it did before the new rule existed.
    mapping = {
        "F1": MappingEntry(canonical_entity_id="F1", group_id="GRP-FUZZY-TEST"),
        "F2": MappingEntry(canonical_entity_id="F1", group_id="GRP-FUZZY-TEST"),
    }
    result = disambiguate_by_address(
        "Tatte Vaker", "Wisconsin Avenue", all_fuzzy_tied_df, mapping=mapping
    )
    assert result is not None
    assert result.entity_id == "F1"
    assert result.resolution_note == "approved_entity_group_tie_break:GRP-FUZZY-TEST"
    assert result.confidence == "MEDIUM"


def test_unique_name_lead_still_wins_over_exact_overlap_rule():
    # A three-way address tie: one candidate uniquely leads the entered name
    # (existing behavior), a second shares the exact TATTE token but doesn't
    # lead, and a third is admitted only via the fuzzy-typo fallback. The
    # existing name-lead branch must still pick the leader outright -- the new
    # exact-overlap code is gated inside "no unique name-lead" and must never
    # run at all here.
    df = pd.DataFrame(
        [
            {
                "entity_id": "L_LEADS",
                "registered_name": "Tatte Vaker Bakery LLC",
                "address_line1": "1545 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
            {
                "entity_id": "E_EXACT_NO_LEAD",
                "registered_name": "Tatte Express Kitchen",
                "address_line1": "1600 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
            {
                "entity_id": "F_FUZZY_NO_LEAD",
                "registered_name": "Magic Maker Solutions",
                "address_line1": "1700 Wisconsin Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20007,
            },
        ]
    )
    result = disambiguate_by_address("Tatte Vaker", "Wisconsin Avenue", df)
    assert result is not None
    assert result.entity_id == "L_LEADS"
    assert result.resolution_note == ""


# --- unaccounted-known-distinctive-token guard (Design A) --------------------
#
# Prevents a fuzzy-only winner from earning HIGH purely off an exact house-
# number match when it leaves some OTHER known, non-generic entered token
# completely unexplained -- the real "Tatte Vaker" @ "3601 Wisconsin Ave NW"
# false positive (Magic Maker Solutions admitted only via VAKER~MAKER, with
# TATTE, a real registry-known brand word, accounted for by nothing).


def test_tatte_wisconsin_style_exact_house_number_stays_high(tatte_wisconsin_style_df):
    # Same fixture, same name, at Tatte's OWN address: top_is_exact is True
    # here (exact TATTE overlap, no tie to break), so the guard's precondition
    # never applies and HIGH stands.
    result = disambiguate_by_address(
        "Tatte Vaker", "1545 Wisconsin Ave NW", tatte_wisconsin_style_df
    )
    assert result is not None
    assert result.entity_id == "T_EXACT"
    assert result.confidence == "HIGH"


def test_tatte_wisconsin_style_wrong_exact_house_number_declines(tatte_wisconsin_style_df):
    # Same fixture, same name, at the fuzzy-only candidate's address instead:
    # matched_number picks Magic Maker outright (no tie), top_is_exact is
    # False, and TATTE is left unaccounted -- the guard must decline rather
    # than hand back Magic Maker at HIGH.
    result = disambiguate_by_address(
        "Tatte Vaker", "3601 Wisconsin Ave NW", tatte_wisconsin_style_df
    )
    assert result is None


def test_has_unaccounted_known_distinctive_token_true_for_tatte_vaker_vs_magic_maker():
    doc_freq = {"TATTE": 3, "MAGIC": 3, "MAKER": 3, "SOLUTIONS": 20, "INC": 20}
    assert (
        _has_unaccounted_known_distinctive_token(
            "Tatte Vaker", "Magic Maker Solutions, Inc", doc_freq
        )
        is True
    )


def test_has_unaccounted_known_distinctive_token_false_for_wallgreens_typo():
    doc_freq = {"WALLGREENS": 5}
    assert (
        _has_unaccounted_known_distinctive_token(
            "Wallgreens", "Walgreens Specialty Pharmacy #15298", doc_freq
        )
        is False
    )


def test_has_unaccounted_known_distinctive_token_false_for_starbcuks_typo():
    doc_freq = {"STARBCUKS": 3, "COFFEE": 20}
    assert (
        _has_unaccounted_known_distinctive_token(
            "Starbcuks Coffee", "STARBUCKS COFFEE COMPANY", doc_freq
        )
        is False
    )


def test_has_unaccounted_known_distinctive_token_false_when_every_token_fuzzy_accounted():
    # Mirrors the real "Grubbs Pharmacy" vs "Grubb's Pharmacy ..." shape: the
    # candidate fuzzily accounts for every meaningful (non-generic) entered
    # token, so nothing is left unaccounted for.
    doc_freq = {"GRUBBS": 3, "PHARMACY": 20}
    assert (
        _has_unaccounted_known_distinctive_token(
            "Grubbs Pharmacy", "Grubb's Pharmacy of DC Inc", doc_freq
        )
        is False
    )


def test_has_unaccounted_known_distinctive_token_ignores_unknown_typo_tokens():
    # VAKER has doc_freq == 0 (unknown to the registry -- the misspelling
    # itself) and is left unmatched by "Tatte Express Kitchen", but that must
    # NOT trigger the guard: only doc_freq >= 1 entered tokens count. TATTE
    # (doc_freq 3) is exactly matched, so the whole call returns False.
    doc_freq = {"TATTE": 3}
    assert (
        _has_unaccounted_known_distinctive_token(
            "Tatte Vaker", "Tatte Express Kitchen", doc_freq
        )
        is False
    )


def test_build_registry_token_index_maps_ids_to_significant_tokens(reference_df):
    idx = build_registry_token_index(reference_df)
    assert idx["E001"] == _significant_tokens("CVS Pharmacy")
    assert idx["E006"] == _significant_tokens("Starbucks Coffee")
    assert set(idx) == set(reference_df["entity_id"])


def test_build_phrase_index_matches_possessive_canonical_index():
    name_index = token_name_index(pd.DataFrame([{"registered_name": "Shaw's Tavern"}]))
    assert build_phrase_index(name_index) == _possessive_canonical_index(name_index)


@pytest.mark.parametrize(
    "query_name,query_address",
    [
        ("the CVS on 14th", "14th St NW"),
        ("CVS Pharmacy", "3401 Connecticut Ave NW"),
        ("Starbucks Coffee", "1801 Connecticut Ave NW"),
        ("Starbucks", "I St NW"),
        ("Clyde's Georgetown", "14th St NW"),
        ("", "14th St NW"),
        ("CVS", ""),
        ("CVS Pharmacy", "9999 Nowhere Ave XX"),
    ],
)
def test_precomputed_indexes_match_the_built_in_path(reference_df, query_name, query_address):
    """The hoist must be invisible: same resolution, same confidence, same entity_id.

    This is the drift guard between disambiguate_by_address's two code
    paths -- the precomputed one production uses, and the build-it-yourself
    one every other caller and existing test uses.
    """
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    phrase_index = build_phrase_index(name_index)
    baseline = disambiguate_by_address(query_name, query_address, reference_df)
    hoisted = disambiguate_by_address(
        query_name,
        query_address,
        reference_df,
        doc_freq=doc_freq,
        name_index=name_index,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
    )
    assert baseline == hoisted


def test_precomputed_indexes_match_on_the_phrase_rescue_path():
    """Same equivalence check, but on a query that only resolves through the
    possessive-aware phrase rescue (registry_tokens AND phrase_index both
    engaged) -- the CVS/Starbucks fixture above never reaches that branch."""
    ref = pd.DataFrame(
        [
            {
                "entity_id": "B0c7569c3635f",
                "registered_name": "Shaw's Tavern",
                "address_line1": "512 520 Florida Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            }
        ]
    )
    doc_freq = token_document_frequency(ref)
    name_index = token_name_index(ref)
    registry_tokens = build_registry_token_index(ref)
    phrase_index = build_phrase_index(name_index)
    baseline = disambiguate_by_address("Shaw Tavern", "512 Florida Ave NW", ref)
    hoisted = disambiguate_by_address(
        "Shaw Tavern",
        "512 Florida Ave NW",
        ref,
        doc_freq=doc_freq,
        name_index=name_index,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
    )
    assert baseline == hoisted
    assert baseline.confidence == "HIGH"


def test_precomputed_indexes_match_on_a_same_address_tie(colocated_same_brand_df):
    """Same equivalence check, on the tie-break path (two same-brand rows at
    one address, resolved by which name _name_leads_candidate)."""
    doc_freq = token_document_frequency(colocated_same_brand_df)
    name_index = token_name_index(colocated_same_brand_df)
    registry_tokens = build_registry_token_index(colocated_same_brand_df)
    phrase_index = build_phrase_index(name_index)
    baseline = disambiguate_by_address(
        "Grubb's Pharmacy", "326 East Capitol St NE", colocated_same_brand_df
    )
    hoisted = disambiguate_by_address(
        "Grubb's Pharmacy",
        "326 East Capitol St NE",
        colocated_same_brand_df,
        doc_freq=doc_freq,
        name_index=name_index,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
    )
    assert baseline == hoisted
    assert baseline.entity_id == "D81f452a5e366"


def test_registry_tokens_and_phrase_index_not_mutated_by_repeated_use(reference_df):
    """Both indexes are shared across ~701 calls per run, so nothing in
    disambiguate_by_address may write to them."""
    name_index = token_name_index(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    phrase_index = build_phrase_index(name_index)
    tokens_before = dict(registry_tokens)
    phrase_before = dict(phrase_index)
    for _ in range(20):
        disambiguate_by_address(
            "CVS Pharmacy",
            "1403 14th St NW",
            reference_df,
            registry_tokens=registry_tokens,
            phrase_index=phrase_index,
        )
    assert registry_tokens == tokens_before
    assert phrase_index == phrase_before


def test_blank_name_returns_none_without_touching_registry_tokens():
    """The early return must precede the index-build fallback. Passing None
    as reference_df makes an ordering regression raise AttributeError rather
    than fail vaguely."""
    assert disambiguate_by_address("", "14th St NW", None) is None
    assert disambiguate_by_address("CVS", "", None) is None


# --- PERF-5: build_overlap_index / precompute_overlap -----------------------


def test_precompute_overlap_derives_stripped_and_distinctive():
    tokens = _significant_tokens("SHAW'S TAVERN")
    # TAVERN made generic by construction, independent of any real registry --
    # SHAW'S stays distinctive.
    doc_freq = {"TAVERN": 20}
    overlap = precompute_overlap(tokens, doc_freq)
    assert overlap.tokens == tokens
    assert "SHAW" in overlap.stripped
    assert "SHAW'S" in overlap.distinctive
    assert "TAVERN" not in overlap.distinctive


def test_build_overlap_index_preserves_registry_token_order(reference_df):
    """The key invariant build_overlap_index's docstring promises: iteration
    order is inherited from registry_tokens, not rebuilt or resorted."""
    doc_freq = token_document_frequency(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    assert list(overlap_index) == list(registry_tokens)


def test_build_overlap_index_matches_inline_derivation(reference_df):
    doc_freq = token_document_frequency(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    for entity_id, tokens in registry_tokens.items():
        assert overlap_index[entity_id] == precompute_overlap(tokens, doc_freq)


@pytest.fixture
def overlap_paths_df():
    """One registry covering all four _distinctive_overlap exit paths: exact
    non-generic overlap (CVS), possessive overlap (Shaw's Tavern), phrase
    rescue (Compass Coffee -- COMPASS/COFFEE individually common, filler rows
    push each over the generic floor, same construction as
    test_multiword_brand_of_individually_common_words_resolves), fuzzy-typo
    (Walgreens), and no overlap at all."""
    filler = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf",
              "Hotel", "India", "Juliet", "Kilo", "Lima", "Mike", "November", "Oscar"]
    unrelated = [f"Compass Group {w}" for w in filler] + [f"{w} Beans Coffee" for w in filler]
    rows = [
        {"entity_id": "P_CVS", "registered_name": "CVS Pharmacy"},
        {"entity_id": "P_SHAW", "registered_name": "Shaw's Tavern"},
        {"entity_id": "P_COMPASS", "registered_name": "Compass Coffee"},
        {"entity_id": "P_WALGREENS", "registered_name": "Walgreens"},
        {"entity_id": "P_OTHER", "registered_name": "Totally Different Enterprises"},
    ]
    rows += [{"entity_id": f"P_X{i:03d}", "registered_name": name} for i, name in enumerate(unrelated)]
    return pd.DataFrame(rows)


@pytest.mark.parametrize(
    "input_name,ref_name",
    [
        ("CVS Pharmacy", "CVS Pharmacy"),                  # exact non-generic overlap
        ("Shaw Tavern", "Shaw's Tavern"),                   # possessive overlap
        ("Compass Coffee", "Compass Coffee"),               # phrase rescue
        ("Wallgreens", "Walgreens"),                        # fuzzy-typo
        ("Random Name", "Totally Different Enterprises"),   # no overlap
    ],
)
def test_distinctive_overlap_precomputed_matches_unprecomputed(overlap_paths_df, input_name, ref_name):
    doc_freq = token_document_frequency(overlap_paths_df)
    name_index = token_name_index(overlap_paths_df)
    phrase_index = build_phrase_index(name_index)
    input_tokens = _significant_tokens(input_name)
    ref_tokens = _significant_tokens(ref_name)
    baseline = _distinctive_overlap(
        input_tokens, ref_tokens, doc_freq, name_index,
        use_phrase_rescue=True, phrase_index=phrase_index,
    )
    precomputed = _distinctive_overlap(
        input_tokens, ref_tokens, doc_freq, name_index,
        use_phrase_rescue=True, phrase_index=phrase_index,
        input_pre=precompute_overlap(input_tokens, doc_freq),
        ref_pre=precompute_overlap(ref_tokens, doc_freq),
    )
    assert baseline == precomputed


def test_distinctive_overlap_unchanged_for_existing_callers(reference_df):
    """Guards _distinctive_overlap's four other callers -- none of them pass
    input_pre/ref_pre, so the original positional signature must still
    produce the pinned result it always has."""
    doc_freq = token_document_frequency(reference_df)
    input_tokens = _significant_tokens("the CVS on 14th")
    ref_tokens = _significant_tokens("CVS Pharmacy")
    assert _distinctive_overlap(input_tokens, ref_tokens, doc_freq) == (True, True)


def test_disambiguate_by_address_builds_overlap_index_when_omitted(reference_df):
    result = disambiguate_by_address("the CVS on 14th", "14th St NW", reference_df)
    assert result is not None
    assert result.entity_id == "E001"


def test_disambiguate_by_address_precomputed_matches_fallback(reference_df):
    """Same equivalence check as test_precomputed_indexes_match_the_built_in_path,
    exercising the two NEW params (overlap_index/reference_by_id) specifically,
    for one HIGH, one MEDIUM, and one None result."""
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    phrase_index = build_phrase_index(name_index)
    overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    kwargs = dict(
        reference_df=reference_df,
        doc_freq=doc_freq,
        name_index=name_index,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
    )
    precomputed_kwargs = dict(kwargs, overlap_index=overlap_index, reference_by_id=reference_by_id)

    high = disambiguate_by_address("the CVS on 14th", "1403 14th St NW", **kwargs)
    high_pre = disambiguate_by_address("the CVS on 14th", "1403 14th St NW", **precomputed_kwargs)
    assert high == high_pre
    assert high.confidence == "HIGH"

    # No house number entered, so matched_number is False -> MEDIUM, not HIGH.
    medium = disambiguate_by_address("CVS Pharmacy", "Connecticut Ave NW", **kwargs)
    medium_pre = disambiguate_by_address("CVS Pharmacy", "Connecticut Ave NW", **precomputed_kwargs)
    assert medium == medium_pre
    assert medium.confidence == "MEDIUM"

    none_result = disambiguate_by_address("Clyde's Georgetown", "14th St NW", **kwargs)
    none_result_pre = disambiguate_by_address("Clyde's Georgetown", "14th St NW", **precomputed_kwargs)
    assert none_result == none_result_pre
    assert none_result is None


@pytest.fixture
def duplicate_name_tied_df():
    """Two BBL rows for one physical storefront: identical registered_name
    AND identical address, so no address-score difference and no name-lead
    difference can separate them -- only the approved-mapping tie-break
    resolves it. Models the real duplicate-registry-row shape described in
    _resolve_tied_via_approved_mapping's docstring."""
    return pd.DataFrame(
        [
            {
                "entity_id": "G001",
                "registered_name": "Sunrise Market",
                "address_line1": "700 H St NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20002,
            },
            {
                "entity_id": "G002",
                "registered_name": "Sunrise Market",
                "address_line1": "700 H St NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20002,
            },
        ]
    )


def test_build_overlap_index_preserves_tie_resolution_for_duplicate_names(duplicate_name_tied_df):
    """Tie-order guard, modelled on
    test_precomputed_choices_preserve_franchise_tie_order in
    test_clean_names.py: a fixture registry with two rows sharing a
    registered_name at equally-scoring addresses, asserting the same
    entity_id wins with and without the precomputed overlap_index/
    reference_by_id. This is the test that would catch a reordered
    build_overlap_index."""
    doc_freq = token_document_frequency(duplicate_name_tied_df)
    name_index = token_name_index(duplicate_name_tied_df)
    registry_tokens = build_registry_token_index(duplicate_name_tied_df)
    phrase_index = build_phrase_index(name_index)
    overlap_index = build_overlap_index(duplicate_name_tied_df, doc_freq, registry_tokens)
    reference_by_id = {row.entity_id: row for row in duplicate_name_tied_df.itertuples(index=False)}
    mapping = {
        "G001": MappingEntry(canonical_entity_id="G002", group_id="GRP-DUP"),
        "G002": MappingEntry(canonical_entity_id="G002", group_id="GRP-DUP"),
    }
    baseline = disambiguate_by_address(
        "Sunrise Market", "700 H St NE", duplicate_name_tied_df, mapping=mapping
    )
    hoisted = disambiguate_by_address(
        "Sunrise Market",
        "700 H St NE",
        duplicate_name_tied_df,
        doc_freq=doc_freq,
        name_index=name_index,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
        overlap_index=overlap_index,
        reference_by_id=reference_by_id,
        mapping=mapping,
    )
    assert baseline == hoisted
    assert baseline.entity_id == "G002"


# --- exact-name identity escape (lacks_distinctive_name_evidence) -----------
#
# The generic-token net asks "is the overlap between these two names only
# generic vocabulary?", which presupposes a *partial* overlap. When the entered
# name is the registered name there is no unaccounted remainder on either side,
# so the question does not apply. These tests pin both halves: the escape fires
# on identity, and the net still fires on every partial overlap it was built
# for.


@pytest.fixture
def identity_df():
    """Registry rows whose every significant token is generic vocabulary.

    RIGGS is the striking one: doc_freq 3 in the real registry, as distinctive
    a word as it holds, and generic anyway because Riggs Park is a DC
    neighborhood. WASHINGTON is generic by both list membership and frequency.
    """
    return pd.DataFrame(
        [
            {"entity_id": "R1", "registered_name": "RIGGS WASHINGTON DC",
             "address_line1": "900 F ST NW",
             "city": "Washington", "state": "DC", "zip": 20004},
            {"entity_id": "R2", "registered_name": "Washington",
             "address_line1": "1100 15TH ST NW",
             "city": "Washington", "state": "DC", "zip": 20005},
            {"entity_id": "R3", "registered_name": "Dupont Circle Pharmacy",
             "address_line1": "1500 CONNECTICUT AVE NW",
             "city": "Washington", "state": "DC", "zip": 20036},
            {"entity_id": "R4", "registered_name": "Anacostia Medical Supply",
             "address_line1": "1231 MARION BARRY AVE SE",
             "city": "Washington", "state": "DC", "zip": 20020},
            {"entity_id": "R5", "registered_name": "Maketto LLC",
             "address_line1": "1351 H ST NE",
             "city": "Washington", "state": "DC", "zip": 20002},
        ]
    )


@pytest.fixture
def identity_rows(identity_df):
    return {row.entity_id: row for row in identity_df.itertuples(index=False)}


@pytest.fixture
def identity_doc_freq():
    """Document frequencies as measured on the real 18,048-row registry.

    token_document_frequency over a five-row fixture would score every token
    at 1 — below GENERIC_TOKEN_MIN_ROWS — and so make MEDICAL distinctive,
    which it is not. These counts are the ones the pipeline actually sees.
    """
    return {
        "WASHINGTON": 272, "RIGGS": 3,
        "DUPONT": 37, "CIRCLE": 28, "PHARMACY": 31,
        "ANACOSTIA": 17, "MEDICAL": 58, "SUPPLY": 62, "SUPPLIES": 62,
        "STARBUCKS": 21, "MAKETTO": 1, "CAFE": 44, "LLC": 4102,
    }


def test_identity_escape_allows_exact_whole_name_match(identity_rows, identity_doc_freq):
    """A complainant who typed the entire registered name is not vetoed.

    Every significant token of "RIGGS WASHINGTON DC" is generic (DC is dropped
    by the _MIN_TOKEN_LEN floor), so the net vetoed this before the escape —
    discarding a 100.0, untied, correct match.
    """
    assert not lacks_distinctive_name_evidence(
        "Riggs Washington DC", identity_rows["R1"], identity_doc_freq
    )


def test_generic_partial_overlap_is_still_vetoed(identity_rows, identity_doc_freq):
    """The net's original case. This test is what proves the escape is narrow.

    "Starbucks Dupont" vs "Dupont Circle Pharmacy" leaves half the input and
    two thirds of the candidate unexplained; the match hangs on one
    neighborhood name. Do not delete or weaken this if it fails — a failure
    means the escape has widened past identity.
    """
    assert lacks_distinctive_name_evidence(
        "Starbucks Dupont", identity_rows["R3"], identity_doc_freq
    )


def test_identity_escape_requires_two_tokens(identity_rows, identity_doc_freq):
    """A row literally named "Washington" must not resolve from "Washington".

    _MIN_IDENTITY_TOKENS is the floor that blocks it. This costs nothing real:
    a single *distinctive* token is not vetoed in the first place.
    """
    assert lacks_distinctive_name_evidence(
        "Washington", identity_rows["R2"], identity_doc_freq
    )


def test_near_identical_generic_name_is_still_vetoed(identity_rows, identity_doc_freq):
    """SUPPLIES != SUPPLY, so this is an overlap, not an identity."""
    assert lacks_distinctive_name_evidence(
        "Anacostia Medical Supplies", identity_rows["R4"], identity_doc_freq
    )


def test_identity_escape_folds_case_and_punctuation(identity_rows, identity_doc_freq):
    """normalize_name folds both sides, so the escape is not literal-string.

    It is the same function build_name_choices applies to the registry, so the
    escape fires on exactly the pairs rapidfuzz scored against an identical
    string.
    """
    assert not lacks_distinctive_name_evidence(
        "riggs washington, d.c.", identity_rows["R1"], identity_doc_freq
    )


def test_distinctive_shared_token_unaffected_by_escape(identity_rows, identity_doc_freq):
    """A non-generic shared token passes the net with or without the escape."""
    assert not lacks_distinctive_name_evidence(
        "Maketto LLC", identity_rows["R5"], identity_doc_freq
    )
    assert not lacks_distinctive_name_evidence(
        "Maketto Cafe", identity_rows["R5"], identity_doc_freq
    )


def test_is_exact_name_identity_compares_strings_not_token_sets():
    """_significant_tokens drops sub-_MIN_TOKEN_LEN tokens, so token-set
    equality would make "DC Group LLC" and "BC Group LLC" identical — both
    reduce to {GROUP, LLC}. String equality is what keeps the net closed on
    exactly the false positive it exists for."""
    assert _significant_tokens("DC Group LLC") == _significant_tokens("BC Group LLC")
    assert not _is_exact_name_identity("DC Group LLC", "BC Group LLC")
    assert _is_exact_name_identity("DC Group LLC", "dc group llc")
    assert not _is_exact_name_identity("", "")
    assert not _is_exact_name_identity("Washington", "Washington")


# --------------------------------------------------------------------------
# suite_conflict (docket item 1 — stress set S1009)
# --------------------------------------------------------------------------


def test_address_consistency_catches_suite_conflict(suffix_variant_df):
    """The occupancy identifier was parsed on both sides and then discarded, so
    an entered Suite 400 kept the HIGH it earned on name alone against a
    registry STE 300 at the same K Street tower (stress set S1009)."""
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1629 K Street Northwest Suite 400", "1629 K ST NW STE 300", suffix_idx
    ) == "suite_conflict"


def test_absent_registry_suite_is_neutral_not_a_conflict(suffix_variant_df):
    """Directory suite coverage is irregular — only 3,330 of 18,048 registry
    rows carry an identifier at all, and 37 of the 245 registrations at 1629 K
    ST NW. A rule firing on "entered suite, registry silent" would demote five
    correct HIGH rows at that one address (S1007, S1008, S1010, S1011, S1012)."""
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1629 K Street Northwest Suite 400", "1629 K ST NW", suffix_idx
    ) == "ok"


def test_absent_entered_suite_is_neutral_not_a_conflict(suffix_variant_df):
    """The mirror case: a complainant who omits the suite has not contradicted
    the registry's."""
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1629 K Street Northwest", "1629 K ST NW STE 300", suffix_idx
    ) == "ok"


def test_suite_conflict_ignores_identifier_formatting(suffix_variant_df):
    """Tier A's C015 enters "#208A" against a registry "Suite 208A": the same
    unit written two ways. Comparing raw strings would call that a conflict and
    demote a labelled HIGH, so the comparison strips to alphanumerics."""
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1818 New York Ave NE #208A", "1818 NEW YORK AVENUE NE, Suite 208A", suffix_idx
    ) == "ok"


def test_suite_conflict_does_not_compare_a_floor_to_a_suite(suffix_variant_df):
    """usaddress tags 83 registry rows FLOOR/FL/FLR and 85 more carry a
    floor-shaped identifier. "Suite 400" against a recorded "4th" is one
    location described two ways, not a contradiction."""
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1629 K Street Northwest Suite 400", "1629 K ST NW FL 4", suffix_idx
    ) == "ok"


def test_house_number_outranks_suite_conflict(suffix_variant_df):
    """Most-severe-first: the wrong building is a bigger error than the wrong
    door within the right one, so the caller sees the building problem."""
    suffix_idx = build_street_suffix_index(suffix_variant_df)
    assert address_consistency_check(
        "1600 K Street Northwest Suite 400", "1629 K ST NW STE 300", suffix_idx
    ) == "house_number_mismatch"


@pytest.fixture
def two_capitol_streets_df():
    """East Capitol St NE and North Capitol St NE are different streets, and the
    registry holds businesses on both at house numbers that overlap."""
    return pd.DataFrame(
        [
            {
                "entity_id": "E100",
                "registered_name": "Cap Hill Market",
                "address_line1": "326 East Capitol St NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20003,
            },
            {
                "entity_id": "E200",
                "registered_name": "Cap Hill Deli",
                "address_line1": "326 North Capitol St NE",
                "city": "Washington",
                "state": "DC",
                "zip": 20001,
            },
        ]
    )


def test_street_line_abbreviates_a_spelled_out_quadrant():
    # The lane disagreement P3 named: property_address_key abbreviated the
    # quadrant and _street_line did not, so the residential lane read
    # "Northeast" as NE and the storefront lane scored 86 against the
    # registry's own "1351 H ST NE".
    assert _street_line(parse_address("1351 H Street Northeast")) == _street_line(
        parse_address("1351 H ST NE")
    )
    assert _street_line(parse_address("900 F Street Northeast")) == _street_line(
        parse_address("900 F ST NE")
    )


def test_street_line_separates_two_streets_that_share_a_base_name():
    # Both of these used to render "326 CAPITOL ST NE" and score a perfect 100
    # against each other: one house number, one quadrant, two streets.
    east = _street_line(parse_address("326 East Capitol St NE"))
    north = _street_line(parse_address("326 North Capitol St NE"))
    assert east != north
    assert fuzz.token_set_ratio(east, north) < 100


def test_base_street_relation_separates_two_capitol_streets():
    assert (
        _base_street_relation(
            parse_address("326 East Capitol St NE"),
            parse_address("326 North Capitol St NE"),
        )
        == "none"
    )


def test_base_street_relation_still_joins_one_street_spelled_two_ways():
    assert (
        _base_street_relation(
            parse_address("1200 South Capitol St SE"),
            parse_address("1200 S CAPITOL ST SE"),
        )
        == "name_type"
    )


def test_colocation_lookup_does_not_cross_two_capitol_streets(two_capitol_streets_df):
    # Measured on the real registry: this withdraws exactly two leads, both of
    # them a business on the other Capitol street.
    index = build_address_index(two_capitol_streets_df)
    east = find_colocated_businesses("326 East Capitol St NE", index)
    north = find_colocated_businesses("326 North Capitol St NE", index)
    assert [row.entity_id for row in east] == ["E100"]
    assert [row.entity_id for row in north] == ["E200"]


def test_street_suffix_index_keys_on_the_whole_street_name(two_capitol_streets_df):
    assert build_street_suffix_index(two_capitol_streets_df) == {
        "E CAPITOL": {"ST"},
        "N CAPITOL": {"ST"},
    }


def test_address_consistency_check_rejects_a_prefix_conflict(two_capitol_streets_df):
    # Every repair below this guard is a character-distance test, and
    # "E CAPITOL" against "N CAPITOL" scores 89 on a threshold of 85 -- so
    # without the guard the safety net forgives a different street as a typo.
    suffix_idx = build_street_suffix_index(two_capitol_streets_df)
    assert (
        address_consistency_check(
            "326 East Capitol St NE", "326 North Capitol St NE", suffix_idx
        )
        == "street_name_mismatch"
    )


def test_address_consistency_check_still_accepts_one_street_spelled_two_ways(
    two_capitol_streets_df,
):
    suffix_idx = build_street_suffix_index(two_capitol_streets_df)
    assert (
        address_consistency_check(
            "326 East Capitol Street NE", "326 E CAPITOL ST NE", suffix_idx
        )
        == "ok"
    )


def test_typo_fallback_ignores_entered_tokens_the_registry_already_knows():
    """INTELLIGENCE~TELLIGEN (ratio 80) is two different words, not a typo.

    The fallback counts a fuzzy token pair as brand evidence only when the
    entered token is absent from the registry (doc frequency 0), as every
    Tier A typo is. Ablation: drop the `unknown_input` filter and the first
    assertion flips to True.
    """
    doc_freq = {"INTELLIGENCE": 3, "TELLIGEN": 1}
    assert _distinctive_overlap({"INTELLIGENCE"}, {"TELLIGEN"}, doc_freq) == (False, False)
    # A misspelling the registry has never seen still earns the fallback.
    doc_freq = {"STARBUCKS": 5}
    assert _distinctive_overlap({"STARBUX"}, {"STARBUCKS"}, doc_freq) == (True, False)


def test_typo_fallback_accepts_apostrophe_variants_of_a_known_word():
    """SCHMIDT'S against SCHMIDTS is one word typed two ways, even when known."""
    doc_freq = {"SCHMIDT'S": 2, "SCHMIDTS": 2}
    assert _distinctive_overlap({"SCHMIDT'S"}, {"SCHMIDTS"}, doc_freq) == (True, False)


from src.disambiguate import has_lone_word_overlap  # noqa: E402


@pytest.mark.parametrize(
    "entered,registered,doc_freq,expected",
    [
        # One rare shared word, a distinctive remainder on each side.
        ("US Department of the Treasury", "TREASURY HISTORICAL ASSOCIATION",
         {"TREASURY": 1, "HISTORICAL": 7, "DEPARTMENT": 4}, True),
        # A chain brand (frequency 2+) is the ordinary correct HIGH.
        ("Walgreens Express Clinic", "WALGREENS BOOTS",
         {"WALGREENS": 12, "EXPRESS": 6, "CLINIC": 5, "BOOTS": 3}, False),
        # Nothing left over on the registry side.
        ("Aequitas Capital Opportunities Fund", "AEQUITAS",
         {"AEQUITAS": 1, "CAPITAL": 500, "OPPORTUNITIES": 400, "FUND": 300}, False),
        # Two shared words are not a lone word.
        ("Historical Treasury Society", "TREASURY HISTORICAL ASSOCIATION",
         {"TREASURY": 1, "HISTORICAL": 1, "SOCIETY": 800}, False),
    ],
)
def test_lone_word_overlap_requires_one_rare_word_and_a_remainder_on_each_side(
    entered, registered, doc_freq, expected
):
    """Ablation: return True from has_lone_word_overlap and the False rows fail;
    drop the `doc_freq > 1` clause and the Walgreens row fails."""
    assert has_lone_word_overlap(entered, registered, doc_freq) is expected


from src.disambiguate import partial_name_evidence  # noqa: E402


@pytest.mark.parametrize(
    "entered,registered,expected",
    [
        ("White House", "WHITE HOUSE FELLOWS FOUNDATION", (True, False)),
        ("Tesla, Inc.", "TESLA, INC.", (False, False)),
        # Text before dba is ignored, so the trading name explains the match.
        ("Acme Bakery", "SMITH HOLDINGS DBA ACME BAKERY", (False, False)),
        # A prefix abbreviation and a facility word are explained.
        ("Dept Labor", "DEPARTMENT LABOR BLDG", (False, False)),
        # Only a fuzzy pair links the names.
        ("Biden", "BEN CRUMP ENTERPRISES", (True, True)),
    ],
)
def test_partial_name_evidence(entered, registered, expected):
    """Ablation: return (False, False) always and the leftover rows fail."""
    doc_freq = {"WHITE": 3, "HOUSE": 4, "FELLOWS": 1, "FOUNDATION": 3, "TESLA": 1,
                "ACME": 1, "BAKERY": 2, "SMITH": 5, "HOLDINGS": 5, "LABOR": 2,
                "DEPARTMENT": 4, "BIDEN": 0, "BEN": 1, "CRUMP": 1, "ENTERPRISES": 3}
    assert partial_name_evidence(entered, registered, doc_freq) == expected


from types import SimpleNamespace  # noqa: E402


@pytest.mark.parametrize(
    "entered,registered,doc_freq,vetoed",
    [
        # Two-letter brand: the registered name leads the entered one in full.
        ("WP Company LLC dba Washington Post", "WP COMPANY LLC",
         {"COMPANY": 40, "LLC": 900, "WASHINGTON": 300, "POST": 20}, False),
        # A registered name made only of generic words earns no escape.
        ("Smoke Shop LLC Georgetown Branch", "SMOKE SHOP LLC",
         {"SMOKE": 30, "SHOP": 400, "LLC": 900, "GEORGETOWN": 50, "BRANCH": 20}, True),
        # Unrelated names stay vetoed.
        ("Washington Post", "WP COMPANY LLC", {"COMPANY": 40, "LLC": 900, "WASHINGTON": 300, "POST": 20}, True),
    ],
)
def test_veto_escape_when_registered_name_leads_the_entered_name(entered, registered, doc_freq, vetoed):
    """Ablation: delete the escape block and the WP row is vetoed."""
    row = SimpleNamespace(registered_name=registered)
    assert lacks_distinctive_name_evidence(entered, row, doc_freq) is vetoed
