# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, copy_metadata

root = Path(SPECPATH).parents[1]
datas = []
binaries = []
hiddenimports = []
for package in ("onnxruntime", "sounddevice", "soxr", "pycaw"):
    datas.extend(copy_metadata(package))
for package in ("voxlock", "kaldi_native_fbank"):
    package_data, package_binaries, package_imports = collect_all(package)
    datas.extend(package_data)
    binaries.extend(package_binaries)
    hiddenimports.extend(package_imports)

analysis = Analysis(
    [str(Path(SPECPATH) / "engine_entry.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "torch", "huggingface_hub", "pytest", "sympy", "torchaudio",
              "onnx", "modelscope", "sherpa_onnx"],
)
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, [], exclude_binaries=True, name="ClearMicEngine",
          console=True, upx=False)
collection = COLLECT(exe, analysis.binaries, analysis.datas, name="ClearMicEngine", upx=False)
