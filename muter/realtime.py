"""Bounded audio storage and a slow device-clock servo (no speaker decisions)."""
from dataclasses import dataclass
from collections import deque
import math
import threading

import numpy as np


ENVELOPE_MS = 25
ENVELOPE_POINTS = 160


class PeakEnvelope:
    """Bounded 4-second history of signal peaks, with no retained audio."""

    def __init__(self, rate):
        self.window = max(1, round(rate * ENVELOPE_MS / 1000))
        self.remaining = self.window
        self.peak = 0.0
        self.points = deque(maxlen=ENVELOPE_POINTS)
        self.completed = 0

    def push(self, samples):
        offset = 0
        while offset < len(samples):
            count = min(self.remaining, len(samples) - offset)
            block = samples[offset:offset + count]
            peak = float(max(abs(block.min()), abs(block.max())))
            if math.isfinite(peak):
                self.peak = max(self.peak, peak)
            self.remaining -= count
            offset += count
            if not self.remaining:
                self.completed += 1
                self.points.append((self.completed, round(min(1.0, self.peak) * 10000)))
                self.peak = 0.0
                self.remaining = self.window

    def snapshot(self):
        points = self.points.copy()
        return {"end": points[-1][0] if points else 0, "peaks": [peak for _, peak in points]}


@dataclass(frozen=True)
class LiveSettings:
    buffer_ms: int = 80
    chunk_ms: int = 40
    max_input_age_ms: int = 200

    def __post_init__(self):
        if self.buffer_ms not in (60, 80, 120, 160):
            raise ValueError("输出缓冲必须是 60、80、120 或 160 ms")
        if self.chunk_ms not in (20, 40):
            raise ValueError("推理分块必须是 20 或 40 ms")


class ClockController:
    """Learn the normal packetized buffer level, then correct slow clock drift.

    Returns fractional input-rate adjustment, capped at +/-1500 ppm. The audio
    resampler slews between ratios; no samples or speech segments are dropped.
    Short inference jitter is averaged rather than chased. Time is supplied by
    the caller for repeatable long-duration simulation.
    """
    def __init__(self):
        self.previous_time = None
        self.elapsed = 0.0
        self.mean = None
        self.baseline = None
        self.adjustment = 0.0

    def update(self, now, level_seconds):
        if not math.isfinite(level_seconds) or level_seconds < 0:
            raise ValueError("Invalid audio buffer level")
        if self.previous_time is None:
            self.previous_time = now
            self.mean = level_seconds
            return 0.0
        dt = max(0.0, min(now - self.previous_time, 1.0))
        self.previous_time = now
        self.elapsed += dt
        weight = 1 - math.exp(-dt / 2.0)
        self.mean += weight * (level_seconds - self.mean)
        if self.elapsed < 4.0:
            return 0.0
        if self.baseline is None:
            self.baseline = self.mean
        error = self.mean - self.baseline
        desired = float(np.clip(error * .035, -.0015, .0015))
        # Max 100 ppm change/second avoids abrupt pitch modulation.
        step = .0001 * dt
        self.adjustment += float(np.clip(desired - self.adjustment, -step, step))
        return self.adjustment


class AudioBuffer:
    """Preallocated circular mono buffer; render directly into PortAudio output."""
    def __init__(self, capacity):
        self.capacity = int(capacity)
        self.data = np.zeros(self.capacity, np.float32)
        self.read_at = self.write_at = self.size = 0
        self.lock = threading.Lock()

    def push(self, x):
        count = len(x)
        if not count:
            return
        with self.lock:
            if self.size + count > self.capacity:
                raise RuntimeError("输出积压过多，已停止并静音。请重新启动处理。")
            first = min(count, self.capacity - self.write_at)
            self.data[self.write_at:self.write_at + first] = x[:first]
            if first < count:
                self.data[:count - first] = x[first:]
            self.write_at = (self.write_at + count) % self.capacity
            self.size += count

    def pop_into(self, output):
        count = len(output)
        output.fill(0)
        with self.lock:
            n = min(count, self.size)
            first = min(n, self.capacity - self.read_at)
            if output.ndim == 2:
                output[:first] = self.data[self.read_at:self.read_at + first, None]
                if first < n:
                    output[first:n] = self.data[:n - first, None]
            else:
                output[:first] = self.data[self.read_at:self.read_at + first]
                if first < n:
                    output[first:n] = self.data[:n - first]
            self.read_at = (self.read_at + n) % self.capacity
            self.size -= n
        return count - n

    def pop(self, count):
        # Convenience for non-callback callers and diagnostics.
        output = np.zeros(count, np.float32)
        return output, self.pop_into(output)

    def clear(self):
        with self.lock:
            self.read_at = self.write_at = self.size = 0


class HeadphoneComparison:
    """Match original samples to delayed model output for a live headphone A/B."""
    def __init__(self, sample_rate):
        self.pending = np.empty(0, np.float32)
        self.fade_samples = max(1, round(sample_rate * .008))
        self.dry_gain = 0.0

    def mix(self, captured, processed, original):
        self.pending = np.concatenate((self.pending, captured))
        count = len(processed)
        if count > len(self.pending) or len(self.pending) > 32000:
            raise RuntimeError("试听的原声与处理结果未对齐。")
        dry = self.pending[:count]
        self.pending = self.pending[count:]
        target = float(original)
        if not count or self.dry_gain == target:
            return dry if original else processed
        # A switch can arrive during a previous fade or an empty model block.
        # Continue from the last emitted sample at the same gain slope.
        direction = 1 if original else -1
        length = min(count, math.ceil(abs(target - self.dry_gain) * self.fade_samples))
        weights = np.clip(self.dry_gain + direction * np.arange(1, length + 1) / self.fade_samples, 0, 1)
        result = (dry if original else processed).copy()
        result[:length] = processed[:length] + weights * (dry[:length] - processed[:length])
        self.dry_gain = float(weights[-1])
        return result


class PermissionTimeline:
    """Track capture-time permission through delayed model waveform output."""
    def __init__(self):
        self.pending = np.zeros(0, np.bool_)

    def append(self, count, allowed):
        if len(self.pending) + count > 32000:
            raise RuntimeError("模型连续两秒未输出完整音频，已停止并静音。")
        self.pending = np.concatenate((self.pending, np.full(count, allowed, np.bool_)))

    def apply(self, audio):
        if len(audio) > len(self.pending):
            raise RuntimeError("处理输出与采集时序不一致，已停止并静音。")
        result = audio * self.pending[:len(audio)]
        self.pending = self.pending[len(audio):]
        return result
