"""Independent replay of the field backlog with interrupted hash promotion."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ditnotes import library
from ditnotes.project_store import ProjectStore


class IndexingFixture:
    def analyze(self, source, folder):
        (folder / 'result.json').write_text(json.dumps({
            'duration': 12, 'status': 'complete', 'probe': {'streams':[{'codec_type':'video'}]},
            'tracks': [], 'highlights': []}))


class InventoryDisaster(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.project = Path(fixture.name).resolve()
        self.clip = self.project / '20261213/Fish 01/DCIM/fish.MP4'
        self.clip.parent.mkdir(parents=True)
        self.clip.write_bytes(b'first clip')
        self.notes = self.project / '_DIT_NOTES'
        self.db = self.notes / 'project.sqlite3'
        library.reconcile(self.project, input_paths=[self.clip.parents[1]])
        self.identity = json.loads((self.notes/'project.json').read_text())['id']
        self.asset = self.inventory()[0]['id']
        with ProjectStore(self.db, self.identity) as store:
            store.add_annotation(self.asset, 'Early note')
            store.set_asset_tags(self.asset, ['Fish'], 0)

    def inventory(self):
        return json.loads((self.notes/'catalog.json').read_text())['assets']

    def test_new_card_arriving_during_embedding_is_not_rolled_back(self):
        from ditnotes.enrichment import _publish
        from ditnotes.catalog_index import Snapshots
        from types import SimpleNamespace
        other = self.project/'card2'
        other.mkdir()
        (other/'new.mp4').write_bytes(b'new clip')
        def infer(action, values, query):
            library.reconcile(self.project, input_paths=[other], incremental=True)
            return {'vectors':[[.1]*384 for value in values]}
        backend = SimpleNamespace(_infer=infer, readiness=lambda: {
            'ready':True,'revision':{'text':'t','clip':'c','reranker':'r'}})
        _publish(self.project, backend, projection_only=True)
        self.assertEqual(len(self.inventory()), 2)
        live, vectors = Snapshots(self.project).publication()
        self.assertEqual(len(live['assets']), 2)
        self.assertEqual(live['catalog_revision'], vectors['catalog_revision'])
        self.assertEqual(live['assets'][0]['id'], self.asset)

    def test_zero_duration_sealed_result_accepts_probe_and_retains_early_edits(self):
        class OldEngine:
            def analyze(self, source, folder):
                (folder/'result.json').write_text(json.dumps(dict(status='complete',duration=0)))
        library.process(self.clip, self.project, engine=OldEngine())
        row=self.inventory()[0]
        self.assertEqual(row['status'], 'ready')
        self.assertEqual(row['duration'], 0)
        library.publish_durations(self.project, {row['relative_path']:(library._stat(self.clip), 7.5)})
        self.assertEqual(self.inventory()[0]['duration'], 7.5)
        self.assertEqual(library.reconcile(self.project)['counts']['ready'],1)
        self.assertEqual(self.inventory()[0]['duration'], 7.5)
        with ProjectStore(self.db, self.identity) as store:
            self.assertEqual(store.annotations(row['content_id'])[0]['text'], 'Early note')

    def test_kill_after_database_commit_before_inventory_publication(self):
        code = """
from ditnotes.library import process
from ditnotes.project_store import ProjectStore
import os, signal, sys
bind = ProjectStore.bind_content
def die(self, *args):
    bind(self, *args)
    os.kill(os.getpid(), signal.SIGKILL)
ProjectStore.bind_content = die
process(sys.argv[1], sys.argv[2], engine=object())
"""
        worker = subprocess.run([sys.executable, '-c', code, str(self.clip), str(self.project)],
                                cwd=Path(__file__).resolve().parents[1], timeout=15)
        self.assertEqual(worker.returncode, -signal.SIGKILL)
        self.assertEqual(self.inventory()[0]['content_id'], self.asset)
        with ProjectStore(self.db, self.identity) as store:
            store.add_annotation(self.asset, 'Saved after interruption')
        library.reconcile(self.project)
        library.process(self.clip, self.project, engine=IndexingFixture())
        digest = library._sha(self.clip)
        self.assertEqual(self.inventory()[0]['content_id'], digest)
        with ProjectStore(self.db, self.identity) as store:
            self.assertEqual([n['text'] for n in store.annotations(digest)], ['Early note', 'Saved after interruption'])
            self.assertEqual(store.asset_tags(digest)['tags'][0]['name'], 'Fish')
            self.assertEqual(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_97_card_inventory_keeps_existing_edits(self):
        scopes = [self.clip.parents[1]]
        for index in range(96):
            card = self.project / f'202612{index%12+1:02d}' / f'R5-{index:03d}'
            scopes.append(card)
            folder = card / 'DCIM/100CANON'
            folder.mkdir(parents=True)
            for clip in range(20):
                (folder/f'486A{clip:04d}.MP4').write_bytes(f'fixture {clip}'.encode())
        with patch.object(library,'_hash_media', side_effect=AssertionError('eager hash')):
            library.reconcile(self.project,input_paths=scopes)
        self.assertEqual(len(self.inventory()),1921)
        with ProjectStore(self.db,self.identity) as store:
            self.assertEqual(store.annotations(self.asset)[0]['text'],'Early note')
        library.process(self.clip,self.project,engine=IndexingFixture())
        self.assertEqual(len(self.inventory()),1921)
        self.assertEqual(sum(a['status']=='ready' for a in self.inventory()),1)

    def test_provisional_rename_within_card_retains_edits(self):
        self.clip.rename(self.clip.with_name('renamed.MP4'))
        library.reconcile(self.project)
        with ProjectStore(self.db,self.identity) as store:
            self.assertEqual([n['text'] for n in store.annotations(self.inventory()[0]['content_id'])],['Early note'])

    def test_remount_another_device_id_retains_uuid_and_note(self):
        state_path = self.notes / 'state.json'
        state = json.loads(state_path.read_text())
        next(iter(state['paths'].values()))['stat']['device'] += 1
        state_path.write_text(json.dumps(state))
        library.reconcile(self.project)
        self.assertEqual(self.inventory()[0]['id'], self.asset)
        with ProjectStore(self.db,self.identity) as store:
            self.assertEqual(store.annotations(self.inventory()[0]['content_id'])[0]['text'],'Early note')
