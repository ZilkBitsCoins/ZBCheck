"""Normalise read-only Windows information."""

from __future__ import annotations

from typing import Any

from app.utils.sanitize import boolean, integer, optional_text, text

_ACTIVATION_STATUSES = {
    "unknown",
    "unlicensed",
    "licensed",
    "oob_grace",
    "oot_grace",
    "non_genuine",
    "notification",
    "extended_grace",
}


def normalize(raw: Any) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    available = boolean(data.get("available"), default=False) is True
    if not available:
        return {
            "available": False,
            "product_name": None,
            "edition": None,
            "version": None,
            "display_version": None,
            "build": None,
            "ubr": None,
            "full_build": None,
            "architecture": None,
            "install_date": None,
            "last_boot": None,
            "last_update": {"id": None, "installed_on": None},
            "activation": {
                "status_code": None,
                "status": "unknown",
                "license_name": None,
                "grace_minutes": None,
            },
        }

    activation_raw = data.get("activation") if isinstance(data.get("activation"), dict) else {}
    status = text(activation_raw.get("status"), limit=40, default="unknown")
    if status not in _ACTIVATION_STATUSES:
        status = "unknown"
    last_update_raw = data.get("last_update") if isinstance(data.get("last_update"), dict) else {}
    build = optional_text(data.get("build"), limit=32)
    ubr = integer(data.get("ubr"), minimum=0, maximum=999999)
    full_build = optional_text(data.get("full_build"), limit=64)
    if not full_build and build:
        full_build = f"{build}.{ubr}" if ubr is not None else build

    return {
        "available": True,
        "product_name": optional_text(data.get("product_name"), limit=160),
        "edition": optional_text(data.get("edition"), limit=120),
        "version": optional_text(data.get("version"), limit=40),
        "display_version": optional_text(data.get("display_version"), limit=40),
        "build": build,
        "ubr": ubr,
        "full_build": full_build,
        "architecture": optional_text(data.get("architecture"), limit=40),
        "install_date": optional_text(data.get("install_date"), limit=40),
        "last_boot": optional_text(data.get("last_boot"), limit=40),
        "last_update": {
            "id": optional_text(last_update_raw.get("id"), limit=40),
            "installed_on": optional_text(last_update_raw.get("installed_on"), limit=40),
        },
        "activation": {
            "status_code": integer(activation_raw.get("status_code"), minimum=0, maximum=20),
            "status": status,
            "license_name": optional_text(activation_raw.get("license_name"), limit=180),
            "grace_minutes": integer(activation_raw.get("grace_minutes"), minimum=0, maximum=10_000_000),
        },
    }
