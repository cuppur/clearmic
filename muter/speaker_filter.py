"""Experimental identity consistency filter after target-speaker extraction.

The embedding cosine is a similarity, never an identity probability. This
filter attenuates clearly inconsistent extracted speech; it cannot separate
two speakers when the upstream extractor has already lost the target.
"""
from __future__ import annotations

import time
import numpy as np

SR = 16000
BLOCK = 2560
WINDOW = 12800
# Identity estimates from short utterances are uncertain. Never attenuate more
# than 6.02 dB: deep 30dB rejection muted a held-out 320ms target interjection.
SIMILARITY_LOW, SIMILARITY_HIGH, GAIN_FLOOR = .20, .35, .50


def _audio(value):
    audio = np.asarray(value, np.float32)
    if audio.ndim != 1 or not np.isfinite(audio).all():
        raise ValueError("声纹复核需要有效的 16 kHz 单声道音频。")
    return np.ascontiguousarray(audio)


class SpeakerVerifier:
    """Rolling 800 ms ERes2Net embedding; no saved audio and no network access."""
    def __init__(self, voice):
        from .pvad import Guard
        voice = _audio(voice)
        if len(voice) < SR * 3 or float(np.sqrt(np.mean(voice ** 2))) < 1e-6:
            raise ValueError("声纹复核需要至少 3 秒有效的本人声音样本。")
        self.models = Guard.load_models()
        self.anchor = self._embedding(voice[:SR * 30])
        self.history = np.empty(0, np.float32)

    def _embedding(self, audio):
        from .pvad import fbank
        features = fbank(audio)[None]
        embedding = self.models.enroll.run(None, {"fbank": features})[0]
        if embedding.shape != (1, 192) or not np.isfinite(embedding).all():
            raise RuntimeError("声纹复核输出异常，已停止处理。")
        norm = float(np.linalg.norm(embedding))
        if norm < 1e-9:
            raise RuntimeError("声纹复核得到无效的声音特征。")
        return embedding[0] / norm

    def push(self, audio):
        self.history = np.concatenate((self.history, _audio(audio)))[-WINDOW:]
        # Very short final fragments need multiple feature frames: the speaker
        # backbone uses temporal variance, which is invalid for a single frame.
        samples = self.history if len(self.history) >= BLOCK else np.pad(self.history, (0, BLOCK-len(self.history)))
        embedding = self._embedding(samples)
        return float(np.clip(np.dot(self.anchor, embedding), -1.0, 1.0))


class SpeakerFilterStream:
    """Keep output sample order and hold one 160 ms block for onset protection."""
    gain_floor = GAIN_FLOOR
    score_low, score_high = SIMILARITY_LOW, SIMILARITY_HIGH
    previous_weight, next_weight = .75, .95

    def __init__(self, enhancer, verifier):
        self.enhancer, self.verifier = enhancer, verifier
        self.pending = np.empty(0, np.float32)
        self.delayed = None
        self.previous_score = -1.0
        self.previous_gain = None
        self.closed = False
        self.n_in = self.n_out = 0
        self.similarities, self.verifier_times = [], []

    def _release(self, next_similarity):
        if self.delayed is None:
            return np.empty(0, np.float32)
        audio, score = self.delayed
        self.delayed = None
        # Neighboring evidence protects a weak syllable/onset. A non-matching
        # speaker is attenuated gradually; no waveform is hard switched.
        confidence = max(score, self.previous_weight*self.previous_score, self.next_weight*next_similarity)
        fraction = float(np.clip((confidence-self.score_low)/(self.score_high-self.score_low), 0, 1))
        level = self.gain_floor + (1-self.gain_floor)*fraction*fraction*(3-2*fraction)
        gain = np.full(len(audio), level, np.float32)
        if self.previous_gain is not None:
            ramp = min(len(gain), round(SR*.012))
            gain[:ramp] = np.linspace(self.previous_gain, level, ramp, endpoint=False)
        self.previous_score, self.previous_gain = score, level
        return audio*gain

    def _score(self, audio, similarity):
        return similarity

    def _block(self, audio):
        started = time.perf_counter()
        similarity = self.verifier.push(audio)
        self.verifier_times.append((time.perf_counter()-started)*1000)
        if not np.isfinite(similarity) or not -1 <= similarity <= 1:
            raise RuntimeError("声纹相似度异常，已停止处理。")
        self.similarities.append(float(similarity))
        score = self._score(audio, similarity)
        result = self._release(score)
        self.delayed = (audio.copy(), score)
        return result

    def _accept(self, output):
        output = _audio(output)
        self.pending = np.concatenate((self.pending, output))
        ready = []
        while len(self.pending) >= BLOCK:
            ready.append(self._block(self.pending[:BLOCK]))
            self.pending = self.pending[BLOCK:]
        return np.concatenate(ready) if ready else np.empty(0, np.float32)

    def _capture(self, audio):
        """Optional input side chain, in the same sample order as the enhancer."""

    def push(self, audio):
        if self.closed:
            raise RuntimeError("该声纹复核流已结束。")
        audio = _audio(audio)
        self._capture(audio)
        self.n_in += len(audio)
        result = self._accept(self.enhancer.push(audio))
        self.n_out += len(result)
        if self.n_out > self.n_in:
            raise RuntimeError("声纹复核与提取输出时序不一致。")
        return result

    def flush(self):
        if self.closed:
            return np.empty(0, np.float32)
        self.closed = True
        ready = [self._accept(self.enhancer.flush())]
        if len(self.pending):
            ready.append(self._block(self.pending))
            self.pending = np.empty(0, np.float32)
        ready.append(self._release(-1.0))
        result = np.concatenate(ready)
        self.n_out += len(result)
        if self.n_in != self.n_out:
            raise RuntimeError("声纹复核未生成完整音频。")
        return result


class SpeakerFilterModel:
    """Model-compatible optional focus mode; ordinary extraction stays available."""
    requires_voice = True
    processing_block_ms = 160
    stream_type = SpeakerFilterStream
    backend_suffix = "+speaker-consistency"
    similarity_range = (SIMILARITY_LOW, SIMILARITY_HIGH)

    def __init__(self, base, verifier_factory=None):
        self.base = base
        self.verifier_factory = verifier_factory
        self.precision = base.precision
        self.backend = base.backend + self.backend_suffix

    def load(self):
        self.base.load()
        if self.verifier_factory is None:
            from .pvad import Guard
            Guard.load_models()
        return self

    def stream(self, voice):
        self.load()
        verifier = (self.verifier_factory or SpeakerVerifier)(voice)
        return self.stream_type(self.base.stream(voice), verifier)

    def process(self, audio, voice, cancel=None, progress=None, chunk_ms=40):
        audio = _audio(audio)
        if not len(audio):
            raise ValueError("输入音频为空。")
        if chunk_ms not in (20, 40):
            raise ValueError("分块必须为 20 或 40 ms")
        if cancel and cancel.is_set():
            raise InterruptedError("已取消")
        stream = self.stream(voice)
        output, times = [], []
        step = SR*chunk_ms//1000
        for start in range(0, len(audio), step):
            if cancel and cancel.is_set():
                raise InterruptedError("已取消")
            started = time.perf_counter()
            output.append(stream.push(audio[start:start+step]))
            times.append(time.perf_counter()-started)
            if progress and start % SR < step:
                progress(start/len(audio))
        if cancel and cancel.is_set():
            raise InterruptedError("已取消")
        started = time.perf_counter()
        output.append(stream.flush())
        times.append(time.perf_counter()-started)
        y = np.concatenate(output)
        if len(y) != len(audio) or not np.isfinite(y).all():
            raise RuntimeError("声纹复核输出异常。")
        if progress:
            progress(1.0)
        return np.clip(y, -.98, .98), {
            "backend": self.backend, "precision": self.precision, "chunk_ms": chunk_ms,
            "audio_seconds": len(audio)/SR, "processing_seconds": sum(times),
            "rtf": sum(times)/(len(audio)/SR),
            "chunk_p95_ms": float(np.percentile(times, 95)*1000),
            "verifier_p95_ms": float(np.percentile(stream.verifier_times, 95)),
            "verification_window_ms": 800, "verification_step_ms": 160,
            "verification_lookahead_ms": 160,
            "speaker_similarity_mean": float(np.mean(stream.similarities)),
            "speaker_similarity_range": list(self.similarity_range),
            "speaker_gain_floor": stream.gain_floor,
        }


class FocusGateStream(SpeakerFilterStream):
    """Reject unverified passthrough speech; protect speech during separation.

    Raw audio is a side chain for an aligned similarity measurement only.
    The output is always the extracted signal times a gain in [0.125, 1].
    """
    gain_floor = .125
    score_low, score_high = 0., 1.
    previous_weight, next_weight = .85, .98
    identity_range = (.28, .46)

    def __init__(self, enhancer, verifier):
        super().__init__(enhancer, verifier)
        self.captured = np.empty(0, np.float32)
        self.match_hold = 0

    def _capture(self, audio):
        self.captured = np.concatenate((self.captured, audio))

    def _score(self, audio, similarity):
        if len(self.captured) < len(audio):
            raise RuntimeError("专注隔离的麦克风与提取输出未对齐。")
        raw = self.captured[:len(audio)]
        self.captured = self.captured[len(audio):]

        # A match in the last 800ms relaxes the threshold for a phrase ending.
        # Separation alone must never extend that speaker identity evidence.
        if similarity >= self.identity_range[1]:
            self.match_hold = WINDOW // BLOCK
        low, high = self.identity_range
        if self.match_hold:
            low, high = SIMILARITY_LOW, SIMILARITY_HIGH
            self.match_hold -= 1
        identity = float(np.clip((similarity - low) / (high - low), 0., 1.))

        # The extractor often copies a lone interfering voice with nearly
        # constant gain. During overlap, a substantially different *waveform*
        # indicates separation, even when the short embedding is inconclusive.
        # Silence carries no such evidence. Correlation alone cannot identify
        # the kept voice, so use this only as protection against over-attenuation.
        raw_energy = float(np.dot(raw, raw))
        output_energy = float(np.dot(audio, audio))
        if min(raw_energy, output_energy) < len(audio) * 1e-7:
            return identity
        correlation = float(np.dot(raw, audio)) / np.sqrt(raw_energy * output_energy)
        separation = float(np.clip((.99 - abs(correlation)) / .12, 0., 1.))
        return max(identity, .95 * separation)


class FocusGateModel(SpeakerFilterModel):
    """Opt-in stronger rejection of a lone competing talker."""
    stream_type = FocusGateStream
    backend_suffix = "+focus-gate"
    similarity_range = FocusGateStream.identity_range
