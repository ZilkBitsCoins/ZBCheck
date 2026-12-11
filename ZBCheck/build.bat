@echo off
setlocal EnableExtensions
title ZBCheck build

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.12 or newer is required and was not found in PATH.
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv || exit /b 1
)

call ".venv\Scripts\activate.bat" || exit /b 1
python -m pip install --upgrade pip || exit /b 1
python -m pip install -r requirements-dev.txt || exit /b 1

echo Running tests...
python -m pytest -q || exit /b 1

set "HAS_CLOUDFLARED=0"
if exist "core\cloudflare\cloudflared.exe" set "HAS_CLOUDFLARED=1"

echo Building executable...
python -m PyInstaller ZBCheck.spec --noconfirm --clean || exit /b 1

echo.
echo Build finished: dist\ZBCheck.exe
if "%HAS_CLOUDFLARED%"=="1" (
  echo cloudflared is bundled inside the executable; no external copy is needed.
) else (
  echo WARNING: core\cloudflare\cloudflared.exe was not found, so temporary
  echo report sharing is disabled in this build. Add a verified copy and rebuild
  echo to enable it.
)
exit /b 0
