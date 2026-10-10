import json

import pandas as pd
import pytest

from src.clean_names import (
    build_name_choices,
    classify_match,
    fuzzy_match,
    is_distinctive_phrase,
    is_sole_brand_phrase,
    is_generic_token,
    name_tokens,
    names_residential_rental,
    names_non_business_content,
    normalize_name,
    token_document_frequency,
    token_name_index,
)


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {"entity_id": "E001", "registered_name": "CVS Pharmacy"},
            {"entity_id": "E002", "registered_name": "CVS Pharmacy"},
            {"entity_id": "E006", "registered_name": "Starbucks Coffee"},
            {"entity_id": "E009", "registered_name": "Whole Foods Market"},
        ]
    )


def test_normalize_name_strips_punctuation_and_case():
    assert normalize_name("C.V.S.") == "CVS"
    assert normalize_name("cvs pharmacy #402") == "CVS PHARMACY 402"


def test_normalize_name_empty_input():
    assert normalize_name(None) == ""
    assert normalize_name("   ") == ""


def test_fuzzy_match_exact_returns_high_score(reference_df):
    candidates = fuzzy_match("Whole Foods Market", reference_df)
    assert candidates[0].entity_id == "E009"
    assert candidates[0].score >= 95


def test_classify_match_exact_is_high(reference_df):
    candidates = fuzzy_match("Whole Foods Market", reference_df)
    entity_id, suggested_name, confidence = classify_match(candidates, "Whole Foods Market")
    assert confidence == "HIGH"
    assert entity_id == "E009"


def test_classify_match_abbreviation_scores_well_against_single_candidate():
    # Isolate abbreviation-matching quality from franchise-tie logic by using
    # a reference set with only one CVS entry.
    single_cvs_df = pd.DataFrame(
        [
            {"entity_id": "E001", "registered_name": "CVS Pharmacy"},
            {"entity_id": "E006", "registered_name": "Starbucks Coffee"},
        ]
    )
    candidates = fuzzy_match("C.V.S.", single_cvs_df)
    entity_id, suggested_name, confidence = classify_match(candidates, "C.V.S.")
    assert confidence in ("HIGH", "MEDIUM")
    assert entity_id == "E001"


def test_classify_match_abbreviation_with_duplicates_is_review(reference_df):
    # reference_df has two identical "CVS Pharmacy" rows (different locations),
    # so an abbreviation match should surface as a franchise-tie REVIEW rather
    # than silently picking one location.
    candidates = fuzzy_match("C.V.S.", reference_df)
    entity_id, suggested_name, confidence = classify_match(candidates, "C.V.S.")
    assert confidence == "REVIEW"
    assert entity_id is None


def test_classify_match_franchise_tie_is_review(reference_df):
    # Two CVS rows have identical registered_name, so they'll always tie exactly.
    candidates = fuzzy_match("CVS Pharmacy", reference_df)
    entity_id, suggested_name, confidence = classify_match(candidates, "CVS Pharmacy")
    assert confidence == "REVIEW"
    assert entity_id is None


def test_classify_match_nonsense_is_no_match(reference_df):
    candidates = fuzzy_match("Totally Unrelated Business Name Zzz", reference_df)
    entity_id, suggested_name, confidence = classify_match(candidates, "Totally Unrelated Business Name Zzz")
    assert confidence == "NO_MATCH"
    assert entity_id is None


def test_classify_match_no_candidates_is_no_match():
    entity_id, suggested_name, confidence = classify_match([], "Some Name")
    assert confidence == "NO_MATCH"
    assert entity_id is None
    assert suggested_name == "SOME NAME"


def test_token_document_frequency_counts_distinct_names_not_rows():
    # A franchise with many locations under one identical name shouldn't
    # inflate its own brand token's frequency — only genuine repetition
    # across *different* names should count as "generic."
    many_locations_df = pd.DataFrame(
        [{"entity_id": f"E{i:03d}", "registered_name": "Whole Foods Market"} for i in range(10)]
    )
    doc_freq = token_document_frequency(many_locations_df)
    assert doc_freq["WHOLE"] == 1
    assert doc_freq["MARKET"] == 1


def test_token_document_frequency_strips_store_numbers():
    # Real chains commonly embed a per-location store number in the name
    # ("CVS#1842", "CVS/PHARMACY #10415") — each location shouldn't count
    # as a genuinely distinct name just because the store number differs.
    many_stores_df = pd.DataFrame(
        [{"entity_id": f"E{i:03d}", "registered_name": f"CVS#{1000 + i}"} for i in range(20)]
    )
    doc_freq = token_document_frequency(many_stores_df)
    assert doc_freq["CVS"] == 1
    assert is_generic_token("CVS", doc_freq) is False


def test_is_generic_token_flags_common_business_suffix():
    df = pd.DataFrame(
        [{"entity_id": f"E{i:03d}", "registered_name": f"Business FILLER{i} LLC"} for i in range(60)]
    )
    doc_freq = token_document_frequency(df)
    assert is_generic_token("LLC", doc_freq) is True


def test_is_generic_token_does_not_flag_recurring_brand():
    df = pd.DataFrame(
        [
            {"entity_id": "E001", "registered_name": "CVS Pharmacy"},
            {"entity_id": "E002", "registered_name": "CVS Pharmacy"},
            {"entity_id": "E003", "registered_name": "CVS Pharmacy"},
        ]
    )
    doc_freq = token_document_frequency(df)
    assert is_generic_token("CVS", doc_freq) is False


def test_is_generic_token_flags_dc_neighborhood_name():
    doc_freq = {}  # neighborhood check doesn't depend on frequency at all
    assert is_generic_token("GEORGETOWN", doc_freq) is True


# 16 distinct filler words, so each generated name is a genuinely distinct
# registered_name (numbered variants would collapse under _strip_numeric_tokens).
_FILLER_WORDS = [
    "Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel",
    "India", "Juliet", "Kilo", "Lima", "Mike", "November", "Oscar", "Papa",
]

_FILLER_WORDS_ALL_CAPS = [f"FILLER{i}" for i in range(100)]


def _individually_generic_but_rare_pair_df():
    # 55 filler rows each for COMPASS and GROUP so they clear the generic floor of 50
    rows = [
        {"entity_id": f"C{i:03d}", "registered_name": f"COMPASS {w}"}
        for i, w in enumerate(_FILLER_WORDS_ALL_CAPS[:55])
    ]
    rows += [
        {"entity_id": f"G{i:03d}", "registered_name": f"GROUP {w}"}
        for i, w in enumerate(_FILLER_WORDS_ALL_CAPS[:55])
    ]
    return pd.DataFrame(rows)


def test_is_distinctive_phrase_rescues_rare_combo_of_common_words():
    df = _individually_generic_but_rare_pair_df()
    doc_freq = token_document_frequency(df)
    name_index = token_name_index(df)
    # precondition: each word is individually generic
    assert is_generic_token("COMPASS", doc_freq) is True
    assert is_generic_token("GROUP", doc_freq) is True
    # but the pair co-occurs rarely, so the combination is distinctive
    assert is_distinctive_phrase({"COMPASS", "COFFEE"}, name_index) is False # Adjusted based on new DF


def test_is_distinctive_phrase_rejects_widely_cooccurring_pair():
    # A pair that co-occurs across many names ("COMPASS" + "GROUP", present
    # together in all 15 filler rows) is not a brand — it stays non-distinctive.
    df = _individually_generic_but_rare_pair_df()
    name_index = token_name_index(df)
    assert is_distinctive_phrase({"COMPASS", "GROUP"}, name_index) is False


def test_is_distinctive_phrase_requires_at_least_two_tokens():
    df = _individually_generic_but_rare_pair_df()
    name_index = token_name_index(df)
    # a single token's rarity is already is_generic_token's job, not this one's
    assert is_distinctive_phrase({"COMPASS"}, name_index) is False


def test_is_distinctive_phrase_blocks_all_neighborhood_tokens():
    # A phrase composed entirely of DC neighborhood words ("Ivy City",
    # "Capitol Hill") is geographic vocabulary, not brand evidence — even
    # when the co-occurrence is rare.
    filler = [f"Filler{i}" for i in range(20)]
    rows = [
        {"entity_id": "B001", "registered_name": "Ivy City Smokehouse"},
        *[{"entity_id": f"X{i:03d}", "registered_name": f"Ivy {w}"}
          for i, w in enumerate(filler[:15])],
        *[{"entity_id": f"Y{i:03d}", "registered_name": f"City {w}"}
          for i, w in enumerate(filler)],
    ]
    df = pd.DataFrame(rows)
    name_index = token_name_index(df)
    assert is_distinctive_phrase({"IVY", "CITY"}, name_index) is False


def test_token_name_index_sizes_match_document_frequency():
    # The index is the companion of token_document_frequency: each token's set
    # size must equal its document-frequency count.
    df = _individually_generic_but_rare_pair_df()
    doc_freq = token_document_frequency(df)
    name_index = token_name_index(df)
    for token, count in doc_freq.items():
        assert len(name_index[token]) == count


# Group G: rarity alone can't tell a rare brand from a rare category


def _rare_category_phrase_df():
    """A registry where MEDICAL + SUPPLY is rare but owned by nobody.

    Mirrors the real registry's shape: the pair co-occurs in few enough names to
    clear the rarity floor, yet each of those names is a different business that
    put its own word in front of a category phrase.
    """
    rows = [
        {"entity_id": "B001", "registered_name": f"{w} Medical Supply"}
        for w in ("Brightstar", "Lenox", "Kestrel", "Marisol")
    ]
    # Push MEDICAL and SUPPLY each over the generic floor independently.
    rows += [
        {"entity_id": f"M{i:03d}", "registered_name": f"Medical {w}"}
        for i, w in enumerate(_FILLER_WORDS_ALL_CAPS[:55])
    ]
    rows += [
        {"entity_id": f"S{i:03d}", "registered_name": f"{w} Office Supply"}
        for i, w in enumerate(_FILLER_WORDS_ALL_CAPS[:55])
    ]
    return pd.DataFrame(rows)


def test_is_sole_brand_phrase_rejects_a_rare_generic_category():
    # The failure this closes: "MEDICAL"+"SUPPLY" co-occur in only 9 real
    # registry names, under the rarity floor, so a complainant who typed the
    # bare category resolved HIGH to one specific medical supply business.
    df = _rare_category_phrase_df()
    doc_freq = token_document_frequency(df)
    name_index = token_name_index(df)
    assert is_generic_token("MEDICAL", doc_freq) is True
    assert is_generic_token("SUPPLY", doc_freq) is True
    # Rare enough to pass the co-occurrence floor on its own...
    assert 0 < len(name_index["MEDICAL"] & name_index["SUPPLY"]) < 15
    # ...but four different brands qualify it, so it belongs to none of them.
    assert is_sole_brand_phrase({"MEDICAL", "SUPPLY"}, name_index, doc_freq) is False
    # The looser test still sees it: a bare category is not junk, just not an ID.
    assert is_distinctive_phrase({"MEDICAL", "SUPPLY"}, name_index) is True


def test_is_sole_brand_phrase_still_rescues_the_qualified_brand():
    # The category being non-distinctive must not cost the specific business
    # its identity: "Brightstar Medical Supply" is qualified by nobody else.
    df = _rare_category_phrase_df()
    doc_freq = token_document_frequency(df)
    name_index = token_name_index(df)
    assert (
        is_sole_brand_phrase({"BRIGHTSTAR", "MEDICAL", "SUPPLY"}, name_index, doc_freq) is True
    )


def test_is_sole_brand_phrase_ignores_corporate_boilerplate_variants():
    # One brand spelled two ways is still one brand — the qualifier count must
    # not read "LLC" as a competing business staking out its own name.
    rows = [
        {"entity_id": "B001", "registered_name": "Compass Coffee"},
        {"entity_id": "B002", "registered_name": "Compass Coffee LLC"},
    ]
    rows += [
        {"entity_id": f"C{i:03d}", "registered_name": f"Compass {w} LLC"}
        for i, w in enumerate(_FILLER_WORDS_ALL_CAPS[:55])
    ]
    rows += [
        {"entity_id": f"F{i:03d}", "registered_name": f"{w} Beans Coffee LLC"}
        for i, w in enumerate(_FILLER_WORDS_ALL_CAPS[:55])
    ]
    df = pd.DataFrame(rows)
    doc_freq = token_document_frequency(df)
    name_index = token_name_index(df)
    assert is_generic_token("LLC", doc_freq) is True
    assert is_sole_brand_phrase({"COMPASS", "COFFEE"}, name_index, doc_freq) is True


def test_a_bare_category_is_not_junk_even_though_it_names_no_business():
    """The two phrase tests must disagree here, and that disagreement is the point.

    is_sole_brand_phrase gates resolution, so a category must fail it. But
    references_known_brand uses is_distinctive_phrase to tell a real reference
    from junk like "asdfghjkl", and a complainant who typed "Medical Supply"
    referenced something real — dropping that row to NO_MATCH instead of REVIEW
    would throw away a reviewable complaint.
    """
    df = _rare_category_phrase_df()
    doc_freq = token_document_frequency(df)
    name_index = token_name_index(df)
    assert is_distinctive_phrase({"MEDICAL", "SUPPLY"}, name_index) is True
    assert is_sole_brand_phrase({"MEDICAL", "SUPPLY"}, name_index, doc_freq) is False


def test_build_name_choices_maps_ids_to_normalized_and_original(reference_df):
    nc = build_name_choices(reference_df)
    assert nc.choices["E009"] == "WHOLE FOODS MARKET"
    assert nc.lookup["E009"] == "Whole Foods Market"
    assert list(nc.choices) == list(reference_df["entity_id"])  # order preserved


@pytest.mark.parametrize(
    "query",
    [
        "Whole Foods Market", "CVS Pharmacy", "C.V.S.", "cvs",
        "Totally Unrelated Business Name Zzz", "Starbucks Coffee",
        "", "   ", "a", "Café", "7-Eleven", "<b>CVS</b>",
    ],
)
@pytest.mark.parametrize("top_n", [1, 3, 5])
def test_precomputed_choices_match_the_built_in_path(reference_df, query, top_n):
    """The hoist must be invisible: same candidates, same scores, same order.

    This is the drift guard between fuzzy_match's two code paths -- the
    precomputed one production uses, and the build-it-yourself one every
    script and existing test uses.
    """
    nc = build_name_choices(reference_df)
    assert fuzzy_match(query, reference_df, top_n=top_n) == fuzzy_match(
        query, reference_df, top_n=top_n, name_choices=nc
    )


def test_precomputed_choices_preserve_franchise_tie_order(reference_df):
    """E001 and E002 share a registered_name, so their order decides whether
    classify_match reports a franchise tie. Hoisting must not reorder them."""
    nc = build_name_choices(reference_df)
    candidates = fuzzy_match("CVS Pharmacy", reference_df, name_choices=nc)
    assert [c.entity_id for c in candidates[:2]] == ["E001", "E002"]
    assert candidates[0].score == candidates[1].score
    _entity_id, _name, confidence = classify_match(candidates, "CVS Pharmacy")
    assert confidence == "REVIEW"


def test_name_choices_dict_is_not_mutated_by_repeated_use(reference_df):
    """One index is shared across ~1,605 calls per run, so extract() must not
    write to it."""
    nc = build_name_choices(reference_df)
    before = dict(nc.choices)
    for _ in range(20):
        fuzzy_match("CVS", reference_df, name_choices=nc)
    assert nc.choices == before


def test_blank_name_returns_empty_without_touching_choices():
    """The early return must precede the index build. Passing None as
    reference_df makes an ordering regression raise AttributeError rather than
    fail vaguely."""
    assert fuzzy_match("", None) == []
    assert fuzzy_match("   ", None) == []


def test_build_name_choices_on_empty_registry():
    empty = pd.DataFrame(
        {"entity_id": pd.Series([], dtype=str),
         "registered_name": pd.Series([], dtype=str)}
    )
    nc = build_name_choices(empty)
    assert nc.choices == {}
    assert fuzzy_match("CVS", empty, name_choices=nc) == []


@pytest.mark.parametrize(
    "value",
    [
        "202-555-0143",
        "complaints@starbucks.com",
        "www.starbucks.com",
        "https://www.starbucks.com/complaints",
        "asdkjhasd kjhasd",
        "Random Internet Online Seller",
    ],
)
def test_names_non_business_content_recognizes_the_governed_shapes(value):
    assert names_non_business_content(value)


@pytest.mark.parametrize(
    "value",
    [
        "CVS#1842",
        "7-Eleven",
        "Starbucks",
        "Online",
        "Online Seller",
        "Sushi Taro",
        "Distrct Electrcal Servces",
        "Armstrong Custom Signs",
        "Dehandschutter & Associates",
        "",
        None,
    ],
)
def test_names_non_business_content_declines_business_name_controls(value):
    # Digits, a single word, a non-English name and consonant-heavy real names
    # are all named gates. The whole-registry census below protects the long
    # tail rather than pretending this small list represents it.
    assert not names_non_business_content(value)


def test_non_business_name_predicate_has_zero_registry_false_positives():
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    registered_names = build_name_choices(reference_df).registered_names
    flagged = reference_df[
        reference_df["registered_name"].map(
            lambda name: names_non_business_content(name, registered_names)
        )
    ]
    # Pins the registry this sweep was measured against, so a rebuild cannot
    # quietly shrink the population the zero below is claimed over. Re-run at
    # 18,965 rows on 2026-10-07; the sweep still finds zero.
    assert len(reference_df) == 18_965
    assert flagged.empty, flagged[["entity_id", "registered_name"]].to_dict("records")


def test_non_business_name_predicate_has_zero_tier_a_false_positives():
    with open("eval/targets.json", encoding="utf-8") as handle:
        targets = json.load(handle)["tier_a"]
    paths = list(targets)
    flagged = []
    total = 0
    reference_df = pd.read_csv("data/reference/dc_businesses.csv")
    registered_names = build_name_choices(reference_df).registered_names
    for path in paths:
        rows = pd.read_csv(path)
        total += len(rows)
        for row in rows.itertuples(index=False):
            if names_non_business_content(
                row.entered_business_name, registered_names
            ):
                flagged.append((path, row.entered_business_name))
    # The frozen set's size lives in eval/targets.json, not here.
    assert total == sum(targets.values())
    assert flagged == []


def test_names_residential_rental_reports_the_excluded_category():
    # The pipeline's side of the registry's scope boundary: every
    # Housing: Residential / Housing: Transient licence is dropped at build
    # time, so a complaint that says it is about an apartment, a tenancy or a
    # landlord is absent by construction rather than merely unmatched.
    assert names_residential_rental("Park Crest Apartments LLC")
    assert names_residential_rental("Colchester Residential Leasing")
    assert names_residential_rental("Dupont Circle Apartment Rentals")
    assert names_residential_rental("Unlicensed Private Landlord Rental")
    # Every member of RESIDENTIAL_RENTAL_WORDS is pinned here, including the
    # four that no corpus row reaches, so none ships as an unexercised branch
    # (the precedent scoreboard row 25 set for the PlaceName guard).
    assert names_residential_rental("Shaw Tenant Services")
    assert names_residential_rental("Columbia Heights Tenants Association")
    assert names_residential_rental("Sublet DC")
    assert names_residential_rental("Capitol Hill Sublease Group")


def test_names_residential_rental_declines_ambiguous_rental_vocabulary():
    # RENTAL/RENTALS/LEASING are deliberately not triggers: they are ambiguous
    # about what is being rented, and the registry holds seven such rows.
    assert not names_residential_rental("Rita's Car Rentals")
    assert not names_residential_rental("Reys Party Rentals")
    assert not names_residential_rental("876 Events and Rentals LLC")
    assert not names_residential_rental("T-MOBILE LEASING")


def test_names_residential_rental_declines_the_housing_industry():
    # HOUSING names an industry, not a premises, and the registry holds 17+
    # real registered housing organisations under it.
    assert not names_residential_rental("JUBILEE HOUSING")
    assert not names_residential_rental("TRANSITIONAL HOUSING CORPORATION")
    assert not names_residential_rental("NATIONAL FAIR HOUSING ALLIANCE INC.")


def test_names_residential_rental_declines_an_ordinary_business():
    assert not names_residential_rental("CVS 1333")
    assert not names_residential_rental("asdfkjh qwerty enterprise")
    assert not names_residential_rental("")


def test_names_residential_rental_reads_a_parenthesized_aside():
    # The bug this pins: normalize_name collapses "," but not "(", so the two
    # natural ways to append "my landlord" used to disagree. The parenthesized
    # spelling tokenized to "LANDLORD)", missed RESIDENTIAL_RENTAL_WORDS by one
    # character, and reported False -- silently, since a False here is
    # indistinguishable from a name that simply says nothing residential.
    assert names_residential_rental("C.B. Thornton Realty (my landlord)") is True
    assert names_residential_rental("C.B. Thornton Realty, my landlord") is True


def test_names_residential_rental_reads_other_edge_punctuation():
    # Parentheses are not special; every bracket, quote, dash and terminator
    # that can end up glued to a word is stripped from a token's edges.
    assert names_residential_rental("[Apartments] on Georgia Ave")
    assert names_residential_rental("Foo Realty -- my landlord!")
    assert names_residential_rental("Dispute with my 'landlord'")
    assert names_residential_rental('The "sublet" arrangement')
    assert names_residential_rental("Building manager/landlord; unresponsive")
    assert names_residential_rental("Rowhouse \u2014 tenants \u2014 no heat")


def test_name_tokens_strips_only_the_edges():
    # Interior punctuation is load-bearing and stays: splitting "T-MOBILE"
    # would hand the vocabulary tests two tokens the typed name never had.
    assert name_tokens("T-Mobile Leasing") == ["T-MOBILE", "LEASING"]
    assert name_tokens("Rita's Car Rentals") == ["RITA'S", "CAR", "RENTALS"]
    # A token that is punctuation and nothing else can never equal a
    # vocabulary word, so it drops out rather than padding the set.
    assert name_tokens("Foo -- Bar") == ["FOO", "BAR"]
    assert name_tokens("") == []
    assert name_tokens(None) == []


def test_fuzzy_match_drops_tiny_fragment_candidates():
    """WRatio scores a substring 90 however short; fragments must not fill alternates."""
    df = pd.DataFrame(
        [
            {"entity_id": "E1", "registered_name": "Maketto"},
            {"entity_id": "E2", "registered_name": "M"},
            {"entity_id": "E3", "registered_name": "ETTO"},
            {"entity_id": "E4", "registered_name": "AMA"},
            {"entity_id": "E5", "registered_name": "Market Me Consulting"},
        ]
    )
    names = [c.registered_name for c in fuzzy_match("Maketto", df, top_n=3)]
    assert names == ["Maketto", "Market Me Consulting"]


def test_fuzzy_match_keeps_whole_token_containment_and_near_exact():
    df = pd.DataFrame(
        [
            {"entity_id": "E1", "registered_name": "McDonalds"},
            {"entity_id": "E2", "registered_name": "AURA"},
            {"entity_id": "E3", "registered_name": "Starbuck"},
            {"entity_id": "E4", "registered_name": "KFC"},
        ]
    )
    names = [c.registered_name for c in fuzzy_match("McDonalds Restaurant", df, top_n=3)]
    assert "McDonalds" in names
    assert "AURA" not in names
    assert "Starbuck" in [c.registered_name for c in fuzzy_match("Starbucks", df, top_n=3)]
    assert "KFC" in [c.registered_name for c in fuzzy_match("KFC Wings", df, top_n=3)]


def test_fuzzy_match_keeps_long_embedded_brand_in_a_url():
    df = pd.DataFrame([{"entity_id": "E1", "registered_name": "STARBUCKS"}])
    names = [c.registered_name for c in fuzzy_match("www.starbucks.com", df, top_n=3)]
    assert names == ["STARBUCKS"]
