@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title ZBCheck

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.12 or newer is required and was not found in PATH.
  echo Install Python from https://www.python.org/downloads/windows/ and try again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment.
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 (
  echo Could not activate the virtual environment.
  pause
  exit /b 1
)

python -c "import flask" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies...
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Could not install dependencies.
    pause
    exit /b 1
  )
)

python run.py %*
if errorlevel 1 (
  echo.
  echo ZBCheck exited with an error. Review the message above.
  pause
)
exit /b 0
