from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes.stream_compare import stream_digest


class StreamCompareTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs FFmpeg')
    def test_metadata_changes_match_but_alternate_sound_does_not(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a, b, c = [root / name for name in ('original.MP4', 'other card.mp4', 'other sound.mp4')]

            def ffmpeg(*args):
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', *args], check=True, timeout=15)

            ffmpeg(
                '-f',
                'lavfi',
                '-i',
                'color=s=32x32:d=1',
                '-f',
                'lavfi',
                '-i',
                'sine=frequency=500:duration=1',
                '-c:v',
                'mpeg4',
                '-c:a',
                'aac',
                a,
            )
            ffmpeg('-i', a, '-metadata', 'title=Different title', '-c', 'copy', b)
            ffmpeg(
                '-i',
                a,
                '-f',
                'lavfi',
                '-i',
                'sine=frequency=800:duration=1',
                '-map',
                '0:v',
                '-map',
                '1:a',
                '-c:v',
                'copy',
                '-c:a',
                'aac',
                c,
            )
            self.assertNotEqual(a.read_bytes(), b.read_bytes())
            original, tagged, changed = [stream_digest(f, threading.Event()) for f in (a, b, c)]
            self.assertEqual([kind for kind, _ in original], ['v', 'a'])
            self.assertEqual(original, tagged)
            self.assertEqual(original[0], changed[0])
            self.assertNotEqual(original[1], changed[1])
            c.write_bytes(b'bad file')
            self.assertIsNone(stream_digest(c, threading.Event()))

    def test_stopping_mid_scan_ends_process(self):
        cancel = threading.Event()
        with patch('ditnotes.stream_compare.subprocess.Popen') as launch:
            proc = launch.return_value.__enter__.return_value
            proc.poll.return_value = None

            def timeout(**kwargs):
                cancel.set()
                raise subprocess.TimeoutExpired('ffmpeg', kwargs['timeout'])

            proc.communicate.side_effect = timeout
            self.assertIsNone(stream_digest('camera.mp4', cancel))
            proc.kill.assert_called_once()
            self.assertIsNone(stream_digest('camera.mp4', cancel))
            self.assertIsNone(stream_digest('camera.osv', threading.Event()))
            launch.assert_called_once()

    def test_unavailable(self):
        with patch('ditnotes.stream_compare.subprocess.Popen', side_effect=FileNotFoundError):
            self.assertIsNone(stream_digest('camera.mp4', threading.Event()))
