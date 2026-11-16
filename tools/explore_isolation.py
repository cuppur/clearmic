"""Compare local isolation candidates on held-out public speech, without a mic."""
from pathlib import Path
import argparse
import json
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.evaluate_scenarios import (SR, ReferencePrimedStream, build_scenarios,
                                     load_mandarin, read_audio, score_scene)
from muter.audio import Model
from voxlock.core import fit_sample


def fixtures():
    directory = ROOT / "artifacts" / "validation"
    voice, scenes = build_scenarios(read_audio(directory / "target.ogg"),
                                   read_audio(directory / "interferer.ogg"))
    yield "English", fit_sample(voice), scenes
    for speaker in ("SSB0016", "SSB0246"):
        ref, target, other, _ = load_mandarin(directory / "chinese", speaker)
        voice, scenes = build_scenarios(target, other, reference=ref)
        yield speaker, fit_sample(voice), scenes


def process(stream, audio):
    start = time.perf_counter()
    output = [stream.push(audio[i:i + 640]) for i in range(0, len(audio), 640)]
    output.append(stream.flush())
    y = np.concatenate(output)
    if len(y) != len(audio) or not np.isfinite(y).all():
        raise RuntimeError("Invalid candidate output")
    return np.clip(y, -.98, .98), (time.perf_counter() - start) / (len(audio) / SR)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="artifacts/evaluation/isolation-exploration.json")
    parser.add_argument("--scene", action="append")
    parser.add_argument("--fixture", action="append")
    args = parser.parse_args()
    model = Model("int8", threads=4)
    model.load()
    result = {"public_fixtures_only": True, "reference_disjoint_from_test": True,
              "limitations": ["Fixed public speakers and synthetic mono mixes; not room or population accuracy",
                              "Reference priming may carry state across speaker transitions; compare target preservation"],
              "cases": []}
    for name, voice, scenes in fixtures():
        if args.fixture and name not in args.fixture:
            continue
        for scene in scenes:
            if args.scene and scene["name"] not in args.scene:
                continue
            case = {"fixture": name, "scenario": scene["name"], "variants": {}}
            for candidate in ("baseline", "primed", "guarded", "primed_guarded"):
                if candidate == "baseline":
                    stream = model.stream(voice)
                elif candidate == "primed":
                    stream = ReferencePrimedStream(model.stream(voice), voice)
                else:
                    from muter.pipeline import GatedStream, BLOCK, SOFT_WINDOW_BLOCKS
                    from muter.pvad import Guard
                    enhancer = model.stream(voice)
                    if candidate == "primed_guarded":
                        enhancer = ReferencePrimedStream(enhancer, voice)
                    stream = GatedStream(enhancer, Guard(voice, window_samples=BLOCK * SOFT_WINDOW_BLOCKS), smooth=True)
                y, rtf = process(stream, scene["mixture"])
                score = score_scene(y, scene["mixture"], scene["target"], scene["other"], scene["noise"])
                score["rtf"] = rtf
                case["variants"][candidate] = score
                print(json.dumps({"fixture": name, "scenario": scene["name"], "candidate": candidate,
                                  "target_gain": score.get("target", {}).get("target_gain_db"),
                                  "sdr": score.get("target", {}).get("si_sdr_db"),
                                  "attenuation": score.get("target_absent_leakage", {}).get("attenuation_db"),
                                  "rtf": rtf}), flush=True)
            result["cases"].append(case)
            dest = ROOT / args.output
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
