"""Operator clip credits remain independent of face and speaker evidence."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ditnotes.people_api import review_people
from ditnotes.project_store import ProjectStore


class ManualPeople(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'project.sqlite3'
        self.store = ProjectStore(self.path, 'manual-test')
        self.addCleanup(lambda: self.store.close())

    def test_assign_before_hash_and_deduplicate_after_restart(self):
        s = self.store
        first = s.assign_clip_person('asset-1', name='  Sam  Jones ')
        again = s.assign_clip_person('asset-1', name='sam jones')
        self.assertEqual(first, again)
        s.assign_clip_person('asset-2', first['person_id'])
        second = s.assign_clip_person('asset-2', name='Jordan')
        s.bind_content('asset-1', 'sha')
        s.bind_content('asset-2', 'sha')
        s.close()
        self.store = s = ProjectStore(self.path, 'manual-test')
        self.assertEqual(s.manual_person_assignments(), [
            dict(person_id=pid, content_id='sha') for pid in sorted([first['person_id'], second['person_id']])])
        self.assertFalse(s.observations() or s.face_observations())
        self.assertTrue(all(not p['members'] for p in s.unified_people()))
        s.unassign_clip_person('asset-2', second['person_id'])
        self.assertEqual(s.manual_person_assignments('asset-1'), [
            dict(person_id=first['person_id'], content_id='sha')])
        self.assertEqual(s.assign_clip_person('other', name='Jordan')['person_id'], second['person_id'])

    def test_merge_and_undo_preserve_later_edits(self):
        s = self.store
        a = s.assign_clip_person('a', name='A')['person_id']
        b = s.assign_clip_person('b', name='B')['person_id']
        for pid in (a,b):
            s.assign_clip_person('shared',pid)
        event = s.combine_people([a,b], 'A')
        self.assertEqual(len(s.unified_people()), 1)
        self.assertEqual({p['name'] for p in s.unified_people()[0]['aliases']}, {'A','B'})
        self.assertEqual(s.manual_person_assignments('shared'), [dict(content_id='shared',person_id=a)])
        with self.assertRaises(ValueError):
            s.assign_clip_person('new',b)
        s.unassign_clip_person('shared',a)
        s.assign_clip_person('new',a)
        s.bind_content('b','verified')
        s.undo_person_edit(event['event_id'])
        self.assertEqual(s.manual_person_assignments(), [
            dict(content_id='a',person_id=a), dict(content_id='new',person_id=a),
            dict(content_id='verified',person_id=b)])

    def test_first_assignment_to_detected_person_survives_merge_undo(self):
        s = self.store
        face = s.assign_face('clip',2,None,'face-test',.5,bbox=[.1,.1,.5,.5])['face_id']
        detected = s.person_for_evidence('face',face)
        manual = s.assign_clip_person('credited',name='Sam')['person_id']
        event = s.combine_people([detected,manual],'Sam')
        s.assign_clip_person('new',detected)
        s.undo_person_edit(event['event_id'])
        self.assertEqual(s.manual_person_assignments(), [
            dict(content_id='credited',person_id=manual), dict(content_id='new',person_id=detected)])

    def test_namesakes_and_overlapping_face(self):
        s = self.store
        face = s.assign_face('clip',2,None,'face-test',.5,bbox=[.1,.1,.5,.5])['face_id']
        person = s.person_for_evidence('face',face)
        s.rename_unified_person(person,'Sam')
        self.assertEqual(s.assign_clip_person('clip',name='SAM')['person_id'],person)
        other = s.assign_clip_person('elsewhere',name='Samuel')['person_id']
        s.rename_unified_person(other, 'Sam')
        with self.assertRaisesRegex(ValueError, 'Several people'):
            s.assign_clip_person('third', name='Sam')
        catalog = {'assets':[{'id':'clip'}]}
        def appearance():
            return review_people(s, catalog, content_id='clip')['people'][0]['appearances'][0]
        self.assertEqual(appearance(),dict(content_id='clip',visible=True,heard=False,manual=True,seconds=2))
        s.unassign_clip_person('clip',person)
        self.assertEqual(appearance(),dict(content_id='clip',visible=True,heard=False,seconds=2))
        event = s.merge_unified_people(other,person,'Reviewed')
        self.assertEqual(s.manual_person_assignments('elsewhere')[0]['person_id'],person)
        s.undo_person_edit(event['event_id'])
        self.assertEqual(s.manual_person_assignments('elsewhere')[0]['person_id'],other)

    def test_interrupted_save_rolls_back_identity_and_clip(self):
        s = self.store
        s.ensure_unified_people()
        with patch.object(s, '_audit', side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):
                s.assign_clip_person('clip',name='Sam')
        self.assertEqual(s.unified_people(),[])
        self.assertEqual(s.manual_person_assignments(),[])
