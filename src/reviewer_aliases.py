"""Reviewer-authored nickname → canonical-name entries, persisted as JSON.

`src/aliases.py` ships seven hand-curated entries. Adding an eighth means
editing source and redeploying, so a reviewer who expands "CYM" for the
fortieth time teaches the tool nothing. This module is the writable half of
that table: a reviewer records the expansion once, it is installed as an
overlay on the curated table, and every later run of that nickname gets the
same head start the curated seven get.

WHAT A REVIEWER ALIAS CAN AND CANNOT DO -- the safety argument for letting a
non-engineer write into the matching path at all:

An alias supplies a *query string*, never an answer. The expanded name still
has to fuzzy-match the registry, clear the name-evidence check, and clear the
two address nets before anything resolves. So a reviewer alias inherits the
curated table's guarantees exactly, because it is the same code path -- see
`install_reviewer_aliases` in src/aliases.py, which merges the two tables
before the lookup is built rather than resolving them separately.

MEASURED 2026-09-16 (one CYM row vs the real 18,048-row registry, entered
address "1515 15th St NW", alias forced to a wrong target; ablation of each
address net in every importing module):

  wrong target, different quadrant (2235 NEWTON ST NE)
      -> REVIEW / quadrant_conflict, entity_id None
  wrong target, same quadrant + different street (1920 L ST NW)
      -> REVIEW / street_name_mismatch, entity_id None
  wrong target, same quadrant + SAME street, wrong number (1015 15TH ST NW)
      -> MEDIUM, entity_id ASSIGNED, review bucket "verify"

The first two are held by a disjunction, not by the quadrant guardrail alone:
ablating `conflicts_with_entered_address` by itself moves the first case from
quadrant_conflict to street_name_mismatch and it stays REVIEW. Only ablating
`address_consistency_check` as well lets it resolve HIGH to the wrong entity
(Dac4012246930). Both nets are load-bearing; neither is sufficient.

The third case is the honest limit, and it is inherited, not introduced: a
same-street wrong target is `house_number_mismatch`, which src/pipeline.py
deliberately demotes HIGH -> MEDIUM rather than vetoing, on the grounds that
the building still corroborates the name. With a reviewer-invented name the
building corroborates nothing. The guarantee a reviewer alias actually
carries is therefore **"never reaches AUTO"** (BUCKET_AUTO needs HIGH *and*
an entity_id), not "always stays REVIEW". src/aliases.py's docstring claimed
the stronger form; see the dated correction there.

A reviewer-authored *entity_id* override would carry neither guarantee -- it
would bypass every net above rather than feed them. This module deliberately
stores names only.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, fields

from src.clean_names import normalize_name


@dataclass
class ReviewerAlias:
    """One reviewer-taught expansion.

    `alias` and `canonical` are stored as the reviewer typed them. Normalizing
    happens in src/aliases.py at lookup-build time, exactly as it does for the
    curated table, so the two halves cannot drift apart on spelling rules.
    """

    alias: str
    canonical: str
    reviewer: str = ""
    note: str = ""
    created_at: str = ""
    source_row_key: str = ""


class ReviewerAliasError(ValueError):
    """An alias a reviewer typed that cannot be stored as written."""


_HAS_ALNUM = re.compile(r"[0-9A-Za-z]")


def _key(alias: str) -> str:
    """The normalized form two spellings of the same alias collapse to.

    normalize_name upper-cases and collapses whitespace; it does NOT fuse
    punctuation, so "TJ's" and "TJs" are two keys here, exactly as they are
    two entries in BUSINESS_ALIASES. That is deliberate: the curated table
    lists both spellings side by side for the same reason, and a store that
    quietly merged them would install only one of the two into a lookup that
    matches on the normalized token, leaving the other spelling unmatched
    while appearing to have been taught.
    """
    return " ".join(normalize_name(alias or "").split())


class ReviewerAliasStore:
    """Reviewer-authored aliases for one deployment, persisted as JSON.

    Keyed on the normalized alias, so re-teaching "TJ's" after "TJs" replaces
    the entry rather than stacking a second one that can never win the
    longest-first sort. Persistence follows DecisionStore (src/review.py:713):
    flushed on every write via a temp file, and tolerant of a corrupt or
    stale-schema file on load -- an unreadable alias file must degrade to "no
    reviewer aliases", never to a crash on startup, because it sits in front
    of the pipeline for every row.
    """

    def __init__(self, path: str):
        self.path = path
        self.aliases: dict[str, ReviewerAlias] = {}
        self.load()

    # -- persistence -------------------------------------------------------

    def load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as handle:
                raw = json.load(handle)
        except (json.JSONDecodeError, OSError):
            return
        if not isinstance(raw, dict):
            return
        known = {f.name for f in fields(ReviewerAlias)}
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            usable = {k: v for k, v in value.items() if k in known}
            if not usable.get("alias") or not usable.get("canonical"):
                continue
            entry = ReviewerAlias(**usable)
            # Re-keyed from the entry's own alias rather than trusting the
            # file's key. A store written by an older build (or edited by
            # hand) can carry a key that no longer matches what _key produces,
            # and a key nothing looks up is an alias that silently stops
            # working while still listed in the UI.
            self.aliases[_key(entry.alias) or key] = entry

    def save(self) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        payload = {key: asdict(value) for key, value in self.aliases.items()}
        temp_path = f"{self.path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
        os.replace(temp_path, self.path)

    # -- mutation ----------------------------------------------------------

    def add(
        self,
        alias: str,
        canonical: str,
        reviewer: str = "",
        note: str = "",
        created_at: str = "",
        source_row_key: str = "",
    ) -> ReviewerAlias:
        """Record `alias` -> `canonical`, replacing any entry for that alias.

        Raises ReviewerAliasError rather than storing an entry that cannot do
        anything useful. The checks are about the entry being *well-formed*,
        not about it being *right*: whether the expansion is correct is what
        the fuzzy match and the address nets decide, per this module's
        docstring, and no validation here can stand in for them.
        """
        key = _key(alias)
        if not key:
            raise ReviewerAliasError("Enter the nickname to expand.")
        if len(key.replace(" ", "")) < 2:
            raise ReviewerAliasError(
                "A one-character nickname matches too much to be useful."
            )
        canonical = (canonical or "").strip()
        if not canonical:
            raise ReviewerAliasError("Enter the full business name to expand it to.")
        if not _HAS_ALNUM.search(canonical):
            raise ReviewerAliasError(
                "The full business name has no letters or digits to match on."
            )
        if _key(canonical) == key:
            raise ReviewerAliasError(
                "The nickname and the full name are the same, so expanding "
                "would change nothing."
            )
        entry = ReviewerAlias(
            alias=alias.strip(),
            canonical=canonical,
            reviewer=reviewer,
            note=note,
            created_at=created_at,
            source_row_key=source_row_key,
        )
        self.aliases[key] = entry
        self.save()
        return entry

    def remove(self, alias: str) -> bool:
        key = _key(alias)
        if key in self.aliases:
            del self.aliases[key]
            self.save()
            return True
        return False

    # -- reading -----------------------------------------------------------

    def get(self, alias: str):
        return self.aliases.get(_key(alias))

    def entries(self) -> list[ReviewerAlias]:
        return list(self.aliases.values())

    def as_table(self) -> dict[str, list[str]]:
        """The store in BUSINESS_ALIASES' shape: canonical -> [raw spellings].

        Grouped by canonical name so two nicknames a reviewer taught for the
        same business arrive as one entry, which is how the curated table is
        written and what install_reviewer_aliases expects.
        """
        table: dict[str, list[str]] = {}
        for entry in self.aliases.values():
            table.setdefault(entry.canonical, []).append(entry.alias)
        return table

    def fingerprint(self) -> str:
        """A short stable digest of the store's contents.

        app.py passes this into the cached `run_pipeline` call so that
        teaching an alias re-runs the file instead of returning the cached
        result from before the alias existed. Sorted, so two stores with the
        same entries in a different insertion order agree.
        """
        import hashlib

        payload = json.dumps(
            {k: [self.aliases[k].alias, self.aliases[k].canonical] for k in sorted(self.aliases)},
            sort_keys=True,
        )
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]

    def __len__(self) -> int:
        return len(self.aliases)
