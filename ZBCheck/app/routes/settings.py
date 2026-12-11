"""Settings page and language/theme preferences."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, make_response, render_template, session

from app.utils.security import json_body
from app.utils.settings_store import ALLOWED_LANGUAGES, ALLOWED_THEMES, save_runtime_settings

bp = Blueprint("settings_page", __name__)


@bp.get("/settings")
def settings():
    return render_template("settings.html", active_page="settings")


@bp.post("/api/preferences")
def save_preferences():
    payload = json_body()
    updates: dict = {}
    if "language" in payload:
        language = str(payload.get("language") or "")
        if language not in ALLOWED_LANGUAGES:
            return jsonify({"ok": False, "error": "invalid_language"}), 400
        updates["language"] = language
        session["language"] = language
    if "theme" in payload:
        theme = str(payload.get("theme") or "")
        if theme not in ALLOWED_THEMES:
            return jsonify({"ok": False, "error": "invalid_theme"}), 400
        updates["theme"] = theme
        session["theme"] = theme
    if not updates:
        return jsonify({"ok": False, "error": "no_valid_preferences"}), 400

    merged = dict(current_app.config["SETTINGS"])
    merged.update(updates)
    paths = current_app.extensions["paths"]
    try:
        saved = save_runtime_settings(paths.settings_file, merged)
    except OSError:
        return jsonify({"ok": False, "error": "settings_write_failed"}), 500
    current_app.config["SETTINGS"] = saved

    response = make_response(jsonify({"ok": True, "preferences": updates}))
    if "language" in updates:
        response.set_cookie(
            "mas_fork_language",
            updates["language"],
            max_age=365 * 24 * 60 * 60,
            path="/",
            httponly=True,
            samesite="Strict",
            secure=False,
        )
    return response


@bp.get("/api/cloudflared/status")
def cloudflared_status():
    manager = current_app.extensions["share_manager"]
    return jsonify({"ok": True, "status": manager.cloudflared_status()})
