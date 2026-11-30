"""File and capture jobs for the desktop audio service."""
from datetime import datetime
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile, mkdtemp

import numpy as np
import sounddevice as sd
import soundfile as sf
import soxr

from .audio import SR, dbfs, devices, load_voice, record, stream_config, write_json
from .device_policy import choose


def save_voice(profile, source, cancel):
    voice, report = load_voice(source, with_report=True)
    profile.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=profile.parent, suffix=".wav", delete=False) as temp:
        candidate = Path(temp.name)
    try:
        sf.write(candidate, voice, SR, subtype="PCM_16")
        if cancel.is_set():
            raise InterruptedError()
        candidate.replace(profile)
    finally:
        candidate.unlink(missing_ok=True)
    return report


def enroll(profile, index, cancel, progress):
    audio = record(index, 8, cancel, lambda seconds, _: progress(f"正在录入 {seconds:.1f} / 8 秒"))
    profile.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=profile.parent, suffix=".wav", delete=False) as temp:
        candidate = Path(temp.name)
    try:
        sf.write(candidate, audio, SR, subtype="PCM_16")
        return save_voice(profile, candidate, cancel)
    finally:
        candidate.unlink(missing_ok=True)


def find_comparison(directory):
    if not directory.is_dir():
        return None
    for folder in sorted(directory.iterdir(), reverse=True):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        if all((folder / name).is_file() for name in ("original.wav", "processed.wav", "metrics.json")):
            return folder
    return None


def comparison(directory, profile, model, mode, cancel, progress, *, source=None, index=None):
    voice, report = load_voice(profile, with_report=True)
    if source is None:
        native, rate = record(index, 12, cancel, lambda seconds, _: progress(f"正在录制 {seconds:.1f} / 12 秒"), native=True)
    else:
        if sf.info(source).duration > 120:
            raise ValueError("测试录音最长 2 分钟。")
        data, rate = sf.read(source, dtype="float32", always_2d=True)
        native = data.mean(axis=1)
    audio = soxr.resample(native, rate, SR).astype(np.float32) if rate != SR else native
    if not np.isfinite(audio).all() or dbfs(audio) < -60:
        raise ValueError("声音过低或无效，请检查录音。")
    progress("正在处理对比录音…")
    model.load()
    result, stats = model.process(audio, voice, cancel, lambda fraction: progress(f"正在处理 {fraction:.0%}"))
    if cancel.is_set():
        raise InterruptedError()
    directory.mkdir(parents=True, exist_ok=True)
    stage = Path(mkdtemp(prefix=".partial-", dir=directory))
    folder = directory / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    try:
        sf.write(stage / "original.wav", native, rate, subtype="PCM_16")
        sf.write(stage / "model-input.wav", audio, SR, subtype="PCM_16")
        sf.write(stage / "processed.wav", result, SR, subtype="PCM_16")
        write_json(stage / "metrics.json", {**stats, "original_sample_rate": int(rate), "mode": mode})
        write_json(stage / "reference-quality.json", report)
        if cancel.is_set():
            raise InterruptedError()
        stage.rename(folder)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return folder


def play(path, cancel):
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    _, outputs, defaults = devices(refresh=True)
    output = choose(outputs, defaults[1])
    target, channels = stream_config(output, "output")
    audio = data.mean(axis=1)
    if target != rate:
        audio = soxr.resample(audio, rate, target).astype(np.float32)
    audio = np.repeat(audio[:, None], channels, axis=1)
    with sd.OutputStream(device=output, samplerate=target, channels=channels, dtype="float32") as stream:
        block = round(target * .04)
        for offset in range(0, len(audio), block):
            if cancel.is_set():
                raise InterruptedError()
            stream.write(audio[offset:offset + block])
