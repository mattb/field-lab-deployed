import http.client
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes.clean_playback import _audio
from ditnotes.server import create_server
from tests.test_metadata_api import Backend


class CleanPlayback(unittest.TestCase):
    def test_reuses_probe_only_while_file_unchanged(self):
        from ditnotes import clean_playback as playback
        with tempfile.TemporaryFile() as source, patch.object(playback, '_probes', {}), \
                patch.object(playback, '_probe', return_value=(8, {})) as probe:
            for _ in range(3):
                self.assertEqual(playback._preview_info(source, "mov", None), (8, {}))
            self.assertEqual(probe.call_count, 1)
            source.write(b'changed')
            source.flush()
            playback._preview_info(source, "mov", None)
            self.assertEqual(probe.call_count, 2)

    def test_video_toolbox_path_and_fallback_keep_clean_channel(self):
        from ditnotes import clean_playback as playback
        audio = _audio(dict(stream=0, channels=2, ltc_channels=[1], listen_channels=[0]))
        video = dict(codec_name='hevc', width=3840, height=2160)
        with tempfile.TemporaryFile() as source, patch.object(playback.sys, 'platform', 'darwin'), \
                patch.object(playback, '_run', side_effect=[
                    subprocess.CalledProcessError(1, 'ffmpeg'), b'compatible', b'large']) as run:
            self.assertEqual(playback._segment(source, 4, audio, video=video), b'compatible')
            self.assertEqual(playback._segment(source, 8, audio, video=dict(video,width=7680)), b'large')
            fast, retry, large = [c.args[1] for c in run.call_args_list]
            self.assertIn('videotoolbox_vld', fast)
            self.assertNotIn('-vf', fast)
            for request in (retry, large):
                self.assertIn('-vf', request)
                self.assertNotIn('videotoolbox_vld', request)
            for request in (fast, retry, large):
                self.assertIn('pan=mono|c0<c0', request)

    def test_abandoned_request_stops_running_converter(self):
        import socket
        import sys
        from ditnotes.clean_playback import _run
        client, server = socket.socketpair()
        with client, server, tempfile.TemporaryFile() as source:
            timer = threading.Timer(.15, client.close)
            timer.start()
            try:
                with self.assertRaises(ConnectionAbortedError):
                    _run(source, [sys.executable, '-c', 'import time; time.sleep(10)'], 3, server)
            finally:
                timer.join()

    def test_routing_fails_closed(self):
        base = dict(stream=0, ltc_channels=[0], listen_channels=[1])
        self.assertIn("pan=mono|c0<c1", _audio(base))
        self.assertEqual(_audio(dict(base, listen_channels=[])), ["-an"])
        for changes in (
            dict(stream="0?"),
            dict(ltc_channels=[]),
            dict(listen_channels=[0, 1]),
            dict(listen_channels=["0"]),
            dict(ltc_channels=[-1]),
        ):
            with self.assertRaises(ValueError):
                _audio(dict(base, **changes))

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_seek_and_audio_channels(self):
        import numpy as np

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name).resolve()
        clip = project / "card #1.mp4"
        url = "/media/card%20%231.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=s=256x192:d=5.5",
                "-f",
                "lavfi",
                "-i",
                "aevalsrc=0.25*sin(2*PI*500*t)|0.25*sin(2*PI*2000*t):s=48000:d=5.5",
                "-c:v",
                "mpeg4",
                "-c:a",
                "aac",
                str(clip),
            ],
            check=True,
        )
        raw = clip.read_bytes()
        notes = project / "_DIT_NOTES"
        notes.mkdir()
        asset = dict(
            id="test",
            kind="video",
            relative_path=clip.name,
            media_url=url,
            timecode_audio=dict(stream=1, ltc_channels=[1], listen_channels=[0]),
        )
        (notes / "catalog.json").write_text(json.dumps(dict(project=dict(id="test"), assets=[asset])))
        with patch("ditnotes.server.SearchBackend", Backend), patch(
            "ditnotes.metadata_api.MetadataAPI._loop", return_value=None
        ):
            server = create_server(project, 0, Path.cwd())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def get(path, expected=200):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=12)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                self.assertEqual(response.status, expected)
                return response.read()
            finally:
                conn.close()

        manifest = get(url + "?listen=playlist")
        self.assertIn(b"card%20%231.mp4?listen=4.ts", manifest)
        get(url + "?listen=8.ts", 404)
        get(url + "?listen=0.ts&stream=0", 404)
        get(url + "?listen=sample&start=0&length=99999", 404)
        for request in ["4.ts", "sample&start=2000&length=1250"]:
            content = get(url + "?listen=" + request)
            samples = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-map",
                    "0:a:0",
                    "-ar",
                    "48000",
                    "-f",
                    "f32le",
                    "pipe:1",
                ],
                input=content,
                stdout=subprocess.PIPE,
                check=True,
            )
            pcm = np.frombuffer(samples.stdout, dtype="<f4")
            self.assertTrue(48000 < len(pcm) < 80000)
            power = np.abs(np.fft.rfft(pcm[:48000]))
            self.assertGreater(power[500], 100)
            self.assertLess(power[2000], power[500] / 100)
        self.assertEqual(get(url), raw)
        self.assertEqual(clip.read_bytes(), raw)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_more_than_one_stream_and_wav(self):
        import numpy as np
        from ditnotes.clean_playback import _probe, _segment
        from ditnotes.static_export import _listening_copy

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        mic = ["-f", "lavfi", "-i", "aevalsrc=0.25*sin(2*PI*500*t)|0.25*sin(2*PI*2000*t):s=48000:d=1.5"]
        video = ["-f", "lavfi", "-i", "color=s=1440x810:d=1.5"]
        extra = ["-f", "lavfi", "-i", "aevalsrc=0.25*sin(2*PI*700*t)|0.25*sin(2*PI*900*t):s=48000:d=1.5"]
        for wav in (False, True):
            clip = root / ("mic.wav" if wav else "camera.mov")
            preview = root / ("mic.m4a" if wav else "camera.mp4")
            container = "wav" if wav else "mov"
            inputs = (
                mic
                if wav
                else video + mic + extra + ["-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "mpeg4"]
            )
            subprocess.run(["ffmpeg", "-v", "error", *inputs, "-c:a", "pcm_s24le", str(clip)], check=True)
            base = dict(stream=0 if wav else 1, channels=2, listen_channels=[0], ltc_channels=[1])
            tracks = (
                [base] if wav else [base, dict(stream=2, channels=2, listen_channels=[0, 1], ltc_channels=[])]
            )
            info = dict(base, audio_streams=tracks)
            with clip.open("rb") as src:
                _, v = _probe(src, container)
                src.seek(0)
                data = _segment(src, 0, _audio(info), container, v)
            _listening_copy(root, clip, preview, info, 1.5)
            for payload in (data, preview.read_bytes()):
                if not wav:
                    size = subprocess.check_output(
                        [
                            "ffprobe",
                            "-v",
                            "error",
                            "-select_streams",
                            "v:0",
                            "-show_entries",
                            "stream=width,height",
                            "-of",
                            "csv=p=0",
                            "pipe:0",
                        ],
                        input=payload,
                    )
                    self.assertIn(b"1440,810", size)
                samples = subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-i", "pipe:0", "-map", "0:a:0", "-f", "f32le", "pipe:1"],
                    input=payload,
                )
                pcm = np.frombuffer(samples, dtype="<f4").reshape(-1, 1 if wav else 2)
                power = np.abs(np.fft.rfft(pcm[4800:52800], axis=0))
                self.assertGreater(power[500].min(), 100)
                self.assertLess(power[2000].max(), power[500].min() / 100)
                if not wav:
                    for side, hz in enumerate((700, 900)):
                        self.assertGreater(power[hz, side], 100)
                        self.assertLess(power[hz, 1 - side], power[hz, side] / 10)
