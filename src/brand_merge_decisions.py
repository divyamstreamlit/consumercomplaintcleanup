"""Read-only loader for reviewer decisions on low-confidence brand merges.

Loads `data/reference/approved_brand_merges.csv` into a
`frozenset({stem_a, stem_b}) -> "APPROVED" | "REJECTED"` lookup consulted by
Stage 0a's merge veto (`src/clustering.py`, `cluster_records`).

The veto demotes a merge whose score cleared the floor by only a narrow margin
from *applied* to *proposed*: the two stems stay in separate brand clusters and
the pair is emitted for human review instead. This file is how a review comes
back:

    APPROVED   apply the merge on the next run despite the narrow margin
    REJECTED   never apply it, even if a future scoring change would clear
               the veto on its own

A pair with no row here stays vetoed, which is the safe direction on this data
-- a wrong merge inflates a count that supports action against a business,
while a missed merge leaves the data as it already is (EVAL.md).

Fails closed, on purpose, and never partially: an unparseable CSV, a missing
required column, a blank stem, an unrecognised decision value, or one pair
carrying two different decisions each produce an *empty* lookup plus exactly
one warning. A consumer that gets `{}` back behaves identically to one that
never had a decisions file, which leaves every uncertain merge queued for
review rather than applied on unreadable data.

A **missing file is not an error and warns nothing** -- "no merges reviewed
yet" is the expected initial state, and the veto is fully functional without
it. This is the one place this module deliberately differs from
`src/entity_group_mapping.py`, where a missing file silently disables a
resolution path and therefore does warn.
"""

import csv
import os
import warnings

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DECISIONS_PATH = os.path.join(
    _ROOT, "data", "reference", "approved_brand_merges.csv"
)

REQUIRED_COLUMNS = ("stem_a", "stem_b", "decision", "reviewer_notes", "decided_at_build")
VALID_DECISIONS = ("APPROVED", "REJECTED")


class BrandMergeDecisionsLoadWarning(RuntimeWarning):
    """Emitted exactly once per failed load, explaining why reviewer decisions
    are not being applied for this run."""


def _disabled(message: str) -> dict:
    warnings.warn(
        f"Brand-merge decisions disabled: {message} "
        "Every low-margin merge stays vetoed and queued for review for this "
        "call, which is the same behavior as having no decisions file.",
        BrandMergeDecisionsLoadWarning,
        stacklevel=3,
    )
    return {}


def merge_key(stem_a: str, stem_b: str) -> frozenset:
    """The order-independent key for a stem pair.

    Which stem is the seed and which is the candidate depends on corpus
    frequency, so it can flip between runs on the same underlying pair. The key
    must not.
    """
    return frozenset((stem_a, stem_b))


def load_merge_decisions(path: str = DEFAULT_DECISIONS_PATH) -> dict:
    """Load `frozenset({stem_a, stem_b}) -> decision` from an approved-merges CSV.

    Returns `{}` (no decisions, so every low-margin merge stays vetoed) on any
    of the following, each reported via exactly one
    `BrandMergeDecisionsLoadWarning`:
      - the file cannot be parsed as CSV;
      - a required column is missing;
      - `stem_a` or `stem_b` is blank on any row;
      - `decision` is anything other than exactly "APPROVED" or "REJECTED";
      - the same stem pair appears twice with different decisions.

    A missing file returns `{}` with no warning. The same pair repeated with
    the *same* decision is accepted -- that is a duplicate, not a conflict.
    """
    if not os.path.exists(path):
        return {}

    try:
        with open(path, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            fieldnames = reader.fieldnames or []
            rows = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return _disabled(f"{path!r} could not be read as CSV ({exc}).")

    missing = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
    if missing:
        return _disabled(f"{path!r} is missing required column(s) {missing}.")

    decisions: dict = {}
    for row in rows:
        stem_a = (row.get("stem_a") or "").strip()
        stem_b = (row.get("stem_b") or "").strip()
        decision = (row.get("decision") or "").strip()

        if not stem_a or not stem_b:
            return _disabled(f"{path!r} has a row with a blank stem_a or stem_b.")
        if decision not in VALID_DECISIONS:
            return _disabled(
                f"{path!r} has decision {decision!r} for {stem_a!r}/{stem_b!r}; "
                f"only {' and '.join(VALID_DECISIONS)} are recognised."
            )

        key = merge_key(stem_a, stem_b)
        if key in decisions and decisions[key] != decision:
            return _disabled(
                f"{path!r} gives {sorted(key)} both {decisions[key]} and "
                f"{decision} (a pair cannot be approved and rejected at once)."
            )
        decisions[key] = decision

    return decisions


def combine_decisions(file_decisions: dict, store_decisions: dict) -> dict:
    """The CSV's decisions overlaid with the reviewer app's. Where both decide
    the same pair, the app's answer wins: it is the later one, since the CSV is
    built offline from a queue that predates the app's decisions."""
    return {**file_decisions, **store_decisions}


def undecided(pending: list[dict], decisions: dict) -> list[dict]:
    """The proposals still waiting for a reviewer.

    Stage 0a reports a pair a reviewer REJECTED as pending with reason
    "reviewer_rejected" so the veto stays visible in its own log; a list of
    work for a reviewer must not offer it again. An APPROVED pair is applied,
    so it never reaches `pending`, but is dropped here too for safety.
    """
    return [p for p in pending if merge_key(p["seed_stem"], p["cand_stem"]) not in decisions]
