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
