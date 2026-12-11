# Changelog

All notable changes to ZBCheck are documented here.

## [0.1.0] - 2026-12-11

### Added

- Local Flask application with a desktop-style responsive interface.
- User mode and technician mode with Spanish/English translations and
  light/dark themes.
- Read-only PowerShell diagnostics for Windows, Office, hardware, services and
  health indicators.
- Normalisation, localisation and explainable diagnostic checks.
- Standalone HTML report generator, JSON report documents and local report
  storage with atomic writes.
- Independent token-protected report server bound to `127.0.0.1`.
- Cloudflare Quick Tunnel integration (manual stop, 30-minute cap, real-link
  detection, missing-binary handling).
- Single-instance launcher with a standalone app window (PWA) and in-app
  shutdown.
- PWA support: web manifest, service worker, offline fallback and icons.
- Bundled `cloudflared` binary inside the packaged executable (Apache 2.0),
  removing the need for an external `cloudflared.exe`.
- Windowed PyInstaller build (no console window; fatal errors use a message box).
- `start.bat` source launcher that prepares `.venv` and installs dependencies.
- CSRF, loopback host validation, CSP and security headers.
- Non-destructive pytest suite.
- PyInstaller build specification and build script.

### Changed

- The launcher opens the app window by default; `--browser` opens a normal tab.
- The Settings page reports cloudflared as bundled in the packaged build.

### Removed

- The “pending MAS engine” notice, its interface cards and all activation
  references. ZBCheck is now diagnostic-only by design.

### Fixed

- The missing-cloudflared explanation was shown twice in the share dialog; it
  now appears once and mentions the packaged-executable location.
- “Tiempo encendido” now reflects the last real power-on instead of the last
  full boot. With Windows Fast Startup, a shutdown is a hibernation, so
  `LastBootUpTime` overstated uptime; the collector now uses the most recent
  Kernel-Boot event (ID 27) as well.

### Not included

- Any activation, evasion or system-modification functionality.
- Automatic download of `cloudflared` or any other binary.
