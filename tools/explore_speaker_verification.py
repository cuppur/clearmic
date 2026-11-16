"""Investigate identity consistency of extracted public speech; no mic access."""
from pathlib import Path
import json
import sys
import time
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.explore_isolation import fixtures, process
from tools.evaluate_scenarios import active_mask
from muter.audio import Model
from muter.pvad import Guard, fbank


def main():
    model = Model("int8", threads=4)
    models = Guard.load_models(threads=4)
    records = []
    for fixture, ref, scenes in fixtures():
        anchor = models.enroll.run(None, {"fbank": fbank(ref)[None]})[0][0]
        for scene in scenes:
            if scene["name"] not in ("target_only", "other_only", "overlap_equal", "quiet_target_12db"):
                continue
            y, rtf = process(model.stream(ref), scene["mixture"])
            labels = active_mask(scene["target"])
            frames = []
            for start in range(0, len(y), 10240):
                end = min(start + 10240, len(y))
                window_start = max(0, end - 17920)
                window = y[window_start:end]
                t = time.perf_counter()
                embedding = models.enroll.run(None, {"fbank": fbank(window)[None]})[0][0]
                score = float(np.dot(anchor, embedding) / (np.linalg.norm(anchor) * np.linalg.norm(embedding) + 1e-12))
                frames.append({"start": start / 16000, "end": end / 16000, "cosine": score,
                               "target_fraction": float(labels[window_start:end].mean()),
                               "processing_ms": (time.perf_counter() - t) * 1000})
            result = {"fixture": fixture, "scene": scene["name"], "frames": frames}
            records.append(result)
            print(json.dumps(result), flush=True)
            (ROOT / "artifacts/evaluation/speaker-verification-exploration.json").write_text(json.dumps(records, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
