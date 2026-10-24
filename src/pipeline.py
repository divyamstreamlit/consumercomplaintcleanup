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
from src.config import demo_mode
from src.decision import Context, Decision, Evidence, decide
from src.clean_addresses import (
    normalize_entered_address,
    parse_address,
    standardize_address,
)
from src.clean_names import (
    build_name_choices,
    classify_match,
    fuzzy_match,
    normalize_name,
    token_document_frequency,
    token_name_index,
)
from src.disambiguate import (
    build_address_index,
    build_exact_token_entity_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    build_street_suffix_index,
    conflicts_with_entered_address,
    disambiguate_by_address,
    lacks_distinctive_name_evidence,
)
from src.brand_merge_decisions import (
    DEFAULT_DECISIONS_PATH as DEFAULT_BRAND_MERGE_DECISIONS_PATH,
    load_merge_decisions,
)
from src.entity_group_mapping import DEFAULT_MAPPING_PATH, load_approved_mapping
from src.suggestions import suggest_for_row

NUM_ALTERNATES = 3  # top pick + this many runner-ups shown in the output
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


def build_reference_indexes(reference_df: pd.DataFrame,
                            mapping_path: Optional[str] = DEFAULT_MAPPING_PATH) -> dict:
    """Build every once-per-run index `process_complaints` would build for `reference_df`.

    Returns the keyword arguments that function accepts, so a caller that runs
    many lookups against one unchanged registry (src/expired_lane.py) builds
    them once and passes them to each call. `mapping_path=None` skips the
    approved mapping and returns an empty one. Each builder is a pure function of
    its inputs, so the output matches a run that builds its own indexes.
    """
    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    return {
        "reference_by_id": reference_by_id,
        "doc_freq": doc_freq,
        "name_index": name_index,
        "address_index": build_address_index(reference_df),
        "suffix_index": build_street_suffix_index(reference_df),
        "name_choices": build_name_choices(reference_df),
        "registry_tokens": registry_tokens,
        "phrase_index": build_phrase_index(name_index),
        "overlap_index": build_overlap_index(reference_df, doc_freq, registry_tokens),
        "exact_token_entity_index": build_exact_token_entity_index(registry_tokens),
        "approved_mapping": ({} if mapping_path is None
                             else load_approved_mapping(mapping_path, reference_df)),
    }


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
    unified_search: Optional[bool] = None,
) -> pd.DataFrame:
    """Resolve each complaint against the storefront registry.

    `unified_search` switches on the opt-in unified pass (src/unified_search.py)
    after every row is decided. None reads the OAG_UNIFIED_SEARCH environment
    variable, which is unset by default; with it off, nothing in that module
    runs and the output is unchanged.
    """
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

    decision_context = Context(
        reference_by_id=reference_by_id,
        doc_freq=doc_freq,
        name_index=name_index,
        address_index=address_index,
        suffix_index=suffix_index,
        name_choices=name_choices,
        registry_tokens=registry_tokens,
        overlap_index=overlap_index,
        exact_token_entity_index=exact_token_entity_index,
    )

    for row in complaints_df.itertuples(index=False):
        # A placeholder address ("N/A", "-", "unknown") is blanked before any
        # rule reads it, so it resolves exactly as a blank address does.
        # Replacing the field here also covers Evidence and the decision
        # stages, which read the address from this row. complaints_df is untouched.
        row = row._replace(entered_address=normalize_entered_address(row.entered_address))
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

        # Resolution ends here with a proposal. Every later rule lives in
        # src/decision.py, applied in the order STAGES gives.
        decision = decide(
            Decision(
                entity_id=entity_id,
                suggested_entity_id=suggested_entity_id,
                suggested_name=suggested_name,
                suggested_address=suggested_address,
                confidence=confidence,
                resolution_note=resolution_note,
            ),
            Evidence(row, lookup_name, candidates, decision_context),
        )
        entity_id = decision.entity_id
        suggested_entity_id = decision.suggested_entity_id
        suggested_name = decision.suggested_name
        suggested_address = decision.suggested_address
        confidence = decision.confidence
        resolution_note = decision.resolution_note
        address_lead = decision.address_lead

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
    if _unified_search_on(unified_search):
        result = _apply_unified_search(result, reference_df, decision_context)
    return result


def _unified_search_on(requested: Optional[bool]) -> bool:
    """The unified pass runs when asked for, or when the environment asks and nobody said no."""
    if requested is not None:
        return requested
    from src.unified_search import unified_search_enabled

    return unified_search_enabled()


def _apply_unified_search(result: pd.DataFrame, reference_df: pd.DataFrame, context: Context) -> pd.DataFrame:
    """Add the unified candidate list to a decided result (src/unified_search.py)."""
    from src.unified_search import apply_unified_search, get_housing_index

    return apply_unified_search(result, reference_df, context, index=get_housing_index())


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
        unified_search=False,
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
            unified_search=False,
        )
        # Positional, not index-based: sample_row_to_key is a plain list built
        # in the same order sample_rows_data was appended, so it must be
        # walked by position (enumerate), not by whatever labels
        # sample_res_df's index happens to carry.
        for pos, (_, s_row) in enumerate(sample_res_df.iterrows()):
            key = sample_row_to_key[pos]
            rep_entity = rep_res_map[key].get("entity_id")
            sample_entity = s_row.get("entity_id")
            # Unresolved rows carry NaN under pandas 3 string dtype, and
            # nan != nan, so compare missing values as equal.
            both_missing = pd.isna(sample_entity) and pd.isna(rep_entity)
            if not both_missing and sample_entity != rep_entity:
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
    # The representatives were resolved with the pass off; it runs once here,
    # on every member's own name and address.
    if _unified_search_on(None):
        result_df = _apply_unified_search(
            result_df,
            reference_df,
            Context(
                reference_by_id=reference_by_id,
                doc_freq=doc_freq,
                name_index=name_index,
                address_index=address_index,
                suffix_index=suffix_index,
                name_choices=name_choices,
                registry_tokens=registry_tokens,
                overlap_index=overlap_index,
                exact_token_entity_index=exact_token_entity_index,
            ),
        )
    return result_df


def process_complaints_with_clusters(
    complaints_df: pd.DataFrame,
    reference_df: pd.DataFrame,
    *,
    merge_decisions: Optional[dict] = None,
    pending_merges: Optional[list] = None,
    clustered_out: Optional[list] = None,
    **process_kwargs,
) -> pd.DataFrame:
    """process_complaints' result with the two columns the clustered path adds.

    Every row is resolved on its own, exactly as process_complaints does, and
    then carries the `brand_cluster` and `sub_cluster` that
    process_complaints_clustered would give it (Stage 0a with the merge veto,
    Stage 0b). The clustered path resolves one representative per location
    sub-cluster and lets the members inherit it, which changes a member's
    decision when the sub-cluster disagrees (a spot check demotes it to
    REVIEW) and tags unresolved members "derived_brand". This function takes
    only the grouping from that pass, so a caller that needs the brand groups
    (the reviewer app) keeps every per-row column as it was.

    `merge_decisions` are the reviewer's answers to held merges
    (src/brand_merge_decisions.py); `pending_merges` and `clustered_out`, when
    lists, receive the held pairs and the Stage 0a/0b records.
    """
    records = [
        {
            "row_id": str(idx),
            "entered_name": str(row.get("entered_business_name", "") or ""),
            "entered_address": str(row.get("entered_address", "") or ""),
        }
        for idx, row in complaints_df.iterrows()
    ]
    clustered = cluster_records(
        records,
        merge_decisions=merge_decisions,
        pending_merges=pending_merges,
    )
    if clustered_out is not None:
        clustered_out.extend(clustered)
    by_row = {c["row_id"]: c for c in clustered}

    result = process_complaints(complaints_df, reference_df, **process_kwargs)
    result["brand_cluster"] = [by_row[str(idx)]["brand_cluster"] for idx in complaints_df.index]
    result["sub_cluster"] = [by_row[str(idx)]["sub_cluster"] for idx in complaints_df.index]
    return result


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
    dependency for every test/run that doesn't use this path. Demo mode
    (OAG_DEMO_MODE) makes it a no-op even with a key.
    """
    if not api_key or demo_mode():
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


def enhance_with_llm_review(
    result_df: pd.DataFrame, reference_df: pd.DataFrame, api_key: str = None, **kwargs
) -> pd.DataFrame:
    """Optional shadow pass: an LLM picks from each REVIEW/NO_MATCH row's
    shortlist and triages it (src/llm_review.py).

    Writes only the `llm_*` columns. It never touches entity_id, confidence,
    resolution_notes, suggested_* or any final_* column, so it deliberately
    does not go through _merge_updates. With no api_key this is a no-op and
    adds nothing. Rows the pass did not consider get llm_status "not_sent".
    Extra keyword arguments (model, max_calls, snapshot_id, ...) pass through
    to review_shortlists. Imports llm_review lazily so `requests` is not a
    hard dependency of every run.
    """
    if not api_key:
        return result_df

    from src.llm_review import OUTPUT_COLUMNS, STATUS_NOT_SENT, review_shortlists

    reviewed = review_shortlists(result_df, reference_df, api_key=api_key, **kwargs)
    out = result_df.copy()
    for column in OUTPUT_COLUMNS:
        out[column] = ""
    out["llm_status"] = STATUS_NOT_SENT
    for column in OUTPUT_COLUMNS:
        out.loc[reviewed.index, column] = reviewed[column]
    return out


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
    parser.add_argument(
        "--use-llm-review",
        action="store_true",
        help="Shadow pass: an LLM picks from each REVIEW/NO_MATCH shortlist and writes llm_* columns only. "
        "OAG_LLM_PROVIDER picks the provider: openrouter (default; OPENROUTER_API_KEY, model from "
        "OAG_LLM_MODEL) or anthropic (ANTHROPIC_API_KEY, model from OAG_CLAUDE_MODEL)",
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
        if demo_mode():
            print("--use-foursquare set but demo mode (OAG_DEMO_MODE) is on; skipping API pass.")
        elif not api_key:
            print("--use-foursquare set but FOURSQUARE_API_KEY is not set; skipping API pass.")
        else:
            before = result["confidence"].isin(["REVIEW", "NO_MATCH"]).sum()
            result = enhance_with_api(result, reference_df, api_key)
            after = result["confidence"].isin(["REVIEW", "NO_MATCH"]).sum()
            print(f"Foursquare pass: {before - after} row(s) upgraded from REVIEW/NO_MATCH.")

    # Last on purpose: the shadow pass reads the final REVIEW/NO_MATCH set and
    # changes none of it.
    if args.use_llm_review:
        from src.llm_review import api_key_env, env_api_key

        llm_key = env_api_key()
        if not llm_key:
            print(f"--use-llm-review set but {api_key_env()} is not set; skipping LLM review pass.")
        else:
            stat = os.stat(args.reference)
            result = enhance_with_llm_review(
                result, reference_df, llm_key, snapshot_id=f"{args.reference}:{stat.st_size}:{stat.st_mtime_ns}"
            )
            print(f"LLM review pass (shadow): {result['llm_status'].value_counts().to_dict()}")

    result.to_csv(args.output, index=False)

    counts = result["confidence"].value_counts().to_dict()
    print(f"Wrote {len(result)} rows to {args.output}")
    print(f"Confidence breakdown: {counts}")


if __name__ == "__main__":
    main()
