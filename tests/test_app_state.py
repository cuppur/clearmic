"""State tests without constructing Tk windows, opening a mic, or playing audio."""
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import queue
import unittest
from unittest.mock import Mock, patch

import numpy as np

from muter.legacy.app import App, FOCUS, FULL_PRECISION, ISOLATION, MODE_DESCRIPTIONS, STRONG
from muter.audio import LiveAudio
from muter.realtime import AudioBuffer


class Value:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def fake_app():
    model = SimpleNamespace(requires_voice=True)
    return SimpleNamespace(
        poll_timer=None, live=None, busy=False, paused=False, hold_pressed=False,
        ptt_var=Value(False), guard_var=Value(False), events=queue.Queue(), model=model,
        model_generation=5, model_ready=False, voice=None,
        status_var=Value("unchanged"), sync_controls=Mock(), closed=False,
        after=Mock(return_value="timer"), after_cancel=Mock(), poll=Mock(),
    )


class AppGenerationTests(unittest.TestCase):
    def test_restore_comparison_skips_damaged_latest_and_reads_legacy_metrics(self):
        app = SimpleNamespace(last_test=None, test_var=Value(), comparison_summary=App.comparison_summary)
        with TemporaryDirectory() as directory, patch("muter.legacy.app.DATA", Path(directory)):
            for name, metrics in (("20250101", '{"audio_seconds":12,"backend":"voxlock"}'),
                                  ("20250102", "{")):
                folder = Path(directory, "tests", name)
                folder.mkdir(parents=True)
                (folder / "original.wav").touch()
                (folder / "processed.wav").touch()
                (folder / "metrics.json").write_text(metrics, encoding="utf-8")
            with self.assertLogs(level="WARNING"):
                App.restore_test(app)
            self.assertEqual(app.last_test.name, "20250101")
            self.assertIn("voxlock", app.test_var.get())

    def test_desktop_and_tray_share_only_the_four_retained_modes(self):
        self.assertEqual(tuple(MODE_DESCRIPTIONS), (ISOLATION, FOCUS, STRONG, FULL_PRECISION))
        app = SimpleNamespace(closed=False, busy=False, quality_var=Value(ISOLATION), change_model=Mock())
        for mode in ("环境降噪", "强力环境降噪", "专注隔离"):
            with self.subTest(mode=mode):
                App.choose_tray_mode(app, mode)
                self.assertEqual(app.quality_var.get(), ISOLATION)
        app.change_model.assert_not_called()

    def test_focus_mode_wraps_shared_extractor_without_changing_daily_mode(self):
        base, filtered = Mock(), Mock()
        app = SimpleNamespace(quality_var=Value(FOCUS), models={"int8": base},
                              model_ready=True, status_var=Value(),
                              sync_controls=Mock(), start_model_load=Mock())
        with patch("muter.speaker_filter.SpeakerFilterModel", return_value=filtered) as factory:
            App.change_model(app)
        factory.assert_called_once_with(base)
        self.assertIs(app.model, filtered)
        self.assertFalse(app.model_ready)
        app.start_model_load.assert_called_once()

        app.quality_var.set(ISOLATION)
        App.change_model(app)
        self.assertIs(app.model, base)
        self.assertIs(app.models["int8"], base)

    def test_stale_ready_and_error_are_ignored_without_modal(self):
        for kind in ["model_ready", "model_error"]:
            for same_model in [False, True]:
                with self.subTest(kind=kind, same_model=same_model):
                    app = fake_app()
                    source = app.model if same_model else SimpleNamespace(requires_voice=True)
                    generation = 4 if same_model else 5
                    payload = (source, generation, .1 if kind == "model_ready" else "old model failed")
                    app.events.put((kind, payload))
                    with patch("muter.legacy.app.messagebox.showerror") as modal:
                        App.poll(app)
                    self.assertFalse(app.model_ready)
                    self.assertEqual(app.status_var.get(), "unchanged")
                    app.sync_controls.assert_not_called()
                    modal.assert_not_called()

    def test_current_ready_updates_state_without_modal(self):
        app = fake_app()
        app.events.put(("model_ready", (app.model, app.model_generation, .1)))
        with patch("muter.legacy.app.messagebox.showerror") as modal:
            App.poll(app)
        self.assertTrue(app.model_ready)
        app.sync_controls.assert_called_once()
        modal.assert_not_called()

    def test_current_model_error_revokes_readiness_and_updates_controls(self):
        app = fake_app()
        app.model_ready = True
        app.events.put(("model_error", (app.model, app.model_generation, "模型不可用")))
        with patch("muter.legacy.app.messagebox.showerror") as modal:
            App.poll(app)
        self.assertFalse(app.model_ready)
        self.assertEqual(app.status_var.get(), "模型不可用")
        app.sync_controls.assert_called_once()
        modal.assert_called_once_with("模型未就绪", "模型不可用")

    def test_ready_model_prompts_for_voice_enrollment(self):
        app = fake_app()
        app.events.put(("model_ready", (app.model, app.model_generation, .1)))
        with patch("muter.legacy.app.messagebox.showerror"):
            App.poll(app)
        self.assertEqual(app.status_var.get(), "请先录入本人声音。")

    def test_model_loader_uses_explicit_model_and_generation(self):
        app = fake_app()
        requested = Mock()
        App._load_model(app, requested, 3)
        requested.load.assert_called_once()
        kind, payload = app.events.get_nowait()
        self.assertEqual(kind, "model_ready")
        self.assertIs(payload[0], requested)
        self.assertEqual(payload[1], 3)

    def test_failed_loader_error_retains_requested_generation(self):
        app = fake_app()
        requested = Mock()
        requested.load.side_effect = ValueError("invalid model")
        with self.assertLogs(level="ERROR"):
            App._load_model(app, requested, 3)
        kind, payload = app.events.get_nowait()
        self.assertEqual(kind, "model_error")
        self.assertIs(payload[0], requested)
        self.assertEqual(payload[1], 3)


class BackendTransmitTests(unittest.TestCase):
    def make_live(self, callback):
        live = LiveAudio(Mock(), None, 0, 1, queue.Queue(), transmit_allowed=callback)
        live.output_rate = 16000
        live.buffer = AudioBuffer(1024)
        live.prefill = 0
        live.ready = True
        return live

    def test_backend_observes_permission_changes_without_gui_polling(self):
        permission = [True]
        live = self.make_live(lambda: permission[0])
        self.assertTrue(live.can_transmit())
        live._input(np.full((160, 1), .5, np.float32), 160, None, False)
        self.assertTrue(live.input_queue.get_nowait()[2])
        permission[0] = False
        live._input(np.full((160, 1), .5, np.float32), 160, None, False)
        self.assertFalse(live.input_queue.get_nowait()[2])
        live.buffer.push(np.ones(160, np.float32))
        output = np.ones((160, 2), np.float32)
        live._output(output, 160, None, False)
        np.testing.assert_array_equal(output, np.zeros_like(output))

    def test_callback_failure_and_explicit_stop_fail_closed(self):
        def failure():
            raise RuntimeError("permission source unavailable")
        live = self.make_live(failure)
        self.assertFalse(live.can_transmit())
        live.buffer.push(np.ones(160, np.float32))
        output = np.ones((160, 2), np.float32)
        live._output(output, 160, None, False)
        self.assertTrue(np.all(output == 0))
        live.transmit_allowed = lambda: True
        live.muted.set()
        self.assertFalse(live.can_transmit())
        live.muted.clear()
        live.stop()
        self.assertFalse(live.can_transmit())


if __name__ == "__main__":
    unittest.main()
