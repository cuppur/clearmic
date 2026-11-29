"""Score candidate speaker filters using public utterances, never microphone audio."""
from pathlib import Path
import argparse
import json
import sys
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.explore_isolation import fixtures
from tools.evaluate_scenarios import active_mask, score_scene, target_metrics, SR
from muter.audio import Model
from muter.speaker_filter import (BLOCK, WINDOW, GAIN_FLOOR, SIMILARITY_LOW,
                                 SIMILARITY_HIGH, SpeakerFilterModel)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output")
    parser.add_argument("--scene", action="append")
    parser.add_argument("--selective", action="store_true",
                        help="Compare the stronger focus gate with daily isolation")
    parser.add_argument("--fixture", action="append")
    args = parser.parse_args()
    if args.output is None:
        report_name = "selective-v070.json" if args.selective else "speaker-filter-final.json"
        args.output = "artifacts/evaluation/" + report_name
    model = Model("int8", threads=4)
    from muter.speaker_filter import FocusGateModel
    focus = FocusGateModel(model) if args.selective else SpeakerFilterModel(model)
    result = {"public_fixtures_only": True, "reference_disjoint_from_test": True,
              "implementation": f"muter.speaker_filter.{type(focus).__name__}.process",
              "parameters": {"similarity_low":focus.similarity_range[0],"similarity_high":focus.similarity_range[1],
                             "gain_floor":focus.stream_type.gain_floor,
                             "window_ms":WINDOW*1000//SR,"step_ms":BLOCK*1000//SR,"lookahead_ms":BLOCK*1000//SR},
              "limitations": ["Fixed public speech in synthetic mono mixtures, not population or real-room accuracy",
                              "Speaker similarity can reject weak or overlapped target speech; compare local as well as global preservation"],
              "cases": []}
    for fixture, voice, scenes in fixtures():
        if args.fixture and fixture not in args.fixture:
            continue
        # A competing talker starts first. A 320ms target interjection and a
        # later 1.12s utterance test re-entry instead of only target-first calls.
        source = scenes[0]["target"][:6*SR]
        short_size = round(.32*SR)
        energies = np.convolve(source.astype(np.float64)**2, np.ones(short_size), mode="valid")
        begin = int(np.argmax(energies))
        target = np.zeros(8*SR,np.float32)
        target[2*SR:2*SR+short_size] = source[begin:begin+short_size]
        target[5*SR:5*SR+round(1.12*SR)] = source[SR:SR+round(1.12*SR)]
        other = scenes[1]["other"][2*SR:10*SR].copy()
        noise = np.zeros_like(other)
        scale = min(1.0,.9/max(float(np.max(np.abs(target+other))),1e-8))
        scenes.append({"name":"other_then_short_target","mixture":(target+other)*scale,
                       "target":target*scale,"other":other*scale,"noise":noise})
        for scene in scenes:
            if args.scene and scene["name"] not in args.scene:
                continue
            row = {"fixture": fixture, "scene": scene["name"]}
            outputs = {}
            for label, candidate in (("baseline", model),("focus",focus)):
                y, stats = candidate.process(scene["mixture"],voice)
                outputs[label] = y
                scored = score_scene(y,scene["mixture"],scene["target"],scene["other"],scene["noise"])
                scored["processing"] = stats
                if scene["name"] == "other_then_short_target":
                    scored["short_interjection"] = target_metrics(y[2*SR:2*SR+short_size],scene["target"][2*SR:2*SR+short_size])
                    scored["target_reentry"] = target_metrics(y[5*SR:5*SR+round(1.12*SR)],scene["target"][5*SR:5*SR+round(1.12*SR)])
                row[label] = scored
            # Global gain can conceal clipped interjections. Compare the actual
            # new and baseline waveforms on each 160ms target-active interval.
            active = active_mask(scene["target"])
            local = []
            for start in range(0,len(active),2560):
                end = min(start+2560,len(active))
                if float(active[start:end].mean()) < .25:
                    continue
                mask = active[start:end]
                old_rms = float(np.sqrt(np.mean(outputs["baseline"][start:end][mask]**2)))
                new_rms = float(np.sqrt(np.mean(outputs["focus"][start:end][mask]**2)))
                change = float(20*np.log10(max(new_rms,1e-8)/max(old_rms,1e-8)))
                local.append({"start_seconds":start/SR,"end_seconds":end/SR,"additional_attenuation_db":-change})
            row["local_preservation"] = {"frames":local,
                "worst_additional_attenuation_db":max((r["additional_attenuation_db"] for r in local),default=0),
                "active_seconds_attenuated_over_9db":sum(r["end_seconds"]-r["start_seconds"] for r in local if r["additional_attenuation_db"]>9)}
            folder = "selective-audio" if args.selective else "speaker-filter-audio"
            audio_dir = ROOT / "artifacts/evaluation" / folder / fixture / scene["name"]
            audio_dir.mkdir(parents=True,exist_ok=True)
            for label,y in outputs.items():
                sf.write(audio_dir / (label+".wav"),y,SR,subtype="PCM_16")
            sf.write(audio_dir / "input.wav",scene["mixture"],SR,subtype="PCM_16")
            row["public_audio_directory"] = str(audio_dir)
            result["cases"].append(row)
            def summary(x):
                return {"gain":x.get("target",{}).get("target_gain_db"),"sdr":x.get("target",{}).get("si_sdr_db"),
                        "attenuation":x.get("target_absent_leakage",{}).get("attenuation_db"),
                        "overlap_gain":x.get("overlap",{}).get("target_gain_db"),
                        "short_gain":x.get("short_interjection",{}).get("target_gain_db"),
                        "rtf":x["processing"]["rtf"]}
            print(json.dumps({"fixture":fixture,"scene":scene["name"],"baseline":summary(row["baseline"]),"focus":summary(row["focus"])}),flush=True)
            report = ROOT / args.output
            report.parent.mkdir(parents=True,exist_ok=True)
            report.write_text(json.dumps(result, indent=2),encoding="utf-8")


if __name__ == "__main__":
    main()
