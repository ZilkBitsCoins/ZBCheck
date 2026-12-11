"""Hardware, service and lightweight device information."""

from __future__ import annotations

import platform
from typing import Any

from app.utils.sanitize import boolean, integer, optional_text, safe_list, text


def normalize_hardware(raw: Any) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    available = boolean(data.get("available"), default=False) is True
    cpu_raw = data.get("cpu") if isinstance(data.get("cpu"), dict) else {}
    memory_raw = data.get("memory") if isinstance(data.get("memory"), dict) else {}
    system_raw = data.get("system") if isinstance(data.get("system"), dict) else {}

    disks = []
    for item in safe_list(data.get("disks"), maximum=32):
        if not isinstance(item, dict):
            continue
        disks.append(
            {
                "drive": optional_text(item.get("drive"), limit=8),
                "label": optional_text(item.get("label"), limit=80),
                "filesystem": optional_text(item.get("filesystem"), limit=20),
                "total_bytes": integer(item.get("total_bytes"), minimum=0),
                "free_bytes": integer(item.get("free_bytes"), minimum=0),
                "used_percent": integer(item.get("used_percent"), minimum=0, maximum=100),
            }
        )

    gpus = []
    for item in safe_list(data.get("gpus"), maximum=6):
        if isinstance(item, dict):
            name = optional_text(item.get("name"), limit=160)
            if name:
                gpus.append({"name": name})

    return {
        "available": available,
        "cpu": {
            "name": optional_text(cpu_raw.get("name"), limit=180),
            "manufacturer": optional_text(cpu_raw.get("manufacturer"), limit=100),
            "cores": integer(cpu_raw.get("cores"), minimum=0, maximum=4096),
            "logical_processors": integer(cpu_raw.get("logical_processors"), minimum=0, maximum=4096),
            "max_clock_mhz": integer(cpu_raw.get("max_clock_mhz"), minimum=0, maximum=100000),
        },
        "memory": {
            "total_bytes": integer(memory_raw.get("total_bytes"), minimum=0),
            "free_bytes": integer(memory_raw.get("free_bytes"), minimum=0),
        },
        "system": {
            "manufacturer": optional_text(system_raw.get("manufacturer"), limit=100),
            "model": optional_text(system_raw.get("model"), limit=120),
        },
        "disks": disks,
        "gpus": gpus,
    }


def normalize_services(raw: Any) -> list[dict[str, Any]]:
    services = []
    for item in safe_list(raw, maximum=40):
        if not isinstance(item, dict):
            continue
        name = optional_text(item.get("name"), limit=80)
        if not name:
            continue
        services.append(
            {
                "name": name,
                "display_name": optional_text(item.get("display_name"), limit=160),
                "status": text(item.get("status"), limit=40, default="Unknown"),
                "start_mode": optional_text(item.get("start_mode"), limit=40),
            }
        )
    return services


def quick_summary() -> dict[str, Any]:
    """Cheap dashboard summary that does not launch PowerShell or expose identity."""
    system = platform.system()
    release = platform.release()
    version = platform.version()
    architecture = platform.machine()
    edition = None
    if system == "Windows":
        try:
            edition = platform.win32_edition()
        except (AttributeError, OSError):
            edition = None
    return {
        "os": f"{system} {release}".strip() if system else "Windows",
        "edition": optional_text(edition, limit=80),
        "version": optional_text(version, limit=100),
        "architecture": optional_text(architecture, limit=40),
        "cpu_count": None,
    }


def cpu_count() -> int | None:
    try:
        import os

        return os.cpu_count()
    except Exception:
        return None
