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
