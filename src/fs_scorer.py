"""Fellegi-Sunter match scorer, run in shadow beside the rules.

Nothing in the pipeline calls this module; scripts/fs_shadow.py runs it next
to `process_complaints` and reports where the two disagree.

For one complaint, `candidates` gathers registry rows by name (the top
`NAME_CANDIDATES` by token-set ratio) and by address (rows on the entered
street whose house-number range covers the entered number). `compare` turns
each (complaint, candidate) pair into seven categorical levels, computed with
the rules' own helpers from src/disambiguate.py:

    name      exact / >=95 / >=85 / >=70 / lower   (token-set ratio)
    rarity    rarest shared significant token: <=3 rows / <=25 / more / none
    house     match / mismatch / unavailable
    street    name_type / name / none
    quadrant  agree / conflict / unknown
    suite     agree / conflict / neutral
    source    registry id prefix (DSLBD "D", BBL "BL", other)

`fit_em` estimates m (P(level | match)), u (P(level | non-match)) and the
match prior by expectation-maximisation, with no labels, assuming the
features are independent given the match status. `probability` gives the
posterior match probability of a pair. `decide` maps a complaint's best
candidate onto the rules' outcome policy with two thresholds.
"""

from dataclasses import dataclass, field

import numpy as np
from rapidfuzz import fuzz, process

from src.clean_addresses import abbreviate_street_type, parse_address, street_name_with_prefix
from src.clean_names import normalize_name
from src.disambiguate import (
    _base_street_relation,
    _direction_relation,
    _house_number_relation,
    _house_numbers,
    _occupancy_identity,
    _significant_tokens,
    build_address_index,
)

NAME_CANDIDATES = 10
ADDRESS_CANDIDATES = 25

FEATURES = {
    "name": ("exact", "ge95", "ge85", "ge70", "low"),
    "rarity": ("le3", "le25", "common", "none"),
    "house": ("match", "mismatch", "unavailable"),
    "street": ("name_type", "name", "none"),
    "quadrant": ("agree", "conflict", "unknown"),
    "suite": ("agree", "conflict", "neutral"),
    "source": ("D", "BL", "other"),
}
# Levels that start EM as evidence for a match; everything else starts as
# evidence against. Only the starting point: EM moves every value.
_MATCH_LEANING = {"exact", "ge95", "le3", "le25", "match", "name_type", "agree"}


class Registry:
    """The registry indexes one scoring run needs, built once."""

    def __init__(self, reference_df):
        self.frame = reference_df.reset_index(drop=True)
        self.names = {row.entity_id: normalize_name(row.registered_name) for row in self.frame.itertuples(index=False)}
        self.rows = {row.entity_id: row for row in self.frame.itertuples(index=False)}
        self.tokens = {eid: _significant_tokens(row.registered_name) for eid, row in self.rows.items()}
        doc_freq: dict = {}
        for tokens in self.tokens.values():
            for token in tokens:
                doc_freq[token] = doc_freq.get(token, 0) + 1
        self.doc_freq = doc_freq
        self.address_index = build_address_index(self.frame)
        self._parsed: dict = {}

    def parsed(self, entity_id: str) -> dict:
        if entity_id not in self._parsed:
            self._parsed[entity_id] = parse_address(self.rows[entity_id].address_line1)
        return self._parsed[entity_id]


def candidates(registry: Registry, name: str, address: str, extra_ids=()) -> list[str]:
    """Candidate entity ids for one complaint, name candidates first."""
    found = []
    query = normalize_name(name or "")
    if query:
        for _choice, _score, entity_id in process.extract(
            query, registry.names, scorer=fuzz.token_set_ratio, limit=NAME_CANDIDATES
        ):
            found.append(entity_id)
    parsed = parse_address(address or "")
    numbers = _house_numbers(parsed.get("AddressNumber"))
    if numbers and "StreetName" in parsed:
        key = (
            street_name_with_prefix(parsed).upper(),
            abbreviate_street_type(parsed.get("StreetNamePostType", "")).upper(),
        )
        on_block = [
            row.entity_id
            for low, high, _direction, row in registry.address_index.get(key, [])
            if any(low <= n <= high for n in numbers)
        ]
        found.extend(on_block[:ADDRESS_CANDIDATES])
    found.extend(e for e in extra_ids if isinstance(e, str) and e in registry.rows)
    return list(dict.fromkeys(found))


def _name_level(query: str, candidate: str) -> str:
    if query and query == candidate:
        return "exact"
    score = fuzz.token_set_ratio(query, candidate)
    for level, floor in (("ge95", 95), ("ge85", 85), ("ge70", 70)):
        if score >= floor:
            return level
    return "low"


def _rarity_level(entered_tokens: set, candidate_tokens: set, doc_freq: dict) -> str:
    shared = entered_tokens & candidate_tokens
    if not shared:
        return "none"
    rarest = min(doc_freq.get(t, 1) for t in shared)
    return "le3" if rarest <= 3 else "le25" if rarest <= 25 else "common"


def _suite_level(entered_parsed: dict, ref_parsed: dict) -> str:
    entered, ref = _occupancy_identity(entered_parsed), _occupancy_identity(ref_parsed)
    if entered is None or ref is None:
        return "neutral"
    return "agree" if entered == ref else "conflict"


def _source_level(entity_id: str) -> str:
    return "BL" if entity_id.startswith("BL") else "D" if entity_id.startswith("D") else "other"


def compare(registry: Registry, name: str, address: str, entity_id: str) -> dict:
    """The seven comparison levels for one (complaint, candidate) pair."""
    entered_parsed = parse_address(address or "")
    ref_parsed = registry.parsed(entity_id)
    return {
        "name": _name_level(normalize_name(name or ""), registry.names[entity_id]),
        "rarity": _rarity_level(_significant_tokens(name or ""), registry.tokens[entity_id], registry.doc_freq),
        "house": _house_number_relation(
            _house_numbers(entered_parsed.get("AddressNumber")), _house_numbers(ref_parsed.get("AddressNumber"))
        ),
        "street": _base_street_relation(entered_parsed, ref_parsed),
        "quadrant": _direction_relation(entered_parsed, ref_parsed),
        "suite": _suite_level(entered_parsed, ref_parsed),
        "source": _source_level(entity_id),
    }


def encode(levels: list[dict]) -> np.ndarray:
    """Pairs x features matrix of level indexes."""
    return np.array(
        [[FEATURES[f].index(pair[f]) for f in FEATURES] for pair in levels], dtype=np.int64
    ).reshape(len(levels), len(FEATURES))


@dataclass
class Model:
    prior: float
    m: list = field(default_factory=list)  # per feature, P(level | match)
    u: list = field(default_factory=list)  # per feature, P(level | non-match)
    iterations: int = 0

    def weights(self) -> dict:
        """log2 Bayes factor of every level, the readable form of the model."""
        return {
            f: {level: float(np.log2(self.m[i][j] / self.u[i][j])) for j, level in enumerate(FEATURES[f])}
            for i, f in enumerate(FEATURES)
        }


def _initial(prior: float) -> Model:
    m, u = [], []
    for levels in FEATURES.values():
        lean = np.array([3.0 if level in _MATCH_LEANING else 1.0 for level in levels])
        m.append(lean / lean.sum())
        u.append((1 / lean) / (1 / lean).sum())
    return Model(prior=prior, m=m, u=u)


def _log_likelihoods(model: Model, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    log_m = sum(np.log(model.m[i][X[:, i]]) for i in range(X.shape[1]))
    log_u = sum(np.log(model.u[i][X[:, i]]) for i in range(X.shape[1]))
    return log_m + np.log(model.prior), log_u + np.log(1 - model.prior)


def estimate_u(X_random: np.ndarray, smoothing: float = 0.5) -> list:
    """u from random (complaint, registry row) pairs, nearly all non-matches."""
    return [
        (np.bincount(X_random[:, i], minlength=len(levels)) + smoothing)
        / (len(X_random) + smoothing * len(levels))
        for i, levels in enumerate(FEATURES.values())
    ]


def fit_em(X: np.ndarray, prior: float = 0.1, max_iter: int = 200, tol: float = 1e-8, smoothing: float = 0.5,
           u_fixed: list = None, prior_fixed: bool = False) -> Model:
    """Unsupervised Fellegi-Sunter fit. `smoothing` is a pseudo-count per
    level, so a level never observed on one side cannot reach probability 0.

    With `u_fixed` (from `estimate_u`), EM updates only m and the prior.
    Candidate pools are built by name and by address, so free EM can settle on
    "same address" as its latent class instead of "same business"; pinning u
    to random pairs anchors the other class to what a non-match looks like.

    With `prior_fixed`, `prior` is held rather than estimated. Candidates are
    pre-filtered to resemble the complaint, so with u anchored EM otherwise
    calls nearly every candidate a match; a complaint names at most one
    business, which bounds the prior at complaints / candidate pairs.
    """
    model = _initial(prior)
    if u_fixed is not None:
        model.u = list(u_fixed)
    previous = -np.inf
    for iteration in range(1, max_iter + 1):
        a, b = _log_likelihoods(model, X)
        total = np.logaddexp(a, b)
        g = np.exp(a - total)
        m, u = [], []
        for i, levels in enumerate(FEATURES.values()):
            counts_m = np.bincount(X[:, i], weights=g, minlength=len(levels)) + smoothing
            counts_u = np.bincount(X[:, i], weights=1 - g, minlength=len(levels)) + smoothing
            m.append(counts_m / counts_m.sum())
            u.append(u_fixed[i] if u_fixed is not None else counts_u / counts_u.sum())
        new_prior = prior if prior_fixed else float(np.clip(g.mean(), 1e-6, 1 - 1e-6))
        model = Model(prior=new_prior, m=m, u=u, iterations=iteration)
        loglik = float(total.sum())
        if loglik - previous < tol:
            break
        previous = loglik
    return model


def probability(model: Model, X: np.ndarray) -> np.ndarray:
    a, b = _log_likelihoods(model, X)
    return np.exp(a - np.logaddexp(a, b))


def one_match_probability(pair_probabilities: np.ndarray) -> np.ndarray:
    """P(candidate i is THE match), given a complaint names at most one
    business: odds_i / (1 + sum of all candidates' odds). Two candidates that
    score alike split the probability, which is how a tie becomes REVIEW."""
    p = np.clip(pair_probabilities, 1e-12, 1 - 1e-12)
    odds = p / (1 - p)
    return odds / (1 + odds.sum())


def decide(best_probability: float, t_high: float, t_low: float) -> str:
    """The rules' outcome policy: resolve, send to review, or no match."""
    if best_probability >= t_high:
        return "RESOLVE"
    if best_probability >= t_low:
        return "REVIEW"
    return "NO_MATCH"
