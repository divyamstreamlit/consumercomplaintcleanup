"""Keep a business's registry id when a refreshed source file describes it again.

A content-hash id (src/entity_ids.py) changes whenever the publisher edits a
name or an address, and a DSLBD certification number changes on every renewal
(MEASURED 2026-10-06: 62 of 1,880 unchanged businesses had a new number three
weeks later). So neither key alone survives a refresh. Instead each row of the
new file is matched to a row of the previous build, and a matched row keeps the
previous id.

Passes, strongest first. Each pairs only rows that are still unclaimed, and a
pass that finds two candidates for one row pairs neither: an ambiguous match
gets a fresh id, never a guess.

1. ``certification``  the same certification number.
2. ``name_address``   the same name and address, up to case and spacing.
3. ``mar_name``       the same MAR address point and a near-identical name.
   A MAR point is a door, and an office tower's door holds many businesses,
   so the address point alone never matches.
4. ``name_moved``     the same normalized name, held by exactly one row on
   each side: the business moved.

Unmatched rows get content-hash ids as before.
"""

from __future__ import annotations

import pandas as pd
from rapidfuzz import fuzz

from src.clean_names import normalize_name
from src.entity_ids import _key, assign_entity_ids

# token_set_ratio of normalized names, for two rows at one MAR address point.
MAR_NAME_THRESHOLD = 90

CROSSWALK_COLUMNS = ("entity_id", "certification", "mar_id", "registered_name", "address_line1")


def _mar(value) -> str:
    text = str(value or "").strip()
    return text[:-2] if text.endswith(".0") else text


def _unique_pairs(old_keys: dict, new_keys: dict) -> list[tuple]:
    """Pairs (old, new) whose key is held by exactly one row on each side."""
    by_old: dict = {}
    by_new: dict = {}
    for i, k in old_keys.items():
        if k:
            by_old.setdefault(k, []).append(i)
    for j, k in new_keys.items():
        if k:
            by_new.setdefault(k, []).append(j)
    return [(by_old[k][0], js[0]) for k, js in by_new.items()
            if len(js) == 1 and len(by_old.get(k, ())) == 1]


def carry_forward(previous: pd.DataFrame, current: pd.DataFrame, prefix: str) -> tuple[list, pd.DataFrame]:
    """Ids for `current`'s rows, and a crosswalk naming how each was found.

    `previous` holds CROSSWALK_COLUMNS for the last build; `current` holds the
    same columns without entity_id. Every previous id is used at most once.
    """
    prev = previous.reset_index(drop=True)
    cur = current.reset_index(drop=True)
    old_free = set(range(len(prev)))
    new_free = set(range(len(cur)))
    matched: dict[int, tuple[int, str]] = {}

    def run(method, old_key, new_key):
        pairs = _unique_pairs({i: old_key(prev.loc[i]) for i in old_free},
                              {j: new_key(cur.loc[j]) for j in new_free})
        for i, j in pairs:
            matched[j] = (i, method)
            old_free.discard(i)
            new_free.discard(j)

    cert = lambda r: str(r.certification or "").strip()
    run("certification", cert, cert)
    name_address = lambda r: _key(r.registered_name, r.address_line1)
    run("name_address", name_address, name_address)

    # MAR point plus a near-identical name, unique on both sides.
    old_by_mar: dict = {}
    for i in old_free:
        old_by_mar.setdefault(_mar(prev.loc[i].mar_id), []).append(i)
    proposals: dict[int, list] = {}
    for j in sorted(new_free):
        mar = _mar(cur.loc[j].mar_id)
        if not mar:
            continue
        name = normalize_name(cur.loc[j].registered_name)
        hits = [i for i in old_by_mar.get(mar, ())
                if fuzz.token_set_ratio(name, normalize_name(prev.loc[i].registered_name)) >= MAR_NAME_THRESHOLD]
        if len(hits) == 1:
            proposals.setdefault(hits[0], []).append(j)
    for i, js in proposals.items():
        if len(js) == 1:
            matched[js[0]] = (i, "mar_name")
            old_free.discard(i)
            new_free.discard(js[0])

    moved = lambda r: normalize_name(r.registered_name)
    run("name_moved", moved, moved)

    fresh = sorted(new_free)
    fresh_ids = dict(zip(fresh, assign_entity_ids(cur.loc[fresh], prefix))) if fresh else {}
    ids, rows = [], []
    for j in range(len(cur)):
        if j in matched:
            i, method = matched[j]
            entity_id, previous_id = prev.loc[i].entity_id, prev.loc[i].entity_id
        else:
            entity_id, method, previous_id = fresh_ids[j], "new", ""
        ids.append(entity_id)
        rows.append({"entity_id": entity_id, "method": method, "previous_entity_id": previous_id,
                     "previous_name": prev.loc[matched[j][0]].registered_name if j in matched else "",
                     "previous_address": prev.loc[matched[j][0]].address_line1 if j in matched else "",
                     **{c: cur.loc[j][c] for c in CROSSWALK_COLUMNS[1:]}})
    if len(set(ids)) != len(ids):
        raise ValueError("carry_forward produced a duplicate id; a fresh id collided with a carried one")
    retired = prev.loc[sorted(old_free)].assign(method="retired", previous_entity_id=prev.loc[sorted(old_free)].entity_id)
    report = pd.concat([pd.DataFrame(rows), retired], ignore_index=True)
    return ids, report
