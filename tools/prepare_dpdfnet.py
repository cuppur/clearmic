"""Fetch the two public files needed when upgrading a 0.6 model directory."""
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen


FILES = {
    "dpdfnet2.onnx": (
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/dpdfnet2.onnx",
        "ce35d6025fc71df0ef10d1540e1b7916837bbfe5f6896deb744508d2cad487a9",
    ),
    "LICENSE-APACHE-2.0.txt": (
        "https://raw.githubusercontent.com/ceva-ip/DPDFNet/9bd9844a227bb6aa57e55588d8d0e961fcff1c46/LICENSE",
        "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
    ),
}


def main():
    folder = Path(__file__).resolve().parents[1] / "models" / "dpdfnet"
    folder.mkdir(parents=True, exist_ok=True)
    for name, (url, expected_hash) in FILES.items():
        destination = folder / name
        if destination.exists() and sha256(destination.read_bytes()).hexdigest() == expected_hash:
            continue
        with urlopen(url, timeout=60) as response:
            data = response.read()
        if sha256(data).hexdigest() != expected_hash:
            raise ValueError(f"Checksum mismatch for {name}")
        with NamedTemporaryFile(dir=folder, delete=False) as temp:
            temp.write(data)
        Path(temp.name).replace(destination)


if __name__ == "__main__":
    main()
