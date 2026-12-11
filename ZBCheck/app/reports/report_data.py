"""Build the stable, privacy-conscious report JSON document."""

from __future__ import annotations

import copy
import re
from typing import Any

from app.utils.i18n import Translator
from app.utils.sanitize import iso_now, optional_text

_REPORT_ID = re.compile(r"^[a-f0-9]{16}$")
_ALLOWED_STATUS = {"ok", "warning", "error", "info"}


def valid_report_id(report_id: str) -> bool:
    return bool(_REPORT_ID.fullmatch(str(report_id or "")))


def _limit_text_items(items: Any, maximum: int = 50) -> list:
    return list(items[:maximum]) if isinstance(items, list) else []


def build_report(
    diagnostic_data: dict[str, Any],
    *,
    report_id: str,
    translator: Translator,
    language: str,
) -> dict[str, Any]:
    if not valid_report_id(report_id):
        raise ValueError("invalid report id")

    source = copy.deepcopy(diagnostic_data)
    windows = source.get("windows") if isinstance(source.get("windows"), dict) else {"available": False}
    office = source.get("office") if isinstance(source.get("office"), dict) else {"available": False}
    hardware = source.get("hardware") if isinstance(source.get("hardware"), dict) else {"available": False}
    services = source.get("services") if isinstance(source.get("services"), list) else []
    diagnostics = source.get("diagnostics") if isinstance(source.get("diagnostics"), dict) else {}
    checks = diagnostics.get("checks") if isinstance(diagnostics.get("checks"), list) else []
    warnings = diagnostics.get("warnings") if isinstance(diagnostics.get("warnings"), list) else []
    errors = diagnostics.get("errors") if isinstance(diagnostics.get("errors"), list) else []
    recommendations = (
        diagnostics.get("recommendations") if isinstance(diagnostics.get("recommendations"), list) else []
    )
    status = diagnostics.get("status") if diagnostics.get("status") in _ALLOWED_STATUS else "info"
    counts = diagnostics.get("counts") if isinstance(diagnostics.get("counts"), dict) else {}
    collector = source.get("collector") if isinstance(source.get("collector"), dict) else {}

    report = {
        "schema_version": 1,
        "report_id": report_id,
        "generated_at": iso_now(),
        "collected_at": source.get("generated_at"),
        "app_name": "ZBCheck",
        "app_version": source.get("app_version") or "0.1.0",
        "language": language,
        "summary": {
            "status": status,
            "status_label": translator.translate(f"status.{status}", language=language),
            "total_checks": int(counts.get("total", len(checks)) or 0),
            "ok": int(counts.get("ok", 0) or 0),
            "info": int(counts.get("info", 0) or 0),
            "warnings": int(counts.get("warning", len(warnings)) or 0),
            "errors": int(counts.get("error", len(errors)) or 0),
            "headline": translator.translate(f"report.headline.{status}", language=language),
        },
        "windows": windows,
        "office": office,
        "hardware": hardware,
        "services": services[:40],
        "diagnostics": {
            "status": status,
            "checks": checks[:60],
            "warnings": warnings[:40],
            "errors": errors[:40],
            "recommendations": recommendations[:30],
            "event_errors": _limit_text_items(diagnostics.get("event_errors")),
            "event_warning_count": diagnostics.get("event_warning_count", 0),
            "pending_reboot": diagnostics.get("pending_reboot"),
            "uptime_hours": diagnostics.get("uptime_hours"),
            "defender": diagnostics.get("defender", {}),
            "firewall": diagnostics.get("firewall", {}),
        },
        "warnings": warnings[:40],
        "errors": errors[:40],
        "recommendations": recommendations[:30],
        "privacy": {
            "note": translator.translate("report.privacy_note", language=language),
            "excluded": [
                translator.translate("report.privacy.hostname", language=language),
                translator.translate("report.privacy.username", language=language),
                translator.translate("report.privacy.product_keys", language=language),
                translator.translate("report.privacy.serial_numbers", language=language),
                translator.translate("report.privacy.network", language=language),
                translator.translate("report.privacy.event_messages", language=language),
            ],
        },
        "collector": {
            "engine": optional_text(collector.get("engine"), limit=40),
            "powershell_version": optional_text(collector.get("powershell_version"), limit=40),
        },
    }
    return report
