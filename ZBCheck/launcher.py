"""ZBCheck local desktop launcher.

Starts the Flask application on an ephemeral loopback port, opens the default
browser, enforces a single running instance and waits for the in-app shutdown
request.  Administrator privileges are never requested.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("zbcheck.launcher")
_MUTEX_NAME = "Local\\ZBCheck-0.1.0"
_ERROR_ALREADY_EXISTS = 183


def _single_instance_guard() -> Any:
    """Create a per-session Windows mutex.

    Returns ``None`` on non-Windows platforms, the handle when this is the first
    instance, or the string ``"existing"`` when another instance owns it.
    """
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.CloseHandle.restype = ctypes.c_bool
        handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return None
        if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return "existing"
        return handle
    except (AttributeError, OSError):
        return None


def _release_guard(handle: Any) -> None:
    if not handle or handle == "existing" or os.name != "nt":
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.CloseHandle.restype = ctypes.c_bool
        kernel32.CloseHandle(handle)
    except (AttributeError, OSError):
        pass


def _read_runtime(path: Path) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict) and isinstance(payload.get("url"), str):
            return payload
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def _write_runtime(path: Path, payload: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        temporary.replace(path)
    except OSError:
        LOGGER.warning("Could not write the runtime descriptor")


def _remove_runtime(path: Path, url: str) -> None:
    existing = _read_runtime(path)
    if existing is not None and existing.get("url") != url:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


_BROWSER_CANDIDATES = [
    Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", r"")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    / "BraveSoftware/Brave-Browser/Application/brave.exe",
]


def _find_app_browser() -> Path | None:
    """Locate a Chromium-based browser that can open a standalone app window."""
    override = os.environ.get("ZBCHECK_BROWSER")
    candidates = [Path(override)] if override else []
    candidates.extend(_BROWSER_CANDIDATES)
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate.resolve()
        except OSError:
            continue
    fallback = shutil.which("msedge") or shutil.which("chrome") or shutil.which("chromium")
    if fallback:
        return Path(fallback).resolve()
    return None


def _show_message(title: str, message: str) -> None:
    """Surface a fatal startup error without requiring a console window."""
    try:
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
            return
    except (AttributeError, OSError):
        pass
    print(f"{title}: {message}", file=sys.stderr)


def _safe_print(message: str, error: bool = False) -> None:
    """Print to the console when one exists; otherwise rely on the log."""
    try:
        stream = sys.stderr if error else sys.stdout
        if stream is not None:
            print(message, file=stream)
    except (AttributeError, OSError):
        pass


def _open_when_ready(url: str, delay: float = 0.7, app_window: bool = True) -> None:
    def open_window() -> None:
        time.sleep(max(0.0, delay))
        if app_window and os.name == "nt":
            browser = _find_app_browser()
            if browser is not None:
                try:
                    subprocess.Popen(
                        [str(browser), f"--app={url}", "--window-size=1280,880", "--no-first-run"],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    return
                except OSError:
                    LOGGER.warning("Could not open the app window; falling back to the default browser")
        try:
            webbrowser.open_new_tab(url)
        except Exception:
            LOGGER.warning("Could not open the browser; visit %s manually", url)

    threading.Thread(target=open_window, name="zbcheck-app-window", daemon=True).start()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run ZBCheck locally.")
    parser.add_argument("--host", default="127.0.0.1", help="Loopback address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=0, help="Port to use (default: choose a free port)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the app window or browser")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Open in the default browser instead of the standalone app window",
    )
    parser.add_argument("--debug", action="store_true", help="Enable Flask debug logging")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        _safe_print("ZBCheck only listens on loopback addresses.", error=True)
        _show_message("ZBCheck", "ZBCheck only listens on loopback addresses.")
        return 2
    if args.port < 0 or args.port > 65535:
        _safe_print("Invalid port.", error=True)
        _show_message("ZBCheck", "Invalid port.")
        return 2

    from app import create_app
    from app.utils.paths import AppPaths

    project_root = Path(__file__).resolve().parent
    paths = AppPaths.create(project_root=project_root)
    guard = _single_instance_guard()
    if guard == "existing":
        runtime = _read_runtime(paths.runtime_file)
        if runtime and runtime.get("url"):
            _safe_print(f"ZBCheck is already running at {runtime['url']}")
            if not args.no_browser:
                _open_when_ready(str(runtime["url"]), delay=0.1, app_window=not args.browser)
        else:
            _safe_print("ZBCheck is already running in this user session.")
            _show_message("ZBCheck", "ZBCheck is already running in this user session.")
        return 0

    app = create_app({"DEBUG": bool(args.debug)})
    from werkzeug.serving import make_server

    try:
        server = make_server(args.host, args.port, app, threaded=True)
    except OSError as exc:
        _safe_print(f"Could not start the local server: {exc}", error=True)
        _show_message("ZBCheck", f"Could not start the local server:\n{exc}")
        _release_guard(guard)
        return 1

    port = int(server.server_port)
    url = f"http://127.0.0.1:{port}/"
    app.config["SERVER_URL"] = url
    app.config["SERVER_PORT"] = port
    paths = app.extensions["paths"]
    _write_runtime(
        paths.runtime_file,
        {
            "url": url,
            "port": port,
            "pid": os.getpid(),
            "version": app.config["APP_VERSION"],
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
    )
    LOGGER.info("ZBCheck %s listening on %s", app.config["APP_VERSION"], url)
    _safe_print(f"ZBCheck {app.config['APP_VERSION']} is running at {url}")
    _safe_print("Press Ctrl+C or use Settings > Exit to stop the local server.")

    shutdown_event: threading.Event = app.config["SHUTDOWN_EVENT"]

    def watch_shutdown() -> None:
        shutdown_event.wait()
        # BaseWSGIServer.shutdown must be called from another thread.
        server.shutdown()

    threading.Thread(target=watch_shutdown, name="zbcheck-shutdown", daemon=True).start()
    if not args.no_browser:
        _open_when_ready(url, app_window=not args.browser)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        LOGGER.info("Interrupted from the console")
    finally:
        try:
            app.extensions["share_manager"].shutdown()
        except Exception:
            LOGGER.exception("Could not stop the publication manager")
        try:
            server.server_close()
        except OSError:
            pass
        _remove_runtime(paths.runtime_file, url)
        _release_guard(guard)
        LOGGER.info("ZBCheck stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
