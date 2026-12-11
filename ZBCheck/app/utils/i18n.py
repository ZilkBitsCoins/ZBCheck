"""Small, dependency-free translation layer backed by JSON files."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from flask import has_request_context, request, session

LOGGER = logging.getLogger("zbcheck.i18n")
SUPPORTED_LANGUAGES = ("es", "en")
LANGUAGE_NAMES = {"es": "Español", "en": "English"}


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            result.update(_flatten(value, full_key))
        elif isinstance(value, str):
            result[full_key] = value
    return result


class Translator:
    def __init__(self, languages_dir: Path, default_language: str = "es") -> None:
        self.languages_dir = languages_dir
        self.default_language = default_language if default_language in SUPPORTED_LANGUAGES else "es"
        self._catalogs: dict[str, dict[str, str]] = {}
        self.reload()

    def reload(self) -> None:
        catalogs: dict[str, dict[str, str]] = {}
        for language in SUPPORTED_LANGUAGES:
            path = self.languages_dir / f"{language}.json"
            try:
                with path.open("r", encoding="utf-8") as handle:
                    payload = json.load(handle)
                if not isinstance(payload, dict):
                    raise ValueError("translation root must be an object")
                catalogs[language] = _flatten(payload)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                LOGGER.error("Could not load language file %s: %s", path, exc)
                catalogs[language] = {}
        self._catalogs = catalogs

    @property
    def available(self) -> tuple[str, ...]:
        return SUPPORTED_LANGUAGES

    def translate(self, key: str, language: str | None = None, **values: Any) -> str:
        language = language or self.default_language
        if language not in SUPPORTED_LANGUAGES:
            language = self.default_language
        text = self._catalogs.get(language, {}).get(key)
        if text is None:
            text = self._catalogs.get("en", {}).get(key)
        if text is None:
            text = key
        if values:
            try:
                return text.format(**values)
            except (KeyError, IndexError, ValueError):
                LOGGER.warning("Malformed translation placeholders for key %s", key)
                return text
        return text


def choose_language(translator: Translator, configured_default: str) -> str:
    if has_request_context():
        requested = session.get("language")
        if requested in SUPPORTED_LANGUAGES:
            return requested
        cookie = request.cookies.get("mas_fork_language")
        if cookie in SUPPORTED_LANGUAGES:
            return cookie
        accepted = request.accept_languages
        if accepted:
            best = accepted.best_match(list(SUPPORTED_LANGUAGES))
            if best:
                return best
    return translator.default_language if translator.default_language in SUPPORTED_LANGUAGES else configured_default


def init_i18n(app, translator: Translator) -> None:
    app.extensions["translator"] = translator
    app.config["AVAILABLE_LANGUAGES"] = list(SUPPORTED_LANGUAGES)
    app.config["LANGUAGE_NAMES"] = dict(LANGUAGE_NAMES)

    @app.context_processor
    def inject_translations():
        language = choose_language(translator, translator.default_language)
        if has_request_context():
            session.setdefault("language", language)

        def t(key: str, **values: Any) -> str:
            return translator.translate(key, language=language, **values)

        return {
            "t": t,
            "lang": language,
            "available_languages": SUPPORTED_LANGUAGES,
            "language_names": LANGUAGE_NAMES,
        }
