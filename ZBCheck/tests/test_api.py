from __future__ import annotations


def test_report_generation_endpoint(csrf_client, app_instance) -> None:
    response = csrf_client.post("/api/reports/generate", json={})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    report_id = payload["report"]["report_id"]
    assert len(report_id) == 16

    html_path = app_instance.extensions["paths"].reports_dir / report_id / "report.html"
    json_path = app_instance.extensions["paths"].reports_dir / report_id / "report.json"
    assert html_path.is_file()
    assert json_path.is_file()

    view = csrf_client.get(payload["url"])
    assert view.status_code == 200
    assert view.mimetype == "text/html"
    assert "default-src 'none'" in view.headers["Content-Security-Policy"]
    assert b"ZBCheck" in view.data

    summary = csrf_client.get(f"/api/reports/{report_id}/summary")
    assert summary.status_code == 200
    assert summary.get_json()["summary"]["report_id"] == report_id

    listing = csrf_client.get("/api/reports")
    assert listing.status_code == 200
    assert listing.get_json()["reports"][0]["report_id"] == report_id


def test_diagnostics_endpoints_use_the_service(csrf_client) -> None:
    response = csrf_client.get("/api/diagnostics")
    assert response.status_code == 200
    payload = response.get_json()["diagnostics"]
    assert payload["windows"]["edition"] == "Professional"
    assert payload["summary"]["status"] == "ok"

    export = csrf_client.get("/api/diagnostics/export")
    assert export.status_code == 200
    assert export.mimetype == "application/json"
    assert b"ZBCheck" in export.data or b"0.1.0" in export.data


def test_invalid_report_id_is_rejected(csrf_client) -> None:
    response = csrf_client.get("/api/reports/not-a-report/summary")
    assert response.status_code == 404
    assert response.get_json()["error"] == "report_not_found"


def test_share_requires_a_valid_report(csrf_client) -> None:
    response = csrf_client.post("/api/share/start", json={"report_id": "bad"})
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_report_id"


def test_share_status_starts_idle(csrf_client) -> None:
    response = csrf_client.get("/api/share/status")
    assert response.status_code == 200
    assert response.get_json()["share"]["state"] == "idle"


def test_shutdown_sets_the_event(csrf_client, app_instance) -> None:
    event = app_instance.config["SHUTDOWN_EVENT"]
    assert not event.is_set()
    response = csrf_client.post("/api/shutdown", json={})
    assert response.status_code == 200
    assert event.is_set()
