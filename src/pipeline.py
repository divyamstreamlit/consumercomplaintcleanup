"""CLI orchestrator: reads a raw complaints CSV, adds standardized-suggestion
columns, and writes the result to an output CSV.

This version wires the deterministic rules/fuzzy-match layer
(clean_names.py + clean_addresses.py) plus an address-assisted
disambiguation pass (disambiguate.py) for rows the name-only match leaves at
REVIEW/NO_MATCH. Two optional, strictly-additive fallbacks then run over
whatever is still unresolved, cheapest first: enhance_with_embeddings()
(local semantic search, free) and enhance_with_api() (Foursquare, metered).
Both are off unless explicitly enabled, and both cap their results at MEDIUM.
Never mutates the original entered_business_name/entered_address columns.

At ~2,000 reference entries, the name-only fuzzy scorer can occasionally
rank a coincidental partial-word match above the actual intended business
(e.g. "Starbucks on Eye Street" scoring higher against a real "Street Work
LLC" than against "Starbucks Coffee", because "Street" is a large chunk of
the short candidate name). Rather than chase that with more scoring
heuristics, every row's runner-up name candidates are surfaced in the output
(alt_name_2/3, alt_score_2/3) so a human reviewer can catch a wrong top pick
by seeing the right answer sitting right there as an alternate.
"""

import argparse
import functools
import hashlib
import os
import subprocess
import uuid
from collections import defaultdict
from typing import Optional

import pandas as pd

from src.aliases import expand_business_alias
from src.clustering import cluster_records
from src.confidence_policy import apply_ceilings
from src.clean_addresses import (
    is_out_of_district,
    names_no_street,
    names_street_without_number,
    parse_address,
    standardize_address,
)
from src.clean_names import (
    build_name_choices,
    classify_match,
    fuzzy_match,
    names_multiple_businesses,
    names_non_business_content,
    names_residential_rental,
    normalize_name,
    token_document_frequency,
    token_name_index,
)
from src.disambiguate import (
    _is_exact_name_identity,
    address_consistency_check,
    build_address_index,
    build_exact_token_entity_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    build_street_suffix_index,
    conflicts_with_entered_address,
    disambiguate_by_address,
    find_colocated_businesses,
    find_stronger_assignment_challenger,
    lacks_distinctive_name_evidence,
    references_known_brand,
)
from src.brand_merge_decisions import (
    DEFAULT_DECISIONS_PATH as DEFAULT_BRAND_MERGE_DECISIONS_PATH,
    load_merge_decisions,
)
from src.entity_group_mapping import DEFAULT_MAPPING_PATH, load_approved_mapping
from src.suggestions import suggest_for_row

NUM_ALTERNATES = 3  # top pick + this many runner-ups shown in the output
MAX_ADDRESS_LEADS = 6  # cap co-located businesses listed for one address (busy office towers)
# Display-only reviewer suggestions (src/suggestions.py): a separate constant
# from NUM_ALTERNATES on purpose -- alt_* is name-only fuzzy runner-ups, sugg_*
# is address-ranked brand-family branches, and the two have no reason to move
# together just because they currently share a value.
NUM_SUGGESTIONS = 3
_SUGGESTION_FIELDS = ("entity_id", "name", "address", "reason", "rank_evidence")


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@functools.lru_cache(maxsize=1)
def pipeline_version() -> str:
    """Short git commit SHA this process is running, memoized once per process.

    Identifies the code that produced a run's suggestions
    (`docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md` §3/§2.8) without a
    manually-bumped version constant that a session could forget to move.
    Falls back to "unknown" outside a git checkout -- a packaged deploy with
    no `.git` directory, or `git` missing -- rather than raising.
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = result.stdout.strip()
    return sha if result.returncode == 0 and sha else "unknown"


def reference_version(reference_df: pd.DataFrame) -> str:
    """Content hash of the registry snapshot behind a run's suggestions.

    Deliberately NOT an mtime-based key like `src/residential_sources.py`'s
    `sources_version()` -- that function keys a cache on file `size:mtime_ns`,
    which is the right tradeoff for deciding whether to rebuild an in-memory
    index, but wrong here: `reference_df` is already a loaded DataFrame with
    no path attached, the registry is regenerable (a rebuild with unchanged
    content must NOT move this value), and a reviewer comparing two runs needs
    to know whether the registry content actually differs, not merely whether
    someone touched the file. `pd.util.hash_pandas_object` hashes cell values,
    so it moves only when a value does.
    """
    row_hashes = pd.util.hash_pandas_object(reference_df, index=False).values
    return hashlib.sha256(row_hashes.tobytes()).hexdigest()[:12]


def _empty_suggestion_columns() -> dict[str, list]:
    return {
        f"sugg_{n}_{field}": []
        for n in range(1, NUM_SUGGESTIONS + 1)
        for field in _SUGGESTION_FIELDS
    }


def _append_suggestions(sugg_columns: dict, suggestions: list) -> None:
    """Write up to NUM_SUGGESTIONS suggestions into the flat sugg_* accumulators.

    Unused slots get None (not ""), matching the alt_* fill convention below.
    """
    for n in range(1, NUM_SUGGESTIONS + 1):
        if n <= len(suggestions):
            s = suggestions[n - 1]
            for field in _SUGGESTION_FIELDS:
                sugg_columns[f"sugg_{n}_{field}"].append(getattr(s, field))
        else:
            for field in _SUGGESTION_FIELDS:
                sugg_columns[f"sugg_{n}_{field}"].append(None)


def process_complaints(
    complaints_df: pd.DataFrame,
    reference_df: pd.DataFrame,
    mapping_path: str = DEFAULT_MAPPING_PATH,
    *,
    reference_by_id: Optional[dict] = None,
    doc_freq: Optional[dict] = None,
    name_index: Optional[dict] = None,
    address_index: Optional[dict] = None,
    suffix_index: Optional[dict] = None,
    name_choices: Optional[dict] = None,
    registry_tokens: Optional[dict] = None,
    phrase_index: Optional[dict] = None,
    overlap_index: Optional[dict] = None,
    approved_mapping: Optional[dict] = None,
    exact_token_entity_index: Optional[dict] = None,
) -> pd.DataFrame:
    entity_ids = []
    suggested_entity_ids = []
    suggested_names = []
    suggested_addresses = []
    confidences = []
    resolution_notes = []
    address_leads = []
    alt_columns = {f"alt_name_{i}": [] for i in range(2, NUM_ALTERNATES + 1)}
    alt_columns.update({f"alt_score_{i}": [] for i in range(2, NUM_ALTERNATES + 1)})
    alt_columns.update({f"alt_address_{i}": [] for i in range(2, NUM_ALTERNATES + 1)})
    alt_columns.update({f"alt_entity_id_{i}": [] for i in range(2, NUM_ALTERNATES + 1)})
    sugg_columns = _empty_suggestion_columns()

    # All indexes below are pure functions of reference_df (and, for
    # approved_mapping, mapping_path) -- they don't change during a run, so a
    # caller that already built them (process_complaints_clustered, which
    # calls this function twice against the same reference_df/mapping_path)
    # can hand them down instead of paying to rebuild them here. Each still
    # falls back to building its own copy when not supplied, so this stays a
    # drop-in for any existing caller (the CLI, app.py, eval scripts, tests).
    if reference_by_id is None:
        reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    if doc_freq is None:
        # Computed once per run, not per row: used to tell a real brand token
        # ("CVS") apart from generic vocabulary that recurs across many
        # unrelated reference rows (a common business suffix, a DC neighborhood
        # name) — see is_generic_token in clean_names.py.
        doc_freq = token_document_frequency(reference_df)
    if name_index is None:
        # Companion index, also computed once per run: lets a multi-word brand
        # built from individually-common words ("Compass Coffee") be recognized
        # by how rarely those words co-occur — see is_distinctive_phrase.
        name_index = token_name_index(reference_df)
    if address_index is None:
        # Third once-per-run index: maps a (street, type) to the businesses on
        # record there, for the reverse-address fallback (find_colocated_businesses)
        # that covers the sub-tenant gap — a shop licensed under its parent's name.
        address_index = build_address_index(reference_df)
    if suffix_index is None:
        suffix_index = build_street_suffix_index(reference_df)
    if name_choices is None:
        # Fifth once-per-run index: the registry's normalized-name lookup that
        # rapidfuzz scans. fuzzy_match built this per call -- 18,048
        # normalize_name() calls for every complaint row, 152 ms of its 177.7 ms.
        # Same reference_df for every row in the loop below, so it is built here
        # once, exactly like doc_freq/name_index/address_index above.
        name_choices = build_name_choices(reference_df)
    # Sixth and seventh once-per-run indexes: disambiguate_by_address's Step 1
    # candidate scan called _significant_tokens(row.registered_name) fresh for
    # every registry row on every call -- 124.9 ms of its ~172.5 ms/call --
    # and rebuilt its possessive-folded phrase index (15.2 ms/call) alongside
    # it. Both are pure functions of reference_df/name_index, which don't
    # change during a run, so built once here, same as the indexes above.
    if registry_tokens is None:
        registry_tokens = build_registry_token_index(reference_df)
    if phrase_index is None:
        phrase_index = build_phrase_index(name_index)
    if overlap_index is None:
        # Eighth once-per-run index: the precomputed possessive-stripped and
        # non-generic token sets disambiguate_by_address's Step 1 scan needs.
        # Pure function of registry_tokens/doc_freq, both already once-per-run.
        overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    if exact_token_entity_index is None:
        # Shared by the assignment-safety check and reviewer suggestions. One
        # once-per-run inversion replaces a fresh registry candidate scan.
        exact_token_entity_index = build_exact_token_entity_index(registry_tokens)
    if approved_mapping is None:
        # Reviewer-approved entity-group mapping (src/entity_group_mapping.py):
        # consulted only as disambiguate_by_address's last-resort address-tie
        # tie-break. Loaded once per run, same as the indexes above. Fails
        # closed to {} (with a warning) on any missing/malformed/stale mapping --
        # a mapping that fails to load behaves identically to no mapping at all.
        approved_mapping = load_approved_mapping(mapping_path, reference_df)

    for row in complaints_df.itertuples(index=False):
        # Expand a terse local nickname/abbreviation ("CYM", "BP", "Mickey D's")
        # to the business's full name for matching, so the fuzzy matcher and the
        # name-evidence/address safety nets all work off something the registry
        # actually contains (see src/aliases.py). No-op for names with no alias.
        # The output still reflects what the complainant typed (suggested_name
        # on REVIEW uses row.entered_business_name, not this).
        lookup_name = expand_business_alias(row.entered_business_name)
        candidates = fuzzy_match(
            lookup_name, reference_df, top_n=NUM_ALTERNATES, name_choices=name_choices
        )
        entity_id, suggested_name, confidence = classify_match(
            candidates, lookup_name
        )
        suggested_address = standardize_address(parse_address(row.entered_address))
        resolution_note = ""
        # The entity a safety net rejected, kept for the human review queue.
        # A veto is not the same as having found nothing: recording what was
        # turned down (and why, in resolution_note) turns a row a reviewer
        # would otherwise have to research from scratch into a yes/no on a
        # named business. Never feeds any automated decision — entity_id
        # stays None and the confidence stays REVIEW.
        suggested_entity_id = None

        # Safety net: even a confident name-only match must be withheld from
        # automatic attribution when the entered and registered quadrants
        # conflict. Keep the rejected candidate as a reviewer suggestion:
        # the mismatch may be an address typo or a different location, while
        # DC's reused street numbers make automatic attribution unsafe.
        if entity_id is not None and conflicts_with_entered_address(
            row.entered_address, reference_by_id[entity_id], reference_df
        ):
            suggested_entity_id = entity_id
            resolution_note = "quadrant_conflict"
            entity_id = None
            suggested_name = normalize_name(row.entered_business_name)
            confidence = "REVIEW"

        # Safety net: WRatio scores whole strings, so it can hand a
        # candidate a confident, un-tied win purely off a shared generic
        # word (see lacks_distinctive_name_evidence) — e.g. "Starbucks
        # Dupont" outscoring the real Starbucks against an unrelated real
        # business called "Dupont Circle Pharmacy". Require genuine
        # brand-level evidence before trusting a name-only match at all.
        if entity_id is not None and lacks_distinctive_name_evidence(
            lookup_name, reference_by_id[entity_id], doc_freq
        ):
            entity_id = None
            suggested_name = normalize_name(row.entered_business_name)
            confidence = "REVIEW"

        if confidence in ("REVIEW", "NO_MATCH"):
            resolved = disambiguate_by_address(
                lookup_name,
                row.entered_address,
                reference_df,
                doc_freq=doc_freq,
                name_index=name_index,
                address_index=address_index,
                mapping=approved_mapping,
                registry_tokens=registry_tokens,
                phrase_index=phrase_index,
                overlap_index=overlap_index,
                reference_by_id=reference_by_id,
            )
            if resolved is not None:
                entity_id = resolved.entity_id
                suggested_name = resolved.suggested_name
                suggested_address = resolved.suggested_address
                confidence = resolved.confidence
                # Disambiguation found a different answer than whatever an
                # earlier net vetoed, so that veto is no longer the story of
                # this row. resolved.resolution_note is "" for every ordinary
                # disambiguation success (the dataclass default) and only
                # non-empty for the approved-entity-group tie-break, whose
                # provenance marker (approved_entity_group_tie_break:<group_id>)
                # must survive here to reach the review UI -- unless a safety
                # net below overrides it with its own veto reason, same as
                # any other disambiguation success.
                suggested_entity_id = None
                resolution_note = resolved.resolution_note

                if conflicts_with_entered_address(row.entered_address, reference_by_id[entity_id], reference_df):
                    suggested_entity_id = entity_id
                    resolution_note = "quadrant_conflict"
                    entity_id = None
                    suggested_name = normalize_name(row.entered_business_name)
                    suggested_address = standardize_address(parse_address(row.entered_address))
                    confidence = "REVIEW"

        # Address-consistency safety net + address correction. When a match
        # is resolved (from either name-only or address-assisted path), check
        # whether the entered address is consistent with the registry's.
        # Three levels of inconsistency (most severe first):
        #  - street_name_mismatch: different street entirely (Maryland vs
        #    Massachusetts, I St vs H St) → REVIEW
        #  - suffix_conflict: same base street but the entered suffix differs
        #    from the registry's (Wisconsin St vs registered Wisconsin Ave) →
        #    REVIEW, whether or not a second variant exists on file
        #  - registry_address_unverifiable: the matched registry entry's own
        #    address is junk/unparseable, so nothing corroborates the name
        #    match → REVIEW (never resolve on name alone)
        #  - house_number_mismatch: same street, wrong number → HIGH → MEDIUM
        #  - suite_conflict: right building, both sides name a unit and the
        #    units differ → HIGH → MEDIUM. Same treatment as a wrong house
        #    number and for the same reason: the building still corroborates
        #    the name match, so the row stays resolved and a human is asked to
        #    confirm the door. Not → REVIEW, which would discard a match the
        #    address still largely supports.
        # When the address is consistent, use the registry's canonical address
        # (auto-corrects street-name/house-number typos).
        if entity_id is not None:
            ref_row = reference_by_id[entity_id]
            verdict = address_consistency_check(
                row.entered_address, ref_row.address_line1, suffix_index
            )
            if verdict in ("street_name_mismatch", "suffix_conflict", "registry_address_unverifiable"):
                suggested_address = standardize_address(parse_address(row.entered_address))
                resolution_note = verdict
                suggested_entity_id = entity_id
                entity_id = None
                suggested_name = normalize_name(row.entered_business_name)
                confidence = "REVIEW"
            elif verdict in ("house_number_mismatch", "suite_conflict"):
                full_ref_addr = f"{ref_row.address_line1}, {ref_row.city}, {ref_row.state} {ref_row.zip}"
                suggested_address = standardize_address(parse_address(full_ref_addr))
                if confidence == "HIGH":
                    confidence = "MEDIUM"
                if not resolution_note:
                    resolution_note = verdict
            else:
                full_ref_addr = f"{ref_row.address_line1}, {ref_row.city}, {ref_row.state} {ref_row.zip}"
                suggested_address = standardize_address(parse_address(full_ref_addr))

        # Demote only when the selected entity is contradicted AND a different
        # registry entity is independently supported. The challenger can still
        # carry a quadrant conflict, so it is surfaced for review and is never
        # assigned automatically.
        if entity_id is not None and confidence in ("HIGH", "MEDIUM"):
            challenger_id = find_stronger_assignment_challenger(
                lookup_name,
                row.entered_address,
                entity_id,
                doc_freq=doc_freq,
                registry_tokens=registry_tokens,
                exact_token_entity_index=exact_token_entity_index,
                reference_by_id=reference_by_id,
                overlap_index=overlap_index,
            )
            if challenger_id is not None:
                suggested_entity_id = entity_id
                entity_id = None
                resolution_note = "stronger_exact_challenger"
                suggested_name = normalize_name(row.entered_business_name)
                suggested_address = standardize_address(parse_address(row.entered_address))
                confidence = "REVIEW"

        # Ceilings C1 (no house number, D10) and C2 (intersection) from
        # src/confidence_policy.py. A unique name match can reach HIGH without
        # any address check above, so the cap sits here, after every path.
        confidence, ceiling_code = apply_ceilings(confidence, row.entered_address)
        if ceiling_code and not resolution_note:
            resolution_note = ceiling_code

        # Safety net: the address names no street at all — a market or landmark
        # reference ("Union Market near 5th and Neal"). The check above can't
        # help here, because capping to MEDIUM still asserts a location, and
        # address_consistency_check returned "ok" on the reasoning that a vague
        # entered address can't *contradict* a name match. True, but it can't
        # corroborate one either, and this match therefore rests on the name
        # alone — the exact position that path already refuses to resolve from
        # when it is the registry address that won't parse
        # ("registry_address_unverifiable"). Applied to MEDIUM as well as HIGH,
        # since the deficiency is in the evidence, not in the degree of it.
        if entity_id is not None and confidence in ("HIGH", "MEDIUM"):
            if names_no_street(row.entered_address):
                suggested_entity_id = entity_id
                entity_id = None
                resolution_note = "address_names_no_street"
                suggested_name = normalize_name(row.entered_business_name)
                # Not the candidate's registry address: on export this becomes
                # final_address for an undecided row, and printing the address of
                # a business held back for want of corroboration would assert the
                # location this net just declined to confirm.
                suggested_address = standardize_address(parse_address(row.entered_address))
                confidence = "REVIEW"

        # Safety net: the entered address is in another jurisdiction
        # ("8400 Lee Hwy, Fairfax VA"), so no DC registry row can be the
        # business this complaint means. That is a NO_MATCH, not a REVIEW:
        # REVIEW means a human has something concrete to weigh, and here the
        # registry has nothing to offer at all.
        #
        # A row that did resolve by name is held at REVIEW instead (ceiling C4):
        # the name match is real evidence, so the candidate stays as a
        # suggestion, but an address in another jurisdiction contradicts it.
        out_of_district = is_out_of_district(row.entered_address)
        if out_of_district and entity_id is not None:
            suggested_entity_id = entity_id
            entity_id = None
            resolution_note = "out_of_district"
            suggested_name = normalize_name(row.entered_business_name)
            suggested_address = standardize_address(parse_address(row.entered_address))
            confidence = "REVIEW"
        elif out_of_district and confidence in ("REVIEW", "NO_MATCH"):
            # A vetoed candidate is cleared rather than carried: suggested_entity_id
            # exists to give a reviewer a named business to accept or reject, and a
            # NO_MATCH row reaches no reviewer. Leaving a DC candidate attached to an
            # address in Virginia would also assert the one thing this net denies.
            suggested_entity_id = None
            resolution_note = "out_of_district"
            suggested_name = normalize_name(row.entered_business_name)
            # Same reasoning as the address_names_no_street net above: print the
            # complaint's own address, never a registry one.
            suggested_address = standardize_address(parse_address(row.entered_address))
            confidence = "NO_MATCH"

        # Reverse-address fallback (sub-tenant gap): if nothing resolved by
        # name, the entered address can still point at whoever is registered
        # at that street number — often the parent establishment a shop is
        # licensed under ("Lincoln's Waffle Shop" @ 504 10th St NW → "Lincoln
        # House Restaurant"). This surfaces those co-located businesses as a
        # lead for the reviewer; it never sets entity_id, because a shared
        # address doesn't prove the entered business *is* that registration.
        address_lead = ""
        # Skipped for an out-of-district address, which needs both halves of this
        # block suppressed, not just the promotion: a DC business sharing that
        # street number is a coincidence of two jurisdictions numbering streets
        # independently, so it is a misleading lead as well as grounds for a
        # promotion straight back out of the NO_MATCH just set above.
        if entity_id is None and confidence in ("REVIEW", "NO_MATCH") and not out_of_district:
            colocated = find_colocated_businesses(row.entered_address, address_index)
            if colocated:
                names = [f"{r.registered_name} [{r.entity_id}]" for r in colocated]
                if len(names) > MAX_ADDRESS_LEADS:
                    hidden = len(names) - MAX_ADDRESS_LEADS
                    names = names[:MAX_ADDRESS_LEADS] + [f"(+{hidden} more)"]
                address_lead = "; ".join(names)
                # A NO_MATCH row with a real business on record at the entered
                # address isn't a dead end — there's now something concrete for
                # a human to weigh, which is exactly what REVIEW means.
                if confidence == "NO_MATCH":
                    confidence = "REVIEW"

        # Structurally non-business name -> NO_MATCH, but only after every
        # resolution path has had its chance. Owner ruling, 2026-09-16: when a
        # name field is contact information, a URL, narrow keyboard mash or a
        # wholly generic web-seller description, and nothing corroborates or
        # contradicts it, there is nothing for a reviewer to decide.
        #
        # A co-located business is corroborating evidence and keeps REVIEW.
        # The empty note and address_names_no_street are the two neutral REVIEW
        # routes observed for these inputs. Every other note names a concrete
        # contradiction or provenance-bearing decision and therefore stays in
        # the queue. S149 takes the address_names_no_street route; its suggested
        # entity is only the name match that this net has found unsupported, so
        # it is cleared with the note just as the established junk floor clears
        # an unsupported candidate below.
        if (
            entity_id is None
            and confidence == "REVIEW"
            and not address_lead
            and resolution_note in ("", "address_names_no_street")
            and names_non_business_content(
                row.entered_business_name, name_choices.registered_names
            )
        ):
            suggested_entity_id = None
            resolution_note = "non_business_name"
            confidence = "NO_MATCH"

        # Junk → NO_MATCH. A REVIEW that survived every resolution path can
        # still be a coincidental tie on generic vocabulary ("🍕 the best 🍕"
        # grazing unrelated "...BEST..." names) rather than real ambiguity.
        # When the address yielded nothing, there is no co-located lead, and
        # the name shares no distinctive brand evidence with any candidate,
        # there is nothing for a human to review.
        #
        # "The address yielded nothing" is the *exhausted* address, which is
        # two cases, not one: no address at all, or a complete address the
        # reverse lookup found no registry row at (that lookup is the
        # `not address_lead` conjunct above). The case that must still route to
        # REVIEW is the one in between — a partial address ("13th St NW"),
        # which was never checkable, so its silence is not evidence. This gate
        # read "StreetName not in parsed" until scoreboard row 26; that was
        # wider than the rationale the comment already gave for it, blocking on
        # *any* street rather than on a partial one.
        #
        # The identity guard is what keeps the widened gate off C668/C670
        # ("Riggs Washington DC" vs registry "RIGGS WASHINGTON DC", demoted to
        # REVIEW by an address veto, not by weak name evidence). A registry row
        # whose whole name IS the entered name is the strongest name evidence
        # there is; a floor premised on "no real name evidence" must never
        # contradict it. Same reasoning, and the same helper, as
        # lacks_distinctive_name_evidence's own escape — identity is not overlap.
        #
        # The brand conjunct carries a scope exception, added in scoreboard row
        # 27. references_known_brand asks whether the *registry* uses a
        # distinctive word from the entered name — and for a residential rental
        # complaint the answer is yes for the wrong reason. "Park Crest
        # Apartments LLC" holds on APARTMENTS (8 registry names) and CREST (2);
        # "Colchester Residential Leasing" on LEASING (5). Those words are rare
        # inside this registry *because the registry excluded the category that
        # uses them* — 36,999 Housing: Residential/Transient licences, dropped
        # by scripts/build_reference_from_bbl.py — so their rarity is an
        # artifact of the scope filter, not evidence of a brand. A name that
        # says what it is (an apartment, a tenancy, a landlord) is absent by
        # construction, and the registry's silence about it is not the same
        # silence as a buried storefront's.
        #
        # Scoped to rows that resolved to nothing, which is what makes the
        # vocabulary usable as a signal at all: scoreboard row 26 refused it as
        # route (e) on the strength of S132 "Woodner Apartments Tenant Mgmt",
        # which is labelled MEDIUM and resolves correctly. It resolves — so it
        # never reaches this floor, and neither does any of the 80 registry rows
        # carrying this vocabulary (LYRIC APARTMENTS, PARK NAYLOR APARTMENTS,
        # CASA IRIS APARTMENTS, ...): run back through process_complaints as
        # complaints, verbatim and with the last token dropped, 158 of those 160
        # rows are untouched.
        #
        # The other two are one registry row, GWC DISTRICT RESIDENTIAL LLC,
        # whose recorded address is the unusable string "0 NW" — the D2 shape.
        # Entered verbatim it is held at REVIEW by the identity guard above.
        # Entered degraded ("gwc district residential") it is not, and it moves
        # to NO_MATCH. That is the one measured false negative this exception
        # creates, it is pinned by a test rather than left to be rediscovered,
        # and it is accepted: the registry cannot corroborate an address it
        # records as "0 NW" for any entered name at all.
        #
        # Short-circuited on the cheap conjuncts deliberately.
        # references_known_brand builds a possessive-canonical index over
        # `name_index`, so it must keep running only for the handful of rows
        # that reach the floor, not for every complaint (see the PERF track in
        # EVAL_ARCHIVE.md). The ordering is the same one the `if` below used when this
        # call sat inside it, so the behaviour is unchanged.
        has_brand_evidence = (
            entity_id is None
            and confidence == "REVIEW"
            and not address_lead
            and references_known_brand(
                row.entered_business_name,
                doc_freq,
                name_index,
                candidate_names=[c.registered_name for c in candidates],
            )
            and not names_residential_rental(row.entered_business_name)
        )
        # The `not address_lead` conjunct carries a scope exception of its own,
        # added in scoreboard row 28 for docket item 3/Q3. The governing
        # principle, put to the owner and adopted on 2026-08-26, is about
        # *eligibility*, not vocabulary: a co-located business is a legitimate
        # lead in general, **except when the complaint's subject belongs to a
        # category the registry deliberately excludes**, where it cannot
        # possibly be the subject. scripts/build_reference_from_bbl.py drops
        # every `Housing: Residential` and `Housing: Transient` licence, so a
        # complaint about a residential landlord has no correct registry answer
        # at all -- which makes a co-located hit guaranteed wrong rather than
        # merely unproven. The lead is withheld as *grounds for review*; the
        # column keeps it, because what was registered at that address is still
        # a true fact worth showing.
        #
        # This is a different and stronger reason than the row-27 exception
        # below, which argued from the vocabulary's rarity inside the registry.
        # Both reasons move the same three rows; this one is the true one and
        # generalises to any future scope exclusion.
        #
        # The literal reading of the ruling -- drop `not address_lead` outright
        # -- was measured and refused: 30 of 486 rows move and Tier A falls from
        # 201 to ~188 (C007 C034 C110 C117 C120 C145 C306 C311 C312 C314 C675
        # C683 C690). The label set refuses "a co-located business is weak
        # evidence generally"; it accepts "it cannot be the subject when the
        # registry excluded the category".
        #
        # `names_residential_rental` is the correct *implementation* of that
        # principle only because residential housing is currently the registry's
        # only deliberate scope exclusion. Add a second exclusion to the BBL
        # builder and this predicate must grow a matching arm, or the code
        # silently diverges from the ruling.
        #
        # Deliberately NOT mirrored into `has_brand_evidence`'s own
        # `not address_lead` above. That conjunct already ends with
        # `and not names_residential_rental(...)`, so widening it changes no
        # outcome -- and it would push references_known_brand onto every
        # lead-carrying row, which is the exact possessive-canonical-index
        # regression row 27 had to walk back. The asymmetry is load-bearing.
        if (
            entity_id is None
            and confidence == "REVIEW"
            and (
                not address_lead
                or names_residential_rental(row.entered_business_name)
            )
            and not names_street_without_number(row.entered_address)
            and not any(
                _is_exact_name_identity(row.entered_business_name, c.registered_name)
                for c in candidates
            )
            and not has_brand_evidence
        ):
            # Clear the vetoed candidate along with the confidence, for the same
            # reason the out-of-district net does: suggested_entity_id exists to
            # hand a reviewer one named business to accept or reject, and this
            # floor has just decided there is nothing to review. Left attached,
            # review.classify_row sends the row to the *confirm* bucket -- the
            # cheapest, most actionable queue there is -- on the strength of a
            # match this very branch called junk (measured on S135: confirm with
            # it, discard without).
            #
            # The note goes with it. review.explain_row renders "quadrant_conflict"
            # as "The name matches a registered business, but the quadrant
            # doesn't", which is precisely the claim being withdrawn, and with the
            # entity cleared it names no business at all. Dropping both yields
            # "Neither the name nor the address gave the tool anything to work
            # with" -- what the floor actually concluded. Nothing is lost from the
            # audit trail: the alt_* columns still carry the candidates, and the
            # stress-set report recomputes the veto independently in pre_net_veto.
            suggested_entity_id = None
            resolution_note = ""
            confidence = "NO_MATCH"

        # A single respondent field that names several independently
        # matchable businesses cannot honestly resolve to only one of them.
        # Detection is the narrow pre-adapter safeguard: splitting must wait
        # for the respondent_id required by the Salesforce contract, so retain
        # the best current candidate only as a reviewer suggestion and explain
        # why the row was withheld.
        if names_multiple_businesses(row.entered_business_name, name_choices):
            if entity_id is not None:
                suggested_entity_id = entity_id
            entity_id = None
            suggested_name = normalize_name(row.entered_business_name)
            suggested_address = standardize_address(parse_address(row.entered_address))
            confidence = "REVIEW"
            resolution_note = "multiple_businesses_named"

        entity_ids.append(entity_id)
        suggested_entity_ids.append(suggested_entity_id)
        suggested_names.append(suggested_name)
        suggested_addresses.append(suggested_address)
        confidences.append(confidence)
        resolution_notes.append(resolution_note)
        address_leads.append(address_lead)

        # Reviewer suggestions (src/suggestions.py): display-only. Computed
        # strictly from this row's already-final confidence/lookup_name/
        # entered_address -- never read by, and never feeds back into, any
        # resolution logic above or the alt_* block below. Populated only
        # when this row's confidence is exactly REVIEW; every other
        # confidence gets None in every sugg_* slot, never an empty run.
        suggestions = (
            suggest_for_row(
                lookup_name,
                row.entered_address,
                reference_df,
                doc_freq,
                limit=NUM_SUGGESTIONS,
                registry_tokens=registry_tokens,
                reference_by_id=reference_by_id,
                exact_token_entity_index=exact_token_entity_index,
                name_index=name_index,
                phrase_index=phrase_index,
            )
            if confidence == "REVIEW"
            else []
        )
        _append_suggestions(sugg_columns, suggestions)

        # candidates[0] is whatever the primary name match preferred, which
        # may not be what ultimately got picked (disambiguation or the
        # quadrant safety net can override it) — shown anyway as an
        # alternate so reviewers see the full name-match picture. The
        # address is included too: candidates can share an identical name
        # (e.g. 17 different "7-Eleven" locations), so the name alone isn't
        # enough to tell alternates apart.
        for i in range(2, NUM_ALTERNATES + 1):
            if len(candidates) >= i:
                alt_row = reference_by_id[candidates[i - 1].entity_id]
                alt_columns[f"alt_name_{i}"].append(candidates[i - 1].registered_name)
                alt_columns[f"alt_score_{i}"].append(round(candidates[i - 1].score, 1))
                alt_columns[f"alt_address_{i}"].append(alt_row.address_line1)
                alt_columns[f"alt_entity_id_{i}"].append(candidates[i - 1].entity_id)
            else:
                alt_columns[f"alt_name_{i}"].append(None)
                alt_columns[f"alt_score_{i}"].append(None)
                alt_columns[f"alt_address_{i}"].append(None)
                alt_columns[f"alt_entity_id_{i}"].append(None)

    result = complaints_df.copy()
    # Run-identifying columns (`docs/tasks/PRE_ROADMAP_SALESFORCE_INTEGRATION.md`
    # §3): one fresh run_id per call so two calls on identical input are still
    # distinguishable, but pipeline_version/reference_version are pure
    # functions of the running code and the registry content, so they read
    # identically across calls until one of those actually changes.
    result["run_id"] = uuid.uuid4().hex
    result["pipeline_version"] = pipeline_version()
    result["reference_version"] = reference_version(reference_df)
    result["entity_id"] = entity_ids
    result["suggested_entity_id"] = suggested_entity_ids
    result["suggested_name"] = suggested_names
    result["suggested_address"] = suggested_addresses
    result["confidence"] = confidences
    result["resolution_notes"] = resolution_notes
    result["address_registered_businesses"] = address_leads
    for col, values in alt_columns.items():
        result[col] = values
    for col, values in sugg_columns.items():
        result[col] = values
    return result


def _resolution_cols(rep_res_columns, complaints_columns) -> list[str]:
    """Columns a sub-cluster representative computed that a member should
    inherit: newly-computed columns (not present on the raw input), minus
    sugg_* -- suggestions are a per-member-own-address computation (see the
    member loop in process_complaints_clustered), so they must never be
    copied from the representative in the first place, not merely
    overwritten afterward. Split out as its own function so that exclusion
    is directly testable without exercising the full clustered pipeline.
    """
    return [
        c for c in rep_res_columns if c not in complaints_columns and not c.startswith("sugg_")
    ]


def process_complaints_clustered(
    complaints_df: pd.DataFrame,
    reference_df: pd.DataFrame,
    spot_check_sample_size: int = 3,
    progress_callback=None,
    *,
    mapping_path: str = DEFAULT_MAPPING_PATH,
    brand_merge_decisions_path: str = DEFAULT_BRAND_MERGE_DECISIONS_PATH,
) -> pd.DataFrame:
    """Run two-tier clustering pass first (Stage 0a/0b), then resolve location sub-clusters.

    Serves ROADMAP item 1 / TASK_B_clustering_pass.md.
    Runs resolution per sub-cluster instead of per row, eliminating redundant 18,048-row scans.

    Stage 0a applies the narrow-margin merge veto (see cluster_records). A merge
    it demotes leaves the two brands apart until a reviewer approves the pair in
    `brand_merge_decisions_path`; absent that file every low-margin merge simply
    stays unapplied, which is the safe direction on count data.
    """
    if progress_callback:
        progress_callback(0.10, "Extracting complaint records & normalizing names...")

    records = []
    for idx, row in complaints_df.iterrows():
        records.append({
            "row_id": str(idx),
            "entered_name": str(row.get("entered_business_name", "") or ""),
            "entered_address": str(row.get("entered_address", "") or ""),
        })

    # Step 1: Run Stage 0a brand clustering & Stage 0b location sub-clustering
    if progress_callback:
        progress_callback(0.30, "Clustering complaints into brand & location sub-clusters...")

    # Stage 0a's merge veto demotes narrow-margin merges to proposals rather
    # than applying them; reviewer decisions come back through
    # brand_merge_decisions. pending_merges is collected here so a caller can
    # surface the queue (scripts/build_brand_merge_review_queue.py) -- it does
    # not affect resolution, and an absent decisions file is a normal state.
    pending_merges: list[dict] = []
    clustered = cluster_records(
        records,
        merge_decisions=load_merge_decisions(brand_merge_decisions_path),
        pending_merges=pending_merges,
    )
    row_to_cluster = {c["row_id"]: c for c in clustered}

    # Step 2: Group records by sub_cluster for resolution
    subcluster_groups = defaultdict(list)
    for idx, row in complaints_df.iterrows():
        r_id = str(idx)
        c_info = row_to_cluster[r_id]
        sc_key = (c_info["brand_cluster"], c_info["sub_cluster"])
        subcluster_groups[sc_key].append((idx, row, c_info))

    # Once-per-run indexes, built exactly once here and threaded into both of
    # this function's internal process_complaints() calls below (and reused
    # again for this function's own member-suggestion loop in Step 5) instead
    # of each call rebuilding every index from scratch against the same
    # reference_df/mapping_path. process_complaints() still falls back to
    # building its own copy of any of these when not supplied, so this is
    # purely a redundant-work fix, not a behavior change -- see the same
    # build-if-None pattern on process_complaints() itself.
    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)
    address_index = build_address_index(reference_df)
    suffix_index = build_street_suffix_index(reference_df)
    name_choices = build_name_choices(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    phrase_index = build_phrase_index(name_index)
    overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    exact_token_entity_index = build_exact_token_entity_index(registry_tokens)
    approved_mapping = load_approved_mapping(mapping_path, reference_df)

    # Step 3: Batch resolve representatives in one pass
    rep_keys = list(subcluster_groups.keys())
    if progress_callback:
        progress_callback(0.55, f"Resolving {len(rep_keys)} location sub-clusters against DC Registry...")

    rep_rows_data = [subcluster_groups[key][0][1].to_dict() for key in rep_keys]
    rep_df = pd.DataFrame(rep_rows_data)

    rep_res_df = process_complaints(
        rep_df,
        reference_df,
        mapping_path=mapping_path,
        reference_by_id=reference_by_id,
        doc_freq=doc_freq,
        name_index=name_index,
        address_index=address_index,
        suffix_index=suffix_index,
        name_choices=name_choices,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
        overlap_index=overlap_index,
        approved_mapping=approved_mapping,
        exact_token_entity_index=exact_token_entity_index,
    )
    rep_res_map = {rep_keys[i]: rep_res_df.iloc[i].to_dict() for i in range(len(rep_keys))}

    # process_complaints() returns complaints_df.copy() with resolution columns
    # appended (see line ~306), so rep_res_df still carries the representative's
    # own entered_business_name/entered_address/etc. alongside the columns it
    # actually computed. Only the *computed* columns belong to every member of
    # the sub-cluster; the representative's original input columns must never
    # be copied onto another row, or a member's raw complaint identity gets
    # silently overwritten by the representative's (this was the Bug 1 data
    # corruption: every member of a sub-cluster ended up cloned to look like
    # the representative). Diffing rep_res_df's columns against the original
    # input columns is what isolates "computed" from "original" without
    # hardcoding a column list that would go stale the moment the input CSV's
    # schema changes.
    resolution_cols = _resolution_cols(rep_res_df.columns, complaints_df.columns)

    # Step 4: Batch spot check
    if progress_callback:
        progress_callback(0.80, "Spot checking sub-cluster member consistency...")

    sample_rows_data = []
    sample_row_to_key = []
    for key in rep_keys:
        members = subcluster_groups[key]
        if len(members) > 1 and spot_check_sample_size > 0:
            for m in members[1 : 1 + spot_check_sample_size]:
                sample_rows_data.append(m[1].to_dict())
                sample_row_to_key.append(key)

    disagreements = set()
    if sample_rows_data:
        sample_df = pd.DataFrame(sample_rows_data)
        sample_res_df = process_complaints(
            sample_df,
            reference_df,
            mapping_path=mapping_path,
            reference_by_id=reference_by_id,
            doc_freq=doc_freq,
            name_index=name_index,
            address_index=address_index,
            suffix_index=suffix_index,
            name_choices=name_choices,
            registry_tokens=registry_tokens,
            phrase_index=phrase_index,
            overlap_index=overlap_index,
            approved_mapping=approved_mapping,
            exact_token_entity_index=exact_token_entity_index,
        )
        # Positional, not index-based: sample_row_to_key is a plain list built
        # in the same order sample_rows_data was appended, so it must be
        # walked by position (enumerate), not by whatever labels
        # sample_res_df's index happens to carry.
        for pos, (_, s_row) in enumerate(sample_res_df.iterrows()):
            key = sample_row_to_key[pos]
            rep_entity = rep_res_map[key].get("entity_id")
            if s_row.get("entity_id") != rep_entity:
                disagreements.add(key)

    # Step 5: Assign results to all rows
    if progress_callback:
        progress_callback(0.95, "Formatting deduplicated entity clusters & metrics...")

    # Reviewer suggestions are computed per member below, from that member's
    # own entered name/address -- not derived from the representative's
    # resolution. doc_freq/registry_tokens are the same once-per-run indexes
    # built at the top of this function and threaded into both
    # process_complaints() calls above; reused here rather than built a third
    # time.
    resolved_rows = {}
    for key, members in subcluster_groups.items():
        rep_res = rep_res_map[key]
        has_disagreement = key in disagreements

        for m_idx, m_row, m_c_info in members:
            # Start from the member's OWN row so its raw entered_business_name/
            # entered_address/complaint_id (and any other original input
            # columns) survive untouched, then overlay only the columns the
            # sub-cluster's representative actually computed (entity_id,
            # suggested_name, confidence, ...). See resolution_cols above —
            # this is the fix for the clone bug that used to overwrite a
            # member's identity with the representative's.
            row_dict = m_row.to_dict()
            for col in resolution_cols:
                row_dict[col] = rep_res[col]
            row_dict["brand_cluster"] = key[0]
            row_dict["sub_cluster"] = key[1]

            if has_disagreement:
                row_dict["entity_id"] = None
                row_dict["suggested_entity_id"] = rep_res.get("entity_id")
                row_dict["confidence"] = "REVIEW"
                row_dict["resolution_notes"] = "subcluster_disagreement"

            # A member inherits its representative's confidence, and the
            # representative may have had the house number this member lacks.
            row_dict["confidence"], ceiling_code = apply_ceilings(
                row_dict.get("confidence"), row_dict.get("entered_address")
            )
            if ceiling_code and not row_dict.get("resolution_notes"):
                row_dict["resolution_notes"] = ceiling_code

            if pd.isna(row_dict.get("entity_id")) or not row_dict.get("entity_id"):
                if not row_dict.get("resolution_notes"):
                    row_dict["resolution_notes"] = "derived_brand"

            # Reviewer suggestions, assessed against this member's *final*
            # confidence -- i.e. after the disagreement override above, so a
            # member that is REVIEW only because it disagreed with its
            # sub-cluster's representative still gets suggestions of its own.
            # Computed from the member's own entered name/address (alias-
            # expanded the same way process_complaints expands lookup_name),
            # never from the representative's -- see resolution_cols above.
            if row_dict.get("confidence") == "REVIEW":
                member_lookup_name = expand_business_alias(row_dict.get("entered_business_name", "") or "")
                member_suggestions = suggest_for_row(
                    member_lookup_name,
                    row_dict.get("entered_address", "") or "",
                    reference_df,
                    doc_freq,
                    limit=NUM_SUGGESTIONS,
                    registry_tokens=registry_tokens,
                    reference_by_id=reference_by_id,
                    exact_token_entity_index=exact_token_entity_index,
                    name_index=name_index,
                    phrase_index=phrase_index,
                )
            else:
                member_suggestions = []
            member_sugg_columns = _empty_suggestion_columns()
            _append_suggestions(member_sugg_columns, member_suggestions)
            for col, values in member_sugg_columns.items():
                row_dict[col] = values[0]

            resolved_rows[m_idx] = row_dict

    if progress_callback:
        progress_callback(1.00, "Processing complete!")

    # Index-driven, not RangeIndex-assuming: complaints_df.index may not be
    # 0..n-1 (a filtered/re-indexed DataFrame, or one handed in by the
    # Streamlit app), so rebuild in the caller's own row order/labels rather
    # than assuming positional integers, and carry the original index through
    # so callers can align results back to their input rows.
    result_df = pd.DataFrame(
        [resolved_rows[idx] for idx in complaints_df.index],
        index=complaints_df.index,
    )
    return result_df


def _merge_updates(result_df: pd.DataFrame, updates: pd.DataFrame, columns) -> pd.DataFrame:
    """Write back only the cells an enhancement pass actually changed."""
    for col in columns:
        if col not in updates.columns:
            continue
        for idx, value in updates[col].items():
            if not pd.notna(value):
                continue
            result_df.at[idx, col] = value
            # A pass that resolves a row supersedes whatever an earlier
            # safety net vetoed on it — the same reasoning process_complaints
            # already applies when disambiguation rescues a vetoed row. The
            # pass has just overwritten resolution_notes with its own note,
            # so leaving the rejected entity in suggested_entity_id would
            # strand a veto with no stated reason, and candidates_for_row()
            # would offer that rejected entity to a reviewer *above* the
            # match this pass actually made — pre-selected, and one click
            # from being recorded as accepted.
            if col == "entity_id" and "suggested_entity_id" in result_df.columns:
                result_df.at[idx, "suggested_entity_id"] = None
    return result_df


def enhance_with_embeddings(result_df: pd.DataFrame, reference_df: pd.DataFrame, model=None) -> pd.DataFrame:
    """Optional post-processing pass: rank the registry by semantic similarity
    for rows the deterministic pipeline left at REVIEW/NO_MATCH
    (src/embedding_resolve.py).

    Strictly additive and opt-in, and a no-op if `sentence-transformers` isn't
    installed — the deterministic output is never affected by whether this runs.
    Imports embedding_resolve lazily so torch is not a hard dependency of every
    test/run that doesn't use this path.

    Runs *before* enhance_with_api by design: embeddings are local and free
    while Foursquare spends a 200/day quota, so resolving what we can here
    strictly reduces API spend. The two are complementary — embeddings only see
    the registry, Foursquare sees the real world — so the ordering is a cost
    win, not a correctness tradeoff.
    """
    from src.embedding_resolve import sentence_transformers_available

    result_df = result_df.copy()
    if "embedding_lead" not in result_df.columns:
        result_df["embedding_lead"] = ""

    if not sentence_transformers_available():
        print("sentence-transformers not installed; skipping embedding pass.")
        return result_df

    from src.embedding_resolve import resolve_via_embeddings

    unresolved = result_df[result_df["confidence"].isin(["REVIEW", "NO_MATCH"])]
    if unresolved.empty:
        return result_df

    updates = resolve_via_embeddings(unresolved, reference_df, model=model)
    return _merge_updates(
        result_df,
        updates,
        ("entity_id", "suggested_name", "suggested_address", "confidence", "resolution_notes", "embedding_lead"),
    )


def enhance_with_api(result_df: pd.DataFrame, reference_df: pd.DataFrame, api_key: str = None) -> pd.DataFrame:
    """Optional post-processing pass: send REVIEW/NO_MATCH rows to the
    Foursquare Places API (src/api_resolve.py) for a second-opinion lookup.

    Strictly additive and opt-in — with no api_key, this is a no-op, so the
    deterministic pipeline's output is never affected by whether this is
    called. Imports api_resolve lazily so `requests` is not a hard
    dependency for every test/run that doesn't use this path.
    """
    if not api_key:
        return result_df

    from src.api_resolve import resolve_via_foursquare

    unresolved = result_df[result_df["confidence"].isin(["REVIEW", "NO_MATCH"])]
    result_df = result_df.copy()
    result_df["foursquare_lead"] = ""
    if unresolved.empty:
        return result_df

    updates = resolve_via_foursquare(unresolved, reference_df, api_key)
    return _merge_updates(
        result_df,
        updates,
        ("entity_id", "suggested_name", "suggested_address", "confidence", "resolution_notes", "foursquare_lead"),
    )


def main():
    parser = argparse.ArgumentParser(
        description="Standardize business names/addresses in a complaints CSV."
    )
    parser.add_argument("--input", required=True, help="Path to raw complaints CSV")
    parser.add_argument("--output", required=True, help="Path to write the cleaned CSV")
    parser.add_argument(
        "--reference",
        default="data/reference/dc_businesses.csv",
        help="Path to the reference business-registry CSV",
    )
    parser.add_argument(
        "--use-clustering",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Run two-tier clustering pass before resolution (default: True; "
        "pass --no-use-clustering to run the row-level pipeline instead)",
    )
    parser.add_argument(
        "--use-embeddings",
        action="store_true",
        help="Rank the registry by semantic similarity for REVIEW/NO_MATCH rows (local, free; requires sentence-transformers)",
    )
    parser.add_argument(
        "--use-foursquare",
        action="store_true",
        help="Send REVIEW/NO_MATCH rows to the Foursquare Places API (requires FOURSQUARE_API_KEY env var)",
    )
    args = parser.parse_args()

    complaints_df = pd.read_csv(args.input)
    reference_df = pd.read_csv(args.reference)

    if args.use_clustering:
        result = process_complaints_clustered(complaints_df, reference_df)
    else:
        result = process_complaints(complaints_df, reference_df)

    # Embeddings run before Foursquare on purpose: they cost nothing, so every
    # row they resolve is one fewer call against the 200/day API quota.
    if args.use_embeddings:
        before = result["confidence"].isin(["REVIEW", "NO_MATCH"]).sum()
        result = enhance_with_embeddings(result, reference_df)
        after = result["confidence"].isin(["REVIEW", "NO_MATCH"]).sum()
        print(f"Embedding pass: {before - after} row(s) upgraded from REVIEW/NO_MATCH.")

    if args.use_foursquare:
        api_key = os.environ.get("FOURSQUARE_API_KEY")
        if not api_key:
            print("--use-foursquare set but FOURSQUARE_API_KEY is not set; skipping API pass.")
        else:
            before = result["confidence"].isin(["REVIEW", "NO_MATCH"]).sum()
            result = enhance_with_api(result, reference_df, api_key)
            after = result["confidence"].isin(["REVIEW", "NO_MATCH"]).sum()
            print(f"Foursquare pass: {before - after} row(s) upgraded from REVIEW/NO_MATCH.")

    result.to_csv(args.output, index=False)

    counts = result["confidence"].value_counts().to_dict()
    print(f"Wrote {len(result)} rows to {args.output}")
    print(f"Confidence breakdown: {counts}")


if __name__ == "__main__":
    main()
