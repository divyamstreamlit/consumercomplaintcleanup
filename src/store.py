"""SQLite store for intake batches, match results, reviewer decisions and their audit trail.

ARCHITECTURE.md D3: SQLite is the pilot's decision and evidence store. This
module is the only code that touches the database file; src/service.py is its
caller.

A batch is keyed on (input fingerprint, snapshot id), so the same file matched
against the same registry is one batch however often it is submitted. Its
complaints and match results are keyed on (batch id, row key). Decisions are
keyed on (dataset, row key), where the dataset is the source file's stem: a
decision outlives a re-run of the pipeline, so review work survives a code
change, and records the batch it was made against for the audit trail.

The store fails loudly. A file that is not a SQLite database, is truncated to
zero bytes, fails its integrity check or lacks this schema raises
StoreCorruptError. It never opens as an empty store, because an empty store
reads as "nobody has reviewed anything" and the next export would mark every
reviewed row pending.
"""

import json
import os
import sqlite3
from dataclasses import asdict, fields
from datetime import datetime, timezone
from typing import Iterable, Optional

from src.review import Decision

SCHEMA_VERSION = "2"

# Each entry upgrades a store from the version before it. Version 2 added the
# candidates shown and the snapshot to every audit row.
_MIGRATIONS = {
    "2": [
        "ALTER TABLE audit_log ADD COLUMN snapshot_id TEXT",
        "ALTER TABLE audit_log ADD COLUMN candidates TEXT",
    ],
}

_SCHEMA = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE batches (
    batch_id          TEXT PRIMARY KEY,
    source_name       TEXT NOT NULL,
    dataset           TEXT NOT NULL,
    input_fingerprint TEXT NOT NULL,
    snapshot_id       TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    UNIQUE (input_fingerprint, snapshot_id)
);
CREATE TABLE complaints (
    batch_id  TEXT NOT NULL REFERENCES batches(batch_id),
    row_key   TEXT NOT NULL,
    position  INTEGER NOT NULL,
    payload   TEXT NOT NULL,
    PRIMARY KEY (batch_id, row_key, position)
);
CREATE TABLE match_results (
    batch_id    TEXT PRIMARY KEY REFERENCES batches(batch_id),
    result_json TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE decisions (
    dataset          TEXT NOT NULL,
    row_key          TEXT NOT NULL,
    batch_id         TEXT,
    action           TEXT NOT NULL,
    entity_id        TEXT NOT NULL DEFAULT '',
    name             TEXT NOT NULL DEFAULT '',
    address          TEXT NOT NULL DEFAULT '',
    party_role       TEXT NOT NULL DEFAULT '',
    evidence_source  TEXT NOT NULL DEFAULT '',
    source_record_id TEXT NOT NULL DEFAULT '',
    control_group_id TEXT NOT NULL DEFAULT '',
    note             TEXT NOT NULL DEFAULT '',
    reviewer         TEXT NOT NULL DEFAULT '',
    decided_at       TEXT NOT NULL,
    PRIMARY KEY (dataset, row_key)
);
CREATE TABLE audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at        TEXT NOT NULL,
    dataset   TEXT NOT NULL,
    row_key   TEXT NOT NULL,
    batch_id  TEXT,
    event     TEXT NOT NULL,
    before    TEXT,
    after     TEXT,
    reviewer  TEXT NOT NULL DEFAULT '',
    snapshot_id TEXT,
    candidates  TEXT
);
"""

_TABLES = {"meta", "batches", "complaints", "match_results", "decisions", "audit_log"}
_DECISION_FIELDS = [f.name for f in fields(Decision)]


class StoreCorruptError(RuntimeError):
    """The store file exists but cannot be trusted."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        self.path = path
        existed = os.path.exists(path)
        if existed and os.path.getsize(path) == 0:
            raise StoreCorruptError(f"{path} is empty; refusing to treat it as a new store")
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        try:
            # One connection serves every Streamlit rerun thread; WAL and
            # per-call transactions keep the writes serialised.
            self.conn = sqlite3.connect(path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            if existed:
                self._verify()
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
            if not existed:
                with self.conn:
                    self.conn.executescript(_SCHEMA)
                    self.conn.execute("INSERT INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        except sqlite3.DatabaseError as error:
            raise StoreCorruptError(f"{path} is not a readable store: {error}") from error

    def _verify(self) -> None:
        status = self.conn.execute("PRAGMA integrity_check").fetchone()[0]
        if status != "ok":
            raise StoreCorruptError(f"{self.path} failed its integrity check: {status}")
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = _TABLES - tables
        if missing:
            raise StoreCorruptError(f"{self.path} is missing tables {sorted(missing)}")
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        version = row[0] if row else None
        if version is None or not version.isdigit() or int(version) > int(SCHEMA_VERSION):
            raise StoreCorruptError(f"{self.path} has schema {version}, expected {SCHEMA_VERSION}")
        while version != SCHEMA_VERSION:
            version = str(int(version) + 1)
            with self.conn:
                for statement in _MIGRATIONS[version]:
                    self.conn.execute(statement)
                self.conn.execute("UPDATE meta SET value=? WHERE key='schema_version'", (version,))

    def close(self) -> None:
        self.conn.close()

    # -- meta ----------------------------------------------------------------

    def get_meta(self, key: str) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    # -- batches -------------------------------------------------------------

    def find_batch(self, input_fingerprint: str, snapshot_id: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM batches WHERE input_fingerprint=? AND snapshot_id=?",
            (input_fingerprint, snapshot_id),
        ).fetchone()
        return dict(row) if row else None

    def get_batch(self, batch_id: str) -> Optional[dict]:
        row = self.conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        return dict(row) if row else None

    def add_batch(self, batch_id, source_name, dataset, input_fingerprint, snapshot_id,
                  complaints: Iterable[tuple[str, int, dict]]) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO batches VALUES (?, ?, ?, ?, ?, ?)",
                (batch_id, source_name, dataset, input_fingerprint, snapshot_id, _now()),
            )
            self.conn.executemany(
                "INSERT INTO complaints VALUES (?, ?, ?, ?)",
                [(batch_id, key, pos, json.dumps(payload, default=str)) for key, pos, payload in complaints],
            )

    def complaint_count(self, batch_id: str) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM complaints WHERE batch_id=?", (batch_id,)).fetchone()[0]

    # -- match results -------------------------------------------------------

    def put_result(self, batch_id: str, result_json: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO match_results VALUES (?, ?, ?)", (batch_id, result_json, _now())
            )

    def get_result(self, batch_id: str) -> Optional[str]:
        row = self.conn.execute("SELECT result_json FROM match_results WHERE batch_id=?", (batch_id,)).fetchone()
        return row[0] if row else None

    # -- decisions -----------------------------------------------------------

    @staticmethod
    def _decision(row) -> Decision:
        return Decision(**{name: row[name] for name in _DECISION_FIELDS})

    def decisions(self, dataset: str) -> dict[str, Decision]:
        rows = self.conn.execute("SELECT * FROM decisions WHERE dataset=? ORDER BY rowid", (dataset,))
        return {r["row_key"]: self._decision(r) for r in rows}

    def get_decision(self, dataset: str, row_key: str) -> Optional[Decision]:
        row = self.conn.execute(
            "SELECT * FROM decisions WHERE dataset=? AND row_key=?", (dataset, row_key)
        ).fetchone()
        return self._decision(row) if row else None

    def record_decision(self, dataset: str, decision: Decision, batch_id: Optional[str] = None,
                        event: str = "decide", replace: bool = True,
                        candidates: Optional[list] = None, snapshot_id: Optional[str] = None) -> bool:
        """Write a decision and its audit row in one transaction. The audit row
        also keeps the candidates the reviewer was shown and the registry
        snapshot, which make the decision usable as labelled data. With
        replace=False an existing decision is kept and nothing is written;
        the return value says whether a write happened."""
        before = self.get_decision(dataset, decision.row_key)
        if before is not None and not replace:
            return False
        values = asdict(decision)
        columns = ["dataset", "batch_id"] + _DECISION_FIELDS
        with self.conn:
            self.conn.execute(
                f"INSERT OR REPLACE INTO decisions ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                [dataset, batch_id] + ["" if values[n] is None else str(values[n]) for n in _DECISION_FIELDS],
            )
            self._audit(dataset, decision.row_key, batch_id, event, before, decision, decision.reviewer,
                        candidates, snapshot_id)
        return True

    def clear_decision(self, dataset: str, row_key: str, reviewer: str = "") -> None:
        before = self.get_decision(dataset, row_key)
        if before is None:
            return
        with self.conn:
            self.conn.execute("DELETE FROM decisions WHERE dataset=? AND row_key=?", (dataset, row_key))
            self._audit(dataset, row_key, None, "clear", before, None, reviewer)

    def _audit(self, dataset, row_key, batch_id, event, before, after, reviewer,
               candidates=None, snapshot_id=None) -> None:
        self.conn.execute(
            "INSERT INTO audit_log (at, dataset, row_key, batch_id, event, before, after, reviewer, "
            "snapshot_id, candidates) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_now(), dataset, row_key, batch_id, event,
             json.dumps(asdict(before)) if before else None,
             json.dumps(asdict(after)) if after else None,
             reviewer or "", snapshot_id,
             json.dumps(candidates) if candidates is not None else None),
        )

    def audit(self, dataset: Optional[str] = None) -> list[dict]:
        if dataset is None:
            rows = self.conn.execute("SELECT * FROM audit_log ORDER BY id")
        else:
            rows = self.conn.execute("SELECT * FROM audit_log WHERE dataset=? ORDER BY id", (dataset,))
        return [dict(r) for r in rows]
