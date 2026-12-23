"""Production frame sampling uses disposable fixtures and no AI model downloads."""
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ditnotes import frame_sampling as sampling
from ditnotes.camera_engine import AnalysisError, Engine


class FrameSampling(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.engine = Engine(models_root=self.root)
        self.addCleanup(self.engine.close)

    def test_no_osv_or_attached_picture(self):
        with patch.object(sampling, '_run') as run:
            with self.assertRaisesRegex(AnalysisError, 'LRF'):
                self.engine._video(self.root/'360.OSV', {}, self.root, self.root)
            probe = dict(streams=[dict(codec_type='video', disposition={'attached_pic': 1})])
            self.assertEqual(self.engine._video(self.root/'song.m4a', probe, self.root, self.root), [])
            run.assert_not_called()

    def test_no_partial_batch_on_decoder_failure(self):
        def partial(command, timeout):
            Path(command[-1].replace('%d', '0')).write_bytes(b'partial')
            raise AnalysisError('extraction', 'decode failure')

        with patch.object(sampling, '_run', side_effect=partial), \
                patch.object(self.engine, '_frame', side_effect=AnalysisError('extraction', 'failed')):
            with self.assertRaisesRegex(AnalysisError, 'failed'):
                list(sampling._extract(self.engine, self.root/'clip.mp4', dict(index=0),
                                       0, 320, self.root, [0, 2]))
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
    def test_batched_seeks_match_independent_keyframes(self):
        source = self.root/'camera one.mov'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=128x72:rate=12:duration=9', '-output_ts_offset', '12.375',
                        '-c:v', 'mpeg4', '-g', '31', str(source)], check=True)
        video = dict(index=0, width=128, height=72)
        output = self.root/'scratch 100% work'
        output.mkdir()
        offsets = [0, 2, 4, 6, 8]
        with patch.object(sampling, '_run', wraps=sampling._run) as run, \
                patch.object(self.engine, '_frame', side_effect=AssertionError('unneeded fallback')):
            rows = list(sampling._extract(self.engine, source, video, 12.375, 320, output, offsets))
            self.assertEqual(run.call_count, 1)
        self.assertEqual([row['requested_seconds'] for row in rows], offsets)
        for i, row in enumerate(rows):
            expected = self.engine._frame(source, offsets[i], i, 320, self.root, 12.375)
            self.assertAlmostEqual(row['seconds'], expected['seconds'], delta=.001)
            self.assertEqual(Path(row['image']).read_bytes(), Path(expected['image']).read_bytes())

    @unittest.skipUnless(importlib.util.find_spec('PIL'), 'needs Pillow')
    def test_hour_retains_brief_events_and_coverage_with_bounded_scratch(self):
        from PIL import Image
        moments = (242, 3054)
        candidates = []
        peak = 0

        def extract(engine, source, video, origin, width, directory, times):
            nonlocal peak
            for i, seconds in enumerate(times):
                path = directory/f'{i}.jpg'
                color = (255, 255, 255) if seconds == moments[0] else (
                    (0, 255, 0) if seconds == moments[1] else (50 + i % 64, 50 + i // 64, 50))
                Image.new('RGB', (16, 16), color).save(path, format='PNG')
                if i % 100 == 0:
                    peak = max(peak, len(list(directory.iterdir())))
                yield dict(seconds=seconds, source_pts=seconds, requested_seconds=seconds, image=str(path))

        def select(command, timeout):
            frames = json.loads(Path(command[1]).read_text())['frames']
            candidates.extend(f['seconds'] for f in frames)
            self.assertTrue(all(Path(f['image']).is_file() for f in frames))
            Path(command[2]).write_text(json.dumps(dict(frames=frames, selected_indices=[0], distances=[])))

        self.engine.native = Path(__file__)
        probe = dict(streams=[dict(codec_type='video', index=0, duration=3600)], format={})
        with patch.object(sampling, '_extract', side_effect=extract), patch.object(sampling, '_run', side_effect=select):
            rows = self.engine._video(self.root/'clip.mp4', probe, self.root, self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(candidates), 192)
        self.assertLessEqual(peak, 240)
        self.assertEqual((candidates[0], candidates[-1]), (0, 3598))
        self.assertLess(max(b-a for a, b in zip(candidates, candidates[1:])), 32)
        self.assertTrue(set(moments).issubset(candidates))
