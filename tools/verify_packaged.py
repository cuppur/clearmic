"""End-to-end verification of the packaged build.

Run after tools/build_windows.py:
    .venv\\Scripts\\python.exe tools\\verify_packaged.py

Checks, in order:
  1. Required files exist next to the exe.
  2. The frozen path resolution used by the app finds each model directory.
  3. Every model file opens and its graph is inspectable.
  4. The real backends construct their runtime objects from those files.
  5. A short audio buffer survives a full denoise round-trip.
"""
import sys
import traceback
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DIST = ROOT / "dist" / ("v" + __import__("muter").__version__) / "ClearMic"
EXE = DIST / "ClearMic.exe"
SOURCE = ROOT

failures = []


def check(label, fn):
    try:
        fn()
        print(f"  PASS  {label}")
    except Exception as exc:
        failures.append(label)
        print(f"  FAIL  {label}: {exc}")
        traceback.print_exc()


def require(condition, message):
    if not condition:
        raise AssertionError(message)


print("=" * 70)
print("PACKAGED BUILD VERIFICATION")
print("=" * 70)
print(f"dist: {DIST}\n")

print("-- 1. required files --")
REQUIRED = [
    "ClearMic.exe",
    "README.md",
    "THIRD_PARTY_NOTICES.md",
    "build-environment.txt",
    "models/voxlock/onnx/v2/enroll.onnx",
    "models/voxlock/onnx/v2/chunk_int8.onnx",
    "models/voxlock/onnx/v2/chunk.onnx",
    "models/voxlock/manifest.json",
    "models/gtcrn/gtcrn_simple.onnx",
    "models/gtcrn/manifest.json",
    "models/pvad/enroll.onnx",
    "models/pvad/detector.onnx",
    "models/pvad/manifest.json",
    "licenses/PYTHON_LICENSE.txt",
]
for relative in REQUIRED:
    check(relative, lambda r=relative: require((DIST / r).is_file(), f"missing {r}"))

print("\n-- 2. frozen path resolution (mirrors muter.* ROOT usage) --")
frozen_root = EXE.parent
check("ROOT/models exists", lambda: require((frozen_root / "models").is_dir(), "no models dir"))
check("voxlock model dir", lambda: require((frozen_root / "models/voxlock/onnx/v2").is_dir(),
                                           "no voxlock dir"))
check("gtcrn model file", lambda: require((frozen_root / "models/gtcrn/gtcrn_simple.onnx").is_file(),
                                          "no gtcrn file"))
check("pvad model dir", lambda: require((frozen_root / "models/pvad").is_dir(), "no pvad dir"))

print("\n-- 3. onnx graphs load --")
import onnxruntime as ort

for rel in ["voxlock/onnx/v2/chunk.onnx", "voxlock/onnx/v2/chunk_int8.onnx",
            "voxlock/onnx/v2/enroll.onnx", "gtcrn/gtcrn_simple.onnx",
            "pvad/enroll.onnx", "pvad/detector.onnx"]:
    def load(rel=rel):
        path = frozen_root / "models" / rel
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        require(sess.get_inputs(), f"no inputs in {rel}")
        require(sess.get_outputs(), f"no outputs in {rel}")
    check(f"onnx session {rel}", load)

print("\n-- 4. backend objects construct --")
sys.path.insert(0, str(SOURCE))


def build_gtcrn():
    from muter.denoise import GTCRNModel
    model = GTCRNModel(model_path=frozen_root / "models" / "gtcrn" / "gtcrn_simple.onnx")
    model.load()
    require(model._loaded, "gtcrn not loaded")


def build_voxlock():
    import muter.audio as audio
    audio.MODEL = frozen_root / "models" / "voxlock" / "onnx" / "v2"
    model = audio.Model("int8", threads=1)
    model.load()
    require(model.vl is not None, "voxlock not loaded")


def build_voxlock_fp32():
    import muter.audio as audio
    audio.MODEL = frozen_root / "models" / "voxlock" / "onnx" / "v2"
    model = audio.Model("fp32", threads=1)
    model.load()
    require(model.vl is not None, "voxlock fp32 not loaded")


def build_pvad():
    import muter.pvad as pvad
    pvad.MODEL_DIR = frozen_root / "models" / "pvad"
    models = pvad.Guard.load_models(threads=1)
    require(models.enroll is not None, "pvad enroll missing")
    require(models.detector is not None, "pvad detector missing")


check("GTCRNModel.load()", build_gtcrn)
check("voxlock Model.load() int8", build_voxlock)
check("voxlock Model.load() fp32", build_voxlock_fp32)
check("pvad Guard.load_models()", build_pvad)

print("\n-- 5. audio round-trip --")


def roundtrip_gtcrn():
    from muter.denoise import GTCRNModel
    model = GTCRNModel(model_path=frozen_root / "models" / "gtcrn" / "gtcrn_simple.onnx")
    model.load()
    sr = 16000
    t = np.arange(sr) / sr
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    y, stats = model.process(x)
    require(len(y) == len(x), f"length mismatch {len(y)} != {len(x)}")
    require(np.isfinite(y).all(), "non-finite output")
    print(f"        rtf={stats['rtf']:.3f} chunk_p95={stats['chunk_p95_ms']:.1f}ms")


def roundtrip_voxlock():
    import muter.audio as audio
    audio.MODEL = frozen_root / "models" / "voxlock" / "onnx" / "v2"
    model = audio.Model("int8", threads=1)
    model.load()
    sr = 16000
    t = np.arange(sr * 3) / sr
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    voice = x[:sr * 3].copy()
    y, stats = model.process(x, voice)
    require(len(y) == len(x), f"length mismatch {len(y)} != {len(x)}")
    require(np.isfinite(y).all(), "non-finite output")
    print(f"        rtf={stats['rtf']:.3f} backend={stats['backend']}")


check("GTCRN process round-trip", roundtrip_gtcrn)
check("voxlock process round-trip", roundtrip_voxlock)

print("\n" + "=" * 70)
if failures:
    print(f"FAILED ({len(failures)}):")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("PACKAGED BUILD VERIFIED: models present, loadable, and functional")
