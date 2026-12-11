from __future__ import annotations

import json

from app.reports.report_data import build_report, valid_report_id
from app.reports.report_generator import ReportGenerator
from app.reports.report_storage import ReportNotFound, ReportStorage
from app.utils.i18n import Translator
from tests.conftest import PROJECT_ROOT, sample_diagnostics


def _translator() -> Translator:
    return Translator(PROJECT_ROOT / "config" / "languages", "es")


def _generator(translator: Translator) -> ReportGenerator:
    return ReportGenerator(PROJECT_ROOT / "app" / "reports" / "templates", translator)


def test_report_ids_are_strict() -> None:
    assert valid_report_id("0123456789abcdef")
    assert not valid_report_id("../0123456789abcdef")
    assert not valid_report_id("0123456789ABCDEF")
    assert not valid_report_id("short")


def test_build_report_keeps_expected_structure() -> None:
    translator = _translator()
    report = build_report(sample_diagnostics(), report_id="0123456789abcdef", translator=translator, language="es")
    assert report["report_id"] == "0123456789abcdef"
    assert report["summary"]["status"] == "ok"
    assert report["summary"]["total_checks"] == 2
    assert report["windows"]["available"] is True
    assert report["office"]["licensing_status"] == "licensed"
    assert len(report["privacy"]["excluded"]) == 6


def test_generated_html_is_self_contained_and_escaped() -> None:
    translator = _translator()
    payload = sample_diagnostics()
    payload["windows"]["edition"] = "<script>alert('x')</script>"
    report = build_report(payload, report_id="0123456789abcdef", translator=translator, language="es")
    html = _generator(translator).render(report)
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html
    assert "https://" not in html
    assert "http://" not in html
    assert "<style>" in html
    assert "report.html" not in html


def test_office_cdn_urls_are_never_published() -> None:
    from app.services.office_info import normalize

    normalized = normalize(
        {
            "available": True,
            "update_channel": "http://officecdn.microsoft.com/pr/492350f6-3a01-4f97-b9c0-c7c6ddf67d60",
        }
    )
    assert normalized["update_channel"] is None
    assert normalize({"available": True, "update_channel": "Current Channel"})["update_channel"] == "Current Channel"


def test_storage_round_trip_and_public_summary(tmp_path) -> None:
    translator = _translator()
    storage = ReportStorage(tmp_path / "reports")
    report = build_report(sample_diagnostics(), report_id="0123456789abcdef", translator=translator, language="es")
    html = _generator(translator).render(report)
    metadata = storage.create(report, html)

    assert metadata["report_id"] == "0123456789abcdef"
    assert storage.read_json("0123456789abcdef")["report_id"] == "0123456789abcdef"
    assert b"<html" in storage.read_html("0123456789abcdef")
    assert storage.html_path("0123456789abcdef").is_file()

    summary = storage.public_summary("0123456789abcdef")
    assert summary["report_id"] == "0123456789abcdef"
    assert summary["windows"]["edition"] == "Professional"
    assert summary["hardware"]["cpu"] == "Example CPU"

    listing = storage.list_reports()
    assert [entry["report_id"] for entry in listing] == ["0123456789abcdef"]

    assert json.dumps(storage.read_json("0123456789abcdef"))


def test_storage_rejects_traversal(tmp_path) -> None:
    storage = ReportStorage(tmp_path / "reports")
    for value in ("../../etc", "..", "0123456789abcdef/../other"):
        try:
            storage.read_json(value)
        except ReportNotFound:
            continue
        raise AssertionError(f"expected ReportNotFound for {value}")
