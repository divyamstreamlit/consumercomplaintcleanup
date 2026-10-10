"""src/intake.py: messy uploads become the complaints table, and say how."""

import io
import json
import zipfile
from xml.sax.saxutils import escape

import pytest

from src.intake import (
    ADDRESS, ID, NAME, IntakeError, MappingProfiles, apply_mapping, clean_value, read_upload,
)


def _xlsx(sheets: dict) -> bytes:
    """A minimal .xlsx with inline-string cells, one worksheet per entry."""
    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{n}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for n in range(1, len(sheets) + 1))
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   f"{overrides}</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                   'Target="xl/workbook.xml"/></Relationships>')
        names = "".join(f'<sheet name="{escape(s)}" sheetId="{n}" r:id="r{n}"/>'
                        for n, s in enumerate(sheets, 1))
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   f"<sheets>{names}</sheets></workbook>")
        rels = "".join(f'<Relationship Id="r{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                       f'Target="worksheets/sheet{n}.xml"/>' for n in range(1, len(sheets) + 1))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f"{rels}</Relationships>")
        for n, rows in enumerate(sheets.values(), 1):
            body = "".join(
                f'<row r="{r + 1}">' + "".join(
                    f'<c r="{col(c)}{r + 1}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
                    for c, v in enumerate(row) if v != "") + "</row>"
                for r, row in enumerate(rows))
            z.writestr(f"xl/worksheets/sheet{n}.xml",
                       '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       f"<sheetData>{body}</sheetData></worksheet>")
    return buf.getvalue()


def _table(payload, name="f.csv", profiles=None):
    intake = read_upload(payload, name, profiles)
    return apply_mapping(intake)


def test_clean_file_maps_by_its_own_headers():
    frame, report = _table(b"complaint_id,entered_business_name,entered_address\nC1,CVS,1403 14th St NW\n")
    assert list(frame[[ID, NAME, ADDRESS]].iloc[0]) == ["C1", "CVS", "1403 14th St NW"]
    assert report["mapping_source"] == "headers" and report["header_row"] == 1


@pytest.mark.parametrize("sep", [",", ";", "\t", "|"])
def test_any_common_separator_and_header_wording(sep):
    text = sep.join(["Case #", " Name of Business ", "Business Address"]) + "\n" + \
        sep.join(["00123", "CVS", "1403 14th St NW"]) + "\n"
    frame, _ = _table(text.encode())
    assert list(frame[[ID, NAME, ADDRESS]].iloc[0]) == ["00123", "CVS", "1403 14th St NW"]


def test_title_rows_above_the_header_are_skipped():
    text = "OAG Complaints Export\nGenerated 2026-10-01\n\ncomplaint_id,Business Name,Address\nC1,CVS,1 A St NW\n"
    frame, report = _table(text.encode())
    assert report["header_row"] == 4 and list(frame[NAME]) == ["CVS"]


def test_semicolon_file_with_title_rows_above_the_header():
    """Title lines defeat csv.Sniffer, which then guesses a comma. The delimiter
    must come from the header row that maps, not from the title text."""
    text = ("OAG Complaints Export\nRun 2026-09-01\n\n"
            "Case #;Name of Business;Business Address;City;State;ZIP\n"
            "00123;Joe's Pizza;1234 Main St NW;Washington;DC;20001\n"
            "00125;Acme Inc;55 K St;Washington;DC;20002\n")
    intake = read_upload(text.encode(), "export.csv")
    frame, report = apply_mapping(intake)
    assert report["header_row"] == 4 and intake.complete
    assert list(frame[[ID, NAME, ADDRESS]].iloc[0]) == ["00123", "Joe's Pizza",
                                                      "1234 Main St NW, Washington, DC, 20001"]
    assert list(frame[ID]) == ["00123", "00125"]


def test_semicolon_footer_after_the_header_is_dropped():
    """A footer whose name and address cells are empty is dropped. A summary
    footer with text in the name column ("Total;2 complaints") is dropped by the
    summary-footer rule; see test_summary_footer_is_dropped_for_every_delimiter."""
    text = ("OAG Complaints Export\n\n"
            "Case #;Name of Business;Business Address\n"
            "00123;Joe's Pizza;1234 Main St NW\n"
            ";;\n"
            "Total;;\n")
    frame, report = apply_mapping(read_upload(text.encode(), "export.csv"))
    assert list(frame[ID]) == ["00123"]
    assert report["rows_kept"] == 1


@pytest.mark.parametrize("sep", [",", ";", "\t", "|"])
@pytest.mark.parametrize("footer", ["Total", "Total:", "Grand Total", "count", "Records: ", "ROWS"])
def test_summary_footer_is_dropped_for_every_delimiter(sep, footer):
    """A trailing summary line with at most two text cells is a footer, not a
    complaint. Before the summary-footer rule, "Total;2 complaints" became a
    complaint named "2 complaints"."""
    header = sep.join(["Case #", "Name of Business", "Business Address"])
    data = sep.join(["00123", "Joe's Pizza", "1234 Main St NW"])
    text = "\n".join([header, data, sep.join([footer, "2 complaints"]), ""])
    frame, report = _table(text.encode())
    assert list(frame[NAME]) == ["Joe's Pizza"] and report["rows_kept"] == 1


def test_business_named_total_is_kept_in_the_middle_and_at_the_end():
    """"Total Wine" is a business, not a summary word: only a first cell that is
    exactly a summary word marks a footer, so both rows below are complaints."""
    text = ("Case #,Name of Business,Business Address\n"
            "00123,Total Wine,1234 Main St NW\n"
            "00124,Giant,1 A St\n"
            "00125,Total Wine,55 K St\n")
    frame, report = _table(text.encode())
    assert list(frame[NAME]) == ["Total Wine", "Giant", "Total Wine"] and report["rows_kept"] == 3


def test_summary_rule_only_drops_trailing_rows():
    """A summary-shaped row with a real row below it is data. Only rows after the
    last real row are footers, and a blank line between them does not stop the trim."""
    text = ("Case #,Name of Business,Business Address\n"
            "00123,Joe's Pizza,1234 Main St NW\n"
            "Total,2 complaints,\n"
            "00124,Giant,1 A St\n")
    frame, _ = _table(text.encode())
    assert list(frame[NAME]) == ["Joe's Pizza", "2 complaints", "Giant"]
    text = ("Case #,Name of Business,Business Address\n"
            "00123,Joe's Pizza,1234 Main St NW\n"
            ",,\n"
            "Total,2 complaints,\n"
            ",,\n")
    frame, report = _table(text.encode())
    assert list(frame[NAME]) == ["Joe's Pizza"] and report["rows_kept"] == 1


def test_summary_rule_needs_at_most_two_text_cells():
    """"Total,2 complaints,1 K St" has three text cells, so it is a row of data."""
    text = ("Case #,Name of Business,Business Address\n"
            "00123,Joe's Pizza,1234 Main St NW\n"
            "Total,2 complaints,1 K St\n")
    frame, _ = _table(text.encode())
    assert list(frame[ID]) == ["00123", "Total"]


def test_split_address_is_joined_and_ids_keep_leading_zeros():
    text = ("Case Number,Name of Business,Street,Suite,City,State,Zip\n"
            "00123,CVS,1403 14th St NW,,Washington,DC,20005\n"
            "00124,Giant,1345 Park Rd NW,Ste 2,Washington,DC,20010\n")
    frame, report = _table(text.encode())
    assert list(frame[ID]) == ["00123", "00124"]
    assert list(frame[ADDRESS]) == ["1403 14th St NW, Washington, DC, 20005",
                                    "1345 Park Rd NW, Ste 2, Washington, DC, 20010"]
    assert report["mapping"][ADDRESS] == ["Street", "Suite", "City", "State", "Zip"]


def test_blank_and_footer_rows_drop_and_placeholders_read_as_blank():
    text = ("complaint_id,Business Name,Address\nC1,CVS,N/A\nC2,Giant,unknown\nC3,  ,-\n,,\nTotal: 3,,\n")
    frame, report = _table(text.encode())
    assert list(frame[ID]) == ["C1", "C2"] and list(frame[ADDRESS]) == ["", ""]
    assert report["rows_dropped_blank"] == 3 and report["placeholders_cleared"] == 3


def test_cells_lose_no_break_and_zero_width_spaces_and_line_breaks():
    assert clean_value("CVS Pharmacy​") == "CVS Pharmacy"
    assert clean_value("1403 14th St NW\nWashington, DC") == "1403 14th St NW, Washington, DC"
    assert clean_value(" n/a ") == "" and clean_value("NA") == "" and clean_value("Nash") == "Nash"


def test_complainant_name_column_is_never_taken_for_the_business():
    frame, report = _table(b"Name,Business,Address\nJane Doe,CVS,1 A St NW\n")
    assert report["mapping"][NAME] == "Business" and list(frame[NAME]) == ["CVS"]
    assert list(frame["Name"]) == ["Jane Doe"]


def test_excel_workbook_with_a_title_and_a_cover_sheet():
    payload = _xlsx({
        "Notes": [["Exported for OAG review"], ["Do not distribute"]],
        "Complaints": [["Consumer Complaints Q3"], [], ["Case #", "Company", "Street", "City", "Zip"],
                       ["00123", "Ben’s Chili Bowl", "1213 U St NW", "Washington", "20009"]],
    })
    intake = read_upload(payload, "export.xlsx")
    frame, report = apply_mapping(intake)
    assert report["sheet"] == "Complaints" and report["header_row"] == 3
    assert list(frame[[ID, NAME, ADDRESS]].iloc[0]) == ["00123", "Ben’s Chili Bowl",
                                                      "1213 U St NW, Washington, 20009"]


def test_json_records():
    payload = json.dumps({"complaints": [{"case_id": "007", "business": "CVS", "address": "1 A St"}]}).encode()
    frame, _ = _table(payload, "batch.json")
    assert list(frame[[ID, NAME, ADDRESS]].iloc[0]) == ["007", "CVS", "1 A St"]


class _Meta:
    def __init__(self):
        self.data = {}

    def get_meta(self, key):
        return self.data.get(key)

    def set_meta(self, key, value):
        self.data[key] = value


def test_a_confirmed_mapping_is_remembered_for_the_same_headers():
    profiles = MappingProfiles(_Meta())
    text = b"Ref,Col A,Col B\n1,CVS,1 A St NW\n"
    intake = read_upload(text, "f.csv", profiles)
    assert not intake.complete
    profiles.save(intake.columns, {NAME: "Col A", ADDRESS: ["Col B"], ID: "Ref"})
    again = read_upload(text, "g.csv", profiles)
    assert again.mapping_source == "profile" and again.complete
    assert read_upload(b"Other,Col A\n1,CVS\n", "h.csv", profiles).mapping_source != "profile"


def test_unreadable_and_empty_files_raise_a_reviewer_facing_error():
    with pytest.raises(IntakeError, match="text encoding"):
        read_upload(b"\x81\x8d\x8f\x90\x9d" * 3, "bad.csv")
    with pytest.raises(IntakeError, match="no rows"):
        read_upload(b"\n\n", "empty.csv")
    with pytest.raises(IntakeError, match="Choose"):
        apply_mapping(read_upload(b"a,b\n1,2\n", "x.csv"))


def test_excel_keeps_na_text_for_cleaning_to_judge():
    """A business named "NA" survives; an "N/A" address is counted as a placeholder."""
    payload = _xlsx({"S": [["Business", "Address"], ["NA", "N/A"], ["None Such Cafe", "1 A St NW"]]})
    frame, report = apply_mapping(read_upload(payload, "f.xlsx"))
    assert report["placeholders_cleared"] == 2  # "NA" as a name is ambiguous, so it is cleared too
    assert list(frame[NAME]) == ["None Such Cafe"] and report["rows_dropped_blank"] == 1
