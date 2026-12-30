"""Camera clock recovery uses generated audio and synthetic probe responses only."""
import json
import unittest
from unittest.mock import patch

import numpy as np

from ditnotes import audio_timecode as tc
from tests.test_audio_timecode import signal


def probe(*windows, rate=25, camera="00:01:40:00", duration=10):
    channels = len(windows[0])
    info = dict(format=dict(duration=duration, tags={"com.apple.quicktime.creationdate": "2026-12-01T01:25:46+1300"}),
                streams=[dict(index=0, codec_type="video", r_frame_rate=str(rate), tags=dict(timecode=camera)),
                         dict(index=1, codec_type="audio", channels=channels)])
    raw = np.zeros((32, channels), dtype="<f4").tobytes()
    with patch.object(tc, "_run", side_effect=[json.dumps(info)] + [raw] * len(windows)), \
         patch.object(tc, "decode_ltc", side_effect=[v for row in windows for v in row]):
        return tc._camera("trial.mov")


class ConsensusTests(unittest.TestCase):
    def test_corrupt_section_anywhere_and_camera_clock_retained(self):
        for i in range(3):
            samples = [(100 + n * 4, 25) for n in range(3)]
            samples[i] = (9000, 24)
            code = probe(*[(None, sample) for sample in samples], camera="00:01:45:00")
            self.assertFalse(code.get("clock_conflict"))
            self.assertEqual(code["clock"], 100)
            self.assertEqual(code["rate"], 25)
            self.assertEqual(code["ltc_channels"], [1])
            self.assertEqual(code["listen_channels"], [0])
            self.assertEqual(code["embedded"]["clock"], 105)
            self.assertEqual(code["embedded"]["day"], "2026-12-01")
            self.assertEqual(code["ltc_windows"], 3)
            self.assertEqual(code["ltc_agree"], 2)
            self.assertEqual(code["ltc_observations"][i]["at"], i * 4)
            self.assertEqual(code["ltc_observations"][i]["channel"], 1)

    def test_conflicting_clocks_and_missing_middle(self):
        code = probe([(100, 25)], [None], [(908, 25)])
        self.assertTrue(code["clock_conflict"])
        self.assertEqual(code["embedded"]["clock"], 100)
        self.assertEqual(code["ltc_windows"], 2)
        self.assertEqual(code["ltc_channels"], [0])

    def test_duplicate_channels_cannot_outvote_independent_clock(self):
        code = probe(*[[(100 + t, 25), (100 + t, 25), (900 + t, 25)] for t in (0,4,8)])
        self.assertTrue(code["clock_conflict"])
        self.assertEqual(code["ltc_channels"], [0, 1, 2])

    def test_invalid_tmcd_start_falls_back_to_video_timecode(self):
        info = dict(streams=[dict(codec_tag_string="tmcd", start_time="N/A", tags=dict(timecode="00:00:01:00"))])
        video = dict(r_frame_rate="25", tags=dict(timecode="00:00:02:00"))
        self.assertEqual(tc._embedded(info, video)["clock"], 2)

    def test_midnight_between_windows(self):
        for rate, skips in ((25, 0), (24000 / 1001, 0), (30000 / 1001, 2592)):
            period = (86400 * round(rate) - skips) / rate
            code = probe([(period - 3, rate)], [(1, rate)], [(5, rate)], rate=rate)
            self.assertFalse(code.get("clock_conflict"))
            self.assertAlmostEqual(code["clock"], period - 3)
            self.assertEqual(code["ltc_agree"], 3)

    def test_midnight_within_window(self):
        frames = [(i * 1920, (86399 + i // 25) % 86400, i % 25, 0) for i in range(50)]
        with patch.object(tc.ltc_native, "decoder", True), patch.object(tc.ltc_native, "frames", return_value=frames):
            self.assertEqual(tc.decode_ltc(None), (86399, 25))

    def test_short_ltc_uses_audio_rate_even_if_camera_rounds(self):
        for rate in tc.RATES:
            with self.subTest(rate=rate):
                start, found = tc.decode_ltc(signal(rate)[:25000], round(rate))
                self.assertEqual(found, rate)
                self.assertAlmostEqual(start, 3723 * round(rate) / rate, places=3)
