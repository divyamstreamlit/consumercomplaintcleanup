"""Local semantic candidate generation over the DC business registry (Net 2).

Net 2 targets one residual the earlier nets can't reach: the right business
*is* in the registry, but under a name whose meaning matches while its
spelling doesn't ("the cupcake shop in georgetown" -> GEORGETOWN CUPCAKE), so
character-level fuzzy matching (rapidfuzz WRatio, src/clean_names.py) misses
it. A small local embedding model ranks real registry rows by meaning, which
means it can only ever *propose* rows that already have a valid entity_id —
it cannot invent an entity the way a generative model could. It runs on this
machine for free, with no API key and no quota.

This module is deliberately only a *candidate generator*. It makes no
resolve/REVIEW decision; the existing address and name guardrails in
src/disambiguate.py do that, exactly as they already do for the deterministic
and Foursquare paths.

STATUS (2026-07-26): the job described above is superseded. Measured against
all five eval sets this layer resolves 0 rows, and on genuinely semantic input
retrieval collapses (recall@20 30%), so registry candidate generation is not
a job it does. ROADMAP.md item 5 repurposes it for CLUSTERING — grouping
complaint strings against each other — where no registry row is proposed and
the guardrail bottleneck below does not apply. Read ROADMAP.md before changing
anything here. If it contributes nothing to clustering either, the roadmap says
delete it and say so in the writeup.

Naming warning: the old scope note here referred to "Task A" (the embedding
build/cache infrastructure) and "Task B" (`resolve_via_embeddings`). Both are
DONE and both labels are retired. They are NOT the same as
docs/tasks/TASK_A_cluster_eval_harness.md and TASK_B_clustering_pass.md, which
are current and unrelated. `resolve_via_embeddings` already exists at module
level and is wired into src/pipeline.py — it is not pending work.

BGE ASYMMETRY — the one thing to keep straight in this file
-----------------------------------------------------------
`bge-small-en-v1.5` is an asymmetric retrieval model: it expects a query
instruction on the **query side only**, never on the corpus side.

  * corpus (registry names, cached here) -> embedded with NO prefix
  * query  (the entered complaint name)  -> embedded WITH `BGE_QUERY_PREFIX`

Prefixing the corpus, or forgetting the prefix on the query, degrades ranking
*silently* — nothing errors, the neighbors just get subtly worse. Both sides
are defined in this module so the pair can't drift apart.
"""

import hashlib
import json
import os

import numpy as np
import pandas as pd

from src.aliases import expand_business_alias
from src.clean_addresses import parse_address
from src.clean_names import normalize_name, token_document_frequency
from src.disambiguate import (
    address_consistency_check,
    build_street_suffix_index,
    conflicts_with_entered_address,
    lacks_distinctive_name_evidence,
)

MODEL_NAME = "BAAI/bge-small-en-v1.5"

EMBEDDINGS_PATH = "data/cache/registry_embeddings.npy"
IDS_PATH = "data/cache/registry_embeddings_ids.json"
FINGERPRINT_PATH = "data/cache/registry_embeddings_fingerprint.json"

# Applied to the *entered* business name at query time, never to the cached
# corpus. See the module docstring.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

EMBED_BATCH_SIZE = 64

# Candidates retrieved per unresolved row. Measured on api_test_cases.csv:
# recall of the expected entity was 8/18 @ K=1, 15/18 @ K=5, and 18/18 @ K=20,
# flat thereafter (docs/NET2_TASKA_RESULTS_2026-07-25.md, removed in 3c9dbb3 --
# `git show 3c9dbb3^:docs/NET2_TASKA_RESULTS_2026-07-25.md`). Retrieval is a
# single matmul against a cached 26 MB matrix, so a wide K is essentially free;
# the guardrails below, not the retrieval depth, are what keep this safe.
EMBEDDING_TOP_K = 20

# A floor on *candidacy*, deliberately not a resolve threshold. The same
# measurements showed absolute cosine cannot separate should-resolve from
# must-block rows — it is in fact inverted (mean top-1 was 0.865 for rows that
# should resolve vs 0.935 for rows that must stay REVIEW), because an exact
# registered name at a wrong address scores higher than a genuine nickname at
# the right one. So this value must never be read as "similar enough to
# resolve"; it only prunes obvious noise from the tail of a K=20 list before
# the address guardrails do the actual deciding. Real semantic matches observed
# in the 0.70-0.95 band; this sits well below that on purpose.
EMBEDDING_MIN_SIMILARITY = 0.60

# A surviving candidate must be tied with the best-scoring candidate to within
# this much cosine, i.e. the address may only *choose among* name matches the
# model rates equally — it may never *rescue* one the model ranked worse.
#
# This is the embedding form of the rule the Foursquare net learned the hard
# way (HANDOFF.md Key Discovery #2 -- only ever trust rank 1, never cascade into
# lower-ranked results). Cascading produced identical false positives here:
# for "Anacostia Medical Supplies" the *correct* registry row ranked #1 at
# 0.944 but was rejected by the name-evidence guard, whereupon the scan
# continued to rank 16 (0.687) and resolved there off nothing but a
# coincidentally-consistent address. Same shape for "Walgreens on the west
# side", where every real Walgreens failed the address check and an unrelated
# specialty-pharmacy branch at rank 5 survived.
#
# A tie window rather than a hard "rank 1 only" because identical registered
# names produce *identical* vectors (STARBUCKS COFFEE x22), so every clone is
# rank-1-equivalent and which one argsort emits first is an artifact of
# registry row order. The window has to stay narrow: measured legitimate
# chain-branch spreads sit around 0.007, while the false positives above sit
# at 0.015-0.257.
EMBEDDING_TIE_EPSILON = 0.01

# Verdicts from address_consistency_check that forbid resolving. Identical to
# the set the Foursquare net refuses on (src/api_resolve.py) — an embedding
# candidate gets no more benefit of the doubt than an API one.
_BLOCKING_VERDICTS = ("street_name_mismatch", "suffix_conflict", "registry_address_unverifiable")


def sentence_transformers_available() -> bool:
    """True if the optional embedding stack is installed.

    Net 2 is strictly additive, so every caller must be able to skip it and
    fall back to prior behaviour rather than crash a batch run — same
    graceful-degradation contract as the Foursquare net's missing-API-key
    path (src/api_resolve.py).
    """
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        return False
    return True


def _select_device() -> str:
    """Prefer Apple Metal (MPS) when available, else CPU.

    Auto-detected rather than hard-coded so the same cache builds on a plain
    CPU machine; the only difference is wall-clock time for the one-time embed.
    """
    try:
        import torch
    except ImportError:
        return "cpu"
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def load_model(model_name: str = None, device: str = None):
    """Load the sentence-transformer, letting the ImportError surface.

    Callers that need to degrade gracefully should gate on
    `sentence_transformers_available()` first; by the time we're loading a
    model we're committed to embedding, and a silent None here would only
    turn into a confusing AttributeError further down.
    """
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name or MODEL_NAME, device=device or _select_device())


def _corpus_from_reference(reference_df) -> tuple[list[str], list[str]]:
    """Return (normalized_names, entity_ids) for the registry rows worth embedding.

    Names go through the pipeline's own `normalize_name` so the corpus is
    spelled the same way every other matcher in this project sees it. Rows
    whose name normalizes to empty are dropped outright: an empty string still
    yields a perfectly valid-looking unit vector, and that vector would sit at
    some arbitrary fixed position in the space, ranking against real queries on
    the strength of nothing at all. Dropping them means the returned ids list
    is parallel to the *matrix rows*, not to `reference_df` — callers must map
    back through ids, never by positional index into the original frame.
    """
    names: list[str] = []
    ids: list[str] = []
    for row in reference_df.itertuples(index=False):
        normalized = normalize_name(row.registered_name)
        if not normalized:
            continue
        names.append(normalized)
        ids.append(row.entity_id)
    return names, ids


def _fingerprint(names: list[str], model_name: str) -> dict:
    """Identify exactly what the cached matrix was built from.

    Hashes the normalized names actually embedded rather than the source file:
    the file's mtime or byte hash can change for reasons that don't affect the
    corpus (a re-export, a touched column we don't read), and — more
    dangerously — a hand-edit could leave file size and mtime looking plausible
    while the names shift underneath a stale matrix. The model name is part of
    the fingerprint too, since vectors from two different models are not
    comparable and swapping models must force a rebuild rather than silently
    mixing spaces.
    """
    digest = hashlib.sha256("\n".join(names).encode("utf-8")).hexdigest()
    return {"n_rows": len(names), "names_sha256": digest, "model": model_name}


def _load_fingerprint(path: str = None) -> dict | None:
    # Paths resolve from module globals inside the body (not as parameter
    # defaults) so tests can monkeypatch the constants after import and have it
    # actually take effect — same pattern as src/api_resolve.py.
    path = path or FINGERPRINT_PATH
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _load_cached(expected: dict) -> tuple[np.ndarray, list[str]] | None:
    """Return the cached (matrix, ids) if it matches `expected`, else None."""
    if _load_fingerprint() != expected:
        return None
    try:
        with open(IDS_PATH, "r", encoding="utf-8") as f:
            ids = json.load(f)
        matrix = np.load(EMBEDDINGS_PATH)
    except (FileNotFoundError, ValueError, json.JSONDecodeError):
        return None
    # A fingerprint match with a shape mismatch means the three cache files got
    # out of sync (an interrupted write, a partial copy). Rebuild rather than
    # serve a matrix whose rows no longer line up with the id list.
    if matrix.ndim != 2 or matrix.shape[0] != len(ids) or len(ids) != expected["n_rows"]:
        return None
    return matrix, ids


def _save_cache(matrix: np.ndarray, ids: list[str], fingerprint: dict) -> None:
    os.makedirs(os.path.dirname(EMBEDDINGS_PATH), exist_ok=True)
    np.save(EMBEDDINGS_PATH, matrix)
    with open(IDS_PATH, "w", encoding="utf-8") as f:
        json.dump(ids, f)
    # Written last, on purpose: the fingerprint is what marks the cache as
    # valid, so if we die partway through the matrix/ids writes the next run
    # sees a missing-or-stale fingerprint and rebuilds, instead of trusting a
    # half-written matrix.
    with open(FINGERPRINT_PATH, "w", encoding="utf-8") as f:
        json.dump(fingerprint, f)


def build_registry_embeddings(
    reference_df,
    model=None,
    force: bool = False,
    show_progress: bool = False,
) -> tuple[np.ndarray, list[str]]:
    """Return (matrix, ids) for the registry, loading from cache when valid.

    `matrix` is float32, shape (n_rows, 384), **unit-normalized** so cosine
    similarity is a plain dot product. `ids` holds the parallel entity_id for
    each row (see `_corpus_from_reference` on why it isn't parallel to
    `reference_df`).

    The corpus is embedded with **no BGE prefix** — see the module docstring.

    Rebuilds only when the registry or model changes (or `force=True`); the
    one-time embed is the expensive step, everything after it is a memory-speed
    dot product. Raises ImportError if a rebuild is needed but the embedding
    stack isn't installed — gate on `sentence_transformers_available()` if you
    need to degrade instead.
    """
    names, ids = _corpus_from_reference(reference_df)
    fingerprint = _fingerprint(names, MODEL_NAME)

    if not force:
        cached = _load_cached(fingerprint)
        if cached is not None:
            return cached

    model = model or load_model()
    matrix = model.encode(
        names,
        batch_size=EMBED_BATCH_SIZE,
        convert_to_numpy=True,
        normalize_embeddings=True,  # unit length => cosine == dot product
        show_progress_bar=show_progress,
    ).astype(np.float32)

    _save_cache(matrix, ids, fingerprint)
    return matrix, ids


def resolve_via_embeddings(
    unresolved_rows,
    reference_df,
    model=None,
    index: tuple = None,
    top_k: int = EMBEDDING_TOP_K,
):
    """Try to resolve REVIEW/NO_MATCH rows by semantic similarity to the registry.

    Returns a DataFrame indexed like `unresolved_rows` with columns entity_id,
    suggested_name, suggested_address, confidence, resolution_notes,
    embedding_lead — populated only where this pass changed something. Callers
    merge it back; an index with no changes means "leave the row as the
    deterministic pipeline left it." Same contract as
    `api_resolve.resolve_via_foursquare`.

    Selection rule — why this is not "take the top hit and check it"
    ----------------------------------------------------------------
    The Foursquare net trusts its provider's rank-1 result because that
    provider did its own name+location ranking. An embedding model ranks on
    *name meaning alone*, and 9.8% of registry rows share a byte-identical
    normalized name (STARBUCKS COFFEE x22, COLONIAL PARKING INC x69). Identical
    strings produce identical vectors, so among clones the "top" hit is decided
    by `argsort` tie-breaking on row order — an artifact of how the CSV was
    written, dressed up as a ranked decision. Taking rank 1 would confidently
    pick an arbitrary branch.

    So instead: retrieve K candidates, run *every one* through the existing
    guardrails, and resolve only if **exactly one** survives. This turns the
    chain problem from a failure into a strength — a wrong-quadrant "STARBUCKS"
    sees all 22 candidates rejected on address (zero survivors -> stays
    REVIEW), while "BP Takoma" at the right address sees exactly one Busboys
    and Poets location survive. The address, not the cosine score, chooses the
    branch. Two or more survivors is genuine ambiguity and surfaces as a lead.

    Resolutions are hard-capped at MEDIUM with resolution_notes="embedding",
    and entity_id always comes from a real registry row — an embedding model
    can only rank rows that exist, so it cannot mint an entity.
    """
    updates = {
        "entity_id": {},
        "suggested_name": {},
        "suggested_address": {},
        "confidence": {},
        "resolution_notes": {},
        "embedding_lead": {},
    }
    if unresolved_rows is None or len(unresolved_rows) == 0:
        return pd.DataFrame(updates)

    model = model or load_model()
    matrix, ids = index if index is not None else build_registry_embeddings(reference_df, model=model)

    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    doc_freq = token_document_frequency(reference_df)
    suffix_index = build_street_suffix_index(reference_df)

    # Alias expansion before embedding, matching what the deterministic matcher
    # and the Foursquare query both do. Measured worth on api_test_cases.csv:
    # recall@5 went 5/18 on the raw entered name to 15/18 expanded. A wrong
    # expansion is safe here for the same reason it is elsewhere — it only adds
    # a candidate, and that candidate still has to clear the address guardrails.
    row_indices = list(unresolved_rows.index)
    queries = [expand_business_alias(name) for name in unresolved_rows["entered_business_name"]]

    # Embed every row in one batched call rather than per-row: the encode is the
    # only non-trivial cost in this pass.
    embeddable = [(i, q) for i, q in zip(row_indices, queries) if normalize_name(q)]
    if not embeddable:
        return pd.DataFrame(updates)
    vectors = embed_queries([q for _i, q in embeddable], model=model)

    # Both sides unit-normalized, so this dot product is cosine similarity.
    scores = vectors @ matrix.T
    k = min(top_k, matrix.shape[0])
    top_idx = np.argpartition(-scores, k - 1, axis=1)[:, :k]

    for pos, (idx, query) in enumerate(embeddable):
        row = unresolved_rows.loc[idx]
        address = row["entered_address"]
        row_scores = scores[pos]

        # Positive address corroboration is mandatory here, in a way it is not
        # on the deterministic path. address_consistency_check is one-sided by
        # design — it returns "ok" when the *entered* side has no parseable
        # street, so that vague/intersection addresses can still resolve off a
        # strong name match. An embedding match is much thinner evidence than a
        # fuzzy one (it can pair strings sharing no characters at all), and the
        # model never sees the address, so the address has to do all the
        # disambiguating work. With no street to check, nothing corroborates
        # the match: "some cvs in dc" @ "DC" otherwise resolved to one
        # arbitrary CVS of ~47.
        if "StreetName" not in parse_address(address):
            continue

        candidates = sorted(
            ((int(j), float(row_scores[j])) for j in top_idx[pos]),
            key=lambda pair: -pair[1],
        )
        best_score = candidates[0][1] if candidates else 0.0

        survivors = []
        for j, score in candidates:
            if score < EMBEDDING_MIN_SIMILARITY:
                continue
            ref_row = reference_by_id.get(ids[j])
            if ref_row is None:
                continue
            # Semantic neighbours can share nothing but generic vocabulary
            # ("... DELI", "... GROUP"). Same bar the deterministic path
            # applies to its own name-only matches.
            if lacks_distinctive_name_evidence(query, ref_row, doc_freq):
                continue
            if address_consistency_check(address, ref_row.address_line1, suffix_index) in _BLOCKING_VERDICTS:
                continue
            if conflicts_with_entered_address(address, ref_row, reference_df):
                continue
            survivors.append((ref_row, score))

        # Ambiguity is judged over *every* guardrail-surviving candidate, and
        # the tie test is applied only to the winner. Filtering by the tie
        # window first would be a bug: dropping a second survivor because it
        # scored slightly lower would manufacture uniqueness out of genuine
        # ambiguity, turning a lead into a resolution.
        if len(survivors) == 1 and best_score - survivors[0][1] <= EMBEDDING_TIE_EPSILON:
            ref_row, score = survivors[0]
            updates["entity_id"][idx] = ref_row.entity_id
            updates["suggested_name"][idx] = ref_row.registered_name
            updates["suggested_address"][idx] = ref_row.address_line1
            updates["confidence"][idx] = "MEDIUM"
            updates["resolution_notes"][idx] = "embedding"
        elif survivors:
            # Several registry rows are both semantically plausible and
            # address-consistent. That is real ambiguity, not something a
            # similarity score should break — hand the reviewer the shortlist.
            updates["embedding_lead"][idx] = "; ".join(
                f"{r.registered_name} [{r.entity_id}] ({s:.2f})" for r, s in survivors[:5]
            )

    return pd.DataFrame(updates)


def embed_queries(names: list[str], model=None) -> np.ndarray:
    """Embed entered business names for search, applying the BGE query prefix.

    The query-side counterpart to `build_registry_embeddings`. Names are put
    through the same `normalize_name` as the corpus so the two sides differ
    only by the instruction prefix, which is the one difference BGE actually
    wants. Returns a unit-normalized float32 matrix, so scoring against the
    registry matrix is `queries @ registry_matrix.T`.
    """
    model = model or load_model()
    prefixed = [BGE_QUERY_PREFIX + normalize_name(name) for name in names]
    return model.encode(
        prefixed,
        batch_size=EMBED_BATCH_SIZE,
        convert_to_numpy=True,
        normalize_embeddings=True,
    ).astype(np.float32)
