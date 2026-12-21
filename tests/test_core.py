"""Redaction, TOML preservation, verified backups and transaction rollback tests."""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
import unittest
from pathlib import Path

from helpers import SAMPLE_CONFIG, Sandbox, TempCase

from codex_manager.backup import BackupError, BackupManager
from codex_manager.codex_env import managed_files
from codex_manager.db import Database
from codex_manager.redaction import REDACTED, redact_obj, redact_text, safe_error
from codex_manager.toml_edit import MISSING, TomlEdit, TomlEditError, apply_toml_edits, set_toml_values
from codex_manager.transactions import TransactionConflict, TransactionError, TransactionManager


class RedactionTests(unittest.TestCase):
    def test_secret_shapes_are_redacted(self) -> None:
        samples = [
            'api_key = "sk-proj-abcdefghijklmnopqrstuvwxyz"',
            'password: "hunter2"',
            "Authorization: Bearer abcdefghijklmnop123456",
            "https://example.test/path?access_token=supersecrettoken&x=1",
            "export REFRESH_TOKEN=verysecretvalue",
            "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
            "github ghp_abcdefghijklmnopqrstuvwxyz1234567890",
            '{"client_secret":"my-secret-value","name":"ok"}',
        ]
        for sample in samples:
            cleaned = redact_text(sample)
            self.assertIn(REDACTED, cleaned, f"not redacted: {sample!r} -> {cleaned!r}")
            for needle in (
                "sk-proj-abcdefghijklmnopqrstuvwxyz",
                "hunter2",
                "abcdefghijklmnop123456",
                "supersecrettoken",
                "verysecretvalue",
                "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
                "ghp_abcdefghijklmnopqrstuvwxyz1234567890",
                "my-secret-value",
            ):
                self.assertNotIn(needle, cleaned)

    def test_redact_obj_handles_nested_secret_keys(self) -> None:
        payload = {
            "api_key": "sk-proj-abc123456789012345",
            "nested": {"refreshToken": "refresh-value", "safe": "keep", "auth_token": "abc"},
            "list": [{"password": "p"}, "Bearer abcdefghijklmnop"],
            "count": 3,
            "flag": True,
            "none": None,
        }
        clean = redact_obj(payload)
        self.assertEqual(clean["api_key"], REDACTED)
        self.assertEqual(clean["nested"]["refreshToken"], REDACTED)
        self.assertEqual(clean["nested"]["auth_token"], REDACTED)
        self.assertEqual(clean["nested"]["safe"], "keep")
        self.assertEqual(clean["list"][0]["password"], REDACTED)
        self.assertNotIn("abcdefghijklmnop", clean["list"][1])
        self.assertEqual(clean["count"], 3)
        self.assertTrue(clean["flag"])
        self.assertIsNone(clean["none"])

    def test_redact_obj_cycle_protection(self) -> None:
        data: dict[str, object] = {}
        data["self"] = data
        clean = redact_obj(data)
        self.assertIsInstance(clean, dict)

    def test_safe_error_truncates_and_redacts(self) -> None:
        exc = RuntimeError('failed with api_key="sk-proj-abcdefghijklmnopqrstuvwx" ' + "x" * 1000)
        text = safe_error(exc, limit=120)
        self.assertLessEqual(len(text), 120)
        self.assertNotIn("sk-proj-abcdefghijklmnopqrstuvwx", text)
        self.assertIn("RuntimeError", text)


class TomlEditTests(unittest.TestCase):
    def test_value_edit_preserves_comments_layout_and_unknown_tables(self) -> None:
        original = (
            '# top comment\n'
            'model = "gpt-6.2-sol"  # selected model\n'
            'model_reasoning_effort = "medium"\n'
            'model_verbosity = "low"\n\n'
            '[mcp_servers.node_repl]   # keep table comment\n'
            'command = "/usr/bin/true"\n'
            'args = [\n  "--flag",\n  "value",\n]\n'
            'startup_timeout_sec = 10\n'
        )
        edited = apply_toml_edits(
            original,
            [
                TomlEdit(("model",), "gpt-6.1-terra"),
                TomlEdit(("model_reasoning_effort",), "high"),
            ],
        )
        self.assertIn("# top comment", edited)
        self.assertIn('model = "gpt-6.1-terra"  # selected model', edited)
        self.assertIn('model_reasoning_effort = "high"', edited)
        self.assertIn("[mcp_servers.node_repl]   # keep table comment", edited)
        self.assertIn('args = [\n  "--flag",\n  "value",\n]', edited)
        parsed = tomllib.loads(edited)
        self.assertEqual(parsed["model"], "gpt-6.1-terra")
        self.assertEqual(parsed["model_reasoning_effort"], "high")
        self.assertEqual(parsed["mcp_servers"]["node_repl"]["startup_timeout_sec"], 10)
        # Layout outside the edited values is byte-for-byte intact.
        self.assertEqual(
            original.replace('"gpt-6.2-sol"  #', '"gpt-6.1-terra"  #').replace('"medium"', '"high"'),
            edited,
        )

    def test_nested_table_and_insert_missing_key(self) -> None:
        original = (
            'model = "gpt-6.2-sol"\n\n'
            '[agents]\n'
            'enabled = true\n'
            'default_subagent_model = "gpt-6-luna"\n'
            'default_subagent_reasoning_effort = "low"\n\n'
            '[mcp_servers.x]\n'
            'command = "/bin/true"\n'
        )
        edited = apply_toml_edits(
            original,
            [
                TomlEdit(("agents", "default_subagent_model"), "gpt-6.2-sol"),
                TomlEdit(("agents", "max_concurrent_threads_per_session"), 3),
                TomlEdit(("model_verbosity",), "low"),
            ],
        )
        parsed = tomllib.loads(edited)
        self.assertEqual(parsed["agents"]["default_subagent_model"], "gpt-6.2-sol")
        self.assertEqual(parsed["agents"]["max_concurrent_threads_per_session"], 3)
        self.assertEqual(parsed["model_verbosity"], "low")
        self.assertEqual(parsed["mcp_servers"]["x"]["command"], "/bin/true")
        # Inserted root key must appear before the first table header.
        self.assertLess(edited.index("model_verbosity"), edited.index("[agents]"))
        # Inserted [agents] key stays inside the [agents] section.
        agents_block = edited.split("[agents]", 1)[1].split("[mcp_servers.x]", 1)[0]
        self.assertIn("max_concurrent_threads_per_session = 3", agents_block)

    def test_quoted_keys_and_deletion(self) -> None:
        original = (
            '[agents."custom-key"]\n'
            'mode = "old"\n'
            'keep = "yes"\n'
        )
        edited = apply_toml_edits(
            original,
            [TomlEdit(("agents", "custom-key", "mode"), "new")],
        )
        parsed = tomllib.loads(edited)
        self.assertEqual(parsed["agents"]["custom-key"], {"mode": "new", "keep": "yes"})
        removed = set_toml_values(edited, {("agents", "custom-key", "mode"): MISSING})
        parsed_removed = tomllib.loads(removed)
        self.assertEqual(parsed_removed["agents"]["custom-key"], {"keep": "yes"})
        # Deleting an absent key is a verified no-op.
        self.assertEqual(set_toml_values(removed, {("not_there",): MISSING}), removed)

    def test_multiline_string_value_is_replaced_without_touching_neighbors(self) -> None:
        original = (
            '[x]\n'
            'text = """\n'
            'line one\n'
            'line two\n'
            '"""\n'
            'after = "keep"\n'
        )
        edited = apply_toml_edits(original, [TomlEdit(("x", "text"), "short")])
        parsed = tomllib.loads(edited)
        self.assertEqual(parsed["x"]["text"], "short")
        self.assertEqual(parsed["x"]["after"], "keep")

    def test_invalid_original_or_mismatched_semantics_raise(self) -> None:
        with self.assertRaises(TomlEditError):
            apply_toml_edits("model = [unterminated", [TomlEdit(("model",), "x")])
        with self.assertRaises(TomlEditError):
            apply_toml_edits("model = 'one'", [TomlEdit((), "x")])


class BackupAndTransactionTests(TempCase):
    def _managers(self) -> tuple[Database, BackupManager, TransactionManager]:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        backups = BackupManager(db, self.sb.codex_home, self.sb.paths.backups_dir)
        txs = TransactionManager(db, self.sb.codex_home, backups)
        return db, backups, txs

    def test_backup_excludes_credentials_and_verifies_integrity(self) -> None:
        db, backups, _txs = self._managers()
        manifest = backups.create("unit test backup")
        manifest_path = self.sb.paths.backups_dir / manifest["id"] / "manifest.json"
        stored = json.loads(manifest_path.read_text(encoding="utf-8"))
        paths = {item["path"] for item in stored["files"]}
        self.assertEqual(
            paths,
            {"config.toml", "balanced.config.toml", "economy.config.toml", "agents/implementer.toml"},
        )
        self.assertNotIn("auth.json", paths)
        self.assertNotIn("credentials.json", paths)
        self.assertNotIn("unrelated.txt", paths)
        backup_text = "\n".join(
            p.read_text(encoding="utf-8", errors="ignore")
            for p in (self.sb.paths.backups_dir / manifest["id"] / "files").rglob("*")
            if p.is_file()
        )
        self.assertNotIn("super-secret-auth-token", backup_text)
        self.assertNotIn("sk-should-not-copy", backup_text)
        ok, detail = backups.verify(manifest["id"])
        self.assertTrue(ok, detail)
        # Tamper with a stored file: verification must fail and DB status updates.
        tampered = self.sb.paths.backups_dir / manifest["id"] / "files" / "config.toml"
        tampered.write_text('# tampered\nmodel = "evil"\n', encoding="utf-8")
        ok, detail = backups.verify(manifest["id"])
        self.assertFalse(ok)
        self.assertIn("checksum mismatch", detail)
        self.assertEqual(db.get_backup(manifest["id"])["status"], "failed")
        with self.assertRaises(BackupError):
            backups.restore(manifest["id"])

    def test_manifest_tamper_and_unsafe_paths_rejected(self) -> None:
        db, backups, _txs = self._managers()
        manifest = backups.create("manifest integrity")
        manifest_path = self.sb.paths.backups_dir / manifest["id"] / "manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data["reason"] = "tampered reason"
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        ok, detail = backups.verify(manifest["id"])
        self.assertFalse(ok)
        self.assertIn("signature mismatch", detail)
        with self.assertRaises(BackupError):
            backups.create("bad extra", extra_paths=["../outside.txt"])
        with self.assertRaises(BackupError):
            backups.create("bad extra", extra_paths=["auth.json"])

    def test_restore_recovers_modified_files_and_keeps_safety_backup(self) -> None:
        db, backups, _txs = self._managers()
        manifest = backups.create("before manual change")
        original_config = (self.sb.codex_home / "config.toml").read_text(encoding="utf-8")
        (self.sb.codex_home / "config.toml").write_text('model = "broken"\n', encoding="utf-8")
        (self.sb.codex_home / "balanced.config.toml").unlink()
        info = backups.restore(manifest["id"], reason="test restore")
        self.assertEqual((self.sb.codex_home / "config.toml").read_text(encoding="utf-8"), original_config)
        self.assertTrue((self.sb.codex_home / "balanced.config.toml").is_file())
        self.assertIn("config.toml", info["restored_files"])
        self.assertIsNotNone(info["safety_backup_id"])
        self.assertNotEqual(info["safety_backup_id"], manifest["id"])
        # The safety backup captured the broken pre-restore state.
        safety_manifest = json.loads(
            (self.sb.paths.backups_dir / info["safety_backup_id"] / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertTrue(any(f["path"] == "config.toml" for f in safety_manifest["files"]))
        # Unmanaged files are never touched by backups or restores.
        self.assertTrue((self.sb.codex_home / "auth.json").is_file())
        self.assertTrue((self.sb.codex_home / "unrelated.txt").is_file())

    def test_transaction_apply_verify_rollback_roundtrip(self) -> None:
        db, backups, txs = self._managers()
        original = (self.sb.codex_home / "config.toml").read_text(encoding="utf-8")
        proposed = apply_toml_edits(original, [TomlEdit(("model",), "gpt-6.1-terra")])
        tx = txs.apply(
            {"config.toml": {"proposed": proposed, "base_sha256": hashlib.sha256(original.encode("utf-8")).hexdigest()}},
            reason="unit rollback roundtrip",
            mode="automatic_maintenance",
            actor="test",
        )
        self.assertEqual(tx["status"], "applied")
        self.assertIn('-model = "gpt-6.2-sol"', tx["diff_text"])
        self.assertIn('+model = "gpt-6.1-terra"', tx["diff_text"])
        self.assertIn("# User-authored base config", (self.sb.codex_home / "config.toml").read_text(encoding="utf-8"))
        ok, detail = backups.verify(tx["backup_id"])
        self.assertTrue(ok, detail)
        ok, detail = txs.verify_transaction(tx["id"])
        self.assertTrue(ok, detail)
        rolled = txs.rollback(tx["id"], actor="test")
        self.assertEqual(rolled["status"], "rolled_back")
        self.assertEqual((self.sb.codex_home / "config.toml").read_text(encoding="utf-8"), original)
        # Rolling back twice is idempotent.
        again = txs.rollback(tx["id"], actor="test")
        self.assertEqual(again["status"], "rolled_back")

    def test_transaction_rejects_stale_base_and_path_escapes(self) -> None:
        db, backups, txs = self._managers()
        with self.assertRaises(TransactionConflict):
            txs.apply(
                {"config.toml": {"proposed": 'model = "x"\n', "base_sha256": "0" * 64}},
                reason="stale base",
                mode="automatic_maintenance",
            )
        self.assertEqual((self.sb.codex_home / "config.toml").read_text(encoding="utf-8"), SAMPLE_CONFIG)
        for bad in ("../escape.toml", "/etc/passwd", "auth.json", "credentials.json", "agents/../x.toml"):
            with self.assertRaises(TransactionError):
                txs.apply({bad: "model = 'x'\n"}, reason="escape", mode="automatic_maintenance")
        self.assertEqual(db.list_transactions(), [])

    def test_transaction_validation_failure_rolls_back_and_removes_created_agent(self) -> None:
        db, backups, txs = self._managers()
        original = (self.sb.codex_home / "config.toml").read_text(encoding="utf-8")
        calls = {"n": 0}

        def fail_after_write(_proposed: dict[str, str]) -> None:
            calls["n"] += 1
            if calls["n"] == 2:
                raise ValueError("simulated post-write validation failure")

        proposed_config = apply_toml_edits(original, [TomlEdit(("model",), "gpt-6.1-terra")])
        new_agent = 'name = "temporary"\nmodel = "gpt-6-luna"\nmodel_reasoning_effort = "low"\n'
        with self.assertRaises(TransactionError):
            txs.apply(
                {
                    "config.toml": {"proposed": proposed_config},
                    "agents/temporary.toml": {"proposed": new_agent},
                },
                reason="failure injection",
                mode="automatic_maintenance",
                validate_callback=fail_after_write,
            )
        self.assertGreaterEqual(calls["n"], 2)
        self.assertEqual((self.sb.codex_home / "config.toml").read_text(encoding="utf-8"), original)
        self.assertFalse((self.sb.codex_home / "agents" / "temporary.toml").exists())
        txs_rows = db.list_transactions()
        self.assertEqual(len(txs_rows), 1)
        self.assertEqual(txs_rows[0]["status"], "rolled_back")
        self.assertIn("simulated post-write", txs_rows[0]["error"])
        ok, detail = backups.verify(txs_rows[0]["backup_id"])
        self.assertTrue(ok, detail)

    def test_transaction_refuses_non_string_config_model_and_absent_agents_md(self) -> None:
        _db, _backups, txs = self._managers()
        with self.assertRaises(TransactionError):
            txs.apply({"config.toml": {"proposed": 'model = 123\n'}}, reason="bad type", mode="automatic_maintenance")
        with self.assertRaises(TransactionError):
            txs.apply({"AGENTS.md": {"proposed": "# notes\n"}}, reason="absent instructions", mode="automatic_maintenance")

    def test_transaction_refuses_symlink_target(self) -> None:
        _db, _backups, txs = self._managers()
        outside = self.sb.root / "outside.toml"
        outside.write_text('model = "untouched"\n', encoding="utf-8")
        target = self.sb.codex_home / "balanced.config.toml"
        target.unlink()
        os.symlink(outside, target)
        with self.assertRaises(TransactionError):
            txs.apply(
                {"balanced.config.toml": {"proposed": 'model = "changed"\n'}},
                reason="symlink test",
                mode="automatic_maintenance",
            )
        self.assertEqual(outside.read_text(encoding="utf-8"), 'model = "untouched"\n')

    def test_manual_rollback_refuses_if_file_changed_after_transaction(self) -> None:
        _db, _backups, txs = self._managers()
        original = (self.sb.codex_home / "config.toml").read_text(encoding="utf-8")
        proposed = apply_toml_edits(original, [TomlEdit(("model",), "gpt-6.1-terra")])
        tx = txs.apply({"config.toml": {"proposed": proposed}}, reason="apply then edit", mode="automatic_maintenance")
        # User edits the file afterwards; rollback must refuse to overwrite it.
        (self.sb.codex_home / "config.toml").write_text('model = "user-newer"\n', encoding="utf-8")
        with self.assertRaises(TransactionError):
            txs.rollback(tx["id"])
        self.assertEqual((self.sb.codex_home / "config.toml").read_text(encoding="utf-8"), 'model = "user-newer"\n')

    def test_backup_prune_removes_oldest_beyond_retention(self) -> None:
        db, backups, _txs = self._managers()
        manifests = [backups.create(f"prune test {i}") for i in range(3)]
        removed = backups.prune(retention_count=2, retention_days=365)
        self.assertEqual(removed, [manifests[0]["id"]])
        self.assertFalse((self.sb.paths.backups_dir / manifests[0]["id"]).exists())
        self.assertTrue((self.sb.paths.backups_dir / manifests[1]["id"]).is_dir())
        self.assertTrue((self.sb.paths.backups_dir / manifests[2]["id"]).is_dir())
        self.assertEqual(db.get_backup(manifests[0]["id"])["status"], "missing")


if __name__ == "__main__":
    unittest.main()
