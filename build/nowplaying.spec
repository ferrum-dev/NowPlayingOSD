# -*- mode: python ; coding: utf-8 -*-
# Build: pyinstaller build/nowplaying.spec  (from the repository root)
import os

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

hidden = ["pystray._win32", "PIL._tkinter_finder"]
try:  # optional SMTC source
    hidden += collect_submodules("winrt")
except Exception:
    pass

a = Analysis(
    [os.path.join(ROOT, "start.pyw")],
    pathex=[os.path.join(ROOT, "src")],
    hiddenimports=hidden,
    excludes=["tkinter", "unittest", "pydoc", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="NowPlayingOSD",
    icon=os.path.join(ROOT, "assets", "icon.ico"),
    console=False,
    upx=False,
    version=None,
)
