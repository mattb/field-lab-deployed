"""A reviewed person may have multiple pose profiles, yet appear only once per frame."""
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ditnotes.identity_grouping import regroup
from ditnotes.project_store import ProjectStore


class FaceOwnerTests(unittest.TestCase):
    def setUp(self):
        safety = patch('ditnotes.sqlite_safety.require_safe_sqlite')
        safety.start()
        self.addCleanup(safety.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'registry.sqlite3'
        self.store = ProjectStore(self.db, 'fixture')
        self.addCleanup(lambda: self.store.close())

    def face(self, clip, angle, detection='a', **kwargs):
        rad = math.radians(angle)
        return self.store.assign_face(clip, 1, [math.cos(rad), math.sin(rad)], 'sface', 1,
                                      bbox=[.1,.1,.4,.4], detection_id=detection, **kwargs)

    def owner(self, face):
        return self.store.person_for_evidence('face', face)

    def poses(self, angle=89):
        a = self.face('front', 0)['face_id']
        b = self.face('profile', angle)['face_id']
        self.store.merge_unified_people(self.owner(b), self.owner(a), 'Two poses', chosen_name='Sam')
        self.store.close()
        self.store = ProjectStore(self.db, 'fixture')
        return a, b

    def test_one_person_cannot_claim_two_detections_through_different_poses(self):
        a, b = self.poses()
        x = self.face('together', 0, auto_assign=True)
        y = self.face('together', 89, 'b', auto_assign=True)
        self.assertEqual(x['face_id'], a)
        self.assertNotEqual(self.owner(y['face_id']), self.owner(a))
        self.assertFalse(y['candidates'])

    def test_owner_level_frame_exclusion_also_applies_to_explicit_exclusions(self):
        a, b = self.poses()
        x = self.face('new', 89, auto_assign=True, exclude_face_ids=[a])
        self.assertNotEqual(self.owner(x['face_id']), self.owner(b))

    def test_regroup_cannot_bypass_owner_exclusion(self):
        self.poses()
        x = self.face('together', 0)['face_id']
        y = self.face('together', 89, 'b')['face_id']
        self.assertEqual(regroup(self.store, kinds=('face',))['face_merges'], 1)
        self.assertNotEqual(self.owner(x), self.owner(y))

    def test_sibling_profile_feedback_is_respected(self):
        a, b = self.poses()
        x = self.face('other', 89)['face_id']
        self.store.review_face_matching('different', a, x)
        self.assertTrue(self.store.face_owners_contradict(b, x))

    def test_unified_rejection_covers_every_pose(self):
        a, b = self.poses()
        x = self.face('other', 89)['face_id']
        self.store.reject_person_pair(self.owner(a), self.owner(x))
        self.assertTrue(self.store.face_owners_contradict(x, b))

    def test_two_close_poses_of_one_person_are_one_contender(self):
        a, b = self.poses(angle=10)
        x = self.face('new', 8, auto_assign=True)
        self.assertEqual(x['face_id'], b)
        self.assertEqual(len(x['candidates']), 1)
        self.assertEqual(self.owner(b), self.owner(a))

    def test_other_person_with_same_name_remains_a_rival(self):
        a, b = self.poses(angle=10)
        c = self.face('other', 11)['face_id']
        self.store.rename_unified_person(self.owner(c), 'Sam')
        x = self.face('new', 8, auto_assign=True)
        self.assertEqual(x['status'], 'provisional')
        self.assertEqual({r['face_id'] for r in x['candidates']}, {b, c})

    def test_detached_pose_resumes_competing_as_a_distinct_person(self):
        a, b = self.poses(angle=10)
        self.store.detach_person_evidence(self.owner(a), 'face', b, 'Correct mistaken combination')
        x = self.face('new', 8, auto_assign=True)
        self.assertEqual(x['status'], 'provisional')
        self.assertEqual({r['face_id'] for r in x['candidates']}, {a, b})

    def test_named_anchor_cannot_steal_an_ambiguous_face_from_a_costar(self):
        named = self.face('together', 0)['face_id']
        self.store.name_face(named, 'Sam')
        other = self.face('together', 40, 'b')['face_id']
        unknown = self.face('single', 22, auto_assign=True)
        self.assertEqual(unknown['status'], 'provisional')
        self.assertEqual(unknown['candidates'][0]['face_id'], other)
        regroup(self.store, kinds=('face',))
        self.assertNotEqual(self.owner(unknown['face_id']), self.owner(named))
