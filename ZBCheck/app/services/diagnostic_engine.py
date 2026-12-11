"""Turn normalised facts into explainable, read-only diagnostic checks."""

from __future__ import annotations

from typing import Any

from app.utils.i18n import Translator
from app.utils.sanitize import human_bytes, integer

LEVEL_ORDER = {"ok": 0, "info": 1, "warning": 2, "error": 3}


def _free_percent(total: Any, free: Any) -> float | None:
    try:
        total_value = float(total)
        free_value = float(free)
    except (TypeError, ValueError):
        return None
    if total_value <= 0:
        return None
    return max(0.0, min(100.0, (free_value / total_value) * 100.0))


def evaluate(
    *,
    windows: dict[str, Any],
    office: dict[str, Any],
    hardware: dict[str, Any],
    services: list[dict[str, Any]],
    facts: dict[str, Any],
    collector_errors: list[dict[str, Any]],
    translator: Translator,
    language: str,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def tr(key: str, **values: Any) -> str:
        return translator.translate(key, language=language, **values)

    def add(
        check_id: str,
        level: str,
        title_key: str,
        message_key: str,
        recommendation_key: str | None = None,
        **values: Any,
    ) -> None:
        if level not in LEVEL_ORDER:
            level = "info"
        checks.append(
            {
                "id": check_id,
                "level": level,
                "title": tr(title_key, **values),
                "message": tr(message_key, **values),
                "recommendation": tr(recommendation_key, **values) if recommendation_key else "",
            }
        )

    # Windows activation -----------------------------------------------------
    activation = windows.get("activation") if isinstance(windows.get("activation"), dict) else {}
    activation_status = activation.get("status") or "unknown"
    if not windows.get("available"):
        add("windows_activation", "info", "diag.activation.title", "diag.activation.unavailable")
    elif activation_status == "licensed":
        add(
            "windows_activation",
            "ok",
            "diag.activation.title",
            "diag.activation.message",
            status=tr("activation.status.licensed"),
        )
    elif activation_status == "unknown":
        add(
            "windows_activation",
            "info",
            "diag.activation.title",
            "diag.activation.message",
            status=tr("activation.status.unknown"),
        )
    else:
        add(
            "windows_activation",
            "warning",
            "diag.activation.title",
            "diag.activation.message",
            "diag.activation.recommendation",
            status=tr(f"activation.status.{activation_status}"),
        )

    # Windows Update service ------------------------------------------------
    service_map = {str(service.get("name", "")).lower(): service for service in services}
    update_service = service_map.get("wuauserv")
    if update_service is None:
        add("windows_update", "info", "diag.update.title", "diag.update.unavailable")
    elif str(update_service.get("status", "")).lower() == "running":
        add("windows_update", "ok", "diag.update.title", "diag.update.running")
    else:
        add(
            "windows_update",
            "warning",
            "diag.update.title",
            "diag.update.not_running",
            "diag.update.recommendation",
            status=update_service.get("status") or "—",
        )

    # Defender (read only; no configuration changes) -----------------------
    defender = facts.get("defender") if isinstance(facts.get("defender"), dict) else {}
    if not defender.get("available"):
        add("defender", "info", "diag.defender.title", "diag.defender.unavailable")
    elif defender.get("real_time_enabled") is False:
        add(
            "defender",
            "warning",
            "diag.defender.title",
            "diag.defender.realtime_off",
            "diag.defender.recommendation",
        )
    else:
        signature_age = integer(defender.get("signature_age_days"), minimum=0)
        if signature_age is not None and signature_age > 7:
            add(
                "defender",
                "warning",
                "diag.defender.title",
                "diag.defender.signatures_old",
                "diag.defender.recommendation",
                days=signature_age,
            )
        else:
            add("defender", "ok", "diag.defender.title", "diag.defender.protected")

    # Firewall --------------------------------------------------------------
    firewall = facts.get("firewall") if isinstance(facts.get("firewall"), dict) else {}
    profiles = firewall.get("profiles") if isinstance(firewall.get("profiles"), list) else []
    if not firewall.get("available") or not profiles:
        add("firewall", "info", "diag.firewall.title", "diag.firewall.unavailable")
    else:
        enabled = sum(1 for profile in profiles if isinstance(profile, dict) and profile.get("enabled"))
        total = len(profiles)
        if enabled == total:
            add("firewall", "ok", "diag.firewall.title", "diag.firewall.enabled", count=enabled)
        elif enabled == 0:
            add(
                "firewall",
                "warning",
                "diag.firewall.title",
                "diag.firewall.disabled",
                "diag.firewall.recommendation",
            )
        else:
            add(
                "firewall",
                "warning",
                "diag.firewall.title",
                "diag.firewall.partial",
                "diag.firewall.recommendation",
                enabled=enabled,
                total=total,
            )

    # Storage ---------------------------------------------------------------
    for disk in hardware.get("disks", []) if isinstance(hardware.get("disks"), list) else []:
        if not isinstance(disk, dict):
            continue
        percent = _free_percent(disk.get("total_bytes"), disk.get("free_bytes"))
        if percent is None:
            continue
        drive = disk.get("drive") or "—"
        level = "ok"
        recommendation = None
        if percent < 7:
            level = "error"
            recommendation = "diag.disk.recommendation"
        elif percent < 15:
            level = "warning"
            recommendation = "diag.disk.recommendation"
        add(
            f"disk_{drive}",
            level,
            "diag.disk.title",
            "diag.disk.message",
            recommendation,
            drive=drive,
            free=human_bytes(disk.get("free_bytes")),
            total=human_bytes(disk.get("total_bytes")),
            percent=f"{percent:.1f}",
        )

    # Memory ----------------------------------------------------------------
    memory = hardware.get("memory") if isinstance(hardware.get("memory"), dict) else {}
    total_memory = integer(memory.get("total_bytes"), minimum=0) or 0
    if total_memory > 0:
        total_gib = total_memory / (1024**3)
        if total_gib < 8:
            add(
                "memory",
                "warning",
                "diag.memory.title",
                "diag.memory.low",
                "diag.memory.recommendation",
                total=human_bytes(total_memory),
            )
        else:
            add(
                "memory",
                "ok",
                "diag.memory.title",
                "diag.memory.ok",
                total=human_bytes(total_memory),
            )

    # Office ----------------------------------------------------------------
    if not office.get("available"):
        add("office", "info", "diag.office.title", "diag.office.not_found")
    else:
        products = office.get("products") or []
        product_label = ", ".join(str(item) for item in products[:5]) if products else tr("common.unknown")
        add("office", "ok", "diag.office.title", "diag.office.found", products=product_label)
        office_license = office.get("licensing_status") or "unknown"
        if office_license == "licensed":
            add(
                "office_license",
                "ok",
                "diag.office.license_title",
                "diag.office.license_message",
                status=tr("activation.status.licensed"),
            )
        elif office_license in {"unlicensed", "non_genuine", "notification"}:
            add(
                "office_license",
                "warning",
                "diag.office.license_title",
                "diag.office.license_message",
                "diag.office.license_recommendation",
                status=tr(f"activation.status.{office_license}"),
            )
        else:
            add(
                "office_license",
                "info",
                "diag.office.license_title",
                "diag.office.license_message",
                status=tr("activation.status.unknown"),
            )

    # Pending reboot --------------------------------------------------------
    if facts.get("pending_reboot") is True:
        add(
            "pending_reboot",
            "warning",
            "diag.reboot.title",
            "diag.reboot.pending",
            "diag.reboot.recommendation",
        )
    else:
        add("pending_reboot", "ok", "diag.reboot.title", "diag.reboot.none")

    # Recent System log errors (counts only, no event messages) -------------
    event_errors = facts.get("event_errors") if isinstance(facts.get("event_errors"), list) else []
    if event_errors:
        add(
            "event_errors",
            "warning",
            "diag.events.title",
            "diag.events.errors_found",
            "diag.events.recommendation",
            count=len(event_errors),
        )
    else:
        add("event_errors", "ok", "diag.events.title", "diag.events.none")

    # Uptime ----------------------------------------------------------------
    uptime = facts.get("uptime_hours")
    try:
        uptime_value = float(uptime) if uptime is not None else None
    except (TypeError, ValueError):
        uptime_value = None
    if uptime_value is not None and uptime_value >= 720:
        add(
            "uptime",
            "warning",
            "diag.uptime.title",
            "diag.uptime.long",
            "diag.uptime.recommendation",
            days=int(uptime_value // 24),
        )
    elif uptime_value is not None:
        add("uptime", "ok", "diag.uptime.title", "diag.uptime.ok", hours=int(uptime_value))

    # Collector errors ------------------------------------------------------
    if collector_errors:
        add(
            "collector",
            "warning",
            "diag.collector.title",
            "diag.collector.partial",
            "diag.collector.recommendation",
            count=len(collector_errors),
        )

    warnings = [check for check in checks if check["level"] == "warning"]
    errors = [check for check in checks if check["level"] == "error"]
    recommendations: list[str] = []
    for check in checks:
        recommendation = check.get("recommendation")
        if recommendation and recommendation not in recommendations:
            recommendations.append(recommendation)

    if errors:
        overall = "error"
    elif warnings:
        overall = "warning"
    else:
        overall = "ok"

    return {
        "status": overall,
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
        "recommendations": recommendations,
        "counts": {
            "total": len(checks),
            "ok": sum(1 for check in checks if check["level"] == "ok"),
            "info": sum(1 for check in checks if check["level"] == "info"),
            "warning": len(warnings),
            "error": len(errors),
        },
    }
