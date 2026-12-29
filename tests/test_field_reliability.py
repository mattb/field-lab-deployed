"""Loopback regressions with private synthetic project data only."""
import http.client
import json
import unittest

from tests import test_metadata_api as fixture
from ditnotes.catalog_index import _overlay_inventory


class FieldReliability(unittest.TestCase):
    setUp = fixture.API.setUp
    tearDown = fixture.API.tearDown

    def get(self, path, tag=None):
        with_connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            with_connection.request('GET', path, headers={'If-None-Match': tag} if tag else {})
            response = with_connection.getresponse()
            return response.status, response.getheader('ETag'), response.read()
        finally:
            with_connection.close()

    def test_people_timings_report_server_work_with_no_names_or_identifiers(self):
        self.assertEqual(self.get('/api/browse')[0], 200)
        self.assertEqual(self.get('/api/people/review?summary=1')[0], 200)
        code, raw = fixture.API.request(self, '/api/people/assign', dict(content_id='sha', name='Private Person'))
        self.assertEqual(code, 200, raw)
        self.assertEqual(self.get('/api/people/review?content_id=sha')[0], 200)
        status, _, report = self.get('/api/diagnostics')
        self.assertEqual(status, 200)
        rows = json.loads(report)['people_timings']
        self.assertEqual([r['category'] for r in rows], ['browse','people/summary','people/assign','people/clip'])
        for row in rows:
            self.assertEqual(row['status'],200)
            self.assertLessEqual(row['result_ready_ms'],row['milliseconds'])
        self.assertNotIn(b'Private Person',report)
        self.assertNotIn(json.loads(raw)['person_id'].encode(),report)

    def test_poll_does_not_repeat_large_payload_or_miss_discovery(self):
        code, tag, raw = self.get('/api/catalog')
        self.assertTrue(tag)
        self.assertEqual(code, 200)
        self.assertEqual(self.get('/api/catalog', tag), (304, tag, b''))
        catalog = json.loads(raw)
        catalog.update(inventory_revision='next')
        catalog['assets'].append(dict(catalog['assets'][0], id='new'))
        (self.project/'_DIT_NOTES/catalog.json').write_text(json.dumps(catalog))
        code, updated, raw = self.get('/api/catalog', tag)
        self.assertNotEqual(tag, updated)
        self.assertEqual(code, 200)
        self.assertEqual(len(json.loads(raw)['assets']), 2)

    def test_cold_inventory_without_search(self):
        from unittest.mock import patch
        path = self.project / '_DIT_NOTES/catalog.json'
        catalog = json.loads(path.read_text())
        catalog['inventory_revision'] = 'cold'
        path.write_text(json.dumps(catalog))
        with patch.object(self.server.catalog, 'publication', side_effect=AssertionError('loaded vectors')):
            code, tag, body = self.get('/api/inventory')
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body)['assets'][0]['name'], 'clip.mp4')
            self.assertEqual(self.get('/api/inventory', tag), (304, tag, b''))

    def test_receipt_polling_closes_each_connection(self):
        import sqlite3
        from pathlib import Path
        from unittest.mock import patch
        from ditnotes.offshoot_receipts import recover
        opened=[]
        connect=sqlite3.connect
        def capture(*args,**kwargs):
            db = connect(*args,**kwargs)
            # The concurrent Premiere journal opens its own unrelated project DB.
            if Path(args[0]) == self.project/'test-queue.sqlite3':
                opened.append(db)
            return db
        with patch.object(Path,'home',return_value=self.project),patch('sqlite3.connect',side_effect=capture):
            for _ in range(5):
                recover({'queue_db':str(self.project/'test-queue.sqlite3')},self.project)
        self.assertEqual(len(opened),5)
        for db in opened:
            with self.assertRaises(sqlite3.ProgrammingError):db.execute('SELECT 1')

    def test_scoped_edit_with_dropped_reply_and_duplicate_summary(self):
        from ditnotes.server import _Handler
        handler = object.__new__(_Handler)
        handler.server=self.server
        handler.path='/primaries/PRIVATE/api/people/name'
        handler.command='POST'
        def disconnect():
            handler.response_code=200
            raise BrokenPipeError()
        handler._measure(disconnect)
        handler.path='/api/duplicates'
        self.server.diagnostics.response(handler, dict(groups=[dict(size=123, copies=[
            dict(delete=False,path='PRIVATE'),dict(delete=True,path='PRIVATE')])],
            token='PRIVATE',checking=56,unresolved=0),200)
        raw=self.get('/api/diagnostics')[2]
        self.assertNotIn(b'PRIVATE',raw)
        report=json.loads(raw)
        self.assertEqual(report['recent_edits'][-1]['issue'],'connection_dropped')
        self.assertEqual(report['recent_edits'][-1]['category'],'people/name')
        self.assertEqual(report['duplicates']['eligible_bytes'],123)

    def test_shareable_failure_report(self):
        from unittest.mock import patch
        import sqlite3
        from ditnotes.diagnostics import premiere_summary
        private='Private /Users/secret/clip.mp4'
        pending=dict(operation_kind='snapshot',status='error',message='Error: Requires locked access\n at ensureBin '+private)
        status=dict(paired=True,desired_revision=1,saved_revision=0,applied_revision=0,state='error',
                    pending=[pending],native_project_path=private,last_receipt=dict(message=pending['message'],
                    plugin_build=dict(native='native-123456789abc',main=private,plugin_version='0.1.1')))
        with patch('ditnotes.premiere_http.bridge') as bridge:
            bridge.return_value.status.return_value=status
            self.assertEqual(self.get('/api/premiere/status')[0],200)
        pending['status']='queued'
        self.assertIsNone(premiere_summary(status)['issue'])
        self.server.get_status=lambda:dict(phase='error',stage='complete',pending=17,last_error='unable to open database file '+private)
        self.get('/api/status')
        with patch.object(self.server.metadata,'mutate',side_effect=sqlite3.OperationalError('unable to open database file '+private)):
            self.assertEqual(fixture.API.request(self,'/api/people/name',dict(name=private))[0],400)
        for _ in range(82): self.get('/api/unknown')
        code,_,raw=self.get('/api/diagnostics')
        self.assertEqual(code,200)
        self.assertNotIn(b'Private',raw)
        d=json.loads(raw)
        self.assertEqual(d['premiere']['failure_step'],'create_bin')
        self.assertEqual(d['premiere']['saved_revision'],0)
        self.assertEqual(d['premiere']['plugin_build'],dict(native='native-123456789abc',plugin_version='0.1.1'))
        self.assertEqual(d['recent_edits'][-1]['category'],'people/name')
        self.assertEqual(d['recent_edits'][-1]['issue'],'database_open_failed')
        self.assertEqual(d['progress'][-1]['issue'],'database_open_failed')
        self.assertEqual(len(d['events']),80)
        self.assertEqual(d['failures'][-1]['component'],'metadata')

    def test_diagnostic_export_while_drive_offline(self):
        self.server.get_status = lambda: dict(stage='hashing', bytes_read=312, current='Private.mp4',
                                             last_error='Private name', needs_verification=['Private'])
        self.get('/api/status')
        self.get('/api/catalog?query=Private')
        def disconnected():
            raise RuntimeError('Private drive offline')
        self.server.check_project = disconnected
        code, _, raw = self.get('/api/diagnostics')
        self.assertEqual(code, 200)
        for secret in (b'Private',b'clip.mp4',b'Forest portrait',b'Hello',str(self.project).encode()):
            self.assertNotIn(secret, raw)
        report = json.loads(raw)
        self.assertEqual(report['progress'][-1]['bytes_read'],312)
        self.assertEqual(report['http_codes']['200'],2)

    def test_projected_search_retains_only_unchanged_clips(self):
        a, b = dict(id='a',content_id='a'), dict(id='b',content_id='b')
        docs = [dict(id=k,assetId=k) for k in ('a','b')]
        pair = dict(catalog=dict(assets=[a,b],search_projection=dict(documents=docs)),
                    vectors=dict(catalog_revision='old', vectors=[dict(document_id=k) for k in ('a','b')]))
        raw = dict(inventory_revision='new', assets=[a,dict(b,content_id='changed'),dict(id='c')])
        catalog, vectors = _overlay_inventory(raw, pair)
        self.assertEqual(catalog['catalog_revision'],vectors['catalog_revision'])
        self.assertEqual([d['id'] for d in catalog['search_projection']['documents']],['a','b:file','c:file'])
        self.assertEqual(vectors['vectors'],[dict(document_id='a')])


class CardReceipts(unittest.TestCase):
    """Use actual receipts, the durable service queue and Library inventory."""
    def setUp(self):
        import tempfile, threading
        from pathlib import Path
        from unittest.mock import Mock, patch
        import ingest_service as service
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.project = self.home/'Ingests'
        self.card = self.project/'20261211'/'A001'
        self.card.mkdir(parents=True)
        self.logs = self.home/'Library/Application Support/OffShoot/Transfer Logs'
        self.logs.mkdir(parents=True)
        self.c = dict(ingest_root=str(self.project), volume_mount=str(self.home), volume_uuid='synthetic',
                      queue_db=str(self.home/'queue.sqlite3'))
        self.ctl = service.Controller(self.c, Mock(), threading.Event())
        self.ctl.snapshot = Mock()
        for p in [patch.object(service,'ROOT',self.home),patch.object(Path,'home',return_value=self.home),
                  patch('ditnotes.ingest_events.mounted_ingest_drive',return_value=self.home.stat().st_dev),
                  patch('ditnotes.sqlite_safety.require_safe_sqlite')]:
            p.start()
            self.addCleanup(p.stop)
        self.service = service
        with service.connect(self.c):pass

    def transfer(self, files, *, status='success', label='a', time='10:00', card=None):
        card=card or self.card
        rows=[dict(status='verified',destination=dict(path=str(card/name))) for name in files]
        data=dict(version='1.1',systemInfo='OffShoot 26.3',status=status,verificationMode='source_destination',
                  destination=dict(path=str(card)),source=dict(paths=['/test-camera/DCIM']),
                  started='2026-12-11T'+time+':00',transferGroupId=label,clips=[dict(assets=rows)])
        (self.logs/(label+'.json')).write_text(json.dumps(data))

    def state(self):
        with self.service.connect(self.c) as db:
            return [row['state'] for row in db.execute('SELECT state FROM jobs ORDER BY enqueued_at')]

    def paths(self):
        return json.loads((self.project/'_DIT_NOTES/state.json').read_text())['paths']

    def test_failed_card_arriving_after_startup_and_successful_retry(self):
        self.card.rmdir()
        self.ctl.reconcile()
        self.ctl.publish('ready')
        self.card.mkdir()
        (self.card/'partial.mov').write_bytes(b'incomplete')
        self.transfer(['partial.mov'],status='failed')
        self.ctl.recover_receipts()
        self.assertEqual(self.state(),[])
        self.assertEqual(self.ctl.status()['needs_verification'],['20261211/A001'])
        self.transfer(['partial.mov'],label='retry',time='10:45')
        self.ctl.recover_receipts()
        self.assertEqual(self.ctl.status()['needs_verification'],[])
        self.assertEqual(self.state(),['pending'])

    def test_missing_first_recording_is_not_complete_and_cannot_authorize_another_file(self):
        a=self.card/'A.mov'
        a.write_bytes(b'first')
        self.transfer(['A.mov'])
        self.ctl.reconcile()
        self.assertEqual(self.state(),['pending'])
        a.rename(self.home/'moved-away.mov')
        self.ctl.reconcile()
        self.assertEqual(self.state(),['error'])
        self.assertEqual(self.ctl.status()['needs_verification'],['20261211/A001'])
        (self.card/'B.mov').write_bytes(b'new')
        self.ctl.reconcile()
        self.assertEqual(self.paths(),{})
        self.assertEqual(self.state(),['error'])
        (self.home/'moved-away.mov').rename(a)
        self.ctl.reconcile()
        self.assertEqual(self.state(),['pending'])
        self.assertEqual(list(self.paths()),['20261211/A001/A.mov'])

    def test_renaming_a_recording_preserves_identity_and_completed_removal_stays_removed(self):
        a=self.card/'A.mov'
        a.write_bytes(b'first')
        self.transfer(['A.mov'])
        self.ctl.reconcile()
        asset=next(iter(self.paths().values()))['asset_id']
        b=a.rename(self.card/'Editorial.mov')
        self.ctl.reconcile()
        self.assertEqual(self.ctl.status()['needs_verification'],[])
        self.assertEqual(self.paths()['20261211/A001/Editorial.mov']['asset_id'],asset)
        with self.service.connect(self.c) as db:db.execute("UPDATE jobs SET state='done', finished_at=42")
        b.unlink()
        self.ctl.reconcile()
        self.assertEqual(self.state(),['done'])
        self.assertEqual(self.ctl.status()['needs_verification'],[])
        self.assertEqual(self.paths(),{})

    def test_partial_card_with_completion_hook_and_log_processes_only_verified_media(self):
        from ditnotes.offshoot_receipts import receipt_event
        from ditnotes.library import process
        from tests.test_controller_contention import Engine
        from unittest.mock import patch
        for name in ['A.mov','B.mov']:
            (self.card/name).write_bytes(name.encode())
        self.transfer(['A.mov', 'C.mov'])
        event=receipt_event(json.loads((self.logs/'a.json').read_text()))
        del event['receipt_files']
        self.service.enqueue(event,self.c)
        self.ctl.reconcile()
        self.assertEqual(self.state(),['pending'])
        row,_ = self.ctl.claim_pending()
        engine=Engine()
        with patch('ditnotes.library.probe_evidence',return_value=None):
            result=process(self.card,self.project,engine=engine,receipt_files=self.service.receipt_files(json.loads(row['payload']),row))
        self.assertEqual(result['incomplete_scopes'],[str(self.card)])
        self.assertEqual(engine.calls,1)
        self.assertEqual(list(self.paths()),['20261211/A001/A.mov'])

    def test_no_card_at_first_receipt_scan_then_it_returns(self):
        self.card.rmdir()
        self.transfer(['A.mov'])
        self.ctl.reconcile()
        self.assertEqual(self.ctl.status()['needs_verification'],['20261211/A001'])
        self.card.mkdir()
        (self.card/'A.mov').write_bytes(b'clip')
        self.ctl.reconcile()
        self.assertEqual(self.ctl.status()['needs_verification'],[])
        self.assertEqual(self.state(),['pending'])

    def test_whole_pending_card_missing_while_another_arrives(self):
        self.transfer(['A.mov'])
        self.ctl.recover_receipts()
        self.card.rmdir()
        second=self.card.parent/'B001'
        second.mkdir()
        (second/'B.mov').write_bytes(b'second')
        self.transfer(['B.mov'],card=second,label='b')
        self.ctl.reconcile()
        self.assertEqual(self.state(),['error','pending'])
        self.assertEqual(self.ctl.status()['needs_verification'],['20261211/A001'])
        self.assertEqual(list(self.paths()),['20261211/B001/B.mov'])

    def test_cleanup_on_a_pending_card_is_not_a_failed_transfer(self):
        from tests.test_duplicates import DuplicateSafety,dup,reconcile
        copies=DuplicateSafety()
        copies.setUp()
        self.addCleanup(copies.doCleanups)
        self.assertEqual(dup.change(copies.project,copies.deletion()),1)
        result=reconcile(copies.project,receipt_files={copies.src.parent.parent:({copies.src},True)})
        self.assertEqual(result['incomplete_scopes'],[])
        self.assertTrue(copies.keep.is_file())

    def test_seen_portable_receipt_backfills_legacy_pending_job(self):
        (self.card/'A.mov').write_bytes(b'first')
        self.transfer(['A.mov','B.mov'])
        self.ctl.recover_receipts()
        self.ctl.recover_receipts()
        (self.logs/'a.json').unlink()
        with self.service.connect(self.c) as db:
            db.execute("UPDATE jobs SET payload=json_remove(payload,'$.event.receipt_files')")
        self.ctl.reconcile()
        self.assertEqual(self.ctl.status()['needs_verification'],['20261211/A001'])
        self.assertEqual(self.state(),['pending'])

    def test_hashed_but_failed_recording_disappears(self):
        from tests.test_controller_contention import Engine
        from unittest.mock import patch
        from ditnotes.library import process
        clip=self.card/'A.mov'
        clip.write_bytes(b'broken clip')
        self.transfer(['A.mov'])
        self.ctl.reconcile()
        with patch('ditnotes.library.probe_evidence',return_value=None),patch.object(Engine,'analyze',side_effect=ValueError('decode failed')):
            result=process(self.card,self.project,engine=Engine())
        self.assertEqual(result['counts']['failed'],1)
        self.assertTrue(next(iter(self.paths().values()))['sha256'])
        clip.unlink()
        self.ctl.reconcile()
        self.assertEqual(self.ctl.status()['needs_verification'],['20261211/A001'])
        self.assertEqual(self.state(),['error'])
