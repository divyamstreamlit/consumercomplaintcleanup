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

AI feedback (ai_feedback) records whether a reviewer found an AI suggestion
helpful or wrong. It is evidence about the AI, kept apart from decisions: a
write here never touches a decision, an export or a final_* column
(ARCHITECTURE.md D9). Each reviewer has one current verdict per complaint;
every press, including a replacement, is also an audit_log row whose event is
AI_FEEDBACK_EVENT.
"""

import json
import os
import sqlite3
from dataclasses import asdict, fields
from datetime import datetime, timezone
from typing import Iterable, Optional
from urllib.request import pathname2url

from src.review import Decision

SCHEMA_VERSION = "4"

BRAND_MERGE_EVENT = "brand_merge_decision"
MERGE_VERDICTS = ("APPROVED", "REJECTED")

AI_FEEDBACK_EVENT = "ai_feedback"
VERDICTS = ("helpful", "wrong")

# One current verdict per reviewer per complaint. IF NOT EXISTS lets the
# migration run again after an interruption between the DDL and the version
# bump.
_AI_FEEDBACK_DDL = """
CREATE TABLE IF NOT EXISTS ai_feedback (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    at             TEXT NOT NULL,
    dataset        TEXT NOT NULL,
    batch_id       TEXT,
    row_key        TEXT NOT NULL,
    model          TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    llm_lane       TEXT NOT NULL DEFAULT '',
    llm_choice_id  TEXT NOT NULL DEFAULT '',
    llm_triage     TEXT NOT NULL DEFAULT '',
    verdict        TEXT NOT NULL CHECK (verdict IN ('helpful', 'wrong')),
    reviewer       TEXT NOT NULL DEFAULT '',
    UNIQUE (dataset, row_key, reviewer)
)
"""

# Each entry upgrades a store from the version before it. Version 2 added the
# candidates shown and the snapshot to every audit row. Version 3 added
# ai_feedback.
# One current decision per brand-stem pair, stems stored in sorted order so the
# pair has one key whichever stem seeded the cluster. Version 4 added it.
_BRAND_MERGE_DDL = """
CREATE TABLE IF NOT EXISTS brand_merge_decisions (
    stem_a     TEXT NOT NULL,
    stem_b     TEXT NOT NULL,
    decision   TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
    reviewer   TEXT NOT NULL DEFAULT '',
    note       TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL,
    PRIMARY KEY (stem_a, stem_b)
)
"""

_MIGRATIONS = {
    "2": [
        "ALTER TABLE audit_log ADD COLUMN snapshot_id TEXT",
        "ALTER TABLE audit_log ADD COLUMN candidates TEXT",
    ],
    "3": [_AI_FEEDBACK_DDL],
    "4": [_BRAND_MERGE_DDL],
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
""" + _AI_FEEDBACK_DDL + ";" + _BRAND_MERGE_DDL + ";"

# Tables every version has. _verify checks them before migrating, because a
# store older than the current schema legitimately lacks the newer tables.
_CORE_TABLES = {"meta", "batches", "complaints", "match_results", "decisions", "audit_log"}
_TABLES = _CORE_TABLES | {"ai_feedback", "brand_merge_decisions"}
_DECISION_FIELDS = [f.name for f in fields(Decision)]


class StoreCorruptError(RuntimeError):
    """The store file exists but cannot be trusted."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _as_json(value) -> Optional[str]:
    """An audit before/after: a Decision or a plain dict, or None for absent."""
    if not value:
        return None
    return json.dumps(value if isinstance(value, dict) else asdict(value))


class Store:
    def __init__(self, path: str, read_only: bool = False):
        """With read_only the file is opened mode=ro: it must exist, is never
        created, migrated or switched to WAL, and a store older than this
        schema raises StoreCorruptError instead of being upgraded. Reports use
        it so they cannot alter real data."""
        self.path = path
        existed = os.path.exists(path)
        if read_only and not existed:
            raise StoreCorruptError(f"{path} does not exist; a read-only open never creates a store")
        if existed and os.path.getsize(path) == 0:
            raise StoreCorruptError(f"{path} is empty; refusing to treat it as a new store")
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        try:
            # One connection serves every Streamlit rerun thread; WAL and
            # per-call transactions keep the writes serialised.
            if read_only:
                uri = f"file:{pathname2url(os.path.abspath(path))}?mode=ro"
                self.conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
            else:
                self.conn = sqlite3.connect(path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            if read_only:
                self._verify(migrate=False)
                return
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

    def _verify(self, migrate: bool = True) -> None:
        status = self.conn.execute("PRAGMA integrity_check").fetchone()[0]
        if status != "ok":
            raise StoreCorruptError(f"{self.path} failed its integrity check: {status}")
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self._require_tables(tables, _CORE_TABLES)
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        version = row[0] if row else None
        if version is None or not version.isdigit() or int(version) > int(SCHEMA_VERSION):
            raise StoreCorruptError(f"{self.path} has schema {version}, expected {SCHEMA_VERSION}")
        if version != SCHEMA_VERSION and not migrate:
            raise StoreCorruptError(
                f"{self.path} has schema {version}, expected {SCHEMA_VERSION}; open it once read-write to migrate")
        while version != SCHEMA_VERSION:
            version = str(int(version) + 1)
            with self.conn:
                for statement in _MIGRATIONS[version]:
                    self.conn.execute(statement)
                self.conn.execute("UPDATE meta SET value=? WHERE key='schema_version'", (version,))
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self._require_tables(tables, _TABLES)

    def _require_tables(self, tables: set, required: set) -> None:
        missing = required - tables
        if missing:
            raise StoreCorruptError(f"{self.path} is missing tables {sorted(missing)}")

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
             _as_json(before), _as_json(after),
             reviewer or "", snapshot_id,
             json.dumps(candidates) if candidates is not None else None),
        )

    def audit(self, dataset: Optional[str] = None) -> list[dict]:
        if dataset is None:
            rows = self.conn.execute("SELECT * FROM audit_log ORDER BY id")
        else:
            rows = self.conn.execute("SELECT * FROM audit_log WHERE dataset=? ORDER BY id", (dataset,))
        return [dict(r) for r in rows]


    # -- AI feedback ---------------------------------------------------------

    def get_ai_feedback(self, dataset: str, row_key: str, reviewer: str = "") -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM ai_feedback WHERE dataset=? AND row_key=? AND reviewer=?",
            (dataset, row_key, reviewer or ""),
        ).fetchone()
        return dict(row) if row else None

    def ai_feedback(self, dataset: Optional[str] = None) -> list[dict]:
        if dataset is None:
            rows = self.conn.execute("SELECT * FROM ai_feedback ORDER BY id")
        else:
            rows = self.conn.execute("SELECT * FROM ai_feedback WHERE dataset=? ORDER BY id", (dataset,))
        return [dict(r) for r in rows]

    def record_ai_feedback(self, dataset: str, row_key: str, verdict: str, reviewer: str = "",
                           batch_id: Optional[str] = None, model: str = "", prompt_version: str = "",
                           llm_lane: str = "", llm_choice_id: str = "", llm_triage: str = "") -> dict:
        """Keep the reviewer's verdict on one AI suggestion and audit it, in one
        transaction. A second verdict from the same reviewer on the same
        complaint replaces the first; the audit row holds the one it replaced.
        Writes nothing to decisions. Returns the stored row."""
        if verdict not in VERDICTS:
            raise ValueError(f"verdict must be one of {VERDICTS}, not {verdict!r}")
        reviewer = reviewer or ""
        before = self.get_ai_feedback(dataset, row_key, reviewer)
        with self.conn:
            self.conn.execute(
                "INSERT INTO ai_feedback (at, dataset, batch_id, row_key, model, prompt_version, llm_lane, "
                "llm_choice_id, llm_triage, verdict, reviewer) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (dataset, row_key, reviewer) DO UPDATE SET at=excluded.at, "
                "batch_id=excluded.batch_id, model=excluded.model, prompt_version=excluded.prompt_version, "
                "llm_lane=excluded.llm_lane, llm_choice_id=excluded.llm_choice_id, "
                "llm_triage=excluded.llm_triage, verdict=excluded.verdict",
                (_now(), dataset, batch_id, row_key, model, prompt_version, llm_lane, llm_choice_id,
                 llm_triage, verdict, reviewer),
            )
            after = self.get_ai_feedback(dataset, row_key, reviewer)
            self._audit(dataset, row_key, batch_id, AI_FEEDBACK_EVENT, before, after, reviewer)
        return after

    # -- brand merge decisions -----------------------------------------------

    def brand_merge_decisions(self) -> dict[frozenset, str]:
        """Every reviewer decision on a held brand merge, as the lookup
        Stage 0a consults: frozenset({stem_a, stem_b}) -> APPROVED | REJECTED."""
        rows = self.conn.execute("SELECT stem_a, stem_b, decision FROM brand_merge_decisions")
        return {frozenset((r["stem_a"], r["stem_b"])): r["decision"] for r in rows}

    def brand_merge_decision_rows(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM brand_merge_decisions ORDER BY decided_at, stem_a, stem_b")
        return [dict(r) for r in rows]

    def brand_merge_version(self) -> str:
        """Changes whenever a brand-merge decision is written, including a
        replacement of one already there; "none" before the first."""
        row = self.conn.execute(
            "SELECT MAX(id) FROM audit_log WHERE event=?", (BRAND_MERGE_EVENT,)
        ).fetchone()
        return str(row[0]) if row and row[0] is not None else "none"

    def record_brand_merge_decision(self, stem_a: str, stem_b: str, decision: str,
                                    reviewer: str = "", note: str = "") -> dict:
        """Keep the reviewer's answer on one held brand pair and audit it in
        one transaction. A later answer on the same pair replaces the first;
        the audit row holds the one it replaced."""
        if decision not in MERGE_VERDICTS:
            raise ValueError(f"decision must be one of {MERGE_VERDICTS}, not {decision!r}")
        if not stem_a or not stem_b or stem_a == stem_b:
            raise ValueError("a brand-merge decision needs two different stems")
        a, b = sorted((stem_a, stem_b))
        reviewer = reviewer or ""
        query = "SELECT * FROM brand_merge_decisions WHERE stem_a=? AND stem_b=?"
        before = self.conn.execute(query, (a, b)).fetchone()
        with self.conn:
            self.conn.execute(
                "INSERT INTO brand_merge_decisions (stem_a, stem_b, decision, reviewer, note, decided_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (stem_a, stem_b) DO UPDATE SET "
                "decision=excluded.decision, reviewer=excluded.reviewer, note=excluded.note, "
                "decided_at=excluded.decided_at",
                (a, b, decision, reviewer, note, _now()),
            )
            after = dict(self.conn.execute(query, (a, b)).fetchone())
            self._audit("", f"{a}|{b}", None, BRAND_MERGE_EVENT,
                        dict(before) if before else None, after, reviewer)
        return after

    def has_complaint(self, batch_id: str, row_key: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM complaints WHERE batch_id=? AND row_key=? LIMIT 1", (batch_id, row_key)
        ).fetchone() is not None
