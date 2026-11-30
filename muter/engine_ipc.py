"""Private standard-I/O interface to the existing audio engine (protocol 1)."""
import json
import logging
import math
import os
import queue
import sys
import threading
from pathlib import Path

from . import __version__
from .audio import DATA, PROFILE, LiveAudio, devices, load_voice, windows_audio_thread
from .device_policy import base_cable, choose_monitor, names, virtual
from .realtime import LiveSettings
from .processing_modes import MODE_IDS, model_for
from . import workspace_audio


class EngineEvents(queue.Queue):
    """Keep only the latest meter snapshot while the window is in the tray."""

    def __init__(self):
        super().__init__()
        self.meter_lock = threading.Lock()
        self.meter = None

    def put(self, item, block=True, timeout=None):
        if item[0] == "meters":
            with self.meter_lock:
                self.meter = item[1]
            return
        super().put(item, block, timeout)

    def take_meter(self):
        with self.meter_lock:
            meter, self.meter = self.meter, None
        return meter


class Engine:
    def __init__(self):
        self.bases = {}
        self.live = None
        self.events = EngineEvents()
        self.session = "idle"
        self.output_name = None
        self.original = False
        self.paused = False
        self.kind = None
        self.mode = None
        self.meters = None
        self.sequence = 0
        self.error = None
        self.inventory = None
        self.worker = None
        self.job = None
        self.job_cancel = threading.Event()
        self.notice = None
        self.voice_report = None
        self.comparisons = DATA / "tests"
        self.latest = workspace_audio.find_comparison(self.comparisons)
        self.recovering = False

    def require_idle(self):
        if self.live is not None or self.job is not None:
            raise RuntimeError("请先结束当前音频操作。")

    def run_job(self, message, operation):
        self.require_idle()
        self.job_cancel = threading.Event()
        cancel = self.job_cancel
        self.job, self.notice, self.error = message, None, None

        def work():
            try:
                with windows_audio_thread():
                    result = operation(cancel, lambda text: self.events.put(("job_progress", text)))
                self.events.put(("job_done", result))
            except InterruptedError:
                self.events.put(("job_done", ("notice", "操作已取消。")))
            except Exception as exc:
                logging.exception("Desktop audio job failed")
                self.events.put(("job_done", ("error", str(exc))))

        self.worker = threading.Thread(target=work, daemon=True, name="clearmic-audio-job")
        self.worker.start()

    def drain(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "live_started" and self.session == "starting":
                self.session = "monitoring"
            elif kind in ("capture_recovering", "capture_recovered"):
                self.recovering = kind == "capture_recovering"
            elif kind == "live_stopped":
                self.error = value
            elif kind == "job_progress":
                self.job = value
            elif kind == "job_done":
                self.job = None
                attr, result = value
                if attr == "latest":
                    self.notice = "对比录音已保存。"
                elif attr == "voice_report":
                    self.notice = "本人声音样本已保存。"
                elif attr == "voice_quality":
                    attr = "voice_report"
                    self.notice = "样本质量报告已更新。"
                setattr(self, attr, result)
        meter = self.events.take_meter()
        if meter is not None and self.session == "monitoring":
            keys = ("input", "output", "p95", "buffer_ms", "underruns")
            if all(math.isfinite(meter[key]) for key in keys):
                self.sequence += 1
                self.meters = {"sequence": self.sequence, **{key: meter[key] for key in keys}}
                for key in ("inputEnvelope", "outputEnvelope"):
                    if key in meter:
                        self.meters[key] = meter[key]
        if self.live and not self.live.thread.is_alive():
            self.error = self.error or self.live.error
            self.live = None
            self.session = "idle"
            self.output_name = self.meters = None
            self.original = False
            self.paused = False
            self.recovering = False
            self.kind = self.mode = None

    def refresh(self, reinitialize=False):
        self.require_idle()
        inputs, outputs, defaults = devices(refresh=reinitialize)
        self.inventory = {
            "inputs": [{"id": index, "name": info["name"], "preferred": index == defaults[0]}
                       for index, info in inputs if not virtual(info["name"])],
            "outputs": [{"id": index, "name": info["name"], "preferred": index == defaults[1]}
                        for index, info in outputs if not virtual(info["name"])],
            "cablePresent": (any(base_cable(info["name"], "capture") for _, info in inputs)
                             and any(base_cable(info["name"], "render") for _, info in outputs)),
        }
        return inputs, outputs

    def input_devices(self, input_id):
        if type(input_id) is not int:
            raise ValueError("请选择可用的实体麦克风。")
        if self.inventory is None:
            self.refresh()
        selected = next((device for device in self.inventory["inputs"] if device["id"] == input_id), None)
        if selected is None:
            raise ValueError("请选择可用的实体麦克风。")
        inputs, outputs, _ = devices()
        if names(inputs, input_id) != selected["name"]:
            raise RuntimeError("麦克风列表已变化，请刷新设备后重试。")
        return selected, outputs

    def start(self, input_id, mode, conference=False, buffer=80):
        self.require_idle()
        if not PROFILE.is_file():
            raise RuntimeError("请先录入或导入本人声音。")
        selected, outputs = self.input_devices(input_id)
        if conference:
            from .routing import WindowsAudio
            endpoint = WindowsAudio()
            endpoint.cable_capture()
            endpoint.cable_render()
            output = None
        else:
            output = choose_monitor(outputs, selected["name"])
        voice = load_voice(PROFILE)
        model = model_for(MODE_IDS[mode], self.bases)
        model.load()
        self.live = LiveAudio(model, voice, input_id, output, self.events,
                              LiveSettings(buffer, 20 if buffer == 60 else 40), monitor_only=not conference,
                              conference_output=conference, envelopes=True)
        self.session = "starting"
        self.kind = "conference" if conference else "monitor"
        self.mode = mode
        self.error = None
        self.output_name = "CABLE Output" if conference else names(outputs, output)
        self.live.start()

    def stop(self):
        if self.live is not None:
            self.session = "stopping"
            self.meters = None
            self.live.stop()

    def dispatch(self, command, args):
        if command in ("startup_get", "startup_save"):
            from .startup import desktop_preferences, save
            launcher = args["launcher"]
            if command == "startup_save":
                enabled, automatic = args["enabled"], args["automatic"]
                if type(enabled) is not bool or type(automatic) is not bool or automatic and not enabled:
                    raise ValueError("请先启用登录启动，再开启自动会议降噪。")
                save(enabled, automatic, launcher)
            return desktop_preferences(launcher)
        self.drain()
        if self.inventory is None and command != "refresh":
            self.refresh()
        if command == "refresh":
            self.refresh(reinitialize=True)
        elif command in ("start_monitor", "start_conference"):
            if type(args.get("inputId")) is not int:
                raise ValueError("麦克风编号无效。")
            mode = args.get("mode", "int8")
            if not isinstance(mode, str) or mode not in MODE_IDS:
                raise ValueError("未知的声音处理模式。")
            buffer = args.get("buffer", 80)
            if type(buffer) is not int or buffer not in (60, 80, 160):
                raise ValueError("无效的音频设置。")
            self.start(args["inputId"], mode, conference=command == "start_conference", buffer=buffer)
        elif command == "stop_monitor":
            self.stop()
            self.job_cancel.set()
        elif command in ("monitor_source", "conference_source"):
            if type(args.get("original")) is not bool:
                raise ValueError("试听来源无效。")
            expected = "monitor" if command == "monitor_source" else "conference"
            if self.session != "monitoring" or self.kind != expected:
                raise RuntimeError("当前会话尚未就绪。")
            self.original = args["original"]
            if expected == "monitor":
                self.live.set_monitor_original(self.original)
            else:
                self.live.set_conference_original(self.original)
        elif command == "conference_pause":
            if type(args.get("paused")) is not bool:
                raise ValueError("传声状态无效。")
            if self.session != "monitoring" or self.kind != "conference":
                raise RuntimeError("会议麦克风尚未就绪。")
            self.paused = args["paused"]
            if self.paused:
                self.live.muted.set()
            else:
                self.live.muted.clear()
        elif command == "job_cancel":
            self.job_cancel.set()
        elif command == "voice_enroll":
            self.require_idle()
            self.input_devices(args.get("inputId"))
            self.run_job("准备录入本人声音…", lambda cancel, progress:
                         ("voice_report", workspace_audio.enroll(PROFILE, args["inputId"], cancel, progress)))
        elif command == "voice_import":
            self.run_job("正在检查声音样本…", lambda cancel, _:
                         ("voice_report", workspace_audio.save_voice(PROFILE, args["path"], cancel)))
        elif command == "voice_report":
            self.run_job("正在分析本人声音…", lambda cancel, _:
                         ("voice_quality", load_voice(PROFILE, with_report=True)[1]))
        elif command == "voice_remove":
            self.require_idle()
            PROFILE.unlink(missing_ok=True)
            self.voice_report, self.notice = None, "声音样本已移除。"
        elif command in ("comparison_record", "comparison_import", "comparison_repeat"):
            self.require_idle()
            if not PROFILE.is_file():
                raise RuntimeError("请先录入或导入本人声音。")
            mode = MODE_IDS[args["mode"]]
            index, source = None, None
            if command == "comparison_record":
                index = args.get("inputId")
                self.input_devices(index)
            elif command == "comparison_import":
                source = args["path"]
            elif self.latest:
                source = self.latest / "original.wav"
            else:
                raise RuntimeError("还没有对比录音。")
            model = model_for(mode, self.bases)
            self.run_job("准备对比录音…", lambda cancel, progress:
                         ("latest", workspace_audio.comparison(self.comparisons, PROFILE, model, mode, cancel,
                                                               progress, source=source, index=index)))
        elif command in ("comparison_raw", "comparison_processed", "comparison_folder"):
            if not self.latest:
                raise RuntimeError("还没有对比录音。")
            if command == "comparison_folder":
                os.startfile(self.latest)
            else:
                path = self.latest / ("original.wav" if command == "comparison_raw" else "processed.wav")
                self.run_job("正在播放…", lambda cancel, _: (workspace_audio.play(path, cancel),
                                                              ("notice", "播放完成。"))[1])
        elif command == "diagnostics_export":
            from .diagnostics import export_bundle
            if self.live is None:
                self.run_job("正在导出诊断…", lambda cancel, _: ("notice", f"已导出 {export_bundle(DATA).name}。"))
            else:
                self.notice = f"已导出 {export_bundle(DATA).name}。"
        elif command != "status":
            raise ValueError("未知的音频引擎命令。")

        return {"appVersion": __version__, "profilePresent": PROFILE.is_file(), "inventory": self.inventory,
                "session": self.session, "kind": self.kind, "mode": self.mode,
                "monitorOutput": self.output_name, "original": self.original, "paused": self.paused,
                "meters": self.meters, "error": self.error, "job": self.job, "notice": self.notice,
                "comparison": self.latest.name if self.latest else None, "voiceReport": self.voice_report,
                "recovering": self.recovering}


def serve():
    if sys.stdin is None or sys.stdout is None:
        raise RuntimeError("音频引擎需要由宿主通过标准输入和输出启动。")
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n", line_buffering=True)
    engine = Engine()
    try:
        with windows_audio_thread():
            for line in sys.stdin:
                request_id = None
                try:
                    request = json.loads(line)
                    if not isinstance(request, dict) or request.get("version") != 1:
                        raise ValueError("音频引擎协议版本不兼容。")
                    request_id = request["id"]
                    data = engine.dispatch(request["command"], request.get("args", {}))
                    response = {"status": data}
                except (KeyError, ValueError, RuntimeError, OSError) as error:
                    response = {"error": str(error)}
                except Exception:
                    logging.exception("Engine IPC command failed")
                    response = {"error": "音频引擎操作失败。"}
                print(json.dumps({"version": 1, "id": request_id, **response}, ensure_ascii=False, allow_nan=False),
                      flush=True)
    finally:
        engine.stop()
        engine.job_cancel.set()
        if engine.live is not None:
            engine.live.thread.join(timeout=4)
        if engine.worker is not None:
            engine.worker.join(timeout=4)


if __name__ == "__main__":
    serve()
