"""Minimal, isolated HTTP server that publishes exactly one report HTML page."""

from __future__ import annotations

import logging
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from app.reports.token_manager import TokenManager

LOGGER = logging.getLogger("zbcheck.reports.server")

_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class _ReportHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class ReportServer:
    """Bind a loopback-only server with one immutable report snapshot.

    There is no directory mapping, upload endpoint, JSON endpoint or admin route.
    The bearer token is part of the path and is checked on every request.
    """

    def __init__(self, html: bytes, token_manager: TokenManager, token: str) -> None:
        self._html = bytes(html)
        self._token_manager = token_manager
        self._token = token
        self._server: _ReportHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int | None = None
        self._lock = threading.Lock()

    @property
    def port(self) -> int:
        if self._port is None:
            raise RuntimeError("report server has not been started")
        return self._port

    @property
    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/r/{self._token}/"

    def start(self) -> int:
        with self._lock:
            if self._server is not None:
                return self.port
            owner = self

            class Handler(BaseHTTPRequestHandler):
                server_version = "ZBCheck"
                sys_version = ""
                protocol_version = "HTTP/1.1"

                def log_message(self, fmt, *args):  # noqa: A003 - stdlib signature
                    # Never log request paths: they contain the bearer token.
                    return

                def _not_found(self) -> None:
                    body = b"Not found"
                    self.send_response(HTTPStatus.NOT_FOUND)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(body)

                def _serve_report(self) -> None:
                    body = owner._html
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Content-Security-Policy", _CSP)
                    self.send_header("Cache-Control", "no-store, max-age=0")
                    self.send_header("Pragma", "no-cache")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("X-Frame-Options", "DENY")
                    self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(body)

                def _is_allowed_path(self) -> bool:
                    path = urlsplit(self.path).path
                    token = owner._token
                    return path in {
                        f"/r/{token}",
                        f"/r/{token}/",
                        f"/r/{token}/report.html",
                    }

                def do_GET(self):  # noqa: N802 - stdlib signature
                    if not self._is_allowed_path() or not owner._token_manager.is_valid(owner._token):
                        self._not_found()
                        return
                    self._serve_report()

                def do_HEAD(self):  # noqa: N802 - stdlib signature
                    if not self._is_allowed_path() or not owner._token_manager.is_valid(owner._token):
                        self._not_found()
                        return
                    self._serve_report()

                def do_POST(self):  # noqa: N802 - stdlib signature
                    self._not_found()

                def do_PUT(self):  # noqa: N802 - stdlib signature
                    self._not_found()

                def do_DELETE(self):  # noqa: N802 - stdlib signature
                    self._not_found()

                def do_OPTIONS(self):  # noqa: N802 - stdlib signature
                    self._not_found()

            self._server = _ReportHTTPServer(("127.0.0.1", 0), Handler)
            self._port = int(self._server.server_address[1])
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                name="zbcheck-report-server",
                daemon=True,
            )
            self._thread.start()
            LOGGER.info("Report server listening on 127.0.0.1:%s", self._port)
            return self._port

    def stop(self) -> None:
        with self._lock:
            server = self._server
            thread = self._thread
            self._server = None
            self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=3)
        LOGGER.info("Report server stopped")
