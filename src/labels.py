"""Reviewer decisions as labelled (complaint, candidate) pairs.

Every reviewer action is in the store's audit log with who, when, the
candidates on screen and the registry snapshot. A complaint's labels come from
its latest action; a complaint whose latest action cleared the decision yields
none.

    accept / correct to entity E   E is a match (1); every other candidate
                                   shown is a non-match (0). E is labelled
                                   even if it was not on screen, because the
                                   reviewer found it by search.
    unresolved / discard           every candidate shown is a non-match (0).

A fixed slice of complaints is held out and must never be used for tuning.
The split hashes (dataset, row key), so a complaint lands in the same slice on
every run, whatever else is in the store, and all its pairs travel together.
"""

import hashlib
import json

import pandas as pd

from src.store import AI_FEEDBACK_EVENT, Store

HELD_OUT_PERCENT = 20
_MATCH_ACTIONS = {"accept", "correct"}

PAIR_COLUMNS = [
    "dataset", "row_key", "entered_business_name", "entered_address",
    "candidate_entity_id", "candidate_name", "candidate_source", "label",
    "action", "reviewer", "decided_at", "snapshot_id", "split",
]


def split_for(dataset: str, row_key: str) -> str:
    digest = hashlib.sha256(f"{dataset}\x1f{row_key}".encode("utf-8")).digest()
    return "held_out" if int.from_bytes(digest[:8], "big") % 100 < HELD_OUT_PERCENT else "train"


def _complaint_text(store: Store, batch_id, row_key) -> tuple[str, str]:
    if batch_id is None:
        return "", ""
    row = store.conn.execute(
        "SELECT payload FROM complaints WHERE batch_id=? AND row_key=? ORDER BY position LIMIT 1",
        (batch_id, row_key),
    ).fetchone()
    if row is None:
        return "", ""
    payload = json.loads(row[0])
    return str(payload.get("entered_business_name") or ""), str(payload.get("entered_address") or "")


def latest_events(store: Store) -> dict[tuple[str, str], dict]:
    """Each complaint's most recent decision-bearing audit event, keyed on
    (dataset, row key). An event whose `after` is None cleared the decision."""
    latest: dict[tuple[str, str], dict] = {}
    for event in store.audit():
        if event["event"] == AI_FEEDBACK_EVENT:
            continue  # a verdict on the AI is not a decision about the complaint
        latest[(event["dataset"], event["row_key"])] = event
    return latest


def labelled_pairs(store: Store) -> pd.DataFrame:
    rows = []
    for (dataset, row_key), event in sorted(latest_events(store).items()):
        if event["after"] is None:
            continue
        decision = json.loads(event["after"])
        shown = json.loads(event["candidates"]) if event["candidates"] else []
        chosen = decision.get("entity_id") or ""
        is_match = decision.get("action") in _MATCH_ACTIONS and bool(chosen)
        name, address = _complaint_text(store, event["batch_id"], row_key)
        base = {
            "dataset": dataset, "row_key": row_key,
            "entered_business_name": name, "entered_address": address,
            "action": decision.get("action", ""), "reviewer": decision.get("reviewer", ""),
            "decided_at": decision.get("decided_at", ""), "snapshot_id": event["snapshot_id"] or "",
            "split": split_for(dataset, row_key),
        }
        candidates = {c["entity_id"]: c for c in shown if c.get("entity_id")}
        if is_match and chosen not in candidates:
            candidates[chosen] = {"entity_id": chosen, "name": decision.get("name", ""), "source": "reviewer_search"}
        for entity_id, candidate in candidates.items():
            rows.append({
                **base,
                "candidate_entity_id": entity_id,
                "candidate_name": candidate.get("name", ""),
                "candidate_source": candidate.get("source", ""),
                "label": int(is_match and entity_id == chosen),
            })
    return pd.DataFrame(rows, columns=PAIR_COLUMNS)
