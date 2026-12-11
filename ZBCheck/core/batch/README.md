# Batch launchers (reserved)

This directory is reserved for optional `.bat` convenience launchers.

Version 0.1.0 ships with:

- `run.py` for running from source.
- `build.bat` for creating `dist\ZBCheck.exe`.

If you add a launcher here, keep it minimal, avoid elevation, and never bypass
execution policies for downloaded code. Example launcher for a source checkout:

```bat
@echo off
cd /d "%~dp0..\.."
python run.py
```

No batch file is required for the packaged executable.
