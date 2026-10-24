"""Central configuration: thresholds and shared constants.

Threshold values were originally written as placeholders pending empirical
tuning against a labeled evaluation set.

CAUTION (verified 2026-07-26): every figure quoted in the comments below was
measured against an earlier ~2,000-row registry. The registry in
data/reference/dc_businesses.csv has since grown by roughly an order of
magnitude. Each block below has been corrected in place; the *values* have not
been changed. Do not trust a document-frequency claim in this file that is not
dated 2026-07-26 or later.

STATUS 2026-08-15: recalibration is **no longer a scheduled roadmap item**.
ROADMAP item 4 (recalibrate GENERIC_TOKEN_MIN_ROWS) was dropped together with
item 3 (rebuild the registry with rental housing). The measured margins are
wide (see GENERIC_TOKEN_MIN_ROWS below). Read "pending tuning" in the comments
that follow as "settled at this registry size", not as scheduled work. If the
registry is ever rebuilt, re-derive these from freshly measured document
frequencies rather than adjusting them by argument.

STATUS 2026-09-16: the registry WAS rebuilt, so the sentence above was
exercised rather than hypothetical. The 2026-09-16 BBL refresh took it from
18,048 rows to 19,053, and every marked figure below was re-derived against
the new file. Twelve of the twenty moved and are corrected in place with their
superseded values kept readable beside them.

None of the twelve changes a decision, and that is the reason no threshold
moved with them. The seven brand tokens that GENERIC_TOKEN_MIN_ROWS actually
adjudicates are unchanged at 2-7, against a floor of 15 and a generic
vocabulary that still starts at 178+; the two neighborhood tokens that earn
their list membership on frequency, SHAW and PETWORTH, sit at 11 and 4 and
stay far under the floor. The twelve that moved are the ones already generic
by a wide margin, where a few more rows change nothing, plus PETWORTH's move
from 3 to 4 well inside the floor. GENERIC_TOKEN_MIN_ROWS therefore stays at
15 on measurement, not on inertia. Twenty-eight OTHER tokens did cross the
floor on this rebuild (CAMPUS 13->22, MIDDLE 13->19, ISLAND, DAVIS, CORNER,
PLAZA and others), all in the became-generic direction; none is quoted here or
decides a documented case, but that count is the honest measure of how much a
5.6% registry growth moves an absolute frequency floor.

STATUS 2026-09-07: that last sentence is now enforced rather than requested.
tests/test_config_claims.py re-derives every figure marked `[df-claims]` below
from data/reference/dc_businesses.csv via token_document_frequency -- the same
call src/pipeline.py:149 makes -- and fails on any mismatch, so a registry
rebuild goes red here instead of leaving the comments quietly stale. Nine of
the twenty figures had drifted by the time that guard was written; each is
corrected in place below with its original value left readable.
"""

import os

# rapidfuzz match-score cutoffs (0-100 scale) for classify_match in clean_names.py
HIGH_SCORE_THRESHOLD = 92
MEDIUM_SCORE_THRESHOLD = 80

# Score gap below which the top two candidates are treated as a tie
# (e.g., multi-location franchise matches) rather than a confident pick.
TIE_SCORE_GAP = 3

# Opt-in trial of one ranked candidate list across storefronts and housing
# (src/unified_search.py). Set this environment variable to 1 to switch it on;
# unset, the pipeline's output is byte-identical to the storefront-only path.
# An environment variable, so the eval scripts, which a caller may not edit,
# can run with it on.
UNIFIED_SEARCH_ENV = "OAG_UNIFIED_SEARCH"

# Public demo deployment. Set this environment variable to 1 to run the
# reviewer app on synthetic complaints only: no file uploads, no outside
# services (the AI review, Foursquare and Salesforce all refuse in code, not
# merely for want of a key), and decisions kept in a per-session temporary
# directory instead of output/. Unset, nothing changes.
DEMO_MODE_ENV = "OAG_DEMO_MODE"


def demo_mode() -> bool:
    """True when OAG_DEMO_MODE is 1/true/yes/on. Read on each call, so a test
    can switch it with monkeypatch.setenv."""
    return os.environ.get(DEMO_MODE_ENV, "").strip().lower() in ("1", "true", "yes", "on")

DEFAULT_STATE = "DC"
DEFAULT_CITY = "Washington"

# Address-assisted disambiguation (src/disambiguate.py): used when name-only
# matching yields REVIEW/NO_MATCH, to see if the entered address narrows a
# colloquial or ambiguous name down to one specific reference location.
# Brand-level candidate filtering uses significant-token overlap (see
# _significant_tokens in disambiguate.py), not a score threshold, since
# ratio-based scoring breaks down when either side has extra words.
ADDRESS_MATCH_THRESHOLD = 80  # token_set_ratio cutoff on street-line text to call it a location match
ADDRESS_TIE_GAP = 5  # score gap below which two candidate locations are still considered a tie

# Generic-token detection (src/clean_names.py:is_generic_token). A word that
# shows up in many different reference businesses' names ("LLC", "GROUP",
# "CONSULTING") isn't evidence that two businesses are related — it's just
# common vocabulary. Derived from actual document frequency across
# reference_df rather than a hand-picked list, so it self-adjusts as the
# registry grows.
#
# Re-measured 2026-07-28 against the 18,048-row registry, after fixing
# normalize_name to split "/" (src/clean_names.py — "CVS/PHARMACY" was one
# fused token, inflating distinct-name counts for every slash-formatted
# trade name). The original "CVS 47" figure that justified raising this
# floor to 50 was an artifact of that bug, not real registry growth.
# Distinct names containing each token now:
# [df-claims]
#   CVS 4 · STARBUCKS 5 · SAFEWAY 3 · TARGET 6 · SUBWAY 7 · WALGREENS 2
#   MCDONALD 3
# [/df-claims]
# — all comfortably below 15, and the lowest genuinely-generic token
# (vocabulary like LLC/INC/GROUP/CONSULTING) sits at 178+, so there is wide
# margin either side of 15.
#
# RE-DERIVED 2026-09-07 against the same 18,048-row registry: all seven still
# hold exactly. These seven are the only figures in this file that decide
# anything — none is on DC_NEIGHBORHOOD_WORDS, COMMON_NONBRAND_WORDS or
# STATE_NAMES, so is_generic_token reaches the frequency floor for them
# (src/clean_names.py:339). Every other figure below is decided by list
# membership at :337 and never consults its count.
#
# RE-DERIVED AGAIN 2026-09-16 against the 19,053-row refreshed registry: all
# seven still hold exactly, unchanged. That is the measurement keeping
# GENERIC_TOKEN_MIN_ROWS at 15 through a registry rebuild — the seven figures
# that decide anything did not move at all, while twelve of the thirteen
# purely descriptive ones did. A brand token's document frequency counts
# distinct *names* carrying it, so it tracks how many separate businesses use
# the brand word, not how many storefronts the chain operates; 1,005 net new
# registry rows added no new company called CVS or Safeway.
# ROADMAP item 3 (including rental-housing rows) was reverted the same day
# it landed — see ROADMAP.md and EVAL_ARCHIVE.md scoreboard — so the "50, for the
# larger 57,000-row registry" calibration this floor briefly had no longer
# applies either; reverted to 15 alongside the registry. Item 3 was then
# DROPPED outright 2026-08-15, and with it ROADMAP item 4 (recalibrate this
# floor): this value is settled, not a placeholder awaiting tuning. Re-derive
# it whenever the registry is rebuilt.
#
# That re-derivation has now happened once. The 2026-09-16 BBL refresh took
# the registry from 18,048 rows to 19,053, and the floor was re-measured
# rather than assumed: the seven brand tokens it adjudicates are unchanged at
# 2-7 and the generic vocabulary still starts at 178+, so 15 continues to sit
# in a wide empty band. Kept at 15 on that measurement. Note for the next
# rebuild that this floor is an ABSOLUTE row count, so it tightens as the
# registry grows — 28 tokens crossed it on a 5.6% growth — and a larger
# refresh should re-derive it rather than expect it to hold again.
GENERIC_TOKEN_MIN_ROWS = 15

# DC neighborhood/place names are a second, distinct source of false brand
# signal that document frequency alone can't catch.
#
# STALE JUSTIFICATION (corrected 2026-07-26; figures re-derived 2026-09-07,
# and again 2026-09-16 against the refreshed registry). The original comment
# read: "'Georgetown' appears in only ~4 reference rows ... so it clears no
# reasonable frequency floor." On the 19,036-row registry the distinct-name
# counts are:
# [df-claims]
#   GEORGETOWN 94 · DUPONT 40 · WASHINGTON 300 · CAPITOL 128
#   SHAW 11 · PETWORTH 4
# [/df-claims]
# The first four are already generic by frequency alone, so the list is mostly
# redundant rather than wrong — it still earns its place on the genuinely rare
# ones (SHAW, PETWORTH), which do sit under the floor. Kept as-is — the
# recalibration that would have revisited it (ROADMAP item 4) was dropped
# 2026-08-15, so this list is settled at the current registry size.
#
# DRIFT CORRECTED 2026-09-07, original figures left readable. The 2026-07-26
# comment read GEORGETOWN 83, WASHINGTON 282, CAPITOL 128, SHAW 12; re-derived
# against the same 18,048-row registry they are 82 / 272 / 123 / 11. Nothing
# here changes side, and nothing here could: every token in this set is generic
# by *membership*, because is_generic_token (src/clean_names.py:337) returns
# True on this list before it ever reads a frequency. These counts justify the
# prose, not a decision.
#
# REFRESH DRIFT 2026-09-16, superseded figures left readable. Against the
# 18,048-row registry these read GEORGETOWN 82, DUPONT 37, WASHINGTON 272,
# CAPITOL 123, PETWORTH 3; against the 19,053-row refresh they are 94 / 40 /
# 301 / 128 / 4. SHAW alone is unmoved at 11. Nothing changes side here either
# — the four large ones were already generic by frequency and are more so now,
# and the two that matter on frequency (SHAW 11, PETWORTH 4) remain under the
# floor of 15 with room to spare.
#
# This is a complete, externally-defined list (DC's named
# neighborhoods), the same kind of systematic fix as the USPS state-name
# table in clean_addresses.py — not a per-incident patch. Multi-word names
# are stored as their constituent tokens, since matching operates token by
# token after normalize_name().split().
DC_NEIGHBORHOOD_WORDS = {
    "GEORGETOWN", "DUPONT", "ADAMS", "MORGAN", "WOODLEY", "PARK", "CLEVELAND",
    "FOGGY", "BOTTOM", "CAPITOL", "HILL", "NAVY", "YARD", "SHAW", "LOGAN",
    "CIRCLE", "COLUMBIA", "HEIGHTS", "PETWORTH", "BROOKLAND", "TAKOMA",
    "ANACOSTIA", "CONGRESS", "ECKINGTON", "TRINIDAD", "IVY", "CITY", "NOMA",
    "VERNON", "TRIANGLE", "CHINATOWN", "PENN", "QUARTER", "DOWNTOWN",
    "FOXHALL", "PALISADES", "GLOVER", "TENLEYTOWN", "FRIENDSHIP",
    "VAN", "NESS", "FOREST", "HILLS", "CHEVY", "CHASE", "BRIGHTWOOD",
    "MANOR", "SHEPHERD", "TOTTEN", "RIGGS", "MICHIGAN", "WOODRIDGE",
    "LANGDON", "KINGMAN", "ROSEDALE", "SOUTHWEST", "WATERFRONT",
    "BUZZARD", "POINT", "DUPONT", "DEANWOOD", "BENNING", "KENILWORTH",
    "MAYFAIR", "TERRACE", "LINCOLN", "BELLEVUE", "WASHINGTON",
}

# Common English nouns that show up incidentally in business names (e.g.
# "Street Work LLC") but describe no particular brand — same failure mode
# as neighborhood names, just not geographic. Kept short and deliberately
# generic-sounding rather than reactive to individual test failures.
#
# STALE JUSTIFICATION (corrected 2026-07-26; figures re-derived 2026-09-07,
# and again 2026-09-16 against the refreshed registry). The original comment
# claimed "~9 rows for STREET in the real registry, comfortably under
# GENERIC_TOKEN_MIN_ROWS". Measured document frequency for this whole list:
# [df-claims]
#   STREET 191 · HOME 139 · HOUSE 109 · AVENUE 52 · WORKS 36 · PLACE 37
#   WORK 12
# [/df-claims]
#   -> the first six are already generic by frequency; the list adds nothing
#      for those
#   -> WORK sits under the floor; on frequency alone it is the only entry
#      still doing work
# Kept as-is. ROADMAP item 4, which would have revisited this, was dropped
# 2026-08-15 — settled at the current registry size, not pending.
#
# DRIFT CORRECTED 2026-09-07, original figures left readable. The 2026-07-26
# comment read STREET 199, HOME 132, HOUSE 106, WORKS 38, WORK 13; re-derived
# they are 190 / 128 / 105 / 36 / 11. AVENUE and PLACE are unmoved. No entry
# changes side — WORK was under 15 before and after — and as with the
# neighborhood list none of these counts is consulted anyway: membership here
# makes is_generic_token return True at src/clean_names.py:337 regardless.
#
# REFRESH DRIFT 2026-09-16, superseded figures left readable. Against the
# 18,048-row registry these read STREET 190, HOME 128, HOUSE 105, AVENUE 48,
# WORKS 36, PLACE 33, WORK 11; against the 19,053-row refresh they are 193 /
# 138 / 109 / 52 / 37 / 37 / 12. Every entry moved this time, WORK included,
# and still no entry changes side: WORK goes 11 -> 12 and remains under the
# floor of 15, so the one entry that earns its place on frequency continues to.
#
# REFRESH DRIFT 2026-10-06, superseded figures left readable. The live DSLBD
# list (19,036 rows) moves STREET 193 -> 191, HOME 138 -> 139, WORKS 37 -> 36
# and, in the neighborhood block, WASHINGTON 301 -> 300. No entry changes side.
# Financial-services vocabulary: a declared category, like the rental words
# below, and not a tuned threshold (owner approved 2026-10-18, REAL_DATA_FIX_SCOPE
# group 7, option B). The registry holds storefront licences, so these words are
# rare in it, and the CFPB complaint names (credit bureaus, lenders, collectors)
# used them as "known brand" evidence: 686 of 1,004 names reached REVIEW on a
# word like CREDIT or BANK alone. A word on this list names an industry, never
# a business. MEASURED on 2026-10-18: Tier A 200/200 with 0 rows moved; CFPB
# REVIEW rows with no suggestion fell and NO_MATCH rose (scoreboard row 151).
# Left out on purpose, because storefront brands use them: CARD, CASH, MONEY, TITLE.
FINANCIAL_SERVICES_WORDS = frozenset({
    "CREDIT", "CREDITORS", "MORTGAGE", "MORTGAGES", "BANK", "BANKING", "FINANCE",
    "FINANCIAL", "COLLECTION", "COLLECTIONS", "PORTFOLIO", "BUREAU", "LOAN",
    "LOANS", "LENDING", "LENDER", "LENDERS", "ASSET", "ASSETS", "DEBT", "FUNDING",
    "ACQUISITION", "ACQUISITIONS", "RESOLUTION", "RECOVERY", "SERVICING",
    "SETTLEMENT", "SETTLEMENTS", "REPORTING", "RECEIVABLES", "BROKERAGE",
    "PAYDAY",
})

COMMON_NONBRAND_WORDS = {
    "STREET", "AVENUE", "PLACE", "WORK", "WORKS", "HOME", "HOUSE",
} | FINANCIAL_SERVICES_WORDS

# Residential-rental-premises vocabulary: the pipeline's side of the registry's
# scope boundary.
#
# `scripts/build_reference_from_bbl.py` drops every BBL row whose
# LICENSESUBTYPE is `Housing: Residential` or `Housing: Transient` — 36,999 of
# them — because DC requires a Business License to rent out residential units
# and those are not consumer storefronts. ROADMAP item 3 tried reinstating them
# and was reverted the same day, then dropped outright 2026-08-15, so this is a
# settled scope decision (see data/reference/SOURCE.md).
#
# The consequence, which the pipeline held no representation of until scoreboard
# row 27: a residential rental complaint is absent from the registry *because
# the registry excludes the category*, and from inside the matcher that is
# indistinguishable from a real storefront the fuzzy scorer merely buried. This
# set is the missing representation — the pipeline-side mirror of that build-side
# EXCLUDED_SUBTYPES filter, and the same kind of object: a declared category
# boundary, not a tuned threshold.
#
# DECLARED, NOT DERIVED — and the attempt to derive it is recorded so it is not
# retried. Document frequency over the 36,999 excluded rows (same distinct,
# numeric-stripped basis as token_document_frequency) ranks the category words
# far *below* landlord personal names, because the excluded population is
# overwhelmingly individuals and revocable trusts:
#   MICHAEL 267 · CHRISTOPHER 150 · JAMES 153 · TRUST 515 · REVOCABLE 178
#   APARTMENTS 148 · RENTAL 116 · RENTALS 83 · HOUSING 62 · RESIDENTIAL 34
# Any excluded-vs-included frequency ratio that reaches APARTMENTS also admits
# ~1,000 first-name tokens, so a NO_MATCH net keyed on it would fire on any
# complaint naming a person. This is the same shape of failure that refused
# route (a) in scoreboard row 26, in a different population.
#
# Two deliberate omissions, each measured:
# - RENTAL/RENTALS/LEASING are NOT triggers. They are ambiguous about what is
#   being rented — the registry holds `Rita's Car Rentals`, `Reys Party
#   Rentals`, `876 Events and Rentals LLC`, `Ticket City Car Rentals`,
#   `T-MOBILE LEASING` (7 rows). Every target row carries a residential-premises
#   word independently, so nothing is lost by leaving these out.
# - HOUSING is NOT a trigger. It names an *industry*, and the registry holds 17+
#   real registered housing organisations under it (`JUBILEE HOUSING`,
#   `TRANSITIONAL HOUSING CORPORATION`, `NATIONAL FAIR HOUSING ALLIANCE INC.`,
#   `HOUSING COUNSELING SERVICES INC`).
RESIDENTIAL_RENTAL_WORDS = {
    "APARTMENT", "APARTMENTS", "RESIDENTIAL",
    "TENANT", "TENANTS", "LANDLORD",
    "SUBLET", "SUBLEASE",
}
