"""Follow People decisions through reopening, new detections and regrouping."""
import math
import tempfile
import unittest
from pathlib import Path

from ditnotes.enrichment import register_result, store_path
from ditnotes.identity_grouping import regroup
from ditnotes.project_store import ProjectStore


class PeopleOnNextCard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        (self.project / '_DIT_NOTES').mkdir()

    def store(self):
        return ProjectStore(store_path(self.project), 'fixture')

    def ingest(self, clip, cosine):
        register_result(self.project, {'id':'fixture'}, clip, {'faces': {'observations': [{
            'seconds': 1, 'embedding': [cosine, math.sqrt(1-cosine**2)],
            'model_revision': 'test', 'quality': 1, 'quality_components': {},
            'bbox': [.1,.1,.4,.4], 'frame': 'frame.jpg', 'crop': 'face.jpg', 'detection_id': '1'
        }]}}, 'test-profile')

    def test_first_card_browse_during_registry_creation(self):
        import sqlite3
        from types import SimpleNamespace
        from unittest.mock import patch
        from ditnotes.metadata_api import MetadataAPI

        catalog = SimpleNamespace(read=lambda: {'project': {'id': 'fixture'}, 'assets': []})
        with patch.object(MetadataAPI, '_loop', return_value=None):
            api = MetadataAPI(SimpleNamespace(project=self.project, catalog=catalog))
        self.addCleanup(api.close)
        # SQLite creates the file, then the schema, then records the project ID.
        db = sqlite3.connect(store_path(self.project))
        self.addCleanup(db.close)
        api.ensure_people_ready()
        self.assertFalse(api.people_migration_ready)
        db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        self.assertEqual(api.browse()['people'], [])
        with self.store() as store:
            self.assertEqual(store.project_id, 'fixture')
        api.ensure_people_ready()
        self.assertTrue(api.people_migration_ready)
        self.assertFalse((self.project/'_DIT_NOTES/backups').exists())

    def test_named_people_keep_named_threshold_on_next_ingest(self):
        self.ingest('one', 1)
        with self.store() as store:
            person = store.unified_people()[0]['id']
            store.rename_unified_person(person, 'Rae')
        self.ingest('two', .68)
        self.ingest('three', .9999)
        with self.store() as store:
            statuses = {row['content_id']:row['status'] for row in store.face_observations()}
            self.assertEqual(statuses['two'], 'provisional')
            self.assertEqual(statuses['three'], 'matched')
            self.assertEqual(regroup(store)['face_merges'], 0)
            groups = {row['content_id']:store.person_for_evidence('face', row['face_id'])
                      for row in store.face_observations()}
            self.assertEqual(groups['three'], person)
            self.assertNotEqual(groups['two'], person)

    def test_regroup_keeps_migrated_named_threshold(self):
        self.ingest('one', 1)
        with self.store() as store:
            store.name_face(store.faces()[0]['id'], 'Rae')
            store.ensure_unified_people()
        self.ingest('two', .68)
        with self.store() as store:
            self.assertEqual(regroup(store)['face_merges'], 0)

    def test_cleared_legacy_name_stays_cleared_after_regroup_and_reopen(self):
        self.ingest('one', 1)
        with self.store() as store:
            store.name_face(store.faces()[0]['id'], 'Old name')
            voice = store.assign_speaker('one', 'speaker', 0, 3, [1,0], 'voice', 1)
            store.name_person(voice['person_id'], 'Old voice')
            original = {p['id'] for p in store.unified_people()}
            self.assertEqual(len(original), 2)
            for person in original:
                store.rename_unified_person(person, None)
            store.assign_face('two', 1, [.9,.3], 'test', 1, bbox=[.1,.1,.4,.4])
            store.assign_speaker('two', 'speaker', 0, 3, [.9,.3], 'voice', 1)
            counts = regroup(store)
            self.assertEqual(counts['face_merges'], 0)
            self.assertEqual(counts['voice_merges'], 0)
        with self.store() as store:
            people = store.unified_people()
            self.assertTrue(original.issubset({p['id'] for p in people}))
            self.assertFalse(any(p['name'] for p in people))

    def test_later_merge_cannot_resolve_name_conflict_in_either_direction(self):
        self.ingest('one', 1)
        self.ingest('two', 0)
        with self.store() as store:
            a, b = [p['id'] for p in store.unified_people()]
            store.rename_unified_person(a, 'Alice')
            store.rename_unified_person(b, 'Alicia')
            store.merge_unified_people(a, b, 'Same person')
            voice = store.provisional_speaker('audio', 'speaker', 0, 1)['person_id']
            c = store.person_for_evidence('voice', voice)
            store.rename_unified_person(c, 'Alex')
        for source, target in [(c,b),(b,c)]:
            with self.store() as store:
                edit = store.merge_unified_people(source, target, 'Voice belongs here')
            with self.store() as store:
                person, = store.unified_people()
                self.assertTrue(person['name_conflict'])
                self.assertIsNone(person['name'])
                self.assertEqual({n['name'] for n in person['aliases']}, {'Alice','Alicia','Alex'})
                store.undo_person_edit(edit['event_id'])
        with self.store() as store:
            store.merge_unified_people(c,b,'Chosen together',chosen_name='Alicia')
            person, = store.unified_people()
            self.assertFalse(person['name_conflict'])
            self.assertEqual(person['name'], 'Alicia')

    def test_automatic_regroup_preserves_keep_separate_and_detached_samples(self):
        with self.store() as store:
            ids = [store.assign_face(clip, 1, [1,0], 'same', 1, bbox=[.1,.1,.4,.4])['face_id']
                   for clip in ('a','b')]
            a, b = [store.person_for_evidence('face', key) for key in ids]
            store.reject_person_pair(a, b)
            self.assertEqual(regroup(store)['face_merges'], 0)
            store.combine_people([a,b], 'Alex')
            self.assertEqual(regroup(store)['face_merges'], 0)
            store.detach_person_evidence(a, 'face', ids[1], 'Separate samples')
        with self.store() as store:
            self.assertEqual(regroup(store)['face_merges'], 0)
            self.assertEqual(len(store.unified_people()),2)

    def test_reviewed_named_person_can_still_receive_a_strong_new_fragment(self):
        self.ingest('a', 1)
        with self.store() as store:
            person = store.unified_people()[0]['id']
            store.rename_unified_person(person, 'Rae')
            store.note_unified_person(person, 'Instructor')
            # Simulate a profile stored before the editor finished naming Rae.
            fresh = store.assign_face('b', 1, [.95,.31], 'test', 1, bbox=[.1,.1,.4,.4])
            self.assertEqual(regroup(store)['face_merges'], 1)
            self.assertEqual(store.person_for_evidence('face', fresh['face_id']), person)
            self.assertEqual(store.unified_people()[0]['notes'], 'Instructor')

    def test_people_with_same_display_name_remain_different_match_candidates(self):
        with self.store() as store:
            for clip in ('one','two'):
                face = store.assign_face(clip, 1, [1,0], 'same', 1, bbox=[.1,.1,.4,.4])
                who = store.person_for_evidence('face', face['face_id'])
                store.rename_unified_person(who, 'Sam')
            new = store.assign_face('new', 1, [1,0], 'same', 1, bbox=[.1,.1,.4,.4], auto_assign=True)
            self.assertEqual(new['status'], 'provisional')
            self.assertEqual(regroup(store)['face_merges'], 0)

    def test_regroup_preserves_separate_voice_decision(self):
        with self.store() as store:
            ids = [store.assign_speaker(clip, 'speaker', 0, 3, [1,0], 'voice', 1)['person_id']
                   for clip in ('a','b')]
            a, b = [store.person_for_evidence('voice', key) for key in ids]
            store.reject_person_pair(a, b)
        with self.store() as store:
            self.assertEqual(regroup(store)['voice_merges'], 0)
