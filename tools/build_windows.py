"""Build a self-contained Windows folder; never includes user recordings."""
from importlib import metadata
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from muter import APP_NAME, __version__
dist_root = root / "dist" / ("v" + __version__)
# A single spec drives the whole build so the packaged model layout can never
# drift from the source tree. PyInstaller ignores CLI options when a .spec is
# supplied, so the spec owns assets, models and the executable options.
spec = root / "ClearMic.spec"
subprocess.run([
    sys.executable, "-m", "PyInstaller", "--noconfirm", str(spec),
    "--distpath", str(dist_root), "--workpath", str(root / "build" / ("v" + __version__)),
], cwd=root, check=True)
dest = dist_root / APP_NAME
# PyInstaller stores bundle data under `_internal/`, but the application
# resolves models through `ROOT/models/<component>` with ROOT next to the
# executable. Copy the weights there explicitly and fail loudly if any file
# is missing, so a broken build never reaches the user.
MODEL_FILES = {
    "voxlock": ["onnx/v2/enroll.onnx", "onnx/v2/chunk_int8.onnx", "onnx/v2/chunk.onnx",
                "manifest.json", "README.md"],
    "pvad": ["enroll.onnx", "detector.onnx", "manifest.json", "LICENSE-APACHE-2.0.txt",
             "THIRD_PARTY_NOTICES.md", "WEIGHTS_LICENSE.md"],
}
for component, filenames in MODEL_FILES.items():
    for name in filenames:
        source = root / "models" / component / name
        if not source.is_file():
            raise SystemExit(f"Missing model file required by the build: models/{component}/{name}")
        target = dest / "models" / component / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
for name in ["README.md", "THIRD_PARTY_NOTICES.md"]:
    shutil.copy2(root / name, dest / name)
evaluation = Path("docs") / "audio-evaluation-0.7.0.md"
(dest / evaluation.parent).mkdir(exist_ok=True)
shutil.copy2(root / evaluation, dest / evaluation)
licenses = dest / "licenses"
licenses.mkdir(exist_ok=True)
inventory = []
for dist in metadata.distributions():
    package = dist.metadata["Name"]
    inventory.append(f"{package}=={dist.version}")
    for entry in dist.files or []:
        if any(word in entry.name.lower() for word in ("license", "copying", "notice", "copyright")):
            source = Path(dist.locate_file(entry))
            if source.is_file() and source.suffix.lower() not in (".py", ".pyc", ".dll", ".pyd"):
                target = licenses / package / str(entry).replace("..", "_").replace(":", "_")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.exists():
    shutil.copy2(python_license, licenses / "PYTHON_LICENSE.txt")
(dest / "build-environment.txt").write_text("\n".join(sorted(inventory)), encoding="utf-8")
print(f"Ready: {dest / (APP_NAME + '.exe')}", flush=True)
