"""Read-only diagnostic APIs and report lifecycle."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request, send_file, url_for

from app import current_language
from app.reports.report_data import build_report, valid_report_id
from app.reports.report_storage import ReportNotFound
from app.utils.security import json_body

LOGGER = logging.getLogger("zbcheck.routes.diagnostics")
bp = Blueprint("diagnostics_api", __name__)

_REPORT_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def _service():
    return current_app.extensions["diagnostics_service"]


def _language() -> str:
    return current_language(current_app._get_current_object())


@bp.get("/api/diagnostics")
def diagnostics():
    force = request.args.get("refresh", "0") in {"1", "true", "yes"}
    result = _service().collect(language=_language(), force=force)
    return jsonify({"ok": True, "diagnostics": result})


@bp.get("/api/diagnostics/export")
def export_diagnostics():
    force = request.args.get("refresh", "0") in {"1", "true", "yes"}
    result = _service().collect(language=_language(), force=force)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    timestamp = str(result.get("generated_at") or "diagnostic").replace(":", "-")
    response = Response(payload, mimetype="application/json")
    response.headers["Content-Disposition"] = f'attachment; filename="zbcheck-diagnostic-{timestamp}.json"'
    return response


@bp.post("/api/reports/generate")
def generate_report():
    language = _language()
    diagnostic_data = _service().collect(language=language, force=True)
    storage = current_app.extensions["report_storage"]
    generator = current_app.extensions["report_generator"]
    translator = current_app.extensions["translator"]
    settings = current_app.config["SETTINGS"]
    if not settings.get("show_advanced_details", True):
        diagnostic_data["services"] = []
        diagnostic_data["diagnostics"]["event_errors"] = []
    report = None
    report_id = ""
    for _ in range(3):
        report_id = storage.new_id()
        try:
            report = build_report(
                diagnostic_data,
                report_id=report_id,
                translator=translator,
                language=language,
            )
            html = generator.render(report)
            metadata = storage.create(report, html)
            break
        except FileExistsError:
            report = None
            continue
    if report is None:
        LOGGER.error("Could not allocate a report directory")
        return jsonify({"ok": False, "error": "report_storage_failed"}), 500

    return jsonify(
        {
            "ok": True,
            "report": metadata,
            "url": url_for("diagnostics_api.view_report", report_id=report_id),
            "download_url": url_for("diagnostics_api.download_report", report_id=report_id),
        }
    )


@bp.get("/api/reports")
def list_reports():
    storage = current_app.extensions["report_storage"]
    return jsonify({"ok": True, "reports": storage.list_reports(limit=25)})


def _report_for_request(report_id: str) -> Path:
    if not valid_report_id(report_id):
        raise ReportNotFound(report_id)
    storage = current_app.extensions["report_storage"]
    return storage.html_path(report_id)


@bp.get("/reports/<report_id>/view")
def view_report(report_id: str):
    try:
        path = _report_for_request(report_id)
    except ReportNotFound:
        return jsonify({"ok": False, "error": "report_not_found"}), 404
    response = send_file(
        path,
        mimetype="text/html",
        as_attachment=False,
        download_name=f"ZBCheck-{report_id}.html",
        max_age=0,
    )
    response.headers["Content-Security-Policy"] = _REPORT_CSP
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@bp.get("/reports/<report_id>/download")
def download_report(report_id: str):
    try:
        path = _report_for_request(report_id)
    except ReportNotFound:
        return jsonify({"ok": False, "error": "report_not_found"}), 404
    response = send_file(
        path,
        mimetype="text/html",
        as_attachment=True,
        download_name=f"ZBCheck-{report_id}.html",
        max_age=0,
    )
    response.headers["Content-Security-Policy"] = _REPORT_CSP
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@bp.get("/api/reports/<report_id>/summary")
def report_summary(report_id: str):
    storage = current_app.extensions["report_storage"]
    try:
        summary = storage.public_summary(report_id)
    except ReportNotFound:
        return jsonify({"ok": False, "error": "report_not_found"}), 404
    return jsonify({"ok": True, "summary": summary})
