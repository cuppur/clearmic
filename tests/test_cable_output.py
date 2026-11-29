import unittest
from unittest.mock import patch

import sounddevice as sd

from muter.audio import CableOutputUnavailable, open_cable_output


def endpoint(name, hostapi, channels=2):
    return {"name": name, "hostapi": hostapi, "max_output_channels": channels, "default_samplerate": 48000}


class CableOutputTests(unittest.TestCase):
    def setUp(self):
        self.endpoints = [endpoint("CABLE Input (VB-Audio Virtual Cable)", 0),
                          endpoint("Speakers", 0),
                          endpoint("CABLE Input (VB-Audio Virtual Cable)", 1),
                          endpoint("CABLE Input 16ch (VB-Audio Virtual Cable)", 1),
                          endpoint("CABLE-A Input (VB-Audio Cable A)", 1)]
        host_apis = [{"name": "Windows WASAPI"}, {"name": "MME"}]
        api = patch("muter.audio.sd.query_hostapis", return_value=host_apis)
        devices = patch("muter.audio.sd.query_devices", return_value=self.endpoints)
        self.addCleanup(api.stop)
        self.addCleanup(devices.stop)
        api.start()
        devices.start()

    def test_invalid_wasapi_device_retries_base_cable_on_mme(self):
        with patch("muter.audio.sd.OutputStream") as stream:
            def open_stream(**kwargs):
                if kwargs["device"] == 0:
                    raise sd.PortAudioError("Invalid device", -9996)
                return stream.return_value

            stream.side_effect = open_stream
            with open_cable_output(lambda *_: None) as (output, rate):
                self.assertEqual(rate, 48000)
                self.assertIs(output, stream.return_value.__enter__.return_value)
            self.assertEqual({call.kwargs["device"] for call in stream.call_args_list}, {0, 2})
            stream.return_value.__exit__.assert_called_once()

    def test_exhaustion_never_opens_speakers_or_other_cable_products(self):
        with patch("muter.audio.sd.OutputStream", side_effect=sd.PortAudioError("Invalid device", -9996)) as stream:
            with self.assertRaises(CableOutputUnavailable), open_cable_output(lambda *_: None):
                self.fail("Audio connection unexpectedly succeeded")
            self.assertEqual({call.kwargs["device"] for call in stream.call_args_list}, {0, 2})
