"""No Adobe process or cache required. Every project and cache lives in a disposable home."""
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ditnotes import premiere_search_repair as repair
from tests.test_premiere_search_diagnostics import pair, project_bytes, GUID


class RepairTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        home = patch.object(Path, 'home', return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        host = patch.object(repair, 'is_premiere_running', return_value=False)
        self.running = host.start()
        self.addCleanup(host.stop)
        self.project = self.home/'Ingests'
        self.project.mkdir()
        self.path = self.project/'Field Lab — current.prproj'
        self.path.write_bytes(project_bytes('b'))
        pair(self.project, self.path, {})
        self.cache = repair.cache_path(self.path)
        self.assertEqual(self.cache.name, self.path.stem+GUID+'.prmdc2')
        self.cache.parent.mkdir(parents=True)
        self.files = [self.cache.with_name(self.cache.name+suffix) for suffix in ('', '-wal', '-shm')]
        for file in self.files:
            file.write_text(file.name)
        self.other = self.cache.with_name(self.cache.name+'-other')
        self.other.write_text('other project')
        self.parked = self.home/'Library/Application Support/Field Lab/Search Repairs/trial'

    def prepare(self):
        return repair.prepare(self.project, expected_path=self.path, repair_id='trial')

    def test_phase_replay_does_not_park_rebuilt_cache_or_replace_later_edits(self):
        # The working project now has different editorial content from the old trial.
        new = gzip.compress(gzip.decompress(project_bytes('b')).replace(b'PRIVATE', b'new edit'))
        self.path.write_bytes(new)
        result = self.prepare()
        self.assertEqual(result['moved'], 3)
        self.assertEqual(self.path.read_bytes(), new)
        self.assertEqual((self.project/result['backup']).read_bytes(), new)
        self.assertEqual(self.other.read_text(), 'other project')
        for file in self.files:
            self.assertFalse(file.exists())
            self.assertEqual((self.parked/file.name).read_text(), file.name)
        self.cache.write_text('new index')
        current = project_bytes('a')
        self.path.write_bytes(current)
        self.assertEqual(self.prepare(), result)
        self.assertEqual(self.cache.read_text(), 'new index')
        self.assertEqual(self.path.read_bytes(), current)
        self.assertEqual((self.project/result['backup']).read_bytes(), new)

    def test_host_opened_after_backup(self):
        self.running.side_effect = [False, True]
        with self.assertRaisesRegex(RuntimeError, 'quit Premiere'):
            self.prepare()
        self.assertTrue(all(file.exists() for file in self.files))
        self.running.side_effect = None
        self.prepare()
        self.assertEqual(len(list(self.project.glob('*.prproj'))), 2)

    def test_backup_write_failure_leaves_cache_intact(self):
        with patch.object(repair.shutil, 'copyfileobj', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(RuntimeError, 'free space'):
                self.prepare()
        self.assertTrue(all(file.exists() for file in self.files))
        self.assertEqual(list(self.project.glob('*.prproj')), [self.path])
        self.assertFalse(list(self.project.glob('*.part')))

    def test_failed_sidecar_move_rolls_back_entire_set(self):
        original = Path.rename
        def interrupted(src, dst):
            if src == self.files[2]:
                raise KeyboardInterrupt
            return original(src, dst)
        with patch.object(Path, 'rename', interrupted), self.assertRaises(KeyboardInterrupt):
            self.prepare()
        self.assertTrue(all(file.read_text() == file.name for file in self.files))
        self.assertFalse(any((self.parked/file.name).exists() for file in self.files))

    def _simulate_crash(self):
        self.running.side_effect = [False, True]
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.running.side_effect = None
        self.cache.rename(self.parked/self.cache.name)

    def test_cache_recreated_after_crash_is_untouched(self):
        self._simulate_crash()
        self.cache.write_text('new index')
        with self.assertRaisesRegex(RuntimeError, 'new search index'):
            self.prepare()
        self.assertEqual(self.cache.read_text(), 'new index')
        self.assertTrue(all(file.read_text() == file.name for file in self.files[1:]))

    def test_crash_after_first_move_resumes_only_old_files(self):
        self._simulate_crash()
        self.assertEqual(json.loads((self.parked/'repair.json').read_text())['state'], 'preparing')
        result = self.prepare()
        self.assertEqual(result['moved'], 3)
        self.assertTrue(all((self.parked/file.name).read_text() == file.name for file in self.files))
        self.assertEqual(len(list(self.project.glob('*.prproj'))), 2)

    def test_interrupted_then_new_project_save_does_not_resume_old_move(self):
        self.running.side_effect = [False, True]
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.path.write_bytes(project_bytes('a'))
        self.running.side_effect = None
        with self.assertRaisesRegex(RuntimeError, 'newer save'):
            self.prepare()
        self.assertTrue(all(file.exists() for file in self.files))

    def test_cache_absent_or_symlink_and_changed_pair(self):
        self.cache.unlink()
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.cache.symlink_to(self.other)
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.assertTrue(self.cache.is_symlink())
        self.assertTrue(all(file.exists() for file in self.files))
        alternate = self.project/'new.prproj'
        alternate.write_bytes(self.path.read_bytes())
        pair(self.project, alternate, {})
        with self.assertRaisesRegex(RuntimeError, 'paired project changed'):
            self.prepare()
        pair(self.project, self.home/'outside.prproj', {})
        with self.assertRaises(RuntimeError):
            self.prepare()

    def test_alternate_path_to_same_ingest(self):
        alias = self.home/'alias'
        alias.symlink_to(self.project)
        self.assertEqual(repair.prepare(alias, alias/self.path.name)['moved'], 3)

    def test_no_sidecars_and_only_one_backup(self):
        for file in self.files[1:]:
            file.unlink()
        self.assertEqual(self.prepare()['moved'], 1)
        self.assertEqual(len(list(self.project.glob('*.prproj'))), 2)

    def test_failure_to_verify_bytes_stops_before_cache_move(self):
        with patch.object(repair.shutil, 'copyfileobj', return_value=None):
            with self.assertRaises(RuntimeError):
                self.prepare()
        self.assertTrue(all(file.exists() for file in self.files))
        self.assertFalse(list(self.project.glob('*.part')))


class PremiereDetectionTests(unittest.TestCase):
    @patch.object(repair.sys, 'platform', 'darwin')
    @patch.object(subprocess, 'run')
    def test_process_list_is_required(self, run):
        run.return_value.stdout = '/bin/ps\n/System/Library/Finder'
        self.assertFalse(repair.is_premiere_running())
        run.return_value.stdout += '\n/Applications/Adobe Premiere Pro 2027/Adobe Premiere Pro 2027.app/Contents/MacOS/Adobe Premiere Pro 2027'
        self.assertTrue(repair.is_premiere_running())
        run.return_value.stdout = ''
        self.assertTrue(repair.is_premiere_running())
        run.side_effect = subprocess.TimeoutExpired('ps', 3)
        self.assertTrue(repair.is_premiere_running())
