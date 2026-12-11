# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for the ZBCheck desktop executable.

Build with:  pyinstaller ZBCheck.spec --noconfirm
The resulting executable is written to dist/ZBCheck.exe.
Cloudflared is intentionally not bundled; users must supply a verified copy.
"""

import os
from pathlib import Path

block_cipher = None

datas = [
    ("app/templates", "app/templates"),
    ("app/reports/templates", "app/reports/templates"),
    ("app/static", "app/static"),
    ("config", "config"),
    ("core/powershell", "core/powershell"),
    ("core/cloudflare/LICENSE", "cloudflare"),
    ("README.md", "."),
    ("LICENSE", "."),
    ("NOTICE", "."),
]

# Bundle the verified cloudflared binary so the packaged app does not need an
# external cloudflared.exe. It is extracted to <resource-root>/cloudflare/.
cloudflared = Path("core/cloudflare/cloudflared.exe")
binaries = [(str(cloudflared), "cloudflare")] if cloudflared.is_file() else []

a = Analysis(
    ["run.py"],
    pathex=[os.path.abspath(".")],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "app",
        "app.routes.main",
        "app.routes.diagnostics",
        "app.routes.settings",
        "app.routes.share",
        "werkzeug.serving",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="ZBCheck",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

# One-file build: the executable contains all Python modules and data files.
# The build is windowed: it opens the PWA app window instead of a console, and
# reports fatal startup errors through a message box. cloudflared is bundled.
