# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Obsidian Client v2.1 (Windows .exe & Linux AppImage binary)."""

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
    excludes=[
        "tkinter",
        "unittest",
        "test",
        "pydoc",
        "doctest",
        "lib2to3",
        "sqlite3",
        "xmlrpc",
        "pdb",
        "bdb",
        "cProfile",
        "profile",
        "pstats",
        "trace",
        "tracemalloc",
        "curses",
        "idlelib",
        "turtle",
        "turtledemo",
        "ensurepip",
        "venv",
        "pip",
        "setuptools",
        "wheel",
        "matplotlib",
        "numpy",
        "scipy",
        "pandas",
        "IPython",
        "jupyter",
        "pytest",
        "sphinx",
        "PyQt5",
        "PyQt6",
        "PySide6",
        "shiboken6",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.QtQml",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DAnimation",
        "PySide6.Qt3DExtras",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtSvg",
        "PySide6.QtSql",
        "PySide6.QtTest",
        "PySide6.QtBluetooth",
        "PySide6.QtNfc",
        "PySide6.QtPositioning",
        "PySide6.QtSensors",
        "PySide6.QtSerialPort",
        "PySide6.QtWebSockets",
        "PySide6.QtXml",
        "PySide6.QtDBus",
        "PySide6.QtNetwork",
        "PySide6.QtPrintSupport",
    ],
    noarchive=False,
)

# Trim unused Qt translations, debug maps, and static archives to shrink output size
_DROP_PREFIXES = ("PySide6/Qt/translations/", "PySide6/translations/")
_DROP_EXTS = (".pdb", ".map", ".a")
a.datas = [
    d for d in a.datas
    if not str(d[0]).replace("\\", "/").startswith(_DROP_PREFIXES)
    and not str(d[0]).lower().endswith(_DROP_EXTS)
]
a.binaries = [
    b for b in a.binaries
    if not str(b[0]).lower().endswith(_DROP_EXTS)
]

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
