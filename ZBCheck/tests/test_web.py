from __future__ import annotations


def test_pages_render(client) -> None:
    for path in ("/", "/user", "/technician", "/settings"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"ZBCheck" in response.data


def test_missing_page_renders_error_template(client) -> None:
    response = client.get("/page-that-does-not-exist")
    assert response.status_code == 404
    assert b"ZBCheck" in response.data


def test_health_endpoint(client) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["read_only"] is True
    assert payload["version"] == "0.1.0"


def test_non_loopback_host_is_rejected(client) -> None:
    response = client.get("/api/health", headers={"Host": "example.com"})
    assert response.status_code == 403


def test_csrf_is_required_for_state_changing_requests(client) -> None:
    client.get("/")
    response = client.post("/api/preferences", json={"theme": "light"})
    assert response.status_code == 403
    assert response.get_json()["error"] == "csrf_failed"


def test_preferences_are_saved_with_csrf(csrf_client, app_instance) -> None:
    response = csrf_client.post("/api/preferences", json={"theme": "light", "language": "en"})
    assert response.status_code == 200
    assert response.get_json()["preferences"] == {"theme": "light", "language": "en"}
    settings_file = app_instance.extensions["paths"].settings_file
    assert settings_file.exists()
    assert '"theme": "light"' in settings_file.read_text(encoding="utf-8")


def test_security_headers(client) -> None:
    response = client.get("/")
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "worker-src 'self'" in csp
    assert "manifest-src 'self'" in csp
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_manifest_endpoint(client) -> None:
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.mimetype == "application/manifest+json"
    payload = response.get_json()
    assert payload["display"] == "standalone"
    assert payload["start_url"] == "/"
    assert payload["icons"]


def test_service_worker_endpoint(client) -> None:
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.mimetype == "application/javascript"
    assert response.headers["Service-Worker-Allowed"] == "/"


def test_no_activation_ui(client) -> None:
    for path in ("/", "/technician", "/settings"):
        body = client.get(path).get_data(as_text=True)
        assert "Motor MAS" not in body
        assert "MAS engine" not in body
        assert "core/mas" not in body
