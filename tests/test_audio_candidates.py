"""Only publish uncertain clock matches after the recordings agree."""
import unittest

from ditnotes.audio_timecode import match_audio
from ditnotes.audio_alignment import _signature, current_alignment


def sound(correction=0):
    return dict(status="confirmed", correction_seconds=correction, points=[
        dict(camera_seconds=t, score=15, correction_seconds=correction) for t in (3, 9)])


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.camera = dict(id="video", kind="video", duration=15, recording_day="2026-12-23",
                           timecode_audio=dict(kind="ltc", clock=200, rate=24))
        self.mic = dict(id="mic", kind="audio", name="TX1.wav", duration=25, recording_day="2026-12-23",
                        timecode_audio=dict(kind="wave", clock=198, rate=24))
        self.assets = [self.camera, self.mic]

    def test_mismatched_clocks_do_not_publish_unheard_mics(self):
        for change, method in [
            (dict(kind="embedded"), "embedded"),
            (dict(rate=24000/1001), "rate_recovery"),
            (dict(ltc_windows=3, ltc_agree=2), "ltc_recovery"),
            (dict(clock=300, embedded=dict(clock=200)), "embedded_recovery"),
            (dict(clock_conflict=True, embedded=dict(clock=201)), "embedded_recovery"),
            (dict(embedded=dict(clock=205)), "ltc_recovery"),
        ]:
            with self.subTest(method=method):
                self.camera["timecode_audio"] = dict(dict(kind="ltc", clock=200, rate=24), **change)
                match_audio(self.assets)
                self.assertNotIn("synced_audio", self.camera)
                self.assertEqual(self.camera["audio_candidates"][0]["match_method"], method)
                match_audio(self.assets, measure=lambda *_: dict(status="inconclusive"))
                self.assertEqual(self.camera["audio_match_reason"], "possible_match")
                self.assertNotIn("synced_audio", self.camera)
                match_audio(self.assets, measure=lambda *_: sound())
                self.assertTrue(self.camera["synced_audio"][0]["alignment"]["verified"])
                self.assertNotIn("audio_candidates", self.camera)

    def test_date_line_requires_evidence_and_manual_choice_wins(self):
        self.mic.update(recording_day="2026-12-22", alternate_wave_day="2026-12-23")
        match_audio(self.assets)
        self.assertEqual(self.camera["audio_candidates"][0]["match_method"], "day_recovery")
        match_audio(self.assets, measure=lambda *_: sound(.01))
        self.assertAlmostEqual(self.camera["synced_audio"][0]["offset_seconds"], -1.99)
        for value in (None, 3):
            self.camera["audio_overrides"] = {"mic": value}
            match_audio(self.assets, measure=lambda *_: self.fail("manual override was ignored"))
            self.assertNotIn("audio_candidates", self.camera)
            self.assertEqual([l["offset_seconds"] for l in self.camera.get("synced_audio", [])],
                             [] if value is None else [value])

    def test_long_wav_overlaps_both_clocks_once(self):
        from unittest.mock import patch
        from ditnotes.audio_alignment import compare_audio
        self.camera["timecode_audio"]["embedded"] = dict(kind="embedded", clock=240)
        self.mic["duration"] = 90
        def measure(camera, wav, link):
            return compare_audio("cam", "wav", link, camera["timecode_audio"])
        with patch("ditnotes.audio_alignment._compare_clock",
                   side_effect=[dict(status="inconclusive"), sound()]) as compare:
            match_audio(self.assets, measure=measure)
        self.assertEqual(compare.call_count, 2)
        link, = self.camera["synced_audio"]
        self.assertEqual(link["offset_seconds"], -42)
        self.assertEqual(link["clock_offset_seconds"], -2)
        self.assertTrue(link["alignment"]["verified"])

    def test_upgrade_reuses_success_and_retries_misses(self):
        match_audio(self.assets)
        link = self.camera["synced_audio"][0]
        wav = dict(asset_id="mic")
        signature = _signature(self.camera, wav, link)
        signature[0] = 1
        entry = dict(signature=signature, result=sound(.02))
        self.camera["audio_alignment"] = {"mic": entry}
        self.assertEqual(current_alignment(self.camera, wav, link), sound(.02))
        entry["result"]["points"][0].pop("correction_seconds")
        self.assertIsNone(current_alignment(self.camera, wav, link))
        entry["result"] = dict(status="inconclusive")
        self.assertIsNone(current_alignment(self.camera, wav, link))
