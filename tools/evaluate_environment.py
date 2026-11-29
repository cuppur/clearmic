"""Compare the shipping 16 kHz environment modes on deterministic public-speech mixtures."""
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from muter.denoise import DPDFNetModel, GTCRNModel
from tools.evaluate_scenarios import SR, active_mask, level_db, normalize, read_audio, rms, target_metrics


def scenes(fixture, seed):
    speech_file = read_audio(str(ROOT / "artifacts/validation" / fixture))
    target = np.zeros(10 * SR, np.float32)
    for start, end, source in ((1, 3, 1), (5, 7, 6), (8, 9, 9)):
        target[start*SR:end*SR] = speech_file[source*SR:(source+end-start)*SR]
    active = active_mask(target)
    target *= .08 / rms(target[active])
    pause = np.zeros_like(active)
    for start, end in ((.34, 1), (3.25, 5), (7.25, 8), (9.25, 10)):
        pause[round(start*SR):round(end*SR)] = True
    rng = np.random.default_rng(seed)
    t = np.arange(len(target)) / SR
    broadband = np.convolve(rng.standard_normal(len(t)+30), np.ones(31)/31, "valid")
    fan = normalize(broadband + .06*np.sin(2*np.pi*(80*t+.4*np.sin(t*1.2))) + .015*rng.standard_normal(len(t)), .026)
    keys = np.zeros_like(target)
    decay = np.arange(450)/SR
    for i in range(500, len(t)-800, 1600):
        start = i + rng.integers(0, 450)
        strike = np.sin(2*np.pi*rng.uniform(1800,4000)*decay) + rng.standard_normal(len(decay))
        keys[start:start+len(decay)] = .21*np.exp(-150*decay)*strike
    for name, voice, noise in (("fan", target, fan), ("keys", target, keys),
                               ("quiet_office", target*.25, .6*fan+.65*keys),
                               ("clean_quiet", target*.2, np.zeros_like(target))):
        mix = voice + noise
        gain = min(1., .89/np.max(abs(mix)))
        yield name, (mix*gain).astype(np.float32), voice*gain, active, pause


def main():
    cases = []
    models = [GTCRNModel(), DPDFNetModel()]
    fixtures = ("target.ogg", "chinese/SSB0016-clean.wav", "chinese/SSB0246-clean.wav", "interferer.ogg")
    for seed, fixture in enumerate(fixtures, 594):
        for scene, mix, voice, active, pause in scenes(fixture, seed):
            row = {"fixture": fixture, "scene": scene}
            for model in models:
                y, stats = model.process(mix)
                row[model.backend] = {**target_metrics(y[active], voice[active]),
                                      "pause_dbfs": level_db(y[pause]), "rtf": stats["rtf"]}
            cases.append(row)
    report = ROOT / "artifacts/evaluation/environment-v070.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(cases, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
