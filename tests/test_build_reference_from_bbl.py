"""Regression tests for scripts/build_reference_from_bbl.py.

Covers two 2026-09-05 defects.  The second, at the bottom of the file, is
PARSE-1 scope item 2: a placeholder city was stored as data.

The first: incoming BBL rows were deduped against existing
D##### (DSLBD) rows only, never against the B##### rows a prior run already
merged in. Because `entity_id` is content-derived (src/entity_ids.py), a
re-run didn't renumber anything -- it silently re-added every storefront
already added, as an exact clone sharing the earlier row's id. MEASURED
against the real registry + BBL export before the fix: final_row_count
34,125, distinct entity_id 18,048, 16,077 exact full-row duplicates.
"""

import importlib.util
import zlib
from pathlib import Path

import pandas as pd
import pytest


_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "build_reference_from_bbl.py"
_SPEC = importlib.util.spec_from_file_location("build_reference_from_bbl", _SCRIPT)
bbl_builder = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bbl_builder)


def _bbl_row(**overrides):
    row = {
        "LICENSESTATUS": "Active",
        "LICENSETYPE": "Business License",
        "LICENSESUBTYPE": "General Business",
        "PREMISEADDRESS": "3235 M ST NW, Washington, DC, 20007",
        "ENTITYNAME": "Some Legal Name LLC",
        "ENTITYTRADENAME": "Some Trade Name",
    }
    row.update(overrides)
    # Ids are DC licence numbers now (ARCHITECTURE.md D6). Derived from the row's
    # own name and address so the same fixture row keeps its licence across runs.
    row.setdefault("CUSTOMERNUMBER", str(zlib.crc32(
        f"{row['ENTITYTRADENAME']}|{row['PREMISEADDRESS']}".encode())))
    # Activity now drives selection; keep these existing scenarios equivalent.
    row["BUSINESSACTIVITY"] = overrides.get("BUSINESSACTIVITY", {
        "Housing: Residential": "Apartment", "Housing: Transient": "Hotel",
    }.get(row["LICENSESUBTYPE"], "General Business"))
    return row


def _write_csv(path: Path, rows):
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _write_reference(path: Path, rows):
    pd.DataFrame(
        rows,
        columns=["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"],
    ).to_csv(path, index=False)
    return path


def test_rebuilding_twice_from_the_same_bbl_export_does_not_duplicate_b_rows(tmp_path, monkeypatch):
    """The point of the fix: a second run must be idempotent.

    Before the fix, `bbl_new` was only filtered against D-row dedupe keys, so
    every B row added by run 1 was re-added as an exact clone (sharing its
    content-derived id) on run 2.
    """
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(),
            _bbl_row(ENTITYTRADENAME="Second Storefront", PREMISEADDRESS="100 K ST NW, Washington, DC, 20001"),
        ],
    )
    reference_path = _write_reference(tmp_path / "reference.csv", [])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    first_merged, first_stats = bbl_builder.build_reference(str(bbl_path))
    assert first_stats["new_b_rows"] == 2
    first_merged.to_csv(reference_path, index=False)

    second_merged, second_stats = bbl_builder.build_reference(str(bbl_path))

    assert len(second_merged) == len(first_merged)
    assert second_stats["new_b_rows"] == 0
    assert second_merged["entity_id"].duplicated().sum() == 0


def test_a_genuinely_new_storefront_is_still_added_on_a_second_run(tmp_path, monkeypatch):
    """Anti-inertness guard: the fix must reject duplicates, not everything."""
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [_bbl_row()],
    )
    reference_path = _write_reference(tmp_path / "reference.csv", [])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    first_merged, first_stats = bbl_builder.build_reference(str(bbl_path))
    assert first_stats["new_b_rows"] == 1
    first_merged.to_csv(reference_path, index=False)

    bbl_path_two = _write_csv(
        tmp_path / "bbl_two.csv",
        [
            _bbl_row(),
            _bbl_row(ENTITYTRADENAME="Brand New Shop", PREMISEADDRESS="500 7TH ST NW, Washington, DC, 20004"),
        ],
    )
    second_merged, second_stats = bbl_builder.build_reference(str(bbl_path_two))

    assert second_stats["new_b_rows"] == 1
    assert len(second_merged) == len(first_merged) + 1
    assert "Brand New Shop" in second_merged["registered_name"].tolist()
    assert second_merged["entity_id"].duplicated().sum() == 0


def test_dslbd_and_existing_b_skips_are_counted_separately_and_not_double_counted(tmp_path, monkeypatch):
    """DSLBD near-duplicate skip behaviour must survive the fix untouched.

    A BBL row near-duplicating a D row is skipped and the D row is left
    untouched; a BBL row near-duplicating an existing B row is skipped under a
    separate stat; and a row matching both counts toward exactly one of the
    two stats, never both.
    """
    d_row = (
        "D00001",
        "Annies Hardware, LLC",
        "3405 8TH STREET NE",
        "Washington",
        "DC",
        "20017",
        "Retail",
    )
    reference_path = _write_reference(tmp_path / "reference.csv", [d_row])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [
            # Near-duplicate of the D row above (same normalized name+address).
            _bbl_row(
                ENTITYNAME="Annies Hardware",
                ENTITYTRADENAME="",
                PREMISEADDRESS="3405 8TH ST NE, Washington, DC, 20017",
            ),
            # A genuinely new storefront, unrelated to the D row.
            _bbl_row(ENTITYTRADENAME="Unrelated Shop", PREMISEADDRESS="900 F ST NW, Washington, DC, 20004"),
        ],
    )

    merged, stats = bbl_builder.build_reference(str(bbl_path))

    assert stats["skipped_dslbd_duplicates"] == 1
    assert stats["skipped_existing_b_duplicates"] == 0
    assert stats["new_b_rows"] == 1
    d_rows_after = merged[merged["entity_id"] == "D00001"]
    assert len(d_rows_after) == 1
    assert d_rows_after.iloc[0]["registered_name"] == "Annies Hardware, LLC"

    # Second run against the same reference (now containing the new B row and
    # the untouched D row): the same BBL export should skip both rows, one
    # under each stat, with no double-count.
    merged.to_csv(reference_path, index=False)
    second_merged, second_stats = bbl_builder.build_reference(str(bbl_path))

    assert second_stats["skipped_dslbd_duplicates"] == 1
    assert second_stats["skipped_existing_b_duplicates"] == 1
    assert second_stats["new_b_rows"] == 0
    assert len(second_merged) == len(merged)


def test_a_placeholder_city_drops_the_row_rather_than_storing_the_placeholder(tmp_path):
    """"NONE" in the city slot is a missing value, not a city.

    BBL writes a missing address component as the literal string "NONE".  The
    filter for it was applied to the street parts only, so this row parsed to
    a city of "NONE".  MEASURED 2026-09-05 over all 268,400 raw rows: the
    address below is the only string in the export that reaches this, and it
    is a housing row excluded from this builder's slice, so no shipped row
    moves -- the defect is latent in the builder, and this pins it shut
    against a refresh.
    """
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(PREMISEADDRESS="1413 Morris RD SE, NONE, DC, 20020"),
            _bbl_row(ENTITYTRADENAME="Lowercase None", PREMISEADDRESS="1413 Morris RD SE, none, DC, 20020"),
            _bbl_row(ENTITYTRADENAME="Real City", PREMISEADDRESS="900 F ST NW, Washington, DC, 20004"),
        ],
    )

    assert bbl_builder.parse_premise_address("1413 Morris RD SE, NONE, DC, 20020") is None

    storefronts = bbl_builder.load_bbl_storefronts(str(bbl_path))

    assert storefronts["registered_name"].tolist() == ["Real City"]
    assert storefronts["city"].tolist() == ["Washington"]


def test_a_placeholder_unit_part_still_only_drops_that_part_of_the_street_line(tmp_path):
    """The street-part filter must keep behaving as it did.

    Blanking the city reuses the street parts' own placeholder rule, so this
    pins that reuse did not change the street side: a "NONE" unit segment is
    dropped from the street line and the row is kept.
    """
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [_bbl_row(PREMISEADDRESS="3235 M ST NW, NONE, Washington, DC, 20007")],
    )

    storefronts = bbl_builder.load_bbl_storefronts(str(bbl_path))

    assert storefronts["address_line1"].tolist() == ["3235 M ST NW"]
    assert storefronts["city"].tolist() == ["Washington"]


def test_a_six_digit_zip_drops_the_row_rather_than_being_truncated(tmp_path):
    """`200019` is unreadable, not `20001` with a stray digit.

    The zip rule was `^\\d{5}` applied with `.match`, so it did not merely
    tolerate trailing text -- it truncated, and the truncation reached the
    shipped registry as `Baf709fd2eee3` (`MURPHY CONTRACTORS SERVICES LLC.`),
    where it read `20001` until row 58 corrected it to `20019` -- the zip every
    other address on that block carries.  The row must still drop *here*: this
    function sees one string, and which five of six digits are real is not in
    it.  MEASURED 2026-09-05 over the 31,054-row storefront slice:
    28 distinct strings parse differently under the anchored rule, 27 of them
    non-DC addresses the `state != "DC"` check already drops, leaving this one.
    """
    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(PREMISEADDRESS="3728 FRANKLIN D ROOSEVELT PL NE, WASHINGTON, DC, 200019"),
            _bbl_row(ENTITYTRADENAME="Readable Zip", PREMISEADDRESS="900 F ST NW, Washington, DC, 20004"),
        ],
    )

    assert bbl_builder.parse_premise_address("3728 FRANKLIN D ROOSEVELT PL NE, WASHINGTON, DC, 200019") is None

    storefronts = bbl_builder.load_bbl_storefronts(str(bbl_path))

    assert storefronts["registered_name"].tolist() == ["Readable Zip"]
    assert storefronts["zip"].tolist() == ["20004"]


def test_trailing_punctuation_and_plus_four_still_read_as_the_five_digit_zip(tmp_path):
    """A pin, not a demonstration: these already worked and must keep working.

    Anchoring the rule is only safe if it stays tolerant of the punctuation the
    export actually carries -- `20036-` (30 rows in the storefront slice) and
    ZIP+4.  Both parsed to the bare 5-digit code under the old unanchored
    `^\\d{5}` too; this asserts the anchored form did not narrow them away.
    """
    assert bbl_builder.parse_premise_address("1001 CONNECTICUT AVE NW, Washington, DC, 20036-") == (
        "1001 CONNECTICUT AVE NW",
        "Washington",
        "DC",
        "20036",
    )
    assert bbl_builder.parse_premise_address("900 F ST NW, Washington, DC, 20004-2807") == (
        "900 F ST NW",
        "Washington",
        "DC",
        "20004",
    )

    bbl_path = _write_csv(
        tmp_path / "bbl.csv",
        [_bbl_row(PREMISEADDRESS="1001 CONNECTICUT AVE NW, Washington, DC, 20036-")],
    )

    storefronts = bbl_builder.load_bbl_storefronts(str(bbl_path))

    assert storefronts["zip"].tolist() == ["20036"]


def test_a_placeholder_unit_part_is_dropped_from_the_street_line_not_stored(tmp_path):
    """`N/A` in a unit slot is a missing value, not part of the address.

    The placeholder set was `{"NONE"}` where the residential builder blanks the
    wider `_MISSING_VALUES`, so this builder stored `1479 HOWARD RD SE N/A` as
    an address line -- the comma is removed by
    `normalize_whitespace_punctuation`, leaving the placeholder welded onto the
    street.  Same defect the row-56 fix closed for the city slot, one slot over.
    MEASURED 2026-09-05 over all 163,623 distinct PREMISEADDRESS strings: 6
    strings parse differently under the two sets and all 6 are this shape.  All
    6 sit on Cancelled/Closed/Referred-to-Enforcement rows, so none reaches
    either builder's slice and the shipped registry holds 0 `N/A` address lines
    -- latent, and pinned here against a refresh.
    """
    raw = "1479 HOWARD RD SE, N/A, Washington, DC, 20020"
    assert ", N/A," in raw, "precondition: the placeholder must be in a unit slot"

    assert bbl_builder.parse_premise_address(raw) == ("1479 HOWARD RD SE", "Washington", "DC", "20020")
    # Case-insensitively, as `224 QUACKENBOS ST NW, n/a, ...` is written.
    assert bbl_builder.parse_premise_address("3210 N ST NW, n/a, Washington, DC, 20007") == (
        "3210 N ST NW",
        "Washington",
        "DC",
        "20007",
    )

    bbl_path = _write_csv(tmp_path / "bbl.csv", [_bbl_row(PREMISEADDRESS=raw)])
    storefronts = bbl_builder.load_bbl_storefronts(str(bbl_path))

    assert storefronts["address_line1"].tolist() == ["1479 HOWARD RD SE"]


def test_a_placeholder_city_beyond_none_also_drops_the_row(tmp_path):
    """Widening the set widened the city rule with it, by construction.

    `city` shares the street parts' placeholder rule since row 56, so a token
    added to the set applies to both slots.  The three export strings where
    this fires for real -- `2103 WILLOWTREE LN, NA, MD, 20748` and two
    Philippines addresses -- are all non-DC and were already dropped by the
    `state != "DC"` check, so this asserts the rule on a DC string that would
    otherwise be kept.
    """
    assert bbl_builder.parse_premise_address("900 F ST NW, NA, DC, 20004") is None
    assert bbl_builder.parse_premise_address("900 F ST NW, N/A, DC, 20004") is None
    # Still a real city, still kept -- the widening must not swallow everything.
    assert bbl_builder.parse_premise_address("900 F ST NW, Washington, DC, 20004") == (
        "900 F ST NW",
        "Washington",
        "DC",
        "20004",
    )


def test_both_builders_blank_exactly_the_same_placeholder_tokens():
    """The unification is the point of row 59; pin it so a drift re-opens here.

    The two `parse_premise_address` definitions are deliberately not merged
    into a shared helper (see the brief), so nothing but this assertion stops
    one set from being edited without the other.
    """
    spec = importlib.util.spec_from_file_location(
        "build_residential_reference_for_parity", _ROOT / "scripts" / "build_residential_reference.py"
    )
    residential = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(residential)

    assert bbl_builder._PLACEHOLDER_PARTS == residential._MISSING_VALUES


def test_explicit_refresh_replaces_b_rows_and_preserves_other_sources(tmp_path, monkeypatch):
    """A snapshot refresh must remove vanished B rows, unlike additive builds."""
    reference_path = _write_reference(tmp_path / 'reference.csv', [
        ['Bretired', 'Retired Shop', '100 A ST NW', 'Washington', 'DC', '20001', 'Retail'],
        ['Dkept', 'Local Shop', '200 B ST NW', 'Washington', 'DC', '20001', 'DSLBD'],
    ])
    monkeypatch.setattr(bbl_builder, 'REFERENCE_PATH', reference_path)
    bbl_path = _write_csv(tmp_path / 'bbl.csv', [_bbl_row()])
    built, stats = bbl_builder.build_reference(str(bbl_path), replace_bbl=True)
    assert 'Bretired' not in set(built.entity_id)
    assert built[built.entity_id.eq('Dkept')].iloc[0].registered_name == 'Local Shop'
    assert len(built) == 2
    assert stats['replaced_b_rows'] == 1
    built.to_csv(reference_path, index=False)
    rebuilt, _ = bbl_builder.build_reference(str(bbl_path), replace_bbl=True)
    pd.testing.assert_frame_equal(built, rebuilt)


def test_the_lowest_licence_names_the_group_whatever_the_file_order(tmp_path, monkeypatch):
    """D6: two licences for one premises collapse to one row, keyed and named
    by the lower licence number. The publisher reorders rows between refreshes
    (Maketto's two licences swapped overnight), so file order must not decide."""
    restaurant = _bbl_row(CUSTOMERNUMBER="930322000018", ENTITYTRADENAME="MAKETTO, LLC.",
                          PREMISEADDRESS="1351 H ST NE, Washington, DC, 20002")
    caterer = _bbl_row(CUSTOMERNUMBER="930322000200", ENTITYTRADENAME="Maketto",
                       PREMISEADDRESS="1351 H ST NE, Washington, DC, 20002")
    reference_path = _write_reference(tmp_path / "reference.csv", [])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))

    built = []
    for order in ([restaurant, caterer], [caterer, restaurant]):
        merged, _ = bbl_builder.build_reference(str(_write_csv(tmp_path / "bbl.csv", order)))
        built.append(merged[["entity_id", "registered_name"]].values.tolist())

    assert built[0] == built[1] == [["BL930322000018", "MAKETTO, LLC."]]


def test_a_bbl_export_without_licence_numbers_is_refused(tmp_path, monkeypatch):
    row = _bbl_row()
    del row["CUSTOMERNUMBER"]
    reference_path = _write_reference(tmp_path / "reference.csv", [])
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", str(reference_path))
    with pytest.raises(ValueError, match="CUSTOMERNUMBER"):
        bbl_builder.build_reference(str(_write_csv(tmp_path / "bbl.csv", [row])))


def test_a_trade_name_with_trailing_comma_or_tab_is_stored_without_it(tmp_path):
    """The raw trade name carries trailing commas and tabs ("Brooklyn on U,",
    "FOLGER SHAKESPEARE LIBRARY\\t"). The display name drops them; the licence
    number, which keys the id, is untouched. A name that is only punctuation
    has no usable name and is dropped."""
    path = _write_csv(
        tmp_path / "bbl.csv",
        [
            _bbl_row(CUSTOMERNUMBER="410323801838", ENTITYTRADENAME="Brooklyn on U,",
                     PREMISEADDRESS="1000 U ST NW, Washington, DC, 20009"),
            _bbl_row(CUSTOMERNUMBER="201313000001", ENTITYTRADENAME="FOLGER SHAKESPEARE LIBRARY\t",
                     PREMISEADDRESS="201 E CAPITOL ST SE, Washington, DC, 20003"),
            _bbl_row(CUSTOMERNUMBER="400124000004", ENTITYTRADENAME=" , ",
                     PREMISEADDRESS="2000 MASSACHUSETTS AVE NW, Washington, DC, 20036"),
        ],
    )
    stored = bbl_builder.load_bbl_storefronts(str(path))
    assert sorted(stored["registered_name"]) == ["Brooklyn on U", "FOLGER SHAKESPEARE LIBRARY"]
    assert set(stored["CUSTOMERNUMBER"]) == {"410323801838", "201313000001"}
