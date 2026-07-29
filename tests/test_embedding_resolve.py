"""Tests for the Net 2 embedding pass.

No model is ever loaded and nothing is downloaded: a FakeModel returns fixed
vectors and the registry "index" is handed in directly via `index=`, so these
exercise the selection/guardrail logic rather than BGE's ranking quality.
Mirrors the mocking approach in tests/test_api_resolve.py.
"""

import numpy as np
import pandas as pd
import pytest

from src.embedding_resolve import EMBEDDING_MIN_SIMILARITY, resolve_via_embeddings


class FakeModel:
    """Returns a caller-supplied vector per query, in call order.

    `encode` is the only surface resolve_via_embeddings touches, so this is the
    whole mock. Vectors are unit-normalized to match what the real model
    produces (the code relies on that for dot-product == cosine).
    """

    def __init__(self, vectors):
        self._vectors = [np.asarray(v, dtype=np.float32) for v in vectors]
        self.calls = []

    def encode(self, texts, **kwargs):
        self.calls.append(list(texts))
        out = np.vstack([self._unit(v) for v in self._vectors[: len(texts)]])
        return out

    @staticmethod
    def _unit(v):
        norm = np.linalg.norm(v)
        return v / norm if norm else v


def _ref(rows):
    return pd.DataFrame(
        [
            {
                "entity_id": e,
                "registered_name": n,
                "address_line1": a,
                "city": "Washington",
                "state": "DC",
                "zip": "20001",
                "business_type": "Retail",
            }
            for e, n, a in rows
        ]
    )


def _unresolved(rows):
    return pd.DataFrame(
        [{"entered_business_name": n, "entered_address": a} for n, a in rows],
        index=[i for i, _ in enumerate(rows)],
    )


def _no_resolution(out, idx=0):
    """True if the pass wrote no entity_id for `idx`.

    Checking `idx not in out["entity_id"]` would test *index* membership, which
    silently passes/fails for the wrong reason once a lead has created the row
    with a NaN entity_id — the value is what matters here.
    """
    if "entity_id" not in out.columns or idx not in out.index:
        return True
    return pd.isna(out["entity_id"].get(idx))


def _index(vectors, ids):
    matrix = np.vstack([np.asarray(v, dtype=np.float32) / np.linalg.norm(v) for v in vectors])
    return matrix, ids


# Two registry rows sharing an identical name at different addresses — the
# chain case that motivated the unique-survivor rule.
CHAIN_REF = _ref(
    [
        ("B001", "BUSBOYS AND POETS", "235 CARROLL ST NW"),
        ("B002", "BUSBOYS AND POETS", "2004 MARTIN LUTHER KING JR AVE SE"),
        ("B003", "UNRELATED HOLDINGS LLC", "900 F ST NW"),
    ]
)
# Identical vectors for the two clones, exactly as the real model would produce
# for two identical strings.
CHAIN_INDEX = _index([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]], ["B001", "B002", "B003"])


def test_resolves_at_medium_when_exactly_one_candidate_survives():
    ref = _ref([("B001", "COMPASS COFFEE", "1535 7TH ST NW"), ("B002", "OTHER LLC", "900 F ST NW")])
    index = _index([[1.0, 0.0], [0.0, 1.0]], ["B001", "B002"])
    rows = _unresolved([("Compass Coffee", "1535 7th St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert out["entity_id"][0] == "B001"
    # Hard cap: an embedding match is never HIGH, however similar the vectors.
    assert out["confidence"][0] == "MEDIUM"
    assert out["resolution_notes"][0] == "embedding"


def test_identical_chain_names_do_not_resolve_when_address_matches_neither():
    """The clone-tie guard: argsort would hand back B001 purely because it sits
    on a lower row, which would look like a decision but is registry ordering."""
    rows = _unresolved([("Busboys and Poets", "1 Nowhere Blvd NW")])

    out = resolve_via_embeddings(rows, CHAIN_REF, model=FakeModel([[1.0, 0.0]]), index=CHAIN_INDEX)

    assert _no_resolution(out)
    assert 0 not in out.get("confidence", {})


def test_identical_chain_names_resolve_to_the_branch_the_address_selects():
    """Same clones, same tied vectors — but now the address picks the winner."""
    rows = _unresolved([("Busboys and Poets", "2004 Martin Luther King Jr Ave SE")])

    out = resolve_via_embeddings(rows, CHAIN_REF, model=FakeModel([[1.0, 0.0]]), index=CHAIN_INDEX)

    assert out["entity_id"][0] == "B002"
    assert out["confidence"][0] == "MEDIUM"


def test_street_name_mismatch_blocks_resolution():
    ref = _ref([("B001", "COMPASS COFFEE", "1535 7TH ST NW")])
    index = _index([[1.0, 0.0]], ["B001"])
    rows = _unresolved([("Compass Coffee", "1535 K St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)


def test_junk_registry_address_blocks_resolution():
    """registry_address_unverifiable — nothing corroborates the name match, so a
    MEDIUM resolution has no real street to stand on (same bar as the API net)."""
    ref = _ref([("B001", "GREEK DELI", "0 NW")])
    index = _index([[1.0, 0.0]], ["B001"])
    rows = _unresolved([("Greek Deli", "1143 New Hampshire Ave NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)


def test_multiple_survivors_surface_as_lead_not_a_resolution():
    ref = _ref(
        [
            ("B001", "COMPASS COFFEE", "1535 7TH ST NW"),
            ("B002", "COMPASS ROASTERS", "1535 7TH ST NW"),
        ]
    )
    index = _index([[1.0, 0.0], [0.99, 0.1]], ["B001", "B002"])
    rows = _unresolved([("Compass Coffee", "1535 7th St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)
    assert "B001" in out["embedding_lead"][0] and "B002" in out["embedding_lead"][0]


def test_candidates_below_the_similarity_floor_are_ignored():
    ref = _ref([("B001", "COMPASS COFFEE", "1535 7TH ST NW")])
    # Orthogonal to the query -> similarity 0.0, far under the floor.
    index = _index([[0.0, 1.0]], ["B001"])
    rows = _unresolved([("Compass Coffee", "1535 7th St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)
    assert EMBEDDING_MIN_SIMILARITY > 0


def test_generic_token_only_overlap_does_not_resolve(monkeypatch):
    """A semantic neighbour sharing nothing but generic vocabulary is not
    brand evidence — reuses lacks_distinctive_name_evidence."""
    ref = _ref([("B001", "SANDWICHES BY PHILLIP", "77 K ST NE")])
    index = _index([[1.0, 0.0]], ["B001"])
    rows = _unresolved([("Potbelly Sandwich Shop", "77 K St NE")])
    monkeypatch.setattr(
        "src.embedding_resolve.lacks_distinctive_name_evidence", lambda *a, **k: True
    )

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)


def test_vague_entered_address_blocks_resolution():
    """No parseable street means nothing corroborates the match. The model
    never sees addresses, so with no address the row is name-evidence only —
    "some cvs in dc" otherwise picked one arbitrary CVS out of ~47."""
    ref = _ref([("B001", "DISTRICT OF COLUMBIA CVS PHARMACY LLC", "6 7 DUPONT CIR NW")])
    index = _index([[1.0, 0.0]], ["B001"])
    rows = _unresolved([("some cvs in dc", "DC")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)


def test_address_may_not_rescue_a_worse_ranked_name_match():
    """The rank-1 candidate is rejected on address; a clearly worse-scoring one
    is address-consistent. Resolving there would be the cascade bug the
    Foursquare net already hit (HANDOFF Key Discovery #2)."""
    ref = _ref(
        [
            ("B001", "COMPASS COFFEE", "1535 7TH ST NW"),
            ("B002", "COMPASS ROASTERY", "900 F ST NW"),
        ]
    )
    # B001 scores 1.0, B002 well below the tie window.
    index = _index([[1.0, 0.0], [0.80, 0.60]], ["B001", "B002"])
    rows = _unresolved([("Compass Coffee", "900 F St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)


def test_tie_window_does_not_manufacture_uniqueness():
    """Two candidates survive the guardrails but only one is tied at the top.
    Ambiguity must be judged over *all* survivors — filtering by the tie window
    first would drop the second and turn a lead into a false resolution."""
    ref = _ref(
        [
            ("B001", "COMPASS COFFEE", "900 F ST NW"),
            ("B002", "COMPASS ROASTERY", "900 F ST NW"),
        ]
    )
    index = _index([[1.0, 0.0], [0.80, 0.60]], ["B001", "B002"])
    rows = _unresolved([("Compass Coffee", "900 F St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    assert _no_resolution(out)
    assert "B002" in out["embedding_lead"][0]


def test_alias_expansion_is_applied_to_the_query():
    ref = _ref([("B001", "BUSBOYS AND POETS", "235 CARROLL ST NW")])
    index = _index([[1.0, 0.0]], ["B001"])
    rows = _unresolved([("BP Takoma", "235 Carroll St NW")])
    model = FakeModel([[1.0, 0.0]])

    resolve_via_embeddings(rows, ref, model=model, index=index)

    encoded = model.calls[0][0]
    assert "BUSBOYS" in encoded.upper()


def test_empty_input_returns_empty_updates():
    ref = _ref([("B001", "COMPASS COFFEE", "1535 7TH ST NW")])
    out = resolve_via_embeddings(_unresolved([]), ref, model=FakeModel([]), index=_index([[1.0, 0.0]], ["B001"]))
    assert out.empty or out["entity_id"].empty


def test_blank_name_is_skipped_without_embedding():
    ref = _ref([("B001", "COMPASS COFFEE", "1535 7TH ST NW")])
    index = _index([[1.0, 0.0]], ["B001"])
    model = FakeModel([[1.0, 0.0]])

    out = resolve_via_embeddings(_unresolved([("", "1535 7th St NW")]), ref, model=model, index=index)

    assert model.calls == []  # never embedded
    assert _no_resolution(out)


def test_entity_ids_always_come_from_the_registry():
    """An embedding can only rank rows that exist, so it cannot mint an id —
    asserted explicitly since this is Net 2's core safety property."""
    ref = _ref([("B001", "COMPASS COFFEE", "1535 7TH ST NW")])
    index = _index([[1.0, 0.0]], ["B001"])
    rows = _unresolved([("Compass Coffee", "1535 7th St NW")])

    out = resolve_via_embeddings(rows, ref, model=FakeModel([[1.0, 0.0]]), index=index)

    resolved = out["entity_id"].dropna()
    assert len(resolved) == 1
    assert set(resolved) <= set(ref["entity_id"])
