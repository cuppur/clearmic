"""Sample alignment and lifecycle tests without accessing audio devices."""
import threading
import unittest
import numpy as np

from muter.speaker_filter import BLOCK, GAIN_FLOOR, SpeakerFilterModel, SpeakerFilterStream, SpeakerVerifier
from test_pipeline import DelayedEnhancer, FakeModel, signal
from muter.speaker_filter import FocusGateStream


class SequenceVerifier:
    def __init__(self, values):
        self.values = iter(values)
        self.audio = []

    def push(self, audio):
        self.audio.append(audio.copy())
        return next(self.values)


class SpeakerFilterTests(unittest.TestCase):
    def test_focus_gate_rejects_unmatched_passthrough_including_delayed_tail(self):
        audio = signal(4*BLOCK + 17)
        stream = FocusGateStream(DelayedEnhancer(), SequenceVerifier([.05]*5))
        parts = [stream.push(audio[i:i+320]) for i in range(0, len(audio), 320)]
        np.testing.assert_allclose(np.concatenate(parts + [stream.flush()]), audio*stream.gain_floor)
        self.assertEqual(len(stream.captured), 0)
    def test_matching_speech_preserves_sample_positions_and_partial_tail(self):
        audio = signal(3*BLOCK+137)
        verifier = SequenceVerifier([.8]*4)
        stream = SpeakerFilterStream(DelayedEnhancer(), verifier)
        chunks = [stream.push(audio[i:i+640]) for i in range(0,len(audio),640)]
        chunks.append(stream.flush())
        np.testing.assert_array_equal(np.concatenate(chunks), audio)
        np.testing.assert_array_equal(np.concatenate(verifier.audio), audio)
        self.assertEqual(len(stream.flush()), 0)
        with self.assertRaises(RuntimeError):
            stream.push(audio[:1])

    def test_nonmatching_speech_is_attenuated_after_extraction(self):
        audio = signal(2*BLOCK+31)
        stream = SpeakerFilterStream(DelayedEnhancer(), SequenceVerifier([.01]*3))
        actual = np.concatenate((stream.push(audio), stream.flush()))
        np.testing.assert_allclose(actual, audio*GAIN_FLOOR)

    def test_conservative_filter_never_removes_more_than_half_an_output_sample(self):
        # Protect the shipping 6.02dB limit independently of the implementation
        # constant: changing the floor back to .03 must fail this regression.
        audio = signal(8*BLOCK+29)
        stream = SpeakerFilterStream(DelayedEnhancer(),SequenceVerifier([-1,.05,.2,.28,.8,.1,.9,-1,-1]))
        actual = np.concatenate((stream.push(audio),stream.flush()))
        self.assertTrue(np.all(actual >= .5*audio-1e-7))
        self.assertTrue(np.all(actual <= audio+1e-7))

    def test_verifier_pads_very_short_tail_for_temporal_statistics(self):
        verifier = object.__new__(SpeakerVerifier)
        verifier.anchor = np.array([1.,0.],np.float32)
        verifier.history = np.empty(0,np.float32)
        received = []
        def embedding(audio):
            received.append(len(audio))
            return verifier.anchor
        verifier._embedding = embedding
        self.assertEqual(verifier.push(signal(7)),1.)
        self.assertEqual(received,[BLOCK])

    def test_next_block_protects_weak_phrase_onset(self):
        audio = signal(3*BLOCK)
        stream = SpeakerFilterStream(DelayedEnhancer(), SequenceVerifier([.1,.8,.8]))
        actual = np.concatenate((stream.push(audio),stream.flush()))
        np.testing.assert_array_equal(actual,audio)

    def test_first_nonmatching_block_does_not_use_future_matching_gain_without_lookahead(self):
        audio = signal(4*BLOCK)
        stream = SpeakerFilterStream(DelayedEnhancer(),SequenceVerifier([.01,.01,.8,.8]))
        actual = np.concatenate((stream.push(audio),stream.flush()))
        np.testing.assert_allclose(actual[:BLOCK],audio[:BLOCK]*GAIN_FLOOR)
        np.testing.assert_array_equal(actual[2*BLOCK:],audio[2*BLOCK:])

    def test_short_fragment_and_empty_stream(self):
        audio = signal(7)
        stream = SpeakerFilterStream(DelayedEnhancer(), SequenceVerifier([.8]))
        self.assertEqual(len(stream.push(audio)),0)
        np.testing.assert_array_equal(stream.flush(),audio)
        empty = SpeakerFilterStream(DelayedEnhancer(),SequenceVerifier([]))
        self.assertEqual(len(empty.flush()),0)

    def test_invalid_similarity_and_audio_fail(self):
        for value in (float("nan"),float("inf"),1.1,-1.1):
            stream = SpeakerFilterStream(DelayedEnhancer(0),SequenceVerifier([value]))
            with self.assertRaises(RuntimeError):
                stream.push(signal(BLOCK))
        stream = SpeakerFilterStream(DelayedEnhancer(),SequenceVerifier([]))
        for invalid in (np.full(10,np.nan),np.ones((10,2))):
            with self.assertRaises(ValueError):
                stream.push(invalid)

    def test_length_mismatch_fails_closed(self):
        stream = SpeakerFilterStream(DelayedEnhancer(),SequenceVerifier([.8]))
        stream.push(signal(31))
        stream.enhancer.pending = np.empty(0,np.float32)
        with self.assertRaises(RuntimeError):
            stream.flush()

    def test_cancellation_prevents_load_and_flush(self):
        base = FakeModel()
        model = SpeakerFilterModel(base,lambda _:SequenceVerifier([.8]))
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            model.process(signal(640),None,cancel=cancel)
        self.assertEqual(base.load_calls,0)
        cancel.clear()
        with self.assertRaises(InterruptedError):
            model.process(signal(640),None,cancel=cancel,progress=lambda _:cancel.set())
        self.assertEqual(base.enhancer.flush_calls,0)

    def test_model_statistics_report_similarity_and_lookahead(self):
        model = SpeakerFilterModel(FakeModel(),lambda _:SequenceVerifier([.8,.8]))
        audio = signal(BLOCK+97)
        output,stats = model.process(audio,None)
        np.testing.assert_array_equal(output,audio)
        self.assertEqual(stats["verification_lookahead_ms"],160)
        self.assertEqual(stats["verification_window_ms"],800)
        self.assertAlmostEqual(stats["speaker_similarity_mean"],.8)


if __name__ == "__main__":
    unittest.main()
