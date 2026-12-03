# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone PocketPull desktop releases."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ONEFILE = os.environ.get("POCKETPULL_ONEFILE", "1") == "1"

datas = []
assets_dir = ROOT / "assets"
if assets_dir.exists():
    datas.append((str(assets_dir), "assets"))
icon_ico = assets_dir / "iphonepull.ico"
exe_icon = str(icon_ico) if (sys.platform == "win32" and icon_ico.exists()) else None
binaries = []
hiddenimports = [
    "pocketpull",
    "pocketpull.app",
    "pocketpull.cli",
    "pocketpull.backends.ios_backend",
    "pocketpull.backends.windows_wpd_backend",
    "pocketpull.backends.composite_backend",
    "pocketpull.backends.demo_backend",
    "pocketpull.core.thumbnails",
    "pocketpull.core.resources",
    "pocketpull.core.usbmux_setup",
    "pocketpull.gui.gallery_view",
    "pillow_heif",
    "av",
    "PIL._tkinter_finder",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
]

# Include pymobiledevice3 submodules & data files needed at runtime
hiddenimports += collect_submodules("pymobiledevice3.services")
hiddenimports += collect_submodules("pymobiledevice3.lockdown")
hiddenimports += collect_submodules("pymobiledevice3.usbmux")
datas += collect_data_files("pymobiledevice3", include_py_files=False)

for pkg in ("pymobiledevice3", "pillow-heif"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass

if sys.platform == "win32":
    hiddenimports += [
        "comtypes",
        "comtypes.client",
        "comtypes.stream",
        "comtypes.gen",
    ]

# Trim heavy unused Qt modules & dev tools so the standalone executable stays lean
excludes = [
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtSensors",
    "PySide6.QtBluetooth",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "IPython",
    "jedi",
    "pytest",
    "tkinter",
    "matplotlib",
]

a = Analysis(
    [str(SRC / "pocketpull" / "app.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

if ONEFILE and sys.platform != "darwin":
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="iPhonePull",
        icon=exe_icon,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="iPhonePull",
        icon=exe_icon,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="iPhonePull",
    )
    if sys.platform == "darwin":
        app = BUNDLE(
            coll,
            name="iPhone Pull.app",
            bundle_identifier="org.iphonepull.app",
        )
