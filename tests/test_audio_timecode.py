"""Offline synthetic clock, late-card and recovery checks. No field footage required."""
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from ditnotes import audio_timecode as tc, library
from ditnotes.diagnostics import Diagnostics
from ditnotes.project_store import ProjectStore


def signal(rate, drop=False):
    # 01:02:03:00, then run through the next second.
    halves = []
    level = 1
    for frame in range(round(rate) * 2):
        bits = [0] * 64
        for i, value in enumerate((frame % round(rate), 3 + frame // round(rate), 2, 1)):
            for j in range(4):
                bits[16 * i + j] = (value % 10 >> j) & 1
                bits[16 * i + 8 + j] = (value // 10 >> j) & 1
        bits[10] = int(drop)
        for bit in bits + list(map(int, "0011111111111101")):
            level *= -1
            halves.append(level)
            if bit:
                level *= -1
            halves.append(level)
    edges = np.rint(np.arange(len(halves) + 1) * 48000 / (160 * rate)).astype(int)
    return np.repeat(halves, np.diff(edges)) * 0.3


def chunk(key, body):
    return struct.pack("<4sI", key, len(body)) + body + b"\0" * (len(body) % 2)


class AudioTimecode(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_clock_and_rejection(self):
        for rate in tc.RATES:
            with self.subTest(rate=rate):
                start, fps = tc.decode_ltc(signal(rate), round(rate))
                self.assertEqual(fps, rate)
                self.assertAlmostEqual(start, 3723 * round(rate) / rate, places=4)
        rate = 30000 / 1001
        start, _ = tc.decode_ltc(signal(rate, True))
        self.assertAlmostEqual(start, (3723 * 30 - 112) / rate, places=4)
        for data in (
            np.zeros(48000),
            np.sin(np.arange(48000) * 0.3),
            np.random.default_rng(9).normal(size=96000),
        ):
            self.assertIsNone(tc.decode_ltc(data))

    def test_reversed_aac_mp4_with_rounded_camera_fps(self):
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("requires ffmpeg")
        dest = self.root / "camera.MP4"
        tone = signal(24000 / 1001)
        samples = np.column_stack([0.1 * np.sin(np.arange(len(tone)) * 0.05), tone]).astype("<f4")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=s=64x64:r=24:d=2",
                "-f",
                "f32le",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-i",
                "-",
                "-c:v",
                "mpeg4",
                "-c:a",
                "aac",
                str(dest),
            ],
            input=samples.tobytes(),
            check=True,
        )
        code = tc.probe_audio(dest)
        self.assertEqual(code["ltc_channels"], [1])
        self.assertEqual(code["listen_channels"], [0])
        self.assertAlmostEqual(code["clock"], 3723 * 1.001, places=3)

    def test_wave_retry_and_midnight(self):
        path = self.root / "mic.WAV"
        bext = bytearray(602)
        bext[320:330] = b"2026-10-20"
        fmt = struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16)
        for samples in (0, 25871870):
            struct.pack_into("<Q", bext, 338, samples)
            body = (
                b"WAVE"
                + chunk(b"fmt ", fmt)
                + chunk(b"bext", bext)
                + chunk(b"data", b"abc")
                + chunk(b"iXML", b"<TIMECODE_RATE>24000/1001</TIMECODE_RATE>")
            )
            path.write_bytes(chunk(b"RIFF", body))
            with patch.object(tc, "_wave", side_effect=OSError):
                self.assertIsNone(tc.probe_evidence(path))
            self.assertEqual(
                tc.probe_audio(path),
                dict(day="2026-10-20", kind="wave", clock=samples / 48000, rate=24000 / 1001),
            )

    def test_delayed_card_dump_with_stale_recorder_clock(self):
        from datetime import datetime

        record = dict(
            timecode_audio=dict(kind="ltc", day="2018-12-04"),
            stat=dict(mtime_ns=int(datetime(2026, 10, 20, 20, 10).timestamp() * 1e9)),
        )
        self.assertEqual(tc.recording_day("20261022/Ninja/cam.mov", record), "2026-10-20")

    def test_same_day_overlaps_only_and_diagnostics(self):
        assets = []
        records = {}

        def add(name, clock, duration, day="2026-10-20", rate=25):
            path = "20261020/" + name
            kind = "wave" if name.endswith(".wav") else "ltc"
            records[path] = dict(
                timecode_audio=dict(kind=kind, clock=clock, rate=rate, day=day), clock_version=tc.VERSION
            )
            assets.append(dict(relative_path=path, name=Path(name).name, id=name, duration=duration))
            return assets[-1]

        a = add("card1/a.MOV", 12, 10, "2018-12-04")
        b = add("card2/b.MP4", 28, 8)
        add("card3/TX01.wav", 0, 30)
        add("card4/TX02.wav", 17, 10)
        add("card5/wrong.wav", 0, 42, "2026-10-21")
        add("card6/before.wav", 2, 10)
        add("card7/mismatch.wav", 0, 42, rate=24)
        tc.link_audio(assets, records)
        self.assertEqual(
            [(x["channel_label"], x["start"], x["end"], x["offset_seconds"]) for x in a["synced_audio"]],
            [("TX01", 0, 10, -12), ("TX02", 5, 10, 5)],
        )
        self.assertEqual([x["end"] for x in b["synced_audio"]], [2])
        diag = Diagnostics()
        diag.response(SimpleNamespace(path="/api/catalog"), dict(assets=assets), 200)
        self.assertEqual(diag.audio["links"], 3)
        self.assertNotIn("card", json.dumps(diag.audio))
        tc.link_audio(assets[:2], records)
        self.assertNotIn("synced_audio", a)

    def test_upgrade_and_restart_keep_edits(self):
        class Engine:
            def analyze(self, source, folder):
                (folder / "result.json").write_text(
                    json.dumps(dict(duration=12, status="complete", tracks=[], highlights=[]))
                )

        card = self.root / "20261020"
        card.mkdir()
        for name in ("a.mov", "b.mp4"):
            (card / name).write_bytes(name.encode())
        with patch.object(library, "probe_evidence", return_value=None):
            library.process(card, self.root, engine=Engine())
        notes = self.root / "_DIT_NOTES"

        def read(name):
            return json.loads((notes / name).read_text())

        asset = read("catalog.json")["assets"][0]
        db = notes / "project.sqlite3"
        identity = read("project.json")["id"]
        with ProjectStore(db, identity) as store:
            store.add_annotation(asset["content_id"], "Field note")
            store.set_asset_tags(asset["content_id"], ["Fish"], 0)
        code = dict(kind="ltc", clock=10, rate=25, stream=1, ltc_channels=[0], listen_channels=[1])
        rel = asset["relative_path"]
        self.assertTrue(
            library.publish_durations(self.root, {rel: (library._stat(self.root / rel), None, code)})
        )
        self.assertEqual(library.reconcile(self.root)["pending"], [rel])
        library.process(self.root / rel, self.root, engine=Engine())
        self.assertEqual(library.reconcile(self.root)["pending"], [])
        updated = read("catalog.json")["assets"][0]
        self.assertEqual(updated["id"], asset["id"])
        self.assertEqual(updated["timecode_audio"], code)
        with ProjectStore(db, identity) as store:
            self.assertEqual(store.annotations(updated["content_id"])[0]["text"], "Field note")
            self.assertEqual(store.asset_tags(updated["content_id"])["tags"][0]["name"], "Fish")
