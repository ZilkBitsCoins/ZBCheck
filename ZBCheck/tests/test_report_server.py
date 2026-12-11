from __future__ import annotations

import urllib.error
import urllib.request

from app.reports.report_server import ReportServer
from app.reports.token_manager import TokenManager
from app.reports.tunnel_manager import _TUNNEL_URL, find_cloudflared


def _fetch(url: str) -> tuple[int, bytes, dict]:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read(), dict(error.headers)


def test_report_server_requires_the_token() -> None:
    manager = TokenManager()
    token, _ = manager.issue(60)
    server = ReportServer(b"<html><body>report</body></html>", manager, token)
    server.start()
    try:
        status, body, headers = _fetch(server.local_url)
        assert status == 200
        assert body == b"<html><body>report</body></html>"
        assert "default-src 'none'" in headers["Content-Security-Policy"]
        assert headers["Cache-Control"].startswith("no-store")

        status, _, _ = _fetch(f"http://127.0.0.1:{server.port}/r/wrong-token/")
        assert status == 404

        manager.revoke(token)
        status, _, _ = _fetch(server.local_url)
        assert status == 404
    finally:
        server.stop()


def test_report_server_rejects_writes() -> None:
    manager = TokenManager()
    token, _ = manager.issue(60)
    server = ReportServer(b"<html></html>", manager, token)
    server.start()
    try:
        request = urllib.request.Request(server.local_url, data=b"x", method="POST")
        try:
            urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as error:
            assert error.code == 404
        else:
            raise AssertionError("POST must not be accepted")
    finally:
        server.stop()


def test_token_manager_rejects_unknown_and_revoked_tokens() -> None:
    manager = TokenManager()
    assert not manager.is_valid("x" * 40)
    token, _ = manager.issue(60)
    assert manager.is_valid(token)
    manager.revoke(token)
    assert not manager.is_valid(token)


def test_missing_cloudflared_is_reported(tmp_path) -> None:
    assert find_cloudflared([tmp_path / "missing.exe"]) is None


def test_only_quick_tunnel_urls_are_accepted() -> None:
    line = "INF |  https://random-words-123.trycloudflare.com  |"
    match = _TUNNEL_URL.search(line)
    assert match is not None
    assert match.group(0) == "https://random-words-123.trycloudflare.com"
    assert _TUNNEL_URL.search("https://example.com") is None
    assert _TUNNEL_URL.search("https://trycloudflare.com.evil.example") is None
    assert _TUNNEL_URL.search("http://random.trycloudflare.com") is None
