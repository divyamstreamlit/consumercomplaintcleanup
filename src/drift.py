"""Drift signals from reviewer decisions: override rate and the daily spot-check.

Both read the store (src/store.py) and never write to it.

Override rate. A reviewer overrides the pipeline when the entity they settled
on differs from the one the stored match result proposed (`entity_id`, else
`suggested_entity_id`). Accepting the proposal agrees. Correcting it,
rejecting it (unresolved, discard) or choosing an entity where the pipeline
proposed none overrides. A complaint counts once, by its latest decision, under
the registry snapshot that decision was made against. A rising rate on a new
snapshot says the registry or the code changed what reviewers see.

Spot-check queue. Rows in the `auto` bucket skip review, so nothing measures
their error rate. Each day a fixed-size random sample of undecided auto rows is
queued for a reviewer. The sample is a hash of (day, dataset, row key), so it
is the same on every run that day and differs between days. A reviewer's
decision on a queued row leaves the queue and enters the override rate.
"""

import hashlib
import io
import json
from collections import defaultdict
from typing import Optional

import pandas as pd

from src.labels import latest_events
from src.review import BUCKET_AUTO
from src.store import Store

DEFAULT_DAILY_SAMPLE = 25
_MATCH_ACTIONS = {"accept", "correct"}

OVERRIDE_COLUMNS = ["snapshot_id", "decisions", "overrides", "override_rate", "auto_decisions",
                    "auto_overrides", "auto_override_rate", "no_match_result"]
SPOT_CHECK_COLUMNS = ["spot_check_date", "dataset", "row_key", "batch_id", "snapshot_id",
                      "entered_business_name", "entered_address", "proposed_entity_id",
                      "proposed_name", "confidence"]


def _result_rows(store: Store, batch_id: Optional[str], cache: dict) -> dict[str, dict]:
    """A batch's stored match result as {row_key: row}."""
    if batch_id not in cache:
        text = store.get_result(batch_id) if batch_id else None
        rows = {}
        if text is not None:
            frame = pd.read_json(io.StringIO(text), orient="table")
            rows = {str(r["row_key"]): r for r in frame.to_dict("records")}
        cache[batch_id] = rows
    return cache[batch_id]


def _text(value) -> str:
    return "" if value is None or (isinstance(value, float) and value != value) else str(value).strip()


def _proposed(row: dict) -> str:
    return _text(row.get("entity_id")) or _text(row.get("suggested_entity_id"))


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def override_rate_by_snapshot(store: Store) -> pd.DataFrame:
    """One row per registry snapshot. `decisions` counts complaints whose latest
    decision has a stored match result to compare against; decisions with none
    (the JSON import) are counted apart in `no_match_result`. The `auto_*`
    columns repeat the count for rows the pipeline auto-accepted: their
    overrides are the error rate of unreviewed output."""
    cache: dict = {}
    tally = defaultdict(lambda: defaultdict(int))
    for (_, row_key), event in latest_events(store).items():
        if event["after"] is None:
            continue
        snapshot = event["snapshot_id"] or "unversioned"
        row = _result_rows(store, event["batch_id"], cache).get(row_key)
        if row is None:
            tally[snapshot]["no_match_result"] += 1
            continue
        decision = json.loads(event["after"])
        chosen = _text(decision.get("entity_id")) if decision.get("action") in _MATCH_ACTIONS else ""
        overridden = chosen != _proposed(row)
        was_auto = _text(row.get("review_bucket")) == BUCKET_AUTO
        tally[snapshot]["decisions"] += 1
        tally[snapshot]["overrides"] += overridden
        tally[snapshot]["auto_decisions"] += was_auto
        tally[snapshot]["auto_overrides"] += was_auto and overridden
    rows = []
    for snapshot, t in sorted(tally.items()):
        rows.append({
            "snapshot_id": snapshot, "decisions": t["decisions"], "overrides": t["overrides"],
            "override_rate": _rate(t["overrides"], t["decisions"]),
            "auto_decisions": t["auto_decisions"], "auto_overrides": t["auto_overrides"],
            "auto_override_rate": _rate(t["auto_overrides"], t["auto_decisions"]),
            "no_match_result": t["no_match_result"],
        })
    return pd.DataFrame(rows, columns=OVERRIDE_COLUMNS)


def _pick_key(day: str, dataset: str, row_key: str) -> int:
    digest = hashlib.sha256(f"{day}\x1f{dataset}\x1f{row_key}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def spot_check_queue(store: Store, day: str, n: int = DEFAULT_DAILY_SAMPLE) -> pd.DataFrame:
    """The day's sample (`day` is a YYYY-MM-DD string) of auto-accepted rows no
    reviewer has decided, at most `n`, drawn across every batch in the store.
    A row is eligible when its batch's match result puts it in the auto bucket
    with an entity and the store holds no decision for (dataset, row key)."""
    if n < 0:
        raise ValueError("n must not be negative")
    decided = {(d, k) for (d, k), e in latest_events(store).items() if e["after"] is not None}
    decided |= {(r["dataset"], r["row_key"]) for r in store.conn.execute("SELECT dataset, row_key FROM decisions")}
    cache: dict = {}
    eligible = {}
    batches = store.conn.execute("SELECT batch_id, dataset, snapshot_id FROM batches ORDER BY created_at, batch_id")
    for batch in batches.fetchall():
        for row_key, row in _result_rows(store, batch["batch_id"], cache).items():
            if _text(row.get("review_bucket")) != BUCKET_AUTO or not _text(row.get("entity_id")):
                continue
            if (batch["dataset"], row_key) in decided:
                continue
            eligible[(batch["dataset"], row_key)] = (batch, row)  # the latest batch's row wins
    chosen = sorted(eligible, key=lambda k: (_pick_key(day, *k), k))[:n]
    rows = []
    for dataset, row_key in chosen:
        batch, row = eligible[(dataset, row_key)]
        rows.append({
            "spot_check_date": day, "dataset": dataset, "row_key": row_key,
            "batch_id": batch["batch_id"], "snapshot_id": batch["snapshot_id"],
            "entered_business_name": _text(row.get("entered_business_name")),
            "entered_address": _text(row.get("entered_address")),
            "proposed_entity_id": _text(row.get("entity_id")),
            "proposed_name": _text(row.get("suggested_name")),
            "confidence": _text(row.get("confidence")),
        })
    return pd.DataFrame(rows, columns=SPOT_CHECK_COLUMNS)
