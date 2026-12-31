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

    def _managed(self, member='b', extra='', query='', tag=TOKEN):
        managed = f'''<PremiereData>
          <ClipProjectItem ObjectUID="a"><FieldLabAssetId>asset</FieldLabAssetId>
            <FieldLabProjectId>paired</FieldLabProjectId><FieldLabTagIds>{tag}</FieldLabTagIds>
          </ClipProjectItem>
          <ClipProjectItem ObjectUID="b"><FieldLabAssetId>other</FieldLabAssetId>
            <FieldLabProjectId>paired</FieldLabProjectId></ClipProjectItem>
          <SmartBinProjectItem ObjectUID="managed"><QueryDefinition ObjectRef="43"/><Items>
            <Item ObjectURef="{member}"/></Items></SmartBinProjectItem>
          <QueryDefinition ObjectID="43"><Operand>{TOKEN}</Operand>{query}</QueryDefinition>
          {extra}</PremiereData>'''
        self.path.write_bytes(gzip.compress(managed.encode()))
        receipt = dict(project_id='paired', readback=dict(
            assets=[dict(asset_id='asset', tags=[dict(id=TAG)]), dict(asset_id='other', tags=[])],
            bins=[dict(tag_id=TAG, native_id='managed')]))
        return receipt

    def test_saved_snapshot_not_live_success_or_later_command(self):
        receipt = self._managed()
        db = sqlite3.connect(self.root/'_DIT_NOTES/project.sqlite3')
        self.addCleanup(db.close)
        with db:
            db.execute("UPDATE premiere_bridge_config SET value=?",
                       (json.dumps(dict(project_id='paired', native_project_path=str(self.path))),))
            db.execute("CREATE TABLE premiere_bridge_operations(revision,status,operation_kind,receipt)")
            db.executemany("INSERT INTO premiere_bridge_operations VALUES (?,?,?,?)",
                           [(35, 'saved', 'snapshot', json.dumps(receipt)),
                            (36, 'saved', 'command', '{}'), (37, 'error', 'snapshot', '{}')])
        result = search.collect(self.root)
        self.assertEqual(result['managed_bins']['tag'], dict(
            bins=1, exact=0, expected=1, matched=0, missing=1, unexpected=1, unavailable=0))
        self.assertNotIn(TAG, json.dumps(result))

    def test_alias_editor_copy_and_other_project_do_not_trigger_repair(self):
        receipt = self._managed('a', extra=f'''
          <SmartBinProjectItem ObjectUID="legacy"><QueryDefinition ObjectRef="43"/></SmartBinProjectItem>
          <ClipProjectItem ObjectUID="copy"><FieldLabAssetId>asset</FieldLabAssetId>
            <FieldLabProjectId>unrelated</FieldLabProjectId><FieldLabTagIds>{TOKEN}</FieldLabTagIds>
          </ClipProjectItem>
          <ClipProjectItem ObjectUID="retained"><FieldLabAssetId>alias</FieldLabAssetId>
            <FieldLabProjectId>paired</FieldLabProjectId><FieldLabTagIds>{TOKEN}</FieldLabTagIds>
          </ClipProjectItem>''')
        result = search.inspect_saved(self.path, {}, receipt)
        self.assertEqual(result['saved_bins']['tag']['missing'], 5)
        self.assertEqual(result['managed_bins']['tag'], dict(
            bins=1, exact=1, expected=1, matched=1, missing=0, unexpected=0, unavailable=0))

    def test_changed_fields_queries_and_ambiguous_masters_are_unavailable(self):
        for kwargs in [dict(query='<IsEnabled>false</IsEnabled>'), dict(query='<Operator>1</Operator>'),
                       dict(tag=''), dict(extra='''<ClipProjectItem ObjectUID="duplicate">
                         <FieldLabAssetId>asset</FieldLabAssetId>
                         <FieldLabProjectId>paired</FieldLabProjectId></ClipProjectItem>''')]:
            with self.subTest(kwargs=kwargs):
                receipt = self._managed(member='a', **kwargs)
                result = search.inspect_saved(self.path, {}, receipt)['managed_bins']['tag']
                self.assertEqual((result['unavailable'], result['missing'], result['unexpected']), (1, 0, 0))

    def test_last_assignment_moves_but_old_bin_still_shows_clip(self):
        from ditnotes.premiere_search_monitor import _verdict
        for kind, field, layout, key, collection in [
            ('tag', 'FieldLabTagIds', 'tag_layout', 'tags', 'bins'),
            ('person', 'FieldLabPersonIds', 'people_layout', 'people', 'person_bins'),
        ]:
            def token(identity):
                return 'FL'+kind.upper()+'_'+identity.encode('utf-16-be').hex()+'_END'

            def bin_row(identity):
                return {kind+'_id': identity, 'native_id': identity}

            receipt = dict(project_id='paired', readback={
                'assets': [{'asset_id': 'asset', key: [dict(id='A')]}],
                collection: [bin_row('A')],
                layout: {key: [bin_row(i) for i in ('A', 'B', 'edited', 'deleted')]},
            })
            for old_member in (True, False):
                with self.subTest(kind=kind, old_member=old_member):
                    xml = f'''<PremiereData>
                      <ClipProjectItem ObjectUID="clip"><FieldLabAssetId>asset</FieldLabAssetId>
                        <FieldLabProjectId>paired</FieldLabProjectId><{field}>{token("A")}</{field}>
                      </ClipProjectItem>'''
                    for identity in ('A', 'B', 'edited'):
                        item = '<Item ObjectURef="clip"/>' if identity != 'B' or old_member else ''
                        operand = token(identity) if identity != 'edited' else token('A')
                        xml += f'''<SmartBinProjectItem ObjectUID="{identity}">
                          <QueryDefinition ObjectRef="{identity}"/><Items>{item}</Items></SmartBinProjectItem>
                          <QueryDefinition ObjectID="{identity}"><Operand>{operand}</Operand></QueryDefinition>'''
                    self.path.write_bytes(gzip.compress((xml+'</PremiereData>').encode()))
                    report = search.inspect_saved(self.path, {}, receipt)
                    self.assertEqual(report['managed_bins'][kind], dict(
                        bins=2, exact=2-int(old_member), expected=1, matched=1, missing=0,
                        unexpected=int(old_member), unavailable=0))
                    self.assertEqual(_verdict(report), 'stale' if old_member else 'current')

    def test_legacy_receipt_keeps_whole_file_evidence(self):
        receipt = self._managed()
        receipt['readback']['bins'] = [dict(name='PRIVATE')]
        result = search.inspect_saved(self.path, {}, receipt)
        self.assertNotIn('managed_bins', result)
        self.assertTrue(result['managed_unavailable'])
        self.assertEqual(result['saved_bins']['tag']['missing'], 1)
        self.assertNotIn('PRIVATE', json.dumps(result))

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
