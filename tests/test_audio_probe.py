"""Timecode regressions using generated signals and disposable media."""
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
from ditnotes import audio_timecode as tc
from tests.test_audio_timecode import signal, chunk


class AudioProbe(unittest.TestCase):
    def test_decoder_selection_and_silence(self):
        from ditnotes import ltc_native
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(ltc_native.load(Path(folder)/"missing.so"))
        with patch.object(ltc_native, "decoder", None):
            self.assertEqual(tc.decode_ltc(signal(25))[1], 25)
        if ltc_native.decoder:
            with patch.object(tc, "_fallback_frames", side_effect=AssertionError("fallback used")):
                self.assertIsNone(tc.decode_ltc(np.zeros(48000)))
                self.assertIsNone(tc.decode_ltc(np.random.default_rng(7).normal(size=96000)))
                self.assertAlmostEqual(tc.decode_ltc(signal(25) * .01)[0], 3723, places=4)

    def test_upgrade_revisits_builtin_only(self):
        record = dict(clock_version=tc.VERSION, clock_recipe='audio-scan-builtin')
        with patch.object(tc,'DETECTOR_RECIPE','audio-scan-libltc'):
            self.assertFalse(tc.clock_current(record))
            tc.set_clock(record, {})
        with patch.object(tc,'DETECTOR_RECIPE','audio-scan-builtin'):
            self.assertTrue(tc.clock_current(record))

    def test_multiple_streams_late_tone_and_silent_channels(self):
        info = dict(
            format=dict(duration=10),
            streams=[
                dict(index=1, codec_type="audio", channels=3),
                dict(index=2, codec_type="audio", channels=1),
            ],
        )
        first = np.zeros((96000, 3), dtype="<f4")
        middle = first.copy()
        middle[:, 1] = signal(25)
        # Recorded LTC starts four seconds into the clip on one stream only.
        with patch.object(
            tc,
            "_run",
            side_effect=[
                json.dumps(info),
                first.tobytes(),
                middle.tobytes(),
                first.tobytes(),
                *(first[:, 0].tobytes() for _ in range(3)),
            ],
        ):
            result = tc._camera("sample.mov")
        self.assertEqual(result["listen_channels"], [0, 2])
        self.assertEqual(result["ltc_channels"], [1])
        self.assertEqual(result["audio_streams"][1]["listen_channels"], [0])
        self.assertAlmostEqual(result["clock"], 3719, places=4)
        self.assertFalse(result.get("clock_conflict"))

    def test_reset_mutes_but_marks_clock_conflict(self):
        info = dict(format=dict(duration=10), streams=[dict(index=0, codec_type="audio", channels=1)])
        raw = signal(25).astype("<f4").tobytes()
        with patch.object(tc, "_run", side_effect=[json.dumps(info), raw, raw, raw]):
            result = tc._camera("sample.mp4")
        self.assertTrue(result["clock_conflict"])
        self.assertEqual(result["ltc_channels"], [0])
        self.assertEqual(result["listen_channels"], [])

    def test_embedded_non_drop_and_drop(self):
        info = dict(
            format=dict(start_time=0),
            streams=[
                dict(codec_tag_string="tmcd", r_frame_rate="24000/1001", tags=dict(timecode="00:09:10:15"))
            ],
        )
        self.assertAlmostEqual(tc._embedded(info, {})["clock"], (550 * 24 + 15) * 1001 / 24000)
        info["streams"][0].update(r_frame_rate="30000/1001", tags=dict(timecode="01:00:00;00"))
        self.assertAlmostEqual(tc._embedded(info, {})["clock"], (3600 * 30 - 108) * 1001 / 30000)
        info["streams"][0]["tags"]["timecode"] = "00:01:00;00"
        self.assertEqual(tc._embedded(info, {}), {})

    def test_ixml_without_bext_and_mismatched_clock(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "clip.wav"
            fmt = chunk(b"fmt ", struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16))
            xml = chunk(
                b"iXML",
                b"<TIMECODE_RATE>25</TIMECODE_RATE><TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_LO>48000</TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_LO><BWF_ORIGINATION_DATE>2026-10-20</BWF_ORIGINATION_DATE>",
            )
            file.write_bytes(chunk(b"RIFF", b"WAVE" + fmt + xml))
            self.assertEqual(tc._wave(file), dict(kind="wave", rate=25, clock=1, day="2026-10-20"))
            file.write_bytes(chunk(b"RIFF", b"WAVE" + fmt + xml + chunk(b"bext", bytes(602))))
            self.assertTrue(tc._wave(file)["clock_conflict"])

    def test_stereo_wave_with_ltc(self):
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("requires ffmpeg and ffprobe on PATH")
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "stereo.wav"
            audio = np.column_stack([signal(25), np.zeros(96000)])
            with wave.open(str(file), "wb") as wav:
                wav.setparams((2, 2, 48000, 0, "NONE", ""))
                wav.writeframes((audio * 32767).astype("<i2").tobytes())
            result = tc.probe_evidence(file)
            self.assertEqual(result["kind"], "wave")
            self.assertEqual(result["ltc_channels"], [0])
            self.assertEqual(result["listen_channels"], [1])
            self.assertAlmostEqual(result["clock"], 3723, places=4)

    def test_failed_probe_can_retry_same_source(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "clip.mov"
            file.touch()
            with patch.object(tc, "_camera", side_effect=[OSError(), dict(kind="ltc")]):
                self.assertIsNone(tc.probe_evidence(file))
                self.assertEqual(tc.probe_evidence(file), dict(kind="ltc"))

    def test_legacy_results_are_rechecked_once(self):
        for previous in ({}, dict(kind="ltc", ltc_channels=[0])):
            record = dict(clock_version=tc.VERSION, timecode_audio=previous)
            self.assertFalse(tc.clock_current(record))
            tc.set_clock(record, previous)
            self.assertTrue(tc.clock_current(record))
            self.assertEqual(record["timecode_audio"], previous)

    def test_waveform_and_wave_header_disagree(self):
        info = dict(format=dict(duration=2), streams=[dict(index=0, codec_type="audio", channels=1)])
        raw = signal(25).astype("<f4").tobytes()
        with patch.object(tc, "_run", side_effect=[json.dumps(info), raw]):
            result = tc._camera("sample.wav", dict(kind="wave", clock=5, rate=25))
        self.assertTrue(result["clock_conflict"])
        self.assertEqual(result["ltc_channels"], [0])

    def test_embedded_rate_falls_back_to_video(self):
        stream = dict(codec_tag_string="tmcd", r_frame_rate="0/0", tags=dict(timecode="00:01:10:15"))
        self.assertAlmostEqual(tc._embedded(dict(streams=[stream]), dict(r_frame_rate="25/1"))["clock"], 70.6)

    def test_picture_rates_match_frame_pair_ltc(self):
        for ltc, picture in zip(tc.RATES, tc.PICTURE_RATES[len(tc.RATES):]):
            self.assertTrue(tc._same_rate(ltc, picture))
            self.assertTrue(tc._same_rate(picture, ltc))
            self.assertEqual(tc.decode_ltc(signal(ltc), hint=picture)[1], ltc)
            stream = dict(codec_tag_string="tmcd", r_frame_rate="0/0", avg_frame_rate=str(picture),
                          tags=dict(timecode="00:00:01:44"))
            self.assertAlmostEqual(tc._embedded(dict(streams=[stream]), {})["clock"],
                                   (round(picture) + 44) / picture)
        self.assertFalse(tc._same_rate(60, 29.97))
        self.assertFalse(tc._same_rate(24, 47.952))
        self.assertTrue(tc._same_rate(23.98, 48000/1001))
        stream = dict(codec_tag_string="tmcd", avg_frame_rate="60000/1001", tags=dict(timecode="01:00:00;30"))
        self.assertAlmostEqual(tc._embedded(dict(streams=[stream]), {})["clock"], (216030-216)*1001/60000)
        stream["tags"]["timecode"] = "00:01:00;03"
        self.assertEqual(tc._embedded(dict(streams=[stream]), {}), {})

    def test_deeper_explicit_probe_bypasses_cached_miss(self):
        info = dict(format=dict(duration=10), streams=[dict(index=0, codec_type="audio", channels=1)])
        def probe(args):
            if args[0] == "ffprobe":
                return json.dumps(info)
            if "-ss" in args and float(args[args.index("-ss")+1]) == 2:
                return signal(25).astype("<f4").tobytes()
            return np.zeros(96000, dtype="<f4").tobytes()
        with tempfile.TemporaryDirectory() as d, patch.object(tc, "_run", side_effect=probe):
            file = Path(d) / "hidden.mov"
            file.touch()
            self.assertEqual(tc.probe_evidence(file), {})
            self.assertAlmostEqual(tc.probe_evidence(file, deep=True)["clock"], 3721, places=4)
        self.assertEqual(len(list(tc._windows(1800, deep=True))), 15)

    def test_midnight_needs_corroboration(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "mic.wav"
            fmt = chunk(b"fmt ", struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16))
            bext = bytearray(602)
            bext[320:330] = b"2026-10-20"
            file.write_bytes(chunk(b"RIFF", b"WAVE" + fmt + chunk(b"bext", bext)))
            self.assertEqual(tc._wave(file), {})
            bext[330:338] = b"00:00:00"
            file.write_bytes(chunk(b"RIFF", b"WAVE" + fmt + chunk(b"bext", bext)))
            self.assertEqual(tc._wave(file)["clock"], 0)

    def test_utc_camera_uses_local_shoot_day(self):
        from datetime import datetime, timedelta, timezone

        class LocationTime(datetime):
            def astimezone(self, tz=None):
                return super().astimezone(timezone(timedelta(hours=13)))

        fmt = dict(tags={"creation_time": "2026-10-19T23:40:00.000000Z"})
        with patch.object(tc, "datetime", LocationTime):
            self.assertEqual(tc._camera_day(fmt), "2026-10-20")
            fmt["tags"]["com.apple.quicktime.creationdate"] = "2026-10-19T16:40:00-0700"
            self.assertEqual(tc._camera_day(fmt), "2026-10-19")

    def test_rescan_during_analysis_preserves_new_route_and_requeues(self):
        from ditnotes import library

        route = dict(kind="ltc", clock=10, rate=25, stream=1, ltc_channels=[0], listen_channels=[1])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            state = root / "_DIT_NOTES" / "state.json"
            clip = root / "a.mov"
            clip.write_bytes(b"disposable")

            class Engine:
                def analyze(self, source, folder):
                    current = json.loads(state.read_text())
                    tc.set_clock(current["paths"]["a.mov"], route)
                    library._save(state, current)
                    (folder / "result.json").write_text(
                        json.dumps(dict(duration=1, status="complete", tracks=[], highlights=[]))
                    )

            with patch.object(library, "probe_evidence", return_value={}):
                library.process(clip, root, engine=Engine())
            entry = json.loads(state.read_text())["paths"]["a.mov"]
            self.assertEqual(entry["timecode_audio"], route)
            self.assertEqual(entry["status"], "pending")
            self.assertEqual(library.reconcile(root)["pending"], ["a.mov"])
            library.process(clip, root, engine=Engine())
            self.assertEqual(library.reconcile(root)["pending"], [])
