import unittest
from unittest.mock import patch

from muter.legacy.motion import MotionController, mix_color, system_animations_enabled


class FakeRoot:
    def __init__(self):
        self.now = 0.0
        self.serial = 0
        self.pending = {}
        self.cancelled = []

    def after(self, delay, callback):
        self.serial += 1
        token = f"timer-{self.serial}"
        self.pending[token] = (self.now + delay / 1000, callback)
        return token

    def after_cancel(self, token):
        self.cancelled.append(token)
        self.pending.pop(token, None)

    def advance(self, milliseconds):
        end = self.now + milliseconds / 1000
        while self.pending:
            token, (due, callback) = min(self.pending.items(), key=lambda pair: pair[1][0])
            if due > end:
                break
            self.now = due
            self.pending.pop(token)
            callback()
        self.now = end


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.root = FakeRoot()
        self.motion = MotionController(self.root, enabled=True, clock=lambda: self.root.now)

    def test_completes_at_exact_end_and_releases_timer(self):
        values = []
        self.motion.tween("hover", 100, values.append, start=2, end=10)
        self.assertEqual(values, [2])
        self.root.advance(50)
        self.assertGreater(values[-1], 6)  # Ease-out is ahead of linear motion.
        self.assertLess(values[-1], 10)
        self.root.advance(100)
        self.assertEqual(values[-1], 10)
        self.assertTrue(all(a <= b for a, b in zip(values, values[1:])))
        self.assertFalse(self.root.pending)
        self.assertFalse(self.motion._active)

    def test_replacing_key_cancels_old_timer_and_stale_callback(self):
        old, new = [], []
        self.motion.tween("hover", 100, old.append)
        stale_callback = next(iter(self.root.pending.values()))[1]
        self.root.advance(16)
        self.motion.tween("hover", 40, new.append, start=.7, end=0)
        previous = old.copy()
        stale_callback()
        self.root.advance(100)
        self.assertEqual(old, previous)
        self.assertEqual(new[0], .7)
        self.assertEqual(new[-1], 0)
        self.assertEqual(len(self.root.cancelled), 1)

    def test_cancel_and_close_remove_every_timer(self):
        values = []
        self.motion.tween("first", 100, values.append)
        self.motion.tween("second", 100, values.append)
        self.motion.cancel("first")
        self.assertEqual(len(self.root.pending), 1)
        self.motion.close()
        self.motion.close()
        before = values.copy()
        self.motion.tween("third", 100, values.append)
        self.root.advance(500)
        self.assertEqual(values, before)
        self.assertFalse(self.root.pending)

    def test_disabled_or_instant_motion_sets_final_state_synchronously(self):
        for enabled, duration in ((False, 100), (True, 0)):
            with self.subTest(enabled=enabled, duration=duration):
                values = []
                motion = MotionController(self.root, enabled=enabled)
                motion.tween("hover", duration, values.append, start=1, end=.25)
                self.assertEqual(values, [.25])
                self.assertFalse(self.root.pending)

    def test_disabling_animation_during_transition_finishes_on_next_frame(self):
        values = []
        self.motion.tween("hover", 100, values.append)
        self.motion.enabled = False
        self.root.advance(16)
        self.assertEqual(values[-1], 1)
        self.assertFalse(self.root.pending)

    def test_update_can_replace_itself_without_resurrecting_old_timer(self):
        values = []

        def update(value):
            values.append(value)
            if value > 0:
                self.motion.tween("hover", 0, values.append, end=7)

        self.motion.tween("hover", 100, update)
        self.root.advance(100)
        self.assertEqual(values[-1], 7)
        self.assertFalse(self.root.pending)

    def test_invalid_duration_or_values_rejected(self):
        for duration, start, end in ((-1, 0, 1), (float("nan"), 0, 1), (100, float("inf"), 1)):
            with self.assertRaises(ValueError):
                self.motion.tween("hover", duration, lambda _: None, start, end)

    def test_default_preference_is_read_without_overriding_explicit_setting(self):
        with patch("muter.legacy.motion.system_animations_enabled", return_value=False) as read:
            self.assertFalse(MotionController(self.root).enabled)
            self.assertTrue(MotionController(self.root, enabled=True).enabled)
            self.assertEqual(read.call_count, 1)
        with patch("muter.legacy.motion.sys.platform", "linux"):
            self.assertTrue(system_animations_enabled())


class ColorTests(unittest.TestCase):
    def test_hex_endpoints_interpolation_and_clamping(self):
        self.assertEqual(mix_color("#123", "#ffffff", 0), "#112233")
        self.assertEqual(mix_color("#000000", "#FFFFFF", .5), "#808080")
        self.assertEqual(mix_color("#123456", "#abcdef", 2), "#abcdef")
        self.assertEqual(mix_color("#123456", "#abcdef", -1), "#123456")

    def test_invalid_colors_and_nonfinite_fraction_rejected(self):
        for color in ("red", "#12", "#ggg", "#12345z", None):
            with self.assertRaises(ValueError):
                mix_color(color, "#ffffff", .5)
        with self.assertRaises(ValueError):
            mix_color("#000", "#fff", float("nan"))


if __name__ == "__main__":
    unittest.main()
