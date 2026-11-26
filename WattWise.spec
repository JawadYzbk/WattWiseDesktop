# -*- mode: python ; coding: utf-8 -*-
# Builds dist\WattWise\WattWise.exe (folder build: starts faster than one-file).
#   python -m PyInstaller WattWise.spec --noconfirm
# The exe reads ShinePlatform\tray_config.json (two folders up), same as tray_app.py.

a = Analysis(
    ['tray_app.py'],
    pathex=[],
    binaries=[],
    datas=[('wattwise_desktop/assets', 'wattwise_desktop/assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PyQt6.QtWebEngineCore', 'PyQt6.QtWebEngineWidgets', 'PyQt6.QtQml',
              'PyQt6.QtQuick', 'PyQt6.QtMultimedia', 'PyQt6.Qt3DCore', 'PyQt6.QtBluetooth'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='WattWise',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon='wattwise_desktop/assets/wattwise.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='WattWise',
)
