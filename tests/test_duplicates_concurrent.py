"""Delete only selected copies while an ingest is still changing the Library."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from ditnotes import duplicates, library
from ditnotes.project_store import ProjectStore
from tests import test_duplicates as fixtures


def selection(view, *ids):
    pairs = [dict(asset=c['asset'], keep=g['keep'], keep_path=g['copies'][0]['path'], digest=g['digest'],
                  path=c['path'], size=c['size'])
             for g in view['groups'] for c in g['copies'] if c['asset'] in ids]
    return dict(action='delete_selected', project=view['project'], selected=list(ids),
                plan=view['plan'], pairs=pairs)


class Engine:
    """The callback runs between reading a clip and publishing its analysis."""
    def __init__(self, during=lambda path: None):
        self.during = during

    def analyze(self, path, folder):
        self.during(path)
        (folder / 'result.json').write_text('{"status":"complete","duration":7,"probe":{"streams":[]}}')


class ConcurrentCleanup(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.DuplicateSafety()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.enterContext(patch.object(library, 'probe_evidence', return_value=None))

    def state(self):
        return json.loads((self.f.notes / 'state.json').read_text())['paths']

    def test_http_two_selected_while_another_card_is_being_indexed(self):
        f = self.f
        f.audio_fixture({}, {})
        f.add_recopies(['unchosen'])
        client = f.http_client()
        code, body = client()
        self.assertEqual(code, 200)
        view = json.loads(body)
        request = selection(view, 'copy', 'mic-copy')
        other = f.project / '20261214' / 'B' / f.src.name
        other.parent.mkdir(parents=True)
        other.write_bytes(b'different take')
        replies = []

        def delete(path):
            replies.append(client(request=request, token=view['token']))

        result = library.process(other, f.project, engine=Engine(delete))
        self.assertFalse(result['failures'])
        (status, body), = replies
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)['removed'], 2)
        self.assertEqual(f.redirects(), {'copy':'keeper', 'mic-copy':'mic'})
        self.assertEqual(other.read_bytes(), b'different take')
        self.assertEqual(self.state()[str(other.relative_to(f.project))]['status'], 'ready')
        self.assertEqual(set(f.deletion()['selected']), {'unchosen'})
        self.assertFalse(f.src.exists())
        self.assertFalse(f.src.with_name('TX1.wav').exists())
        self.assertEqual(f.keep.read_bytes(), b'original media')
        self.assertEqual(f.keep.with_name('TX1.wav').read_bytes(), b'WAV payload')
        with ProjectStore(f.db, 'project') as store:
            self.assertEqual(store.annotations(f.digest)[0]['text'], 'Editor note')
            self.assertEqual(store.asset_tags(f.digest)['tags'][0]['name'], 'Original')

    def test_keeper_checkpoint_preserves_redirect_and_skips_retired_upcoming_clip(self):
        f = self.f
        f.audio_fixture({}, {'mic-copy': 3})
        request = selection(duplicates.review(f.project), 'copy', 'mic-copy')
        removed = []

        def delete(path):
            if path == f.keep:
                removed.append(duplicates.change(f.project, request))

        result = library.process(f.project, f.project, engine=Engine(delete))
        self.assertEqual(removed, [2])
        self.assertFalse(result['failures'])
        f.assert_removed_only({'copy', 'mic-copy'})
        records = {r['asset_id']:r for r in self.state().values()}
        self.assertIn('copy', records['keeper']['retired_ids'])
        self.assertEqual(records['keeper']['audio_overrides'], {'mic': 3})
        self.assertEqual(set(records['mic']['retired_ids']), {'older-mic','mic-copy'})
        self.assertEqual({r['status'] for r in records.values()}, {'ready'})

    def test_delete_current_source_does_not_revive_it_or_abort_the_card(self):
        f = self.f
        request = selection(duplicates.review(f.project), 'copy')
        following = f.src.with_name('世界.mp4')
        following.write_bytes(b'another clip')
        removed = []

        def delete(path):
            if path == f.src:
                removed.append(duplicates.change(f.project, request))

        result = library.process(f.src.parent, f.project, engine=Engine(delete))
        self.assertEqual(removed, [1])
        self.assertFalse(result['failures'])
        self.assertNotIn(str(f.src.relative_to(f.project)), self.state())
        self.assertFalse(f.src.exists())
        self.assertEqual(self.state()[str(following.relative_to(f.project))]['status'], 'ready')
        self.assertEqual(f.redirects(), {'copy':'keeper'})

    def test_other_pairs_arriving_before_click_and_during_comparison(self):
        f = self.f
        request = selection(duplicates.review(f.project), 'copy')
        f.add_recopies(['third'])
        compare = duplicates._identical

        def compare_during_ingest(*args):
            equal = compare(*args)
            card = f.project / '20261214' / 'B'
            card.mkdir(parents=True)
            (card / 'first.mp4').write_bytes(b'field footage')
            (card / 'second.mp4').write_bytes(b'field footage')
            result = library.process(card, f.project, engine=Engine())
            self.assertFalse(result['failures'])
            return equal

        with patch.object(duplicates, '_identical', side_effect=compare_during_ingest):
            self.assertEqual(duplicates.change(f.project, request), 1)
        self.assertFalse(f.src.exists())
        self.assertEqual(len(f.deletion()['selected']), 2)
        self.assertIn('third', f.deletion()['selected'])
        self.assertEqual(len(self.state()), 4)
        self.assertEqual(f.redirects(), {'copy':'keeper'})

    def compare_concurrently(self, action, requests):
        gate = Barrier(2)
        compare = duplicates._identical

        def finish_together(*args):
            equal = compare(*args)
            gate.wait(timeout=5)
            return equal

        with patch.object(duplicates, '_identical', side_effect=finish_together), ThreadPoolExecutor(2) as pool:
            return list(pool.map(action, requests))

    def test_simultaneous_disjoint_selections_from_two_tabs(self):
        f = self.f
        f.add_recopies(['third', 'fourth'])
        view = duplicates.review(f.project)
        requests = [selection(view, asset) for asset in ['copy','third']]
        results = self.compare_concurrently(lambda r: duplicates.change(f.project, r), requests)
        self.assertEqual(results, [1, 1])
        f.assert_removed_only({'copy','third'})
        self.assertEqual(f.redirects(), {'copy':'keeper', 'third':'keeper'})

    def test_rollback_during_analysis_keeps_current_copy_identity_after_rescan(self):
        f = self.f
        request = selection(duplicates.review(f.project), 'copy')
        attempts = []

        def stop_after_move():
            if not f.src.exists():
                raise ValueError('interrupted cleanup')

        def interrupt(path):
            with self.assertRaisesRegex(ValueError, 'interrupted cleanup'):
                duplicates.change(f.project, request, stop_after_move)
            attempts.append(path)

        result = library.process(f.src, f.project, engine=Engine(interrupt))
        self.assertEqual(result['counts']['failed'], 0)
        self.assertFalse(result['failures'])
        self.assertEqual(attempts, [f.src])
        relative = str(f.src.relative_to(f.project))
        self.assertEqual(self.state()[relative]['stat'], library._stat(f.src))
        library.reconcile(f.project)
        f.assert_removed_only(set(), restored={'copy'})
        self.assertEqual(f.deletion()['selected'], ['copy'])
        self.assertFalse(duplicates.review(f.project)['redirects'])

    def test_same_http_deletion_in_two_tabs_counts_the_copy_once(self):
        f = self.f
        f.add_recopies(['unchosen'])
        client = f.http_client()
        view = json.loads(client()[1])
        request = selection(view, 'copy')

        def delete(request):
            status, body = client(request=request, token=view['token'])
            return status, json.loads(body)['removed']

        results = self.compare_concurrently(delete, [request, request])
        self.assertCountEqual(results, [(200, 1), (409, 0)])
        f.assert_removed_only({'copy'})
        self.assertEqual(f.redirects(), {'copy':'keeper'})

    def test_short_inventory_contention_waits_without_repeating_comparisons(self):
        f = self.f
        request = selection(duplicates.review(f.project),'copy')
        locks = []
        acquire = duplicates._lock

        def contended(notes):
            if len(locks) == 1:
                locks.append('busy')
                raise RuntimeError('Another process is updating this project')
            locks.append('acquire')
            return acquire(notes)

        with patch.object(duplicates, '_lock', side_effect=contended), \
             patch.object(duplicates, '_identical', wraps=duplicates._identical) as compare:
            self.assertEqual(duplicates.change(f.project, request), 1)
        self.assertEqual(locks, ['acquire','busy','acquire'])
        self.assertEqual(compare.call_count,1)
        f.assert_removed_only({'copy'})
