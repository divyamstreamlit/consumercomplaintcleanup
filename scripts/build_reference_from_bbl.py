"""Build B##### reference rows from DC's Basic Business License (BBL) export.

Usage:
    .venv/bin/python scripts/build_reference_from_bbl.py --input data/raw/DC_Basic_Business_Licenses.csv
        (dry run: prints diagnostics and writes the proposed registry to
        data/reference/dc_businesses_proposed.csv for review)

    .venv/bin/python scripts/build_reference_from_bbl.py --input data/raw/DC_Basic_Business_Licenses.csv --write
        (overwrites data/reference/dc_businesses.csv after the same checks)

What this does, and why (see data/reference/SOURCE.md for the full narrative):
- Filters ~268K raw BBL records down to real, currently-operating DC
  storefronts: LICENSESTATUS=Active, LICENSETYPE=Business License (excludes
  individual/personal licenses), BUSINESSACTIVITY classified as storefront
  by scripts.bbl_activity (DC requires a Business License to rent out residential
  units — those aren't consumer storefronts; the July subtype calibration
  contains 36,999 housing licences), and a premise address that parses with state == DC.

  CORRECTED 2026-09-14: this list read "PREMISEINDC=Y (premise actually in DC,
  not just a DC-licensed business with an out-of-district location)" for the
  life of the file. That filter does not exist and never did — see the comment
  at `load_bbl_storefronts` below, which explains at length why PREMISEINDC is
  deliberately NOT used (it reads N on real DC storefronts, the Google Store
  Georgetown record among them). `data/reference/SOURCE.md` had it right; this
  docstring contradicted both the code beneath it and that file. The
  out-of-district exclusion is real, but it is `parse_premise_address`'s
  `state.upper() != "DC"` test that performs it.

- The funnel, MEASURED 2026-09-14 on the 2026-07-22 snapshot, because "why is
  the registry 18,048 rows and not 68,205?" is the first question anyone asks
  of it:

      268,400  raw BBL records
       70,788  LICENSESTATUS = Active
       68,205  + LICENSETYPE = Business License
       31,206  - Housing: Residential (31,820) and Transient (5,179)
       31,054  - no usable name in ENTITYTRADENAME or ENTITYNAME (152)
       20,294  - premise address not in DC or unreadable (10,760)
       17,052  - duplicate name+premise: renewals, several licences per store (3,242)
       16,080  - near-duplicates of an existing DSLBD D##### row (972)  = B rows

  The 10,760 dropped at the address step are 96.7% genuinely out-of-district
  premises (10,407); only 353 are lost to unreadable source data (250 zips
  that are not a readable 5-digit code, 103 addresses with fewer than four
  comma-separated parts). Nothing DC-shaped is being silently discarded.
  ROADMAP item 3 tried including these 2026-07-28 and reverted the same day
  — see `ROADMAP.md` and `EVAL_ARCHIVE.md` scoreboard block 3/4 — the ~3x larger,
  more heterogeneous registry it produced degraded WRatio candidate ranking
  across the board (e.g. "Target on 14th" no longer ranking Target in its
  top 3), not just on housing-shaped queries. **Item 3 was dropped outright
  2026-08-15**: this exclusion is now a settled scope decision, not a
  temporary filter awaiting reinclusion. Removing it is a scope change that
  needs the project owner, and would need the candidate-ranking problem above
  solved first.
- Prefers ENTITYTRADENAME (the consumer-facing DBA name) over ENTITYNAME
  (the legal name, which has confirmed typo variants like "STARBUCK
  CORPORATION" vs "STARBUCKS CORPORATION" in the raw data).
- Parses PREMISEADDRESS ("3235 M ST NW, Washington, DC, 20007", sometimes
  with an extra unit segment) by taking the last 3 comma-separated fields as
  city/state/zip and everything before that as the street line — a
  dedicated splitter rather than routing through src.clean_addresses.
  parse_address()/usaddress.tag(), since that function's contract is
  single free-text input, not this pre-structured comma format.
- Skips any BBL row that's a near-duplicate (same normalized name AND
  street+number) of an existing D##### DSLBD row, so a business doesn't
  end up listed twice — the existing D##### row is left untouched.
- Retires all E0xx synthetic chain rows and the manually-added C00001
  (Clyde's) once real BBL equivalents are found, replacing them with
  B##### rows.
- Prints a token_document_frequency collision-risk diagnostic (reusing
  src.clean_names.token_document_frequency / is_generic_token) over the
  proposed merged registry, so a human can review whether any known brand
  token got pushed toward GENERIC_TOKEN_MIN_ROWS before committing.
"""

import argparse
import re
import sys

import pandas as pd

sys.path.insert(0, ".")

from src.clean_addresses import (
    abbreviate_directional,
    abbreviate_street_type,
    canonicalize_street_name,
    normalize_whitespace_punctuation,
    parse_address,
)
from src.clean_names import is_generic_token, normalize_name, token_document_frequency
from src.entity_ids import licence_entity_ids
from scripts.bbl_activity import DEFAULT_STATUSES, active_business_lanes

REFERENCE_PATH = "data/reference/dc_businesses.csv"
PROPOSED_PATH = "data/reference/dc_businesses_proposed.csv"

# Historical July calibration truth only; production uses BUSINESSACTIVITY.
EXCLUDED_SUBTYPES = {"Housing: Residential", "Housing: Transient"}

# Anchored, and punctuation-tolerant.  The previous `^\d{5}` was matched with
# `.match`, so it did not merely tolerate trailing text -- it truncated:
# `3728 FRANKLIN D ROOSEVELT PL NE, WASHINGTON, DC, 200019` was read as zip
# `20001`, a guess, which the function's own docstring says it does not make.
# This is now the rule `scripts/build_residential_reference.py:74` already
# uses, so both definitions read a BBL zip the same way: `[\s.,-]*` admits
# trailing punctuation (`20036-`, of which the storefront slice has 30) and
# never a digit, so a 6-digit zip is dropped rather than guessed at.
# Dropping is right *for the parser* even though the true zip is now known to
# be `20019`: the export's other ten Franklin D Roosevelt Pl NE addresses all
# read `20019`, so `200019` is an inserted digit and the old rule took the
# wrong five.  That is a fact about the block, not about the string this
# function is handed, so it belongs in the registry (corrected there 2026-09-05,
# scoreboard row 58) and not in this rule.
# MEASURED 2026-09-05 over the 31,054-row storefront slice: 28 distinct
# strings parse differently under the two rules, 27 of them non-DC addresses
# (India, Colombia, MD, FL, IL) that the `state != "DC"` check already drops,
# leaving exactly one row -- the Franklin D Roosevelt Pl one above.  See
# docs/tasks/TASK_PARSE1_premise_address_divergence.md.
_ZIP_RE = re.compile(r"^(\d{5})(?:-\d{4})?[\s.,-]*$")

# BBL writes a missing address component as a placeholder string.  This filter
# used to be applied to the street parts only, so
# `1413 Morris RD SE, NONE, DC, 20020` was emitted with a city of "NONE" -- a
# placeholder stored as data.  Routing `city` through it too closed that
# (2026-09-05, scoreboard row 56).
#
# The membership is deliberately identical to `_MISSING_VALUES` at
# `scripts/build_residential_reference.py:75`, so the two `parse_premise_address`
# definitions blank the same tokens.  Widened to match 2026-09-05, scoreboard
# row 59; it used to be `{"NONE"}` alone, which stored an `N/A` unit part in an
# address line where residential dropped it -- the same defect row 56 closed for
# the city slot, one slot over.
#
# MEASURED 2026-09-05, narrow set vs this one, over all 268,400 raw rows /
# 163,623 distinct PREMISEADDRESS strings:
#   * 6 distinct strings parse differently, every one of them an `N/A` unit part
#     kept in the street line (`7944 WEST BEACH DR NW N/A`);
#   * the 6 raw rows carrying them are Cancelled, Closed, or Referred to
#     Enforcement, so 0 reach this builder's slice and 0 reach the residential
#     one, and the shipped 18,048-row registry holds 0 `N/A` address lines;
#   * the built product does not move: 18,048 rows either way, byte-identical,
#     every build stat equal.  Latent, not live -- pinned by a test so a refresh
#     cannot surface it.
#
# Correcting the note this replaces: it said the Morris Rd string is the only
# one in the export where a placeholder reaches the city slot.  That was true of
# `{"NONE"}` and is false of this set -- `NA` reaches the city slot in 3 more
# strings (`2103 WILLOWTREE LN, NA, MD, 20748` and two Philippines addresses),
# all non-DC and already dropped by the `state != "DC"` check below.  See
# docs/tasks/TASK_PARSE1_premise_address_divergence.md.
_PLACEHOLDER_PARTS = {"", "*", "-", "N/A", "NA", "NONE", "NULL", "NAN"}

# Stripped when building a dedup key so "Annie's Hardware, LLC" (DSLBD) and
# "ANNIE'S HARDWARE" (BBL) are recognized as the same business — these are
# near-universal legal-entity suffixes, not part of a business's identity.
_LEGAL_SUFFIX_TOKENS = {"LLC", "INC", "CORP", "CORPORATION", "CO", "LTD", "PLLC", "LP", "LLP", "THE"}


def _name_dedup_key(name: str) -> str:
    tokens = [t for t in normalize_name(name).split() if t not in _LEGAL_SUFFIX_TOKENS]
    return " ".join(tokens)


def _address_dedup_key(address_line1: str) -> str:
    """Canonicalized (number, street name, street type, directional) tuple.

    Reuses the same address-normalization functions applied at match time
    (src.clean_addresses) so "3405 8TH STREET NE" and "3405 8TH ST NE"
    dedup-match, while genuinely different addresses (different quadrant,
    different number) don't get incorrectly merged.

    The key is upper-cased: DC publishes "1919 11th ST NW" and "1919 11TH
    STREET NW" for one storefront, and a case-kept key let the BBL copy of a
    DSLBD row escape the near-duplicate check. MEASURED 2026-09-24: this
    drops 47 more BBL rows as DSLBD duplicates. 21 of them are source rows in
    approved_entity_group_mapping.csv, where reviewers had merged by hand what
    the case-kept key missed; the mapping loader skips such an entry on its
    own rather than disabling the table (src/entity_group_mapping.py).
    """
    parsed = parse_address(address_line1)
    if "StreetName" not in parsed:
        return normalize_name(address_line1)
    return " ".join(
        [
            parsed.get("AddressNumber", ""),
            canonicalize_street_name(parsed.get("StreetName", "")),
            abbreviate_street_type(parsed.get("StreetNamePostType", "")),
            abbreviate_directional(parsed.get("StreetNamePostDirectional", "")),
        ]
    ).strip().upper()


def print_merge_control_report(merged: pd.DataFrame) -> None:
    """Validate the merge-control table against this build, entry by entry.

    An active entry the build no longer supports is listed here so it is
    re-pointed (scripts/repoint_merge_controls.py) before the build ships;
    the loader would otherwise skip it at match time.
    """
    from src.entity_group_mapping import DEFAULT_MAPPING_PATH, read_table, validate_entries

    try:
        checked = validate_entries(read_table(DEFAULT_MAPPING_PATH), merged["entity_id"])
    except ValueError as exc:
        print(f"\nMerge-control table unreadable: {exc}")
        return
    active = checked[checked["status"].eq("active")]
    failing = active[active["problem"].ne("")]
    print(f"\nMerge-control table: {len(active)} active entries, {len(failing)} unsupported by this build")
    for row in failing.itertuples(index=False):
        print(f"  {row.source_entity_id} -> {row.canonical_entity_id}: {row.problem}")
    if len(failing):
        print("  Re-point them: scripts/repoint_merge_controls.py --old-reference <current> --new-reference <this build>")


def parse_premise_address(raw: str):
    """Split a BBL PREMISEADDRESS string into (street_line, city, state, zip).

    Returns None if the address doesn't have enough comma-separated parts,
    the trailing zip isn't a valid 5-digit code (with optional +4 and trailing
    punctuation), or the city is a placeholder — those rows are dropped rather
    than guessed at.  A longer run of digits is not a zip with something after
    it; it is unreadable, and truncating it to its first five is the guess this
    docstring rules out.
    """
    if not isinstance(raw, str):
        return None
    parts = [p.strip() for p in raw.split(",")]
    # September appends this country token after the existing ZIP component.
    if parts[-1].upper() == "USA":
        parts.pop()
    if len(parts) < 4:
        return None
    zip_match = _ZIP_RE.fullmatch(parts[-1])
    if not zip_match:
        return None
    zip_code = zip_match.group(1)
    state = parts[-2]
    city = "" if parts[-3].upper() in _PLACEHOLDER_PARTS else parts[-3]
    street_parts = [p for p in parts[:-3] if p and p.upper() not in _PLACEHOLDER_PARTS]
    street_line = ", ".join(street_parts)
    street_line = normalize_whitespace_punctuation(street_line)
    if not street_line or not city or state.upper() != "DC":
        return None
    return street_line, city, "DC", zip_code


def load_bbl_storefronts(path: str, *, statuses=DEFAULT_STATUSES) -> pd.DataFrame:
    df = pd.read_csv(path, low_memory=False)
    if "CUSTOMERNUMBER" not in df.columns:
        raise ValueError(f"{path}: no CUSTOMERNUMBER column; BBL entity ids are licence numbers")
    # Deliberately not filtering on PREMISEINDC: spot-checking found it's
    # wrong for at least some real DC storefronts (the actual Google Store
    # Georgetown record has PREMISEINDC=N despite PREMISEADDRESS clearly
    # reading "..., Washington, DC, 20007"). parse_premise_address()'s own
    # state=='DC' check below is a more reliable DC-location filter, since
    # it validates the address text directly rather than trusting a flag
    # confirmed inconsistent on real rows we care about.
    filtered = df[active_business_lanes(df, statuses).eq("storefront")].copy()

    filtered["registered_name"] = filtered["ENTITYTRADENAME"].fillna(filtered["ENTITYNAME"])
    filtered = filtered[filtered["registered_name"].notna()]

    parsed = filtered["PREMISEADDRESS"].apply(parse_premise_address)
    filtered = filtered[parsed.notna()].copy()
    parsed = parsed[parsed.notna()]
    filtered["address_line1"] = [p[0] for p in parsed]
    filtered["city"] = [p[1] for p in parsed]
    filtered["state"] = [p[2] for p in parsed]
    filtered["zip"] = [p[3] for p in parsed]
    # Descriptive licensed activity, not a canonical industry or primary activity.
    # Present in both snapshots; CATEGORYSERVICETYPE is broader and September-only.
    # Deduplication below keeps the lowest licence and its activity together.
    filtered["business_type"] = filtered["BUSINESSACTIVITY"]

    # Drop duplicates within BBL itself (e.g. renewal records, or multiple
    # license records for the same physical store — "CVS #2104" and
    # "CVS/PHARMACY #2104" at the identical address).
    filtered["_dedupe_key"] = (
        filtered["registered_name"].apply(_name_dedup_key) + "|" + filtered["address_line1"].apply(_address_dedup_key)
    )
    # The lowest licence number represents each group, for its id and for its
    # displayed name and activity. Until 2026-09-24 the first row in file
    # order won, and the publisher reorders rows between refreshes: Maketto's
    # Restaurant and Caterers licences swapped places overnight, so the row's
    # name, activity and id all changed while the business did not.
    filtered["CUSTOMERNUMBER"] = filtered["CUSTOMERNUMBER"].astype(str).str.strip()
    filtered["_licence_sort"] = pd.to_numeric(filtered["CUSTOMERNUMBER"], errors="coerce")
    filtered = filtered.sort_values(["_licence_sort", "CUSTOMERNUMBER"], kind="stable", na_position="last")
    filtered = filtered.drop_duplicates(subset="_dedupe_key")

    return filtered[["registered_name", "address_line1", "city", "state", "zip", "business_type",
                     "CUSTOMERNUMBER", "_dedupe_key"]]


def build_reference(bbl_path: str, *, replace_bbl: bool = False,
                    statuses=DEFAULT_STATUSES) -> tuple[pd.DataFrame, dict]:
    current = pd.read_csv(REFERENCE_PATH, dtype={"zip": str})
    bbl = load_bbl_storefronts(bbl_path, statuses=statuses)

    stats = {"bbl_raw_storefronts": len(bbl)}

    # Retire E0xx synthetic chain rows and C00001 (Clyde's) — BBL supersedes them.
    kept = current[~current["entity_id"].str.match(r"^(E\d+|C00001)$")].copy()
    stats["dropped_e0xx_and_c00001"] = len(current) - len(kept)

    if replace_bbl:
        old_b = kept["entity_id"].str.startswith("B")
        stats["replaced_b_rows"] = int(old_b.sum())
        kept = kept[~old_b].copy()

    d_rows = kept[kept["entity_id"].str.startswith("D")]
    d_keys = set(
        d_rows["registered_name"].apply(_name_dedup_key) + "|" + d_rows["address_line1"].apply(_address_dedup_key)
    )
    # BUG (found 2026-09-05): this used to dedupe incoming BBL rows against
    # d_keys only, never against the B##### rows already merged in on a prior
    # run. Because entity_id is content-derived (src/entity_ids.py), a re-run
    # doesn't renumber anything -- it just re-adds every storefront already
    # added, as an exact clone sharing the earlier row's id. MEASURED against
    # the real 2026-07-28 registry + BBL export before this fix:
    # final_row_count 34,125, distinct entity_id 18,048, 16,077 exact full-row
    # duplicates. Also dedupe against the B rows already in `kept` so a second
    # run is idempotent; keep this skip count separate from
    # skipped_dslbd_duplicates (see stats["skipped_existing_b_duplicates"]
    # below) and don't double-count a row that matches both.
    b_rows = kept[kept["entity_id"].str.startswith("B")]
    b_keys = set(
        b_rows["registered_name"].apply(_name_dedup_key) + "|" + b_rows["address_line1"].apply(_address_dedup_key)
    )
    is_dslbd_dup = bbl["_dedupe_key"].isin(d_keys)
    is_existing_b_dup = bbl["_dedupe_key"].isin(b_keys) & ~is_dslbd_dup
    bbl_new = bbl[~(is_dslbd_dup | is_existing_b_dup)]
    stats["skipped_dslbd_duplicates"] = int(is_dslbd_dup.sum())
    stats["skipped_existing_b_duplicates"] = int(is_existing_b_dup.sum())

    bbl_new = bbl_new.reset_index(drop=True)
    # Keyed on DC's licence number, not row content and not position: adding
    # rows must not renumber existing ones, and a relisted name or reformatted
    # address must not re-key a business. See src/entity_ids.py.
    ids = licence_entity_ids(bbl_new)
    bbl_new = bbl_new.drop(columns=["_dedupe_key", "CUSTOMERNUMBER"])
    bbl_new.insert(0, "entity_id", ids)
    stats["new_b_rows"] = len(bbl_new)

    merged = pd.concat([kept, bbl_new], ignore_index=True)
    stats["final_row_count"] = len(merged)
    return merged, stats


def print_collision_diagnostic(reference_df: pd.DataFrame, watch_tokens=None):
    watch_tokens = watch_tokens or ["STARBUCKS", "CVS", "WALGREENS", "GOOGLE", "TARGET", "7", "11"]
    doc_freq = token_document_frequency(reference_df)
    print("\nCollision-risk diagnostic (token -> distinct-name frequency -> generic?):")
    for tok in watch_tokens:
        freq = doc_freq.get(tok, 0)
        print(f"  {tok:12s} freq={freq:4d}  generic={is_generic_token(tok, doc_freq)}")

    top = sorted(doc_freq.items(), key=lambda kv: -kv[1])[:15]
    print("\nTop 15 most frequent tokens overall:")
    for tok, freq in top:
        print(f"  {freq:5d}  {tok}")


def main():
    parser = argparse.ArgumentParser(description="Build B##### reference rows from DC's BBL export.")
    parser.add_argument("--input", required=True, help="Path to the downloaded BBL CSV")
    parser.add_argument("--write", action="store_true", help="Overwrite the live reference file")
    parser.add_argument("--replace-bbl", action="store_true",
                        help="Replace the BBL slice from this snapshot instead of adding to it")
    parser.add_argument("--statuses", default=",".join(DEFAULT_STATUSES),
                        help="Comma-separated LICENSESTATUS values to admit. Anything other "
                             "than the default 'Active' builds a probe registry and cannot "
                             "be written to the live reference file.")
    parser.add_argument("--output", help="Write the built registry here instead of the "
                                         "default proposed path. Required with --statuses.")
    parser.add_argument("--allow-widened-write", action="store_true",
                        help="Permit --write with a widened --statuses. Owner decision "
                             "2026-09-17: expired licences are shipped deliberately, at a "
                             "measured accuracy cost. Never set this to make a build pass.")
    args = parser.parse_args()

    statuses = tuple(s.strip() for s in args.statuses.split(",") if s.strip())
    widened = frozenset(statuses) != frozenset(DEFAULT_STATUSES)
    if widened and args.write and not args.allow_widened_write:
        parser.error("--write refuses a widened --statuses. A probe registry is a "
                     "measurement, not the shipped file; pass --output instead, or "
                     "--allow-widened-write if widening is a deliberate owner decision.")
    if widened and not args.output and not args.write:
        parser.error("--statuses requires --output, so a probe never lands on the "
                     "default proposed path.")

    merged, stats = build_reference(args.input, replace_bbl=args.replace_bbl, statuses=statuses)

    print("Build summary:")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    print_collision_diagnostic(merged)
    print_merge_control_report(merged)

    out_path = args.output or (REFERENCE_PATH if args.write else PROPOSED_PATH)
    merged.to_csv(out_path, index=False)
    print(f"\nWrote {len(merged)} rows to {out_path}")
    if not args.write:
        print("Dry run — re-run with --write to overwrite the live reference file.")


if __name__ == "__main__":
    main()
