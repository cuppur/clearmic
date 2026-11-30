import unittest
from unittest.mock import patch

import numpy as np

from muter.engine_ipc import Engine
from muter.realtime import ENVELOPE_POINTS, PeakEnvelope


class EngineIPCTests(unittest.TestCase):
    def test_startup_settings_work_without_audio_devices_and_require_login_opt_in(self):
        engine = Engine()
        launcher = r"C:\Program Files\ClearMic\ClearMic.exe"
        settings = {"enabled": True, "automatic": True, "current": True}
        with (
            patch("muter.engine_ipc.devices", side_effect=AssertionError("must not enumerate audio devices")),
            patch("muter.startup.desktop_preferences", return_value=settings) as preferences,
            patch("muter.startup.save") as save,
        ):
            with self.assertRaises(ValueError):
                engine.dispatch("startup_save", {"launcher": launcher, "enabled": False, "automatic": True})
            save.assert_not_called()
            self.assertEqual(
                engine.dispatch("startup_save", {"launcher": launcher, "enabled": True, "automatic": True}),
                settings,
            )
            save.assert_called_once_with(True, True, launcher)
            preferences.assert_called_once_with(launcher)

    def test_inventory_excludes_virtual_devices_but_reports_base_cable(self):
        inputs = [(1, {"name": "Microphone"}), (2, {"name": "CABLE Output (VB-Audio Virtual Cable)"})]
        outputs = [(3, {"name": "Headphones"}), (4, {"name": "CABLE Input (VB-Audio Virtual Cable)"})]
        engine = Engine()
        with patch("muter.engine_ipc.devices", return_value=(inputs, outputs, (1, 3))):
            status = engine.dispatch("status", {})
        self.assertEqual(status["inventory"], {
            "inputs": [{"id": 1, "name": "Microphone", "preferred": True}],
            "outputs": [{"id": 3, "name": "Headphones", "preferred": True}],
            "cablePresent": True,
        })
        self.assertIsNone(status["meters"])

    def test_engine_forwards_only_finite_display_metrics(self):
        engine = Engine()
        engine.session = "monitoring"
        raw = {"input": -20, "output": -40, "p95": 3, "buffer_ms": 80, "underruns": 0,
               "pcm": [1, 2], "inputEnvelope": [1500, 4000], "outputEnvelope": [0, 20]}
        engine.events.put(("meters", raw))
        engine.drain()
        engine.events.put(("meters", {**raw, "input": float("nan")}))
        engine.drain()
        self.assertEqual(engine.meters, {
            "sequence": 1, "input": -20, "output": -40, "p95": 3, "buffer_ms": 80, "underruns": 0,
            "inputEnvelope": [1500, 4000], "outputEnvelope": [0, 20],
        })

    def test_envelope_keeps_exact_buckets_across_callback_boundaries(self):
        envelope = PeakEnvelope(1000)
        envelope.push(np.array([-.8] + [0.] * 9))
        self.assertEqual(envelope.snapshot(), {"end": 0, "peaks": []})
        envelope.push(np.array([.2] * 15 + [.4] * 25))
        self.assertEqual(envelope.snapshot(), {"end": 2, "peaks": [8000, 4000]})
        envelope.push(np.zeros((ENVELOPE_POINTS + 1) * 25))
        self.assertEqual(envelope.snapshot(), {"end": ENVELOPE_POINTS + 3, "peaks": [0] * ENVELOPE_POINTS})

    def test_hidden_window_keeps_only_the_latest_meter_snapshot(self):
        engine = Engine()
        engine.events.put(("live_started", None))
        for value in range(50):
            engine.events.put(("meters", value))
        self.assertEqual(engine.events.qsize(), 1)
        self.assertEqual(engine.events.take_meter(), 49)
        self.assertIsNone(engine.events.take_meter())
