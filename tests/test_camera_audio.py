"""Camera speech routing without model downloads or operator media."""
import os
import shutil
import subprocess
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

from ditnotes.camera_engine import AnalysisError, Engine


class CameraAudio(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)
        self.engine = Engine(models_root=self.work)
        self.addCleanup(self.engine.close)
        self.probe = dict(
            format={"start_time": "1.5"},
            streams=[
                dict(codec_type="video", index=0),
                dict(codec_type="audio", index=1, channels=2, start_time="1.75"),
            ],
        )
        self.routing = dict(stream=1, ltc_channels=[0], listen_channels=[1])

    def extract(self):
        with patch("ditnotes.camera_engine._probe_timecode", return_value=self.routing):
            return self.engine._audio(self.work / "test.MP4", self.probe, self.work)

    def test_multiple_timecode_streams_and_clean_stream_use_selected_profile(self):
        self.probe["streams"].extend([dict(codec_type='audio', index=i,channels=2) for i in (2,3)])
        routing = dict(audio_streams=[
            self.routing,
            dict(stream=2,ltc_channels=[], listen_channels=[0,1]),
            dict(stream=3,ltc_channels=[1],listen_channels=[0]),
        ])
        def analyze(source, work):
            return self.engine._audio(source, self.probe, work)
        with patch.object(self.engine,'analyze',analyze), patch('ditnotes.camera_engine._probe_timecode') as probe, \
                patch('ditnotes.engine._run'), patch('ditnotes.camera_engine._run'):
            rows = self.engine.analyze_routed(self.work/'test.WAV',self.work,routing)
            probe.assert_not_called()
        self.assertEqual([r['stream_index'] for r in rows], [1,2,3])
        self.assertEqual([r.get('listen_channels') for r in rows], [[1],None,[0]])
        self.assertFalse(hasattr(self.engine, '_analysis_route'))

    def test_ordinary_audio_preserves_downmix(self):
        self.routing = {}
        with patch("ditnotes.engine._run") as run:
            self.assertEqual(self.extract()[0]["start_seconds"], 0.25)
            self.assertNotIn("-af", run.call_args.args[0])

    def test_reject_stale_or_conflicting_routing(self):
        for listen in ([0], [2], [1, 1]):
            self.routing["listen_channels"] = listen
            with self.assertRaises(AnalysisError):
                self.extract()

    def test_timecode_only_stream_leaves_other_audio_intact(self):
        self.routing["listen_channels"] = []
        self.probe["streams"].append(dict(codec_type="audio", index=2, channels=1))
        with patch("ditnotes.engine._run") as run:
            self.assertEqual([t["stream_index"] for t in self.extract()], [2])
            self.assertEqual(run.call_count, 1)
            self.assertIn("0:2", run.call_args.args[0])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required to encode the test MP4")
    @patch.dict(os.environ, PATH=os.environ["PATH"])
    def test_aac_selects_only_clean_channel_in_either_direction(self):
        for tone in (0, 1):
            self.routing.update(ltc_channels=[tone], listen_channels=[1 - tone])
            signals = ["0.8*sin(2*PI*2400*t)", "0.08*sin(2*PI*400*t)"]
            stereo = "|".join(reversed(signals) if tone else signals)
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=s=48x48:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    f"aevalsrc={stereo}:s=48000:d=1",
                    "-c:v",
                    "mpeg4",
                    "-c:a",
                    "aac",
                    str(self.work / "test.MP4"),
                ],
                check=True,
            )
            track = self.extract()[0]
            self.assertEqual(track["start_seconds"], 0.25)
            self.assertEqual(track["listen_channels"], [1 - tone])
            with wave.open(track["wav"]) as wav:
                self.assertEqual((wav.getnchannels(), wav.getframerate()), (1, 16000))
                samples = array("h", wav.readframes(16000))[4000:12000]
            crossings = sum((a < 0) != (b < 0) for a, b in zip(samples, samples[1:]))
            self.assertAlmostEqual(crossings, 400, delta=10)
