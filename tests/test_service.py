"""Background service: heartbeat, wake trigger, notifications and bounded loop."""

from __future__ import annotations

import threading
import time
import unittest
from unittest.mock import patch

from helpers import Sandbox, TempCase

from codex_manager.engine import CodexManagerEngine
from codex_manager.notifications import send_notification
from codex_manager.paths import AppPaths
from codex_manager.service import MaintenanceService, pidfile_path, trigger_service
from codex_manager.settings import AppSettings
from codex_manager.util import now_iso


class _FakeNotifier:
    """Captures notifications instead of calling notify-send."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def __call__(self, title: str, body: str, *, urgency: str = "normal", timeout_ms: int = 8000) -> bool:
        self.sent.append((title, body, urgency))
        return True


class ServiceTests(TempCase):
    def test_trigger_service_returns_false_when_no_daemon(self) -> None:
        self.assertFalse(trigger_service(self.sb.paths))

    def test_pidfile_path_under_runtime(self) -> None:
        self.assertEqual(str(pidfile_path(self.sb.paths)), str(self.sb.paths.runtime_dir / "service.pid"))

    def test_service_run_bounded_updates_heartbeat(self) -> None:
        notifier = _FakeNotifier()
        engine = CodexManagerEngine(self.sb.paths)
        engine.update_settings({"mode": "monitor_only", "monitor_interval_minutes": 5}, actor="test")
        service = MaintenanceService(self.sb.paths, engine=engine, notifier=notifier)
        stop = threading.Event()

        def run() -> None:
            service.run(max_iterations=1, poll_seconds=0.05, run_on_start=True, stop_event=stop)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout=30)
        self.assertFalse(thread.is_alive())
        state = engine.db.get_meta("service_state") or {}
        self.assertEqual(state["state"], "stopped")
        # A startup check ran and wrote a last_check meta.
        self.assertIsNotNone(engine.db.get_meta("last_check"))

    def test_service_stop_signal(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        service = MaintenanceService(self.sb.paths, engine=engine)
        service.request_stop()
        self.assertTrue(service._stop.is_set())

    def test_due_in_zero_when_no_prior_run(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        service = MaintenanceService(self.sb.paths, engine=engine)
        self.assertEqual(service._due_in(60), 0.0)

    def test_notifier_is_used_for_summary(self) -> None:
        notifier = _FakeNotifier()
        engine = CodexManagerEngine(self.sb.paths)
        engine.update_settings({"mode": "monitor_only", "notifications_enabled": True, "notify_on_changes": True}, actor="test")
        service = MaintenanceService(self.sb.paths, engine=engine, notifier=notifier)
        summary = {
            "status": "ok",
            "mode": "monitor_only",
            "catalog": {
                "source": "app-server",
                "count": 3,
                "changes": {"new_models": ["gpt-6.2-sol"]},
            },
            "recommendations": {"active": 1, "newly_detected": True, "newly_detected_fps": ["fp-x"]},
            "applied_transactions": [],
            "errors": [],
        }
        service._notify_from_summary(summary)
        self.assertEqual(len(notifier.sent), 1)
        self.assertIn("catalog changes", notifier.sent[0][0].lower())

    def test_send_notification_missing_binary_returns_false(self) -> None:
        with patch("shutil.which", return_value=None):
            self.assertFalse(send_notification("t", "b"))


class ServiceSettingsTests(unittest.TestCase):
    def test_mode_labels_and_validation(self) -> None:
        from codex_manager.settings import MODE_LABELS

        s = AppSettings()
        self.assertEqual(s.mode, "monitor_only")
        self.assertEqual(MODE_LABELS["automatic_maintenance"], "Automatic Maintenance")
        bad = AppSettings(mode="bogus")
        with self.assertRaises(Exception):
            bad.validate()

    def test_qualification_defaults(self) -> None:
        # Requirement 7: effective settings are 60-minute monitoring interval and
        # 1,440-minute (24-hour) catalog freshness limit. Defaults match the
        # effective settings; intentional user settings are preserved (loaded from
        # the settings DB, which takes precedence over code defaults). Monitor Only
        # is retained and autonomous role optimization is off without evidence.
        s = AppSettings()
        self.assertEqual(s.mode, "monitor_only")
        self.assertEqual(s.monitor_interval_minutes, 60)
        self.assertEqual(s.catalog_freshness_minutes, 1440)
        self.assertFalse(s.adaptive_auto_apply)


if __name__ == "__main__":
    unittest.main()
