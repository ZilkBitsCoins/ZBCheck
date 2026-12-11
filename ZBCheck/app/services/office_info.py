"""Normalise read-only Office detection and licensing information."""

from __future__ import annotations

from typing import Any

from app.utils.sanitize import boolean, optional_text, safe_list, text

_LICENSE_STATUSES = {"licensed", "unlicensed", "grace", "non_genuine", "notification", "unknown"}


def normalize(raw: Any) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    available = boolean(data.get("available"), default=False) is True
    products = []
    for item in safe_list(data.get("products"), maximum=20):
        value = optional_text(item, limit=120)
        if value and value not in products:
            products.append(value)

    licenses = []
    for item in safe_list(data.get("licenses"), maximum=20):
        if not isinstance(item, dict):
            continue
        licenses.append(
            {
                "name": optional_text(item.get("name"), limit=160),
                "status": text(item.get("status"), limit=40, default="unknown")
                if text(item.get("status"), limit=40, default="unknown") in _LICENSE_STATUSES
                else "unknown",
                "description": optional_text(item.get("description"), limit=220),
            }
        )

    licensing_status = text(data.get("licensing_status"), limit=40, default="unknown")
    if licensing_status not in _LICENSE_STATUSES:
        licensing_status = "unknown"

    update_channel = optional_text(data.get("update_channel"), limit=100)
    if update_channel and (
        "://" in update_channel or "/" in update_channel or "\\" in update_channel
    ):
        # Never publish a registry/CDN URL from the Office configuration.
        update_channel = None

    return {
        "available": available,
        "products": products,
        "version": optional_text(data.get("version"), limit=40),
        "architecture": optional_text(data.get("architecture"), limit=40),
        "update_channel": update_channel,
        "culture": optional_text(data.get("culture"), limit=20),
        "licensing_status": licensing_status,
        "licenses": licenses,
        "source": optional_text(data.get("source"), limit=60),
    }
