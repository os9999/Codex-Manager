"""Command-line interface for Codex Manager and maintenance service helpers."""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path
from typing import Any

from . import APP_NAME, __version__
from .backup import BackupError
from .paths import AppPaths
from .redaction import safe_error
from .util import CodexManagerError


def _paths(args: argparse.Namespace) -> AppPaths:
    home = Path(args.home).expanduser() if getattr(args, "home", None) else None
    codex_home = Path(args.codex_home).expanduser() if getattr(args, "codex_home", None) else None
    return AppPaths.from_env(home=home, codex_home=codex_home)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--home", help="Override home directory (testing/portable use)")
    parser.add_argument("--codex-home", help="Override Codex home directory (testing/portable use)")


def _engine(args: argparse.Namespace):
    from .engine import CodexManagerEngine

    return CodexManagerEngine(_paths(args))


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False, default=str))


def cmd_gui(args: argparse.Namespace) -> int:
    from .gui.app import run_gui

    argv: list[str] = []
    if args.theme:
        argv += ["--theme", args.theme]
    if args.workspace:
        argv += ["--workspace", args.workspace]
    if args.screenshot_dir:
        argv += ["--screenshot-dir", args.screenshot_dir]
    return run_gui(argv)


def cmd_check(args: argparse.Namespace) -> int:
    engine = _engine(args)
    summary = engine.check_now(trigger=args.trigger, actor="cli")
    if args.json:
        _print_json(summary)
    else:
        cat = summary.get("catalog") or {}
        rec = summary.get("recommendations") or {}
        print(f"status: {summary.get('status')}")
        print(f"mode: {summary.get('mode')}")
        print(f"catalog: {cat.get('count', 0)} models from {cat.get('source', 'unavailable')} (complete={cat.get('complete')}, authoritative={cat.get('authoritative')}, fresh={cat.get('fresh')})")
        print(f"recommendations: {rec.get('active', 0)} active, {len(rec.get('applied_transactions') or [])} auto-applied")
        print(f"duration_ms: {summary.get('duration_ms')}")
        for err in summary.get("errors") or []:
            print(f"note: {err}")
    return 0 if summary.get("status") != "error" else 1


def cmd_status(args: argparse.Namespace) -> int:
    engine = _engine(args)
    paths = engine.paths
    settings = engine.settings()
    state = engine.load_state()
    catalog = engine.latest_catalog()
    status: dict[str, Any] = {
        "app": APP_NAME,
        "version": __version__,
        "mode": settings.mode,
        "codex_home": str(paths.codex_home),
        "codex": engine.installation(settings).to_dict() if engine.installation(settings) else None,
        "service_state": engine.db.get_meta("service_state"),
        "last_check": engine.db.get_meta("last_check"),
        "config": {
            "files": len(state.files),
            "targets": len(state.targets),
            "invalid_files": state.invalid_files,
        },
        "catalog": {
            "source": catalog.source,
            "count": catalog.count,
            "complete": catalog.complete,
            "authoritative": catalog.authoritative,
            "fresh": catalog.fresh,
            "checked_at": catalog.checked_at,
        }
        if catalog
        else None,
        "pending_recommendations": len(engine.db.list_recommendations(status="pending", limit=5000)),
        "backups": len(engine.db.list_backups(limit=5000)),
        "transactions": engine.db.table_counts().get("transactions", 0),
        "db_integrity": dict(zip(("ok", "detail"), engine.db.integrity_check())),
    }
    if args.json:
        _print_json(status)
    else:
        print(f"{APP_NAME} {__version__} · mode: {settings.mode}")
        service = status.get("service_state") or {}
        print(f"service: {service.get('state', 'unknown')}" + (f" (pid {service.get('pid')}, heartbeat {service.get('last_heartbeat', '—')})" if service else ""))
        if status["catalog"]:
            c = status["catalog"]
            print(f"catalog: {c['count']} models · {c['source']} · complete={c['complete']} fresh={c['fresh']} authoritative={c['authoritative']}")
        print(f"pending recommendations: {status['pending_recommendations']} · backups: {status['backups']} · transactions: {status['transactions']}")
        print(f"database integrity: {status['db_integrity']['detail']}")
    return 0


def cmd_diagnostics(args: argparse.Namespace) -> int:
    engine = _engine(args)
    target = Path(args.output).expanduser()
    engine.export_diagnostics(target)
    print(f"Redacted diagnostics written to {target}")
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    engine = _engine(args)
    if args.backup_command == "list":
        rows = engine.db.list_backups(limit=1000)
        if args.json:
            _print_json(rows)
        else:
            for row in rows:
                print(f"{row['id']}  {row['created_at']}  {row['status']}  {row['file_count']} files  {row['reason']}")
        return 0
    if args.backup_command == "create":
        manifest = engine.backups.create(args.reason or "Manual backup")
        print(manifest["id"])
        return 0
    if args.backup_command == "verify":
        ok, detail = engine.backups.verify(args.backup_id)
        print(("OK: " if ok else "FAILED: ") + detail)
        return 0 if ok else 1
    if args.backup_command == "restore":
        if not args.yes:
            print("Restore modifies managed Codex files. Re-run with --yes to confirm (a safety backup is made first).", file=sys.stderr)
            return 2
        info = engine.restore_backup(args.backup_id, actor="cli")
        print(json.dumps(info, indent=2))
        return 0
    if args.backup_command == "prune":
        removed = engine.backups.prune(retention_count=args.keep, retention_days=args.days)
        print(f"Removed {len(removed)} backup(s)")
        return 0
    return 2


def cmd_recommendations(args: argparse.Namespace) -> int:
    engine = _engine(args)
    recs = engine.db.list_recommendations(status=args.status, limit=1000)
    if args.json:
        _print_json(recs)
        return 0
    if not recs:
        print("No recommendations.")
        return 0
    for rec in recs:
        cur = rec.get("current") or {}
        prop = rec.get("proposed") or {}
        print(f"#{rec['id']} [{rec['status']}] {rec['kind']} · {rec['target_name']}")
        if prop:
            print(f"   {cur.get('model', '—')} @ {cur.get('reasoning_effort', '—')}  →  {prop.get('model', cur.get('model', '—'))} @ {prop.get('reasoning_effort', cur.get('reasoning_effort', '—'))}")
        print(f"   {rec['reason']}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    engine = _engine(args)
    tx = engine.apply_recommendations([args.recommendation_id], actor="cli")
    print(json.dumps({"transaction_id": tx["id"], "status": tx["status"], "backup_id": tx.get("backup_id")}, indent=2))
    return 0


def cmd_transactions(args: argparse.Namespace) -> int:
    engine = _engine(args)
    if args.tx_command == "list":
        rows = engine.db.list_transactions(limit=500)
        if args.json:
            _print_json(rows)
        else:
            for row in rows:
                print(f"{row['id']}  {row['status']}  {row['created_at']}  backup={row.get('backup_id')}  {row['reason']}")
        return 0
    if args.tx_command == "show":
        tx = engine.db.get_transaction(args.transaction_id)
        if tx is None:
            print("Transaction not found", file=sys.stderr)
            return 1
        _print_json(tx)
        return 0
    if args.tx_command == "rollback":
        tx = engine.rollback_transaction(args.transaction_id, actor="cli")
        print(json.dumps({"transaction_id": tx["id"], "status": tx["status"], "rolled_back_at": tx.get("rolled_back_at")}, indent=2))
        return 0
    if args.tx_command == "verify":
        ok, detail = engine.transactions.verify_transaction(args.transaction_id)
        print(("OK: " if ok else "FAILED: ") + detail)
        return 0 if ok else 1
    return 2


def cmd_benchmark(args: argparse.Namespace) -> int:
    from .benchmark import BenchmarkError, run_role_suite

    engine = _engine(args)
    installation = engine.installation()
    if installation is None:
        print("Codex executable not found", file=sys.stderr)
        return 1
    settings = engine.settings()
    try:
        results = run_role_suite(
            installation.path,
            engine.codex_home,
            engine.db,
            settings,
            model=args.model,
            reasoning_effort=args.effort,
            role_category=args.role,
        )
    except BenchmarkError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    for res in results:
        print(f"{res.case_id}: {'PASS' if res.success else 'FAIL'} ({res.duration_ms} ms, {res.tokens if res.tokens is not None else '?'} tokens)")
    return 0 if all(r.success for r in results) else 1


def trigger_main() -> int:
    from .service import main as service_main

    return service_main(["trigger"])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codex-manager", description=f"{APP_NAME} — optimize and maintain your Codex environment")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")

    gui = sub.add_parser("gui", help="Launch the desktop application")
    _add_common(gui)
    gui.add_argument("--theme", choices=["system", "light", "dark"])
    gui.add_argument("--workspace")
    gui.add_argument("--screenshot-dir", help=argparse.SUPPRESS)
    gui.set_defaults(func=cmd_gui)

    check = sub.add_parser("check-now", help="Query native Codex metadata, evaluate policy and apply according to mode")
    _add_common(check)
    check.add_argument("--trigger", default="manual")
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=cmd_check)

    status = sub.add_parser("status", help="Show application, metadata and service status")
    _add_common(status)
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=cmd_status)

    diag = sub.add_parser("diagnostics", help="Export a redacted diagnostic bundle")
    _add_common(diag)
    diag.add_argument("output")
    diag.set_defaults(func=cmd_diagnostics)

    backup = sub.add_parser("backup", help="Create, verify, restore and list verified backups")
    _add_common(backup)
    bsub = backup.add_subparsers(dest="backup_command", required=True)
    b_list = bsub.add_parser("list")
    b_list.add_argument("--json", action="store_true")
    _add_common(b_list)
    b_list.set_defaults(func=cmd_backup)
    b_create = bsub.add_parser("create")
    b_create.add_argument("--reason", default="Manual backup")
    _add_common(b_create)
    b_create.set_defaults(func=cmd_backup)
    b_verify = bsub.add_parser("verify")
    b_verify.add_argument("backup_id")
    _add_common(b_verify)
    b_verify.set_defaults(func=cmd_backup)
    b_restore = bsub.add_parser("restore")
    b_restore.add_argument("backup_id")
    b_restore.add_argument("--yes", action="store_true")
    _add_common(b_restore)
    b_restore.set_defaults(func=cmd_backup)
    b_prune = bsub.add_parser("prune")
    b_prune.add_argument("--keep", type=int, default=50)
    b_prune.add_argument("--days", type=int, default=90)
    _add_common(b_prune)
    b_prune.set_defaults(func=cmd_backup)

    recs = sub.add_parser("recommendations", help="List recommendations")
    _add_common(recs)
    recs.add_argument("--status", default=None)
    recs.add_argument("--json", action="store_true")
    recs.set_defaults(func=cmd_recommendations)

    apply_p = sub.add_parser("apply", help="Apply a pending recommendation through the transaction engine (never in Monitor Only)")
    _add_common(apply_p)
    apply_p.add_argument("recommendation_id", type=int)
    apply_p.set_defaults(func=cmd_apply)

    tx = sub.add_parser("transactions", help="Inspect, verify and roll back transactions")
    _add_common(tx)
    tsub = tx.add_subparsers(dest="tx_command", required=True)
    t_list = tsub.add_parser("list")
    t_list.add_argument("--json", action="store_true")
    _add_common(t_list)
    t_list.set_defaults(func=cmd_transactions)
    t_show = tsub.add_parser("show")
    t_show.add_argument("transaction_id")
    _add_common(t_show)
    t_show.set_defaults(func=cmd_transactions)
    t_verify = tsub.add_parser("verify")
    t_verify.add_argument("transaction_id")
    _add_common(t_verify)
    t_verify.set_defaults(func=cmd_transactions)
    t_rollback = tsub.add_parser("rollback")
    t_rollback.add_argument("transaction_id")
    _add_common(t_rollback)
    t_rollback.set_defaults(func=cmd_transactions)

    bench = sub.add_parser("benchmark", help="Run the optional bounded benchmark suite (requires explicit Settings authorization)")
    _add_common(bench)
    bench.add_argument("--model", required=True)
    bench.add_argument("--effort", required=True)
    bench.add_argument("--role", required=True)
    bench.set_defaults(func=cmd_benchmark)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        from .gui.app import run_gui

        return run_gui([])
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except (BackupError, CodexManagerError, OSError, ValueError) as exc:
        print(f"Error: {safe_error(exc, limit=800)}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
