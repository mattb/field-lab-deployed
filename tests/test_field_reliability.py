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
