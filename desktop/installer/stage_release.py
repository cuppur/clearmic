"""Add the runtime models and license notices to the frozen engine."""
from importlib import metadata
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[2]
MODELS = {
    "voxlock": ("onnx/v2/enroll.onnx", "onnx/v2/chunk_int8.onnx", "onnx/v2/chunk.onnx",
                "manifest.json", "README.md"),
    "pvad": ("enroll.onnx", "detector.onnx", "manifest.json", "LICENSE-APACHE-2.0.txt",
             "THIRD_PARTY_NOTICES.md", "WEIGHTS_LICENSE.md"),
}


def stage(engine):
    if not (engine / "ClearMicEngine.exe").is_file():
        raise FileNotFoundError(engine / "ClearMicEngine.exe")
    for component, files in MODELS.items():
        for name in files:
            relative = Path("models") / component / name
            target = engine / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, target)

    inventory = []
    for distribution in metadata.distributions():
        package = distribution.metadata["Name"]
        inventory.append(f"{package}=={distribution.version}")
        for entry in distribution.files or ():
            if not any(label in entry.name.lower() for label in ("license", "copying", "notice", "copyright")):
                continue
            file = Path(distribution.locate_file(entry))
            if file.is_file() and file.suffix.lower() not in (".py", ".pyc", ".dll", ".pyd"):
                relative = str(entry).replace("..", "_").replace(":", "_")
                target = engine / "licenses" / package / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file, target)
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", engine / "licenses" / "PYTHON_LICENSE.txt")
    (engine / "build-environment.txt").write_text("\n".join(sorted(inventory)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
