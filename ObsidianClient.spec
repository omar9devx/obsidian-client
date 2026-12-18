# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Obsidian Client v2.5 (Windows .exe & Linux AppImage binary)."""

import sys
from pathlib import Path

block_cipher = None
is_win = sys.platform.startswith("win")
is_mac = sys.platform == "darwin"
if is_win:
    icon_file = "ui/icons/obsidian.ico"
elif is_mac and Path("ui/icons/obsidian.icns").exists():
    icon_file = "ui/icons/obsidian.icns"
else:
    icon_file = "ui/icons/obsidian-256.png"
if not Path(icon_file).exists():
    icon_file = None
version_file = "installer/version_info.txt" if (is_win and Path("installer/version_info.txt").exists()) else None

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("ui", "ui"),
        ("assets", "assets"),
        *(
            [("launcher/assets/shifter", "launcher/assets/shifter")]
            if Path("launcher/assets/shifter").is_dir()
            else []
        ),
        *(
            [("bin/obsidian-core.exe" if is_win else "bin/obsidian-core", "bin")]
            if Path("bin/obsidian-core.exe" if is_win else "bin/obsidian-core").is_file()
            else []
        ),
    ],
    hiddenimports=[
        "webview",
        "minecraft_launcher_lib",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        "psutil",
        "requests",
        *(["objc", "Foundation", "AppKit", "WebKit", "Cocoa"] if is_mac else []),
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "ftplib",
        "imaplib",
        "poplib",
        "smtplib",
        "telnetlib",
        "nntplib",
        "mailbox",
        "pydoc_data",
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
        "pygments",
        "docutils",
        "PIL.ImageTk",
        "PIL.ImageQt",
        "PIL.ImageShow",
        "PIL.ImageGrab",
        "PIL.SpiderImagePlugin",
        "PIL.FpxImagePlugin",
        "PIL.MicImagePlugin",
        "PIL.MpegImagePlugin",
        "PIL.PalmImagePlugin",
        "PIL.PdfImagePlugin",
        "PIL.PsdImagePlugin",
        "PIL.SunImagePlugin",
        "PIL.TgaImagePlugin",
        "PIL.WmfImagePlugin",
        "PIL.XbmImagePlugin",
        "PIL.XpmImagePlugin",
        "psutil.tests",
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
    optimize=2,
)

# Trim unused Qt translations, debug maps, and static archives to shrink output size
_DROP_PREFIXES = (
    "PySide6/Qt/translations/",
    "PySide6/translations/",
    "share/locale/",
    "share/icons/",
    "share/themes/",
    "share/doc/",
    "share/man/",
    "share/gtk-doc/",
    "share/gir-1.0/",
    "share/gtksourceview",
    "share/backgrounds/",
    "share/sounds/",
    "share/mime/",
)
_DROP_EXTS = (".pdb", ".map", ".a", ".pyi", ".c", ".h", ".pxd")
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
    strip=(not is_win and not is_mac),
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    uac_admin=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
    version=version_file,
)

if is_mac:
    app = BUNDLE(
        exe,
        name="ObsidianClient.app",
        icon=icon_file,
        bundle_identifier="com.obsidianclient.launcher",
        info_plist={
            "CFBundleName": "Obsidian Client",
            "CFBundleDisplayName": "Obsidian Client",
            "CFBundleShortVersionString": "2.5.0",
            "CFBundleVersion": "2.5.0",
            "CFBundleIconFile": "obsidian.icns",
            "NSHighResolutionCapable": True,
            "NSSupportsAutomaticGraphicsSwitching": False,
            "NSAppSleepDisabled": True,
            "LSSupportsGameMode": True,
            "LSApplicationCategoryType": "public.app-category.games",
            "LSMinimumSystemVersion": "12.0",
            "NSHumanReadableCopyright": "Copyright © Obsidian Client Contributors (MIT License)",
        },
    )
