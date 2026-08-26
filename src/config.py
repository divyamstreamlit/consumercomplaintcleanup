"""Central configuration: thresholds and shared constants.

Threshold values were originally written as placeholders pending empirical
tuning against a labeled evaluation set.

CAUTION (verified 2026-07-26): every figure quoted in the comments below was
measured against an earlier ~2,000-row registry. The registry in
data/reference/dc_businesses.csv now holds 18,048 rows and the counts have
moved by roughly an order of magnitude. Each block below has been corrected
in place; the *values* have not been changed. Do not trust a
document-frequency claim in this file that is not dated 2026-07-26 or later.

STATUS 2026-08-15: recalibration is **no longer a scheduled roadmap item**.
ROADMAP item 4 (recalibrate GENERIC_TOKEN_MIN_ROWS) was dropped together with
item 3 (rebuild the registry with rental housing) — the registry is staying at
18,048 rows, and the measured margins at that size are wide (see
GENERIC_TOKEN_MIN_ROWS below). Read "pending tuning" in the comments that
follow as "settled at this registry size", not as scheduled work. If the
registry is ever rebuilt, re-derive these from freshly measured document
frequencies rather than adjusting them by argument.
"""

# rapidfuzz match-score cutoffs (0-100 scale) for classify_match in clean_names.py
HIGH_SCORE_THRESHOLD = 92
MEDIUM_SCORE_THRESHOLD = 80

# Score gap below which the top two candidates are treated as a tie
# (e.g., multi-location franchise matches) rather than a confident pick.
TIE_SCORE_GAP = 3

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
# Distinct names containing each token now: CVS 4, STARBUCKS 5, SAFEWAY 3,
# TARGET 6, SUBWAY 7, WALGREENS 2, MCDONALD 3 — all comfortably below 15,
# and the lowest genuinely-generic token (vocabulary like LLC/INC/GROUP/
# CONSULTING) sits at 178+, so there is wide margin either side of 15.
# ROADMAP item 3 (including rental-housing rows) was reverted the same day
# it landed — see ROADMAP.md and EVAL.md scoreboard — so the "50, for the
# larger 57,000-row registry" calibration this floor briefly had no longer
# applies either; reverted to 15 alongside the registry. Item 3 was then
# DROPPED outright 2026-08-15, and with it ROADMAP item 4 (recalibrate this
# floor): no registry-size change is coming, so this value is settled, not
# a placeholder awaiting tuning. Re-derive it only if the registry is rebuilt.
GENERIC_TOKEN_MIN_ROWS = 15

# DC neighborhood/place names are a second, distinct source of false brand
# signal that document frequency alone can't catch.
#
# STALE JUSTIFICATION (corrected 2026-07-26). The original comment read:
# "'Georgetown' appears in only ~4 reference rows ... so it clears no
# reasonable frequency floor." On the 18,048-row registry GEORGETOWN appears
# in 83 distinct names and is already generic by frequency alone, as are
# DUPONT 37, WASHINGTON 282, CAPITOL 128. The list is now mostly redundant
# rather than wrong — it still earns its place on the genuinely rare ones
# (SHAW 12, PETWORTH 3), which do sit under the floor. Kept as-is — the
# recalibration that would have revisited it (ROADMAP item 4) was dropped
# 2026-08-15, so this list is settled at the current registry size.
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
# STALE JUSTIFICATION (corrected 2026-07-26). The original comment claimed
# "~9 rows for STREET in the real registry, comfortably under
# GENERIC_TOKEN_MIN_ROWS". STREET appears in 199 distinct names. Measured
# document frequency for this whole list:
#   STREET 199 · HOME 132 · HOUSE 106 · AVENUE 48 · WORKS 38 · PLACE 33
#   -> already generic by frequency; the list adds nothing for these
#   WORK 13 -> under the floor; this is the only entry still doing work
# Kept as-is. ROADMAP item 4, which would have revisited this, was dropped
# 2026-08-15 — settled at the current registry size, not pending.
COMMON_NONBRAND_WORDS = {
    "STREET", "AVENUE", "PLACE", "WORK", "WORKS", "HOME", "HOUSE",
}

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
