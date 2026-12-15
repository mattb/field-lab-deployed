"""Field load, retry, crash and preservation tests, isolated from media volumes."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from ditnotes.project_store import ProjectStore, TagConflict


class OperatorEditsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'project.sqlite3'
        self.store = ProjectStore(self.path,'field')
        self.addCleanup(self.store.close)

    def test_binding_saves_both_operators_at_retry(self):
        s = self.store
        s.set_asset_tags('sha',['wildlife'],0)
        s.set_asset_tags('pending',['fish'],0)
        source = s.add_annotation('pending','Observation tube')
        s.bind_content('pending','sha')
        s.bind_content('pending','sha')
        with self.assertRaises(TagConflict):
            s.set_asset_tags('pending',['fresh'],1)
        with self.assertRaises(ValueError):
            s.bind_content('pending','other')
        s.add_annotation('pending','Another observer')
        self.assertEqual([t['name'] for t in s.asset_tags('sha')['tags']],['wildlife','fish'])
        self.assertEqual(s.annotations('sha')[0]['id'],source)
        self.assertEqual(len(s.annotations('sha')),2)

    def test_undo_cannot_remove_original_tags_when_duplicate_discovered(self):
        s = self.store
        s.set_asset_tags('source',['Fish'],0)
        s.set_asset_tags('old-sha',['Fish'],0)
        change = s.copy_metadata('source',['provisional'])
        s.bind_content('provisional','old-sha')
        with self.assertRaises(ValueError):
            s.undo_metadata_copy(change['event_id'])
        self.assertEqual(s.asset_tags('old-sha')['tags'][0]['name'],'Fish')

    def test_clip_reads_do_not_wait_for_analysis_writer(self):
        with self.store._transaction():
            self.store.add_annotation('active','Being written')
            with ProjectStore(self.path,'field') as other:
                self.assertEqual(other.annotations('active'),[])
        self.assertEqual(self.store.annotations('active')[0]['text'],'Being written')

    def test_parallel_ack_loss(self):
        def save(_):
            with ProjectStore(self.path,'field') as s:
                return s.apply_once('/api/annotation',{'request_id':'shared','text':'net'},
                                   lambda: {'id':s.add_annotation('fish','net')})
        with ThreadPoolExecutor(max_workers=6) as pool:
            ids = {row['id'] for row in pool.map(save,range(30))}
        self.assertEqual(len(ids),1)
        self.assertEqual(len(self.store.annotations('fish')),1)

    def test_realistic_backlog_and_multi_edit_undo(self):
        s = self.store
        with s._transaction():
            for i in range(3000):
                s.add_annotation(str(i),'Existing field note '+str(i))
            s.add_annotation('source','Clip note',metadata={'tags':['underwater']})
            s.add_annotation('source','Timed segment',start=0,end=10)
            s.set_asset_tags('source',['fish'],0)
            s.set_asset_tags('1',['habitat'],0)
        ids = [str(i) for i in range(1,501)]
        change = s.copy_metadata('source',ids)
        self.assertEqual(change['changed'],500)
        self.assertEqual(s.copy_metadata('source',ids)['changed'],0)
        self.assertEqual(len(s.annotations('1')),2)
        self.assertEqual(len(s.asset_tags('1')['tags']),2)
        s.add_annotation('1','User edit after copy')
        s.undo_metadata_copy(change['event_id'])
        self.assertEqual([n['text'] for n in s.annotations('1')],['Existing field note 1','User edit after copy'])
        self.assertEqual([t['name'] for t in s.asset_tags('1')['tags']],['habitat'])
        self.assertEqual(len(s.annotations()),3003)
        self.assertEqual(s.db.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def test_timing_and_edit_conflicts_roll_back_whole_batch(self):
        s = self.store
        s.add_annotation('fish','School',start=1,end=3)
        with self.assertRaises(ValueError):
            s.copy_metadata('fish',['a','b'],include_timed=True,durations={'a':10,'b':1})
        self.assertEqual(s.annotations('a'),[])
        change = s.copy_metadata('fish',['a','b'],include_timed=True,durations={'a':10,'b':8})
        s.update_annotation(s.annotations('b')[0]['id'],'Revised')
        with self.assertRaises(ValueError):
            s.undo_metadata_copy(change['event_id'])
        self.assertEqual(s.annotations('a')[0]['text'],'School')
        self.assertEqual(s.annotations('b')[0]['text'],'Revised')

    def test_kill_worker_mid_copy_and_retry(self):
        self.store.add_annotation('source','Fish')
        self.store.set_asset_tags('source',['Adélie'],0)
        self.store.add_annotation('7','Prior note')
        result = subprocess.run([sys.executable,'-c',"""
import os,sys
from ditnotes.project_store import ProjectStore
s=ProjectStore(sys.argv[1],'field')
add=s.add_annotation
def crash(dest,*args,**kwargs):
    result=add(dest,*args,**kwargs)
    if dest=='43':os._exit(94)
    return result
s.add_annotation=crash
s.copy_metadata('source',[str(i) for i in range(100)])
""",str(self.path)],cwd=Path(__file__).resolve().parents[1],timeout=20)
        self.assertEqual(result.returncode,94)
        with ProjectStore(self.path,'field') as reopened:
            self.assertEqual(len(reopened.annotations()),2)
            self.assertEqual(len(reopened.asset_tag_assignments()),1)
            self.assertEqual(reopened.copy_metadata('source',[str(i) for i in range(100)])['changed'],100)
            self.assertEqual(reopened.db.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def test_batch_combine_preserves_and_undoes_identity_evidence(self):
        s = self.store
        for i in range(20):
            s.provisional_speaker('clip'+str(i),'speaker',0,3)
        people = [p['id'] for p in s.unified_people()]
        self.assertEqual(len(people),20)
        s.note_unified_person(people[1],'Field notes')
        before=s._unified_snapshot()
        group=s.combine_people(people,'Observer')
        self.assertEqual(len(s.unified_people()),1)
        self.assertEqual(s.unified_people()[0]['notes'],'Field notes')
        s.undo_person_edit(group['event_id'])
        self.assertEqual(s._unified_snapshot(),before)
