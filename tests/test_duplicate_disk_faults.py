"""Disk-only rows must never widen the selected set, even after interruption."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from ditnotes import duplicates
from tests import test_duplicates


class DiskFaults(unittest.TestCase):
    def setUp(self):
        self.f = f = test_duplicates.DuplicateSafety()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.extra = f.project / '20261214/Pocket4P-B-019/DCIM' / f.keep.name
        self.extra.parent.mkdir(parents=True)
        self.extra.write_bytes(f.keep.read_bytes())
        self.original_preview = f.keep.with_suffix('.LRF')
        self.preview = f.src.with_suffix('.LRF')
        self.disk_preview = self.extra.with_suffix('.LRF')
        for path in (self.original_preview, self.preview, self.disk_preview):
            path.write_bytes(b'camera preview')

    def choices(self):
        view = duplicates.review(self.f.project, disk=True)
        pairs = {}
        for group in view['groups']:
            original = next(row for row in group['copies'] if row['asset'] == group['keep'])
            for row in group['copies']:
                if row['delete']:
                    path = self.f.project / row['path']
                    self.assertNotIn(path, pairs, 'same physical path offered twice')
                    pairs[path] = dict(
                        asset=row['asset'],
                        keep=group['keep'],
                        digest=group['digest'],
                        keep_path=original['path'],
                        path=row['path'],
                        size=group['size'],
                    )
        return view, pairs

    def choose(self, *paths):
        view, pairs = self.choices()
        for path in paths:
            self.assertIn(path, pairs)
        return dict(
            action='delete_selected',
            project=view['project'],
            disk=True,
            plan=view['plan'],
            selected=[pairs[p]['asset'] for p in paths],
            pairs=[pairs[p] for p in paths],
        )

    def media(self):
        return {
            path: path.read_bytes()
            for path in self.f.project.rglob('*')
            if path.is_file() and self.f.notes not in path.parents
        }

    def test_indexed_clip_only_then_historical_preview_only(self):
        before = self.media()
        f = self.f
        self.assertEqual(duplicates.change(f.project, self.choose(f.src)), 1)
        del before[f.src]
        self.assertEqual(self.media(), before)
        self.assertEqual(duplicates.change(f.project, self.choose(self.preview)), 1)
        del before[self.preview]
        self.assertEqual(self.media(), before)
        self.assertEqual(f.redirects(), {'copy': 'keeper'})
        f.assert_removed_only({'copy'})

    def test_previews_do_not_prove_two_different_movies_match(self):
        # All the previews match. The recording itself differs by a single byte.
        self.extra.write_bytes(self.f.keep.read_bytes()[:-1] + b'X')
        different = self.extra.with_name('unrelated.LRF')
        different.write_bytes(self.original_preview.read_bytes())
        _, pairs = self.choices()
        for path in (self.extra, self.disk_preview, different):
            self.assertNotIn(path, pairs)
        self.assertIn(self.preview, pairs)

    def test_recording_match_does_not_prove_preview_matches(self):
        self.disk_preview.write_bytes(b'camera previeX')
        self.assertEqual(self.disk_preview.stat().st_size, self.original_preview.stat().st_size)
        _, pairs = self.choices()
        self.assertNotIn(self.disk_preview, pairs)
        self.assertEqual(duplicates.change(self.f.project, self.choose(self.extra)), 1)
        self.assertEqual(self.disk_preview.read_bytes(), b'camera previeX')
        self.f.verify()

    def test_failed_or_empty_file_names_alone_never_authorize_cleanup(self):
        # Neither a same-named empty file nor two copies of an unseen movie have a verified keeper.
        self.extra.write_bytes(b'')
        unseen = self.extra.with_name('new.MP4')
        unseen.write_bytes(b'a recording outside the Library')
        other = self.f.project / '20261215/Next/new.MP4'
        other.parent.mkdir(parents=True)
        other.write_bytes(unseen.read_bytes())
        _, pairs = self.choices()
        for path in (self.extra, unseen, other):
            self.assertNotIn(path, pairs)

    def transfer(self, status, minute):
        logs = self.f.project / 'Transfer Logs' / '2026-12-14'
        logs.mkdir(parents=True, exist_ok=True)
        log = logs / f'OffShoot Log - 2026-12-14 at 20.{minute}.10 - Pocket4P-B - ThunderBlade.json'
        log.write_text(
            json.dumps(
                dict(
                    version='1.1',
                    systemInfo='OffShoot 26.3',
                    status=status,
                    started=f'2026-12-14T20:{minute}:10+13:00',
                    destination={'path': str(self.extra.parents[1])},
                )
            )
        )

    def test_failed_transfer_before_first_success(self):
        with patch('ditnotes.disk_copies._earlier', return_value=False):
            self.assertNotIn(self.extra, self.choices()[1])
            self.transfer('failed', 43)
            request = self.choose(self.extra, self.disk_preview)
            before = self.media()
            self.assertEqual(duplicates.change(self.f.project, request), 2)
            del before[self.extra], before[self.disk_preview]
            self.assertEqual(self.media(), before)

    def test_failed_placeholder_replaced_with_live_footage(self):
        self.transfer('failed', 43)
        self.extra.write_bytes(b'')
        request = self.choose(self.extra)
        self.extra.write_bytes(b'the only copy on disk')
        before = self.media()
        with self.assertRaises(ValueError):
            duplicates.change(self.f.project, request)
        self.assertEqual(self.media(), before)
        self.f.verify()

    def test_transfer_retry_preserves_even_identical_files_and_placeholders(self):
        self.transfer('failed', 43)
        self.disk_preview.write_bytes(b'')
        request = self.choose(self.extra, self.disk_preview)
        self.transfer('in progress', 45)
        before = self.media()
        with self.assertRaises(ValueError):
            duplicates.change(self.f.project, request)
        _, pairs = self.choices()
        self.assertNotIn(self.extra, pairs)
        self.assertNotIn(self.disk_preview, pairs)
        self.assertEqual(self.media(), before)
        self.f.verify()

    def test_stale_disk_selection_cannot_delete_a_new_recording(self):
        request = self.choose(self.extra)
        self.extra.write_bytes(b'different data')
        self.assertEqual(self.extra.stat().st_size, self.f.keep.stat().st_size)
        before = self.media()
        with self.assertRaises(ValueError):
            duplicates.change(self.f.project, request)
        self.assertEqual(self.media(), before)
        self.f.verify()

    def test_changed_keeper_preview_blocks_removal(self):
        request = self.choose(self.preview)
        self.original_preview.write_bytes(b'camera previeX')
        before = self.media()
        with self.assertRaises(ValueError):
            duplicates.change(self.f.project, request)
        self.assertEqual(self.media(), before)
        self.f.verify()

    def test_unrelated_new_card_does_not_expand_old_selection(self):
        request = self.choose(self.extra)
        later = self.f.project / '20261215/Next/DCIM' / self.f.keep.name
        later.parent.mkdir(parents=True)
        later.write_bytes(self.extra.read_bytes())
        before = self.media()
        self.assertEqual(duplicates.change(self.f.project, request), 1)
        del before[self.extra]
        self.assertEqual(self.media(), before)
        self.f.verify()

    def test_links_and_files_outside_ingests_are_never_targets(self):
        original = self.f.keep
        hard = self.extra.with_name('other.MP4')
        os.link(self.extra, hard)
        self.disk_preview.unlink()
        self.disk_preview.symlink_to(self.original_preview)
        alias = self.extra.with_name('movie.MP4')
        alias.symlink_to(original)
        (self.extra.parent / 'shortcut').symlink_to(original.parent, target_is_directory=True)
        private = self.f.notes / 'test.MP4'
        private.write_bytes(original.read_bytes())
        _, pairs = self.choices()
        self.assertEqual(set(pairs), {self.f.src, self.preview})
        self.assertEqual(private.read_bytes(), original.read_bytes())

    def test_replaced_keeper_during_removal_preserves_the_selected_file(self):
        request = self.choose(self.preview)
        real_move = duplicates._move

        def swap(source, destination):
            real_move(source, destination)
            if source == self.preview:
                self.original_preview.rename(self.original_preview.with_suffix('.old'))
                self.original_preview.write_bytes(b'camera previeX')

        with patch.object(duplicates, '_move', swap), self.assertRaises(ValueError):
            duplicates.change(self.f.project, request)
        self.assertEqual(self.preview.read_bytes(), b'camera preview')
        self.assertEqual(self.original_preview.read_bytes(), b'camera previeX')
        self.assertFalse(list(self.f.folder.glob('*.bin')))
        self.f.verify()

    def test_power_loss_after_staging_preview_restores_without_deleting(self):
        request = self.choose(self.preview)
        before = self.media()
        child = """
import json, os, sys
from pathlib import Path
from ditnotes import duplicates
move = duplicates._move
def interrupt(source, target):
    move(source, target)
    os._exit(83)
duplicates._move = interrupt
duplicates.change(Path(sys.argv[1]), json.load(sys.stdin))
"""
        result = subprocess.run(
            [sys.executable, '-c', child, str(self.f.project)],
            cwd=Path(__file__).resolve().parents[1],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 83, result.stderr)
        self.assertFalse(self.preview.exists())
        self.assertEqual(len(list(self.f.folder.glob('*.bin'))), 1)
        # A normal startup review must recover even if the user doesn't run another disk scan.
        duplicates.review(self.f.project)
        self.assertEqual(self.media(), before)
        self.assertFalse(list(self.f.folder.glob('*.bin')))
        self.f.verify()
        self.assertEqual(duplicates.change(self.f.project, self.choose(self.preview)), 1)
        del before[self.preview]
        self.assertEqual(self.media(), before)

    def test_partial_failure_mixed_batch_reconciles_only_completed_removals(self):
        f = self.f
        request = self.choose(f.src, self.preview, self.extra)
        before = self.media()
        completed = []
        unlink = Path.unlink

        def fault(path, *args, **kwargs):
            if path.parent == f.folder and path.suffix == '.bin':
                if completed:
                    raise OSError('Drive unavailable')
                items = json.loads((f.folder / 'cleanup.json').read_text())['items']
                completed.append(
                    f.project / next(item['path'] for item in items if item['id'] == path.stem)
                )
            return unlink(path, *args, **kwargs)

        with patch.object(Path, 'unlink', fault), self.assertRaises(OSError):
            duplicates.change(f.project, request)
        self.assertEqual(len(completed), 1)
        del before[completed[0]]
        duplicates.review(f.project)
        self.assertEqual(self.media(), before)
        self.assertFalse(list(f.folder.glob('*.bin')))
        if completed[0] == f.src:
            self.assertEqual(f.redirects(), {'copy': 'keeper'})
            f.assert_removed_only({'copy'})
        else:
            self.assertEqual(duplicates.review(f.project)['redirects'], [])
            self.assertEqual(
                json.loads((f.notes / 'state.json').read_text())['paths'].keys(), f.paths.keys()
            )
        # Replaying a request after losing its first response must not continue the batch.
        with self.assertRaises(ValueError):
            duplicates.change(f.project, request)
        self.assertEqual(self.media(), before)
