"""Deterministic waveform corroboration; no field recordings or model dependencies."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import struct

import numpy as np

from ditnotes.audio_alignment import compare_audio, _match


class AlignmentTests(unittest.TestCase):
    def test_unrelated_silent_and_repetitive_signals(self):
        rng = np.random.default_rng(1)
        x = rng.normal(size=40000)
        self.assertIsNone(_match(x, np.zeros_like(x)))
        self.assertIsNone(_match(x, rng.normal(size=len(x))))
        y = np.sin(2 * np.pi * np.arange(40000) * 440 / 8000)
        self.assertIsNone(_match(y, y))

    def test_no_reference_and_unavailable(self):
        link = dict(start=0, end=34, offset_seconds=0)
        no_mic = dict(stream=0, listen_channels=[], ltc_channels=[0])
        with patch("ditnotes.audio_alignment.subprocess.run") as run:
            result = compare_audio("missing", "missing", link, no_mic)
            self.assertEqual(result["status"], "inconclusive")
            silent = compare_audio("missing", "missing", link, dict(kind="embedded", has_clean_audio=False))
            self.assertEqual(silent["status"], "inconclusive")
            run.assert_not_called()
            run.side_effect = FileNotFoundError("private path")
            result = compare_audio("missing", "missing", link, dict(kind="embedded"))
            self.assertEqual(result["status"], "unavailable")
            self.assertNotIn("private", json.dumps(result))

    def test_sparse_24_minute_stereo_reference_and_leading_wav(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("requires ffmpeg")
        # Place events only at the start, middle and end. One channel has a
        # much louder unrelated signal and is marked as the LTC input.
        rate = 8000
        duration = 1440
        routing = dict(audio_streams=[dict(stream=0, ltc_channels=[0], listen_channels=[1])])
        link = dict(start=0, end=duration, offset_seconds=-12.125)
        with tempfile.TemporaryDirectory() as folder:
            camera = Path(folder) / "camera.wav"
            mic = Path(folder) / "mic.wav"
            def sparse(path, channels, seconds):
                size = rate * channels * 2 * seconds
                with path.open("wb") as wav:
                    wav.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + size, b"WAVE",
                                          b"fmt ", 16, 1, channels, rate, rate * channels * 2,
                                          channels * 2, 16, b"data", size))
                    wav.truncate(44 + size)
            sparse(camera, 2, duration)
            sparse(mic, 1, duration + 15)
            rng = np.random.default_rng(567)
            with camera.open("r+b") as c, mic.open("r+b") as m:
                for t, lag in ((2, -0.04), (720, 0), (1437, 0.04)):
                    x = rng.integers(-500, 501, rate, dtype=np.int16)
                    tone = rng.integers(-28000, 28001, rate, dtype=np.int16)
                    c.seek(44 + 4 * round(rate * (t + lag)))
                    c.write(np.column_stack([tone, x]).astype("<i2").tobytes())
                    m.seek(44 + 2 * round(rate * (t - link["offset_seconds"])))
                    m.write((-9*x).astype("<i2").tobytes())
            result = compare_audio(camera, mic, link, routing)
            self.assertEqual(result["status"], "drift", result)
            self.assertEqual(result["checks"], 3)
            self.assertAlmostEqual(result["drift_seconds"], .080, places=3)
            self.assertAlmostEqual(result["correction_seconds"], 0, places=3)
            self.assertEqual(link["offset_seconds"], -12.125)

    def test_offset_sign_and_late_recorder(self):
        link = dict(start=8, end=38, offset_seconds=8)
        rng = np.random.default_rng(1)
        audio = rng.normal(size=40000)
        for n, status in ((560, "offset"), (-640, "offset"), (80, "confirmed")):
            with self.subTest(n=n), patch("ditnotes.audio_alignment._samples",
                                          side_effect=[np.roll(audio, n), audio]*3) as reader:
                result = compare_audio("clip", "audio", link, dict(kind="embedded"))
                self.assertEqual(result["status"], status)
                self.assertAlmostEqual(result["correction_seconds"], n/8000)
                self.assertEqual(reader.call_args_list[1].args[1], 0)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        import threading
        from ditnotes import library
        from ditnotes.audio_timecode import set_clock

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stop = threading.Event()
        self.notes = self.root / "_DIT_NOTES"
        self.notes.mkdir()
        self.state = self.notes / "state.json"
        project = dict(id="test", name="test")
        paths = {}
        self.cam = "20260101/A/clip.mp4"
        self.mic = "20260101/B/TX01.wav"
        for rel, kind, clock in [(self.cam, "ltc", 301), (self.mic, "wave", 300)]:
            file = self.root / rel
            file.parent.mkdir(parents=True)
            file.write_bytes(b"sample")
            row = dict(asset_id=kind, stat=library._stat(file), duration=40, status="pending")
            set_clock(row, dict(kind=kind, clock=clock, rate=24, day="2026-01-01"))
            paths[rel] = row
        library._save(self.notes/"project.json", project)
        library._save(self.state, dict(paths=paths, preserved=True))
        library._catalog(self.notes, project, paths)

    def tick(self):
        from ditnotes.audio_alignment import AlignmentPass
        AlignmentPass().step(self.root, self.stop, lambda: None)

    def test_interrupt_between_state_and_catalog_and_recover(self):
        from ditnotes.audio_alignment import current_alignment
        result = dict(status="confirmed", drift_seconds=.002, correction_seconds=.002)
        with patch("ditnotes.audio_alignment.compare_audio", return_value=result) as compare:
            with patch("ditnotes.library._catalog", side_effect=OSError("interrupted")), self.assertRaises(OSError):
                self.tick()
            self.tick()
            self.tick()
            self.assertEqual(compare.call_count, 1)
        state = json.loads(self.state.read_text())
        self.assertTrue(state["preserved"])
        camera, wav = state["paths"][self.cam], state["paths"][self.mic]
        catalog = json.loads((self.notes/"catalog.json").read_text())
        link = next(a for a in catalog["assets"] if a["id"] == "ltc")["synced_audio"][0]
        self.assertEqual(link["alignment"], result)
        self.assertEqual(link["offset_seconds"], -1)
        for source in (camera, wav):
            source["stat"]["size"] += 1
            self.assertIsNone(current_alignment(camera, wav, link))
            source["stat"]["size"] -= 1
        self.assertIsNone(current_alignment(camera, wav, dict(link, offset_seconds=2)))

    def test_discard_if_changed_or_stopped_during_decode(self):
        initial = self.state.read_bytes()
        with patch("ditnotes.audio_alignment.compare_audio", return_value=dict(status="offset")) as compare:
            def stop(*args):
                self.stop.set()
                return compare.return_value
            compare.side_effect = stop
            self.tick()
            self.assertEqual(self.state.read_bytes(), initial)
            self.stop.clear()

            def replace(*args):
                (self.root/self.mic).write_bytes(b"replaced")
                return compare.return_value
            compare.side_effect = replace
            self.tick()
            self.assertEqual(compare.call_count, 2)
            self.assertEqual(self.state.read_bytes(), initial)

    def test_correction_updates_timeline_once_and_manual_override_wins(self):
        from ditnotes.audio_alignment import apply_alignment, clock_link
        from ditnotes import library
        result = dict(status="offset", correction_seconds=-.075, points=[
            dict(camera_seconds=2.5, score=14, correction_seconds=-.074),
            dict(camera_seconds=34, score=20, correction_seconds=-.076)])
        def published():
            inventory = json.loads((self.notes/"catalog.json").read_text())
            return next(a for a in inventory["assets"] if a["id"] == "ltc")["synced_audio"][0]
        with patch("ditnotes.audio_alignment.compare_audio", return_value=result) as compare:
            self.tick()
            self.tick()
            self.assertEqual(compare.call_count, 1)
            self.assertEqual(compare.call_args.args[2]["offset_seconds"], -1)
        corrected = published()
        self.assertTrue(corrected["alignment"]["applied"])
        self.assertEqual(corrected["offset_seconds"], -1.075)
        self.assertEqual(corrected["end"], 38.925)
        self.assertEqual(clock_link(corrected)["end"], 39)
        self.assertNotIn("applied", result)
        apply_alignment(corrected, result, 40, 40)
        self.assertEqual(corrected, published())
        rows = json.loads(self.state.read_text())["paths"]
        rows[self.cam]["audio_overrides"] = {"wave": -1}
        library._catalog(self.notes, {"id":"test"}, rows)
        with patch("ditnotes.audio_alignment.compare_audio") as compare:
            self.tick()
            compare.assert_not_called()
        manual = published()
        self.assertTrue(manual["manual"])
        self.assertEqual(manual["offset_seconds"], -1)
        self.assertNotIn("alignment", manual)

    def test_drift_or_unstable_evidence_keeps_clock(self):
        from ditnotes.audio_alignment import apply_alignment
        for status, delta in [("offset", .017), ("drift", .001), ("inconclusive", .001)]:
            link = dict(offset_seconds=.2, start=.2, end=20)
            result = dict(status=status, correction_seconds=.08, points=[
                dict(camera_seconds=2, score=14, correction_seconds=.08-delta),
                dict(camera_seconds=17, score=14, correction_seconds=.08+delta)])
            apply_alignment(link, result, 20, 20)
            self.assertEqual(link["offset_seconds"], .2)
            self.assertNotIn("applied", link["alignment"])
