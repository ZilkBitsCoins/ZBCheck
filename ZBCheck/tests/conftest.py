"""Shared pytest fixtures for ZBCheck.

Tests never run PowerShell, start a tunnel or touch the real user profile.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services import office_info, system_info, windows_info  # noqa: E402
from app.utils.sanitize import iso_now  # noqa: E402


def sample_diagnostics(language: str = "es") -> dict:
    windows = windows_info.normalize(
        {
            "available": True,
            "product_name": "Windows 11 Pro",
            "edition": "Professional",
            "version": "10.0.22631",
            "display_version": "23H2",
            "build": "22631",
            "ubr": 3155,
            "architecture": "64-bit",
            "install_date": "2024-01-02T03:04:05Z",
            "last_update": {"id": "KB5030310", "installed_on": "2024-02-03T00:00:00Z"},
            "activation": {"status": "licensed", "license_name": "Windows 11 Pro"},
        }
    )
    office = office_info.normalize(
        {
            "available": True,
            "products": ["Microsoft 365 Apps for enterprise"],
            "version": "16.0.17126.20132",
            "architecture": "x64",
            "update_channel": "Current Channel",
            "licensing_status": "licensed",
            "licenses": [{"name": "Office 16", "status": "licensed", "description": "Retail"}],
            "source": "Click-to-Run",
        }
    )
    hardware = system_info.normalize_hardware(
        {
            "available": True,
            "cpu": {
                "name": "Example CPU",
                "manufacturer": "Example",
                "cores": 8,
                "logical_processors": 16,
                "max_clock_mhz": 4200,
            },
            "memory": {"total_bytes": 16 * 1024**3, "free_bytes": 8 * 1024**3},
            "system": {"manufacturer": "Example", "model": "Desktop"},
            "disks": [
                {
                    "drive": "C:",
                    "label": "System",
                    "filesystem": "NTFS",
                    "total_bytes": 500 * 1024**3,
                    "free_bytes": 100 * 1024**3,
                    "used_percent": 80,
                }
            ],
            "gpus": [{"name": "Example GPU"}],
        }
    )
    services = system_info.normalize_services(
        [
            {"name": "wuauserv", "display_name": "Windows Update", "status": "Running", "start_mode": "Manual"},
            {"name": "MpsSvc", "display_name": "Windows Firewall", "status": "Running", "start_mode": "Automatic"},
        ]
    )
    checks = [
        {
            "id": "windows_activation",
            "level": "ok",
            "title": "Activación de Windows",
            "message": "Windows informa del siguiente estado de activación: Con licencia.",
            "recommendation": "",
        },
        {
            "id": "disk_C:",
            "level": "ok",
            "title": "Espacio en disco C:",
            "message": "Unidad C: 100 GB libres de 500 GB (20 % disponible).",
            "recommendation": "",
        },
    ]
    return {
        "generated_at": iso_now(),
        "schema_version": 1,
        "app_version": "0.1.0",
        "language": language,
        "windows": windows,
        "office": office,
        "hardware": hardware,
        "services": services,
        "collector": {"engine": "powershell.exe", "powershell_version": "5.1", "errors": []},
        "diagnostics": {
            "status": "ok",
            "checks": checks,
            "warnings": [],
            "errors": [],
            "recommendations": [],
            "counts": {"total": 2, "ok": 2, "info": 0, "warning": 0, "error": 0},
            "event_errors": [],
            "event_warning_count": 0,
            "pending_reboot": False,
            "uptime_hours": 12.5,
            "defender": {"available": True, "real_time_enabled": True, "signature_age_days": 1},
            "firewall": {"available": True, "profiles": [{"name": "Domain", "enabled": True}]},
        },
        "available": True,
        "summary": {
            "status": "ok",
            "total_checks": 2,
            "ok": 2,
            "info": 0,
            "warnings": 0,
            "errors": 0,
        },
        "labels": {
            "activation": {"licensed": "Con licencia", "unknown": "No disponible"},
            "service_status": {"running": "En ejecución", "stopped": "Detenido", "unknown": "Desconocido"},
        },
        "warnings": [],
        "errors": [],
        "recommendations": [],
    }


class FakeDiagnosticsService:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def collect(self, *, language: str = "es", force: bool = False) -> dict:
        return copy.deepcopy(self.payload)


@pytest.fixture()
def app_instance(tmp_path):
    from app import create_app

    data_root = tmp_path / "data"
    app = create_app(
        {
            "TESTING": True,
            "DATA_ROOT": str(data_root),
            "RESOURCE_ROOT": str(PROJECT_ROOT),
        }
    )
    app.extensions["diagnostics_service"] = FakeDiagnosticsService(sample_diagnostics())
    return app


@pytest.fixture()
def client(app_instance):
    return app_instance.test_client()


@pytest.fixture()
def csrf_client(app_instance):
    client = app_instance.test_client()
    client.get("/")
    with client.session_transaction() as session:
        token = session["csrf_token"]
    client.environ_base["HTTP_X_CSRF_TOKEN"] = token
    return client
