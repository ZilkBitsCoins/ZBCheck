"""Application factory for ZBCheck."""

from __future__ import annotations

import logging
import secrets
import threading
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session

from app.reports.report_generator import ReportGenerator
from app.reports.report_storage import ReportStorage
from app.reports.share_manager import ShareManager
from app.services.diagnostics_service import DiagnosticsCollector, DiagnosticsService
from app.services.powershell_runner import PowerShellRunner
from app.utils.i18n import Translator, choose_language, init_i18n
from app.utils.logger import configure_logging
from app.utils.paths import AppPaths
from app.utils.security import init_security
from app.utils.settings_store import load_settings

APP_VERSION = "0.1.0"


def create_app(test_config: dict | None = None) -> Flask:
    project_root = Path(__file__).resolve().parents[1]
    paths = AppPaths.create(project_root=project_root)
    app = Flask(
        __name__,
        template_folder=str(paths.templates_dir),
        static_folder=str(paths.static_dir),
    )
    app.config.from_mapping(
        APP_NAME="ZBCheck",
        APP_VERSION=APP_VERSION,
        SECRET_KEY=secrets.token_hex(32),
        TESTING=False,
        MAX_CONTENT_LENGTH=64 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=False,
        SHARE_MAX_MINUTES=30,
        SHUTDOWN_EVENT=threading.Event(),
    )
    if test_config:
        app.config.update(test_config)

    if app.config.get("RESOURCE_ROOT") or app.config.get("DATA_ROOT"):
        paths = AppPaths.create(
            project_root=project_root,
            resource_root=Path(app.config["RESOURCE_ROOT"]) if app.config.get("RESOURCE_ROOT") else None,
            data_root=Path(app.config["DATA_ROOT"]) if app.config.get("DATA_ROOT") else None,
        )
    paths.ensure_writable_dirs()

    configure_logging(paths.logs_dir, debug=bool(app.config.get("DEBUG")))
    LOGGER = logging.getLogger("zbcheck")
    app.logger.setLevel(logging.DEBUG if app.config.get("DEBUG") else logging.INFO)

    settings = load_settings(paths.bundled_settings_file, paths.settings_file)
    app.config["SETTINGS"] = settings
    app.config["SHARE_DURATION_MINUTES"] = max(
        5, min(30, int(settings.get("share_duration_minutes", 30)))
    )
    app.config["DIAGNOSTICS_CACHE_SECONDS"] = int(settings.get("diagnostics_cache_seconds", 90))

    translator = Translator(paths.languages_dir, settings.get("language", "es"))
    init_i18n(app, translator)
    init_security(app)

    runner = PowerShellRunner(paths.powershell_dir, timeout_seconds=75)
    collector = DiagnosticsCollector(runner)
    diagnostics_service = DiagnosticsService(
        collector,
        translator,
        app_version=APP_VERSION,
        cache_seconds=app.config["DIAGNOSTICS_CACHE_SECONDS"],
    )
    storage = ReportStorage(paths.reports_dir)
    generator = ReportGenerator(paths.resource_root / "app" / "reports" / "templates", translator)
    share_manager = ShareManager(
        storage,
        translator,
        paths.cloudflared_candidates,
        duration_minutes=app.config["SHARE_DURATION_MINUTES"],
    )

    app.extensions["paths"] = paths
    app.extensions["translator"] = translator
    app.extensions["diagnostics_service"] = diagnostics_service
    app.extensions["report_storage"] = storage
    app.extensions["report_generator"] = generator
    app.extensions["share_manager"] = share_manager
    app.config["APP_PATHS"] = paths

    @app.context_processor
    def inject_app_context():
        current_theme = session.get("theme", app.config["SETTINGS"].get("theme", "dark"))
        if current_theme not in {"light", "dark"}:
            current_theme = "dark"
        return {
            "app_version": APP_VERSION,
            "app_theme": current_theme,
            "share_duration_minutes": app.config["SHARE_DURATION_MINUTES"],
            "data_root": str(paths.data_root),
            "reports_root": str(paths.reports_dir),
            "project_root": str(paths.project_root),
        }

    from app.routes.diagnostics import bp as diagnostics_bp
    from app.routes.main import bp as main_bp
    from app.routes.settings import bp as settings_bp
    from app.routes.share import bp as share_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(diagnostics_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(share_bp)

    @app.errorhandler(400)
    def bad_request(error):
        if request.path.startswith("/api/") or request.path.startswith("/reports/"):
            return jsonify({"ok": False, "error": "bad_request"}), 400
        return render_template("error.html", code=400, message=None), 400

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/") or request.path.startswith("/reports/"):
            return jsonify({"ok": False, "error": "not_found"}), 404
        return render_template("error.html", code=404, message=None), 404

    @app.errorhandler(403)
    def forbidden(error):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "forbidden"}), 403
        return render_template("error.html", code=403, message=None), 403

    @app.errorhandler(413)
    def too_large(error):
        return jsonify({"ok": False, "error": "payload_too_large"}), 413

    @app.errorhandler(500)
    def internal_error(error):
        LOGGER.exception("Unhandled application error")
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "internal_error"}), 500
        return render_template("error.html", code=500, message=None), 500

    LOGGER.info("ZBCheck %s initialised (data root: %s)", APP_VERSION, paths.data_root)
    return app


def current_language(app: Flask) -> str:
    translator: Translator = app.extensions["translator"]
    return choose_language(translator, app.config["SETTINGS"].get("language", "es"))
