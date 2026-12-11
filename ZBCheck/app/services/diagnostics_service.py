"""Orchestrate collection, normalisation, localisation and caching."""

from __future__ import annotations

import copy
import logging
import threading
import time
from typing import Any

from app.services import office_info, system_info, windows_info
from app.services.diagnostic_engine import evaluate
from app.services.powershell_runner import PowerShellError, PowerShellRunner
from app.utils.i18n import Translator
from app.utils.sanitize import iso_now, optional_text, safe_list

LOGGER = logging.getLogger("zbcheck.diagnostics")


class DiagnosticsCollector:
    def __init__(self, runner: PowerShellRunner) -> None:
        self.runner = runner

    def collect_raw(self) -> dict[str, Any]:
        payload = self.runner.run_json_script("collect_diagnostics.ps1")
        if not isinstance(payload, dict):
            raise PowerShellError("invalid_shape", "Unexpected diagnostics payload.")
        return payload


def _safe_collector_errors(payload: dict[str, Any]) -> list[dict[str, str]]:
    collector = payload.get("collector") if isinstance(payload.get("collector"), dict) else {}
    items = []
    for item in safe_list(collector.get("errors"), maximum=20):
        if not isinstance(item, dict):
            continue
        items.append(
            {
                "section": optional_text(item.get("section"), limit=80) or "unknown",
                "type": optional_text(item.get("type"), limit=80) or "Error",
            }
        )
    return items


def _labels(translator: Translator, language: str) -> dict[str, Any]:
    activation_statuses = (
        "licensed",
        "unlicensed",
        "unknown",
        "oob_grace",
        "oot_grace",
        "non_genuine",
        "notification",
        "extended_grace",
        "grace",
    )
    return {
        "activation": {
            status: translator.translate(f"activation.status.{status}", language=language)
            for status in activation_statuses
        },
        "service_status": {
            "running": translator.translate("service.status.running", language=language),
            "stopped": translator.translate("service.status.stopped", language=language),
            "unknown": translator.translate("service.status.unknown", language=language),
        },
    }


class DiagnosticsService:
    def __init__(
        self,
        collector: DiagnosticsCollector,
        translator: Translator,
        *,
        app_version: str,
        cache_seconds: int = 90,
    ) -> None:
        self.collector = collector
        self.translator = translator
        self.app_version = app_version
        self.cache_seconds = max(5, cache_seconds)
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def _build_unavailable(self, language: str, code: str) -> dict[str, Any]:
        payload = {
            "generated_at": iso_now(),
            "schema_version": 1,
            "app_version": self.app_version,
            "language": language,
            "windows": windows_info.normalize({}),
            "office": office_info.normalize({}),
            "hardware": system_info.normalize_hardware({}),
            "services": [],
            "collector": {
                "engine": self.collector.runner.engine_label(),
                "powershell_version": None,
                "errors": [{"section": "collector", "type": code}],
            },
            "diagnostics": {
                "status": "error",
                "checks": [],
                "warnings": [],
                "errors": [],
                "recommendations": [],
                "counts": {"total": 0, "ok": 0, "info": 0, "warning": 0, "error": 0},
                "event_errors": [],
                "event_warning_count": 0,
                "pending_reboot": None,
                "uptime_hours": None,
                "defender": {},
                "firewall": {},
            },
            "available": False,
            "collector_error": code,
        }
        message = self.translator.translate("diag.collector.unavailable", language=language)
        check = {
            "id": "collector_unavailable",
            "level": "error",
            "title": self.translator.translate("diag.collector.title", language=language),
            "message": message,
            "recommendation": self.translator.translate("diag.collector.unavailable_recommendation", language=language),
        }
        payload["diagnostics"]["checks"] = [check]
        payload["diagnostics"]["errors"] = [check]
        payload["diagnostics"]["recommendations"] = [check["recommendation"]]
        payload["diagnostics"]["counts"]["total"] = 1
        payload["diagnostics"]["counts"]["error"] = 1
        payload["errors"] = [check]
        payload["warnings"] = []
        payload["recommendations"] = [check["recommendation"]]
        payload["summary"] = {
            "status": "error",
            "total_checks": 1,
            "ok": 0,
            "info": 0,
            "warnings": 0,
            "errors": 1,
        }
        payload["labels"] = _labels(self.translator, language)
        return payload

    def collect(self, *, language: str = "es", force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(language)
            if not force and cached and now - cached[0] < self.cache_seconds:
                return copy.deepcopy(cached[1])

            started = time.monotonic()
            try:
                raw = self.collector.collect_raw()
            except PowerShellError as exc:
                LOGGER.warning("Diagnostics unavailable: %s", exc.code)
                result = self._build_unavailable(language, exc.code)
            else:
                result = self._normalize(raw, language)
            result["duration_ms"] = int((time.monotonic() - started) * 1000)
            self._cache[language] = (now, copy.deepcopy(result))
            return copy.deepcopy(result)

    def _normalize(self, raw: dict[str, Any], language: str) -> dict[str, Any]:
        windows = windows_info.normalize(raw.get("windows"))
        office = office_info.normalize(raw.get("office"))
        hardware = system_info.normalize_hardware(raw.get("hardware"))
        services = system_info.normalize_services(raw.get("services"))
        facts = raw.get("diagnostics") if isinstance(raw.get("diagnostics"), dict) else {}
        errors = _safe_collector_errors(raw)
        diagnostics = evaluate(
            windows=windows,
            office=office,
            hardware=hardware,
            services=services,
            facts=facts,
            collector_errors=errors,
            translator=self.translator,
            language=language,
        )
        collector_raw = raw.get("collector") if isinstance(raw.get("collector"), dict) else {}
        result = {
            "generated_at": iso_now(),
            "schema_version": 1,
            "app_version": self.app_version,
            "language": language,
            "windows": windows,
            "office": office,
            "hardware": hardware,
            "services": services,
            "collector": {
                "engine": optional_text(raw.get("_collector_engine"), limit=40),
                "powershell_version": optional_text(collector_raw.get("powershell_version"), limit=40),
                "errors": errors,
            },
            "diagnostics": {
                **diagnostics,
                "event_errors": safe_list(facts.get("event_errors"), maximum=50),
                "event_warning_count": facts.get("event_warning_count", 0),
                "pending_reboot": facts.get("pending_reboot"),
                "uptime_hours": facts.get("uptime_hours"),
                "defender": facts.get("defender", {}),
                "firewall": facts.get("firewall", {}),
            },
            "available": True,
            "summary": {
                "status": diagnostics["status"],
                "total_checks": diagnostics["counts"]["total"],
                "ok": diagnostics["counts"]["ok"],
                "info": diagnostics["counts"]["info"],
                "warnings": diagnostics["counts"]["warning"],
                "errors": diagnostics["counts"]["error"],
            },
            "labels": _labels(self.translator, language),
        }
        result["warnings"] = diagnostics["warnings"]
        result["errors"] = diagnostics["errors"]
        result["recommendations"] = diagnostics["recommendations"]
        return result

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
