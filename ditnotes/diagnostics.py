"""Bounded, allowlisted local support report. Never collect request bodies or paths."""
from collections import Counter, deque
from datetime import datetime, timezone
import json
import os
import re
import resource
import platform
import shutil
import threading
import time
from urllib.parse import urlsplit


def problem(message):
    if not message:
        return None
    text = str(message).lower()
    for fragment, code in (
        ('requires locked access', 'premiere_requires_locked_access'),
        ('unable to open database file', 'database_open_failed'),
        ('database is locked', 'database_busy'), ('database table is locked', 'database_busy'),
        ('too many open files', 'file_limit'), ('readonly database', 'database_read_only'),
        ('disk i/o error', 'disk_io'), ('database disk image is malformed', 'database_integrity'),
        ('no space left', 'disk_full'), ('database or disk is full', 'disk_full'),
        ('permission denied', 'permission_denied'), ('operation not permitted', 'permission_denied'),
        ('asset duration is not ready', 'duration_pending'), ('timed out', 'timeout')):
        if fragment in text:
            return code
    return 'other'


def resources():
    try:
        count = len(os.listdir('/dev/fd'))
    except OSError:
        count = None
    return dict(open_files_estimate=count, file_limit=resource.getrlimit(resource.RLIMIT_NOFILE)[0],
                threads=threading.active_count())


def premiere_summary(status):
    pending = status.get('pending') or []
    first = pending[0] if pending else {}
    failure = first.get('message') if first.get('status') in ('error','conflict') else None
    receipt = status.get('last_receipt') or {}
    result = {key: status[key] for key in ('desired_revision','applied_revision','saved_revision','last_saved_at')
              if isinstance(status.get(key), (int,float))}
    result.update(at=int(time.time()), paired=bool(status.get('paired')), pending_count=len(pending),
                  issue=problem(failure), last_receipt_issue=problem(receipt.get('message')))
    for key, value, allowed in (
        ('state', status.get('state'), ('ready','unpaired','queued','saved','cancelled','applied','error','conflict')),
        ('operation', first.get('operation_kind'), ('command','snapshot','relink')),
        ('failure_step', 'create_bin' if 'at ensureBin' in str(failure) else None, ('create_bin',))):
        if value in allowed:
            result[key] = value
    build = receipt.get('plugin_build')
    if isinstance(build,dict):
        result['plugin_build'] = {k:v for k,v in build.items() if k in ('native','main','commands','plugin_version')
                                  and isinstance(v,str) and re.fullmatch(r'(?:(?:native|main|commands)-[a-f0-9]{6,32}|[0-9]+[.][0-9]+[.][0-9]+)',v)}
    return result


class Diagnostics:
    def __init__(self):
        self.lock = threading.Lock()
        self.samples = deque(maxlen=512)
        self.active = {}
        self.progress = deque(maxlen=30)
        self.events = deque(maxlen=80)
        self.edits = deque(maxlen=20)
        self.premiere = None
        self.duplicates = None
        self.audio = None
        self.failures = deque(maxlen=20)
        self.last_change = None
        self.previous = None
        self.started = time.monotonic()

    def begin(self, request):
        parts = urlsplit(request.path).path.split('/')
        if parts[1:2] == ['primaries']:
            parts = parts[2:]
        category = parts[1] if len(parts) > 1 else ''
        if category == 'api' and len(parts) > 2:
            category = parts[2]
        if category not in ('media','notes','annotations-state','annotation','asset-tags',
                            'catalog','browse','shoot','people','premiere','status','search-vectors','duplicates','metadata'):
            category = 'other'
        with self.lock:
            if category == 'people' and parts[3:4] and parts[3] in ('name','combine','combine-many','detach','note','undo','review'):
                category += '/' + parts[3]
            self.active[id(request)] = (request.command, category, time.monotonic())

    def response(self, request, value, code):
        if not isinstance(value,dict):
            return
        path = urlsplit(request.path).path
        if path in ('/api/inventory','/api/catalog','/api/shoot/catalog') and code == 200 and 'assets' in value:
            assets = value['assets']
            cameras = [a for a in assets if (a.get('timecode_audio') or {}).get('kind') == 'ltc']
            with self.lock:
                self.audio = dict(at=int(time.time()), videos_with_ltc=len(cameras),
                    wav_clocks=sum((a.get('timecode_audio') or {}).get('kind') == 'wave' for a in assets),
                    linked_videos=sum(bool(a.get('synced_audio')) for a in cameras),
                    links=sum(len(a.get('synced_audio', [])) for a in cameras),
                    transcripts=sum(bool(a.get('transcript')) for a in assets),
                    no_speech=sum(a.get('transcript_state') == 'no_speech' for a in assets),
                    pending=sum(bool(a.get('audio_check_pending')) for a in assets))
        if path == '/api/premiere/status' and code == 200:
            with self.lock:
                self.premiere = premiere_summary(value)
        if path == '/api/duplicates' and code == 200 and 'groups' in value:
            targets = [group for group in value['groups'] for copy in group['copies'] if copy['delete']]
            with self.lock:
                self.duplicates = dict(at=int(time.time()), groups=len(value['groups']),
                                       eligible=len(targets), eligible_bytes=sum(g['size'] for g in targets),
                                       checking=int(value['checking']), unresolved=int(value['unresolved']))
        if code >= 400:
            request.support_issue = ('drive_offline' if value.get('available') is False else
                                     'revision_conflict' if code == 409 and 'current' in value else problem(value.get('error')))

    def failure(self, component, error):
        # Record only code locations in our own known modules. No exception strings or locals.
        event = dict(at=int(time.time()), component=component, issue=problem(error), **resources())
        if isinstance(getattr(error,'sqlite_errorcode',None),int):
            event['sqlite_code'] = error.sqlite_errorcode
        tb = error.__traceback__
        while tb:
            module = tb.tb_frame.f_globals.get('__name__','')
            if module in ('ingest_service','__main__','ditnotes.project_store','ditnotes.premiere_bridge',
                          'ditnotes.offshoot_receipts','ditnotes.ingest_events','ditnotes.metadata_api',
                          'ditnotes.people_api','ditnotes.catalog_index','ditnotes.library','ditnotes.duplicates','ditnotes.multivolume'):
                event.update(module=module,line=tb.tb_lineno)
            tb = tb.tb_next
        with self.lock:
            self.failures.append(event)

    def end(self, request):
        with self.lock:
            method, category, start = self.active.pop(id(request))
            self.samples.append((method, category, getattr(request, 'response_code', 0),
                                 round(1000 * (time.monotonic() - start))))
            _, _, code, ms = self.samples[-1]
            if category == 'shoot' and code == 404:
                return
            if method == 'POST' or code >= 400 or not code or ms >= 5000:
                self.events.append(dict(at=int(time.time()), category=category, method=method,
                                        status=code, milliseconds=ms, issue=getattr(request,'support_issue',None)))
                if method == 'POST' and category.split('/')[0] in ('people','asset-tags','annotation','metadata'):
                    self.edits.append(self.events[-1])

    def observe(self, status):
        values = {key: status[key] for key in (
            'pending','errors','completed','failed','total','elapsed','updated_at','bytes_read',
            'bytes_total','bytes_per_second','eta_seconds','library_total','library_ready',
            'library_failed','deferred_primary_jobs') if isinstance(status.get(key), (int, float))}
        for key in ('phase','stage'):
            value = status.get(key)
            if value in ('discovery','inventory','scanning','reconciling','hashing','warming',
                         'processing','file_complete','indexing','complete','failed','idle','ready',
                         'starting','waiting_for_database','waiting_for_project','waiting_for_drive','error','stopping',
                         'analysis','asr','vlm','asr_vlm','faces','extraction','publication',
                         'asr_and_extraction','vlm_and_extraction'):
                values[key] = value
        values['unverified_count'] = len(status.get('needs_verification') or [])
        values['error_present'] = bool(status.get('last_error'))
        with self.lock:
            values['issue'] = problem(status.get('last_error'))
            values['active_job'] = bool(status.get('active'))
            values['queue_unavailable'] = bool(status.get('queue_unavailable'))
            signature = tuple(values.get(k) for k in ('phase','stage','pending','errors','completed','bytes_read','library_ready','issue'))
            if signature != self.previous:
                self.last_change = int(time.time())
                self.previous = signature
            self.progress.append(dict(values, at=int(time.time())))

    def export(self, server):
        now = time.monotonic()
        with self.lock:
            samples = list(self.samples)
            active = [(method, name, round(now - start, 2)) for method, name, start in self.active.values()]
            progress = list(self.progress)
            events = list(self.events)
            edits = list(self.edits)
            audio = self.audio
            duplicates = self.duplicates
            failures = list(self.failures)
            premiere = self.premiere
            changed = self.last_change
        report = dict(utc=datetime.now(timezone.utc).isoformat(), uptime_seconds=int(now-self.started),
                      system=platform.system(), os_version=platform.mac_ver()[0],
                      python=platform.python_version(), progress=progress, active_requests=active,
                      recent_requests=samples, http_codes=dict(Counter(row[2] for row in samples)))
        try:
            manifest = json.loads((server.tool_root/'FIELD-LAB-RELEASE.json').read_text())
            version = manifest.get('version') or manifest.get('tag') if isinstance(manifest,dict) else None
            report['release'] = version if isinstance(version,str) and re.fullmatch(r'v?[0-9]+[.][0-9]+[.][0-9]+(?:-(?:alpha|beta|rc)[.][0-9]+)?',version) else None
        except (ValueError, OSError):
            report['release'] = None
        for key, path in [('application', server.tool_root), ('project', server.project)]:
            try:
                report[key+'_free_bytes'] = shutil.disk_usage(path).free
            except OSError:
                report[key+'_free_bytes'] = None
        worker = getattr(server,'premiere_worker',None)
        report.update(schema=2, resources=resources(), recent_edits=edits, failures=failures,
                      duplicates=duplicates, audio=audio, events=events, last_observed_change_at=changed,
                      workers={key:thread.is_alive() for key,thread in getattr(server,'support_threads',{}).items()})
        published = getattr(getattr(worker,'bridge',None),'support_snapshot',None)
        report['premiere'] = max((p for p in (published,premiere) if p),key=lambda p:p['at'], default=None)
        report['premiere_worker'] = {'running': bool(worker and worker.thread and worker.thread.is_alive()),
                                     'error_present': bool(worker and worker.error),
                                     'issue': problem(worker.error if worker else None),
                                     'last_checked_at': getattr(worker,'last_checked_at',None)}
        if getattr(server.metadata,'thread',None):
            report['workers']['metadata'] = server.metadata.thread.is_alive()
        report['metadata_issue'] = problem(getattr(server.metadata,'error',None))
        report['metadata_index_error'] = bool(getattr(server.metadata, 'error', None))
        report['request_columns'] = ['method', 'category', 'status', 'milliseconds']
        report['active_columns'] = ['method', 'category', 'elapsed_seconds']
        if server.shoot_library:
            report['cache_errors'] = len(server.shoot_library.errors)
        return report
