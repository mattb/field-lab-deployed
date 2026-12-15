"""Exercise the real queue and metadata store with disposable card directories."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import ingest_service
from ditnotes import library
from ditnotes.catalog_index import Snapshots
from ditnotes.metadata_api import MetadataAPI
from ditnotes.project_store import ProjectStore, TagConflict


class InventoryConcurrency(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.project = self.root/'Ingests'
        self.card = self.project/'20261213'/'Camera A 001'
        self.card.mkdir(parents=True)
        self.clip = self.card/'fish.mp4'
        self.clip.write_bytes(b'coral')
        self.notes = self.project/'_DIT_NOTES'
        self.catalog = Snapshots(self.project)
        self.db = self.notes/'project.sqlite3'
        library.reconcile(self.project, input_paths=[self.card])
        self.identity = self.catalog.read()['project']['id']
        self.asset = self.catalog.read()['assets'][0]['id']
        self.digest = hashlib.sha256(b'coral').hexdigest()
        safety = patch('ditnotes.sqlite_safety.require_safe_sqlite')
        safety.start()
        self.addCleanup(safety.stop)

    def test_alias_project_root_retains_transfer_time_and_scope(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.project, target_is_directory=True)
        original = alias / self.card.relative_to(self.project)
        library.reconcile(alias, input_paths=[original], transfer_times={str(original):'20261213091530'})
        self.assertEqual(self.catalog.read()['project']['transfer_times'],
                         {'20261213/Camera A 001':'20261213091530'})
        self.assertEqual(self.catalog.read()['assets'][0]['id'], self.asset)
        with self.assertRaisesRegex(ValueError,'escapes project'):
            library.reconcile(alias, input_paths=[alias/'..'/'outside'])

    def test_intermediate_search_refresh_is_throttled_between_clips(self):
        from types import SimpleNamespace
        backend = object()
        controller = ingest_service.Controller({'ingest_root':str(self.project)},
                                               SimpleNamespace(search_backend=backend), threading.Event())
        controller.next_projection = 0
        with patch.object(controller, 'publish'), patch('ditnotes.enrichment.publish_index') as publish:
            controller.progress_event(dict(stage='file_complete', completed=1, total=3))
            publish.assert_called_once_with(self.project, backend, projection_only=True)
            controller.progress_event(dict(stage='file_complete', completed=2, total=3))
            controller.next_projection = 0
            controller.progress_event(dict(stage='file_complete', completed=3, total=3))
            self.assertEqual(publish.call_count, 1)

    def test_parallel_legacy_and_provisional_edits_during_hash_promotion(self):
        with ProjectStore(self.db, self.identity) as store:
            store.add_annotation(self.digest, 'From the first ingest')
            store.set_asset_tags(self.digest, ['Wildlife'], 0)
            store.set_asset_tags(self.asset, ['Reef'], 0)
        gate = threading.Barrier(6)

        def post(i):
            with ProjectStore(self.db, self.identity) as store:
                gate.wait(5)
                if i == 0:
                    store.bind_content(self.asset, self.digest)
                    return
                content = self.asset if i % 2 else self.digest
                for n in range(8):
                    token = f'{i}-{n}'
                    message = {'request_id': token, 'content_id': content, 'text': token}
                    def add():
                        return {'id': store.add_annotation(content, token)}
                    saved = store.apply_once('/api/annotation', message, add)
                    self.assertEqual(store.apply_once('/api/annotation', message, add), saved)

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(post, range(6)))
        with ProjectStore(self.db, self.identity) as store:
            self.assertEqual(len(store.annotations(self.asset)), 41)
            self.assertEqual(len(store.annotations(self.digest)), 41)
            self.assertEqual(store.db.execute('SELECT count(*) FROM annotations WHERE content_id=?',
                                              (self.asset,)).fetchone()[0], 0)
            self.assertEqual([tag['name'] for tag in store.asset_tags(self.digest)['tags']], ['Wildlife', 'Reef'])
            with self.assertRaises(TagConflict):
                store.set_asset_tags(self.asset, ['Stale tab'], 1)
            self.assertEqual(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_verified_arrival_and_preview_during_inference(self):
        config = {'ingest_root':str(self.project), 'queue_db':str(self.root/'queue.sqlite3')}
        stopping = threading.Event()
        entered = threading.Event()
        release = threading.Event()
        class HeldEngine:
            def analyze(self, source, output):
                entered.set()
                if not release.wait(15):
                    raise TimeoutError('No inventory checkpoint')
                (output/'result.json').write_text(json.dumps({'status':'complete','duration':7,'probe':{'streams':[]}}))

        ctl = ingest_service.Controller(config, None, stopping)
        ctl.inventory_ready.set()
        new = self.project/'20261214'/'Camera B'
        new.mkdir(parents=True)
        (new/'other.mp4').write_bytes(b'other clip')
        def validate(event, config):
            if event['state'] != 'verified':
                raise ValueError('Incomplete')
            return {'destination':event['dest']}
        with ingest_service.connect(config) as db:
            for name in ('verified', 'pending'):
                payload = {'event': {'state':name, 'dest':str(new if name == 'verified' else self.project)}}
                db.execute('INSERT INTO jobs(job_id,payload,enqueued_at) VALUES (?,?,?)',
                           (name,json.dumps(payload),time.time()))
        with (patch.object(ingest_service,'ROOT',self.root), patch.object(ingest_service,'verify_volume'),
              patch.object(ingest_service,'validate_event',side_effect=validate),
              patch.object(library,'probe_duration',return_value=6.0), ThreadPoolExecutor(2) as pool):
            processing = pool.submit(library.process,self.card,self.project,engine=HeldEngine())
            try:
                self.assertTrue(entered.wait(5))
                preview = pool.submit(ctl.preview_loop,config)
                deadline = time.monotonic()+5
                while time.monotonic()<deadline:
                    assets=self.catalog.read()['assets']
                    if len(assets)==2 and all(a['duration']==6 for a in assets):
                        break
                    time.sleep(.02)
                self.assertEqual([a['duration'] for a in assets],[6,6])
                self.assertEqual(ctl.discovered_jobs, {'verified'})
                self.assertTrue(assets[1]['provisional'])
            finally:
                stopping.set()
                release.set()
            self.assertEqual(processing.result()['counts']['processed'], 1)
            preview.result()
        assets = self.catalog.read()['assets']
        self.assertEqual([a['duration'] for a in assets],[7,6])
        self.assertEqual([a['status'] for a in assets],['ready','pending'])

    def test_hash_checkpoint_survives_interruption_and_remount(self):
        class Interrupted:
            def analyze(self, source, output):
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            library.process(self.card, self.project, engine=Interrupted())
        state = json.loads((self.notes/'state.json').read_text())
        record = next(iter(state['paths'].values()))
        self.assertEqual(record['sha256'], self.digest)
        record['stat']['device'] += 1
        (self.notes/'state.json').write_text(json.dumps(state))
        with patch.object(library, '_hash_media', side_effect=AssertionError('Unexpected second read')):
            library.reconcile(self.project)
            with self.assertRaises(KeyboardInterrupt):
                library.process(self.card, self.project, engine=Interrupted())
        self.assertEqual(self.catalog.read()['assets'][0]['content_id'], self.digest)

    def test_damaged_inventory_reconstructs_pending_identity_without_original_hash(self):
        with ProjectStore(self.db, self.identity) as store:
            store.add_annotation(self.asset, 'Under the ice')
        (self.notes/'state.json').write_text('{damaged')
        with patch.object(library, '_hash_media', side_effect=AssertionError('Unexpected read')):
            library.reconcile(self.project)
        recovered = self.catalog.read()['assets'][0]['content_id']
        with ProjectStore(self.db, self.identity) as store:
            self.assertEqual(store.annotations(recovered)[0]['text'], 'Under the ice')

    def test_replaced_clip_rejects_stale_browser_write(self):
        stale = self.asset
        self.clip.unlink()
        self.clip.write_bytes(b'different footage')
        library.reconcile(self.project)
        self.assertNotEqual(self.catalog.read()['assets'][0]['id'], stale)
        api = MetadataAPI.__new__(MetadataAPI)
        api.server = self
        api.changed = threading.Event()
        with self.assertRaisesRegex(ValueError, 'not in the project'):
            api._edit_clips('/api/annotation', {'content_id':stale, 'text':'wrong clip'})
