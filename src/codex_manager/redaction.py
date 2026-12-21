"""Secret redaction for logs, exports and diagnostic reports.

Codex Manager deliberately never copies ``auth.json``, credential stores or
environment secret values into its backups, database, exports, logs or GUI.
This module is a second line of defence for free-form text (for example
stderr from a protocol subprocess or an exported diagnostic report).
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "<REDACTED>"

_SECRET_KEYS = (
    r"api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token|auth[_-]?token|"
    r"session[_-]?token|bearer[_-]?token|client[_-]?secret|private[_-]?key|"
    r"password|passwd|secret|authorization|proxy-authorization|cookie|set-cookie"
)
_KEY_VALUE_QUOTED = re.compile(
    rf"(?i)(?P<prefix>[\"']?(?:{_SECRET_KEYS})[\"']?\s*[:=]\s*)(?P<q>[\"'])(?P<value>(?:\\.|(?!\2).)*?)(?P=q)"
)
_KEY_VALUE_BARE = re.compile(
    rf"(?i)(?P<prefix>^[\s,{{]*[\"']?(?:{_SECRET_KEYS})[\"']?\s*[:=]\s*)(?P<value>[^\s,}}#]+)"
)
_AUTH_HEADER = re.compile(
    r"(?i)\b(?P<scheme>bearer|basic)\s+(?P<token>[A-Za-z0-9._~+/=-]{8,})"
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_OPENAI_KEY = re.compile(r"\bsk-(?:proj-|svcacct-|admin-|live-|test-)?[A-Za-z0-9_-]{12,}\b")
_GITHUB_KEY = re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")
_QUERY_SECRET = re.compile(
    rf"(?i)(?P<prefix>[?&](?:{_SECRET_KEYS})=)(?P<value>[^&#\s]+)"
)
_ENV_ASSIGNMENT = re.compile(
    rf"(?im)^(?P<prefix>\s*(?:export\s+)?(?:{_SECRET_KEYS})\s*=\s*)(?P<value>.+)$"
)
_SECRET_KEY_FULL = re.compile(rf"(?i)^(?:{_SECRET_KEYS})$")


def _looks_secret_key(key: str) -> bool:
    normalized = re.sub(r"(?i)[^a-z0-9]", "", key)
    candidates = (
        "apikey",
        "accesstoken",
        "refreshtoken",
        "idtoken",
        "authtoken",
        "sessiontoken",
        "bearertoken",
        "clientsecret",
        "privatekey",
        "password",
        "passwd",
        "secret",
        "authorization",
        "cookie",
    )
    return any(token in normalized for token in candidates) or normalized in {"token", "auth"}


def redact_text(value: str) -> str:
    """Return text with common credential shapes replaced by ``<REDACTED>``."""
    if not value:
        return value
    text = _KEY_VALUE_QUOTED.sub(lambda m: f"{m.group('prefix')}{m.group('q')}{REDACTED}{m.group('q')}", value)
    text = _AUTH_HEADER.sub(lambda m: f"{m.group('scheme')} {REDACTED}", text)
    text = _ENV_ASSIGNMENT.sub(lambda m: f"{m.group('prefix')}{REDACTED}", text)
    text = _QUERY_SECRET.sub(lambda m: f"{m.group('prefix')}{REDACTED}", text)
    text = _JWT.sub(REDACTED, text)
    text = _OPENAI_KEY.sub(REDACTED, text)
    text = _GITHUB_KEY.sub(REDACTED, text)
    text = _KEY_VALUE_BARE.sub(lambda m: f"{m.group('prefix')}{REDACTED}", text)
    return text


def redact_obj(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact dictionaries/lists, including secret-looking keys."""
    if _depth > 32:
        return REDACTED
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _SECRET_KEY_FULL.match(key_text) or _looks_secret_key(key_text):
                result[key_text] = REDACTED
            else:
                result[key_text] = redact_obj(item, _depth=_depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [redact_obj(item, _depth=_depth + 1) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_text(str(value))


def safe_error(exc: BaseException | str, *, limit: int = 500) -> str:
    """Render an exception for logs without credential material."""
    text = str(exc) if not isinstance(exc, BaseException) else f"{type(exc).__name__}: {exc}"
    cleaned = redact_text(" ".join(text.split()))
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1] + "…"
    return cleaned
