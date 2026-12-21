"""Comment- and layout-preserving TOML key editing.

Codex's configuration files are user-authored TOML. Rewriting them with a
generic serializer would destroy comments, table ordering and formatting, so
this module performs *surgical* value replacements and validates the result by
comparing the parsed document against the expected semantic change.

Supported edits target ordinary scalar values via key paths (for example
``("model",)`` or ``("agents", "default_subagent_model")``).  Unknown fields,
tables and comments outside the touched assignment are left byte-for-byte
intact.
"""

from __future__ import annotations

import copy
import json
import re
import tomllib
from dataclasses import dataclass
from typing import Any


class TomlEditError(ValueError):
    """Raised when a safe, verified edit cannot be produced."""


class _Missing:
    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return "<MISSING>"


MISSING = _Missing()


@dataclass(frozen=True)
class TomlEdit:
    path: tuple[str, ...]
    value: Any = MISSING


_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")
_HEADER_RE = re.compile(r"^\s*(\[\[?)(.*?)(\]\]?)\s*(?:#.*)?(?:\r?\n)?$")


def _parse_key_expression(expr: str) -> tuple[str, ...] | None:
    """Parse a TOML dotted key expression (bare or quoted segments)."""
    expr = expr.strip()
    if not expr:
        return None
    parts: list[str] = []
    i = 0
    n = len(expr)
    while i < n:
        while i < n and expr[i] in " \t":
            i += 1
        if i >= n:
            break
        ch = expr[i]
        if ch in ("'", '"'):
            quote = ch
            i += 1
            buf: list[str] = []
            while i < n and expr[i] != quote:
                if quote == '"' and expr[i] == "\\" and i + 1 < n:
                    esc = expr[i + 1]
                    mapping = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "b": "\b", "f": "\f"}
                    if esc in mapping:
                        buf.append(mapping[esc])
                        i += 2
                        continue
                    if esc == "u" and i + 5 < n:
                        try:
                            buf.append(chr(int(expr[i + 2 : i + 6], 16)))
                            i += 6
                            continue
                        except ValueError:
                            pass
                buf.append(expr[i])
                i += 1
            if i >= n:
                return None
            i += 1
            parts.append("".join(buf))
        else:
            start = i
            while i < n and (expr[i].isalnum() or expr[i] in "_-"):
                i += 1
            if i == start:
                return None
            parts.append(expr[start:i])
        while i < n and expr[i] in " \t":
            i += 1
        if i < n:
            if expr[i] != ".":
                return None
            i += 1
    return tuple(parts) if parts else None


def _split_assignment(line: str) -> tuple[tuple[str, ...], int, int] | None:
    """Return (key_path_expression, value_start_col, eq_index) for a key line."""
    stripped = line.lstrip(" \t")
    indent_len = len(line) - len(stripped)
    if not stripped or stripped.startswith("#") or stripped.startswith("["):
        return None
    # Scan key expression up to first '=' outside quotes.
    i = 0
    quote: str | None = None
    while i < len(stripped):
        ch = stripped[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
            elif ch == "=":
                key_expr = stripped[:i]
                path = _parse_key_expression(key_expr)
                if not path:
                    return None
                return path, indent_len + i + 1, indent_len + i
            elif ch == "#":
                return None
        i += 1
    return None


def _value_end_same_line(text: str, start: int) -> tuple[int, bool]:
    """Scan from ``start`` within one line.

    Returns ``(end_column, needs_more_lines)``.  ``end_column`` excludes the
    newline and any trailing whitespace/comment following a complete value.
    """
    i = start
    n = len(text)
    quote: str | None = None
    triple = False
    depth_square = 0
    depth_curly = 0
    last_significant = start
    while i < n:
        ch = text[i]
        if quote:
            if triple:
                if text.startswith(quote * 3, i):
                    i += 3
                    quote = None
                    triple = False
                    last_significant = i
                    continue
                if quote == '"' and ch == "\\":
                    i += 2
                    continue
                i += 1
                continue
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
                i += 1
                last_significant = i
                continue
            if ch in "\r\n":
                return last_significant, True
            i += 1
            continue
        if text.startswith('"""', i) or text.startswith("'''", i):
            quote = text[i]
            triple = True
            i += 3
            continue
        if ch in ("'", '"'):
            quote = ch
            triple = False
            i += 1
            continue
        if ch == "#":
            break
        if ch == "[":
            depth_square += 1
        elif ch == "]":
            depth_square -= 1
            if depth_square < 0:
                raise TomlEditError("unbalanced ']' in TOML value")
        elif ch == "{":
            depth_curly += 1
        elif ch == "}":
            depth_curly -= 1
            if depth_curly < 0:
                raise TomlEditError("unbalanced '}' in TOML value")
        if ch in "\r\n":
            break
        if not ch.isspace():
            last_significant = i + 1
        i += 1
    if quote or triple:
        return last_significant, True
    if depth_square > 0 or depth_curly > 0:
        return last_significant, True
    return last_significant, False


def _assignment_span(lines: list[str], start_idx: int, line: str) -> tuple[int, int, int, int, tuple[str, ...], int] | None:
    """Locate an assignment starting at ``start_idx``.

    Returns ``(start_idx, end_idx_inclusive, key_col, value_start_col, key_path,
    eq_col)``; ``end_idx_inclusive`` covers multi-line values.
    """
    split = _split_assignment(line)
    if split is None:
        return None
    key_path, value_start, eq_col = split
    if lines[start_idx].endswith("\r\n"):
        body, newline = line[:-2], "\r\n"
    elif line.endswith("\n"):
        body, newline = line[:-1], "\n"
    else:
        body, newline = line, ""
    del newline
    end_col, needs_more = _value_end_same_line(body, value_start)
    if not needs_more:
        if end_col <= value_start:
            # An empty value is invalid TOML and cannot be edited safely.
            raise TomlEditError("empty TOML value")
        return start_idx, start_idx, len(line) - len(line.lstrip(" \t")), value_start, key_path, eq_col
    # Multi-line value: accumulate until delimiters/quotes close.
    combined = body
    idx = start_idx
    while True:
        idx += 1
        if idx >= len(lines):
            raise TomlEditError("unterminated multi-line TOML value")
        combined += "\n" + lines[idx].rstrip("\r\n")
        # Scan the full accumulated text from value_start.
        end_col, still_more = _value_end_same_line_multiline(combined, value_start)
        if not still_more:
            return start_idx, idx, len(line) - len(line.lstrip(" \t")), value_start, key_path, eq_col


def _value_end_same_line_multiline(text: str, start: int) -> tuple[int, bool]:
    """Like ``_value_end_same_line`` but permits newlines inside strings/arrays."""
    i = start
    n = len(text)
    quote: str | None = None
    triple = False
    depth_square = 0
    depth_curly = 0
    last_significant = start
    while i < n:
        ch = text[i]
        if quote:
            if triple:
                if text.startswith(quote * 3, i):
                    i += 3
                    quote = None
                    triple = False
                    last_significant = i
                    continue
                if quote == '"' and ch == "\\":
                    i += 2
                    continue
                i += 1
                continue
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
                i += 1
                last_significant = i
                continue
            if ch in "\r\n":
                return last_significant, True
            i += 1
            continue
        if text.startswith('"""', i) or text.startswith("'''", i):
            quote = text[i]
            triple = True
            i += 3
            continue
        if ch in ("'", '"'):
            quote = ch
            triple = False
            i += 1
            continue
        if ch == "#":
            newline = text.find("\n", i)
            if newline == -1:
                break
            i = newline + 1
            continue
        if ch == "[":
            depth_square += 1
        elif ch == "]":
            depth_square -= 1
            if depth_square < 0:
                raise TomlEditError("unbalanced ']' in TOML value")
        elif ch == "{":
            depth_curly += 1
        elif ch == "}":
            depth_curly -= 1
            if depth_curly < 0:
                raise TomlEditError("unbalanced '}' in TOML value")
        if ch in "\r\n":
            # A complete value cannot stop at a newline outside strings/brackets.
            if depth_square == 0 and depth_curly == 0:
                # If the accumulated text came from a complete single-line value,
                # the caller would not be here.  Still closing on this line is
                # handled after loop state is known; newline itself doesn't end it.
                pass
            i += 1
            continue
        if not ch.isspace():
            last_significant = i + 1
        i += 1
    if quote or triple or depth_square > 0 or depth_curly > 0:
        return last_significant, True
    return last_significant, False


def toml_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_literal(v) for v in value) + "]"
    if isinstance(value, dict):
        items = ", ".join(f"{json.dumps(str(k))} = {toml_literal(v)}" for k, v in value.items())
        return "{ " + items + " }"
    raise TomlEditError(f"Unsupported TOML value type: {type(value).__name__}")


@dataclass
class _Section:
    path: tuple[str, ...]
    is_array: bool
    header_idx: int
    end_idx: int  # exclusive


def _sections(lines: list[str]) -> list[_Section]:
    """Return sections in document order.  The root section is path=()."""
    headers: list[tuple[int, tuple[str, ...], bool]] = []
    for idx, line in enumerate(lines):
        stripped = line.lstrip(" \t")
        if not stripped.startswith("["):
            continue
        m = _HEADER_RE.match(line)
        if not m:
            continue
        is_array = m.group(1) == "[["
        path = _parse_key_expression(m.group(2))
        if path is None:
            continue
        if is_array and m.group(3) != "]]":
            continue
        if not is_array and m.group(3) != "]":
            continue
        headers.append((idx, path, is_array))
    sections: list[_Section] = []
    first_header = headers[0][0] if headers else len(lines)
    sections.append(_Section((), False, -1, first_header))
    for i, (idx, path, is_array) in enumerate(headers):
        end = headers[i + 1][0] if i + 1 < len(headers) else len(lines)
        sections.append(_Section(path, is_array, idx, end))
    return sections


def _newline_for(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _insert_key(text: str, path: tuple[str, ...], literal: str) -> str:
    if not path:
        raise TomlEditError("empty TOML key path")
    lines = text.splitlines(keepends=True)
    sections = _sections(lines)
    section_path = path[:-1]
    key = path[-1]

    # Prefer an existing matching non-array table.
    target: _Section | None = None
    for sec in reversed(sections):
        if sec.path == section_path and not sec.is_array:
            target = sec
            break

    nl = _newline_for(text)
    if target is not None:
        # Insert after last non-blank line before the next header.
        insert_at = target.end_idx
        while insert_at > target.header_idx + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        new_line = f"{json.dumps(key) if not _BARE_KEY.match(key) else key} = {literal}{nl}"
        if insert_at > 0 and not lines[insert_at - 1].endswith(("\n", "\r")):
            lines[insert_at - 1] += nl
        lines.insert(insert_at, new_line)
        return "".join(lines)

    # Append a new table section.
    prefix = ""
    if text and not text.endswith(("\n", "\r")):
        prefix += nl
    if text and not text.endswith(("\n\n", "\r\n\r\n")):
        prefix += nl
    header = ".".join(json.dumps(p) if not _BARE_KEY.match(p) else p for p in section_path)
    new_line = f"{json.dumps(key) if not _BARE_KEY.match(key) else key} = {literal}{nl}"
    addition = f"{prefix}[{header}]{nl}{new_line}"
    return text + addition


def _apply_one(text: str, edit: TomlEdit) -> str:
    path = tuple(edit.path)
    literal = None if edit.value is MISSING else toml_literal(edit.value)
    lines = text.splitlines(keepends=True)
    sections = _sections(lines)
    found: tuple[int, int, _Section, str] | None = None  # (start, end_incl, section, line)

    for sec in sections:
        if sec.is_array:
            continue
        for idx in range(max(sec.header_idx + 1, 0), sec.end_idx):
            line = lines[idx]
            split = _split_assignment(line)
            if split is None:
                continue
            rel_path = split[0]
            full_path = sec.path + rel_path
            if full_path != path:
                continue
            span = _assignment_span(lines, idx, line)
            if span is None:  # pragma: no cover - defensive
                continue
            found = (span[0], span[1], sec, line)
            break
        if found:
            break

    if found is None:
        if edit.value is MISSING:
            return text  # deleting an absent optional key is a no-op
        return _insert_key(text, path, literal or "")

    start_idx, end_idx, sec, start_line = found
    if literal is None:
        # Remove the assignment (all physical lines of a multi-line value).
        # For single-line assignments remove the whole line including newline.
        del lines[start_idx : end_idx + 1]
        return "".join(lines)

    span = _assignment_span(lines, start_idx, start_line)
    assert span is not None
    key_col, value_start = span[2], span[3]
    if start_idx == end_idx and not start_line.rstrip("\r\n").endswith(("\\",)):
        # Single-line assignment: preserve indentation, key spelling/spacing
        # before '=', and any trailing whitespace / inline comment.
        nl = ""
        body = start_line
        if body.endswith("\r\n"):
            body, nl = body[:-2], "\r\n"
        elif body.endswith("\n"):
            body, nl = body[:-1], "\n"
        end_col, needs_more = _value_end_same_line(body, value_start)
        if not needs_more:
            prefix_end = value_start
            while prefix_end < len(body) and body[prefix_end] in " \t":
                prefix_end += 1
            prefix = body[:prefix_end]
            suffix = body[end_col:]
            # Ensure a space before a trailing comment if original had none.
            new_body = prefix + literal + suffix
            lines[start_idx] = new_body + nl
            return "".join(lines)

    # Multi-line assignment (or otherwise unusual): replace the whole span with
    # one canonical assignment, preserving the key prefix before '='.
    prefix = start_line[:value_start]
    if not prefix.endswith((" ", "\t")):
        prefix += " "
    nl = _newline_for(text)
    lines[start_idx : end_idx + 1] = [prefix + literal + nl]
    return "".join(lines)


def _expected_document(document: dict[str, Any], edits: list[TomlEdit]) -> dict[str, Any]:
    expected = copy.deepcopy(document)
    for edit in edits:
        path = list(edit.path)
        if not path:
            raise TomlEditError("empty TOML key path")
        cursor: Any = expected
        for part in path[:-1]:
            if part not in cursor or not isinstance(cursor[part], dict):
                if edit.value is MISSING:
                    cursor = None
                    break
                cursor[part] = {}
            cursor = cursor[part]
        if cursor is None:
            continue
        leaf = path[-1]
        if edit.value is MISSING:
            cursor.pop(leaf, None)
        else:
            cursor[leaf] = copy.deepcopy(edit.value)
    return expected


def apply_toml_edits(original: str, edits: list[TomlEdit]) -> str:
    """Apply edits and verify that only the requested keys changed semantically."""
    if not edits:
        return original
    try:
        before = tomllib.loads(original)
    except tomllib.TOMLDecodeError as exc:
        raise TomlEditError(f"Refusing to edit invalid TOML: {exc}") from exc

    text = original
    for edit in edits:
        text = _apply_one(text, edit)

    try:
        after = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise TomlEditError(f"Edit would produce invalid TOML: {exc}") from exc
    expected = _expected_document(before, edits)
    if after != expected:
        raise TomlEditError("TOML edit verification failed: document semantics differ from the requested change")
    return text


def set_toml_values(original: str, values: dict[tuple[str, ...], Any]) -> str:
    """Set or delete (``MISSING``) several key paths in one verified pass."""
    return apply_toml_edits(original, [TomlEdit(path, value) for path, value in values.items()])


def render_toml_from_dict(document: dict[str, Any]) -> str:
    """Render a simple TOML document (scalars + one-level tables) for new files."""
    lines: list[str] = []
    tables: list[tuple[str, dict[str, Any]]] = []
    for key, value in document.items():
        if isinstance(value, dict):
            tables.append((key, value))
        else:
            lines.append(f"{key} = {toml_literal(value)}")
    for table, values in tables:
        if lines:
            lines.append("")
        lines.append(f"[{table}]")
        for key, value in values.items():
            lines.append(f"{key} = {toml_literal(value)}")
    return "\n".join(lines) + "\n"
