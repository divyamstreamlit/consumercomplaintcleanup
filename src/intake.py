"""Turn whatever file a person uploads into the complaints table the matcher reads.

Real exports are rarely the two tidy columns the pipeline expects. They come as
Excel workbooks or CSVs with semicolons or tabs; with a title, a date and a
blank line above the header; with headers like "Name of Business" or
"Case #"; with the address split across street, city, state and ZIP; with
"N/A" typed where nothing was known; with a blank row and a "Total" line at
the bottom; and with case numbers like 00123 that a spreadsheet tool would
turn into 123. Every one of those used to need a person to fix the file first.

``read_upload`` does it in one pass and says what it did:

1. **Read** CSV, TSV, semicolon- or pipe-separated text (UTF-8 or Windows
   cp1252), Excel (.xlsx .xlsm .xls .xlsb .ods, via python-calamine) or JSON.
   Every cell is read as text, so an ID keeps its leading zeros.
2. **Find the header** in the first rows of each sheet: the row naming the
   most known columns. A workbook's best-scoring sheet is used.
3. **Map columns** onto entered_business_name, entered_address and
   complaint_id through HEADER_SYNONYMS. An address split across columns is
   joined in street, unit, city, state, ZIP order. A mapping the reviewer
   confirmed earlier for the same headers (``MappingProfiles``) wins.
4. **Clean cells** of the mapped columns: Unicode compatibility forms, no-break
   and zero-width spaces, line breaks, and placeholders such as "N/A" or
   "unknown", which become blank so they read exactly as an empty cell.
5. **Drop** rows with neither a name nor an address, which covers blank lines
   and footer rows.

The original columns are kept untouched beside the canonical ones.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

NAME, ADDRESS, ID = "entered_business_name", "entered_address", "complaint_id"
REQUIRED = (NAME, ADDRESS)

# Address components, joined in this order when the address is split.
STREET, UNIT, CITY, STATE, ZIP = "street", "unit", "city", "state", "zip"
ADDRESS_PARTS = (STREET, UNIT, CITY, STATE, ZIP)

# Header text after normalize_header -> the field it names. Exact matches only:
# a fuzzy header match would map "Business Owner" onto the business name.
HEADER_SYNONYMS = {
    NAME: ("entered business name", "business name", "name of business", "business", "company",
           "company name", "respondent", "respondent name", "merchant", "merchant name", "store",
           "store name", "vendor", "vendor name", "entity", "entity name", "organization",
           "organization name", "trade name", "dba", "business entity", "name of company"),
    ADDRESS: ("entered address", "address", "business address", "full address", "location",
              "business location", "address of business", "respondent address", "company address"),
    ID: ("complaint id", "complaint number", "complaint no", "complaint", "case id",
         "case number", "case no", "case", "id", "record id", "salesforce id", "ticket",
         "ticket number", "reference number", "ref no"),
    STREET: ("street", "street address", "address 1", "address line 1", "address1",
             "business street", "street 1", "business address 1", "business street address"),
    UNIT: ("address 2", "address line 2", "address2", "suite", "unit", "apt", "street 2",
           "business address 2"),
    CITY: ("city", "business city", "town"),
    STATE: ("state", "business state", "st"),
    ZIP: ("zip", "zip code", "zipcode", "postal code", "postcode", "business zip",
          "business zip code", "business postal code"),
}
_SYNONYM_TO_FIELD = {syn: f for f, syns in HEADER_SYNONYMS.items() for syn in syns}

# Typed where nothing was known. Compared after normalize_placeholder.
PLACEHOLDERS = frozenset({
    "n a", "na", "none", "null", "nil", "nan", "unknown", "unk", "not known", "not provided",
    "not applicable", "no address", "no name", "tbd", "tba", "see complaint", "see attached",
    "same", "same as above", "", "-", "--", "---", "?", "??", "???", ".", "x", "#n a", "n/a",
})

HEADER_SCAN_ROWS = 15
EXCEL_SUFFIXES = (".xlsx", ".xlsm", ".xls", ".xlsb", ".ods")
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)


class IntakeError(ValueError):
    """A file the reader cannot turn into a table. The message is for the reviewer."""


def normalize_header(text) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).translate(_ZERO_WIDTH).lower()
    text = text.replace("#", " no ").replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def clean_cell(value) -> str:
    """A cell as one tidy line of text. Placeholders are left for clean_value."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = unicodedata.normalize("NFKC", str(value)).translate(_ZERO_WIDTH)
    text = re.sub(r"\s*[\r\n]+\s*", ", ", text)
    return " ".join(text.split()).strip(" ,")


def is_placeholder(text: str) -> bool:
    key = " ".join(re.sub(r"[^a-z0-9#?.\-]+", " ", text.lower()).split())
    return key in PLACEHOLDERS or key.replace(" ", "") in PLACEHOLDERS


def clean_value(value) -> str:
    text = clean_cell(value)
    return "" if is_placeholder(text) else text


# --------------------------------------------------------------------------
# 1. Read
# --------------------------------------------------------------------------

def _decode(payload: bytes, source_name: str) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise IntakeError(
        f"{source_name} isn't in a text encoding this tool can read (tried UTF-8 and "
        "Windows-1252). Re-save it as a UTF-8 CSV, or upload the Excel file itself."
    )


DELIMITERS = ",;\t|"


def _split_text(text: str) -> list[list[str]]:
    """Rows of a delimited text file. The delimiter is the one whose parse finds
    the most known columns in a header. csv.Sniffer reads title lines above the
    header as data and guesses wrong, so it only decides a file with no header."""
    lines = "\n".join(text.splitlines())
    best_rows, best_score = None, 0
    for delimiter in DELIMITERS:
        rows = list(csv.reader(io.StringIO(lines), delimiter=delimiter))
        score = find_header(rows)[1]
        if score > best_score:
            best_rows, best_score = rows, score
    if best_rows is not None:
        return best_rows
    sample = "\n".join(lines.splitlines()[:50])
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=DELIMITERS).delimiter
    except csv.Error:
        delimiter = ","
    return list(csv.reader(io.StringIO(lines), delimiter=delimiter))


def _json_rows(payload: bytes, source_name: str) -> list[list[str]]:
    try:
        data = json.loads(_decode(payload, source_name))
    except json.JSONDecodeError as exc:
        raise IntakeError(f"{source_name} is not valid JSON: {exc.msg} (line {exc.lineno}).") from exc
    if isinstance(data, dict):
        data = data.get("complaints", [])
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise IntakeError(f"{source_name}: expected a list of complaint records, or {{\"complaints\": [...]}}.")
    columns = list(dict.fromkeys(k for record in data for k in record))
    return [columns] + [[record.get(c, "") for c in columns] for record in data]


def _excel_sheets(payload: bytes, source_name: str) -> dict[str, list[list]]:
    try:
        # keep_default_na=False: pandas would otherwise blank "N/A", "NA" and
        # "None" itself, uncounted; clean_value decides, and reports it.
        sheets = pd.read_excel(io.BytesIO(payload), sheet_name=None, header=None, dtype=str,
                               keep_default_na=False,
                               engine="calamine")
    except Exception as exc:  # calamine raises its own types for a damaged file
        raise IntakeError(f"{source_name} could not be opened as a spreadsheet ({exc}).") from exc
    return {name: frame.fillna("").values.tolist() for name, frame in sheets.items()}


def raw_sheets(payload: bytes, source_name: str) -> dict[str, list[list]]:
    """Every sheet of the file as rows of cells, header not yet found."""
    lower = source_name.lower()
    if lower.endswith(EXCEL_SUFFIXES) or payload[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0"):
        return _excel_sheets(payload, source_name)
    if lower.endswith(".json") or payload.lstrip()[:1] in (b"[", b"{"):
        return {"": _json_rows(payload, source_name)}
    return {"": _split_text(_decode(payload, source_name))}


# --------------------------------------------------------------------------
# 2-3. Header and mapping
# --------------------------------------------------------------------------

SUMMARY_WORD = re.compile(r"(?:grand\s+total|totals?|count|records|rows)\s*:?", re.IGNORECASE)


def _is_footer(row) -> bool:
    """A summary line such as "Total;2 complaints;". Its first text cell is a
    summary word, and it has at most two text cells. "Total Wine" is not one."""
    filled = [text for text in (clean_cell(c) for c in row) if text]
    return 0 < len(filled) <= 2 and bool(SUMMARY_WORD.fullmatch(filled[0]))


def _header_score(row) -> int:
    fields = {_SYNONYM_TO_FIELD.get(normalize_header(c)) for c in row}
    fields.discard(None)
    return len(fields)


def find_header(rows: list[list]) -> tuple[int, int]:
    """(index, score) of the row naming the most known columns among the first
    HEADER_SCAN_ROWS. Ties go to the earlier row; with no known column, row 0."""
    best, best_score = 0, 0
    for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        score = _header_score(row)
        if score > best_score:
            best, best_score = i, score
    return best, best_score


def _unique_headers(row) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for i, cell in enumerate(row):
        name = clean_cell(cell) or f"column {i + 1}"
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return out


def auto_mapping(columns) -> dict:
    """{field: column} for every field a header names, first column wins.
    entered_address is a list of columns: one ready-made address column, or
    the street, unit, city, state and ZIP columns in that order."""
    found: dict[str, str] = {}
    for column in columns:
        field_name = _SYNONYM_TO_FIELD.get(normalize_header(column))
        if field_name and field_name not in found:
            found[field_name] = column
    mapping = {k: found[k] for k in (NAME, ID) if k in found}
    if ADDRESS in found:
        extra = [found[p] for p in (UNIT, CITY, STATE, ZIP) if p in found]
        mapping[ADDRESS] = [found[ADDRESS]] + extra
    elif STREET in found:
        mapping[ADDRESS] = [found[p] for p in ADDRESS_PARTS if p in found]
    return mapping


def header_signature(columns) -> str:
    return hashlib.sha256("\x1f".join(normalize_header(c) for c in columns).encode()).hexdigest()[:16]


class MappingProfiles:
    """Mappings a reviewer confirmed, keyed by the file's header signature, so
    the next export in the same shape maps with no clicks. Kept in the store's
    meta table (src/store.py), so they live and are backed up with decisions."""

    def __init__(self, store):
        self.store = store

    @staticmethod
    def _key(columns) -> str:
        return f"intake_profile:{header_signature(columns)}"

    def get(self, columns) -> Optional[dict]:
        text = self.store.get_meta(self._key(columns))
        if not text:
            return None
        mapping = json.loads(text)
        used = [mapping.get(NAME, "")] + list(mapping.get(ADDRESS, [])) + ([mapping[ID]] if mapping.get(ID) else [])
        return mapping if all(c in columns for c in used) else None

    def save(self, columns, mapping: dict) -> None:
        self.store.set_meta(self._key(columns), json.dumps(mapping, sort_keys=True))


# --------------------------------------------------------------------------
# 4-5. Build the table
# --------------------------------------------------------------------------

@dataclass
class Intake:
    """A file read and located, before or after its mapping is applied."""

    source_name: str
    sheet: str
    header_row: int
    columns: list
    rows: list
    mapping: dict
    mapping_source: str  # "profile", "headers", or "" when nothing matched
    sheets: list = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return bool(self.mapping.get(NAME)) and bool(self.mapping.get(ADDRESS))


def read_upload(payload: bytes, source_name: str, profiles: Optional[MappingProfiles] = None,
                sheet: Optional[str] = None) -> Intake:
    sheets = raw_sheets(payload, source_name)
    if sheet is None:
        sheet = max(sheets, key=lambda s: (find_header(sheets[s])[1], -list(sheets).index(s)))
    rows = [list(r) for r in sheets[sheet]]
    while rows and not any(clean_cell(c) for c in rows[-1]):
        rows.pop()
    if not rows:
        raise IntakeError(f"{source_name} has no rows.")
    header, _ = find_header(rows)
    # Blank and footer rows come off the end only, and never past the header.
    while len(rows) > header + 1 and (not any(clean_cell(c) for c in rows[-1]) or _is_footer(rows[-1])):
        rows.pop()
    columns = _unique_headers(rows[header])
    width = len(columns)
    body = [(list(r) + [""] * width)[:width] for r in rows[header + 1:]]
    mapping, origin = None, ""
    if profiles is not None:
        mapping = profiles.get(columns)
        origin = "profile" if mapping else ""
    if mapping is None:
        mapping = auto_mapping(columns)
        origin = "headers" if mapping else ""
    return Intake(source_name, sheet, header, columns, body, mapping, origin, list(sheets))


def apply_mapping(intake: Intake, mapping: Optional[dict] = None) -> tuple[pd.DataFrame, dict]:
    """The complaints table and a report of what was read, cleaned and dropped."""
    mapping = mapping or intake.mapping
    if not mapping.get(NAME) or not mapping.get(ADDRESS):
        raise IntakeError("Choose the business-name column and at least one address column.")
    raw = pd.DataFrame(intake.rows, columns=intake.columns, dtype=str).fillna("")
    for column in raw.columns:
        raw[column] = raw[column].map(clean_cell)
    names = raw[mapping[NAME]].map(clean_value)
    address_parts = [raw[c].map(clean_value) for c in mapping[ADDRESS]]
    addresses = pd.Series([", ".join(p for p in parts if p) for parts in zip(*address_parts)],
                          index=raw.index, dtype=object) if address_parts else pd.Series("", index=raw.index)
    placeholders = int(sum(((raw[c] != "") & (raw[c].map(clean_value) == "")).sum()
                           for c in [mapping[NAME]] + list(mapping[ADDRESS])))

    keep = (names != "") | (addresses != "")
    out = raw[keep].copy()
    canonical = {NAME: names[keep], ADDRESS: addresses[keep]}
    if mapping.get(ID):
        canonical[ID] = out[mapping[ID]]
    for key, values in canonical.items():
        source = mapping[key]
        # A column already called entered_address that is not the address
        # being used is the file's own data: keep it under another name.
        if key in out.columns and source not in (key, [key]):
            out = out.rename(columns={key: f"{key} (original)"})
        out[key] = values
    out = out.reset_index(drop=True)
    ordered = [c for c in (ID, NAME, ADDRESS) if c in out.columns]
    out = out[ordered + [c for c in out.columns if c not in ordered]]

    ids = out[ID] if ID in out.columns else pd.Series(dtype=str)
    report = {
        "source": intake.source_name,
        "sheet": intake.sheet,
        "sheets": intake.sheets,
        "header_row": intake.header_row + 1,
        "mapping": mapping,
        "mapping_source": intake.mapping_source,
        "rows_read": len(raw),
        "rows_kept": len(out),
        "rows_dropped_blank": int((~keep).sum()),
        "placeholders_cleared": placeholders,
        "blank_ids": int((ids == "").sum()),
        "duplicate_ids": sorted(set(ids[(ids != "") & ids.duplicated(keep=False)])),
    }
    return out, report


def to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")
