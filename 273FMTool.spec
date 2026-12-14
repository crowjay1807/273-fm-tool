from PyInstaller.utils.hooks import collect_data_files
# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['src/fl27/desktop.py'],
    pathex=['src'],
    binaries=[],
    datas=collect_data_files('qdarktheme') + collect_data_files('qtawesome') + [
        ('src/fl27/vendor/LICENSE-pes21-player-rating.txt', 'licenses'),
        ('src/fl27/assets/logo.png', 'assets'),
        ('src/fl27/assets/icon.ico', 'assets'),
    ],
    hiddenimports=['qdarktheme', 'qtawesome', 'qtpy', 'darkdetect'],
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
    [],
    exclude_binaries=True,
    name='273FMTool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['src/fl27/assets/icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='273FMTool',
)

