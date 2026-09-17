"""Bind `src/config.py`'s quoted document frequencies to the registry they claim.

WHY THIS FILE EXISTS. Twenty document-frequency figures are quoted in
`src/config.py`'s comments to justify the constants around them. They are prose,
they are load-bearing, and until this file they were unguarded. Nine of the
twenty had drifted (MEASURED 2026-09-07, re-derived from the current 18,048-row
`data/reference/dc_businesses.csv`) and nothing reported it. `src/config.py`'s
own header conceded the problem -- "Do not trust a document-frequency claim in
this file that is not dated 2026-07-26 or later" -- which asks a human to
distrust the file rather than making the file trustworthy.

`src/config.py` is also the single most-recurring site in
`docs/DIAGNOSIS_FAILURE_CATALOGUE.md` (rows 15-18), and three of those four are
this identical shape: a figure quoted in a comment, measured against a registry
that no longer exists.

THE COMMENT IS THE ORACLE, not a table in this file. Each checked figure lives
between `# [df-claims]` and `# [/df-claims]` markers in `src/config.py`, and the
test parses them out of the file itself. A transcribed copy here would introduce
exactly the drift this file exists to catch: the copy and the comment could
diverge and both tests would still pass. Line numbers are deliberately not used
either -- they move whenever anything above them is edited.

WHAT EACH TEST IS FOR, because the two are not interchangeable:

  * `test_documented_document_frequencies_match_the_registry` protects the
    *prose*. It re-derives every marked figure and fails on any mismatch.
  * `test_documented_tokens_are_classified_by_the_branch_the_comments_claim`
    protects the *behaviour*. It asserts which branch of `is_generic_token`
    decides each token, which is the thing a drift could actually change.

MEASURED 2026-09-07, and it corrects the brief that asked for this file
(`docs/tasks/TASK_DOCDRIFT1_constant_and_veto_drift_guards.md` §3): the brief
specified asserting `is_generic_token("WORK") is False`, reasoning that WORK
sits under `GENERIC_TOKEN_MIN_ROWS`. It is True. `is_generic_token`
(`src/clean_names.py:337`) short-circuits on list membership *before* it reaches
the frequency floor at `:339`, and WORK is in `COMMON_NONBRAND_WORDS` while SHAW
and PETWORTH are in `DC_NEIGHBORHOOD_WORDS`.

The same measurement re-aims this file's value. The brief argued the guard
catches "the tenth drift, the one that does cross 15 and silently changes what
`is_generic_token` returns". For all nine drifted tokens that is false: every one
of the nine is on a list, so the frequency floor is never consulted and their
counts could drift to anything without moving a classification. The seven tokens
whose frequency genuinely decides them -- CVS, STARBUCKS, SAFEWAY, TARGET,
SUBWAY, WALGREENS, MCDONALD -- are exactly the seven that did *not* drift. The
frequency-decided group below is therefore where the behavioural guard lives;
the list-decided group is a prose guard plus a tripwire for anyone removing a
token from a list.

EXACT ASSERTIONS, NOT TOLERANCES. A tolerance would turn this guard back into a
claim nobody checks. Going red on a registry rebuild is correct behaviour: a
rebuild is precisely when these figures must be re-derived, which
`src/config.py`'s STATUS block already instructs ("re-derive these from freshly
measured document frequencies rather than adjusting them by argument").
"""

import re

import pandas as pd
import pytest

from src.clean_addresses import STATE_NAMES
from src.clean_names import is_generic_token, token_document_frequency
from src.config import (
    COMMON_NONBRAND_WORDS,
    DC_NEIGHBORHOOD_WORDS,
    GENERIC_TOKEN_MIN_ROWS,
)

CONFIG_PATH = "src/config.py"
REGISTRY_PATH = "data/reference/dc_businesses.csv"
# The registry size every figure in src/config.py was last measured against.
# Raise it ONLY in the same commit that re-derives those figures, never to get
# a rebuild past this guard -- that is the drift the guard exists to catch.
# Raised from 18,048 on 2026-09-16 by the BBL refresh, which added 1,005 net
# rows; all twenty marked figures were re-derived against the new file in that
# commit and twelve of them moved. See docs/tasks/TASK_11_registry_adoption.md.
REGISTRY_ROWS = 19_053

# How many TOKEN/count pairs src/config.py is expected to mark. Asserted rather
# than derived so that deleting a marked claim fails here instead of silently
# shrinking the guard's coverage.
EXPECTED_CLAIM_COUNT = 20

_CLAIM_BLOCK = re.compile(r"#\s*\[df-claims\](.*?)#\s*\[/df-claims\]", re.DOTALL)
_CLAIM_PAIR = re.compile(r"\b([A-Z][A-Z]+)\s+(\d+)\b")


def _documented_frequencies() -> dict[str, int]:
    """Every `TOKEN <count>` pair src/config.py marks as a checked claim.

    Reads the file as text on purpose. Importing the module would only give the
    constants, and the constants are not what drifts -- the prose justifying
    them is.
    """
    source = open(CONFIG_PATH, encoding="utf-8").read()
    blocks = _CLAIM_BLOCK.findall(source)
    assert blocks, (
        f"No `# [df-claims]` ... `# [/df-claims]` block found in {CONFIG_PATH}. "
        "Either the markers were removed or renamed -- restore them, because "
        "without them nothing checks the figures quoted in that file."
    )

    claims: dict[str, int] = {}
    for block in blocks:
        for token, count in _CLAIM_PAIR.findall(block):
            assert token not in claims, (
                f"{token} is claimed twice inside the marked blocks of "
                f"{CONFIG_PATH}, with values {claims[token]} and {count}. One "
                "claim per token -- a superseded figure belongs outside the "
                "markers, in the dated correction note."
            )
            claims[token] = int(count)
    return claims


@pytest.fixture(scope="module")
def documented():
    claims = _documented_frequencies()
    assert len(claims) == EXPECTED_CLAIM_COUNT, (
        f"{CONFIG_PATH} marks {len(claims)} document-frequency claims, expected "
        f"{EXPECTED_CLAIM_COUNT}: {sorted(claims)}. Adding a claim is fine -- "
        "raise EXPECTED_CLAIM_COUNT in the same commit so the new figure is "
        "deliberately covered rather than accidentally so."
    )
    return claims


@pytest.fixture(scope="module")
def doc_freq():
    """Document frequency over the real registry, via the production call path.

    `token_document_frequency` is what `src/pipeline.py:149` calls, so this is
    the basis the pipeline actually classifies against rather than a
    re-implementation of it.
    """
    registry = pd.read_csv(REGISTRY_PATH)
    assert len(registry) == REGISTRY_ROWS, (
        f"{REGISTRY_PATH} holds {len(registry)} rows, not {REGISTRY_ROWS}. Every "
        "figure in src/config.py was measured at 18,048 rows -- re-derive them "
        "rather than adjusting this assertion."
    )
    return token_document_frequency(registry)


def test_documented_document_frequencies_match_the_registry(documented, doc_freq):
    """Every marked figure in src/config.py still matches the registry.

    Reports *all* mismatches in one message rather than stopping at the first,
    because a registry rebuild moves many figures at once and fixing them one
    test run at a time is the slow path.
    """
    mismatches = [
        f"  {token}: src/config.py says {claimed}, registry says "
        f"{doc_freq.get(token, 0)}"
        for token, claimed in sorted(documented.items())
        if doc_freq.get(token, 0) != claimed
    ]
    assert not mismatches, (
        f"{len(mismatches)} of {len(documented)} document-frequency claims in "
        "src/config.py no longer match the registry:\n"
        + "\n".join(mismatches)
        + "\n\nCorrect the comments with a dated note and leave the original "
        "figures readable, per src/config.py's own idiom. Do not silence this "
        "by widening the assertion."
    )


def test_documented_tokens_are_classified_by_the_branch_the_comments_claim(
    documented, doc_freq
):
    """The branch of is_generic_token deciding each token is the expected one.

    This is the assertion that protects behaviour. `is_generic_token` returns
    True for anything on DC_NEIGHBORHOOD_WORDS, COMMON_NONBRAND_WORDS or
    STATE_NAMES (src/clean_names.py:337) and only then consults the frequency
    floor (`:339`). So a documented token is governed either by membership or by
    frequency, never both, and moving between the two changes what a drift can
    do to it.
    """
    on_a_list = DC_NEIGHBORHOOD_WORDS | COMMON_NONBRAND_WORDS | set(STATE_NAMES)
    list_decided = {t for t in documented if t in on_a_list}
    frequency_decided = set(documented) - list_decided

    # Preconditions, so neither assertion below can pass vacuously on an empty
    # group. MEASURED 2026-09-07: 13 list-decided, 7 frequency-decided.
    assert len(list_decided) == 13, sorted(list_decided)
    assert len(frequency_decided) == 7, sorted(frequency_decided)

    # Membership decides these regardless of count, so their figures justify
    # prose only. SHAW 11, PETWORTH 3 and WORK 11 sit under the floor and are
    # still generic -- the list is what makes them so.
    not_generic = sorted(t for t in list_decided if not is_generic_token(t, doc_freq))
    assert not not_generic, (
        f"{not_generic} are on a src/config.py list but is_generic_token calls "
        "them non-generic. The membership branch at src/clean_names.py:337 has "
        "changed shape; this is a match-decision change, not a stale comment."
    )

    # The frequency-decided seven are the real exposure: distinctive brand
    # tokens held non-generic only by sitting under the floor. src/config.py
    # calls them "all comfortably below 15".
    over_the_floor = {
        token: doc_freq.get(token, 0)
        for token in sorted(frequency_decided)
        if doc_freq.get(token, 0) >= GENERIC_TOKEN_MIN_ROWS
    }
    assert not over_the_floor, (
        f"These brand tokens have crossed GENERIC_TOKEN_MIN_ROWS = "
        f"{GENERIC_TOKEN_MIN_ROWS}: {over_the_floor}. is_generic_token now calls "
        "them generic vocabulary, so they stop counting as evidence that two "
        "businesses are related. Re-measure Tier A before touching the comment."
    )
    still_brands = sorted(t for t in frequency_decided if is_generic_token(t, doc_freq))
    assert not still_brands, (
        f"{still_brands} are documented as distinctive brand tokens but "
        "is_generic_token calls them generic. If one was added to a list in "
        "src/config.py, say so in that list's comment -- the guard on its "
        "frequency stops meaning anything once membership decides it."
    )
