"""Filesystem locations used by ZBCheck.

The application keeps bundled resources (templates, scripts, translations) separate
from mutable user data (settings, reports and logs).  This makes both the source
checkout and the PyInstaller build predictable.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def detect_project_root() -> Path:
    """Return the repository root, independently of the current directory."""
    return Path(__file__).resolve().parents[2]


def detect_resource_root(project_root: Path) -> Path:
    """Return the location of bundled read-only resources."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return project_root


def detect_data_root(project_root: Path) -> Path:
    """Return the writable data directory.

    During development we write to the project directory (reports/ and logs/).
    The packaged executable uses %LOCALAPPDATA%\\ZBCheck so it can run without
    administrator rights even when installed under Program Files.
    """
    override = os.environ.get("ZBCHECK_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "ZBCheck"
        return Path.home() / "AppData" / "Local" / "ZBCheck"
    return project_root


@dataclass(frozen=True)
class AppPaths:
    project_root: Path
    resource_root: Path
    data_root: Path

    @classmethod
    def create(
        cls,
        project_root: Path | None = None,
        resource_root: Path | None = None,
        data_root: Path | None = None,
    ) -> "AppPaths":
        root = (project_root or detect_project_root()).resolve()
        return cls(
            project_root=root,
            resource_root=(resource_root or detect_resource_root(root)).resolve(),
            data_root=(data_root or detect_data_root(root)).resolve(),
        )

    @property
    def templates_dir(self) -> Path:
        return self.resource_root / "app" / "templates"

    @property
    def static_dir(self) -> Path:
        return self.resource_root / "app" / "static"

    @property
    def languages_dir(self) -> Path:
        return self.resource_root / "config" / "languages"

    @property
    def bundled_settings_file(self) -> Path:
        return self.resource_root / "config" / "settings.json"

    @property
    def settings_file(self) -> Path:
        return self.data_root / "config" / "settings.json"

    @property
    def reports_dir(self) -> Path:
        return self.data_root / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.data_root / "logs"

    @property
    def log_file(self) -> Path:
        return self.logs_dir / "zbcheck.log"

    @property
    def runtime_file(self) -> Path:
        return self.data_root / "runtime.json"

    @property
    def powershell_dir(self) -> Path:
        return self.resource_root / "core" / "powershell"

    @property
    def cloudflared_candidates(self) -> list[Path]:
        executable = "cloudflared.exe" if os.name == "nt" else "cloudflared"
        roots = [self.resource_root, self.project_root, self.data_root]
        if getattr(sys, "frozen", False):
            roots.insert(0, Path(sys.executable).resolve().parent)
        candidates: list[Path] = []
        # Bundled location inside the packaged executable's resource root.
        candidates.append(self.resource_root / "cloudflare" / executable)
        for root in roots:
            candidates.append(root / "core" / "cloudflare" / executable)
            candidates.append(root / executable)
        seen: set[str] = set()
        unique: list[Path] = []
        for candidate in candidates:
            key = str(candidate).lower()
            if key not in seen:
                seen.add(key)
                unique.append(candidate)
        return unique

    def ensure_writable_dirs(self) -> None:
        for directory in (
            self.data_root,
            self.data_root / "config",
            self.reports_dir,
            self.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
