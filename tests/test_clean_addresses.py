import pytest

from src.clean_addresses import (
    abbreviate_directional,
    has_house_number,
    is_intersection_address,
    is_out_of_district,
    is_placeholder_address,
    names_no_location,
    names_no_street,
    names_street_without_number,
    normalize_entered_address,
    normalize_whitespace_punctuation,
    is_single_edit_short_street,
    is_single_transposition,
    ocr_repair_ordinal_street,
    parse_address,
    split_glued_quadrant_unit,
    standardize_address,
    street_name_with_prefix,
    street_prefixes_conflict,
)


@pytest.mark.parametrize(
    "raw",
    ["N/A", "n/a", "NA", "N.A.", "na.", "none", "NULL", "Unknown", "UNK", "tbd",
     "-", "--", "?", "NOT PROVIDED", "not-provided", "No address", "", "   ", None, float("nan")],
)
def test_is_placeholder_address_recognises_stand_ins_for_no_address(raw):
    assert is_placeholder_address(raw)


@pytest.mark.parametrize("raw", ["1351 H ST NE", "NA ST NE", "7 NONE RD", "2 A", "100"])
def test_is_placeholder_address_leaves_real_addresses_alone(raw):
    assert not is_placeholder_address(raw)


def test_normalize_entered_address_blanks_placeholders_and_keeps_others():
    assert normalize_entered_address("N/A") == ""
    assert normalize_entered_address(None) == ""
    assert normalize_entered_address("1351 H ST NE") == "1351 H ST NE"


def test_normalize_whitespace_punctuation_collapses_spaces():
    assert normalize_whitespace_punctuation("123   Elm   St") == "123 Elm St"


def test_normalize_whitespace_punctuation_strips_trailing_punctuation():
    assert normalize_whitespace_punctuation("123 Elm St.") == "123 Elm St"


def test_normalize_whitespace_punctuation_empty_input():
    assert normalize_whitespace_punctuation(None) == ""
    assert normalize_whitespace_punctuation("   ") == ""


def test_parse_address_basic_quadrant():
    parsed = parse_address("123 Elm St NW")
    assert parsed["AddressNumber"] == "123"
    assert parsed["StreetName"] == "Elm"
    assert parsed["StreetNamePostDirectional"] == "NW"


def test_parse_address_with_unit():
    parsed = parse_address("220 7th St SW Suite 100")
    assert parsed["OccupancyType"] == "Suite"
    assert parsed["OccupancyIdentifier"] == "100"


def test_parse_address_missing_zip_still_parses():
    parsed = parse_address("789 Georgia Ave NW")
    assert "UNPARSED" not in parsed
    assert parsed["AddressNumber"] == "789"


def test_parse_address_falls_back_on_garbage_input():
    parsed = parse_address("asdkjhasd not an address at all !!!")
    assert "UNPARSED" in parsed


def test_standardize_address_formats_quadrant_and_abbreviations():
    parsed = parse_address("123 Elm Street Northwest")
    result = standardize_address(parsed)
    assert "ST" in result
    assert "NW" in result
    assert "WASHINGTON, DC" in result


def test_standardize_address_includes_zip_when_present():
    parsed = parse_address("1000 H St SE Washington DC 20003")
    result = standardize_address(parsed)
    assert "20003" in result


def test_standardize_address_fallback_flags_uncertain_parse():
    parsed = parse_address("totally not parseable !!!")
    result = standardize_address(parsed)
    assert "ADDRESS PARSE UNCERTAIN" in result


def test_standardize_address_street_without_house_number_is_not_flagged_uncertain():
    # A street + quadrant with no house number ("13th St NW") is flagged
    # UNPARSED by parse_address (missing core fields), but usaddress still
    # captured a usable StreetName, so it renders cleanly and must NOT carry
    # the "uncertain" label — matching already trusts these structured fields.
    for raw in ("13th St NW", "Pennsylvania Ave NW"):
        result = standardize_address(parse_address(raw))
        assert "ADDRESS PARSE UNCERTAIN" not in result
        assert "NW" in result
        assert "WASHINGTON, DC" in result


def test_standardize_address_bare_text_without_street_still_flagged_uncertain():
    # A bare neighborhood word has no StreetName at all — nothing structured
    # to reassemble — so it should still be flagged uncertain.
    result = standardize_address(parse_address("Georgetown"))
    assert "ADDRESS PARSE UNCERTAIN" in result


def test_parse_address_strips_cross_street_between_clause():
    # "H St NE between 8th and 9th" previously confused usaddress into
    # mistagging the directional as a Subaddress field and raising
    # RepeatedLabelError, losing the NE quadrant entirely.
    parsed = parse_address("H St NE between 8th and 9th")
    assert parsed["StreetName"] == "H"
    assert parsed["StreetNamePostDirectional"] == "NE"
    assert "AddressNumber" not in parsed


def test_parse_address_strips_cross_street_clause_preserves_quadrant_variants():
    parsed = parse_address("F St NW between 9th and 10th")
    assert parsed["StreetName"] == "F"
    assert parsed["StreetNamePostDirectional"] == "NW"


def test_standardize_address_cross_street_between_clause_not_flagged_uncertain():
    result = standardize_address(parse_address("H St NE between 8th and 9th"))
    assert "ADDRESS PARSE UNCERTAIN" not in result
    assert "H ST NE" in result


def test_parse_address_house_number_with_between_clause_still_parses():
    # A house number preceding the cross-street clause should still parse
    # normally once the clause is stripped.
    parsed = parse_address("814 H St NE between 8th and 9th")
    assert parsed["AddressNumber"] == "814"
    assert parsed["StreetName"] == "H"
    assert parsed["StreetNamePostDirectional"] == "NE"


def test_parse_address_between_clause_preserves_trailing_quadrant():
    # "Wisconsin between P and Q NW": the quadrant appears AFTER the cross
    # streets, not attached to the primary street name — the original
    # between-clause strip discarded it along with "and Q NW". It must survive.
    parsed = parse_address("Wisconsin between P and Q NW")
    assert "NW" in parsed.get("UNPARSED", "") or parsed.get("StreetNamePostDirectional") == "NW"


def test_parse_address_strips_corner_of_clause():
    # usaddress merges both cross streets into one unusable StreetName
    # ("M and 33rd") for "corner of M and 33rd NW" — stripping the clause
    # keeps the real street (M) and the trailing quadrant.
    parsed = parse_address("corner of M and 33rd NW")
    assert parsed["StreetName"] == "M"
    assert parsed["StreetNamePostDirectional"] == "NW"


def test_parse_address_ocr_house_number_letters_corrected():
    cases = {
        "135I H St NE": "1351",
        "8I4 H St NE": "814",
        "65O F St NW": "650",
        "9OO F St NW": "900",
        "330I M St NW": "3301",
    }
    for raw, expected in cases.items():
        parsed = parse_address(raw)
        assert parsed["AddressNumber"] == expected, raw


def test_parse_address_does_not_corrupt_real_letter_suffix_house_number():
    # A real letter-suffix house number ("1350A") must not be OCR-"corrected"
    # — "A" is outside the O/I/l substitution set precisely so this survives.
    parsed = parse_address("1350A Elm St NW")
    assert parsed["AddressNumber"] == "1350A"


def test_is_intersection_address_true_cases():
    for addr in (
        "corner of M and 33rd NW",
        "H St NE between 8th and 9th",
        "Pennsylvania Ave SE at 3rd",
        # Two streets joined by "and"/"&" with no house number. Corcoran was
        # pinned False until 2026-09-24, although Tier A labels it
        # intersection_style_address (C011); "H and 14th NE" is C610.
        "Corcoran St NW & 17th",
        "H and 14th NE",
        "14th & U St NW",
    ):
        assert is_intersection_address(addr) is True, addr


def test_is_intersection_address_false_cases():
    # A bare street, a landmark-proximity mention ("by 6th St"), and a plain
    # house-numbered street must NOT be flagged — only a literal intersection
    # description should cap confidence, not any address lacking a house
    # number.
    for addr in (
        "Montana Ave NE",
        "N St NW by 6th St",
        "1403 14th St NW",
        "1351 H St and 14th",
        "Suite 200 and 300",
    ):
        assert is_intersection_address(addr) is False, addr


# Group E: usaddress mistags DC's single-compass-letter streets


def test_parse_address_recovers_a_compass_letter_street_name():
    # usaddress reads the lone "E" as a directional, collides it with the "NW"
    # quadrant and raises RepeatedLabelError, yielding no StreetName at all.
    # That silently disables address_consistency_check, which treats a missing
    # entered StreetName as "nothing to contradict the name match" — so a
    # precise wrong-street address gets the same free pass a vague one does.
    parsed = parse_address("650 E St NW")
    assert parsed["StreetName"] == "E"
    assert parsed["AddressNumber"] == "650"
    assert parsed["StreetNamePostType"] == "St"
    assert parsed["StreetNamePostDirectional"] == "NW"
    assert "error" not in parsed


def test_parse_address_recovers_compass_letter_streets_at_any_house_number():
    # Whether usaddress mistags depends on the house number, not just the
    # letter ("1200 N St NW" parses on its own, "650 N St NW" does not), so
    # this is not a fixed set of addresses that could be special-cased.
    for letter in ("E", "N", "S", "W"):
        for number in ("9", "40", "650", "1200", "1875"):
            for quadrant in ("NW", "NE", "SE", "SW", ""):
                raw = f"{number} {letter} St {quadrant}".strip()
                parsed = parse_address(raw)
                assert parsed.get("StreetName") == letter, raw
                assert parsed.get("AddressNumber") == number, raw


def test_parse_address_recovery_survives_a_unit_designator():
    parsed = parse_address("70 N St SE Unit 301")
    assert parsed["StreetName"] == "N"
    assert parsed["OccupancyIdentifier"] == "301"


def test_parse_address_leaves_a_genuine_leading_directional_alone():
    # The recovery must not fire on a real pre-directional: usaddress tags
    # these StreetNamePreDirectional, which is exactly why keying on a
    # *post*-directional sitting before the street type is safe.
    for raw, street in (
        ("1200 N Capitol St NW", "Capitol"),
        ("1 E Capitol St SE", "Capitol"),
        ("2000 W Virginia Ave NE", "Virginia"),
        ("650 East St NW", "East"),
    ):
        parsed = parse_address(raw)
        assert parsed["StreetName"] == street, raw
        assert "StreetNamePostDirectional" in parsed or raw.endswith("St"), raw


def test_parse_address_still_rejects_a_directional_with_no_street_type():
    # "650 E NW" is genuinely ambiguous — no street type means nothing pins the
    # letter down as a name — so it must stay unparsed rather than be guessed.
    parsed = parse_address("650 E NW")
    assert "StreetName" not in parsed
    assert parsed["error"] == "missing_core_fields"


def test_parse_address_recovery_does_not_disturb_unparseable_registry_junk():
    # ~0.7% of the registry is junk like these; address_consistency_check
    # depends on them still failing to parse so it can return
    # "registry_address_unverifiable" instead of a silent "ok".
    for raw in ("NW", "0 NW", "P.O. Box 1234"):
        assert "StreetName" not in parse_address(raw), raw


# Group D: cross-street proximity and landmark-only addresses


def test_is_intersection_address_matches_a_trailing_near_cross_street():
    # "near 14th" says the same thing "at 3rd" already said — the cross street
    # is the last thing named and no house number is given.
    for addr in ("H Street NE near 14th", "Florida Ave NE near 12th", "Pennsylvania Ave SE near 7th"):
        assert is_intersection_address(addr) is True, addr


def test_is_intersection_address_ignores_proximity_beside_a_real_house_number():
    # The proximity word is incidental when a confirmable house number is
    # present; these are precise addresses and must stay eligible for HIGH.
    for addr in (
        "near 3100 14th St NW",
        "3000 Connecticut Avenue NW (near Woodley Park)",
        "1403 14th St NW",
    ):
        assert is_intersection_address(addr) is False, addr


def test_has_house_number_true_when_the_address_carries_one():
    for addr in ("1351 H St NE", "1801 Connecticut Ave NW Suite 200", "135I H St NE"):
        assert has_house_number(addr) is True, addr


def test_has_house_number_false_for_bare_streets_and_blanks():
    # Blank and missing addresses count as having no house number, so they
    # can never be rated HIGH either (owner rule, 2026-09-24).
    for addr in ("H St NE", "N St NW by 6th St", "Montana Ave NE", "", "   ", None, float("nan")):
        assert has_house_number(addr) is False, addr


def test_is_intersection_address_matches_a_trailing_named_cross_street():
    # A named cross street confirms a house number exactly as poorly as a
    # numbered one. "Marion Barry Ave SE near Good Hope Rd" is the labeled
    # near_cross_street case; before this the cap only saw numbers, and the row
    # kept HIGH from an exact name match with nothing to pin the location.
    for addr in (
        "Marion Barry Ave SE near Good Hope Rd",
        "Georgia Ave NW at Missouri Ave",
        "H Street NE near Bladensburg Road",
    ):
        assert is_intersection_address(addr) is True, addr


def test_is_intersection_address_named_cross_street_needs_a_street_type():
    # What separates a cross street from a landmark mention. Neither of these
    # names a street type, so neither is a cross street — the same distinction
    # the numbered rule draws by requiring a trailing number.
    for addr in (
        "3000 Connecticut Avenue NW near Woodley Park",
        "Rhode Island Ave NE near the zoo",
        "Union Market near 5th and Neal",
    ):
        assert is_intersection_address(addr) is False, addr


def test_is_intersection_address_named_cross_street_yields_to_a_house_number():
    # A bare house number anywhere means the address can be confirmed and the
    # proximity phrase is incidental. "Dupont Circle" ends in a street type and
    # would otherwise match, which is exactly why the guard is a house-number
    # test rather than a suffix test.
    for addr in (
        "1234 M St NW at Dupont Circle",
        "1231 Marion Barry Ave SE near Good Hope Rd",
    ):
        assert is_intersection_address(addr) is False, addr


def test_names_no_street_true_for_a_landmark_only_address():
    for addr in ("Union Market near 5th and Neal", "Wisconsin between P and Q NW"):
        assert names_no_street(addr) is True, addr


def test_city_or_zip_only_address_is_blank_not_a_landmark():
    """Owner ruling 2026-09-24: an address without a street or ZIP is still
    matched if possible. "DC" was once a landmark held at REVIEW (C3); it is now
    treated like a blank address, capped at MEDIUM by C1."""
    for addr in ("DC", "Washington, DC", "DC 20001", "Washington DC 20009"):
        assert names_no_street(addr) is False, addr
        assert names_no_location(addr) is True, addr


def test_names_no_street_false_when_the_text_names_streets():
    # usaddress cannot tag "N St NW by 6th St", but it plainly names streets, so
    # it is a vague address rather than a landmark — and it is a labeled
    # resolve-confidently case. The street-type token is what separates them.
    for addr in (
        "N St NW by 6th St",
        "Massachusetts Ave NE or H St NE",
        "P St NW or I St NW",
        "701 Monroe St or 1914 14th St NW",
        "650 E St NW",
        "H St NE between 8th and 9th",
    ):
        assert names_no_street(addr) is False, addr


def test_names_no_street_false_for_an_empty_address():
    # Naming no location at all is a different situation from naming one that
    # can't be checked; folding them together would reach far beyond this
    # predicate's purpose.
    for addr in (None, "", "   ", float("nan")):
        assert names_no_street(addr) is False, repr(addr)


# --- OCR repair of numbered street names -------------------------------------


def test_ocr_repair_ordinal_street_fixes_glyph_confusion():
    # The three shapes seen in the eval sets: L for 1, S for 5, and both at
    # once. Lower case is folded, because the caller canonicalizes but the
    # function must not depend on that.
    assert ocr_repair_ordinal_street("2LST") == "21ST"
    assert ocr_repair_ordinal_street("2lst") == "21ST"
    assert ocr_repair_ordinal_street("STH") == "5TH"
    assert ocr_repair_ordinal_street("SIST") == "51ST"


def test_ocr_repair_ordinal_street_declines_a_well_formed_ordinal():
    # Nothing to repair. Returning the input unchanged would be worse than
    # None: the caller's second guard tests the result against the candidate's
    # street, and an identity "repair" would make every ordinal look repaired.
    for token in ("21ST", "5TH", "1ST", "2ND", "3RD", "11TH"):
        assert ocr_repair_ordinal_street(token) is None, token


def test_ocr_repair_ordinal_street_enforces_ordinal_grammar():
    # The load-bearing check. "LIST" substitutes cleanly to "11ST" and "MIST"
    # to "M1ST"; the first is rejected because 11 takes TH, the second because
    # M is outside the substitution charset. Without the grammar check the rule
    # would rewrite ordinary English words ending in ST or TH.
    for token in ("LIST", "BEST", "WEST", "EAST", "FIRST", "MIST", "12ND", "11ST"):
        assert ocr_repair_ordinal_street(token) is None, token


def test_ocr_repair_ordinal_street_declines_letters_outside_the_map():
    # U and R are not confusable glyphs, so the compass words never reach the
    # substitution at all.
    for token in ("SOUTH", "NORTH", "ZOO", "OLIVE", "BOOST"):
        assert ocr_repair_ordinal_street(token) is None, token


def test_ocr_repair_ordinal_street_declines_a_zero_ordinal():
    # "OTH" substitutes to "0TH", which is well-formed by the suffix rule and
    # is not a street. Streets are 1-indexed.
    assert ocr_repair_ordinal_street("OTH") is None


def test_ocr_repair_ordinal_street_still_fires_on_booth():
    # The rule's one measured misfire, asserted deliberately rather than
    # suppressed: "BOOTH" is a well-formed ordinal after substitution. What
    # stops it is the caller's vocabulary guard — "800TH" is not a DC street —
    # not this function. Tightening the repair to reject it would mean adding a
    # rule with no principle behind it; see
    # test_address_consistency_never_repairs_a_street_the_registry_knows.
    assert ocr_repair_ordinal_street("BOOTH") == "800TH"


# --- Single adjacent transposition in a street name ---


def test_is_single_transposition_accepts_a_keyboard_swap():
    # The row this rule exists for: fuzz.ratio scores this pair 83.3 against a
    # threshold of 85, because an LCS alignment charges a swap two edits.
    assert is_single_transposition("MONORE", "MONROE")
    assert is_single_transposition("monore", "monroe")


def test_is_single_transposition_rejects_an_insertion():
    # THE test the two-distance design exists for. "WATER" -> "WALTER" is an
    # insertion: distance 1 under OSA *and* under Levenshtein, so the pair
    # (1, 2) excludes it while a `distance <= 1` rule would admit it. Both are
    # real DC streets. If this test fails, the predicate has been "simplified"
    # into the rejected one-distance rule — do not delete it, revert that.
    assert not is_single_transposition("WATER", "WALTER")
    assert not is_single_transposition("WALTER", "WATER")


def test_is_single_transposition_rejects_a_substitution():
    # A substitution is distance 1 under both metrics, so it fails the == 2 leg.
    assert not is_single_transposition("MONROE", "MONRUE")
    assert not is_single_transposition("MASSACHUSETTS", "MASSACHUSETTZ")


def test_is_single_transposition_rejects_identical_strings():
    # Distance 0 under both: no edit happened, so no transposition happened.
    assert not is_single_transposition("MONROE", "MONROE")
    assert not is_single_transposition("CONNECTICUT", "connecticut")


def test_is_single_transposition_respects_the_length_floor():
    # "TAFT"/"TAFT" swapped is a genuine transposition by distance, but four
    # characters is inside DC's dense short-street vocabulary, where the rule
    # declines to guess. The floor is a domain restriction, not a distance test.
    assert not is_single_transposition("TFAT", "TAFT")
    assert not is_single_transposition("OHIO", "OIHO")
    # One side short is enough to decline.
    assert not is_single_transposition("MONORE", "MONR")


def test_is_single_transposition_is_symmetric():
    # Both distances are symmetric, so the predicate is; asserted because the
    # caller applies it in one direction only and the guarantee is easy to lose.
    for a, b in [("MONORE", "MONROE"), ("WATER", "WALTER"), ("ADAMS", "ADAMS")]:
        assert is_single_transposition(a, b) == is_single_transposition(b, a)


# --- Single edit in a short street name (RESOLVE-7 variant C) ---


def test_is_single_edit_short_street_accepts_the_substitutions_the_ratio_misses():
    # The live population, and the only one. A substitution costs fuzz.ratio two
    # characters out of 2*L: 80.0 at L=5 and 83.3 at L=6, both under the
    # threshold of 85. These two lengths are the whole reason this rule exists.
    assert is_single_edit_short_street("ZLAIR", "BLAIR")
    assert is_single_edit_short_street("ZONROE", "MONROE")
    assert is_single_edit_short_street("zonroe", "monroe")


def test_is_single_edit_short_street_rejects_lengths_outside_the_band():
    # Below the band: four characters is DC's dense short vocabulary, the same
    # domain restriction is_single_transposition applies for the same reason.
    assert not is_single_edit_short_street("ZAFT", "TAFT")
    # Above the band: a substitution at L=8 already scores 87.5 and passes the
    # ratio path on its own, so admitting it here would buy nothing and would
    # relate long streets the ratio path deliberately keeps apart.
    assert not is_single_edit_short_street("ZICHIGAN", "MICHIGAN")


def test_is_single_edit_short_street_reads_the_shorter_side():
    # The bound is on min(len), so a long candidate on one side cannot widen
    # the band. "MASSACHUSETTS" against a 5-character entry is out of scope no
    # matter how the distance comes out.
    assert not is_single_edit_short_street("BLAIR", "MASSACHUSETTS")
    assert not is_single_edit_short_street("MASSACHUSETTS", "BLAIR")


def test_is_single_edit_short_street_rejects_two_edits():
    # Distance <= 1 is the whole rule; two edits is a different street.
    assert not is_single_edit_short_street("ZQNROE", "MONROE")
    assert not is_single_edit_short_street("ADAMS", "BLAIR")


def test_is_single_edit_short_street_subsumes_transposition_inside_the_band():
    # Deliberate overlap, asserted so it is not later "cleaned up". Damerau
    # charges an adjacent swap 1, so this predicate covers in-band swaps too.
    # is_single_transposition is still called at the repair site because its
    # reach has no upper bound and this one stops at 7 — see the caller.
    assert is_single_edit_short_street("MONORE", "MONROE")
    assert is_single_transposition("MONORE", "MONROE")


def test_is_single_edit_short_street_admits_identical_strings():
    # Documented difference from is_single_transposition, which returns False
    # here: this predicate is `distance <= 1`, and identical strings are
    # distance 0. That is deliberate and unreachable rather than sloppy — the
    # repair site guards on `entered_street != ref_street` before calling, so a
    # zero-distance pair never arrives. Pinned so the difference between the two
    # siblings is a recorded fact and not a surprise.
    assert is_single_edit_short_street("MONROE", "MONROE")
    assert not is_single_transposition("MONROE", "MONROE")


def test_is_single_edit_short_street_is_symmetric():
    # Damerau-Levenshtein is symmetric and min(len) is symmetric, so the
    # predicate is; the caller applies it in one direction only.
    for a, b in [("ZLAIR", "BLAIR"), ("ZICHIGAN", "MICHIGAN"), ("ADAMS", "ADAMS")]:
        assert is_single_edit_short_street(a, b) == is_single_edit_short_street(b, a)



def test_is_out_of_district_flags_virginia_and_maryland_addresses():
    # The eight stress-set rows this predicate exists for. Every one is
    # "<number> <street>, <City> <ST>" with no quadrant, which is what a
    # genuine suburban address looks like once usaddress has tagged it.
    for address in [
        "8400 Lee Hwy, Fairfax VA",
        "2111 Wilson Blvd, Arlington VA",
        "100 King St, Alexandria VA",
        "1400 Old Chain Bridge Rd, McLean VA",
        "8120 Georgia Ave, Silver Spring MD",
        "4819 Bethesda Ave, Bethesda MD",
        "5400 Wisconsin Ave, Chevy Chase MD",
        "3500 East West Hwy, Hyattsville MD",
    ]:
        assert is_out_of_district(address), address


def test_out_of_district_refuses_a_dc_address_with_a_quadrant():
    # The one guard measured to be uniquely load-bearing. This is a real
    # registry address; usaddress tags "Fl" (floor) as StateName=Florida and
    # "Fourth" as the city, so without the quadrant test the predicate would
    # declare a business on G St NW to be out of the District.
    assert not is_out_of_district("900 G ST NW Fourth Fl")


def test_out_of_district_refuses_cross_street_phrasing():
    # C630/C723 tag StateName='NW'; C040 tags the word "or" as Oregon. Each is
    # caught twice over -- by the parse-error guard and by the state-membership
    # guard -- which is why neither is load-bearing on its own.
    assert not is_out_of_district("Wisconsin between P and Q NW")
    assert not is_out_of_district("Wisconsin or 14th NW")


def test_out_of_district_refuses_a_state_with_no_city():
    # The conservative gate. This parses cleanly with StateName='VA' and no
    # PlaceName, so it is the shape the guard exists to decline: a bare state
    # token with no city behind it is as easily a parse artifact as a real
    # jurisdiction, and declining costs only a REVIEW instead of discarding a
    # match. Nothing in any measured corpus reaches this branch -- it is kept
    # by choice, and this test is what keeps the choice honest.
    assert not is_out_of_district("1 Main St Apt 2 VA 20001")


def test_out_of_district_refuses_ordinary_dc_addresses():
    # The predicate must be silent on the overwhelming majority of inputs.
    for address in [
        "1801 Connecticut Ave NW",
        "1440 P St NW",
        "504 10th St NW",
        "",
    ]:
        assert not is_out_of_district(address), address


def test_names_street_without_number_flags_a_corridor():
    # A street with no house number points at a corridor, not a premises. These
    # are the real complaint addresses the junk floor must keep at REVIEW: the
    # reverse-address lookup cannot even be attempted on them, so its silence
    # is not evidence of absence (C143 "Naylor Ct NW", C313 "F St NW", and the
    # "13th St NW" example the floor's own comment has always cited).
    for address in ["13th St NW", "F St NW", "Naylor Ct NW", "Wisconsin Ave NW"]:
        assert names_street_without_number(address), address


def test_names_street_without_number_refuses_a_complete_address():
    for address in [
        "300 Constitution Ave NE",
        "9999 Unknown Blvd NW",
        "2075 Park Rd NW Apt 402",
        "1440 P St NW",
    ]:
        assert not names_street_without_number(address), address


def test_names_street_without_number_refuses_an_address_naming_no_street():
    # Deliberately False rather than True for input with no street at all.
    # Callers already handle that case; folding "no address" together with
    # "half an address" would erase the distinction the predicate exists for.
    for address in ["", "Washington DC", "Southwest DC", "Online Purchase / No Physical Premise"]:
        assert not names_street_without_number(address), address


# --- glued quadrant/unit (P1) -------------------------------------------------
# "2835 Gainesville St SE304" is one typing habit with several shapes. Every
# shape below used to hand usaddress a single OccupancyIdentifier token, which
# emptied StreetNamePostDirectional and dropped the quadrant from the key.


def test_split_glued_quadrant_unit_separates_every_failing_shape():
    for typed, expected in [
        ("2835 Gainesville St SE304", "2835 Gainesville St SE 304"),
        ("2835 Gainesville St SE-304", "2835 Gainesville St SE 304"),
        ("2835 Gainesville St SE.304", "2835 Gainesville St SE 304"),
        ("2835 Gainesville St SE304B", "2835 Gainesville St SE 304B"),
        ("2835 Gainesville St NW1", "2835 Gainesville St NW 1"),
        ("2835 Gainesville St NE12", "2835 Gainesville St NE 12"),
        ("2835 Gainesville St SW7", "2835 Gainesville St SW 7"),
    ]:
        assert split_glued_quadrant_unit(typed) == expected, typed


def test_parse_address_keeps_the_quadrant_through_a_glued_unit():
    # The point of the split: the post-directional has to survive tagging.
    for typed in [
        "2835 Gainesville St SE304",
        "2835 Gainesville St SE-304",
        "2835 Gainesville St SE.304",
        "2835 Gainesville St SE304B",
        "2835 Gainesville St SE304, Washington DC 20020",
    ]:
        parsed = parse_address(typed)
        assert parsed.get("StreetNamePostDirectional") == "SE", (typed, parsed)


def test_split_glued_quadrant_unit_handles_a_spelled_out_quadrant():
    assert (
        split_glued_quadrant_unit("2835 Gainesville St Southeast304")
        == "2835 Gainesville St Southeast 304"
    )
    assert parse_address("2835 Gainesville St Southeast304")["StreetNamePostDirectional"] == (
        "Southeast"
    )


def test_split_glued_quadrant_unit_is_case_insensitive_and_preserves_case():
    # Matched case-insensitively, but the complainant's own casing is returned
    # -- standardize_address upper-cases later and nothing here should pre-empt it.
    assert split_glued_quadrant_unit("2835 gainesville st se304") == (
        "2835 gainesville st se 304"
    )
    assert split_glued_quadrant_unit("2835 Gainesville St Se304") == (
        "2835 Gainesville St Se 304"
    )


def test_split_glued_quadrant_unit_leaves_a_lettered_unit_alone():
    # MEASURED: 21 rows of dc_businesses.csv carry a single letter followed by
    # digits, where the letter is a building wing and the quadrant is already
    # correct. Splitting there would invent a directional the address lacks.
    for address in [
        "1245 4TH ST SW E808",
        "70 N ST SE N301",
        "3003 VAN NESS ST NW APT S616",
        "530 N ST SW S408",
        "1301 DELAWARE AVE SW UNIT N118",
        "800 4TH ST SW N723",
    ]:
        assert split_glued_quadrant_unit(address) == address, address


def test_split_glued_quadrant_unit_leaves_new_jersey_and_new_york_alone():
    # The NEW guard. 471 registry rows begin a token with a quadrant pair
    # followed by a letter, and every one of them is a street name -- which is
    # why the rule keys on digits and the glued-letter shape stays out of scope.
    for address in [
        "1818 NEW YORK AVENUE NE, Suite 208A",
        "810 NEW JERSEY AVENUE NW",
        "1300 NEW HAMPSHIRE AVE NW",
        "400 SEWARD SQ SE",
        "2835 Gainesville St SEB",
    ]:
        assert split_glued_quadrant_unit(address) == address, address


def test_split_glued_quadrant_unit_leaves_separated_forms_alone():
    for address in [
        "2835 Gainesville St SE 304",
        "2835 Gainesville St SE #304",
        "2835 Gainesville St SE, 304",
        "2835 Gainesville St SE Apt 304",
        "1000 14th Street NW, Apt 301",
    ]:
        assert split_glued_quadrant_unit(address) == address, address


def test_split_glued_quadrant_unit_does_not_split_inside_a_word():
    # The look-behind earns its place here: a quadrant glued to a unit is a
    # token boundary, but the same two letters inside a longer token are not.
    assert split_glued_quadrant_unit("100 ROUTE50 NW") == "100 ROUTE50 NW"
    assert split_glued_quadrant_unit("100 ANNE304 ST NW") == "100 ANNE304 ST NW"


def test_split_glued_quadrant_unit_empty_input():
    assert split_glued_quadrant_unit(None) == ""
    assert split_glued_quadrant_unit(12345) == ""
    assert split_glued_quadrant_unit("") == ""


def test_parse_address_recovers_a_street_name_from_the_predirectional_slot():
    # usaddress reads "N" as a pre-directional and "Street" as the street's name
    # whenever the type is spelled out. Every consumer reads StreetName and
    # StreetNamePostType, so the street's real name was deleted.
    parsed = parse_address("70 N Street SE")
    assert parsed["StreetName"] == "N"
    assert parsed["StreetNamePostType"] == "Street"
    assert parsed["StreetNamePostDirectional"] == "SE"
    assert "StreetNamePreDirectional" not in parsed


def test_parse_address_recovers_every_measured_shape_of_the_mistag():
    # MEASURED 2026-09-12: these are the 11 index keys that retyped into the
    # shape, collapsed to their distinct forms. W Place NW accounts for 7 of
    # them and N Street for 3, so the letter is not always N.
    for typed, name, street_type in [
        ("70 N Street SE", "N", "Street"),
        ("40 N Street NE", "N", "Street"),
        ("3533 W Place NW", "W", "Place"),
        ("2510 East Place NW", "East", "Place"),
        ("3107 W PL SE", "W", "PL"),
    ]:
        parsed = parse_address(typed)
        assert parsed["StreetName"] == name, typed
        assert parsed["StreetNamePostType"] == street_type, typed


def test_parse_address_leaves_a_real_predirectional_alone():
    # South Capitol St has both a pre-directional and a street type, so the
    # repair's shape test must not fire: "Capitol" is not a street-type word.
    parsed = parse_address("1000 South Capitol St SE")
    assert parsed["StreetNamePreDirectional"] == "South"
    assert parsed["StreetName"] == "Capitol"
    assert parsed["StreetNamePostType"] == "St"


def test_standardize_address_keeps_a_recovered_street_name():
    # The storefront lane reads the same parse, so it is repaired in the same
    # move. One registry row of 18,048 changes output (MEASURED 2026-09-12).
    assert standardize_address(parse_address("40 N STREET NE")) == "40 N ST NE, WASHINGTON, DC"


def test_street_name_with_prefix_keeps_a_directional_that_names_the_street():
    for typed, expected in [
        ("1000 South Capitol St SE", "S CAPITOL"),
        ("1000 S Capitol St SE", "S CAPITOL"),
        ("1001 East Capitol St SE", "E CAPITOL"),
        ("914 NORTH CAROLINA AVE SE", "N CAROLINA"),
        ("1005 NORTH CAPITOL ST NE", "N CAPITOL"),
        ("4000 West Virginia Ave NE", "W VIRGINIA"),
    ]:
        assert street_name_with_prefix(parse_address(typed)).upper() == expected, typed


def test_street_name_with_prefix_drops_a_repeated_quadrant():
    # "1031 NE 10TH ST NE" is a source artifact: the quadrant written twice.
    # Keeping it would stop the row matching an address typed the normal way.
    for typed in ["1031 NE 10TH ST NE", "107 NE R ST NE", "1104 NW 5TH ST NW"]:
        prefixed = street_name_with_prefix(parse_address(typed))
        assert not prefixed.startswith(("N ", "S ", "E ", "W ", "NE ", "NW ", "SE ", "SW ")), typed


def test_street_name_with_prefix_drops_a_prefix_on_a_grid_street():
    # DC names numbered and lettered streets by grid position, never by
    # direction, so a directional in front of one is always the artifact.
    # "950 N 25TH ST NW" is 25th St NW and must keep matching "950 25TH ST NW".
    assert street_name_with_prefix(parse_address("950 N 25TH ST NW")).upper() == "25TH"
    assert street_name_with_prefix(parse_address("5010 A ST SE")).upper() == "A"


def test_street_name_with_prefix_keeps_a_half_street_number():
    # 9 1/2 St NW is a real DC street. The whole number lands in the
    # pre-directional slot and the fraction in StreetName.
    assert street_name_with_prefix(parse_address("1915 9 1/2 St NW")).upper() == "9 1/2"


def test_street_name_with_prefix_ignores_a_doubled_house_number():
    # A number in the pre-directional slot names no street unless the street is
    # a fraction, so "960 960 Randolph St NW" must not gain a "960" prefix.
    assert street_name_with_prefix(parse_address("960 960 Randolph St NW")).upper() == "RANDOLPH"


def test_street_name_with_prefix_splits_a_prefix_that_arrived_merged():
    # A repeated quadrant pushes "NORTH CAROLINA" wholesale into StreetName.
    # Splitting it back out is what makes both arrival paths produce one name.
    assert street_name_with_prefix(parse_address("1358 NE NORTH CAROLINA AVE NE")).upper() == "N CAROLINA"
    assert street_name_with_prefix(parse_address("1358 North Carolina Avenue NE")).upper() == "N CAROLINA"


def test_street_name_with_prefix_does_not_split_a_name_that_merely_starts_like_one():
    assert street_name_with_prefix(parse_address("1300 New York Ave NW")).upper() == "NEW YORK"


def test_street_name_with_prefix_returns_empty_without_a_street_name():
    # "0 NE" is one of the 35 unparseable source addresses. A prefix is not a
    # street name, so promoting one would make a junk row look keyable.
    assert street_name_with_prefix(parse_address("0 NE")) == ""
    assert street_name_with_prefix({}) == ""


def test_standardize_address_keeps_a_directional_that_names_the_street():
    # P3's storefront half. The registry writes 312 rows on a street whose name
    # begins with a direction, and rendering all of them as "CAPITOL ST" named
    # none of the three real streets.
    assert standardize_address(parse_address("1000 South Capitol St SE")) == (
        "1000 S CAPITOL ST SE, WASHINGTON, DC"
    )
    assert standardize_address(parse_address("326 East Capitol St NE")) == (
        "326 E CAPITOL ST NE, WASHINGTON, DC"
    )


def test_standardize_address_still_drops_a_prefix_that_is_an_artifact():
    # The same two exclusions the residential key applies: a repeated quadrant
    # and a directional in front of a grid street are both artifacts, not names.
    assert standardize_address(parse_address("1031 NE 10th St NE")) == (
        "1031 10TH ST NE, WASHINGTON, DC"
    )
    assert standardize_address(parse_address("950 N 25TH ST NW")) == (
        "950 25TH ST NW, WASHINGTON, DC"
    )


def test_standardize_address_keeps_a_half_street_number():
    assert standardize_address(parse_address("1915 9 1/2 St NW")) == (
        "1915 9 1/2 ST NW, WASHINGTON, DC"
    )


def test_standardize_address_keeps_a_lettered_street_name():
    # P2's parse repair, pinned from the storefront side: the spelled-out type
    # must not eat the street's own name.
    assert standardize_address(parse_address("70 N Street SE")) == (
        "70 N ST SE, WASHINGTON, DC"
    )


def test_street_prefixes_conflict_separates_two_streets_sharing_a_base():
    # One substitution in nine characters scores 89 against a threshold of 85,
    # so no distance test can tell these apart -- hence a rule about the slot.
    assert street_prefixes_conflict("E CAPITOL", "N CAPITOL")
    assert street_prefixes_conflict("N CAROLINA", "S CAROLINA")
    assert street_prefixes_conflict("S DAKOTA", "N DAKOTA")


def test_street_prefixes_conflict_needs_a_prefix_on_both_sides():
    # A registry row that omits the prefix is a data gap, the same shape as a
    # missing quadrant, and the checks that handle that shape keep handling it.
    assert not street_prefixes_conflict("CAPITOL", "N CAPITOL")
    assert not street_prefixes_conflict("N CAPITOL", "CAPITOL")
    assert not street_prefixes_conflict("VIRGINIA", "W VIRGINIA")


def test_street_prefixes_conflict_ignores_unrelated_streets():
    assert not street_prefixes_conflict("NEW YORK", "NEW JERSEY")
    assert not street_prefixes_conflict("N CAPITOL", "N CAPITOL")
    assert not street_prefixes_conflict("NORTH CAPITOL", "N CAPITOL")
    assert not street_prefixes_conflict("", "N CAPITOL")


def test_recovers_a_quadrant_glued_to_a_unit_number_after_a_comma():
    # usaddress reads "NW 1116" as one SubaddressIdentifier when it follows a
    # comma; the unit survives the repair, only the quadrant moves.
    parsed = parse_address("475 K St NW, 1116, Washington, DC, 20001")
    assert parsed["StreetNamePostDirectional"] == "NW"
    assert parsed["SubaddressIdentifier"] == "1116"


def test_recovers_a_bare_quadrant_left_alone_in_subaddress_identifier():
    parsed = parse_address("4006 7th St NW, Upper Unit")
    assert parsed["StreetNamePostDirectional"] == "NW"
    assert "SubaddressIdentifier" not in parsed


def test_recovers_a_quadrant_that_usaddress_read_as_the_place_name():
    parsed = parse_address("4410 Foote Street, Northeast, DC, 20019, USA")
    assert parsed["StreetNamePostDirectional"] == "Northeast"
    assert "PlaceName" not in parsed


def test_does_not_treat_a_genuine_unit_number_as_a_misfiled_quadrant():
    # No quadrant anywhere in this address -- "501" is a real unit number
    # after a comma, and must stay exactly where usaddress put it.
    parsed = parse_address("700 K St, 501, Washington, DC")
    assert parsed["OccupancyIdentifier"] == "501"
    assert "StreetNamePostDirectional" not in parsed


def test_does_not_touch_a_quadrant_already_in_its_own_slot():
    # The quadrant is already correctly placed here; nothing after the comma
    # is a quadrant word, so the recovery function has nothing to do.
    parsed = parse_address("4555 MacArthur Blvd NW, 00107")
    assert parsed["StreetNamePostDirectional"] == "NW"
    assert "SubaddressIdentifier" not in parsed


def test_property_address_key_finds_the_recovered_quadrant_addresses():
    from src.residential import property_address_key

    assert property_address_key("475 K St NW, 1116, Washington, DC, 20001") == (
        "475 K ST NW"
    )
    assert property_address_key("4006 7th St NW, Upper Unit") == "4006 7TH ST NW"
    assert property_address_key(
        "4410 Foote Street, Northeast, DC, 20019, USA"
    ) == "4410 FOOTE ST NE"


def test_abbreviate_directional_strips_an_internal_period():
    # normalize_whitespace_punctuation only strips a *trailing* period, so
    # "Ave. N.W.," followed by a comma reaches this function as "N.W" --
    # one character short of the "N.W." table entry.
    assert abbreviate_directional("N.W") == "NW"
    assert abbreviate_directional("N.W.") == "NW"
    assert abbreviate_directional("Northwest") == "NW"


def test_abbreviate_directional_uppercases_an_already_short_quadrant():
    """Ablation for the lowercase-quadrant demotion. Fails against the code
    before 2026-09-15, which uppercased the lookup key but returned the
    original token on a miss: the table maps NORTHWEST -> NW but has no
    NW -> NW identity entry, so "northwest" normalized and "nw" did not. The
    five comparison sites in disambiguate.py that do not .upper() afterwards
    then read the lowercased quadrant as a conflict against the registry's
    "NW" and demoted the row."""
    assert abbreviate_directional("nw") == "NW"
    assert abbreviate_directional("se") == "SE"
    assert abbreviate_directional("northwest") == "NW"
    assert abbreviate_directional("n.w") == "NW"


def test_property_address_key_abbreviates_a_dotted_quadrant():
    from src.residential import property_address_key

    assert property_address_key(
        "5155 Nebraska Ave. N.W., Washington, DC, 20008, USA"
    ) == "5155 NEBRASKA AVE NW"
