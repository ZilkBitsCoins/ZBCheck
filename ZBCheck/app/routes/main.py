"""Main pages and local service endpoints."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request, send_from_directory

from app.services.system_info import cpu_count, quick_summary
from app.utils.sanitize import text

LOGGER = logging.getLogger("zbcheck.routes.main")
bp = Blueprint("main", __name__)

_LOG_TAIL_LIMIT = 320
_TOKEN_PATTERNS = (
    (re.compile(r"(https://[a-z0-9-]+\.trycloudflare\.com/r/)[A-Za-z0-9_-]+"), r"\1<redacted>"),
    (re.compile(r"(/r/)[A-Za-z0-9_-]{20,}"), r"\1<redacted>"),
    (re.compile(r"\b(?:[A-Z0-9]{5}-){4}[A-Z0-9]{5}\b", re.IGNORECASE), "<product-key-redacted>"),
)


@bp.get("/")
def index():
    return render_template("index.html", active_page="dashboard")


@bp.get("/user")
def user_mode():
    return render_template("user_mode.html", active_page="user")


@bp.get("/technician")
def technician_mode():
    return render_template("technician_mode.html", active_page="technician")


@bp.get("/manifest.webmanifest")
def web_manifest():
    response = send_from_directory(
        current_app.static_folder,
        "manifest.webmanifest",
        mimetype="application/manifest+json",
    )
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.get("/sw.js")
def service_worker():
    response = send_from_directory(
        current_app.static_folder,
        "sw.js",
        mimetype="application/javascript",
    )
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.get("/api/health")
def health():
    return jsonify(
        {
            "ok": True,
            "app": current_app.config["APP_NAME"],
            "version": current_app.config["APP_VERSION"],
            "status": "ok",
            "read_only": True,
        }
    )


@bp.get("/api/system/summary")
def system_summary():
    summary = quick_summary()
    summary["cpu_count"] = cpu_count()
    summary["server"] = "online"
    summary["version"] = current_app.config["APP_VERSION"]
    return jsonify({"ok": True, "summary": summary})


@bp.get("/api/logs")
def recent_logs():
    paths = current_app.extensions["paths"]
    try:
        with paths.log_file.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            start = max(0, size - 64 * 1024)
            handle.seek(start)
            raw = handle.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return jsonify({"ok": True, "content": ""})
    except OSError:
        LOGGER.warning("Could not read the local log file")
        return jsonify({"ok": False, "error": "log_unavailable"}), 500

    lines = raw.splitlines()[-_LOG_TAIL_LIMIT:]
    safe_lines = []
    for line in lines:
        cleaned = text(line, limit=1000)
        for pattern, replacement in _TOKEN_PATTERNS:
            cleaned = pattern.sub(replacement, cleaned)
        safe_lines.append(cleaned)
    return jsonify({"ok": True, "content": "\n".join(safe_lines)})


@bp.post("/api/shutdown")
def shutdown():
    event = current_app.config.get("SHUTDOWN_EVENT")
    if event is None:
        return jsonify({"ok": False, "error": "shutdown_unavailable"}), 503
    event.set()
    LOGGER.info("Shutdown requested from the local interface")
    return jsonify({"ok": True, "message": "shutting_down"})
