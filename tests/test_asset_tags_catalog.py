"""Library-wide edits, including upgrades, interrupted edits and stale browser tabs."""
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes.metadata_api import MetadataAPI
from ditnotes.project_store import ProjectStore, TagConflict


class TagCatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='field-lab-tag-catalog-')
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / '_DIT_NOTES/project.sqlite3'
        guard = patch('ditnotes.sqlite_safety.require_safe_sqlite')
        guard.start()
        self.addCleanup(guard.stop)

    def store(self):
        return ProjectStore(self.db, project_id='test-catalog')

    @staticmethod
    def edit(store, action, **kw):
        return store.manage_tags(dict(action=action, base_revision=store.tag_revision, **kw))

    @staticmethod
    def names(store, clip):
        return [r['name'] for r in store.asset_tags(clip)['tags']]

    def test_upgrade_group_remove_and_undo_without_removing_tags(self):
        with self.store() as s:
            tag = s.set_asset_tags('clip', ['Bonney'], 0)['tags'][0]
            s.add_annotation('clip', 'Original notes')
            notes = s.annotations()
            for table in ['tag_management','tag_restore','tag_membership','retired_tags','tag_suppression','tag_groups']:
                s.db.execute('DROP TABLE '+table)
        with self.store() as s:
            self.assertEqual(s.tag_revision, 0)
            self.assertEqual(s.tag_vocabulary(), [tag])
            self.edit(s, 'create_group', name='Site')
            group = s.tag_groups()[0]['id']
            self.edit(s, 'move', tag_id=tag['id'], group_id=group)
            self.edit(s, 'rename_group', group_id=group, name='Location')
            grouped = dict(tag, group_id=group, group_name='Location')
            self.assertEqual(s.asset_tags('clip')['tags'], [grouped])
            self.assertEqual(s.asset_tag_assignments(), [dict(grouped, content_id='clip')])
            result = self.edit(s, 'delete_group', group_id=group)
            self.assertEqual(s.tag_groups(), [])
            self.assertEqual(s.asset_tags('clip')['tags'], [tag])
        with self.store() as s:
            self.edit(s, 'undo', event_id=result['event_id'])
            self.assertEqual(s.tag_vocabulary(), [grouped])
            self.assertEqual(s.annotations(), notes)
            self.assertEqual(s.asset_tags('clip')['revision'], 1)
            self.assertEqual(s.removed_tag_ids(), [])

    def test_organize_lost_reply_and_undo_across_groups(self):
        with self.store() as s:
            first, second, free = s.set_asset_tags('clip',['A','B','C'],0)['tags']
            s.add_annotation('clip','Keep this note',metadata={'tags':['D']})
            notes = s.annotations()
            for index, tag in enumerate([first,second]):
                self.edit(s,'organize',tag_ids=[tag['id']],name=f'Group {index}')
            groups = s.tag_groups()
            before = s.tag_vocabulary()
            selected = [tag['id'] for tag in before]
            request = dict(action='organize',tag_ids=selected,name='Combined',
                           base_revision=s.tag_revision,request_id='organize-selected')
        api = object.__new__(MetadataAPI)
        api.store = self.store
        api.changed = threading.Event()
        result = api.mutate('/api/tags/manage',request)
        self.assertEqual(result,api.mutate('/api/tags/manage',request))
        with self.store() as s:
            self.assertEqual(s.tag_revision,request['base_revision']+1)
            self.assertEqual(len(s.tag_groups()),3)
            self.assertEqual([t['group_name'] for t in s.tag_vocabulary()],['Combined']*4)
            self.assertEqual(self.names(s,'clip'),['A','B','C'])
            self.assertEqual(s.asset_tags('clip')['revision'],1)
            self.assertEqual(s.annotations(),notes)
            s.set_asset_tags('other',['D','A'],0)
        undo = dict(action='undo',event_id=result['event_id'],base_revision=result['tag_revision'],
                    request_id='undo-organize')
        saved = api.mutate('/api/tags/manage',undo)
        self.assertEqual(saved,api.mutate('/api/tags/manage',undo))
        with self.store() as s:
            self.assertEqual(s.tag_revision,result['tag_revision']+1)
            self.assertEqual(s.tag_groups(),groups)
            self.assertEqual(s.tag_vocabulary(),before)
            self.assertEqual(self.names(s,'other'),['D','A'])
            self.assertEqual(self.names(s,'clip'),['A','B','C'])
            self.assertEqual(s.annotations(),notes)

    def test_organize_existing_and_ungroup(self):
        with self.store() as s:
            ids = [t['id'] for t in s.set_asset_tags('clip',['A','B','C'],0)['tags']]
            self.edit(s,'organize',tag_ids=ids[:1],name='Places')
            groups = s.tag_groups()
            before = s.tag_vocabulary()
            result = self.edit(s,'organize',tag_ids=ids,group_id=groups[0]['id'])
            grouped = s.tag_vocabulary()
            self.assertEqual([t['group_name'] for t in grouped],['Places']*3)
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(s.tag_vocabulary(),before)
            self.edit(s,'organize',tag_ids=ids,group_id=groups[0]['id'])
            result = self.edit(s,'organize',tag_ids=ids[:2],group_id=None)
            self.assertEqual([t.get('group_name') for t in s.tag_vocabulary()],[None,None,'Places'])
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(s.tag_groups(),groups)
            self.assertEqual(s.tag_vocabulary(),grouped)

    def test_organize_rollback_keeps_previous_undo(self):
        with self.store() as s:
            ids = [t['id'] for t in s.set_asset_tags('clip',['A','B'],0)['tags']]
            result = self.edit(s,'delete',tag_id=ids[1])
            before = s.tag_vocabulary()
            for values in [dict(tag_ids=[],name='New'),dict(tag_ids=ids,name='New'),
                           dict(tag_ids=ids[:1]),dict(tag_ids=ids[:1],group_id=None,name='New'),
                           dict(tag_ids=ids[:1],group_id='missing'),dict(tag_ids=[{}],name='New')]:
                with self.subTest(values=values), self.assertRaises(ValueError):
                    self.edit(s,'organize',**values)
            s.add_annotation('clip','Keep',metadata={'tags':['C']})
            selected = [t['id'] for t in s.tag_vocabulary()]
            assign = s._set_group
            def fail_after_second(tag, group):
                assign(tag,group)
                if tag == selected[1]:
                    raise OSError('disk full')
            with patch.object(s,'_set_group',side_effect=fail_after_second), self.assertRaises(OSError):
                self.edit(s,'organize',tag_ids=selected,name='New')
        with self.store() as s:
            self.assertEqual(s.tag_revision,result['tag_revision'])
            self.assertEqual(s.tag_groups(),[])
            self.assertEqual(s.asset_tags('clip')['tags'],before)
            self.assertEqual(s.db.execute('SELECT COUNT(*) FROM tag_vocabulary').fetchone()[0],1)
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(self.names(s,'clip'),['A','B'])

    def test_delete_suppresses_note_suggestions_but_allows_deliberate_reuse(self):
        with self.store() as s:
            s.add_annotation('clip', 'Original', metadata={'tags':['Birds','Birrd']})
            notes = s.annotations()
            tag = next(t for t in s.tag_vocabulary() if t['name']=='Birrd')
            self.edit(s, 'delete', tag_id=tag['id'])
        with self.store() as s:
            self.assertEqual([t['name'] for t in s.tag_vocabulary()], ['Birds'])
            with self.assertRaises(TagConflict):
                s.set_asset_tags('clip', ['BIRRD'], 0, base_tag_revision=0)
            s.set_asset_tags('clip', ['Birrd'], 0, base_tag_revision=1)
            self.assertEqual(s.removed_tag_ids(), [])
            self.assertEqual(s.annotations(), notes)

    def test_rename_project_wide_stable_ids_and_reuse(self):
        with self.store() as s:
            with s._transaction():
                for i in range(500):
                    tag = s.set_asset_tags(str(i), ['Scholl'], 0)['tags'][0]
            before = s.edit_revision
            self.edit(s, 'rename', tag_id=tag['id'], name='School')
            self.assertEqual(s.edit_revision, before+1)
            self.assertEqual(len(s.asset_tag_assignments()), 500)
            self.assertEqual({(r['name'], r['id']) for r in s.asset_tag_assignments()}, {('School', tag['id'])})
            with self.assertRaises(TagConflict):
                s.set_asset_tags('400', ['Scholl','Birds'], 1)
            result = s.set_asset_tags('0', ['School','Scholl'], 2)
            self.assertNotEqual(result['tags'][1]['id'], tag['id'])
            self.assertEqual(s.removed_tag_ids(), [])
            with self.assertRaises(ValueError):
                self.edit(s, 'rename', tag_id=tag['id'], name='ＳＣＨＯＬＬ')

    def test_merge_distinct_overlapping_tags_and_undo_after_later_edits(self):
        with self.store() as s:
            typo, correct = s.set_asset_tags('one',['Freze','Freeze'],0)['tags']
            s.set_asset_tags('two',['Team','Freze'],0)
            s.set_asset_tags('three',['Freeze'],0)
            result = self.edit(s,'merge',tag_id=typo['id'],target_id=correct['id'])
            self.assertEqual(self.names(s,'one'),['Freeze'])
            self.assertEqual(self.names(s,'two'),['Team','Freeze'])
            self.assertEqual(s.removed_tag_ids(),[typo['id']])
            s.set_asset_tags('two',['Team','Freeze','B-roll'],2)
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(self.names(s,'one'),['Freze','Freeze'])
            self.assertEqual(self.names(s,'two'),['Team','Freze','B-roll'])
            self.assertEqual(s.asset_tags('three')['revision'],1)
            self.assertEqual(s.removed_tag_ids(),[])

    def test_undo_deletion_follows_binding_and_preserves_other_tags(self):
        with self.store() as s:
            tag = s.set_asset_tags('early',['Team'],0)['tags'][0]
            s.set_asset_tags('verified',['Location'],0)
            result = self.edit(s,'delete',tag_id=tag['id'])
            self.assertEqual(s.removed_tag_ids(),[tag['id']])
            s.bind_content('early','verified')
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(self.names(s,'verified'),['Location','Team'])
            self.assertEqual(s.db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_atomic_rollback_duplicate_request_and_stale_tab(self):
        with self.store() as s:
            tag = s.set_asset_tags('clip',['Keep'],0)['tags'][0]
            with patch.object(s,'_audit',side_effect=OSError('disk full')), self.assertRaises(OSError):
                self.edit(s,'delete',tag_id=tag['id'])
        api = object.__new__(MetadataAPI)
        api.store = self.store
        api.changed = threading.Event()
        request = dict(action='delete',tag_id=tag['id'],base_revision=0,request_id='browser-a')
        result = api.mutate('/api/tags/manage',request)
        self.assertTrue(api.changed.is_set())
        self.assertEqual(result,api.mutate('/api/tags/manage',request))
        with self.assertRaises(TagConflict):
            api.mutate('/api/tags/manage',dict(request,request_id='browser-b'))
        with self.store() as s:
            self.assertEqual(s.tag_revision,1)
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(s.asset_tags('clip')['tags'],[tag])

    def test_undo_merge_during_verification_keeps_only_independent_targets(self):
        with self.store() as s:
            typo, target = s.set_asset_tags('both',['Birrd','Bird'],0)['tags']
            for clip in ['early','early2','verified3','manual']:
                s.set_asset_tags(clip,['Birrd'],0)
            for clip in ['verified2','early3']:
                s.set_asset_tags(clip,['Bird'],0)
            result = self.edit(s,'merge',tag_id=typo['id'],target_id=target['id'])
            s.bind_content('early','verified')
            s.bind_content('early2','verified2')
            s.bind_content('early3','verified3')
            s.set_asset_tags('manual',[],2)
            s.set_asset_tags('manual',['Bird'],3)
            self.edit(s,'undo',event_id=result['event_id'])
            self.assertEqual(self.names(s,'verified'),['Birrd'])
            for clip in ['verified2','verified3','manual','both']:
                self.assertCountEqual(self.names(s,clip),['Birrd','Bird'])

    def test_stale_picker_after_undo_rename(self):
        with self.store() as s:
            tag = s.set_asset_tags('clip',['Winter'],0)['tags'][0]
            edit = self.edit(s,'rename',tag_id=tag['id'],name='Summer')
            self.edit(s,'undo',event_id=edit['event_id'])
            with self.assertRaises(TagConflict):
                s.set_asset_tags('other',['Summer'],0,base_tag_revision=edit['tag_revision'])
            self.assertEqual(self.names(s,'clip'),['Winter'])

    def test_undo_removing_target_also_invalidates_stale_clip_edits(self):
        with self.store() as s:
            first = s.set_asset_tags('one',['Source'],0)['tags'][0]
            second = s.set_asset_tags('two',['Target'],0)['tags'][0]
            event = self.edit(s,'merge',tag_id=first['id'],target_id=second['id'])
            current = s.set_asset_tags('one',['Source','Target'],2)
            self.edit(s,'undo',event_id=event['event_id'])
            self.assertEqual(self.names(s,'one'),['Source'])
            self.assertGreater(s.asset_tags('one')['revision'],current['revision'])
