import numpy as np
import pandas as pd
import pytest

from src import fs_scorer as fs


def _planted(n, prior, seed=0):
    """Pairs drawn from a known model: matches favour level 0, non-matches the last level."""
    rng = np.random.default_rng(seed)
    is_match = rng.random(n) < prior
    columns = []
    for levels in fs.FEATURES.values():
        k = len(levels)
        m = np.full(k, 0.1 / (k - 1)); m[0] = 0.9
        u = np.full(k, 0.1 / (k - 1)); u[-1] = 0.9
        columns.append(np.where(is_match, rng.choice(k, n, p=m), rng.choice(k, n, p=u)))
    return np.stack(columns, axis=1), is_match


def test_em_recovers_a_planted_model():
    X, is_match = _planted(20_000, prior=0.2)
    model = fs.fit_em(X)
    assert model.prior == pytest.approx(0.2, abs=0.02)
    assert all(m[0] == pytest.approx(0.9, abs=0.03) for m in model.m)
    assert ((fs.probability(model, X) > 0.5) == is_match).mean() > 0.99


def test_anchored_u_and_prior_are_held_fixed():
    X, _ = _planted(5_000, prior=0.2)
    u = fs.estimate_u(X)
    model = fs.fit_em(X, prior=0.05, prior_fixed=True, u_fixed=u)
    assert model.prior == 0.05
    assert all(np.array_equal(a, b) for a, b in zip(model.u, u))


def test_two_equal_candidates_split_the_probability():
    alone = fs.one_match_probability(np.array([0.999]))
    tied = fs.one_match_probability(np.array([0.999, 0.999]))
    assert alone[0] > 0.99
    assert tied[0] == pytest.approx(tied[1])
    assert tied[0] < 0.5


def test_decide_maps_onto_the_outcome_policy():
    assert fs.decide(0.99, t_high=0.9, t_low=0.3) == "RESOLVE"
    assert fs.decide(0.5, t_high=0.9, t_low=0.3) == "REVIEW"
    assert fs.decide(0.1, t_high=0.9, t_low=0.3) == "NO_MATCH"


@pytest.fixture(scope="module")
def registry():
    return fs.Registry(pd.DataFrame([
        {"entity_id": "BL1", "registered_name": "Zanzibar Quill Bakery", "address_line1": "443 7TH ST NW"},
        {"entity_id": "D2", "registered_name": "Other Shop", "address_line1": "443 7TH ST NW"},
        {"entity_id": "BL3", "registered_name": "Zanzibar Quill Bakery", "address_line1": "900 K ST NE"},
    ]))


def test_candidates_come_by_name_and_by_address(registry):
    assert set(fs.candidates(registry, "Zanzibar Quill Bakery", "443 7th St NW")) == {"BL1", "D2", "BL3"}


def test_compare_levels(registry):
    same = fs.compare(registry, "Zanzibar Quill Bakery", "443 7th St NW", "BL1")
    assert same == {"name": "exact", "rarity": "le3", "house": "match", "street": "name_type",
                    "quadrant": "agree", "suite": "neutral", "source": "BL"}
    elsewhere = fs.compare(registry, "Zanzibar Quill Bakery", "443 7th St NW", "BL3")
    assert elsewhere["house"] == "mismatch" and elsewhere["street"] == "none"
    assert fs.compare(registry, "Zanzibar Quill Bakery", "443 7th St NW", "D2")["source"] == "D"


def test_the_pipeline_never_imports_the_shadow_scorer():
    """Shadow mode: no shipped outcome may depend on this module."""
    import pathlib

    for path in list(pathlib.Path("src").glob("*.py")) + [pathlib.Path("app.py")]:
        if path.name != "fs_scorer.py":
            assert "fs_scorer" not in path.read_text(encoding="utf-8"), path
