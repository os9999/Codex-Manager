"""SQLite persistence, schema migrations and history queries.

All application state is local.  The database never stores credentials,
prompts, project source code or conversation contents.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Iterable, Iterator

from .util import atomic_write_json, json_dumps, now_iso, sha256_text

def _migrate_recommendations_target_id(conn: sqlite3.Connection) -> None:
    """Add ``target_id`` to recommendations if absent (idempotent)."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(recommendations)").fetchall()}
    if "target_id" not in cols:
        conn.execute(
            "ALTER TABLE recommendations ADD COLUMN target_id TEXT NOT NULL DEFAULT ''"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_recommendations_target ON recommendations(target_id)"
    )


SCHEMA_VERSION = 2

_MIGRATIONS: list[tuple[int, str | Callable[[sqlite3.Connection], None]]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            level TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            data_json TEXT NOT NULL DEFAULT '{}',
            actor TEXT NOT NULL DEFAULT 'system'
        );
        CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
        CREATE INDEX IF NOT EXISTS idx_events_category ON events(category);

        CREATE TABLE IF NOT EXISTS catalog_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checked_at TEXT NOT NULL,
            source TEXT NOT NULL,
            complete INTEGER NOT NULL,
            authoritative INTEGER NOT NULL,
            fresh INTEGER NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            models_json TEXT NOT NULL DEFAULT '[]',
            changes_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_catalog_runs_checked ON catalog_runs(checked_at DESC);

        CREATE TABLE IF NOT EXISTS usage_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            captured_at TEXT NOT NULL,
            source TEXT NOT NULL,
            rate_json TEXT NOT NULL DEFAULT 'null',
            usage_json TEXT NOT NULL DEFAULT 'null',
            ordinary_usage_allowed INTEGER,
            error TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_usage_captured ON usage_snapshots(captured_at DESC);

        CREATE TABLE IF NOT EXISTS recommendations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fingerprint TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            kind TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_name TEXT NOT NULL,
            target_file TEXT NOT NULL DEFAULT '',
            role_category TEXT NOT NULL DEFAULT '',
            current_json TEXT NOT NULL DEFAULT '{}',
            proposed_json TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL DEFAULT '',
            risk_level TEXT NOT NULL DEFAULT 'low',
            status TEXT NOT NULL DEFAULT 'pending',
            evidence_json TEXT NOT NULL DEFAULT '{}',
            transaction_id TEXT,
            priority INTEGER NOT NULL DEFAULT 100
        );
        CREATE INDEX IF NOT EXISTS idx_recommendations_status ON recommendations(status);

        CREATE TABLE IF NOT EXISTS backups (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            reason TEXT NOT NULL,
            manifest_path TEXT NOT NULL,
            files_json TEXT NOT NULL,
            file_count INTEGER NOT NULL,
            total_bytes INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'verified',
            transaction_id TEXT
        );

        CREATE TABLE IF NOT EXISTS transactions (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            completed_at TEXT,
            status TEXT NOT NULL,
            reason TEXT NOT NULL,
            mode TEXT NOT NULL,
            backup_id TEXT,
            plan_json TEXT NOT NULL,
            diff_text TEXT NOT NULL DEFAULT '',
            current_hashes_json TEXT NOT NULL DEFAULT '{}',
            proposed_hashes_json TEXT NOT NULL DEFAULT '{}',
            validation_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '',
            rolled_back_at TEXT
        );

        CREATE TABLE IF NOT EXISTS benchmarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            model TEXT NOT NULL,
            reasoning_effort TEXT NOT NULL,
            role_category TEXT NOT NULL,
            case_id TEXT NOT NULL,
            success INTEGER NOT NULL,
            completed INTEGER NOT NULL,
            verification_pass INTEGER NOT NULL,
            rework_count INTEGER NOT NULL DEFAULT 0,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            credits_micros INTEGER,
            tokens INTEGER,
            quality_score REAL NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS service_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            mode TEXT NOT NULL,
            trigger TEXT NOT NULL DEFAULT 'manual',
            summary_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT ''
        );
        """,
    ),
    (
        2,
        _migrate_recommendations_target_id,
    ),
]


class DatabaseError(Exception):
    pass


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._local = threading.local()
        self._write_lock = threading.RLock()

    # -- connections -------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=30.0, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 30000")
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        with self._write_lock:
            conn.execute("PRAGMA journal_mode = WAL")
            current = int(conn.execute("PRAGMA user_version").fetchone()[0])
            for version, script in _MIGRATIONS:
                if version <= current:
                    continue
                if callable(script):
                    with self._write_lock:
                        conn.execute("BEGIN IMMEDIATE")
                        try:
                            script(conn)
                            conn.execute(f"PRAGMA user_version = {version}")
                            conn.execute("COMMIT")
                        except BaseException:
                            with contextlib.suppress(sqlite3.Error):
                                conn.execute("ROLLBACK")
                            raise
                else:
                    conn.executescript(
                        "BEGIN IMMEDIATE;\n" + script + f"\nPRAGMA user_version = {version};\nCOMMIT;"
                    )
                current = version
            if current != SCHEMA_VERSION:
                raise DatabaseError(f"Unsupported schema version {current} (expected {SCHEMA_VERSION})")

    def schema_version(self) -> int:
        return int(self._connect().execute("PRAGMA user_version").fetchone()[0])

    def integrity_check(self) -> tuple[bool, str]:
        try:
            row = self._connect().execute("PRAGMA integrity_check").fetchone()
            value = str(row[0]) if row else "unknown"
            return value.lower() == "ok", value
        except sqlite3.Error as exc:
            return False, str(exc)

    # -- primitives --------------------------------------------------------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        conn = self._connect()
        with self._write_lock:
            cur = conn.execute(sql, tuple(params))
            return cur.lastrowid

    def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        conn = self._connect()
        with self._write_lock:
            conn.executemany(sql, [tuple(r) for r in rows])

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        rows = self._connect().execute(sql, tuple(params)).fetchall()
        return [dict(row) for row in rows]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        row = self._connect().execute(sql, tuple(params)).fetchone()
        return dict(row) if row is not None else None

    def scalar(self, sql: str, params: Iterable[Any] = ()) -> Any:
        row = self._connect().execute(sql, tuple(params)).fetchone()
        return row[0] if row is not None else None

    # -- meta --------------------------------------------------------------
    def get_meta(self, key: str, default: Any = None) -> Any:
        row = self.query_one("SELECT value_json FROM meta WHERE key = ?", (key,))
        if row is None:
            return default
        try:
            return json.loads(row["value_json"])
        except ValueError:
            return default

    def set_meta(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO meta(key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
            (key, json_dumps(value), now_iso()),
        )

    def delete_meta(self, key: str) -> None:
        self.execute("DELETE FROM meta WHERE key = ?", (key,))

    # -- events ------------------------------------------------------------
    def add_event(
        self,
        level: str,
        category: str,
        title: str,
        detail: str = "",
        data: dict[str, Any] | None = None,
        actor: str = "system",
    ) -> int:
        return int(
            self.execute(
                "INSERT INTO events(ts, level, category, title, detail, data_json, actor) VALUES (?,?,?,?,?,?,?)",
                (now_iso(), level, category, title, detail, json_dumps(data or {}), actor),
            )
        )

    def list_events(
        self,
        *,
        limit: int = 200,
        level: str | None = None,
        category: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if level and level != "all":
            clauses.append("level = ?")
            params.append(level)
        if category and category != "all":
            clauses.append("category = ?")
            params.append(category)
        if search:
            clauses.append("(title LIKE ? OR detail LIKE ? OR category LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(int(limit))
        rows = self.query(f"SELECT * FROM events{where} ORDER BY id DESC LIMIT ?", params)
        for row in rows:
            try:
                row["data"] = json.loads(row.pop("data_json"))
            except ValueError:
                row["data"] = {}
        return rows

    def event_categories(self) -> list[str]:
        return [r["category"] for r in self.query("SELECT DISTINCT category FROM events ORDER BY category")]

    # -- meta/backups helpers used by tests and recovery -------------------
    def write_export_bundle(self, target: Path) -> None:
        """Write a redacted, non-secret diagnostic bundle (no credentials)."""
        from .redaction import redact_obj

        bundle = {
            "exported_at": now_iso(),
            "schema_version": self.schema_version(),
            "events": redact_obj(self.list_events(limit=2000)),
            "recommendations": redact_obj(self.list_recommendations(limit=2000)),
            "transactions": redact_obj(self.list_transactions(limit=500)),
            "backups": redact_obj(self.list_backups(limit=500)),
        }
        atomic_write_json(target, bundle)

    # -- catalog -----------------------------------------------------------
    def add_catalog_run(self, run: dict[str, Any]) -> int:
        return int(
            self.execute(
                "INSERT INTO catalog_runs(checked_at, source, complete, authoritative, fresh, count, error, models_json, changes_json) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    run["checked_at"],
                    run["source"],
                    int(bool(run.get("complete"))),
                    int(bool(run.get("authoritative"))),
                    int(bool(run.get("fresh"))),
                    int(run.get("count", 0)),
                    run.get("error", ""),
                    json_dumps(run.get("models", [])),
                    json_dumps(run.get("changes", {})),
                ),
            )
        )

    @staticmethod
    def _decode_catalog_row(row: dict[str, Any] | None, *, with_models: bool = False) -> dict[str, Any] | None:
        if row is None:
            return None
        row = dict(row)
        for key in ("complete", "authoritative", "fresh"):
            row[key] = bool(row[key])
        changes = row.pop("changes_json", "{}")
        try:
            row["changes"] = json.loads(changes)
        except ValueError:
            row["changes"] = {}
        models_json = row.pop("models_json", None)
        if with_models:
            try:
                row["models"] = json.loads(models_json or "[]")
            except ValueError:
                row["models"] = []
        return row

    def latest_catalog_run(self, *, with_models: bool = False) -> dict[str, Any] | None:
        row = self.query_one("SELECT * FROM catalog_runs ORDER BY id DESC LIMIT 1")
        return self._decode_catalog_row(row, with_models=with_models)

    def latest_authoritative_catalog_run(self, *, with_models: bool = False) -> dict[str, Any] | None:
        row = self.query_one("SELECT * FROM catalog_runs WHERE authoritative = 1 AND complete = 1 ORDER BY id DESC LIMIT 1")
        return self._decode_catalog_row(row, with_models=with_models)

    def previous_authoritative_catalog_run(self, before_id: int, *, with_models: bool = False) -> dict[str, Any] | None:
        row = self.query_one(
            "SELECT * FROM catalog_runs WHERE authoritative = 1 AND complete = 1 AND id < ? ORDER BY id DESC LIMIT 1",
            (int(before_id),),
        )
        return self._decode_catalog_row(row, with_models=with_models)

    def list_catalog_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.query("SELECT * FROM catalog_runs ORDER BY id DESC LIMIT ?", (int(limit),))
        return [self._decode_catalog_row(r) or {} for r in rows]

    # -- usage -------------------------------------------------------------
    def add_usage_snapshot(
        self,
        *,
        captured_at: str,
        source: str,
        rate: dict[str, Any] | None,
        usage: dict[str, Any] | None,
        error: str = "",
    ) -> int:
        allowed = None
        if isinstance(rate, dict) and isinstance(rate.get("ordinaryUsageAllowed"), bool):
            allowed = int(bool(rate["ordinaryUsageAllowed"]))
        return int(
            self.execute(
                "INSERT INTO usage_snapshots(captured_at, source, rate_json, usage_json, ordinary_usage_allowed, error) "
                "VALUES (?,?,?,?,?,?)",
                (
                    captured_at,
                    source,
                    json_dumps(rate) if rate is not None else "null",
                    json_dumps(usage) if usage is not None else "null",
                    allowed,
                    error,
                ),
            )
        )

    @staticmethod
    def _decode_usage_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        row = dict(row)
        for key, out in (("rate_json", "rate"), ("usage_json", "usage")):
            raw = row.pop(key, "null")
            try:
                row[out] = json.loads(raw)
            except ValueError:
                row[out] = None
        return row

    def latest_usage_snapshot(self) -> dict[str, Any] | None:
        return self._decode_usage_row(self.query_one("SELECT * FROM usage_snapshots ORDER BY id DESC LIMIT 1"))

    def latest_successful_usage_snapshot(self) -> dict[str, Any] | None:
        return self._decode_usage_row(
            self.query_one("SELECT * FROM usage_snapshots WHERE rate_json IS NOT NULL AND rate_json != 'null' ORDER BY id DESC LIMIT 1")
        )

    def list_usage_snapshots(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.query("SELECT * FROM usage_snapshots ORDER BY id DESC LIMIT ?", (int(limit),))
        return [self._decode_usage_row(r) or {} for r in rows]

    # -- recommendations ---------------------------------------------------
    @staticmethod
    def _decode_recommendation(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        row = dict(row)
        for key, out in (
            ("current_json", "current"),
            ("proposed_json", "proposed"),
            ("evidence_json", "evidence"),
        ):
            raw = row.pop(key, "{}")
            try:
                row[out] = json.loads(raw)
            except ValueError:
                row[out] = {}
        return row

    def upsert_recommendation(self, rec: dict[str, Any]) -> int:
        """Insert or refresh a recommendation keyed by fingerprint.

        Existing user decisions (rejected/applied) are preserved: a rejected
        suggestion stays rejected unless its content changes.
        """
        existing = self.query_one("SELECT * FROM recommendations WHERE fingerprint = ?", (rec["fingerprint"],))
        now = now_iso()
        if existing is None:
            return int(
                self.execute(
                    "INSERT INTO recommendations(fingerprint, created_at, updated_at, kind, target_id, target_type, target_name, target_file, "
                    "role_category, current_json, proposed_json, reason, risk_level, status, evidence_json, priority) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        rec["fingerprint"],
                        now,
                        now,
                        rec["kind"],
                        rec.get("target_id", ""),
                        rec["target_type"],
                        rec["target_name"],
                        rec.get("target_file", ""),
                        rec.get("role_category", ""),
                        json_dumps(rec.get("current", {})),
                        json_dumps(rec.get("proposed", {})),
                        rec.get("reason", ""),
                        rec.get("risk_level", "low"),
                        rec.get("status", "pending"),
                        json_dumps(rec.get("evidence", {})),
                        int(rec.get("priority", 100)),
                    ),
                )
            )
        self.execute(
            "UPDATE recommendations SET updated_at = ?, target_id = ?, target_type = ?, target_name = ?, target_file = ?, "
            "role_category = ?, reason = ?, evidence_json = ?, priority = ?, proposed_json = ? "
            "WHERE id = ? AND status NOT IN ('applied','rejected')",
            (
                now,
                rec.get("target_id", ""),
                rec.get("target_type", ""),
                rec.get("target_name", ""),
                rec.get("target_file", ""),
                rec.get("role_category", ""),
                rec.get("reason", ""),
                json_dumps(rec.get("evidence", {})),
                int(rec.get("priority", 100)),
                json_dumps(rec.get("proposed", {})),
                int(existing["id"]),
            ),
        )
        return int(existing["id"])

    def get_recommendation(self, rec_id: int) -> dict[str, Any] | None:
        return self._decode_recommendation(self.query_one("SELECT * FROM recommendations WHERE id = ?", (int(rec_id),)))

    def get_recommendation_by_fingerprint(self, fingerprint: str) -> dict[str, Any] | None:
        return self._decode_recommendation(
            self.query_one("SELECT * FROM recommendations WHERE fingerprint = ?", (fingerprint,))
        )

    def list_recommendations(
        self,
        *,
        status: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        if status:
            rows = self.query(
                "SELECT * FROM recommendations WHERE status = ? ORDER BY priority ASC, id DESC LIMIT ?",
                (status, int(limit)),
            )
        else:
            rows = self.query("SELECT * FROM recommendations ORDER BY id DESC LIMIT ?", (int(limit),))
        return [self._decode_recommendation(r) or {} for r in rows]

    def update_recommendation_status(
        self,
        rec_id: int,
        status: str,
        *,
        transaction_id: str | None = None,
    ) -> None:
        if status not in {"pending", "approved", "rejected", "deferred", "applied", "superseded"}:
            raise ValueError(f"invalid recommendation status: {status}")
        self.execute(
            "UPDATE recommendations SET status = ?, updated_at = ?, transaction_id = COALESCE(?, transaction_id) WHERE id = ?",
            (status, now_iso(), transaction_id, int(rec_id)),
        )

    # -- backups -----------------------------------------------------------
    def add_backup(self, backup: dict[str, Any]) -> None:
        self.execute(
            "INSERT INTO backups(id, created_at, reason, manifest_path, files_json, file_count, total_bytes, status, transaction_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                backup["id"],
                backup["created_at"],
                backup["reason"],
                backup["manifest_path"],
                json_dumps(backup.get("files", [])),
                int(backup.get("file_count", len(backup.get("files", [])))),
                int(backup.get("total_bytes", 0)),
                backup.get("status", "verified"),
                backup.get("transaction_id"),
            ),
        )

    @staticmethod
    def _decode_backup(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        row = dict(row)
        try:
            row["files"] = json.loads(row.pop("files_json", "[]"))
        except ValueError:
            row["files"] = []
        return row

    def get_backup(self, backup_id: str) -> dict[str, Any] | None:
        return self._decode_backup(self.query_one("SELECT * FROM backups WHERE id = ?", (backup_id,)))

    def list_backups(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.query("SELECT * FROM backups ORDER BY created_at DESC, id DESC LIMIT ?", (int(limit),))
        return [self._decode_backup(r) or {} for r in rows]

    def update_backup_status(self, backup_id: str, status: str) -> None:
        self.execute("UPDATE backups SET status = ? WHERE id = ?", (status, backup_id))

    # -- transactions ------------------------------------------------------
    @staticmethod
    def _decode_transaction(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        row = dict(row)
        for key, out in (
            ("plan_json", "plan"),
            ("validation_json", "validation"),
            ("current_hashes_json", "current_hashes"),
            ("proposed_hashes_json", "proposed_hashes"),
        ):
            raw = row.pop(key, "{}")
            try:
                row[out] = json.loads(raw)
            except ValueError:
                row[out] = {}
        return row

    def add_transaction(self, tx: dict[str, Any]) -> None:
        self.execute(
            "INSERT INTO transactions(id, created_at, completed_at, status, reason, mode, backup_id, plan_json, diff_text, "
            "current_hashes_json, proposed_hashes_json, validation_json, error, rolled_back_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                tx["id"],
                tx["created_at"],
                tx.get("completed_at"),
                tx["status"],
                tx.get("reason", ""),
                tx.get("mode", "monitor_only"),
                tx.get("backup_id"),
                json_dumps(tx.get("plan", {})),
                tx.get("diff_text", ""),
                json_dumps(tx.get("current_hashes", {})),
                json_dumps(tx.get("proposed_hashes", {})),
                json_dumps(tx.get("validation", {})),
                tx.get("error", ""),
                tx.get("rolled_back_at"),
            ),
        )

    def update_transaction(self, tx_id: str, **fields: Any) -> None:
        allowed = {
            "completed_at",
            "status",
            "backup_id",
            "plan",
            "diff_text",
            "current_hashes",
            "proposed_hashes",
            "validation",
            "error",
            "rolled_back_at",
        }
        sets: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in allowed:
                raise ValueError(f"cannot update transaction field {key}")
            if key in {"plan", "current_hashes", "proposed_hashes", "validation"}:
                sets.append(f"{key}_json = ?")
                params.append(json_dumps(value))
            else:
                sets.append(f"{key} = ?")
                params.append(value)
        if not sets:
            return
        params.append(tx_id)
        self.execute(f"UPDATE transactions SET {', '.join(sets)} WHERE id = ?", params)

    def get_transaction(self, tx_id: str) -> dict[str, Any] | None:
        return self._decode_transaction(self.query_one("SELECT * FROM transactions WHERE id = ?", (tx_id,)))

    def list_transactions(self, limit: int = 500, *, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self.query("SELECT * FROM transactions WHERE status = ? ORDER BY created_at DESC LIMIT ?", (status, int(limit)))
        else:
            rows = self.query("SELECT * FROM transactions ORDER BY created_at DESC LIMIT ?", (int(limit),))
        return [self._decode_transaction(r) or {} for r in rows]

    # -- benchmarks --------------------------------------------------------
    def add_benchmark(self, result: dict[str, Any]) -> int:
        return int(
            self.execute(
                "INSERT INTO benchmarks(run_at, model, reasoning_effort, role_category, case_id, success, completed, "
                "verification_pass, rework_count, duration_ms, credits_micros, tokens, quality_score, notes) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    result.get("run_at", now_iso()),
                    result["model"],
                    result.get("reasoning_effort", ""),
                    result.get("role_category", ""),
                    result["case_id"],
                    int(bool(result.get("success"))),
                    int(bool(result.get("completed"))),
                    int(bool(result.get("verification_pass"))),
                    int(result.get("rework_count", 0)),
                    int(result.get("duration_ms", 0)),
                    result.get("credits_micros"),
                    result.get("tokens"),
                    float(result.get("quality_score", 0.0)),
                    result.get("notes", ""),
                ),
            )
        )

    def list_benchmarks(self, limit: int = 1000) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM benchmarks ORDER BY id DESC LIMIT ?", (int(limit),))

    def benchmark_summary(self, *, role_category: str | None = None) -> list[dict[str, Any]]:
        where = " WHERE role_category = ?" if role_category else ""
        params: tuple[Any, ...] = (role_category,) if role_category else ()
        return self.query(
            "SELECT model, reasoning_effort, role_category, COUNT(*) AS samples, "
            "SUM(completed) AS completed_count, SUM(verification_pass) AS verified_count, "
            "AVG(quality_score) AS avg_quality, AVG(duration_ms) AS avg_duration_ms, "
            "AVG(credits_micros) AS avg_credits_micros, SUM(tokens) AS total_tokens, MIN(run_at) AS first_run, MAX(run_at) AS last_run "
            f"FROM benchmarks{where} GROUP BY model, reasoning_effort, role_category "
            "ORDER BY role_category, model, reasoning_effort",
            params,
        )

    def benchmarks_today_count(self) -> int:
        today = now_iso()[:10]
        return int(self.scalar("SELECT COUNT(*) FROM benchmarks WHERE run_at LIKE ?", (today + "%",)) or 0)

    # -- service runs ------------------------------------------------------
    def add_service_run(self, started_at: str, mode: str, trigger: str) -> int:
        return int(
            self.execute(
                "INSERT INTO service_runs(started_at, status, mode, trigger) VALUES (?,?,?,?)",
                (started_at, "running", mode, trigger),
            )
        )

    def finish_service_run(self, run_id: int, status: str, summary: dict[str, Any], error: str = "") -> None:
        self.execute(
            "UPDATE service_runs SET finished_at = ?, status = ?, summary_json = ?, error = ? WHERE id = ?",
            (now_iso(), status, json_dumps(summary), error, int(run_id)),
        )

    def latest_service_run(self) -> dict[str, Any] | None:
        row = self.query_one("SELECT * FROM service_runs ORDER BY id DESC LIMIT 1")
        if row is None:
            return None
        row = dict(row)
        try:
            row["summary"] = json.loads(row.pop("summary_json", "{}"))
        except ValueError:
            row["summary"] = {}
        return row

    # -- retention / pruning ----------------------------------------------
    def prune(self, *, event_cutoff: str, usage_cutoff: str) -> dict[str, int]:
        deleted_events = int(self.scalar("SELECT COUNT(*) FROM events WHERE ts < ?", (event_cutoff,)) or 0)
        deleted_usage = int(self.scalar("SELECT COUNT(*) FROM usage_snapshots WHERE captured_at < ?", (usage_cutoff,)) or 0)
        self.execute("DELETE FROM events WHERE ts < ?", (event_cutoff,))
        self.execute("DELETE FROM usage_snapshots WHERE captured_at < ?", (usage_cutoff,))
        self.execute("DELETE FROM service_runs WHERE started_at < ?", (event_cutoff,))
        self.execute("DELETE FROM catalog_runs WHERE checked_at < ? AND id NOT IN (SELECT id FROM catalog_runs ORDER BY id DESC LIMIT 50)", (event_cutoff,))
        return {"events": deleted_events, "usage_snapshots": deleted_usage}

    def table_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for table in (
            "events",
            "catalog_runs",
            "usage_snapshots",
            "recommendations",
            "backups",
            "transactions",
            "benchmarks",
            "service_runs",
        ):
            counts[table] = int(self.scalar(f"SELECT COUNT(*) FROM {table}") or 0)
        return counts

    def storage_fingerprint(self) -> str:
        return sha256_text(json_dumps(self.table_counts()))[:16]
