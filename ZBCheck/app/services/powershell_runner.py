"""Safe, read-only PowerShell invocation.

No user-provided command, argument, script path or shell is ever accepted.  The
only scripts callable through this module are .ps1 files under core/powershell.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("zbcheck.powershell")
_SCRIPT_NAME = re.compile(r"^[a-z0-9_]+\.ps1$")


class PowerShellError(RuntimeError):
    """A safe, user-presentable PowerShell failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class PowerShellRunner:
    def __init__(self, scripts_dir: Path, *, timeout_seconds: int = 75) -> None:
        self.scripts_dir = scripts_dir.resolve()
        self.timeout_seconds = max(10, min(180, timeout_seconds))
        self._executable: Path | None = None

    def resolve_executable(self) -> Path:
        if self._executable is not None:
            return self._executable
        candidates: list[Path | None] = []
        if os.name == "nt":
            system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
            candidates.append(system_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
            candidates.append(shutil.which("powershell.exe"))  # type: ignore[arg-type]
            candidates.append(shutil.which("pwsh.exe"))  # type: ignore[arg-type]
        else:
            candidates.append(shutil.which("pwsh"))  # type: ignore[arg-type]
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                self._executable = Path(candidate)
                return self._executable
        raise PowerShellError(
            "powershell_not_found",
            "PowerShell is not available on this system.",
        )

    def engine_label(self) -> str:
        try:
            return self.resolve_executable().name
        except PowerShellError:
            return "unavailable"

    def run_json_script(self, script_name: str) -> dict[str, Any]:
        if not _SCRIPT_NAME.fullmatch(script_name):
            raise ValueError("invalid script name")
        script_path = (self.scripts_dir / script_name).resolve()
        if script_path.parent != self.scripts_dir or not script_path.is_file():
            raise PowerShellError("script_not_found", "The diagnostics script is missing.")

        executable = self.resolve_executable()
        command = [
            str(executable),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
        ]
        creation_flags = 0
        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        LOGGER.info("Running read-only diagnostics script %s", script_name)
        try:
            completed = subprocess.run(
                command,
                cwd=str(self.scripts_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                check=False,
                shell=False,
                creationflags=creation_flags,
            )
        except subprocess.TimeoutExpired as exc:
            LOGGER.warning("Diagnostics script timed out after %s seconds", self.timeout_seconds)
            raise PowerShellError("timeout", "The diagnostic query took too long.") from exc
        except OSError as exc:
            LOGGER.warning("Could not start PowerShell: %s", exc)
            raise PowerShellError("launch_failed", "PowerShell could not be started.") from exc

        stdout = (completed.stdout or "").lstrip("\ufeff").strip()
        if completed.returncode != 0:
            logger_method = LOGGER.warning
            logger_method("PowerShell exited with code %s", completed.returncode)
            raise PowerShellError(
                "execution_failed",
                f"The diagnostic query failed (exit code {completed.returncode}).",
            )
        if not stdout:
            raise PowerShellError("empty_output", "The diagnostic query returned no data.")

        payload: Any = None
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            # Some Windows hosts prepend a warning to the console.  Accept only
            # the final single-line JSON document if it is fully valid.
            last_line = next((line for line in reversed(stdout.splitlines()) if line.strip()), "")
            try:
                payload = json.loads(last_line)
            except json.JSONDecodeError as exc:
                LOGGER.error("Invalid JSON returned by %s", script_name)
                raise PowerShellError("invalid_json", "The diagnostic data could not be read.") from exc

        if not isinstance(payload, dict):
            raise PowerShellError("invalid_shape", "The diagnostic data has an unexpected format.")
        payload["_collector_engine"] = executable.name
        return payload
