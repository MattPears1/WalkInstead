# -*- mode: python ; coding: utf-8 -*-
import os
import urllib.request

ICON_URL = "https://store.steampowered.com/favicon.ico"
ICON_PATH = "steam.ico"

if not os.path.exists(ICON_PATH):
    print(f"[Steam.spec] steam.ico not found — fetching from {ICON_URL}")
    urllib.request.urlretrieve(ICON_URL, ICON_PATH)
    print(f"[Steam.spec] Saved Valve's official Steam favicon to ./{ICON_PATH}")


a = Analysis(
    ['Steam.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Steam',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='steam.ico',
    uac_admin=True,
)
