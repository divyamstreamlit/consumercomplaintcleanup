import re

import pandas as pd
import pytest

from src.clean_names import token_document_frequency, token_name_index
from src.disambiguate import (
    _significant_tokens,
    build_exact_token_entity_index,
    build_phrase_index,
    build_registry_token_index,
)
from src.suggestions import (
    _fold_known_family_plurals,
    _name_without_address_tokens,
    suggest_for_row,
)


@pytest.fixture(scope="module")
def real_reference_df():
    return pd.read_csv("data/reference/dc_businesses.csv")


@pytest.fixture(scope="module")
def real_doc_freq(real_reference_df):
    return token_document_frequency(real_reference_df)


TATTE_ENTITY_ID = "BL931324000201"  # 1545 Wisconsin Ave NW
# 3601 Wisconsin Ave NW 802. Was Be9dcf4e1d10c until the 2026-09-16 BBL
# refresh, which rewrote the address as "3601 WISCONSIN AVE NW 802" -- the
# export dropped the "STE" designator on 853 rows. entity_id hashes
# address_line1 (src/entity_ids.py), so the same business at the same suite
# derives a new id. Same company, same premises, same role in these tests.
MAGIC_MAKER_ENTITY_ID = "BL400314900263"


def test_exact_overlap_family_includes_tatte_excludes_magic_maker(real_reference_df, real_doc_freq):
    suggestions = suggest_for_row("Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20)
    entity_ids = {s.entity_id for s in suggestions}
    assert TATTE_ENTITY_ID in entity_ids
    assert MAGIC_MAKER_ENTITY_ID not in entity_ids


def test_generic_only_overlap_does_not_define_a_family():
    # "Clyde's Georgetown" and "Georgetown Piano Bar" share only "GEORGETOWN",
    # a DC neighborhood word -- generic vocabulary, not brand evidence.
    reference_df = pd.DataFrame(
        [
            {
                "entity_id": "B1",
                "registered_name": "Georgetown Piano Bar",
                "address_line1": "3251 PROSPECT ST NW",
                "city": "Washington", "state": "DC", "zip": 20007,
            },
        ]
    )
    doc_freq = token_document_frequency(reference_df)
    suggestions = suggest_for_row("Clyde's Georgetown", "3251 Prospect St NW", reference_df, doc_freq)
    assert suggestions == []


def test_all_generic_token_brand_uses_existing_phrase_rescue():
    """The former v1 limitation is deliberately inverted for reviewer output.

    COMPASS and COFFEE are individually generic in this fixture, but their exact
    combination identifies one brand family. The existing phrase rescue now
    admits it for display-only address ranking; no resolver decision follows.
    """
    rows = [
        {
            "entity_id": "BCC",
            "registered_name": "Compass Coffee",
            "address_line1": "1535 7TH ST NW",
            "city": "Washington", "state": "DC", "zip": 20001,
        },
    ]
    rows += [
        {
            "entity_id": f"COF{i:02d}",
            "registered_name": f"{word} Coffee",
            "address_line1": f"{100 + i} K ST NW",
            "city": "Washington", "state": "DC", "zip": 20005,
        }
        for i, word in enumerate(
            ["Blue Bottle", "Peets", "Swing", "Filter", "Grounded", "Java House",
             "Colony", "Slipstream", "Tryst", "La", "Northside", "Big Bear",
             "Qualia", "Vigilante", "Songbyrd", "Ebenezers"]
        )
    ]
    rows += [
        {
            "entity_id": f"COM{i:02d}",
            "registered_name": f"Compass {word}",
            "address_line1": f"{200 + i} L ST NW",
            "city": "Washington", "state": "DC", "zip": 20005,
        }
        for i, word in enumerate(
            ["Rose Real Estate", "Point Consulting", "Bearings LLC", "Winds Group",
             "Rock Advisors", "Star Ventures", "Lake Holdings", "Ridge Partners",
             "Creek Studio", "View Media", "Grove Law", "Field Logistics",
             "Harbor Finance", "Meadow Design", "Summit Trading", "Vale Systems"]
        )
    ]
    reference_df = pd.DataFrame(rows)
    doc_freq = token_document_frequency(reference_df)
    assert doc_freq["COFFEE"] >= 15
    assert doc_freq["COMPASS"] >= 15

    suggestions = suggest_for_row("Compass Coffee", "1535 7th St NW", reference_df, doc_freq)
    assert [suggestion.entity_id for suggestion in suggestions] == ["BCC"]


def test_compass_coffee_partial_address_ranks_555_13th_first(
    real_reference_df, real_doc_freq
):
    """Screenshot case C308: no house number, but the street still separates
    the exact Compass Coffee branch family for a reviewer's confirmation."""
    suggestions = suggest_for_row(
        "Compass Coffee", "13th St NW", real_reference_df, real_doc_freq
    )
    assert suggestions[0].entity_id == "BL931325000191"
    assert "555 13TH ST" in suggestions[0].address
    assert "street:name_type" in suggestions[0].rank_evidence
    assert "hn:unavailable" in suggestions[0].rank_evidence


def test_trader_joes_disjunctive_address_ranks_both_named_locations(
    real_reference_df, real_doc_freq
):
    """C317 stays unresolved while both stated branches reach the reviewer."""
    suggestions = suggest_for_row(
        "Trader Joe's",
        "701 Monroe St or 1914 14th St NW",
        real_reference_df,
        real_doc_freq,
    )

    assert {suggestion.entity_id for suggestion in suggestions[:2]} == {
        "BL930825000026",
        "BL930814000016",
    }
    assert all(
        "hn:match|street:name_type" in suggestion.rank_evidence
        for suggestion in suggestions[:2]
    )
    assert all("TRADER" in suggestion.name.upper() for suggestion in suggestions)


def test_c122_address_qualifiers_do_not_hide_the_trader_joes_family(
    real_reference_df, real_doc_freq
):
    """The gate must remove 25TH/NE before testing full brand support.

    Without the gate, unrelated 25th-Street and Joe businesses occupy slots 2
    and 3. Without the address-token subtraction, the gate also rejects the
    correct first suggestion because registry names do not contain 25TH/NE.
    """
    suggestions = suggest_for_row(
        "Trader Joe's 25th NE",
        "1101 25th St NE",
        real_reference_df,
        real_doc_freq,
    )

    assert suggestions[0].entity_id == "BL930817000011"
    assert all("TRADER" in suggestion.name.upper() for suggestion in suggestions)


@pytest.mark.parametrize(
    "lookup_name,entered_address,expected_fragment",
    [
        ("Tatte Bakery Cafe", "1545 Wisconsin St NW", "TATTE BAKERY"),
        ("Shaw Tavern", "512 Georgia Ave NW", "SHAW'S TAVERN"),
        ("CVS/PHARMACY #10415", "804 Maine Ave NW", "CVS"),
        ("Safeway # 2912", "1855 Wisconsin St NW", "SAFEWAY"),
    ],
)
def test_known_token_gate_preserves_name_variants_and_store_numbers(
    real_reference_df,
    real_doc_freq,
    lookup_name,
    entered_address,
    expected_fragment,
):
    """Punctuation, possessives and unknown store numbers are not rival brands."""
    suggestions = suggest_for_row(
        lookup_name, entered_address, real_reference_df, real_doc_freq
    )

    assert suggestions
    assert expected_fragment in suggestions[0].name.upper()


def test_address_token_subtraction_is_narrow_and_suggestion_local():
    assert _name_without_address_tokens(
        "Trader Joe's 25th NE", "1101 25th St NE"
    ) == "TRADER JOE'S"
    assert _name_without_address_tokens(
        "Tatte Vaker", "Wisconsin Ave SE"
    ) == "TATTE VAKER"


def test_known_plural_fold_preserves_anacostia_medical_supply_branch(
    real_reference_df, real_doc_freq
):
    """C314: SUPPLIES/SUPPLY is filing variation, not a different family."""
    suggestions = suggest_for_row(
        "Anacostia Medical Supplies",
        "1231 Marion Barry Ave SE",
        real_reference_df,
        real_doc_freq,
    )

    assert "D19a8c9ddc3bd" in {
        suggestion.entity_id for suggestion in suggestions
    }
    assert _fold_known_family_plurals(
        "Anacostia Medical Supplies", real_doc_freq
    ) == "ANACOSTIA MEDICAL SUPPLY"


def test_disjunctive_fragments_preserve_the_whole_address_parse_fallback(
    real_reference_df, real_doc_freq
):
    """A fragment too vague to parse must not erase the former whole parse."""
    suggestions = suggest_for_row(
        "Walgreens on the west side",
        "Wisconsin or 14th NW",
        real_reference_df,
        real_doc_freq,
    )
    assert suggestions[0].entity_id == "BL400325809893"
    assert "1325 14TH ST NW" in suggestions[0].address


@pytest.fixture
def wisconsin_bakery_reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "BW1",
                "registered_name": "Wisconsin Bakery",
                "address_line1": "1545 WISCONSIN AVE NW",
                "city": "Washington", "state": "DC", "zip": 20007,
            },
        ]
    )


def test_direction_conflict_reported(wisconsin_bakery_reference_df):
    doc_freq = token_document_frequency(wisconsin_bakery_reference_df)
    suggestions = suggest_for_row(
        "Wisconsin Bakery", "Wisconsin Ave SE", wisconsin_bakery_reference_df, doc_freq
    )
    assert len(suggestions) == 1
    assert "dir:conflict" in suggestions[0].rank_evidence
    assert "direction conflict: entered SE, registry NW" in suggestions[0].reason


def test_missing_direction_is_unknown_never_agree(wisconsin_bakery_reference_df):
    doc_freq = token_document_frequency(wisconsin_bakery_reference_df)
    # No directional in the entered address at all.
    suggestions = suggest_for_row(
        "Wisconsin Bakery", "1545 Wisconsin Ave", wisconsin_bakery_reference_df, doc_freq
    )
    assert len(suggestions) == 1
    assert "dir:unknown" in suggestions[0].rank_evidence
    assert "dir:agree" not in suggestions[0].rank_evidence


def test_house_number_relation_is_range_aware():
    reference_df = pd.DataFrame(
        [
            {
                "entity_id": "BL1",
                "registered_name": "Lincoln House Restaurant",
                "address_line1": "504 506 10TH ST NW",
                "city": "Washington", "state": "DC", "zip": 20004,
            },
        ]
    )
    doc_freq = token_document_frequency(reference_df)
    suggestions = suggest_for_row("Lincoln House Restaurant", "504 10th St NW", reference_df, doc_freq)
    assert len(suggestions) == 1
    assert "hn:match" in suggestions[0].rank_evidence


@pytest.mark.parametrize("address", ["Georgetown", "Wisconsin", "20007", ""])
def test_unusable_addresses_return_no_suggestions(wisconsin_bakery_reference_df, address):
    doc_freq = token_document_frequency(wisconsin_bakery_reference_df)
    suggestions = suggest_for_row("Wisconsin Bakery", address, wisconsin_bakery_reference_df, doc_freq)
    assert suggestions == []


@pytest.mark.parametrize("address", ["Wisconsin Ave SE", "3601 Wisconsin"])
def test_usable_partial_street_addresses_are_eligible(wisconsin_bakery_reference_df, address):
    doc_freq = token_document_frequency(wisconsin_bakery_reference_df)
    suggestions = suggest_for_row("Wisconsin Bakery", address, wisconsin_bakery_reference_df, doc_freq)
    assert suggestions != []


def test_tatte_vaker_3601_wisconsin_never_surfaces_magic_maker_but_may_show_mismatch(
    real_reference_df, real_doc_freq
):
    suggestions = suggest_for_row("Tatte Vaker", "3601 Wisconsin", real_reference_df, real_doc_freq)
    entity_ids = [s.entity_id for s in suggestions]
    assert MAGIC_MAKER_ENTITY_ID not in entity_ids
    assert entity_ids[0] == TATTE_ENTITY_ID
    assert "hn:mismatch" in suggestions[0].rank_evidence
    assert "house number mismatch" in suggestions[0].reason


def test_rankings_are_identical_across_shuffled_registry_order(real_reference_df, real_doc_freq):
    baseline = suggest_for_row("Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20)
    baseline_key = [(s.entity_id, s.rank_evidence) for s in baseline]

    for seed in range(10):
        shuffled = real_reference_df.sample(frac=1, random_state=seed).reset_index(drop=True)
        result = suggest_for_row("Tatte Vaker", "Wisconsin Ave SE", shuffled, real_doc_freq, limit=20)
        result_key = [(s.entity_id, s.rank_evidence) for s in result]
        assert result_key == baseline_key


def test_entity_id_is_final_tiebreak_when_all_evidence_ties():
    # Two same-brand rows, identical address quality in every ranked
    # dimension (same street, no house number entered on either side, same
    # directional, same address-score-relevant text) -- only entity_id can
    # separate them.
    reference_df = pd.DataFrame(
        [
            {
                "entity_id": "ZLAST",
                "registered_name": "Tied Bakery",
                "address_line1": "MAIN ST NW",
                "city": "Washington", "state": "DC", "zip": 20001,
            },
            {
                "entity_id": "AFIRST",
                "registered_name": "Tied Bakery",
                "address_line1": "MAIN ST NW",
                "city": "Washington", "state": "DC", "zip": 20001,
            },
        ]
    )
    doc_freq = token_document_frequency(reference_df)
    suggestions = suggest_for_row("Tied Bakery", "Main St NW", reference_df, doc_freq)
    assert [s.entity_id for s in suggestions] == ["AFIRST", "ZLAST"]


def test_bounded_to_three(real_reference_df, real_doc_freq):
    suggestions = suggest_for_row("Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq)
    assert len(suggestions) <= 3
    # Sanity: there really are more than 3 exact-overlap Tatte branches on
    # file, so this is testing the bound, not accidentally passing vacuously.
    unbounded = suggest_for_row("Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20)
    assert len(unbounded) > 3
    assert len(suggestions) == 3


_RANK_EVIDENCE_RE = re.compile(
    r"^brand:exact\|hn:(match|mismatch|unavailable)\|street:(name_type|name|none)\|"
    r"dir:(agree|unknown|conflict)\|addr:(\d{1,3})$"
)


def test_rank_evidence_matches_pinned_format(real_reference_df, real_doc_freq):
    suggestions = suggest_for_row("Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20)
    assert suggestions
    for s in suggestions:
        m = _RANK_EVIDENCE_RE.match(s.rank_evidence)
        assert m is not None, s.rank_evidence
        addr_score = int(m.group(4))
        assert 0 <= addr_score <= 100


def test_build_registry_token_index_maps_entity_ids_to_significant_tokens(real_reference_df):
    registry_tokens = build_registry_token_index(real_reference_df)
    assert registry_tokens[TATTE_ENTITY_ID] == _significant_tokens(
        real_reference_df.set_index("entity_id").loc[TATTE_ENTITY_ID, "registered_name"]
    )
    assert registry_tokens[MAGIC_MAKER_ENTITY_ID] == _significant_tokens(
        real_reference_df.set_index("entity_id").loc[MAGIC_MAKER_ENTITY_ID, "registered_name"]
    )


@pytest.mark.parametrize(
    "lookup_name,entered_address",
    [
        ("Tatte Vaker", "Wisconsin Ave SE"),
        ("Tatte Vaker", "3601 Wisconsin"),
        ("Clyde's Georgetown", "3251 Prospect St NW"),
        ("Compass Coffee", "1535 7th St NW"),
        ("Wisconsin Bakery", ""),
        ("", "Wisconsin Ave SE"),
    ],
)
def test_precomputed_registry_tokens_match_the_built_in_path(
    real_reference_df, real_doc_freq, lookup_name, entered_address
):
    registry_tokens = build_registry_token_index(real_reference_df)
    baseline = suggest_for_row(lookup_name, entered_address, real_reference_df, real_doc_freq, limit=20)
    precomputed = suggest_for_row(
        lookup_name, entered_address, real_reference_df, real_doc_freq, limit=20,
        registry_tokens=registry_tokens,
    )
    assert precomputed == baseline


def test_exact_token_index_preserves_suggestion_results(
    real_reference_df, real_doc_freq
):
    registry_tokens = build_registry_token_index(real_reference_df)
    exact_index = build_exact_token_entity_index(registry_tokens)
    reference_by_id = {
        row.entity_id: row for row in real_reference_df.itertuples(index=False)
    }
    baseline = suggest_for_row(
        "Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20
    )
    indexed = suggest_for_row(
        "Tatte Vaker",
        "Wisconsin Ave SE",
        real_reference_df,
        real_doc_freq,
        limit=20,
        registry_tokens=registry_tokens,
        reference_by_id=reference_by_id,
        exact_token_entity_index=exact_index,
    )
    assert indexed == baseline


def test_exact_token_index_avoids_full_registry_token_scan(
    real_reference_df, real_doc_freq
):
    registry_tokens = build_registry_token_index(real_reference_df)
    exact_index = build_exact_token_entity_index(registry_tokens)
    reference_by_id = {
        row.entity_id: row for row in real_reference_df.itertuples(index=False)
    }
    expected = suggest_for_row(
        "Compass Coffee", "13th St NW", real_reference_df, real_doc_freq, limit=20
    )

    class NoScanRegistry(dict):
        def items(self):
            raise AssertionError("indexed suggestion path scanned every registry token set")

    actual = suggest_for_row(
        "Compass Coffee",
        "13th St NW",
        real_reference_df,
        real_doc_freq,
        limit=20,
        registry_tokens=NoScanRegistry(registry_tokens),
        reference_by_id=reference_by_id,
        exact_token_entity_index=exact_index,
    )
    assert actual == expected


def test_precomputed_indexes_avoid_the_full_registry_scan(
    real_reference_df, real_doc_freq
):
    """The optimized path must not iterate reference_df at all.

    Rejected candidates need only the existing token index. Full rows come
    from reference_by_id after exact brand overlap survives; making itertuples
    fail pins that behavior rather than merely comparing two green outputs.
    """
    registry_tokens = build_registry_token_index(real_reference_df)
    exact_index = build_exact_token_entity_index(registry_tokens)
    name_index = token_name_index(real_reference_df)
    phrase_index = build_phrase_index(name_index)
    reference_by_id = {
        row.entity_id: row for row in real_reference_df.itertuples(index=False)
    }
    expected = suggest_for_row(
        "Compass Coffee",
        "13th St NW",
        real_reference_df,
        real_doc_freq,
        limit=20,
    )

    class NoScanReference:
        def itertuples(self, *args, **kwargs):
            raise AssertionError("optimized suggestion path rescanned reference_df")

    actual = suggest_for_row(
        "Compass Coffee",
        "13th St NW",
        NoScanReference(),
        real_doc_freq,
        limit=20,
        registry_tokens=registry_tokens,
        reference_by_id=reference_by_id,
        exact_token_entity_index=exact_index,
        name_index=name_index,
        phrase_index=phrase_index,
    )
    assert actual == expected


def test_precomputed_reference_index_preserves_registry_token_order(
    real_reference_df, real_doc_freq
):
    """Candidate order belongs to registry_tokens, not reference_by_id."""
    registry_tokens = build_registry_token_index(real_reference_df)
    reference_by_id = {
        row.entity_id: row for row in real_reference_df.itertuples(index=False)
    }
    reversed_reference = dict(reversed(list(reference_by_id.items())))
    expected = suggest_for_row(
        "Tatte Vaker",
        "Wisconsin Ave SE",
        real_reference_df,
        real_doc_freq,
        limit=20,
        registry_tokens=registry_tokens,
        reference_by_id=reference_by_id,
    )
    actual = suggest_for_row(
        "Tatte Vaker",
        "Wisconsin Ave SE",
        real_reference_df,
        real_doc_freq,
        limit=20,
        registry_tokens=registry_tokens,
        reference_by_id=reversed_reference,
    )
    assert actual == expected


def test_registry_tokens_not_mutated_by_repeated_use(real_reference_df, real_doc_freq):
    registry_tokens = build_registry_token_index(real_reference_df)
    before = {k: set(v) for k, v in registry_tokens.items()}
    for _ in range(3):
        suggest_for_row(
            "Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20,
            registry_tokens=registry_tokens,
        )
    assert registry_tokens == before


def test_blank_name_returns_empty_without_touching_registry_tokens(real_reference_df, real_doc_freq):
    assert suggest_for_row("", "Wisconsin Ave SE", real_reference_df, real_doc_freq, registry_tokens=None) == []
    assert suggest_for_row("Wisconsin Bakery", "", real_reference_df, real_doc_freq, registry_tokens=None) == []


def test_reason_names_the_street_a_directional_belongs_to():
    """A reviewer reading the reason must be able to tell the two candidates
    apart. Before P3 both rows read "Capitol St" and only the quadrant conflict
    separated them; the South Capitol row was described as the same street."""
    reference_df = pd.DataFrame(
        [
            {
                "entity_id": "E100",
                "registered_name": "Zamboni Bagels",
                "address_line1": "1200 North Capitol St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20002,
            },
            {
                "entity_id": "E200",
                "registered_name": "Zamboni Bagels",
                "address_line1": "1200 South Capitol St SW",
                "city": "Washington",
                "state": "DC",
                "zip": 20003,
            },
        ]
    )
    suggestions = suggest_for_row(
        "Zamboni Bagels",
        "1200 North Capitol St NW",
        reference_df,
        token_document_frequency(reference_df),
        limit=5,
    )
    by_id = {s.entity_id: s.reason for s in suggestions}
    assert "N Capitol St" in by_id["E100"]
    assert "different street" in by_id["E200"]
