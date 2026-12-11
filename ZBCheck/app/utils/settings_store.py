"""Persisted user preferences and validation.

No database is required.  Only a small allow-listed settings file is written,
and defaults are bundled with the application.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("zbcheck.settings")

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "es",
    "theme": "dark",
    "share_duration_minutes": 30,
    "diagnostics_cache_seconds": 90,
    "show_advanced_details": True,
}

ALLOWED_THEMES = {"light", "dark"}
ALLOWED_LANGUAGES = {"es", "en"}
MIN_SHARE_MINUTES = 5
MAX_SHARE_MINUTES = 30


def _coerce_settings(data: dict[str, Any]) -> dict[str, Any]:
    result = dict(DEFAULT_SETTINGS)
    language = data.get("language")
    if language in ALLOWED_LANGUAGES:
        result["language"] = language
    theme = data.get("theme")
    if theme in ALLOWED_THEMES:
        result["theme"] = theme
    try:
        minutes = int(data.get("share_duration_minutes", DEFAULT_SETTINGS["share_duration_minutes"]))
    except (TypeError, ValueError):
        minutes = int(DEFAULT_SETTINGS["share_duration_minutes"])
    result["share_duration_minutes"] = max(MIN_SHARE_MINUTES, min(MAX_SHARE_MINUTES, minutes))
    try:
        cache_seconds = int(data.get("diagnostics_cache_seconds", DEFAULT_SETTINGS["diagnostics_cache_seconds"]))
    except (TypeError, ValueError):
        cache_seconds = int(DEFAULT_SETTINGS["diagnostics_cache_seconds"])
    result["diagnostics_cache_seconds"] = max(10, min(600, cache_seconds))
    result["show_advanced_details"] = bool(data.get("show_advanced_details", True))
    return result


def load_settings(bundled_file: Path, runtime_file: Path | None = None) -> dict[str, Any]:
    """Load defaults, then a writable override if one exists."""
    data: dict[str, Any] = {}
    for path in (bundled_file, runtime_file):
        if path is None:
            continue
        try:
            with path.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                data.update(loaded)
        except FileNotFoundError:
            continue
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            LOGGER.warning("Ignoring invalid settings file %s: %s", path, exc)
    return _coerce_settings(data)


def save_runtime_settings(path: Path, settings: dict[str, Any]) -> dict[str, Any]:
    """Persist only validated preference keys using an atomic replace."""
    safe = _coerce_settings(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(safe, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    temporary.replace(path)
    return safe
