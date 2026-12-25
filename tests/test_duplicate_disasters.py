"""Field cleanup failures, using only real files in a temporary project."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from ditnotes import duplicates
from ditnotes.atomic import atomic_json
from ditnotes.library import _stat
from ditnotes.project_store import ProjectStore
from tests import test_duplicates


class CleanupDisasters(unittest.TestCase):
    def setUp(self):
        self.f = test_duplicates.DuplicateSafety()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()

    def request(self, *selected, view=None):
        view = view or duplicates.review(self.f.project)
        pairs = [
            dict(asset=row['asset'], keep=group['keep'], keep_path=group['copies'][0]['path'], digest=group['digest'],
                 path=row['path'], size=row['size'])
            for group in view['groups'] for row in group['copies']
            if row['delete'] and row['asset'] in selected
        ]
        self.assertCountEqual([pair['asset'] for pair in pairs], selected)
        return dict(action='delete_selected', project=view['project'], plan=view['plan'],
                    selected=list(selected), pairs=pairs)

    def test_original_renamed_since_review_with_same_asset_id(self):
        f = self.f
        request = self.request('copy')
        moved = f.keep.rename(f.keep.with_name('renamed.MP4'))
        record = f.paths.pop(str(f.keep.relative_to(f.project)))
        record['stat'] = _stat(moved)
        f.paths[str(moved.relative_to(f.project))] = record
        atomic_json(f.notes/'state.json', dict(paths=f.paths))
        self.assertEqual(self.request('copy')['pairs'][0]['keep'], 'keeper')
        with self.assertRaises(ValueError):
            duplicates.change(f.project, request)
        self.assertEqual(moved.read_bytes(), b'original media')
        self.assertEqual(f.src.read_bytes(), b'original media')
        self.assert_annotations()

    def assert_annotations(self):
        with ProjectStore(self.f.db, 'project') as store:
            self.assertEqual([n['text'] for n in store.annotations(self.f.digest)], ['Editor note'])
            self.assertEqual([t['name'] for t in store.asset_tags(self.f.digest)['tags']], ['Original'])

    def test_partial_failure_tells_the_browser_what_was_freed_and_allows_retry(self):
        f = self.f
        f.add_recopies(['third', 'unchecked'])
        call = f.http_client()
        view = json.loads(call()[1])
        request = self.request('copy', 'third', view=view)
        real_unlink = Path.unlink
        attempted = []

        def fail_second(path, *args, **kwargs):
            if path.parent == f.folder and path.suffix == '.bin':
                batch = json.loads((f.folder/'cleanup.json').read_text())
                attempted.append(next(i['asset'] for i in batch['items'] if i['id'] == path.stem))
                if len(attempted) == 2:
                    raise OSError('Write failed')
            return real_unlink(path, *args, **kwargs)

        with patch.object(Path, 'unlink', fail_second):
            status, body = call(request=request, token=view['token'])
        result = json.loads(body)
        self.assertEqual(status, 409)
        self.assertTrue(result.get('error'))
        self.assertEqual(result.get('removed'), 1)
        self.assertEqual(result.get('freed_bytes'), f.keep.stat().st_size)
        self.assertCountEqual(attempted, request['selected'])
        done, restored = attempted
        f.assert_removed_only({done}, restored={restored})
        self.assertEqual(f.redirects(), {done: 'keeper'})
        self.assert_annotations()

        refresh = json.loads(call()[1])
        retry = self.request(restored, view=refresh)
        status, body = call(request=retry, token=refresh['token'])
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['removed'], 1)
        f.assert_removed_only(set(attempted))
        self.assertEqual(f.redirects(), dict.fromkeys(attempted, 'keeper'))
        self.assert_annotations()

    def test_forged_or_incomplete_pairs_reject_the_entire_selection(self):
        f = self.f
        f.add_recopies(['third', 'unchecked'])
        request = self.request('copy', 'third')
        one, two = request['pairs']
        invalid = [
            [], None, {}, [one], [one, one], [one, two, self.request('unchecked')['pairs'][0]],
            [one, None], [one, {}], [one, dict(two, asset='unchecked')],
            [one, dict(two, keep='copy')], [one, dict(two, digest='0' * 64)],
            [one, dict(two, path=one['path'])], [one, dict(two, path='../file.MP4')],
            [one, dict(two, size=two['size']+1)],
        ]
        for pairs in invalid:
            with self.subTest(pairs=pairs):
                with self.assertRaises(ValueError):
                    duplicates.change(f.project, dict(request, pairs=pairs))
                f.assert_removed_only(set())
        self.assert_annotations()

    def test_original_changes_after_review_even_though_selected_copy_still_matches(self):
        f = self.f
        request = self.request('copy')
        earlier = f.project/'20261211/Card 0/DCIM/another.MP4'
        earlier.parent.mkdir(parents=True)
        earlier.write_bytes(f.keep.read_bytes())
        f.paths[str(earlier.relative_to(f.project))] = dict(
            next(iter(f.paths.values())), asset_id='earliest', stat=_stat(earlier))
        atomic_json(f.notes/'state.json', dict(paths=f.paths))
        self.assertEqual(duplicates.review(f.project)['groups'][0]['keep'], 'earliest')
        with self.assertRaises(ValueError):
            duplicates.change(f.project, request)
        f.assert_removed_only(set())

    def test_two_equal_replacements_must_still_match_the_reviewed_recording(self):
        f = self.f
        request = self.request('copy')
        for path in (f.src, f.keep):
            path.write_bytes(b'different data')
            row = f.paths[str(path.relative_to(f.project))]
            self.assertEqual(path.stat().st_size, row['stat']['size'])
            # Force the stale fingerprint scenario even with current size and stat data.
            row['stat'] = _stat(path)
        atomic_json(f.notes/'state.json', dict(paths=f.paths))
        with self.assertRaises(ValueError):
            duplicates.change(f.project, request)
        self.assertEqual(f.src.read_bytes(), b'different data')
        self.assertEqual(f.keep.read_bytes(), b'different data')

    def test_selected_path_replaced_between_last_stat_and_rename(self):
        f = self.f
        request = self.request('copy')
        real_move = duplicates._move
        saved = f.src.with_suffix('.prior')

        def replace_then_move(source, target):
            if source == f.src and not saved.exists():
                source.rename(saved)
                source.write_bytes(b'different data')
            return real_move(source, target)

        with patch.object(duplicates, '_move', replace_then_move), self.assertRaises(ValueError):
            duplicates.change(f.project, request)
        self.assertEqual(f.src.read_bytes(), b'different data')
        self.assertEqual(saved.read_bytes(), f.keep.read_bytes())
        self.assertFalse(list(f.folder.glob('*.bin')))
        self.assert_annotations()

    def test_interrupted_state_publication_then_recovery_and_request_replay(self):
        f = self.f
        f.add_recopies(['third', 'unchecked'])
        request = self.request('copy', 'third')

        def power_loss(path, value):
            if path == f.notes/'state.json':
                raise KeyboardInterrupt
            return atomic_json(path, value)

        with patch.object(duplicates, 'atomic_json', power_loss), self.assertRaises(KeyboardInterrupt):
            duplicates.change(f.project, request)
        self.assertTrue((f.folder/'cleanup.json').exists())
        for _ in range(2):
            view = duplicates.review(f.project)
            self.assertEqual(len(view['redirects']), 2)
            self.assertEqual(f.redirects(), {'copy': 'keeper', 'third': 'keeper'})
        with self.assertRaises(ValueError):
            duplicates.change(f.project, request)
        f.assert_removed_only({'copy', 'third'})
        self.assert_annotations()
        self.assertFalse((f.folder/'cleanup.json').exists())

    def test_process_dies_during_second_move_and_releases_its_locks(self):
        f = self.f
        f.add_recopies(['third', 'unchecked'])
        request = self.request('copy', 'third')
        # Exit a child without running its cleanup handlers. The real file lock,
        # SQLite transaction and on-disk journal must survive abrupt termination.
        child = """
import json, os, sys
from pathlib import Path
from ditnotes import duplicates
move = duplicates._move
count = 0
def interrupt(source, target):
    global count
    move(source, target)
    count += 1
    if count == 2:
        os._exit(83)
duplicates._move = interrupt
duplicates.change(Path(sys.argv[1]), json.load(sys.stdin))
"""
        result = subprocess.run([sys.executable, '-c', child, str(f.project)],
                                cwd=Path(__file__).resolve().parents[1], input=json.dumps(request),
                                text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 83, result.stderr)
        journal = f.folder/'cleanup.json'
        first, second = json.loads(journal.read_text())['items']
        self.assertCountEqual([first['asset'], second['asset']], request['selected'])
        self.assertTrue((f.folder/(second['id']+'.bin')).exists())
        duplicates.review(f.project)
        self.assertFalse(journal.exists())
        self.assertFalse(list(f.folder.glob('*.bin')))
        f.assert_removed_only({first['asset']}, restored={second['asset']})
        self.assertEqual(f.redirects(), {first['asset']: 'keeper'})
        self.assert_annotations()
        self.assertEqual(duplicates.change(f.project, self.request(second['asset'])), 1)
        f.assert_removed_only(set(request['selected']))
        self.assert_annotations()

    def test_recovery_never_clobbers_new_footage_at_interrupted_copy_path(self):
        f = self.f
        request = self.request('copy')
        real_move = duplicates._move

        def interrupt(source, target):
            real_move(source, target)
            raise KeyboardInterrupt

        with patch.object(duplicates, '_move', interrupt), self.assertRaises(KeyboardInterrupt):
            duplicates.change(f.project, request)
        f.src.write_bytes(b'fresh footage')
        with self.assertRaises(ValueError):
            duplicates.review(f.project)
        self.assertEqual(f.src.read_bytes(), b'fresh footage')
        held, = f.folder.glob('*.bin')
        self.assertEqual(held.read_bytes(), f.keep.read_bytes())
        self.assert_annotations()
        # A later retry can restore the prior file after moving the new footage.
        new_path = f.src.rename(f.src.with_suffix('.new'))
        duplicates.review(f.project)
        self.assertEqual(new_path.read_bytes(), b'fresh footage')
        f.assert_removed_only(set(), restored={'copy'})

    def test_review_failure_after_removal_does_not_hide_the_outcome(self):
        f = self.f
        call = f.http_client()
        before = json.loads(call()[1])
        request = self.request('copy', view=before)
        original = duplicates.review

        def unplug_after_removal(*args, **kwargs):
            if not f.src.exists():
                raise OSError('drive disconnected')
            return original(*args, **kwargs)

        with patch.object(duplicates, 'review', side_effect=unplug_after_removal):
            status, body = call(request=request, token=before['token'])
        result = json.loads(body)
        self.assertEqual(status,409)
        self.assertEqual((result['removed'],result['freed_bytes']),(1,f.keep.stat().st_size))
        self.assertEqual(result['cleanup_issue'], 'storage')
        f.assert_removed_only({'copy'})
        self.assert_annotations()
