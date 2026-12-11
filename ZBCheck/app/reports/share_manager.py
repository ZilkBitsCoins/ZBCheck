"""Coordinate a temporary publication of one report."""

from __future__ import annotations

import logging
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.reports.report_server import ReportServer
from app.reports.report_storage import ReportNotFound, ReportStorage
from app.reports.token_manager import TokenManager
from app.reports.tunnel_manager import (
    CloudflaredTunnel,
    TunnelError,
    cloudflared_version,
    find_cloudflared,
)
from app.utils.i18n import Translator

LOGGER = logging.getLogger("zbcheck.share")

_ACTIVE_STATES = {"preparing", "starting_server", "connecting", "active", "stopping"}


class ShareError(RuntimeError):
    def __init__(self, code: str, http_status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status


class ShareManager:
    def __init__(
        self,
        storage: ReportStorage,
        translator: Translator,
        cloudflared_candidates: list[Path],
        *,
        duration_minutes: int = 30,
        startup_timeout: int = 35,
    ) -> None:
        self.storage = storage
        self.translator = translator
        self.cloudflared_candidates = cloudflared_candidates
        self.duration_minutes = max(1, min(30, int(duration_minutes)))
        self.startup_timeout = max(5, min(60, int(startup_timeout)))
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._expiry_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._expiry_thread: threading.Thread | None = None
        self._report_server: ReportServer | None = None
        self._tunnel: CloudflaredTunnel | None = None
        self._token_manager: TokenManager | None = None
        self._token: str | None = None
        self._language = "es"
        self._state: dict[str, Any] = self._base_state("idle", "share.state.idle")

    def _base_state(self, state: str, message_key: str, **extra: Any) -> dict[str, Any]:
        payload = {
            "state": state,
            "message_key": message_key,
            "message": self.translator.translate(message_key, language=self._language),
            "report_id": None,
            "url": None,
            "started_at": None,
            "expires_at": None,
            "remaining_seconds": 0,
            "error_code": None,
        }
        payload.update(extra)
        return payload

    def _translate(self, key: str) -> str:
        return self.translator.translate(key, language=self._language)

    def _set_state(self, state: str, message_key: str, **extra: Any) -> None:
        with self._lock:
            previous = dict(self._state)
            payload = self._base_state(state, message_key, **extra)
            for stable_key in ("report_id", "url", "started_at", "expires_at", "error_code", "remaining_seconds"):
                if stable_key not in extra and previous.get(stable_key) is not None:
                    payload[stable_key] = previous.get(stable_key)
            self._state = payload

    def _public_status_locked(self) -> dict[str, Any]:
        state = dict(self._state)
        expires_epoch = state.pop("_expires_epoch", None)
        if state.get("state") == "active" and expires_epoch:
            try:
                remaining = max(0, int(float(expires_epoch) - time.time()))
            except (TypeError, ValueError):
                remaining = 0
            state["remaining_seconds"] = remaining
        return state

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._public_status_locked()

    def start(self, report_id: str, language: str = "es") -> dict[str, Any]:
        with self._lock:
            if self._state.get("state") in _ACTIVE_STATES:
                raise ShareError("already_active", 409)
            try:
                self.storage.read_html(report_id)
            except ReportNotFound as exc:
                raise ShareError("report_not_found", 404) from exc

            self._language = language if language in {"es", "en"} else "es"
            self._stop_event.clear()
            self._expiry_event.clear()
            self._state = self._base_state(
                "preparing",
                "share.state.preparing",
                report_id=report_id,
                started_at=time.time(),
            )
            self._thread = threading.Thread(
                target=self._run_start,
                args=(report_id,),
                name="zbcheck-share-start",
                daemon=True,
            )
            self._thread.start()
            return self._public_status_locked()

    def _run_start(self, report_id: str) -> None:
        server: ReportServer | None = None
        tunnel: CloudflaredTunnel | None = None
        token_manager: TokenManager | None = None
        token: str | None = None
        try:
            self.storage.read_html(report_id)  # immutable snapshot source validated
            if self._stop_event.is_set():
                self._finish_stopped()
                return

            with self._lock:
                self._set_state("starting_server", "share.state.starting_server")
            token_manager = TokenManager()
            token, _ = token_manager.issue(self.duration_minutes * 60 + 300)
            server = ReportServer(self.storage.read_html(report_id), token_manager, token)
            local_port = server.start()
            with self._lock:
                self._report_server = server
                self._token_manager = token_manager
                self._token = token

            if self._stop_event.is_set():
                self._cleanup(server, tunnel, token_manager, token)
                self._finish_stopped()
                return

            with self._lock:
                self._set_state("connecting", "share.state.connecting")

            executable = find_cloudflared(self.cloudflared_candidates)
            if executable is None:
                raise TunnelError("cloudflared_not_found")
            tunnel = CloudflaredTunnel(
                executable,
                local_port,
                startup_timeout=self.startup_timeout,
            )
            with self._lock:
                self._tunnel = tunnel
            public_url = tunnel.start()

            if self._stop_event.is_set():
                self._cleanup(server, tunnel, token_manager, token)
                self._finish_stopped()
                return

            started_at = time.time()
            expires_epoch = started_at + self.duration_minutes * 60
            expires_at = datetime.fromtimestamp(expires_epoch, tz=timezone.utc).isoformat().replace("+00:00", "Z")
            report_url = f"{public_url.rstrip('/')}/r/{token}/"
            with self._lock:
                self._state = self._base_state(
                    "active",
                    "share.state.active",
                    report_id=report_id,
                    url=report_url,
                    started_at=started_at,
                    expires_at=expires_at,
                    remaining_seconds=self.duration_minutes * 60,
                )
                self._state["_expires_epoch"] = expires_epoch
                self._report_server = server
                self._tunnel = tunnel
                self._token_manager = token_manager
                self._token = token
            LOGGER.info("Report publication is active for report %s", report_id)
            self._start_expiry_timer(self.duration_minutes * 60)
        except TunnelError as exc:
            LOGGER.warning("Publication failed: %s", exc.code)
            self._cleanup(server, tunnel, token_manager, token)
            if self._stop_event.is_set():
                self._finish_stopped()
            else:
                self._finish_error(exc.code)
        except (ReportNotFound, OSError) as exc:
            LOGGER.warning("Publication could not read the report: %s", type(exc).__name__)
            self._cleanup(server, tunnel, token_manager, token)
            self._finish_error("report_unavailable")
        except Exception as exc:  # defensive: never leak a traceback to the UI
            LOGGER.exception("Unexpected publication failure (%s)", type(exc).__name__)
            self._cleanup(server, tunnel, token_manager, token)
            self._finish_error("publication_failed")

    def _start_expiry_timer(self, seconds: int) -> None:
        self._expiry_event.clear()

        def expire() -> None:
            if not self._expiry_event.wait(max(1, seconds)):
                self.stop(reason="expired")

        self._expiry_thread = threading.Thread(
            target=expire,
            name="zbcheck-share-expiry",
            daemon=True,
        )
        self._expiry_thread.start()

    def _cleanup(
        self,
        server: ReportServer | None,
        tunnel: CloudflaredTunnel | None,
        token_manager: TokenManager | None,
        token: str | None,
    ) -> None:
        if tunnel is not None:
            try:
                tunnel.stop()
            except Exception:
                LOGGER.warning("Could not stop the tunnel cleanly")
        if token_manager is not None and token is not None:
            token_manager.revoke(token)
        if server is not None:
            try:
                server.stop()
            except Exception:
                LOGGER.warning("Could not stop the report server cleanly")

    def _finish_error(self, code: str) -> None:
        mapping = {
            "cloudflared_not_found": "share.error.cloudflared_missing",
            "cloudflared_start_failed": "share.error.cloudflared_start",
            "cloudflared_exited": "share.error.cloudflared_exited",
            "tunnel_timeout": "share.error.tunnel_timeout",
            "report_unavailable": "share.error.report_unavailable",
            "publication_failed": "share.error.generic",
        }
        message_key = mapping.get(code, "share.error.generic")
        with self._lock:
            if self._stop_event.is_set():
                self._state = self._base_state("stopped", "share.state.stopped")
                return
            self._state = self._base_state(
                "error",
                message_key,
                report_id=self._state.get("report_id"),
                error_code=code,
            )
            self._report_server = None
            self._tunnel = None
            self._token_manager = None
            self._token = None

    def _finish_stopped(self) -> None:
        with self._lock:
            self._state = self._base_state(
                "stopped",
                "share.state.stopped",
                report_id=self._state.get("report_id"),
            )
            self._report_server = None
            self._tunnel = None
            self._token_manager = None
            self._token = None

    def stop(self, reason: str = "manual") -> dict[str, Any]:
        with self._lock:
            current = self._state.get("state")
            if current in {"idle", "stopped"}:
                return self._public_status_locked()
            if current == "error":
                return self._public_status_locked()
            self._stop_event.set()
            self._expiry_event.set()
            message_key = "share.state.expired" if reason == "expired" else "share.state.stopped"
            self._state = self._base_state(
                "stopped",
                message_key,
                report_id=self._state.get("report_id"),
            )
            server = self._report_server
            tunnel = self._tunnel
            token_manager = self._token_manager
            token = self._token
            self._report_server = None
            self._tunnel = None
            self._token_manager = None
            self._token = None
            status = self._public_status_locked()
        self._cleanup(server, tunnel, token_manager, token)
        LOGGER.info("Report publication stopped (%s)", reason)
        return status

    def shutdown(self) -> None:
        try:
            self.stop(reason="shutdown")
        except Exception:
            LOGGER.exception("Could not stop publication during shutdown")

    def cloudflared_status(self) -> dict[str, Any]:
        executable = find_cloudflared(self.cloudflared_candidates)
        if executable is None:
            return {"available": False, "version": None, "location": None}
        return {
            "available": True,
            "version": cloudflared_version(executable),
            "location": "bundled" if getattr(sys, "frozen", False) else executable.name,
        }
