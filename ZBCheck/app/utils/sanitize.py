"""Validation helpers for data that comes from PowerShell or the filesystem."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def text(value: Any, *, limit: int = 500, default: str = "") -> str:
    if value is None:
        return default
    try:
        converted = str(value)
    except Exception:
        return default
    converted = _CONTROL_CHARS.sub("", converted).strip()
    if len(converted) > limit:
        converted = converted[: limit - 1].rstrip() + "…"
    return converted


def optional_text(value: Any, *, limit: int = 500) -> str | None:
    converted = text(value, limit=limit)
    return converted or None


def integer(value: Any, *, default: int | None = None, minimum: int | None = None, maximum: int | None = None) -> int | None:
    try:
        converted = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if minimum is not None and converted < minimum:
        converted = minimum
    if maximum is not None and converted > maximum:
        converted = maximum
    return converted


def boolean(value: Any, *, default: bool | None = None) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    return default


def iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def safe_list(value: Any, *, maximum: int = 50) -> list:
    if not isinstance(value, (list, tuple)):
        return []
    return list(value[:maximum])


def human_bytes(value: Any) -> str:
    try:
        size = float(value)
    except (TypeError, ValueError):
        return "—"
    if size < 0:
        return "—"
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024.0
        index += 1
    if index == 0:
        return f"{int(size)} {units[index]}"
    return f"{size:.1f} {units[index]}"
