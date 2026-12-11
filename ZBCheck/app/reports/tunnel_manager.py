"""Cloudflare Quick Tunnel process management.

The application never downloads cloudflared.  The administrator/user must place a
verified cloudflared.exe under core/cloudflare/ (or PATH).  A tunnel is treated as
active only after cloudflared prints a valid https://*.trycloudflare.com URL and
the child process is still running.
"""

from __future__ import annotations

import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

LOGGER = logging.getLogger("zbcheck.tunnel")

_TUNNEL_URL = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com")
_VERSION = re.compile(r"cloudflared version ([0-9][^\s]*)", re.IGNORECASE)


class TunnelError(RuntimeError):
    def __init__(self, code: str, message: str = "Tunnel operation failed") -> None:
        super().__init__(message)
        self.code = code


def find_cloudflared(candidates: list[Path]) -> Path | None:
    for candidate in candidates:
        try:
            if candidate.is_file() and candidate.name.lower() in {"cloudflared.exe", "cloudflared"}:
                return candidate.resolve()
        except OSError:
            continue
    # Fall back to PATH, but still require the expected executable name.
    resolved = shutil.which("cloudflared")
    if resolved:
        try:
            path = Path(resolved).resolve()
            if path.is_file() and path.name.lower() in {"cloudflared.exe", "cloudflared"}:
                return path
        except OSError:
            return None
    return None


def cloudflared_version(path: Path) -> str | None:
    try:
        completed = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    output = f"{completed.stdout or ''}\n{completed.stderr or ''}"
    match = _VERSION.search(output)
    if match:
        return match.group(1)[:40]
    first_line = next((line.strip() for line in output.splitlines() if line.strip()), "")
    return first_line[:80] or None


class CloudflaredTunnel:
    def __init__(self, executable: Path, local_port: int, *, startup_timeout: int = 35) -> None:
        self.executable = executable
        self.local_port = int(local_port)
        self.startup_timeout = max(5, min(90, startup_timeout))
        self.process: subprocess.Popen[str] | None = None
        self.public_url: str | None = None
        self._reader: threading.Thread | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.Lock()

    def _read_output(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            return
        try:
            for line in process.stdout:
                self._lines.put(line)
        finally:
            self._lines.put(None)

    def start(self) -> str:
        if not self.executable.is_file():
            raise TunnelError("cloudflared_not_found")
        if self.local_port <= 0:
            raise TunnelError("invalid_local_port")
        command = [
            str(self.executable),
            "tunnel",
            "--url",
            f"http://127.0.0.1:{self.local_port}",
            "--no-autoupdate",
        ]
        try:
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
        except OSError as exc:
            raise TunnelError("cloudflared_start_failed") from exc

        self._reader = threading.Thread(target=self._read_output, name="zbcheck-tunnel-reader", daemon=True)
        self._reader.start()

        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self._drain_after_exit()
                self.stop()
                raise TunnelError("cloudflared_exited")
            try:
                line = self._lines.get(timeout=0.4)
            except queue.Empty:
                continue
            if line is None:
                continue
            match = _TUNNEL_URL.search(line)
            if match:
                url = match.group(0).rstrip(".,)")
                if self.process.poll() is not None:
                    self.stop()
                    raise TunnelError("cloudflared_exited")
                self.public_url = url
                LOGGER.info("Quick Tunnel URL generated")
                return url
        self.stop()
        raise TunnelError("tunnel_timeout")

    def _drain_after_exit(self) -> None:
        # Record the exit state without logging the Cloudflare banner (it contains
        # a public URL and does not help diagnostics in the local log).
        LOGGER.warning("cloudflared exited before publishing a URL")

    def stop(self) -> None:
        with self._lock:
            process = self.process
            self.process = None
            reader = self._reader
            self._reader = None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                    process.wait(timeout=4)
                except (OSError, subprocess.TimeoutExpired):
                    LOGGER.warning("cloudflared did not terminate cleanly")
            except OSError:
                pass
        if process is not None:
            for stream in (process.stdout, process.stderr):
                try:
                    if stream:
                        stream.close()
                except OSError:
                    pass
        if reader is not None and reader.is_alive():
            reader.join(timeout=2)
        self.public_url = None
        LOGGER.info("Cloudflare tunnel stopped")
