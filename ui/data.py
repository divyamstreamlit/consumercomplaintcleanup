"""Data access for the reviewer app: paths, cached loaders and the cached pipeline run.

Everything here is cached or session-held so that working the queue does not
re-run the pipeline on every click -- Streamlit reruns the whole script per
interaction. The matching, routing and registry-search logic itself lives in
src/; this module supplies it with the registry, the residential index and
the reviewer's alias store.
"""

import os

import pandas as pd
import streamlit as st

from src import llm_review
from src.brand_merge_decisions import DEFAULT_DECISIONS_PATH, load_merge_decisions
from src.clean_names import normalize_name
from src.clustering import cluster_records
from src.expired_lane import EXPIRED_REFERENCE_PATH, load_expired_reference
from src.pipeline import process_complaints
from src.registry_search import normalized_name_index, search_registry_names
from src.residential_evidence import (
    attach_residential_evidence as attach_residential_evidence_with_index,
)
from src.residential_sources import RESIDENTIAL_SOURCE_PATHS
from src.residential_sources import build_index as build_residential_index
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


def reviewer_aliases_path() -> str:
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
def review_service() -> Service:
    """The decision and evidence store (src/service.py), opened once per
    process. The first open imports the JSON decisions in
    output/review_decisions/; a corrupt store stops the app with an error
    rather than opening empty."""
    return open_service(load_reference(), REFERENCE_PATH)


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


@st.cache_data(show_spinner=False)
def run_pipeline(
    payload: bytes,
    source_name: str,
    residential_version: str = "",
    reviewer_alias_version: str = "",
):
    """Run the pipeline over an uploaded/selected CSV.

    Cached on the file's bytes, so re-running the same file is free.

    `reviewer_alias_version` is a digest of the installed reviewer alias table
    (ReviewerAliasStore.fingerprint()). It is unread inside this function and
    exists only as part of the cache key: teaching or deleting an alias changes
    the digest, which is what makes the file re-run instead of returning the
    result computed before the alias existed. Its default of "" is the digest
    a caller passes when no aliases are installed, so an unchanged store keeps
    hitting the same cache entry as before this parameter was added.
    """
    complaints_df = read_uploaded_csv(payload, source_name)
    missing = {"entered_business_name", "entered_address"} - set(complaints_df.columns)
    if missing:
        raise ValueError(
            f"{source_name} is missing required column(s): {', '.join(sorted(missing))}. "
            "The file needs an 'entered_business_name' and an 'entered_address' column."
        )

    reference_df = load_reference()
    result = process_complaints(complaints_df, reference_df)
    result = attach_residential_evidence(result)
    return add_review_columns(result, review_context(REFERENCE_PATH))


def brand_merge_decisions_version() -> str:
    """Digest of the reviewer decisions file's state, for the cache key below.

    Changes when the file is written, so a reviewer's new decision is seen on
    the next rerun; "missing" is the normal state before any review.
    """
    if not os.path.exists(DEFAULT_DECISIONS_PATH):
        return "missing"
    return str(os.stat(DEFAULT_DECISIONS_PATH).st_mtime_ns)


@st.cache_data(show_spinner=False)
def held_brand_merges(payload: bytes, source_name: str, decisions_version: str = "") -> list[dict]:
    """Stage 0a's proposed-but-not-applied brand merges for an uploaded file.

    Runs the clustering pass the batch matcher does not use (process_complaints
    never calls cluster_records), so the result describes what the merge veto
    would hold, not anything the matches on the page withheld. Returns one dict
    per held pair, in the order the veto met them, with the rule that held it
    and the entered names and addresses seen on each side.
    """
    complaints_df = read_uploaded_csv(payload, source_name)
    records = [
        {
            "row_id": str(idx),
            "entered_name": str(row.get("entered_business_name", "") or ""),
            "entered_address": str(row.get("entered_address", "") or ""),
        }
        for idx, row in complaints_df.iterrows()
    ]
    pending: list[dict] = []
    clustered = cluster_records(
        records,
        merge_decisions=load_merge_decisions(DEFAULT_DECISIONS_PATH),
        pending_merges=pending,
    )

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


def search_registry(query: str, limit: int = 8):
    """Top registry rows by name for a reviewer's manual search."""
    if not normalize_name(query):
        return []
    return search_registry_names(
        query, load_reference(), registry_choices(REFERENCE_PATH), limit=limit
    )


@st.cache_resource(show_spinner=False)
def load_expired_reference_cached(path: str = EXPIRED_REFERENCE_PATH):
    """Load the expired registry once per session; None when it is not built."""
    return load_expired_reference(path)
