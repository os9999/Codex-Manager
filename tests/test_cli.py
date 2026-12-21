"""CLI commands that do not require live model inference."""

from __future__ import annotations

import argparse
import json
import unittest
from io import StringIO
from unittest.mock import patch

from helpers import Sandbox, TempCase

from codex_manager.cli import build_parser, main
from codex_manager.engine import CodexManagerEngine


class CLITests(TempCase):
    def _engine(self) -> CodexManagerEngine:
        return CodexManagerEngine(self.sb.paths)

    def test_parser_builds_and_dispatches(self) -> None:
        parser = build_parser()
        for argv in (["--version"], ["gui", "--help"], ["check-now", "--help"], ["status", "--help"]):
            with self.assertRaises(SystemExit):
                parser.parse_args(argv)
        # No command launches GUI by default (returns via run_gui path which we won't enter here).
        ns = parser.parse_args(["check-now", "--json"])
        self.assertEqual(ns.command, "check-now")
        self.assertEqual(ns.trigger, "manual")
        self.assertTrue(ns.json)

    def test_backup_create_list_verify_prune(self) -> None:
        engine = self._engine()
        engine.ensure_reference_backup()

        out = StringIO()
        with patch("sys.stdout", out):
            rc = main(["backup", "create", "--reason", "cli test", "--home", str(self.sb.home), "--codex-home", str(self.sb.codex_home)])
        self.assertEqual(rc, 0)
        backup_id = out.getvalue().strip()
        self.assertTrue(backup_id.startswith("cm-"))

        out = StringIO()
        with patch("sys.stdout", out):
            rc = main(["backup", "list", "--home", str(self.sb.home), "--codex-home", str(self.sb.codex_home)])
        self.assertEqual(rc, 0)
        self.assertIn(backup_id, out.getvalue())

        out = StringIO()
        with patch("sys.stdout", out):
            rc = main(["backup", "verify", backup_id, "--home", str(self.sb.home), "--codex-home", str(self.sb.codex_home)])
        self.assertEqual(rc, 0)
        self.assertIn("OK:", out.getvalue())

        out = StringIO()
        with patch("sys.stdout", out):
            rc = main(["backup", "prune", "--keep", "1", "--days", "1", "--home", str(self.sb.home), "--codex-home", str(self.sb.codex_home)])
        self.assertEqual(rc, 0)

    def test_status_without_codex(self) -> None:
        out = StringIO()
        with patch("sys.stdout", out):
            rc = main(["status", "--json", "--home", str(self.sb.home), "--codex-home", str(self.sb.codex_home)])
        self.assertEqual(rc, 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["app"], "Codex Manager")
        self.assertEqual(data["mode"], "monitor_only")
        self.assertIsInstance(data["codex"], dict)
        self.assertIn("version", data["codex"])
        self.assertIn("db_integrity", data)

    def test_unknown_command_errors(self) -> None:
        parser = build_parser()
        with self.assertRaises(SystemExit):
            parser.parse_args(["notacommand"])


if __name__ == "__main__":
    unittest.main()
