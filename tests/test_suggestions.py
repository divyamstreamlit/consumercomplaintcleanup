import re

import pandas as pd
import pytest

from src.clean_names import token_document_frequency
from src.disambiguate import (
    _significant_tokens,
    build_exact_token_entity_index,
    build_registry_token_index,
)
from src.suggestions import suggest_for_row


@pytest.fixture(scope="module")
def real_reference_df():
    return pd.read_csv("data/reference/dc_businesses.csv")


@pytest.fixture(scope="module")
def real_doc_freq(real_reference_df):
    return token_document_frequency(real_reference_df)


TATTE_ENTITY_ID = "B84ed11084607"  # 1545 Wisconsin Ave NW
MAGIC_MAKER_ENTITY_ID = "Be9dcf4e1d10c"  # 3601 Wisconsin Ave NW Ste 802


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


def test_all_generic_token_brand_has_no_v1_suggestion_family():
    """Recorded v1 limitation: a brand built entirely from individually-generic
    tokens (both COMPASS and COFFEE independently clear the generic-token
    floor here) has no suggestion family, because suggest_for_row never uses
    the phrase-rescue path -- only literal/fuzzy per-token exact overlap."""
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
    assert suggestions == []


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
        "Tatte Vaker", "Wisconsin Ave SE", real_reference_df, real_doc_freq, limit=20
    )

    class NoScanRegistry(dict):
        def items(self):
            raise AssertionError("indexed suggestion path scanned every registry token set")

    actual = suggest_for_row(
        "Tatte Vaker",
        "Wisconsin Ave SE",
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
    reference_by_id = {
        row.entity_id: row for row in real_reference_df.itertuples(index=False)
    }
    expected = suggest_for_row(
        "Tatte Vaker",
        "Wisconsin Ave SE",
        real_reference_df,
        real_doc_freq,
        limit=20,
    )

    class NoScanReference:
        def itertuples(self, *args, **kwargs):
            raise AssertionError("optimized suggestion path rescanned reference_df")

    actual = suggest_for_row(
        "Tatte Vaker",
        "Wisconsin Ave SE",
        NoScanReference(),
        real_doc_freq,
        limit=20,
        registry_tokens=registry_tokens,
        reference_by_id=reference_by_id,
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
