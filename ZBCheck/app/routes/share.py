"""API for temporary report publication."""

from __future__ import annotations

import logging

from flask import Blueprint, current_app, jsonify

from app import current_language
from app.reports.report_data import valid_report_id
from app.reports.share_manager import ShareError
from app.utils.security import json_body

LOGGER = logging.getLogger("zbcheck.routes.share")
bp = Blueprint("share_api", __name__)


def _manager():
    return current_app.extensions["share_manager"]


@bp.post("/api/share/start")
def start_share():
    payload = json_body()
    report_id = str(payload.get("report_id") or "")
    if not valid_report_id(report_id):
        return jsonify({"ok": False, "error": "invalid_report_id"}), 400
    try:
        status = _manager().start(report_id, language=current_language(current_app._get_current_object()))
    except ShareError as exc:
        return jsonify({"ok": False, "error": exc.code}), exc.http_status
    return jsonify({"ok": True, "share": status}), 202


@bp.get("/api/share/status")
def share_status():
    return jsonify({"ok": True, "share": _manager().status()})


@bp.post("/api/share/stop")
def stop_share():
    status = _manager().stop(reason="manual")
    return jsonify({"ok": True, "share": status})
