import gzip
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ditnotes import premiere_search_diagnostics as search

GUID = '12345678-1234-1234-1234-123456789abc'
TAG = 'tag_' + 'b'*32
TOKEN = 'FLTAG_' + TAG.encode('utf-16-be').hex() + '_END'


def project_bytes(member):
    return gzip.compress(f'''<PremiereData>
      <Project ObjectID="1"><MZ.Project.GUID>{GUID}</MZ.Project.GUID></Project>
      <ClipProjectItem ObjectUID="a"><FieldLabAssetId>asset</FieldLabAssetId>
        <FieldLabTagIds>{TOKEN}</FieldLabTagIds><FieldLabNotes>PRIVATE</FieldLabNotes>
      </ClipProjectItem>
      <ClipProjectItem ObjectUID="b"><FieldLabAssetId>other</FieldLabAssetId></ClipProjectItem>
      <SmartBinProjectItem><QueryDefinition ObjectRef="43"/><Items>
        <Item ObjectURef="{member}"/></Items></SmartBinProjectItem>
      <QueryDefinition ObjectID="43"><Operand>{TOKEN}</Operand></QueryDefinition>
    </PremiereData>'''.encode())


def pair(root, path, summary):
    notes = root/'_DIT_NOTES'
    notes.mkdir(exist_ok=True)
    conn = sqlite3.connect(notes/'project.sqlite3')
    with conn:
        conn.execute('CREATE TABLE IF NOT EXISTS premiere_bridge_config (id INTEGER PRIMARY KEY, value TEXT)')
        conn.execute('CREATE TABLE IF NOT EXISTS premiere_bridge_meta (key TEXT PRIMARY KEY, value TEXT)')
        conn.execute("INSERT OR REPLACE INTO premiere_bridge_config VALUES (1,?)",
                     (json.dumps(dict(native_project_path=str(path), token_hash='PRIVATE')),))
        conn.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES ('summary',?)", (json.dumps(summary),))
    conn.close()


class SavedSearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'PRIVATE.prproj'
        self.summary = dict(revision=35, saved_at=123, bin_membership=dict(tag=dict(
            expected=1, matched=0, missing=1, examples=[dict(reason='missing', id=TAG, asset_id='asset', name='PRIVATE')])))
        pair(self.root, self.path, self.summary)

    def test_swapped_members_reopen_and_privacy(self):
        for member in ['b', 'a']:
            self.path.write_bytes(project_bytes(member))
            before = self.path.read_bytes()
            result = search.collect(self.root)
            self.assertEqual(result['state'], 'read')
            self.assertEqual(self.path.read_bytes(), before)
            tag = result['saved_bins']['tag']
            self.assertEqual(tag['unexpected'], int(member == 'b'))
            self.assertEqual(tag['missing'], int(member == 'b'))
            self.assertEqual(tag['exact'], int(member == 'a'))
            reason = 'field_present_bin_missing' if member == 'b' else 'in_saved_bin'
            self.assertEqual(tag['panel_missing_sample'], {reason: 1})
            self.assertEqual(result['panel_snapshot']['tag']['matched'], 0)
            for private in ('PRIVATE', TOKEN, TAG, GUID, str(self.root)):
                self.assertNotIn(private, json.dumps(result))

    def test_partial_export_and_recovery(self):
        self.assertEqual(search.collect(self.root)['state'], 'project_unavailable')
        self.path.write_bytes(b'broken')
        data = search.collect(self.root)
        self.assertEqual(data['state'], 'unreadable')
        self.assertEqual(data['panel_snapshot']['revision'], 35)
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('test', 6)):
            self.assertEqual(search.collect(self.root)['state'], 'timeout')
        self.path.write_bytes(project_bytes('a'))
        self.assertEqual(search.collect(self.root)['state'], 'read')

    def test_default_cache_scope_and_interrupted_save(self):
        self.path.write_bytes(project_bytes('a'))
        cache = self.root/'Library/Application Support/Adobe/Common/Metadata Cache'/('PRIVATE'+GUID+'.prmdc2')
        cache.mkdir(parents=True)
        with patch.dict(os.environ, HOME=str(self.root)):
            result = search.collect(self.root)
            self.assertEqual(result['cache']['first']['database']['state'], 'other')
            cache.rmdir()
            cache.write_bytes(b'PRIVATE')
            result = search.collect(self.root)
            self.assertEqual(result['cache']['first']['database']['bytes'], 7)
            self.assertFalse(result['cache']['changed'])
            self.assertEqual(cache.read_bytes(), b'PRIVATE')
        def replace(*args):
            other = self.root/'updated'
            other.write_bytes(project_bytes('b'))
            other.replace(self.path)
            return {}
        with patch.object(search, '_cache', side_effect=replace):
            self.assertEqual(search.inspect_saved(self.path, {}), {'state': 'changed_during_read'})


class ExportTests(unittest.TestCase):
    def test_library_download_with_premiere_closed(self):
        from tests.test_metadata_api import API
        server = API()
        server.setUp()
        self.addCleanup(server.tearDown)
        server.server.premiere_worker.close()
        path = server.project/'PRIVATE.prproj'
        path.write_bytes(project_bytes('b'))
        pair(server.project, path, {'revision': 35})
        status, body = server.request('/api/diagnostics')
        self.assertEqual(status, 200)
        result = json.loads(body)['premiere_search']
        self.assertEqual(result['saved_bins']['tag']['unexpected'], 1)
        self.assertEqual(result['panel_snapshot']['revision'], 35)
        self.assertNotIn(b'PRIVATE', body)
