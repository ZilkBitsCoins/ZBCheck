"""Atomic local storage for generated reports."""

from __future__ import annotations

import json
import logging
import secrets
from pathlib import Path
from typing import Any

from app.reports.report_data import valid_report_id
from app.utils.sanitize import human_bytes

LOGGER = logging.getLogger("zbcheck.reports.storage")


class ReportNotFound(FileNotFoundError):
    pass


class ReportStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def new_id(self) -> str:
        return secrets.token_hex(8)

    def _directory(self, report_id: str) -> Path:
        if not valid_report_id(report_id):
            raise ReportNotFound("invalid report id")
        directory = (self.root / report_id).resolve()
        if directory.parent != self.root:
            raise ReportNotFound("invalid report path")
        if not directory.is_dir():
            raise ReportNotFound(report_id)
        return directory

    def _atomic_write(self, path: Path, data: bytes) -> None:
        temporary = path.with_name(path.name + ".tmp")
        with temporary.open("wb") as handle:
            handle.write(data)
            handle.flush()
        temporary.replace(path)

    def create(self, report: dict[str, Any], html: str) -> dict[str, Any]:
        report_id = str(report.get("report_id", ""))
        if not valid_report_id(report_id):
            raise ValueError("invalid report id")
        directory = self.root / report_id
        directory.mkdir(parents=True, exist_ok=False)
        json_bytes = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
        self._atomic_write(directory / "report.json", json_bytes)
        self._atomic_write(directory / "report.html", html.encode("utf-8"))
        metadata = {
            "report_id": report_id,
            "created_at": report.get("generated_at"),
            "app_version": report.get("app_version"),
            "language": report.get("language"),
            "status": report.get("summary", {}).get("status"),
            "status_label": report.get("summary", {}).get("status_label"),
            "total_checks": report.get("summary", {}).get("total_checks"),
            "warnings": report.get("summary", {}).get("warnings"),
            "errors": report.get("summary", {}).get("errors"),
        }
        self._atomic_write(
            directory / "meta.json",
            json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        LOGGER.info("Stored report %s", report_id)
        return metadata

    def read_json(self, report_id: str) -> dict[str, Any]:
        path = self._directory(report_id) / "report.json"
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise ReportNotFound(report_id) from exc
        if not isinstance(payload, dict):
            raise ReportNotFound(report_id)
        return payload

    def read_html(self, report_id: str) -> bytes:
        path = self._directory(report_id) / "report.html"
        try:
            return path.read_bytes()
        except OSError as exc:
            raise ReportNotFound(report_id) from exc

    def read_metadata(self, report_id: str) -> dict[str, Any]:
        path = self._directory(report_id) / "meta.json"
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError):
            report = self.read_json(report_id)
            return {
                "report_id": report_id,
                "created_at": report.get("generated_at"),
                "app_version": report.get("app_version"),
                "language": report.get("language"),
                "status": report.get("summary", {}).get("status"),
                "status_label": report.get("summary", {}).get("status_label"),
                "total_checks": report.get("summary", {}).get("total_checks"),
                "warnings": report.get("summary", {}).get("warnings"),
                "errors": report.get("summary", {}).get("errors"),
            }
        return payload if isinstance(payload, dict) else {}

    def list_reports(self, limit: int = 25) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for directory in self.root.iterdir():
            if not directory.is_dir() or not valid_report_id(directory.name):
                continue
            try:
                entries.append(self.read_metadata(directory.name))
            except (ReportNotFound, OSError):
                continue
        entries.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return entries[: max(1, min(100, limit))]

    def html_path(self, report_id: str) -> Path:
        return self._directory(report_id) / "report.html"

    def public_summary(self, report_id: str) -> dict[str, Any]:
        report = self.read_json(report_id)
        windows = report.get("windows", {}) if isinstance(report.get("windows"), dict) else {}
        office = report.get("office", {}) if isinstance(report.get("office"), dict) else {}
        hardware = report.get("hardware", {}) if isinstance(report.get("hardware"), dict) else {}
        memory = hardware.get("memory", {}) if isinstance(hardware.get("memory"), dict) else {}
        cpu = hardware.get("cpu", {}) if isinstance(hardware.get("cpu"), dict) else {}
        summary = report.get("summary", {}) if isinstance(report.get("summary"), dict) else {}
        return {
            "report_id": report_id,
            "generated_at": report.get("generated_at"),
            "language": report.get("language"),
            "status": summary.get("status"),
            "status_label": summary.get("status_label"),
            "total_checks": summary.get("total_checks", 0),
            "warnings": summary.get("warnings", 0),
            "errors": summary.get("errors", 0),
            "windows": {
                "edition": windows.get("edition") or windows.get("product_name"),
                "version": windows.get("display_version") or windows.get("version"),
                "build": windows.get("full_build"),
            },
            "office": {
                "available": office.get("available", False),
                "products": (
                    office.get("products", [])[:5]
                    if isinstance(office.get("products"), list)
                    else []
                ),
            },
            "hardware": {
                "cpu": cpu.get("name"),
                "memory": human_bytes(memory.get("total_bytes")),
            },
            "privacy": report.get("privacy", {}),
        }
