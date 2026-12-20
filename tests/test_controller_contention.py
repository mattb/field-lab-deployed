"""Controller lock collisions use temporary projects, real flocks, queue and HTTP."""
import contextlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

import ingest_service as service
from ditnotes import library
from ditnotes.server import create_server
from ditnotes.project_retry import retry_project

class Engine:
    def __init__(self,**kwargs):self.calls=0
    def prewarm(self):return {}
    def close(self):pass
    def analyze(self,source,output):
        self.calls+=1
        (output/'result.json').write_text(json.dumps({'status':'complete','duration':1,'probe':{'streams':[]},'highlights':[],'tracks':[],'timing':{}}))

class ControllerContention(unittest.TestCase):
    def setUp(self):
        # The separate SQLite policy tests enforce the production version gate.
        # These disposable fixture databases test queue/lock behavior on CI Python.
        safety=patch('ditnotes.sqlite_safety.require_safe_sqlite');safety.start();self.addCleanup(safety.stop)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'runtime').mkdir();self.project=self.root/'media';self.project.mkdir()
        self.scope=self.project/'card';self.scope.mkdir();(self.scope/'clip.mp4').write_bytes(b'disposable')
        self.c={'ingest_root':str(self.project),'queue_db':str(self.root/'runtime/queue.sqlite3')}
        with service.connect(self.c) as db:db.execute("INSERT INTO jobs(job_id,payload,enqueued_at) VALUES('job',?,0)",(json.dumps({'event':{}}),))
        self.stop=threading.Event();self.server=SimpleNamespace()
        self.ctl=service.Controller(self.c,self.server,self.stop)
        self.engine=Engine();self.waiting=threading.Event()
        original=self.ctl.waiting_for_project
        def waiting():original();self.waiting.set()
        self.ctl.waiting_for_project=waiting
        self.patches=[patch('ditnotes.audio_timecode._run',return_value=b'{}'),patch.object(service,'verify_volume'),patch.object(service,'ROOT',self.root),patch('ditnotes.camera_engine.Engine',return_value=self.engine),patch.object(service,'validate_event',return_value={'destination':str(self.scope)}),patch('ditnotes.offshoot_receipts.recover'),patch.object(service.subprocess,'Popen',return_value=Mock()),patch.object(self.ctl,'reconcile',return_value=None)]
        for p in self.patches:p.start();self.addCleanup(p.stop)
        # Exercise timeout/requeue transitions quickly, without changing defaults.
        self.ctl.project_call=lambda call:retry_project(call,timeout=.05,stop_event=self.stop,on_wait=self.ctl.waiting_for_project)
    def test_transient_open_failure_preserves_queue_and_retries(self):
        import sqlite3
        from ditnotes.sqlite_safety import damaged
        from ditnotes.catalog_index import _cache
        error=sqlite3.OperationalError('unable to open database file')
        self.assertFalse(damaged(error))
        cache=self.root/'.search-cache.sqlite'
        cache.write_bytes(b'original bytes')
        with patch('sqlite3.connect', side_effect=error):
            with self.assertRaises(sqlite3.OperationalError), _cache(self.root):pass
            self.assertTrue(self.ctl.status()['queue_unavailable'])
        self.assertEqual(cache.read_bytes(),b'original bytes')
        with patch.object(self.ctl,'reconcile',side_effect=[error, KeyboardInterrupt()]) as reconcile, patch.object(self.stop,'wait',return_value=False) as wait:
            self.ctl.loop()
            wait.assert_called_once_with(5)
            self.assertEqual(reconcile.call_count,2)
        self.assertEqual(self.state()['state'],'pending')

    def test_startup_queue_unavailable_then_restored_without_losing_jobs(self):
        # A real CANTOPEN from a directory at the disposable queue path.
        path=Path(self.c['queue_db'])
        with service.connect(self.c) as db:
            db.executemany("INSERT INTO jobs(job_id,payload,enqueued_at) VALUES(?,?,?)",
                           ((f'job{i}','{}',i) for i in range(2000)))
        original=path.rename(path.with_suffix('.offline'))
        path.mkdir()
        waits=[]
        def wait(delay):
            waits.append(delay)
            status=self.ctl.status()
            self.assertEqual(status['phase'],'waiting_for_database')
            self.assertIsNone(status['pending'])
            self.assertEqual('Export diagnostics' in status['database_action'],len(waits)>=3)
            self.assertNotIn(str(self.root),status['database_action'])
            if len(waits)==4:
                path.rmdir()
                original.rename(path)
            return False
        def stop_after_recovery():
            self.stop.set()
            raise KeyboardInterrupt()
        with patch.object(self.stop,'wait',side_effect=wait), patch.object(self.ctl,'claim_pending',side_effect=stop_after_recovery):
            self.ctl.loop()
        self.assertEqual(waits,[5,10,20,40])
        self.assertEqual(self.ctl.status()['phase'],'ready')
        self.assertEqual(self.ctl.status()['pending'],2001)
        self.assertFalse(self.ctl.status()['database_action'])
        self.assertFalse((self.root/'runtime/quarantine').exists())

    def test_corrupt_queue_at_startup_preserves_preexisting_database(self):
        path=Path(self.c['queue_db'])
        path.write_bytes(b'not a queue' * 512)
        before=path.read_bytes()
        with patch.object(self.stop,'wait',side_effect=AssertionError('Do not retry malformed data')):
            self.ctl.loop()
        self.assertIn('Export diagnostics',self.ctl.status()['database_action'])
        self.assertEqual(path.read_bytes(),before)
        self.assertFalse((self.root/'runtime/quarantine').exists())

    def test_queue_access_wait_can_be_interrupted(self):
        import sqlite3
        blocked=threading.Event()
        def unavailable(*args,**kwargs):
            blocked.set()
            raise sqlite3.OperationalError('unable to open database file')
        with patch.object(service,'connect',side_effect=unavailable):
            thread=self.worker()
            self.assertTrue(blocked.wait(3))
            self.stop.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertEqual(self.state()['state'],'pending')

    def test_legacy_audio_backfill_requeues_once_after_whole_scan(self):
        from ditnotes import library
        for i in range(33):
            (self.scope/f'{i}.mp4').write_bytes(str(i).encode())
        library.process(self.scope,self.project,engine=self.engine)
        state=self.project/'_DIT_NOTES/state.json'
        data=json.loads(state.read_text())
        for entry in data['paths'].values():
            entry.pop('clock_version')
        state.write_text(json.dumps(data))
        with service.connect(self.c) as db:
            db.execute("UPDATE jobs SET state='done'")
        self.ctl.inventory_ready.set()
        code=dict(kind='ltc',clock=10,rate=25,stream=1,ltc_channels=[0],listen_channels=[1])
        def probe(path):
            return code if path.name in ('0.mp4','clip.mp4') else {}
        ticks=[]
        def tick(delay):
            ticks.append(self.ctl.audio_recheck.is_set())
            if len(ticks)==2:
                self.stop.set()
        with patch('ditnotes.audio_timecode.probe_evidence',side_effect=probe),patch.object(self.stop,'wait',side_effect=tick):
            self.ctl.preview_loop(self.c)
        self.assertEqual(ticks,[False,True])
        self.stop.clear()
        with patch.object(self.ctl,'snapshot'):
            self.ctl._reconcile_project()
        self.assertEqual(self.state()['state'],'pending')
        self.assertEqual(sorted(library.reconcile(self.project)['pending']),['card/0.mp4','card/clip.mp4'])

    def test_completed_osmo_transfer_is_rediscovered_on_startup(self):
        (self.scope/'clip.mp4').unlink()
        (self.scope/'clip.OSV').write_bytes(b'camera')
        (self.scope/'clip.LRF').write_bytes(b'proxy')
        with service.connect(self.c) as db:
            db.execute("UPDATE jobs SET state='done' WHERE job_id='job'")
        with patch.object(self.ctl,'snapshot'):
            self.ctl._reconcile_project()
        self.assertEqual(self.state()['state'],'pending')
        inventory=json.loads((self.project/'_DIT_NOTES/catalog.json').read_text())
        self.assertEqual([a['name'] for a in inventory['assets']],['clip.OSV'])

    def state(self):
        with service.connect(self.c) as db:return dict(db.execute("SELECT * FROM jobs WHERE job_id='job'").fetchone())
    def worker(self):
        thread=threading.Thread(target=self.ctl.loop);thread.start()
        self.addCleanup(lambda:(self.stop.set(),thread.join(3)))
        return thread
    def status_server(self):
        with patch('ditnotes.server.SearchBackend',return_value=Mock()),patch('ditnotes.server.MetadataAPI',return_value=Mock()):
            server=create_server(self.project,0,self.root)
        server.get_status=self.ctl.status
        thread=threading.Thread(target=server.serve_forever);thread.start()
        self.addCleanup(lambda:(server.shutdown(),thread.join(3),server.server_close()))
        return server
    def test_progress_endpoint_starts_without_mounted_project(self):
        missing=self.root/'unmounted'/'shoot'
        def check():
            if not missing.is_dir():
                raise service.IngestDriveUnavailable('Connect the ingest drive to resume indexing.')
        with patch('ditnotes.server.SearchBackend',return_value=Mock()):
            server=create_server(missing,0,self.root,check_project=check)
        thread=threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(lambda:(server.shutdown(),thread.join(3),server.server_close()))
        client=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=2)
        self.addCleanup(client.close)
        client.request('GET','/api/status')
        response=client.getresponse()
        self.assertEqual(response.status,200)
        response.read()
        client.request('GET','/api/catalog')
        response=client.getresponse()
        self.assertEqual(response.status,503)
        self.assertEqual(json.loads(response.read())['error'],'Connect the ingest drive to resume indexing.')
        self.assertFalse(missing.exists())

    def test_missing_drive_waits_and_resumes_the_same_job(self):
        connected=threading.Event()
        waiting=threading.Event()
        original=self.ctl.waiting_for_drive
        def verify(_):
            if not connected.is_set():
                raise service.IngestDriveUnavailable('Connect ThunderBlade 16Tb to resume indexing.')
        def report(error):
            original(error)
            waiting.set()
        self.ctl.waiting_for_drive=report
        self.ctl.snapshot=lambda:self.stop.set()
        with patch.object(service,'verify_volume',side_effect=verify):
            thread=self.worker()
            self.assertTrue(waiting.wait(2))
            self.assertEqual(self.ctl.status()['stage'],'waiting_for_drive')
            self.assertEqual(self.state()['state'],'pending')
            self.assertEqual(self.state()['attempts'],0)
            connected.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.state()['state'],'done')
        self.assertEqual(self.state()['attempts'],1)
        self.assertEqual(self.engine.calls,1)

    def test_publication_collision_requeues_and_reuses_sealed_analysis(self):
        held=threading.Event();release=threading.Event();snapshots=[];results=[]
        def holder():
            with library._lock(self.project/'_DIT_NOTES'):held.set();release.wait(3)
        lock_thread=None
        def snapshot():
            nonlocal lock_thread
            snapshots.append(1)
            if len(snapshots)==1:
                lock_thread=threading.Thread(target=holder);lock_thread.start();self.assertTrue(held.wait(2))
            with library._lock(self.project/'_DIT_NOTES'):pass
            self.stop.set()
        self.ctl.snapshot=snapshot
        original=library.process
        def process(*args,**kwargs):
            result=original(*args,**kwargs);results.append(result['counts']);return result
        web=self.status_server()
        with patch.object(library,'process',side_effect=process):
            thread=self.worker();self.assertTrue(self.waiting.wait(3))
            self.assertEqual(self.state()['state'],'pending')
            client=http.client.HTTPConnection('127.0.0.1',web.server_port,timeout=2)
            client.request('GET','/api/status');response=client.getresponse();status=json.loads(response.read());client.close()
            self.assertEqual(response.status,200);self.assertEqual(status['phase'],'waiting_for_project');self.assertIsNone(status['last_error'])
            release.set();lock_thread.join(2);thread.join(4)
        self.assertFalse(thread.is_alive());self.assertEqual(self.state()['state'],'done')
        self.assertEqual(self.engine.calls,1);self.assertEqual(results[0]['processed'],1);self.assertEqual(results[-1]['reused'],1)
    def test_persistent_entry_collision_requeues_and_shutdown_is_prompt(self):
        self.ctl.snapshot=Mock()
        with library._lock(self.project/'_DIT_NOTES'):
            thread=self.worker();self.assertTrue(self.waiting.wait(2))
            deadline=time.monotonic()+2
            while self.state()['state']!='pending' and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(self.state()['state'],'pending');self.assertIsNone(self.state()['last_error'])
            started=time.monotonic();self.stop.set();thread.join(1)
            self.assertFalse(thread.is_alive());self.assertLess(time.monotonic()-started,1)
        self.assertEqual(self.engine.calls,0)
    def test_reconcile_timeout_keeps_worker_alive_until_stop(self):
        def reconcile():
            self.ctl.project_call(lambda:self.take_lock())
        self.ctl.reconcile=reconcile
        with library._lock(self.project/'_DIT_NOTES'):
            thread=self.worker();self.assertTrue(self.waiting.wait(2));time.sleep(.12)
            self.assertTrue(thread.is_alive());self.assertEqual(self.ctl.status()['phase'],'waiting_for_project')
            self.stop.set();thread.join(1);self.assertFalse(thread.is_alive())
    def test_requested_reconcile_retains_request_until_lock_recovers(self):
        request=self.root/'runtime/reconcile.request';request.write_text('requested')
        calls=[]
        def reconcile():
            calls.append(1)
            if len(calls)>1:self.ctl.project_call(self.take_lock)
        self.ctl.reconcile=reconcile;self.ctl.snapshot=lambda:self.stop.set()
        with library._lock(self.project/'_DIT_NOTES'):
            thread=self.worker();self.assertTrue(self.waiting.wait(2))
            self.assertTrue(request.exists());self.assertTrue(thread.is_alive())
        thread.join(4)
        self.assertFalse(thread.is_alive());self.assertFalse(request.exists());self.assertEqual(self.state()['state'],'done')

    def test_failed_job_summary_uses_scoped_cause_without_external_paths(self):
        result={'counts':{'failed':1},'failures':[
            {'path':'other-card/other.mp4','stage':'asr','error':'unrelated failure'},
            {'path':'../private.mp4','stage':'asr','error':'unsafe path'},
            {'path':'card/clip.mp4','stage':'vlm','error':'worker failed at /Users/private/hidden.mp4'},
        ]}
        publish=self.ctl.publish
        def stop_after_error(phase=None,active=None,error=None):
            publish(phase,active,error)
            if phase=='error':self.stop.set()
        self.ctl.publish=stop_after_error;self.ctl.snapshot=Mock()
        with patch.object(library,'process',return_value=result):
            thread=self.worker();thread.join(3)
        self.assertFalse(thread.is_alive());row=self.state();self.assertEqual(row['state'],'error')
        self.assertIn('1 media file(s) failed; completed files are retained',row['last_error'])
        self.assertIn('card/clip.mp4 [vlm]: worker failed',row['last_error'])
        self.assertNotIn('unrelated failure',row['last_error']);self.assertNotIn('unsafe path',row['last_error']);self.assertNotIn('/Users/private',row['last_error'])
        self.assertEqual(self.ctl.status()['last_error'],row['last_error']);self.ctl.snapshot.assert_not_called()
        # Older process results without structured diagnostics keep the original fallback.
        self.stop.clear()
        with service.connect(self.c) as db:db.execute("UPDATE jobs SET state='pending',last_error=NULL WHERE job_id='job'")
        with patch.object(library,'process',return_value={'counts':{'failed':1}}):
            thread=self.worker();thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.state()['last_error'],'1 media file(s) failed; completed files are retained')

    def test_model_allocation_failure_leaves_inventory_edits_and_premiere_available(self):
        from ditnotes.premiere_bridge import PremiereBridge, PremiereJournalWorker
        from ditnotes.catalog_index import Snapshots
        from ditnotes.metadata_api import MetadataAPI
        self.engine.prewarm = Mock(side_effect=MemoryError('model cannot load'))
        preview = threading.Thread(target=self.ctl.preview_loop, args=(self.c,))
        catalog = Snapshots(self.project)
        api = MetadataAPI.__new__(MetadataAPI)
        api.server = SimpleNamespace(project=self.project, catalog=catalog)
        api.changed = threading.Event()
        with patch.object(library,'probe_duration',return_value=9):
            worker = self.worker()
            try:
                deadline = time.monotonic()+5
                while time.monotonic()<deadline and self.ctl.phase != 'error':
                    time.sleep(.02)
                self.assertEqual(self.ctl.phase,'error')
                self.assertEqual(self.state()['state'],'pending')
                preview.start()
                while time.monotonic()<deadline:
                    clips = catalog.read()['assets']
                    if clips and clips[0]['duration']:
                        break
                    time.sleep(.02)
                self.assertEqual(clips[0]['duration'],9)
                key = clips[0]['content_id']
                api._edit_clips('/api/annotation',{'content_id':key,'text':'Under the ice'})
                bridge = PremiereBridge(self.project, catalog.read)
                bridge.prepare(str(self.project/'Test.prproj'))
                PremiereJournalWorker(self.project, catalog.read).tick()
                request = json.loads((bridge.exchange/'request.json').read_text())
                self.assertEqual(request['assets'][0]['notes'][0]['text'],'Under the ice')
                self.assertEqual(request['assets'][0]['duration'],9)
                self.assertEqual(self.engine.calls,0)
            finally:
                self.stop.set()
                if preview.ident is not None:
                    preview.join(3)
                worker.join(3)

    def take_lock(self):
        with library._lock(self.project/'_DIT_NOTES'):return True

if __name__=='__main__':unittest.main()
