"""Native Codex App Server adapter (JSON-RPC over stdio).

Only documented, native protocol methods are used.  The adapter launches the
user's own Codex executable with their existing ChatGPT authentication and
never reads, copies or logs credential files.  Metadata operations
(``model/list``, ``account/rateLimits/read``, ``config/read`` ...) are separate
from inference and consume no model tokens.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import signal
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from . import __version__
from .codex_env import codex_environment
from .redaction import redact_text, safe_error

_EOF = object()
_POLL_SLICE = 0.2


@dataclass
class AppServerError(Exception):
    message: str
    code: int | None = None
    data: Any = None
    method: str = ""
    kind: str = "server"

    def __str__(self) -> str:
        label = self.kind or "server"
        code = f" ({self.code})" if self.code is not None else ""
        return f"{label} error{code}: {self.message}"


def classify_protocol_error(message: str, code: int | None = None) -> str:
    text = (message or "").lower()
    if code == -32601 or "method not found" in text or "unknown method" in text or "not supported" in text:
        return "unsupported"
    if "not initialized" in text:
        return "protocol"
    if code in (401, 403) or any(
        needle in text
        for needle in (
            "unauthorized",
            "unauthenticated",
            "authentication",
            "not logged in",
            "login required",
            "token expired",
            "invalid token",
            "forbidden",
        )
    ):
        return "auth"
    if any(
        needle in text
        for needle in (
            "timed out",
            "timeout",
            "connection refused",
            "connection reset",
            "failed to connect",
            "network",
            "dns",
            "unreachable",
            "websocket",
            "socket",
            "econn",
        )
    ):
        return "network"
    if any(needle in text for needle in ("overloaded", "rate limit", "too many requests")) or code == -32001:
        return "overloaded"
    if code == -32700 or code == -32600 or code == -32602:
        return "protocol"
    return "server"


def _message_text(error_obj: Any) -> str:
    if isinstance(error_obj, dict):
        parts = [str(error_obj.get("message", ""))]
        data = error_obj.get("data")
        if isinstance(data, dict):
            for key in ("detail", "reason"):
                if data.get(key):
                    parts.append(str(data[key]))
        elif data:
            parts.append(str(data))
        return " ".join(p for p in parts if p)
    return str(error_obj)


class AppServerClient:
    """Synchronous, single-connection client for ``codex app-server``."""

    def __init__(
        self,
        executable: str | Path,
        codex_home: str | Path,
        *,
        timeout: float = 25.0,
        initialize_timeout: float = 20.0,
        client_name: str = "codex_manager",
        client_title: str = "Codex Manager",
        client_version: str = __version__,
        experimental: bool = False,
        extra_env: dict[str, str] | None = None,
    ):
        self.executable = str(executable)
        self.codex_home = Path(codex_home)
        self.timeout = float(timeout)
        self.initialize_timeout = float(initialize_timeout)
        self.client_info = {"name": client_name, "title": client_title, "version": client_version}
        self.experimental = experimental
        self.extra_env = extra_env or {}
        self._proc: subprocess.Popen[str] | None = None
        self._queue: "queue.Queue[Any]" = queue.Queue()
        self._stderr_lines: deque[str] = deque(maxlen=80)
        self._stderr_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._request_lock = threading.Lock()
        self._next_id = 1
        self._initialized = False
        self._closed = False
        self._eof = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self.server_info: dict[str, Any] = {}
        self.negotiated: dict[str, Any] = {}

    # -- lifecycle ---------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None and not self._closed

    def start(self) -> "AppServerClient":
        if self.running:
            return self
        self._closed = False
        self._eof.clear()
        env = codex_environment(self.codex_home, self.extra_env)
        cwd = str(self.codex_home) if self.codex_home.is_dir() else None
        try:
            self._proc = subprocess.Popen(
                [self.executable, "app-server", "--listen", "stdio://"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                cwd=cwd,
                start_new_session=True,
            )
        except OSError as exc:
            raise AppServerError(f"Could not start Codex app-server: {safe_error(exc)}", kind="unavailable", method="spawn") from exc

        self._reader_thread = threading.Thread(target=self._read_stdout, name="codex-app-server-stdout", daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, name="codex-app-server-stderr", daemon=True)
        self._reader_thread.start()
        self._stderr_thread.start()

        capabilities: dict[str, Any] = {"experimentalApi": bool(self.experimental)}
        params: dict[str, Any] = {"clientInfo": self.client_info, "capabilities": capabilities}
        try:
            result = self.request("initialize", params, timeout=self.initialize_timeout)
        except Exception:
            self.close()
            raise
        if not isinstance(result, dict):
            self.close()
            raise AppServerError("initialize returned an invalid response", kind="protocol", method="initialize")
        self.server_info = result
        self.negotiated = capabilities
        self.notify("initialized", {})
        self._initialized = True
        return self

    def close(self) -> None:
        if self._closed and self._proc is None:
            return
        self._closed = True
        self._initialized = False
        proc, self._proc = self._proc, None
        if proc is None:
            return
        with contextlib.suppress(Exception):
            if proc.stdin:
                proc.stdin.close()
        try:
            proc.wait(timeout=1.5)
        except Exception:
            with contextlib.suppress(Exception):
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            try:
                proc.wait(timeout=2.0)
            except Exception:
                with contextlib.suppress(Exception):
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                with contextlib.suppress(Exception):
                    proc.wait(timeout=2.0)
        for stream in (proc.stdout, proc.stderr):
            with contextlib.suppress(Exception):
                if stream:
                    stream.close()
        for thread in (self._reader_thread, self._stderr_thread):
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=0.5)
        self._eof.set()

    def __enter__(self) -> "AppServerClient":
        if not self.running:
            self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- io threads --------------------------------------------------------
    def _read_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            self._eof.set()
            self._queue.put(_EOF)
            return
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except ValueError:
                    self._queue.put({"__invalid__": redact_text(line[:500])})
                    continue
                self._queue.put(message)
        except (OSError, ValueError):
            pass
        finally:
            self._queue.put(_EOF)
            self._eof.set()

    def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        try:
            for line in proc.stderr:
                with self._stderr_lock:
                    self._stderr_lines.append(redact_text(line.rstrip()[:500]))
        except (OSError, ValueError):
            pass

    def stderr_tail(self) -> str:
        with self._stderr_lock:
            return "\n".join(self._stderr_lines)

    # -- outgoing ----------------------------------------------------------
    def _write_message(self, message: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise AppServerError(
                f"Codex app-server is not running. {self.stderr_tail()[-300:]}".strip(),
                kind="unavailable",
            )
        data = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        with self._write_lock:
            try:
                proc.stdin.write(data + "\n")
                proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError) as exc:
                raise AppServerError(f"Could not write to Codex app-server: {safe_error(exc)}", kind="unavailable") from exc

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        message: dict[str, Any] = {"method": method}
        if params is not None:
            message["params"] = params
        self._write_message(message)

    def request(self, method: str, params: Any = None, *, timeout: float | None = None) -> Any:
        """Send one request and wait for its response.

        Server-initiated requests are declined with JSON-RPC ``-32601``; we do
        not expose thread/turn, approval or tool execution through maintenance
        connections.
        """
        with self._request_lock:
            if self._closed:
                raise AppServerError("client is closed", kind="unavailable", method=method)
            request_id = self._next_id
            self._next_id += 1
            message: dict[str, Any] = {"id": request_id, "method": method}
            if params is not None:
                message["params"] = params
            self._write_message(message)
            deadline = time.monotonic() + (self.timeout if timeout is None else float(timeout))
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AppServerError(
                        f"Timed out after {self.timeout if timeout is None else timeout:.1f}s waiting for {method}",
                        kind="network",
                        method=method,
                    )
                try:
                    item = self._queue.get(timeout=min(_POLL_SLICE, remaining))
                except queue.Empty:
                    if self._eof.is_set():
                        # Drain anything left before concluding EOF.
                        if self._queue.empty():
                            raise AppServerError(
                                "Codex app-server exited before responding"
                                + (f": {self.stderr_tail()[-300:]}" if self.stderr_tail() else ""),
                                kind="unavailable",
                                method=method,
                            )
                    continue
                if item is _EOF:
                    if self._queue.empty():
                        raise AppServerError(
                            "Codex app-server closed its output before responding"
                            + (f": {self.stderr_tail()[-300:]}" if self.stderr_tail() else ""),
                            kind="unavailable",
                            method=method,
                        )
                    # Put a marker back for subsequent requests.
                    self._queue.put(_EOF)
                    continue
                if not isinstance(item, dict):
                    continue
                if "__invalid__" in item:
                    continue
                if "method" in item and "id" in item:
                    # Server-initiated request (approval, elicitation, ...). This
                    # client has no UI attached to maintenance sessions; decline.
                    with contextlib.suppress(Exception):
                        self._write_message(
                            {
                                "id": item["id"],
                                "error": {
                                    "code": -32601,
                                    "message": "Codex Manager maintenance sessions do not handle server requests",
                                },
                            }
                        )
                    continue
                if item.get("id") != request_id:
                    # Late response for a timed-out request or foreign id; ignore.
                    continue
                if "error" in item and item["error"] is not None:
                    text = _message_text(item["error"])
                    code_obj = item["error"].get("code") if isinstance(item["error"], dict) else None
                    code = int(code_obj) if isinstance(code_obj, (int, float)) else None
                    raise AppServerError(
                        redact_text(text),
                        code=code,
                        data=item["error"].get("data") if isinstance(item["error"], dict) else None,
                        method=method,
                        kind=classify_protocol_error(text, code),
                    )
                return item.get("result")

    # -- convenience metadata methods -------------------------------------
    def model_list_page(self, *, cursor: str | None = None, limit: int | None = 100, include_hidden: bool = True) -> dict[str, Any]:
        params: dict[str, Any] = {"includeHidden": bool(include_hidden)}
        if cursor is not None:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        result = self.request("model/list", params)
        if not isinstance(result, dict):
            raise AppServerError("model/list returned an invalid response", kind="protocol", method="model/list")
        return result

    def fetch_all_models(self, *, page_limit: int = 100, max_pages: int = 100) -> list[dict[str, Any]]:
        models: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        for _ in range(max_pages):
            page = self.model_list_page(cursor=cursor, limit=page_limit, include_hidden=True)
            data = page.get("data")
            if not isinstance(data, list):
                raise AppServerError("model/list response omitted data array", kind="protocol", method="model/list")
            models.extend(item for item in data if isinstance(item, dict))
            next_cursor = page.get("nextCursor")
            if not next_cursor:
                return models
            if not isinstance(next_cursor, str):
                raise AppServerError("model/list returned a non-string cursor", kind="protocol", method="model/list")
            if next_cursor in seen_cursors:
                raise AppServerError("model/list pagination repeated a cursor", kind="protocol", method="model/list")
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        raise AppServerError(
            f"model/list did not finish within {max_pages} pages", kind="protocol", method="model/list"
        )

    def read_rate_limits(self) -> dict[str, Any]:
        result = self.request("account/rateLimits/read", {"excludeResetCreditDetails": True})
        if not isinstance(result, dict):
            raise AppServerError("account/rateLimits/read returned an invalid response", kind="protocol", method="account/rateLimits/read")
        return result

    def read_account(self, *, refresh_token: bool = False) -> dict[str, Any]:
        result = self.request("account/read", {"refreshToken": bool(refresh_token)})
        if not isinstance(result, dict):
            raise AppServerError("account/read returned an invalid response", kind="protocol", method="account/read")
        return result

    def read_usage(self) -> dict[str, Any]:
        result = self.request("account/usage/read", None)
        if not isinstance(result, dict):
            raise AppServerError("account/usage/read returned an invalid response", kind="protocol", method="account/usage/read")
        return result

    def read_config(self, *, include_layers: bool = True, cwd: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"includeLayers": bool(include_layers)}
        if cwd:
            params["cwd"] = cwd
        result = self.request("config/read", params)
        if not isinstance(result, dict):
            raise AppServerError("config/read returned an invalid response", kind="protocol", method="config/read")
        return result

    def read_requirements(self) -> dict[str, Any]:
        result = self.request("configRequirements/read", None)
        if not isinstance(result, dict):
            raise AppServerError("configRequirements/read returned an invalid response", kind="protocol", method="configRequirements/read")
        return result

    def read_mcp_status(self, *, limit: int = 100) -> dict[str, Any]:
        result = self.request("mcpServerStatus/list", {"limit": int(limit)})
        if not isinstance(result, dict):
            raise AppServerError("mcpServerStatus/list returned an invalid response", kind="protocol", method="mcpServerStatus/list")
        return result


# -- retry policy ----------------------------------------------------------


def call_with_retries(
    operation: Callable[[], Any],
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 4.0,
    retry_kinds: Iterable[str] = ("network", "timeout", "overloaded", "unavailable", "server"),
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Bounded exponential backoff.  Auth, unsupported and protocol errors never retry."""
    retry_set = set(retry_kinds)
    last_error: AppServerError | None = None
    for attempt in range(max(1, attempts)):
        try:
            return operation()
        except AppServerError as exc:
            last_error = exc
            if exc.kind not in retry_set or attempt >= attempts - 1:
                raise
            sleep(min(max_delay, base_delay * (2**attempt)))
    assert last_error is not None
    raise last_error


# Methods whose result shape the maintenance engine understands.  Used for
# explicit capability reporting; absence here means "not required", not bad.
REQUIRED_METADATA_METHODS = ("model/list", "account/rateLimits/read")


def probe_capabilities(
    executable: str | Path,
    codex_home: str | Path,
    *,
    timeout: float = 20.0,
    include_optional: bool = True,
) -> dict[str, Any]:
    """Actively verify read-only app-server methods against a Codex install.

    Returns a structured matrix without invoking any inference endpoint.
    """
    report: dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "executable": str(executable),
        "codex_home": str(codex_home),
        "experimental_api": False,
        "transport": "stdio JSON-RPC",
        "methods": {},
        "initialize": None,
        "server_version": None,
        "ok": False,
    }
    methods: list[tuple[str, Any]] = [
        ("model/list", {"includeHidden": True, "limit": 100}),
        ("account/rateLimits/read", {"excludeResetCreditDetails": True}),
        ("account/read", {"refreshToken": False}),
        ("config/read", {"includeLayers": False}),
        ("configRequirements/read", None),
    ]
    if include_optional:
        methods.extend(
            [
                ("account/usage/read", None),
                ("mcpServerStatus/list", {"limit": 20}),
                ("config/value/write-probe-not-sent", None),
            ]
        )
    methods = [(m, p) for m, p in methods if not m.endswith("not-sent")]
    with AppServerClient(executable, codex_home, timeout=timeout, initialize_timeout=timeout) as client:
        report["initialize"] = client.server_info
        report["server_version"] = client.server_info.get("userAgent", "")
        report["ok"] = True
        for method, params in methods:
            entry: dict[str, Any] = {"status": "unknown"}
            started = time.monotonic()
            try:
                result = client.request(method, params)
                entry["duration_ms"] = int((time.monotonic() - started) * 1000)
                entry["status"] = "supported"
                if method == "model/list":
                    entry["count"] = len(result.get("data", [])) if isinstance(result, dict) else 0
                elif method == "account/rateLimits/read":
                    entry["ordinaryUsageAllowed"] = result.get("ordinaryUsageAllowed") if isinstance(result, dict) else None
                elif method == "configRequirements/read":
                    entry["requirements_present"] = bool(result.get("requirements")) if isinstance(result, dict) else False
            except AppServerError as exc:
                entry["duration_ms"] = int((time.monotonic() - started) * 1000)
                entry["error"] = safe_error(exc)
                entry["error_kind"] = exc.kind
                if exc.kind == "unsupported":
                    entry["status"] = "unsupported"
                elif exc.kind == "auth":
                    entry["status"] = "auth_required"
                else:
                    entry["status"] = "error"
            report["methods"][method] = entry
    return report
