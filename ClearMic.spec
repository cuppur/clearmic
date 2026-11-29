# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the ClearMic desktop build.

Model weights are deliberately NOT listed as bundle data. PyInstaller places
`datas` under `_internal/`, but the application resolves models through
`ROOT/models/<component>` where ROOT is the directory holding the executable.
tools/build_windows.py therefore copies the weights next to the exe after
PyInstaller runs, and verifies they landed there.
"""
import os

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.hooks import copy_metadata

ROOT = os.path.abspath(os.getcwd())

datas = [
    (os.path.join(ROOT, "muter/assets/muter.png"), "muter/assets"),
    (os.path.join(ROOT, "muter/assets/muter.ico"), "muter/assets"),
]

binaries = []
hiddenimports = []
datas += copy_metadata('onnxruntime')
datas += copy_metadata('sounddevice')
datas += copy_metadata('soxr')
datas += copy_metadata('pycaw')
tmp_ret = collect_all('voxlock')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('kaldi_native_fbank')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['run_muter.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'huggingface_hub', 'pytest', 'sympy', 'torchaudio', 'onnx', 'modelscope', 'sherpa_onnx'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ClearMic',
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
    icon=[os.path.join(ROOT, "muter/assets/muter.ico")],
    manifest=os.path.join(ROOT, "installer/ClearMic.manifest"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ClearMic',
)
