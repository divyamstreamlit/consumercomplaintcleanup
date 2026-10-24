"""The service API: intake -> match -> review decision -> export.

Streamlit, the JSON intake and, later, the Salesforce client call these four
operations and never touch storage themselves. Persistence is src/store.py.

    service = Service(Store("output/oag.sqlite"), reference_df)
    batch = service.intake(complaints, source_name="march.csv")
    result = service.match(batch)
    service.decide(batch, Decision(row_key="C001", action="accept", ...))
    cleaned = service.export(batch)

`match` runs once per batch and stores its result, so a later `export` of the
same batch, in this process or after a restart, reads the stored result
instead of re-running the pipeline against a registry that may have moved.
"""

import glob
import hashlib
import io
import json
import os
from dataclasses import fields
from typing import Callable, Optional, Union

import pandas as pd

from src.review import (
    Decision,
    add_review_columns,
    apply_decisions,
    candidates_for_row,
    duplicate_complaint_ids,
    row_key,
)
from src.config import demo_mode
from src.llm_review import STATUS_OK
from src.brand_merge_decisions import DEFAULT_DECISIONS_PATH, combine_decisions, load_merge_decisions
from src.store import Store

DEFAULT_STORE_PATH = "output/oag.sqlite"
LEGACY_DECISIONS_DIR = "output/review_decisions"
_IMPORT_FLAG = "legacy_json_imported"

Matcher = Callable[[pd.DataFrame], pd.DataFrame]


def dataset_name(source_name: str) -> str:
    """The key decisions are stored under: the source file's stem, as the
    JSON store named its files."""
    return os.path.splitext(os.path.basename(source_name))[0]


def input_fingerprint(complaints: pd.DataFrame) -> str:
    """Digest of the complaints as submitted: columns, order and values."""
    canonical = complaints.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:16]


def reference_snapshot_id(reference_path: str) -> str:
    """Digest of the registry file the batch is matched against. Two batches of
    the same file against different registry contents are different batches."""
    digest = hashlib.sha256()
    with open(reference_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


def _default_matcher(reference_df: pd.DataFrame) -> Matcher:
    def match(complaints: pd.DataFrame) -> pd.DataFrame:
        from src.pipeline import process_complaints

        return add_review_columns(process_complaints(complaints, reference_df))
    return match


def _candidate_record(candidate) -> dict:
    if isinstance(candidate, dict):
        return {k: str(candidate.get(k, "")) for k in ("entity_id", "name", "source")}
    if hasattr(candidate, "party_id"):
        return {"entity_id": str(candidate.party_id), "name": str(getattr(candidate, "party_name", "")),
                "source": "residential:" + str(getattr(candidate, "party_role", ""))}
    return {"entity_id": str(candidate.entity_id), "name": str(candidate.name), "source": str(candidate.source)}


def _row_keys(frame: pd.DataFrame) -> list[str]:
    """The row keys add_review_columns will give these rows."""
    repeated = set(duplicate_complaint_ids(frame)) if "complaint_id" in frame.columns else set()
    keys = []
    for position, (_, row) in enumerate(frame.iterrows()):
        key = row_key(row, position)
        keys.append(f"{key}#{position}" if key in repeated else key)
    return keys


def _frame_to_json(frame: pd.DataFrame) -> str:
    return frame.to_json(orient="table", index=False, date_format="iso")


def _frame_from_json(text: str) -> pd.DataFrame:
    return pd.read_json(io.StringIO(text), orient="table")


class StoreDecisions:
    """One dataset's decisions, with the interface of review.DecisionStore, so
    apply_decisions, progress and the app's decision controls work on the
    SQLite store unchanged.

    Each decision's audit row records the candidates the reviewer was shown.
    The app reports them with show() as it renders the row; without that, the
    candidates are recomputed from the stored match result by `candidates_for`.
    """

    def __init__(self, store: Store, dataset: str, batch_id: Optional[str] = None,
                 snapshot_id: Optional[str] = None,
                 candidates_for: Optional[Callable[[str], list]] = None):
        self.store = store
        self.dataset = dataset
        self.batch_id = batch_id
        self.snapshot_id = snapshot_id
        self.candidates_for = candidates_for
        self._shown: dict[str, list] = {}

    def show(self, key: str, candidates: list) -> None:
        """Note the candidates on screen for row `key`: Candidate objects,
        residential candidates, or dicts with an entity_id."""
        self._shown[key] = [_candidate_record(c) for c in candidates]

    def _candidates(self, key: str) -> Optional[list]:
        if key in self._shown:
            return self._shown[key]
        if self.candidates_for is not None:
            return [_candidate_record(c) for c in self.candidates_for(key)]
        return None

    @property
    def decisions(self) -> dict[str, Decision]:
        return self.store.decisions(self.dataset)

    def record(self, decision: Decision) -> None:
        self.store.record_decision(self.dataset, decision, self.batch_id,
                                   candidates=self._candidates(decision.row_key),
                                   snapshot_id=self.snapshot_id)

    def clear(self, key: str) -> None:
        self.store.clear_decision(self.dataset, key)

    def get(self, key: str):
        return self.store.get_decision(self.dataset, key)

    def __len__(self) -> int:
        return len(self.decisions)


class Service:
    def __init__(self, store: Store, reference_df: pd.DataFrame, snapshot_id: str = "",
                 matcher: Optional[Matcher] = None):
        self.store = store
        self.reference_df = reference_df
        self.snapshot_id = snapshot_id or "unversioned"
        self.matcher = matcher or _default_matcher(reference_df)

    # -- intake --------------------------------------------------------------

    def intake(self, complaints: Union[pd.DataFrame, list, dict, str], source_name: str) -> str:
        """Record a batch of complaints and return its id. A DataFrame, a list
        of records, {"complaints": [...]}, or that JSON as text. Submitting the
        same complaints against the same snapshot returns the existing batch."""
        frame = self._as_frame(complaints)
        missing = {"entered_business_name", "entered_address"} - set(frame.columns)
        if missing:
            raise ValueError(f"{source_name} is missing required column(s): {', '.join(sorted(missing))}")
        fingerprint = input_fingerprint(frame)
        existing = self.store.find_batch(fingerprint, self.snapshot_id)
        if existing:
            return existing["batch_id"]
        batch_id = f"{fingerprint}-{self.snapshot_id[:8]}"
        records = frame.to_dict(orient="records")
        self.store.add_batch(
            batch_id, source_name, dataset_name(source_name), fingerprint, self.snapshot_id,
            [(key, pos, rec) for pos, (key, rec) in enumerate(zip(_row_keys(frame), records))],
        )
        self.store.set_meta(f"input:{batch_id}", frame.to_csv(index=False))
        return batch_id

    @staticmethod
    def _as_frame(complaints) -> pd.DataFrame:
        if isinstance(complaints, pd.DataFrame):
            return complaints.reset_index(drop=True)
        if isinstance(complaints, str):
            complaints = json.loads(complaints)
        if isinstance(complaints, dict):
            complaints = complaints.get("complaints", [])
        return pd.DataFrame(list(complaints))

    def complaints(self, batch_id: str) -> pd.DataFrame:
        """The batch's complaints as submitted, read back the way an uploaded
        CSV is read."""
        text = self.store.get_meta(f"input:{batch_id}")
        if text is None:
            raise KeyError(f"unknown batch {batch_id}")
        return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)

    # -- match ---------------------------------------------------------------

    def match(self, batch_id: str, result: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """The batch's match result: stored if it has one, else computed and
        stored. A caller that ran its own pipeline (the app adds residential
        evidence) passes `result` to store that instead."""
        stored = self.store.get_result(batch_id)
        if stored is not None and result is None:
            return _frame_from_json(stored)
        if result is None:
            batch = self.store.get_batch(batch_id)
            if batch is None:
                raise KeyError(f"unknown batch {batch_id}")
            result = self.matcher(self.complaints(batch_id))
        if "row_key" not in result.columns:
            result = add_review_columns(result)
        self.store.put_result(batch_id, _frame_to_json(result))
        return _frame_from_json(self.store.get_result(batch_id))

    # -- review decision -----------------------------------------------------

    def decisions(self, batch_id: str) -> StoreDecisions:
        batch = self.store.get_batch(batch_id)
        if batch is None:
            raise KeyError(f"unknown batch {batch_id}")
        return StoreDecisions(self.store, batch["dataset"], batch_id, batch["snapshot_id"],
                              candidates_for=lambda key: self._stored_candidates(batch_id, key))

    def _stored_candidates(self, batch_id: str, key: str) -> list:
        text = self.store.get_result(batch_id)
        if text is None:
            return []
        result = _frame_from_json(text)
        rows = result[result["row_key"] == key]
        if rows.empty:
            return []
        return candidates_for_row(rows.iloc[0], self.reference_df)

    def decide(self, batch_id: str, decision: Decision) -> None:
        self.decisions(batch_id).record(decision)

    def undo(self, batch_id: str, row_key: str) -> None:
        self.decisions(batch_id).clear(row_key)

    # -- AI feedback ---------------------------------------------------------

    def record_ai_feedback(self, batch_id: str, row_key: str, verdict: str, record: dict,
                           reviewer: str = "") -> dict:
        """Keep a reviewer's verdict ("helpful" or "wrong") on the AI
        suggestion `record` (an `llm_*` record from llm_review.suggest_for_row)
        for one complaint of the batch. The verdict replaces that reviewer's
        earlier one for the complaint and is audited. It is evidence about the
        AI only: no decision, export or final_* column reads it (D9). Raises
        KeyError for an unknown batch or row, and ValueError for a verdict
        that is not helpful/wrong or a record that holds no answer."""
        batch = self.store.get_batch(batch_id)
        if batch is None:
            raise KeyError(f"unknown batch {batch_id}")
        if not self.store.has_complaint(batch_id, row_key):
            raise KeyError(f"unknown row {row_key} in batch {batch_id}")
        if record.get("llm_status") != STATUS_OK:
            raise ValueError("feedback needs an answered AI suggestion")
        return self.store.record_ai_feedback(
            batch["dataset"], row_key, verdict, reviewer, batch_id,
            model=str(record.get("llm_model") or ""),
            prompt_version=str(record.get("llm_prompt_version") or ""),
            llm_lane=str(record.get("llm_lane") or ""),
            llm_choice_id=str(record.get("llm_choice_entity_id") or record.get("llm_choice_party_id") or ""),
            llm_triage=str(record.get("llm_triage") or ""),
        )

    def ai_feedback(self, batch_id: str, row_key: str, reviewer: str = "") -> Optional[dict]:
        """The reviewer's current verdict on the complaint's AI suggestion, or None."""
        batch = self.store.get_batch(batch_id)
        if batch is None:
            raise KeyError(f"unknown batch {batch_id}")
        return self.store.get_ai_feedback(batch["dataset"], row_key, reviewer)

    # -- held brand merges ---------------------------------------------------

    def record_brand_merge_decision(self, stem_a: str, stem_b: str, decision: str,
                                    reviewer: str = "", note: str = "") -> dict:
        """Keep a reviewer's APPROVED or REJECTED on one held brand pair. The
        next clustered run applies an approved pair and keeps a rejected one
        apart and unproposed. Raises ValueError for any other decision."""
        return self.store.record_brand_merge_decision(stem_a, stem_b, decision, reviewer, note)

    def brand_merge_decisions(self, decisions_path: str = DEFAULT_DECISIONS_PATH) -> dict:
        """The decisions Stage 0a should consult: the offline CSV's, overlaid
        with the ones recorded here (which win a conflict)."""
        return combine_decisions(load_merge_decisions(decisions_path), self.store.brand_merge_decisions())

    def brand_merge_version(self) -> str:
        """Cache key that changes when a brand-merge decision is recorded."""
        return self.store.brand_merge_version()

    # -- export --------------------------------------------------------------

    def export(self, batch_id: str) -> pd.DataFrame:
        return apply_decisions(self.match(batch_id), self.decisions(batch_id), self.reference_df)


# ---------------------------------------------------------------------------
# One-time import of the JSON reviewer state
# ---------------------------------------------------------------------------


def _legacy_decisions(path: str) -> dict[str, Decision]:
    """Parse one legacy JSON decision file with the same tolerance the JSON
    DecisionStore applied: unknown fields dropped, entries without a row key
    or action skipped. Unlike that store, an unreadable file raises, because
    silently importing nothing would lose the reviewer's work."""
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise ValueError(f"{path} is not a decision map")
    known = {f.name for f in fields(Decision)}
    out = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        usable = {k: v for k, v in value.items() if k in known}
        if usable.get("row_key") and usable.get("action"):
            out[key] = Decision(**usable)
    return out


def import_legacy_decisions(store: Store, directory: str = LEGACY_DECISIONS_DIR,
                            force: bool = False) -> dict[str, tuple[int, int]]:
    """Import every `<dataset>.json` under `directory` once. A decision already
    in the store is kept, not overwritten. Returns {dataset: (decisions in the
    file, decisions in the store afterwards)}; the two match when every file
    decision survived."""
    if store.get_meta(_IMPORT_FLAG) and not force:
        return {}
    report = {}
    for path in sorted(glob.glob(os.path.join(directory, "*.json"))):
        dataset = dataset_name(path)
        decisions = _legacy_decisions(path)
        for decision in decisions.values():
            store.record_decision(dataset, decision, None, event="import_json", replace=False)
        stored = store.decisions(dataset)
        report[dataset] = (len(decisions), sum(1 for k in decisions if k in stored))
    store.set_meta(_IMPORT_FLAG, json.dumps(report))
    return report


def store_path() -> str:
    """OAG_STORE_PATH if set, else output/oag.sqlite. Read on each call so a
    test can point the app at a temporary store. Demo mode has no shared
    store: each session opens its own (ui/data.py review_service), so asking
    for the shared path there is an error."""
    if demo_mode():
        raise RuntimeError("demo mode keeps decisions in a per-session temporary store")
    return os.environ.get("OAG_STORE_PATH", DEFAULT_STORE_PATH)


def open_service(reference_df: pd.DataFrame, reference_path: str, path: Optional[str] = None,
                 matcher: Optional[Matcher] = None) -> Service:
    """Open the store, run the one-time JSON import, and bind a service to the
    registry file's snapshot id."""
    store = Store(path or store_path())
    if not demo_mode():
        import_legacy_decisions(store)
    return Service(store, reference_df, reference_snapshot_id(reference_path), matcher)
