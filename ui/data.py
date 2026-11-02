"""Data access for the reviewer app: paths, cached loaders and the cached pipeline run.

Everything here is cached or session-held so that working the queue does not
re-run the pipeline on every click -- Streamlit reruns the whole script per
interaction. The matching, routing and registry-search logic itself lives in
src/; this module supplies it with the registry, the residential index and
the reviewer's alias store.
"""

import os
import tempfile

import pandas as pd
import streamlit as st

from src import llm_review
from src.brand_merge_decisions import DEFAULT_DECISIONS_PATH, undecided
from src.clean_names import normalize_name
from src.config import demo_mode
from src.expired_lane import EXPIRED_REFERENCE_PATH, load_expired_reference
from src.pipeline import process_complaints_with_clusters
from src.registry_search import normalized_address_index, normalized_name_index
from src.registry_search import search_registry as search_registry_rows
from src.residential_evidence import (
    attach_residential_evidence as attach_residential_evidence_with_index,
)
from src.residential_sources import RESIDENTIAL_SOURCE_PATHS
from src.residential_sources import load_or_build_index as build_residential_index
from src.residential_sources import sources_version as residential_sources_version
from src.review import ReviewContext, add_review_columns
from src.reviewer_aliases import ReviewerAliasStore
from src.service import Service, open_service
from src.uploads import read_uploaded_csv

REFERENCE_PATH = "data/reference/dc_businesses.csv"
# Registered-agent / point-of-contact side table (scripts/build_contact_reference.py).
# Kept separate from REFERENCE_PATH rather than merged into it -- see that
# script's module docstring for why. Covers 16,583 of 19,053 registry rows;
# a row missing here just has nothing to show, not a lookup failure.
CONTACT_REFERENCE_PATH = "data/reference/dc_businesses_contacts.csv"
# Kept for back-compat/display; the sources actually loaded live in
# src/residential_sources.RESIDENTIAL_SOURCE_PATHS.
RESIDENTIAL_REFERENCE_PATH = RESIDENTIAL_SOURCE_PATHS[0]
# Reviewer-taught nickname expansions. One file for the deployment, not one per
# uploaded batch: a nickname a reviewer expanded while working last month's
# complaints is the same nickname in this month's, and scoping it to the batch
# would throw the lesson away exactly when it starts paying off.
# OAG_REVIEWER_ALIASES_PATH overrides it so a test (and a deployment that keeps
# state elsewhere) can point this somewhere other than the working tree. It is
# read when the store is opened, not when this module is imported: the module is
# imported once per process, and an override set after that must still count.
DEFAULT_REVIEWER_ALIASES_PATH = "output/reviewer_aliases.json"


def demo_session_dir() -> str:
    """This visitor's private scratch directory in demo mode, made on first
    use and held in session_state. Everything a demo session writes (the
    decision store, the alias table) lives here, never under output/, so
    visitors share nothing and a server restart discards it all."""
    path = st.session_state.get("demo_dir")
    if path is None or not os.path.isdir(path):
        path = tempfile.mkdtemp(prefix="oag-demo-")
        st.session_state.demo_dir = path
    return path


def reviewer_aliases_path() -> str:
    if demo_mode():
        return os.path.join(demo_session_dir(), "reviewer_aliases.json")
    return os.environ.get("OAG_REVIEWER_ALIASES_PATH", DEFAULT_REVIEWER_ALIASES_PATH)


SAMPLE_GLOB = "data/synthetic/*.csv"


# --------------------------------------------------------------------------
# Data loading — cached so working the queue doesn't re-run the pipeline on
# every click. Streamlit reruns the whole script per interaction.
# --------------------------------------------------------------------------


@st.cache_data
def load_reference():
    return pd.read_csv(REFERENCE_PATH)


@st.cache_data
def load_contact_reference():
    if not os.path.exists(CONTACT_REFERENCE_PATH):
        return pd.DataFrame(columns=["entity_id"])
    return pd.read_csv(CONTACT_REFERENCE_PATH, dtype=str).fillna("")


@st.cache_resource
def _process_review_service() -> Service:
    return open_service(load_reference(), REFERENCE_PATH)


def review_service() -> Service:
    """The decision and evidence store (src/service.py).

    Normally one per process: the first open imports the JSON decisions in
    output/review_decisions/, and a corrupt store stops the app with an error
    rather than opening empty. In demo mode each session gets its own store in
    its own temporary directory, held in session_state, so one visitor's
    decisions never reach another's and nothing is written under output/."""
    if not demo_mode():
        return _process_review_service()
    service = st.session_state.get("demo_service")
    if service is None:
        path = os.path.join(demo_session_dir(), "oag.sqlite")
        service = open_service(load_reference(), REFERENCE_PATH, path=path)
        st.session_state.demo_service = service
    return service


# Callers clear the process-wide store through the public name.
review_service.clear = _process_review_service.clear


@st.cache_data
def llm_shadow_summary() -> dict:
    """The shadow run's measured results, read once per process; {} when the
    file is missing, which hides the track-record line."""
    return llm_review.load_shadow_summary()


@st.cache_resource
def review_context(reference_path: str) -> ReviewContext:
    """Registry indexes used to judge candidates. Built once per process:
    the token-frequency pass walks all 18,048 registry rows."""
    return ReviewContext.build(load_reference())


@st.cache_resource
def registry_choices(reference_path: str):
    """Normalized name index for the reviewer's manual registry search.

    Built once and held: it is a full pass over all 18,048 registry rows, and
    the search box below would otherwise rebuild it on every keystroke. The
    dict never reaches fuzzy_match(); search_registry_names() hands it
    straight to process.extract().
    """
    return normalized_name_index(load_reference())


def residential_reference_version(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS) -> str:
    """Cheap cache key that changes whenever ANY residential source is rebuilt.

    Delegates to src/residential_sources.py so the app and the CLI can never
    diverge on which sources they load or when their caches invalidate.
    """
    return residential_sources_version(paths)


@st.cache_resource
def residential_index(reference_version: str):
    """Build the combined property/party index once per source snapshot.

    Still takes the version string as a parameter (not just the paths) so
    Streamlit's cache_resource invalidates when either source's stat changes,
    even though the paths themselves are fixed by RESIDENTIAL_SOURCE_PATHS.
    """
    if reference_version == "missing":
        return None
    return build_residential_index(RESIDENTIAL_SOURCE_PATHS)


def attach_residential_evidence(result_df: pd.DataFrame) -> pd.DataFrame:
    """Attach reviewer-only property leads; also promotes a REVIEW storefront
    row to MEDIUM when the rental registry independently confirms it.

    The routing and the promotion are src/residential_evidence.py's; this
    supplies the cached residential index for the current source snapshot.
    """
    index = residential_index(residential_reference_version())
    return attach_residential_evidence_with_index(result_df, index)


def reviewer_alias_store() -> ReviewerAliasStore:
    """The deployment's reviewer-taught alias table, loaded once per session.

    Held in session_state rather than a cache_resource so a write is visible
    to the very next rerun without a cache invalidation dance -- the store
    flushes to disk on every write and is re-read on the next fresh session.
    """
    store = st.session_state.get("alias_store")
    if store is None:
        store = ReviewerAliasStore(reviewer_aliases_path())
        st.session_state.alias_store = store
    return store


def brand_merge_decisions_version() -> str:
    """Digest of every source of brand-merge decisions, for the cache keys below.

    Joins the approved-merges CSV's mtime ("missing" before any offline
    review) with the app store's latest decision id ("none" before any app
    decision), so a decision made in either place is seen on the next rerun.
    """
    if os.path.exists(DEFAULT_DECISIONS_PATH):
        csv_part = str(os.stat(DEFAULT_DECISIONS_PATH).st_mtime_ns)
    else:
        csv_part = "missing"
    version = f"{csv_part}:{review_service().brand_merge_version()}"
    if demo_mode() and not version.endswith(":none"):
        # Each session's store counts its decisions from 1, so the count alone
        # would let two visitors share one cached run. Before a visitor's
        # first decision every run is identical, so visitors share it.
        version = f"{os.path.basename(demo_session_dir())}:{version}"
    return version


@st.cache_data(show_spinner=False)
def clustered_run(
    payload: bytes,
    source_name: str,
    residential_version: str = "",
    reviewer_alias_version: str = "",
    merge_decisions_version: str = "",
):
    """Run the pipeline and the brand clustering over an uploaded/selected CSV,
    once per upload.

    Returns (result, held): the per-row result with the brand_cluster and
    sub_cluster columns, and the Stage 0a merges the veto holds that no
    reviewer has decided yet.

    Cached on the file's bytes plus three versions that are unread inside the
    function and exist only as part of the cache key: the residential source
    snapshot, the reviewer alias table's digest
    (ReviewerAliasStore.fingerprint(); teaching or deleting an alias must
    re-run the file) and the brand-merge decisions' digest
    (brand_merge_decisions_version(); a decision must take effect on the next
    run). Their defaults of "" are what a caller with nothing installed passes.

    Every row is resolved on its own, so the per-row columns are
    process_complaints' (src/pipeline.py process_complaints_with_clusters).
    """
    complaints_df = read_uploaded_csv(payload, source_name)
    missing = {"entered_business_name", "entered_address"} - set(complaints_df.columns)
    if missing:
        raise ValueError(
            f"{source_name} is missing required column(s): {', '.join(sorted(missing))}. "
            "The file needs an 'entered_business_name' and an 'entered_address' column."
        )

    reference_df = load_reference()
    decisions = review_service().brand_merge_decisions()
    pending: list[dict] = []
    clustered: list[dict] = []
    result = process_complaints_with_clusters(
        complaints_df,
        reference_df,
        merge_decisions=decisions,
        pending_merges=pending,
        clustered_out=clustered,
    )
    result = attach_residential_evidence(result)
    result = add_review_columns(result, review_context(REFERENCE_PATH))
    return result, _held_pairs(clustered, undecided(pending, decisions))


def run_pipeline(
    payload: bytes,
    source_name: str,
    residential_version: str = "",
    reviewer_alias_version: str = "",
    merge_decisions_version: str = "",
):
    """The per-row result of clustered_run (cached there)."""
    return clustered_run(
        payload, source_name, residential_version, reviewer_alias_version, merge_decisions_version
    )[0]


def held_brand_merges(
    payload: bytes,
    source_name: str,
    residential_version: str = "",
    reviewer_alias_version: str = "",
    merge_decisions_version: str = "",
) -> list[dict]:
    """The undecided held brand merges of clustered_run (cached there)."""
    return clustered_run(
        payload, source_name, residential_version, reviewer_alias_version, merge_decisions_version
    )[1]


def _held_pairs(clustered: list[dict], pending: list[dict]) -> list[dict]:
    """One dict per held pair, in the order the veto met them: the rule that
    held it, its stems (the key a decision is recorded under) and the entered
    names and addresses seen on each side."""
    names: dict[str, list[str]] = {}
    addresses: dict[str, list[str]] = {}
    for rec in clustered:
        stem = rec["stem_name"]
        if rec["entered_name"] not in names.setdefault(stem, []):
            names[stem].append(rec["entered_name"])
        if rec["entered_address"] not in addresses.setdefault(stem, []):
            addresses[stem].append(rec["entered_address"])

    held = []
    for item in pending:
        seed, cand = item["seed_stem"], item["cand_stem"]
        held.append({
            "stem_a": seed,
            "stem_b": cand,
            "rule": item["reason"],
            "margin": item["margin"],
            "names_a": names.get(seed, []),
            "addresses_a": addresses.get(seed, []),
            "records_a": item["seed_record_count"],
            "names_b": names.get(cand, []),
            "addresses_b": addresses.get(cand, []),
            "records_b": item["cand_record_count"],
        })
    return held


def brand_groups(result: pd.DataFrame) -> pd.DataFrame:
    """Per-brand counts from a clustered result: Brand, Rows, Locations.

    The brand is named by its most common entered name; locations are the
    brand's distinct sub-clusters (Stage 0b), so a chain complained about at
    four addresses shows four. Largest brand first.
    """
    if result.empty or "brand_cluster" not in result.columns:
        return pd.DataFrame(columns=["Brand", "Rows", "Locations"])
    rows = []
    for _, group in result.groupby("brand_cluster", sort=False):
        names = group["entered_business_name"].fillna("").astype(str).str.strip()
        names = names[names != ""]
        label = names.value_counts().index[0] if len(names) else "(no name entered)"
        rows.append({"Brand": label, "Rows": len(group), "Locations": group["sub_cluster"].nunique()})
    frame = pd.DataFrame(rows).sort_values(["Rows", "Locations", "Brand"], ascending=[False, False, True])
    return frame.reset_index(drop=True)


@st.cache_resource
def registry_address_choices(reference_path: str):
    """Address index for the manual search, built once like registry_choices."""
    return normalized_address_index(load_reference())


def search_registry(name: str, address: str = "", limit: int = 8):
    """Top registry rows by name, address or both for a reviewer's manual search."""
    if not normalize_name(name or "") and not (address or "").strip():
        return []
    return search_registry_rows(
        name, address, load_reference(), registry_choices(REFERENCE_PATH),
        registry_address_choices(REFERENCE_PATH), limit=limit,
    )


@st.cache_resource(show_spinner=False)
def load_expired_reference_cached(path: str = EXPIRED_REFERENCE_PATH):
    """Load the expired registry once per session; None when it is not built."""
    return load_expired_reference(path)
