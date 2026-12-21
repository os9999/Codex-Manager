"""SQLite persistence: schema, migrations, integrity and history queries."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import Sandbox, TempCase

from codex_manager.db import Database


class DatabaseTests(TempCase):
    def test_initialize_creates_schema_and_version(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        self.assertEqual(db.schema_version(), 2)
        ok, detail = db.integrity_check()
        self.assertTrue(ok, detail)
        db.close()

    def test_meta_round_trip_and_json(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        db.set_meta("app_settings", {"mode": "monitor_only", "theme": "dark"})
        self.assertEqual(db.get_meta("app_settings")["mode"], "monitor_only")
        db.set_meta("app_settings", {"mode": "adaptive_optimization"})
        self.assertEqual(db.get_meta("app_settings")["mode"], "adaptive_optimization")
        self.assertIsNone(db.get_meta("does_not_exist"))
        self.assertEqual(db.get_meta("does_not_exist", "fallback"), "fallback")
        db.delete_meta("app_settings")
        self.assertIsNone(db.get_meta("app_settings"))
        db.close()

    def test_event_logging_and_listing(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        db.add_event("warning", "backup", "Backup created", "5 files", {"backup_id": "cm-1"}, actor="user")
        db.add_event("info", "check", "Check completed", "ok", {}, actor="service")
        events = db.list_events(limit=10)
        self.assertEqual(len(events), 2)
        levels = {e["level"] for e in events}
        self.assertEqual(levels, {"warning", "info"})
        self.assertEqual(events[1]["level"], "warning")
        self.assertEqual(events[1]["data"]["backup_id"], "cm-1")
        self.assertEqual(events[1]["actor"], "user")
        cats = db.event_categories()
        self.assertIn("backup", cats)
        self.assertIn("check", cats)
        db.close()

    def test_catalog_run_recording_and_retrieval(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        run_id = db.add_catalog_run(
            {
                "checked_at": "2026-12-21T10:00:00Z",
                "source": "app-server",
                "complete": True,
                "authoritative": True,
                "fresh": True,
                "count": 13,
                "error": "",
                "models": [{"id": "gpt-6.2-sol"}],
                "changes": {"removed_confirmed": []},
            }
        )
        row = db.latest_catalog_run(with_models=True)
        assert row is not None
        self.assertEqual(row["count"], 13)
        self.assertTrue(row["authoritative"])
        self.assertEqual(len(row["models"]), 1)
        auth = db.latest_authoritative_catalog_run(with_models=True)
        assert auth is not None
        self.assertEqual(auth["id"], run_id)
        db.close()

    def test_usage_snapshot_recording(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        row_id = db.add_usage_snapshot(
            captured_at="2026-12-21T10:00:00Z",
            source="app-server:account/usage/read",
            rate={"ordinaryUsageAllowed": False, "rateLimits": {"primary": {"usedPercent": 100.0}}},
            usage={"summary": {"lifetimeTokens": 5}},
            error="",
        )
        self.assertIsInstance(row_id, int)
        latest = db.latest_successful_usage_snapshot()
        assert latest is not None
        self.assertEqual(latest["usage"]["summary"]["lifetimeTokens"], 5)
        self.assertFalse(latest["ordinary_usage_allowed"])
        db.close()

    def test_recommendation_upsert_supersede_and_status(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        rec_id = db.upsert_recommendation(
            {
                "fingerprint": "fp-1",
                "kind": "official_upgrade",
                "target_id": "base:default",
                "target_type": "base",
                "target_name": "Base configuration",
                "target_file": "config.toml",
                "role_category": "general_primary_reasoning",
                "current": {"model": "old"},
                "proposed": {"model": "new"},
                "reason": "upgrade",
                "risk_level": "low",
                "status": "pending",
                "evidence": {"catalog_authoritative": True},
                "priority": 10,
            }
        )
        self.assertIsInstance(rec_id, int)
        row = db.get_recommendation(rec_id)
        assert row is not None
        self.assertEqual(row["target_id"], "base:default")
        self.assertEqual(row["current"]["model"], "old")
        self.assertEqual(row["proposed"]["model"], "new")
        self.assertEqual(row["status"], "pending")
        # Re-upsert same fingerprint preserves id and does not duplicate.
        again = db.upsert_recommendation({**row, "status": "pending", "reason": "updated"})
        self.assertEqual(again, rec_id)
        # Listing pending returns it; supersede flips status.
        pending = db.list_recommendations(status="pending")
        self.assertEqual(len(pending), 1)
        db.update_recommendation_status(rec_id, "superseded")
        self.assertEqual(db.list_recommendations(status="pending"), [])
        self.assertEqual(db.get_recommendation(rec_id)["status"], "superseded")
        # get_recommendation_by_fingerprint
        fp_row = db.get_recommendation_by_fingerprint("fp-1")
        assert fp_row is not None
        self.assertEqual(fp_row["status"], "superseded")
        db.close()

    def test_backup_and_transaction_rows(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        db.add_backup(
            {
                "id": "cm-backup-1",
                "created_at": "2026-12-21T10:00:00Z",
                "reason": "test",
                "manifest_path": "/x/manifest.json",
                "files": [{"path": "config.toml"}],
                "file_count": 1,
                "total_bytes": 100,
                "status": "verified",
            }
        )
        b = db.get_backup("cm-backup-1")
        assert b is not None
        self.assertEqual(b["file_count"], 1)
        self.assertEqual(b["status"], "verified")
        db.update_backup_status("cm-backup-1", "failed")
        self.assertEqual(db.get_backup("cm-backup-1")["status"], "failed")

        db.add_transaction(
            {
                "id": "tx-1",
                "created_at": "2026-12-21T10:00:00Z",
                "status": "applied",
                "reason": "r",
                "mode": "automatic_maintenance",
                "backup_id": "cm-backup-1",
                "plan": {"files": [{"path": "config.toml"}]},
                "diff_text": "-old\n+new",
                "current_hashes": {},
                "proposed_hashes": {},
                "validation": {},
            }
        )
        tx = db.get_transaction("tx-1")
        assert tx is not None
        self.assertEqual(tx["status"], "applied")
        self.assertEqual(tx["diff_text"], "-old\n+new")
        self.assertEqual(len(db.list_transactions()), 1)
        db.close()

    def test_service_run_and_prune(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        run_id = db.add_service_run("2026-12-21T10:00:00Z", "monitor_only", "manual")
        self.assertIsInstance(run_id, int)
        db.add_catalog_run(
            {
                "checked_at": "2026-12-21T10:00:00Z",
                "source": "app-server",
                "complete": True,
                "authoritative": True,
                "fresh": True,
                "count": 3,
                "error": "",
                "models": [],
                "changes": {},
            }
        )
        db.finish_service_run(run_id, "ok", {"status": "ok", "catalog": {"count": 3}}, "")
        latest = db.latest_service_run()
        assert latest is not None
        self.assertEqual(latest["status"], "ok")
        self.assertEqual(latest["summary"]["catalog"]["count"], 3)
        counts = db.table_counts()
        self.assertGreaterEqual(counts["service_runs"], 1)
        self.assertGreaterEqual(counts["catalog_runs"], 1)
        db.close()

    def test_migration_from_v1_adds_target_id(self) -> None:
        # Simulate a v1 schema by creating the database at version 1 directly,
        # then let initialize() run migration 2.
        import sqlite3

        db_path = self.sb.paths.db_path
        db = Database(db_path)
        conn = db._connect()
        conn.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE recommendations (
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
            PRAGMA user_version = 1;
            """
        )
        conn.close()
        db.close()
        # Re-open: initialize should migrate to version 2 and add target_id.
        db2 = Database(db_path)
        db2.initialize()
        self.assertEqual(db2.schema_version(), 2)
        cols = db2.query("PRAGMA table_info(recommendations)")
        col_names = {c["name"] for c in cols}
        self.assertIn("target_id", col_names)
        db2.close()


if __name__ == "__main__":
    unittest.main()
