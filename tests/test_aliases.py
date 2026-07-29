from src.aliases import expand_business_alias


def test_expands_bare_alias():
    assert expand_business_alias("CYM") == "Call Your Mother Deli"
    assert expand_business_alias("BP") == "Busboys and Poets"
    assert expand_business_alias("GC") == "Georgetown Cupcake"


def test_expands_alias_with_location_qualifier():
    # The trailing branch qualifier is dropped; the address disambiguates which
    # location, and the registry match is on the brand name.
    assert expand_business_alias("BP Takoma") == "Busboys and Poets"
    assert expand_business_alias("CYM 15th Street") == "Call Your Mother Deli"
    assert expand_business_alias("Mickey D's Minnesota Ave") == "McDonald's"


def test_handles_punctuation_and_and_ampersand_variants():
    assert expand_business_alias("TJ's") == "Trader Joe's"
    assert expand_business_alias("TJs") == "Trader Joe's"
    assert expand_business_alias("P&P Wharf") == "Politics and Prose"
    assert expand_business_alias("P and P Books") == "Politics and Prose"


def test_no_alias_returns_input_unchanged():
    assert expand_business_alias("Compass Coffee") == "Compass Coffee"
    assert expand_business_alias("Some Random Pop-Up") == "Some Random Pop-Up"


def test_alias_must_be_on_a_word_boundary():
    # "GCU" starts with the letters of "GC" but is a different token, so it must
    # not expand — only a standalone "GC" token (optionally + qualifier) does.
    assert expand_business_alias("GCU Tech") == "GCU Tech"


def test_empty_and_nonstring_safe():
    assert expand_business_alias("") == ""
    assert expand_business_alias(None) is None
