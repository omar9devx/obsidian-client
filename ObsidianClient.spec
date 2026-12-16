# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Obsidian Client v2 (Windows .exe & Linux AppImage binary)."""

import sys
from pathlib import Path

block_cipher = None
is_win = sys.platform.startswith("win")
icon_file = "ui/icons/obsidian.ico" if is_win else "ui/icons/obsidian-256.png"
if not Path(icon_file).exists():
    icon_file = None

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("ui", "ui"),
        ("assets", "assets"),
        ("launcher/assets", "launcher/assets"),
        *(
            [("bin/obsidian-core.exe" if is_win else "bin/obsidian-core", "bin")]
            if Path("bin/obsidian-core.exe" if is_win else "bin/obsidian-core").is_file()
            else []
        ),
    ],
    hiddenimports=[
        "webview",
        "launcher.shift_overlay",
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "minecraft_launcher_lib",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        "psutil",
        "requests",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "test"],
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
    name="ObsidianClient",
    debug=False,
    bootloader_ignore_signals=False,
    strip=not is_win,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)
