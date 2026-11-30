"""Offline model and VB-CABLE checks shared by both launchers."""
from pathlib import Path


def self_check(report):
    import numpy as np
    from muter import __version__
    from muter.audio import Model, MODEL, SR, write_json
    from importlib.metadata import version
    result = {"app_version": __version__, "model_dir": str(MODEL), "microphone_opened": False}
    try:
        model = Model()
        model.load()
        voice = (.05 * np.sin(2 * np.pi * 180 * np.arange(SR * 3) / SR)).astype(np.float32)
        y, stats = model.process(np.zeros(SR, np.float32), voice)
        result.update({"ok": bool(len(y) == SR and np.isfinite(y).all()), "samples": len(y),
                       "onnxruntime": version("onnxruntime"), "providers": model.vl.chunk.get_providers(),
                       "processing": stats})
        from muter.pipeline import GuardedModel
        from muter.speaker_filter import SpeakerFilterModel
        for label, additional_model in (
            ("enhanced_isolation", GuardedModel(model, smooth=True)),
            ("focus_isolation", SpeakerFilterModel(model)),
            ("full_precision_isolation", Model("fp32")),
        ):
            signal, processing_stats = additional_model.process(np.zeros(SR, np.float32), voice)
            result[label] = {"samples": len(signal), "stats": processing_stats}
            result["ok"] &= bool(len(signal) == SR and np.isfinite(signal).all())
    except Exception as exc:
        result.update({"ok": False, "error": repr(exc)})
    Path(report).parent.mkdir(parents=True, exist_ok=True)
    write_json(report, result)
    return 0 if result["ok"] else 1


def check_cable(report):
    import logging
    from muter.audio import open_cable_output, windows_audio_thread
    from muter.routing import WindowsAudio

    with windows_audio_thread():
        logging.basicConfig(filename=report, filemode="w", level=logging.INFO, encoding="utf-8")
        api = WindowsAudio()
        try:
            api.cable_capture()
            api.cable_render()
        except Exception:
            logging.exception("VB-CABLE endpoints unavailable")
            return 2
        try:
            with open_cable_output(lambda data, *_: data.fill(0)):
                pass
        except Exception:
            logging.exception("VB-CABLE playback open failed")
            return 3
        logging.info("Both endpoints are active and the virtual output stream opened.")
        return 0


