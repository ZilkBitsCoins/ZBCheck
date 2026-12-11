"""Local-only web application hardening.

ZBCheck is not a public web service.  The main Flask process binds to 127.0.0.1
and every state-changing request additionally requires a session CSRF token.
The public report server is a completely separate process/class and has its own
bearer-token check.
"""

from __future__ import annotations

import hmac
import ipaddress
import secrets
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, session

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def _is_local_host(host_header: str) -> bool:
    """Accept only loopback hostnames, never arbitrary DNS rebinding names."""
    if not host_header:
        return False
    host = host_header.strip().lower()
    if host.startswith("["):
        closing = host.find("]")
        if closing == -1:
            return False
        hostname = host[1:closing]
        remainder = host[closing + 1 :]
        if remainder and not remainder.startswith(":"):
            return False
    else:
        hostname = host.split(":", 1)[0]
    if hostname in _LOCAL_HOSTS:
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def init_security(app: Flask) -> None:
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Strict")
    app.config.setdefault("SESSION_COOKIE_SECURE", False)
    app.config.setdefault("MAX_CONTENT_LENGTH", 64 * 1024)

    @app.before_request
    def enforce_local_and_csrf():
        if not _is_local_host(request.host):
            abort(403)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if origin:
                parsed = urlsplit(origin)
                if parsed.scheme not in {"http", "https"} or parsed.netloc != request.host:
                    abort(403)
            expected = session.get("csrf_token")
            provided = request.headers.get("X-CSRF-Token", "")
            if not expected or not provided or not hmac.compare_digest(expected, provided):
                return jsonify({"ok": False, "error": "csrf_failed"}), 403
        return None

    @app.after_request
    def security_headers(response):
        if "Content-Security-Policy" not in response.headers:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self'; "
                "img-src 'self' data:; "
                "font-src 'self'; "
                "connect-src 'self'; "
                "worker-src 'self'; "
                "manifest-src 'self'; "
                "frame-ancestors 'none'; "
                "base-uri 'none'; "
                "form-action 'self'"
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), usb=()"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.jinja_env.globals["csrf_token"] = csrf_token


def json_body() -> dict:
    """Read a small JSON object; reject malformed or oversized payloads."""
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        abort(400)
    return payload
