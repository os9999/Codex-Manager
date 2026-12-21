"""Background maintenance daemon, timer trigger and heartbeat state.

``codex-manager-service run`` is a user-level long-running service.  It:
* holds a single-instance lock (also protects against a second daemon),
* evaluates maintenance on the configured interval and on timer wake-ups,
* relies on the systemd user timer as a wake/reliability mechanism,
* sends best-effort desktop notifications, and
* exits cleanly on SIGTERM/SIGINT.

The service never requires root, never opens a network listener and never calls
model inference.  ``codex-manager-trigger`` signals the daemon via SIGUSR1; if
the daemon is not running it performs a bounded one-shot check itself.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .engine import CodexManagerEngine, EngineBusy
from .notifications import notify_summary, send_notification
from .paths import AppPaths
from .redaction import safe_error
from .util import FileLock, LockBusy, atomic_write_json, now_iso, now_utc, parse_iso, read_json

LOGGER = logging.getLogger("codex_manager.service")


def setup_logging(paths: AppPaths, *, level: int = logging.INFO) -> logging.Logger:
    paths.logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("codex_manager")
    logger.setLevel(level)
    # Avoid duplicate handlers when tests call run_service repeatedly.
    for handler in list(logger.handlers):
        if getattr(handler, "_codex_manager_handler", False):
            logger.removeHandler(handler)
            with contextlib.suppress(Exception):
                handler.close()
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = logging.handlers.RotatingFileHandler(
        paths.service_log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True
    )
    try:
        os.chmod(paths.service_log_path, 0o600)
    except OSError:
        pass
    file_handler.setFormatter(formatter)
    file_handler._codex_manager_handler = True  # type: ignore[attr-defined]
    logger.addHandler(file_handler)
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)
    stream_handler._codex_manager_handler = True  # type: ignore[attr-defined]
    logger.addHandler(stream_handler)
    logger.propagate = False
    return logger


def _proc_starttime(pid: int) -> str | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        # Field 22 (starttime) after the closing parenthesis of comm.
        after = stat.rsplit(")", 1)[1].split()
        return after[19] if len(after) > 19 else None
    except (OSError, IndexError):
        return None


def pidfile_path(paths: AppPaths) -> Path:
    return paths.runtime_dir / "service.pid"


def _write_pidfile(paths: AppPaths) -> None:
    atomic_write_json(
        pidfile_path(paths),
        {"pid": os.getpid(), "starttime": _proc_starttime(os.getpid()), "started_at": now_iso(), "version": __version__},
        mode=0o600,
    )


def _remove_pidfile(paths: AppPaths) -> None:
    with contextlib.suppress(OSError):
        pidfile_path(paths).unlink()


def trigger_service(paths: AppPaths) -> bool:
    """Signal a verified running daemon; returns False if none is running."""
    data = read_json(pidfile_path(paths), default=None)
    if not isinstance(data, dict):
        return False
    pid = data.get("pid")
    if not isinstance(pid, int) or pid <= 1:
        return False
    current_start = _proc_starttime(pid)
    if not current_start or current_start != data.get("starttime"):
        return False
    try:
        os.kill(pid, signal.SIGUSR1)
        return True
    except OSError:
        return False


class MaintenanceService:
    def __init__(
        self,
        paths: AppPaths | None = None,
        *,
        engine: CodexManagerEngine | None = None,
        notifier: Callable[[str, str], bool] = send_notification,
        logger: logging.Logger | None = None,
    ):
        self.paths = paths or AppPaths.from_env()
        self.paths.ensure()
        self.engine = engine or CodexManagerEngine(self.paths)
        self.notifier = notifier
        self.logger = logger or LOGGER
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._wake_reason = "timer"

    def request_stop(self, *_args: Any) -> None:
        self._stop.set()
        self._wake.set()

    def request_wake(self, *_args: Any) -> None:
        self._wake_reason = "timer"
        self._wake.set()

    def _install_signals(self) -> dict[int, Any]:
        previous: dict[int, Any] = {}
        if threading.current_thread() is not threading.main_thread():
            return previous
        for sig, handler in ((signal.SIGTERM, self.request_stop), (signal.SIGINT, self.request_stop), (signal.SIGUSR1, self.request_wake)):
            try:
                previous[sig] = signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
        return previous

    def _restore_signals(self, previous: dict[int, Any]) -> None:
        for sig, handler in previous.items():
            with contextlib.suppress(ValueError, OSError):
                signal.signal(sig, handler)

    def _due_in(self, interval_minutes: int) -> float:
        """Seconds until the next scheduled maintenance, based on last run."""
        latest = self.engine.db.latest_service_run()
        if not latest:
            return 0.0
        started = parse_iso(latest.get("started_at"))
        if started is None:
            return 0.0
        elapsed = (now_utc() - started).total_seconds()
        return max(0.0, interval_minutes * 60.0 - elapsed)

    def _notify_from_summary(self, summary: dict[str, Any]) -> None:
        try:
            settings = self.engine.settings()
            recs_before = set(self.engine.db.get_meta("notified_recommendation_fps") or [])
            # Engine stores newly detected ids under recommendations.newly_detected_ids.
            new_ids = (summary.get("recommendations") or {}).get("newly_detected_ids") or []
            fps = set((summary.get("recommendations") or {}).get("newly_detected_fps") or [])
            fresh = [fp for fp in fps if fp not in recs_before]
            enriched = dict(summary)
            enriched["recommendations"] = {
                **(summary.get("recommendations") or {}),
                "newly_detected": bool(new_ids or fresh),
            }
            sent = notify_summary(enriched, settings, send=self.notifier)
            if sent:
                self.engine.db.add_event(
                    "info",
                    "notification",
                    "Desktop notification sent",
                    sent[0]["title"],
                    {"sent": sent[0].get("sent")},
                    actor="service",
                )
            if fps:
                all_fps = list(recs_before | fps)
                self.engine.db.set_meta("notified_recommendation_fps", all_fps[-500:])
        except Exception as exc:
            self.logger.warning("Notification error: %s", safe_error(exc))

    def _run_check(self, trigger: str) -> dict[str, Any] | None:
        try:
            summary = self.engine.check_now(trigger=trigger, actor="service")
        except EngineBusy:
            self.logger.info("Check skipped: another operation holds the engine lock")
            return None
        self.logger.info(
            "Check finished: status=%s catalog=%s recs=%s auto_applied=%s duration_ms=%s",
            summary.get("status"),
            (summary.get("catalog") or {}).get("source"),
            (summary.get("recommendations") or {}).get("active"),
            len((summary.get("recommendations") or {}).get("applied_transactions") or []),
            summary.get("duration_ms"),
        )
        for error in summary.get("errors") or []:
            self.logger.warning("Check note: %s", error)
        self._notify_from_summary(summary)
        return summary

    def run(
        self,
        *,
        max_iterations: int | None = None,
        poll_seconds: float = 1.0,
        run_on_start: bool = True,
        stop_event: threading.Event | None = None,
    ) -> int:
        """Run the daemon loop.  Returns a process exit code."""
        if stop_event is not None:
            self._stop = stop_event
        lock = FileLock(self.paths.runtime_dir / "service.lock", blocking=False)
        try:
            lock.acquire()
        except LockBusy:
            self.logger.error("Another Codex Manager service instance is already running")
            return 2

        previous_signals = self._install_signals()
        _write_pidfile(self.paths)
        started_at = now_iso()
        self.engine.db.set_meta(
            "service_state",
            {"state": "running", "pid": os.getpid(), "started_at": started_at, "version": __version__},
        )
        self.engine.db.add_event("info", "service", "Maintenance service started", f"PID {os.getpid()} · v{__version__}", actor="service")
        self.logger.info("Codex Manager maintenance service started (pid %s, version %s)", os.getpid(), __version__)
        iterations = 0
        try:
            if run_on_start:
                self._run_check("service-startup")
            while not self._stop.is_set():
                if max_iterations is not None and iterations >= max_iterations:
                    break
                iterations += 1
                settings = self.engine.settings()
                interval_seconds = max(5, int(settings.monitor_interval_minutes)) * 60.0
                # Compute due from the wall-clock start of the most recent run.
                latest = self.engine.db.latest_service_run()
                due_in = 0.0
                if latest is not None:
                    started = parse_iso(latest.get("started_at"))
                    if started is not None:
                        elapsed = (now_utc() - started).total_seconds()
                        due_in = max(0.0, interval_seconds - elapsed)
                self.engine.db.set_meta(
                    "service_state",
                    {
                        "state": "running",
                        "pid": os.getpid(),
                        "started_at": started_at,
                        "last_heartbeat": now_iso(),
                        "version": __version__,
                        "interval_minutes": settings.monitor_interval_minutes,
                        "mode": settings.mode,
                    },
                )
                if due_in <= 0.0:
                    self._run_check("schedule")
                    continue
                wait_for = min(poll_seconds, due_in)
                self._wake.clear()
                woken = self._wake.wait(timeout=max(0.01, wait_for))
                if woken and not self._stop.is_set():
                    # Timer wake or manual trigger: run only if due, so timer
                    # ticks cannot cause extra inference-free metadata bursts.
                    latest = self.engine.db.latest_service_run()
                    started = parse_iso(latest.get("started_at")) if latest else None
                    elapsed = (now_utc() - started).total_seconds() if started else interval_seconds
                    if elapsed >= interval_seconds:
                        self._run_check("timer" if self._wake_reason == "timer" else "trigger")
                    else:
                        self.logger.debug("Wake ignored: next maintenance not due yet")
            return 0
        finally:
            self._restore_signals(previous_signals)
            _remove_pidfile(self.paths)
            self.engine.db.set_meta(
                "service_state",
                {"state": "stopped", "pid": os.getpid(), "started_at": started_at, "stopped_at": now_iso(), "version": __version__},
            )
            self.engine.db.add_event("info", "service", "Maintenance service stopped", f"PID {os.getpid()}", actor="service")
            self.logger.info("Codex Manager maintenance service stopped")
            lock.release()


def _parse_paths(args: argparse.Namespace) -> AppPaths:
    home = Path(args.home).expanduser() if getattr(args, "home", None) else None
    codex_home = Path(args.codex_home).expanduser() if getattr(args, "codex_home", None) else None
    return AppPaths.from_env(home=home, codex_home=codex_home)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--home", help="Override home directory (testing/portable use)")
    parser.add_argument("--codex-home", help="Override Codex home directory (testing/portable use)")


def main(argv: list[str] | None = None, *, service_runner: Callable[..., int] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codex-manager-service", description="Codex Manager background maintenance daemon")
    _add_common(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="Run the maintenance daemon in the foreground")
    _add_common(run_p)
    run_p.add_argument("--no-initial-check", action="store_true", help=argparse.SUPPRESS)
    run_p.add_argument("--max-iterations", type=int, default=None, help=argparse.SUPPRESS)
    run_p.add_argument("--poll-seconds", type=float, default=1.0, help=argparse.SUPPRESS)
    run_p.add_argument("--version", action="version", version=f"Codex Manager {__version__}")

    once_p = sub.add_parser("once", help="Run one metadata check and exit")
    _add_common(once_p)
    once_p.add_argument("--trigger", default="manual")

    trig_p = sub.add_parser("trigger", help="Ask a running daemon to check when due, or run a one-shot fallback check")
    _add_common(trig_p)
    trig_p.add_argument("--version", action="version", version=f"Codex Manager {__version__}")

    args = parser.parse_args(argv)
    paths = _parse_paths(args)
    paths.ensure()
    setup_logging(paths)
    if args.command == "run":
        runner = service_runner or (lambda **kw: MaintenanceService(paths).run(**kw))
        return runner(
            max_iterations=args.max_iterations,
            poll_seconds=max(0.05, float(args.poll_seconds)),
            run_on_start=not args.no_initial_check,
        )
    if args.command == "once":
        engine = CodexManagerEngine(paths)
        summary = engine.check_now(trigger=args.trigger, actor="cli")
        MaintenanceService(paths, engine=engine)._notify_from_summary(summary)
        print(json.dumps({"status": summary.get("status"), "errors": summary.get("errors", []), "duration_ms": summary.get("duration_ms")}))
        return 0 if summary.get("status") != "error" else 1
    if args.command == "trigger":
        if trigger_service(paths):
            return 0
        engine = CodexManagerEngine(paths)
        try:
            summary = engine.check_now(trigger="timer", actor="timer-fallback")
        except EngineBusy:
            return 0
        MaintenanceService(paths, engine=engine)._notify_from_summary(summary)
        print(json.dumps({"fallback": True, "status": summary.get("status")}))
        return 0 if summary.get("status") != "error" else 1
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
