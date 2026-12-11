"""Cryptographically strong, non-sequential report access tokens."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time


class TokenManager:
    """Keep only SHA-256 digests of issued bearer tokens in memory."""

    def __init__(self) -> None:
        self._digests: dict[bytes, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _digest(token: str) -> bytes:
        return hashlib.sha256(token.encode("utf-8")).digest()

    def issue(self, ttl_seconds: int) -> tuple[str, float]:
        token = secrets.token_urlsafe(32)
        expires_at = time.time() + max(1, int(ttl_seconds))
        digest = self._digest(token)
        with self._lock:
            self._digests[digest] = expires_at
        return token, expires_at

    def is_valid(self, token: str) -> bool:
        if not token or len(token) < 32 or len(token) > 128:
            return False
        candidate = self._digest(token)
        now = time.time()
        matched = False
        expired: list[bytes] = []
        with self._lock:
            for stored, expires_at in self._digests.items():
                if hmac.compare_digest(stored, candidate):
                    matched = expires_at >= now
                if expires_at < now:
                    expired.append(stored)
            for stored in expired:
                self._digests.pop(stored, None)
        return matched

    def revoke(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            self._digests.pop(self._digest(token), None)

    def clear(self) -> None:
        with self._lock:
            self._digests.clear()
