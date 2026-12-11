from __future__ import annotations

import json
from pathlib import Path

from app.utils.i18n import SUPPORTED_LANGUAGES, Translator

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_language_catalogs_have_identical_keys() -> None:
    catalogs = {}
    for language in SUPPORTED_LANGUAGES:
        path = PROJECT_ROOT / "config" / "languages" / f"{language}.json"
        catalogs[language] = json.loads(path.read_text(encoding="utf-8"))
    spanish = set(catalogs["es"])
    english = set(catalogs["en"])
    assert spanish == english
    assert len(spanish) > 300


def test_translator_falls_back_to_english_and_keeps_placeholders() -> None:
    translator = Translator(PROJECT_ROOT / "config" / "languages", "es")
    assert translator.translate("app.name", language="es") == "ZBCheck"
    assert translator.translate("diag.disk.message", language="en", drive="C:", free="1 GB", total="2 GB", percent="50") == (
        "Drive C:: 1 GB free of 2 GB (50% available)."
    )
    assert translator.translate("does.not.exist", language="es") == "does.not.exist"
