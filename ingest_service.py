#!/usr/bin/env python3
"""Persistent OffShoot post-processing coordinator. No card or media mutations."""
from __future__ import annotations
from contextlib import contextmanager
import argparse,fcntl,hashlib,json,os,signal,sqlite3,subprocess,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
if __name__ == '__main__':
    os.environ.update(PATH=str(ROOT/'bin')+':/usr/bin:/bin:/usr/sbin:/sbin',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DATASETS_OFFLINE='1',TOKENIZERS_PARALLELISM='false',PYTHONNOUSERSITE='1')
from ditnotes.atomic import atomic_json,fsync_dir
from ditnotes.project_retry import retry_project,is_project_busy
from ditnotes.sqlite_safety import IntegrityFailure, damaged, retryable, recovery_action
from ditnotes.native_progress import ProgressState,open_progress
from ditnotes.ingest_events import enqueue,validate_event,mac_volume_info,RejectedEvent,IngestDriveUnavailable,check_ingest_folder

def config():
    c=json.loads((ROOT/'config.json').read_text())
    mount=Path(c.get('volume_mount',ROOT.parent)).expanduser().absolute()
    project=Path(c.get('ingest_root',mount/c['ingest_folder'])).expanduser().absolute()
    if project==mount or not project.is_relative_to(mount):raise ValueError('Ingest folder must be inside the configured volume')
    c.update(volume_mount=str(mount),ingest_root=str(project),queue_db=str(ROOT/'runtime/queue.sqlite3'))
    return c

def verify_volume(c, *, check_identity=False):
    if not check_identity:return check_ingest_folder(c)
    mount=Path(c['volume_mount'])
    if not mount.is_dir():raise RuntimeError('Configured ingest volume is not mounted')
    info=mac_volume_info(mount)
    if str(info.get('VolumeUUID','')).upper()!=c['volume_uuid'].upper() or Path(info.get('MountPoint','')).resolve()!=mount.resolve():raise RuntimeError('Configured ingest volume is not mounted')
    return info

class _QueueConnection(sqlite3.Connection):
    """Each daemon request owns its connection for exactly one transaction."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect(c, *, timeout=15):
    from ditnotes.sqlite_safety import require_safe_sqlite
    require_safe_sqlite()
    db=sqlite3.connect(c['queue_db'],timeout=timeout,factory=_QueueConnection)
    try:
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=FULL')
        db.execute('CREATE TABLE IF NOT EXISTS jobs(job_id TEXT PRIMARY KEY,state TEXT NOT NULL DEFAULT \'pending\',payload TEXT NOT NULL,enqueued_at REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,last_error TEXT,claimed_at REAL,finished_at REAL)')
        return db
    except BaseException:
        db.close()
        raise

def ingest_event(event):
    c=config()
    digest=hashlib.sha256(json.dumps(event,sort_keys=True).encode()).hexdigest()
    atomic_json(ROOT/'runtime/events'/f'{digest}.json',event)
    try:
        from ditnotes.primary_routing import for_event,CutoverPending,OfflinePrimary,UnknownPrimary
        c=for_event(ROOT,c,event);verify_volume(c)
        from ditnotes.primary_routing import rebase_event,read_registry
        if read_registry(ROOT,c) is not None:event=rebase_event(c,event)
        job,added=enqueue(event,c);return {'status':'queued' if added else 'duplicate','job_id':job['job_id']}
    except (CutoverPending,OfflinePrimary,IngestDriveUnavailable) as e:return {'status':'deferred','reason':str(e)}
    except (RejectedEvent,UnknownPrimary) as e:return {'status':'ignored','reason':str(e)}

def start(cutover_intent=None):
    c=config()
    from ditnotes.primary_routing import ensure_not_cutting_over
    ensure_not_cutting_over(ROOT,c,cutover_intent)
    (ROOT/'runtime').mkdir(exist_ok=True)
    open_progress(ROOT,c['port'],ingest_root=c['ingest_root'])
    with (ROOT/'runtime/service.lock').open('a+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return {'status':'running','url':f'http://127.0.0.1:{c["port"]}/'}
        fcntl.flock(lock,fcntl.LOCK_UN)
    log=(ROOT/'runtime/service.log').open('ab')
    child=subprocess.Popen([str(ROOT/'.venv/bin/python'),str(Path(__file__).resolve()),'run']+(['--cutover-intent',cutover_intent] if cutover_intent else []),cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,close_fds=True)
    # Callback launcher holds its deployment read lock until a daemon holds the service lock.
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        with (ROOT/'runtime/service.lock').open('a+') as guard:
            try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:break
        if child.poll() is not None:raise RuntimeError('AI service failed to start; inspect runtime/service.log')
        time.sleep(.05)
    else:
        child.terminate()
        try:child.wait(timeout=5)
        except subprocess.TimeoutExpired:child.kill();child.wait()
        raise RuntimeError('AI service did not acquire its lock; no release switch is safe until inspected')
    return {'status':'starting','url':f'http://127.0.0.1:{c["port"]}/'}

from ditnotes.catalog_index import Snapshots

def receipt_files(job, row):
    """Paths in a successful OffShoot log, relative to its rebased destination."""
    from ditnotes.library import MEDIA_EXTENSIONS
    files = job.get('event',{}).get('receipt_files')
    if files is None:
        return {}  # Older events have only the dedicated card folder.
    folder=Path(job['destination'])
    expected={folder/name for name in files if Path(name).suffix.lower() in MEDIA_EXTENSIONS}
    # After indexing, an editor may deliberately move or remove recordings.
    initial=row['state']!='done' and row['finished_at'] is None
    return {folder:(expected, initial)}


def card_label(config, path):
    relative=str(Path(path).relative_to(config['ingest_root']))
    return config['primary_id']+'/'+relative if config.get('primary_id') else relative


class Controller:
    def __init__(self,c,server,stop):
        self.c=c;self.server=server;self.stop=stop;self.project=Path(c['ingest_root']);self.lock=threading.RLock();self.phase='starting';self.active=None;self.error=None;self.unverified=[];self.engine=None;self.native_progress=ProgressState()
        self.database_action=None
        self.failed_transfers=[]
        self.receipt_scan=threading.Lock()
        self.last_receipt_scan=0.
        self.database_attempts=0
        self.inventory_ready = threading.Event()
        self.audio_recheck = threading.Event()
        self.discovered_jobs = set()
        self.next_projection = time.monotonic() + 120
    def status(self):
        try:
            return self._queue_status()
        except sqlite3.DatabaseError as error:
            with self.lock:
                return {**self.native_progress.snapshot(),'phase':'waiting_for_database','pending':None,'errors':None,
                        'database_action':self.database_action or recovery_action(error,self.database_attempts),
                        'active':self.active,'last_error':str(error),'queue_unavailable':True}
    def _queue_status(self):
        # A status poll should return quickly even while another writer holds the queue.
        with connect(self.c,timeout=.2) as db:
            pending=db.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('pending','processing')").fetchone()[0]
            errors=db.execute("SELECT COUNT(*) FROM jobs WHERE state='error'").fetchone()[0]
            latest=db.execute("SELECT last_error FROM jobs WHERE state='error' ORDER BY claimed_at DESC LIMIT 1").fetchone()
        with self.lock:return {**self.native_progress.snapshot(),'phase':self.phase,'database_action':self.database_action,'pending':pending,'active':self.active,'last_error':self.error or (latest[0] if latest else None),'errors':errors,'needs_verification':sorted(set(self.unverified+self.failed_transfers)),'deferred_primary_jobs':getattr(self,'deferred_primary_jobs',0)}
    def publish(self,phase=None,active=None,error=None):
        with self.lock:
            if phase:
                self.phase=phase
                if phase!='waiting_for_database':self.database_action=None
            self.active=active;self.error=error
            status=self.status()
            if hasattr(self.server,'diagnostics'):self.server.diagnostics.observe(status)
            try:
                atomic_json(ROOT/'runtime/status.json',dict(status,updated_at=time.time()))
            except OSError:
                # The HTTP status and retry loop still work if the local disk is full.
                if self.phase!='waiting_for_database':raise
    def snapshot(self):
        from ditnotes.enrichment import publish_index
        path=self.project/'_DIT_NOTES/catalog.json'
        if path.exists():
            result=publish_index(self.project,self.server.search_backend)
            self.next_projection = time.monotonic() + 120
            library=getattr(self.server,'shoot_library',None)
            if library is not None:library.refresh()
            return result
    def preview_loop(self, config):
        """Discover arrivals during long clips, then probe durations without holding a writer lock."""
        from ditnotes.library import reconcile, publish_durations, probe_duration, _read, _safe_source
        from ditnotes.primary_routing import (profile_configs, available, event_for_payload, read_registry,
                                             for_payload, OfflinePrimary, UnknownPrimary)
        from ditnotes.audio_timecode import clock_current, EXTENSIONS, probe_evidence
        from ditnotes.audio_alignment import AlignmentPass
        comparisons = {}
        repairs = set()
        retry_probes = {}
        cursors = {}
        while not self.stop.is_set():
            if not self.inventory_ready.wait(0.5):
                continue
            try:
                # The main worker can be inside a long model call while another
                # transfer finishes. Share one bounded-frequency receipt scan.
                if self.phase in ('processing','warming') and time.monotonic()-self.last_receipt_scan>5:
                    self.recover_receipts(config)
                if read_registry(ROOT, config) is None:
                    profiles = [(None, config)]
                else:
                    profiles = profile_configs(ROOT, config)
                for primary, candidate in profiles:
                    if primary and not available(candidate):
                        continue
                    verify_volume(candidate)
                    project = Path(candidate['ingest_root'])
                    with connect(candidate) as db:
                        # A job can fail in warmup before the next preview tick.
                        # Its verified source still belongs in the Library.
                        rows = db.execute("SELECT job_id, payload, state, finished_at FROM jobs WHERE state IN ('pending','processing','error')").fetchall()
                    arrivals = {}
                    verified = {}
                    transfer_times = {}
                    for row in rows:
                        if row['job_id'] in self.discovered_jobs:
                            continue
                        payload = json.loads(row['payload'])
                        if primary and payload.get('volume_uuid', '').upper() != candidate['volume_uuid'].upper():
                            continue
                        try:
                            owner = for_payload(ROOT, config, payload)
                            if Path(owner['ingest_root']) != project:
                                continue
                            job = validate_event(event_for_payload(payload, owner), owner)
                        except (RejectedEvent, ValueError, OSError, OfflinePrimary, UnknownPrimary):
                            continue
                        arrivals[row['job_id']] = job['destination']
                        verified.update(receipt_files(job,row))
                        transfer_times[job['destination']] = job.get('started_at')
                    if arrivals:
                        result = reconcile(project, input_paths=list(arrivals.values()),
                                           models_root=ROOT/'models', incremental=True, transfer_times=transfer_times,
                                           receipt_files=verified)
                        if project == self.project:
                            self.native_progress.update(library_total=result['counts']['files'],
                                                        library_ready=result['counts']['ready'])
                        with self.lock:
                            labels={card_label(candidate,path) for path in arrivals.values()}
                            incomplete={card_label(candidate,path) for path in result.get('incomplete_scopes',[])}
                            self.unverified=sorted((set(self.unverified)-labels)|incomplete)
                        self.discovered_jobs.update(arrivals)
                        cursors.pop(project, None)
                    notes = project/'_DIT_NOTES'
                    if cursors.get(project) is None and time.monotonic() >= retry_probes.get(project, float('inf')):
                        cursors.pop(project, None)
                        retry_probes.pop(project)
                    if project not in cursors:
                        paths = _read(notes/'state.json', {}).get('paths', {})
                        # Some older sealed results are complete but lack a
                        # duration. Repair those without re-probing good clips.
                        timed = {a['id'] for a in _read(notes/'catalog.json', {}).get('assets', [])
                                 if a.get('duration')}
                        todo = []
                        for rel,r in paths.items():
                            if r.get('status') == 'library_only':
                                continue  # Reconciliation schedules a restored camera LRF.
                            duration_missing = r['asset_id'] not in timed and not r.get('duration')
                            check_audio = Path(rel).suffix.lower() in EXTENSIONS and not clock_current(r)
                            if duration_missing or check_audio:
                                todo.append((rel,r.get('stat'),duration_missing,check_audio,r.get('deep_audio_retry')))
                        cursors[project] = iter(sorted(todo,key=lambda item:not item[2]))
                    if cursors[project] is None:
                        if not self.stop.is_set():
                            comparison = comparisons.setdefault(project, AlignmentPass())
                            comparison.step(project, self.stop, lambda: verify_volume(candidate))
                        continue
                    measured = {}
                    deadline = time.monotonic() + 1
                    for relative, stat, duration_missing, check_audio, deep in cursors[project]:
                        if self.stop.is_set():
                            return
                        path = project/relative
                        if stat and _safe_source(path, project):
                            duration = probe_duration(path) if duration_missing else None
                            routing = None
                            if check_audio:
                                routing = probe_evidence(path, deep=True) if deep else probe_evidence(path)
                            if routing is not None:
                                measured[relative] = (stat, duration, routing)
                            elif duration:
                                measured[relative] = (stat, duration)
                            if (duration_missing and not duration) or (check_audio and routing is None):
                                retry_probes.setdefault(project, time.monotonic() + 60)
                        if time.monotonic() >= deadline or len(measured) >= 32:
                            break
                    else:
                        cursors[project] = None
                    if measured and publish_durations(project, measured):
                        repairs.add(project)
                    # Reconcile once per complete pass, even for a large legacy library.
                    if cursors[project] is None and project in repairs:
                        repairs.remove(project)
                        self.audio_recheck.set()
                self.stop.wait(0.5)
            except Exception as exc:
                cursors.clear()
                if not is_project_busy(exc) and not isinstance(exc, IngestDriveUnavailable):
                    print(f'Preview inventory will retry: {exc!r}', file=sys.stderr, flush=True)
                self.stop.wait(2)

    def _reconcile_project(self):
        from ditnotes.library import reconcile
        verify_volume(self.c)
        from ditnotes.offshoot_receipts import recover
        scan=recover(self.c,ROOT,backfill=True)
        prefix=self.c.get('primary_id','')+'/'
        self.failed_transfers=([x for x in self.failed_transfers if not x.startswith(prefix)] if self.c.get('primary_id') else []) + [
            card_label(self.c,p) for p in scan.get('failed_folders',[])]
        for event in sorted((ROOT/'runtime/events').glob('*.json')):
            try:
                from ditnotes.primary_routing import for_event,rebase_event,read_registry,OfflinePrimary,CutoverPending
                value=json.loads(event.read_text());owner=for_event(ROOT,self.c,value)
                if read_registry(ROOT,self.c) is not None:value=rebase_event(owner,value)
                enqueue(value,owner)
            except (RejectedEvent,ValueError,OSError,OfflinePrimary,CutoverPending):pass
        with connect(self.c) as db:
            rows=list(db.execute('SELECT * FROM jobs'))
            if self.c.get('primary_id'):
                rows=[row for row in rows if str(json.loads(row['payload']).get('volume_uuid','')).upper()==str(self.c['volume_uuid']).upper()]
            for row in rows:
                if row['state']=='processing':db.execute("UPDATE jobs SET state='pending',claimed_at=NULL WHERE job_id=?",(row['job_id'],))
        scopes=[];remaining={};valid_ids=set();destinations={};transfer_times={};verified={};incomplete=set()
        for row in rows:
            try:
                from ditnotes.primary_routing import event_for_payload
                event=event_for_payload(json.loads(row['payload']),self.c)
                try:
                    job=validate_event(event,self.c)
                except FileNotFoundError:
                    verify_volume(self.c)
                    destination=Path(event['FileCopyCompleted_destinationPath'])
                    if not destination.is_relative_to(self.project) or '..' in destination.parts:raise
                    # A whole card may be removed after work is complete.
                    if not row['finished_at'] and row['state']!='done':
                        incomplete.add(destination)
                        with connect(self.c) as db:db.execute("UPDATE jobs SET state='error',last_error='Check the card in OffShoot.' WHERE job_id=?",(row['job_id'],))
                    continue
                destination = Path(job['destination'])
                scopes.append(destination)
                verified.update(receipt_files(job,row))
                if job.get('started_at'):
                    transfer_times[str(destination)] = min(job['started_at'], transfer_times.get(str(destination),job['started_at']))
                valid_ids.add(row['job_id'])
                destinations.setdefault(destination, set()).add(row['job_id'])
            except Exception as e:
                verify_volume(self.c)
                with connect(self.c) as db:db.execute("UPDATE jobs SET state='error',last_error=? WHERE job_id=?",(str(e),row['job_id']))
        if scopes:
            result = self.project_call(lambda: reconcile(
                self.project, input_paths=scopes, transfer_times=transfer_times, models_root=ROOT/'models',
                progress_event=self.progress_event, receipt_files=verified))
            incomplete.update(map(Path,result.get('incomplete_scopes',[])))
            self.discovered_jobs.update(valid_ids)
            self.inventory_ready.set()
            for relative in result['pending']:
                media = self.project/relative
                for path in (media, *media.parents):
                    for job_id in destinations.get(path, ()):
                        remaining[job_id] = True
            self.progress_event({'stage':'indexing', 'current':None, 'library_total':result['counts']['files'],
                                 'library_ready':result['counts']['ready']})
            try:
                self.project_call(self.snapshot)
            except Exception as exc:
                if is_project_busy(exc) or isinstance(exc, IngestDriveUnavailable):
                    raise
                # A failed vector projection must not prevent queue recovery.
                # Retry on the next completed card or metadata publication.
                print(f'Search refresh deferred: {exc!r}', file=sys.stderr, flush=True)
                self.error = 'Search will catch up later. You can browse clips and save notes now.'
            with connect(self.c) as db:
                for row in rows:
                    if row['job_id'] not in valid_ids:continue
                    if row['job_id'] in remaining:db.execute("UPDATE jobs SET state='pending',last_error=NULL WHERE job_id=?",(row['job_id'],))
                    elif any(row['job_id'] in destinations.get(path,()) for path in incomplete):
                        db.execute("UPDATE jobs SET state='error',last_error='Check the card in OffShoot.' WHERE job_id=?",(row['job_id'],))
                    else:db.execute("UPDATE jobs SET state='done',last_error=NULL,finished_at=? WHERE job_id=?",(time.time(),row['job_id']))
        # Unknown wrappers are never silently treated as verified or lost from view.
        known=set(scopes);unknown=[str(p.relative_to(self.project)) for p in incomplete]
        for day in self.project.iterdir():
            if day.is_dir() and not day.is_symlink() and len(day.name)==8 and day.name.isdigit():
                unknown.extend(str(p.relative_to(self.project)) for p in day.iterdir() if p.is_dir() and not p.is_symlink() and p not in known)
        self.unverified=sorted(unknown)

    @contextmanager
    def project_context(self,c):
        original_c,original_project=self.c,self.project
        try:
            self.c=c;self.project=Path(c['ingest_root']);yield
        finally:self.c=original_c;self.project=original_project
    def reconcile(self):
        from ditnotes.primary_routing import read_registry,profile_configs,available
        state=read_registry(ROOT,self.c)
        if state is None:return self._reconcile_project()
        if state.get('pending_cutover') and self.c.get('_cutover_validation')!=state['pending_cutover']['id']:raise RuntimeError('Primary cutover pending; reconcile it first')
        with connect(self.c) as db:db.execute("UPDATE jobs SET state='pending',claimed_at=NULL WHERE state='processing'")
        unknown=[]
        for identity,candidate in profile_configs(ROOT,self.c):
            if not available(candidate):continue
            try:
                with self.project_context(candidate):
                    self._reconcile_project();unknown.extend(identity+'/'+path for path in self.unverified)
            except (OSError,ValueError,RuntimeError):
                if available(candidate):raise
                # A disconnected prior drive is deferred; Annex remains usable.
                continue
        self.unverified=unknown
        library=getattr(self.server,'shoot_library',None)
        if library is not None:library.refresh()
    def claim_pending(self):
        from ditnotes.primary_routing import for_payload,OfflinePrimary,UnknownPrimary
        with connect(self.c) as db:
            rows=db.execute("SELECT * FROM jobs WHERE state='pending' ORDER BY enqueued_at").fetchall()
        deferred=[]
        for row in rows:
            try:candidate=for_payload(ROOT,self.c,json.loads(row['payload']))
            except OfflinePrimary:
                deferred.append(row['job_id']);continue
            except UnknownPrimary as exc:
                with connect(self.c) as db:db.execute("UPDATE jobs SET state='error',last_error=? WHERE job_id=? AND state='pending'",(str(exc),row['job_id']))
                continue
            with connect(self.c) as db:
                db.execute('BEGIN IMMEDIATE')
                changed=db.execute("UPDATE jobs SET state='processing',attempts=attempts+1,claimed_at=? WHERE job_id=? AND state='pending'",(time.time(),row['job_id'])).rowcount
            if changed:
                self.deferred_primary_jobs=len(deferred)
                return row,candidate
        self.deferred_primary_jobs=len(deferred)
        return None,None
    def waiting_for_project(self):
        self.native_progress.update(stage='waiting_for_project')
        self.publish('waiting_for_project',self.native_progress.snapshot().get('current'))
    def project_call(self,call):
        return retry_project(call,stop_event=self.stop,on_wait=self.waiting_for_project)
    def waiting_for_drive(self, error):
        self.native_progress.update(stage="waiting_for_drive",current=None)
        self.publish("waiting_for_drive",error=str(error))
    def reconcile_until_ready(self):
        while not self.stop.is_set():
            try:
                from ditnotes.primary_routing import read_registry
                if read_registry(ROOT,self.c) is None:verify_volume(self.c)
                self.reconcile()
                return
            except IngestDriveUnavailable as error:
                self.waiting_for_drive(error)
                self.stop.wait(2)
            except Exception as error:
                if not is_project_busy(error):raise
                self.waiting_for_project();self.stop.wait(1)
        raise KeyboardInterrupt('Processing interrupted; resume next session')
    def requeue(self,job_id):
        with connect(self.c) as db:
            db.execute("UPDATE jobs SET state='pending',last_error=NULL,claimed_at=NULL,finished_at=NULL WHERE job_id=?",(job_id,))
    def progress_event(self,event):
        if self.stop.is_set():raise KeyboardInterrupt('Processing interrupted; resume next session')
        self.native_progress.update(**event)
        progress = self.native_progress.snapshot()
        self.publish('processing', progress.get('current'))
        # Let search catch up between clips during long cards. Keep at least
        # five intervals of useful work for every interval spent publishing.
        if (progress['stage'] == 'file_complete' and progress['completed']
                and progress['completed'] + progress['failed'] < (progress['total'] or 0)
                and time.monotonic() >= self.next_projection):
            from ditnotes.enrichment import publish_index
            started = time.monotonic()
            self.native_progress.update(stage='indexing')
            try:
                publish_index(self.project, self.server.search_backend, projection_only=True)
            except Exception as exc:
                # The required end-of-job snapshot still handles retries.
                print(f'Intermediate search refresh deferred: {exc}', file=sys.stderr, flush=True)
            finally:
                now = time.monotonic()
                self.next_projection = now + max(120, 5 * (now - started))
    def progress(self,path,status):
        if self.stop.is_set():raise KeyboardInterrupt('Processing interrupted; resume next session')
        self.publish('processing',path)
    def recover_receipts(self, config=None):
        from ditnotes.offshoot_receipts import recover
        from ditnotes.primary_routing import profile_configs,available
        config=config or self.c
        if not self.receipt_scan.acquire(blocking=False):return
        try:
            failed=[]
            for identity,candidate in profile_configs(ROOT,config):
                if identity and not available(candidate):continue
                try:
                    result=recover(candidate,ROOT)
                    failed.extend(card_label(candidate,path) for path in result.get('failed_folders',[]))
                except (OSError,RuntimeError,ValueError):
                    if not identity or available(candidate):raise
            self.failed_transfers=failed
            self.last_receipt_scan=time.monotonic()
        finally:
            self.receipt_scan.release()
    def _warm_engine(self):
        # Model imports, allocation and startup may fail independently of the
        # durable inventory. Only this future owns an engine until it is warm.
        from ditnotes.camera_engine import Engine
        engine = Engine(models_root=ROOT/'models')
        try:
            return engine, engine.prewarm()
        except BaseException:
            engine.close()
            raise

    def loop(self):
        while not self.stop.is_set():
            if not self._session():return
            self.engine=None
            delay=(5,10,20,40,60)[min(self.database_attempts-1,4)]
            if self.stop.wait(delay):return
            with self.lock:self.error=None
    def _session(self):
        from ditnotes.library import process,_failure_text
        from concurrent.futures import ThreadPoolExecutor
        warmer=ThreadPoolExecutor(max_workers=1,thread_name_prefix='analysis-startup')
        warming = None
        try:
            # Validate inside the worker so diagnostics and progress stay available
            # while the local queue is unavailable. Never replace an existing queue.
            with connect(self.c) as db:
                if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':
                    raise IntegrityFailure('Queue integrity check failed')
            self.native_progress.begin();self.native_progress.update(stage='reconciling')
            self.reconcile_until_ready();self.inventory_ready.set();self.native_progress.update(stage='idle',current=None);self.publish('ready',error=self.error)
            while not self.stop.is_set():
                drive_error=None
                try:verify_volume(self.c)
                except IngestDriveUnavailable as error:drive_error=error
                if drive_error is None and self.phase == 'waiting_for_drive':
                    self.reconcile_until_ready()
                    self.native_progress.update(stage='idle',current=None)
                    self.publish('ready',error=self.error)
                from ditnotes.primary_routing import read_registry
                if drive_error is not None and read_registry(ROOT,self.c) is None:
                    self.waiting_for_drive(drive_error)
                    self.stop.wait(2)
                    continue
                if time.monotonic()-self.last_receipt_scan>5:
                    try:self.recover_receipts()
                    except IngestDriveUnavailable as error:
                        self.waiting_for_drive(error)
                        continue
                request=ROOT/'runtime/reconcile.request'
                if self.audio_recheck.is_set():
                    self.audio_recheck.clear()
                    self.reconcile_until_ready()
                if request.exists():
                    self.publish('starting');self.reconcile_until_ready();request.unlink();fsync_dir(request.parent);self.publish('ready',error=self.error)
                row,job_config=self.claim_pending()
                if not row:
                    if drive_error is not None:self.waiting_for_drive(drive_error)
                    self.stop.wait(1)
                    continue
                awake=None
                original_c,original_project=self.c,self.project
                self.c=job_config;self.project=Path(job_config['ingest_root'])
                try:
                    from ditnotes.primary_routing import event_for_payload,OfflinePrimary,available,read_registry
                    if read_registry(ROOT,self.c) is not None and not available(self.c):raise OfflinePrimary('Queued primary disconnected before processing')
                    job=validate_event(event_for_payload(json.loads(row['payload']),self.c),self.c)
                    self.native_progress.update(stage='warming',current=None)
                    self.publish('warming')
                    if self.engine is None:
                        if warming is None:
                            warming = warmer.submit(self._warm_engine)
                        try:
                            self.engine, warmup = warming.result(timeout=300)
                        except Exception as exc:
                            # An engine-wide fault is not a failed clip. Keep
                            # the job pending and retry without a busy loop.
                            if warming.done() and warming.exception() is not None:
                                warming = None
                            self.requeue(row['job_id'])
                            print(f'AI startup deferred: {exc!r}', file=sys.stderr, flush=True)
                            self.native_progress.update(stage='failed', current=None)
                            self.publish('error', error='AI will retry shortly. You can browse clips and save notes now.')
                            self.stop.wait(30)
                            continue
                        atomic_json(ROOT/'runtime/analysis-warmup.json',warmup)
                    self.native_progress.begin(str(Path(job['destination']).relative_to(self.project)))
                    self.publish('processing',str(Path(job['destination']).relative_to(self.project)))
                    awake=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    result=self.project_call(lambda:process(job['destination'],self.project,transfer_time=job.get('started_at'),models_root=ROOT/'models',engine=self.engine,progress=self.progress,progress_event=self.progress_event,receipt_files=receipt_files(job,row)))
                    if result['counts']['failed']:
                        message=f'{result["counts"]["failed"]} media file(s) failed; completed files are retained'
                        scope=Path(job['destination']).relative_to(self.project).as_posix()
                        for failure in result.get('failures',[]):
                            if not isinstance(failure,dict) or failure.get('migrated_legacy_error'):continue
                            path=failure.get('path')
                            if not isinstance(path,str) or Path(path).is_absolute() or '..' in Path(path).parts:continue
                            if not (scope=='.' or path==scope or path.startswith(scope+'/')):continue
                            if not failure.get('error'):continue
                            message+='; '+_failure_text(f"{path} [{failure.get('stage','processing')}]: {failure['error']}",self.project)
                            break
                        raise RuntimeError(message)
                    self.progress_event({'stage':'indexing','current':None})
                    self.snapshot()
                    self.native_progress.update(stage='complete',current=None)
                    label=card_label(self.c,job['destination'])
                    self.unverified=[p for p in self.unverified if p!=label]
                    if result.get('incomplete_scopes'):
                        self.unverified.append(label)
                        with connect(self.c) as db:db.execute("UPDATE jobs SET state='error',last_error='Check the card in OffShoot.' WHERE job_id=?",(row['job_id'],))
                    else:
                        with connect(self.c) as db:db.execute("UPDATE jobs SET state='done',last_error=NULL,finished_at=? WHERE job_id=?",(time.time(),row['job_id']))
                    self.database_attempts=0
                    self.publish('ready')
                except KeyboardInterrupt:
                    self.requeue(row['job_id'])
                    raise
                except Exception as e:
                    from ditnotes.primary_routing import OfflinePrimary
                    drive_error = None
                    try:verify_volume(self.c)
                    except IngestDriveUnavailable as error:drive_error = error
                    if isinstance(e,(OfflinePrimary,IngestDriveUnavailable)) or drive_error is not None:
                        self.requeue(row['job_id'])
                        if job_config['ingest_root'] == original_c['ingest_root'] and drive_error is not None:
                            self.waiting_for_drive(drive_error)
                        else:
                            self.native_progress.update(stage='idle',current=None)
                            self.publish('ready')
                        continue
                    if retryable(e) or damaged(e):raise
                    if is_project_busy(e):
                        self.requeue(row['job_id']);self.waiting_for_project();self.stop.wait(1)
                        continue
                    print(f'Indexing failed for {row["job_id"]}: {e!r}',file=sys.stderr,flush=True)
                    with connect(self.c) as db:db.execute("UPDATE jobs SET state='error',last_error=? WHERE job_id=?",(str(e),row['job_id']))
                    self.native_progress.update(stage='failed',current=self.native_progress.snapshot().get('current'))
                    self.publish('error',error=str(e))
                finally:
                    self.c,self.project=original_c,original_project
                    if awake:awake.terminate();awake.wait(timeout=2)
        except BaseException as e:
            if not self.stop.is_set():
                if hasattr(self.server,'diagnostics'):self.server.diagnostics.failure('indexer',e)
                print(f'AI Indexer stopped: {e!r}',file=sys.stderr,flush=True)
                retry=retryable(e)
                if isinstance(e,sqlite3.DatabaseError):
                    self.database_attempts+=1
                    self.database_action=recovery_action(e,self.database_attempts)
                    self.publish('waiting_for_database',error=str(e))
                else:
                    self.publish('error',error=str(e))
                return retry
        finally:
            warmer.shutdown(wait=True,cancel_futures=True)
            if self.engine is not None:
                self.engine.close()
            elif warming and not warming.cancelled() and not warming.exception():
                warming.result()[0].close()

def run(cutover_intent=None):
    from ditnotes.server import create_server
    c=config()
    from ditnotes.primary_routing import ensure_not_cutting_over
    ensure_not_cutting_over(ROOT,c,cutover_intent);project=Path(c['ingest_root'])
    lock=(ROOT/'runtime/service.lock').open('a+')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    atomic_json(ROOT/'runtime/service.json',{'pid':os.getpid(),'root':str(ROOT),'port':c['port'],'started_at':time.time()})
    stop=threading.Event();server=create_server(project,c['port'],ROOT,check_project=lambda:verify_volume(c));snapshot=Snapshots(project);server.catalog=snapshot;server.search_vectors=snapshot.vectors
    ctl=Controller(c,server,stop);server.get_status=ctl.status
    server.request_audio_recheck=ctl.audio_recheck.set
    def shutdown(*_):stop.set();threading.Thread(target=server.shutdown,daemon=True).start()
    signal.signal(signal.SIGTERM,shutdown);signal.signal(signal.SIGINT,shutdown)
    preview = threading.Thread(target=ctl.preview_loop, args=(c,), name='preview-inventory', daemon=True)
    preview.start()
    worker=threading.Thread(target=ctl.loop,name='ingest-worker',daemon=True);worker.start()
    server.support_threads = {'indexer':worker,'inventory':preview}
    if hasattr(server,'premiere_worker'):server.premiere_worker.diagnostics=server.diagnostics
    try:server.serve_forever(poll_interval=.25)
    finally:
        stop.set()
        # Keep service.lock until every AI writer and its executors have stopped.
        # The stop command bounds this wait and kills this process group if needed.
        try:
            worker.join();preview.join();server.server_close()
            if not getattr(ctl,'database_action',None):
                with connect(c) as db:db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            atomic_json(ROOT/'runtime/stopped.json',{'stopped_at':time.time()})
        finally:lock.close()

def _stopped_or_unknown():
    """Missing/stale PID evidence must not override a live service lock."""
    try:
        with (ROOT/'runtime/service.lock').open('a+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('AI service lock is held but its PID cannot be verified; status is unknown, not stopped') from None
    except FileNotFoundError:pass
    return {'status':'stopped'}

def stop_service():
    try:state=json.loads((ROOT/'runtime/service.json').read_text());pid=int(state['pid'])
    except (OSError,ValueError):return _stopped_or_unknown()
    check=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
    if str(ROOT) not in check.stdout or 'ingest_service.py run' not in check.stdout:return _stopped_or_unknown()
    os.killpg(pid,signal.SIGTERM)
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        with (ROOT/'runtime/service.lock').open('a+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);return {'status':'stopped'}
            except BlockingIOError:pass
        time.sleep(.1)
    try:os.killpg(pid,signal.SIGKILL)
    except ProcessLookupError:pass
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        with (ROOT/'runtime/service.lock').open('a+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);return {'status':'stopped','incomplete_work':'will resume at next start'}
            except BlockingIOError:pass
        time.sleep(.05)
    raise RuntimeError('AI service still owns its lock after termination; refusing to report stopped')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['start','run','stop','event','reconcile','recover']);parser.add_argument('payload',nargs='?');parser.add_argument('--cutover-intent');a=parser.parse_args()
    if a.command=='run':run(a.cutover_intent);return
    if a.command=='event':
        result=ingest_event(json.loads(a.payload))
        if result.get('status')!='deferred':start()
    elif a.command=='recover':
        from ditnotes.offshoot_receipts import recover
        c=config();verify_volume(c)
        with connect(c):pass
        result=recover(c,ROOT)
        result['failed']=len(result.pop('failed_folders',[]))
        from ditnotes.primary_routing import read_registry
        state=read_registry(ROOT,c)
        if not state or not state.get('pending_cutover'):start()
        else:result={**result,'service':'paused_for_cutover'}
    elif a.command=='start':result=start(a.cutover_intent)
    elif a.command=='stop':result=stop_service()
    else:atomic_json(ROOT/'runtime/reconcile.request',{'requested_at':time.time()});result=start()
    print(json.dumps(result))
if __name__=='__main__':main()
