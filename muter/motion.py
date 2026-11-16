"""Small, cancellable Tk transitions that respect system animation settings."""
from __future__ import annotations

import ctypes
import math
import sys
import time


def system_animations_enabled():
    """Read Windows' client-area animation preference; enable on other OSes."""
    if sys.platform != "win32":
        return True
    enabled = ctypes.c_int(1)  # BOOL, including on 64-bit Windows.
    try:
        success = ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, ctypes.byref(enabled), 0,  # SPI_GETCLIENTAREAANIMATION
        )
    except (AttributeError, OSError):
        return True
    return bool(enabled.value) if success else True


def mix_color(a, b, t):
    """Interpolate two #RGB or #RRGGBB colors, clamping a finite fraction."""
    t = float(t)
    if not math.isfinite(t):
        raise ValueError("Color interpolation fraction must be finite")
    t = max(0.0, min(1.0, t))

    def channels(color):
        if not isinstance(color, str) or not color.startswith("#"):
            raise ValueError("Colors must use #RGB or #RRGGBB notation")
        value = color[1:]
        if len(value) == 3:
            value = "".join(char * 2 for char in value)
        if len(value) != 6 or any(char not in "0123456789abcdefABCDEF" for char in value):
            raise ValueError("Colors must use #RGB or #RRGGBB notation")
        return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))

    first, second = channels(a), channels(b)
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(first, second))


class MotionController:
    """Keyed ease-out transitions scheduled only through the supplied Tk root.

    ``update`` receives the interpolated value, including the initial and exact
    final values. Reusing a key cancels its earlier transition. Call ``close``
    before destroying the owning UI. ``clock`` is injectable for device-free
    tests and otherwise uses monotonic time in seconds.
    """
    FRAME_MS = 16

    def __init__(self, root, enabled=None, clock=None):
        self.root = root
        self.enabled = system_animations_enabled() if enabled is None else bool(enabled)
        self.clock = clock or time.monotonic
        self._active = {}
        self._closed = False

    def tween(self, key, duration_ms, update, start=0.0, end=1.0):
        """Animate one value; zero duration or reduced motion sets its end now."""
        duration = float(duration_ms)
        start, end = float(start), float(end)
        if not all(math.isfinite(value) for value in (duration, start, end)) or duration < 0:
            raise ValueError("Tween values must be finite and duration non-negative")
        if self._closed:
            return
        self.cancel(key)
        if not self.enabled or duration == 0 or start == end:
            update(end)
            return

        state = {"timer": None}
        self._active[key] = state
        started = self.clock()

        def emit(value):
            try:
                update(value)
            except Exception:
                # A failed widget update must not leave an active transition.
                if self._active.get(key) is state:
                    self._active.pop(key)
                raise

        def step():
            if self._closed or self._active.get(key) is not state:
                return
            state["timer"] = None
            elapsed = max(0.0, (self.clock() - started) * 1000)
            fraction = min(1.0, elapsed / duration)
            if not self.enabled:
                fraction = 1.0
            eased = 1.0 - (1.0 - fraction) ** 3
            emit(end if fraction == 1.0 else start + (end - start) * eased)
            # Updates can synchronously start another animation or close us.
            if self._closed or self._active.get(key) is not state:
                return
            if fraction == 1.0:
                self._active.pop(key)
            else:
                schedule(duration - elapsed)

        def schedule(remaining):
            delay = max(1, min(self.FRAME_MS, math.ceil(remaining)))
            state["timer"] = self.root.after(delay, step)

        emit(start)
        if not self._closed and self._active.get(key) is state:
            schedule(duration)

    def cancel(self, key):
        """Cancel a transition without invoking its update again."""
        state = self._active.pop(key, None)
        if state is not None and state["timer"] is not None:
            self.root.after_cancel(state["timer"])

    def close(self):
        """Cancel all scheduled transitions; future tweens become no-ops."""
        self._closed = True
        for key in tuple(self._active):
            self.cancel(key)
