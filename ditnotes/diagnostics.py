"""Bounded, allowlisted local support report. Never collect request bodies or paths."""
from collections import Counter, deque
from datetime import datetime, timezone
import json
import platform
import shutil
import threading
import time
from urllib.parse import urlsplit


class Diagnostics:
    def __init__(self):
        self.lock = threading.Lock()
        self.samples = deque(maxlen=512)
        self.active = {}
        self.progress = deque(maxlen=30)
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
            self.active[id(request)] = (request.command, category, time.monotonic())

    def end(self, request):
        with self.lock:
            method, category, start = self.active.pop(id(request))
            self.samples.append((method, category, getattr(request, 'response_code', 0),
                                 round(1000 * (time.monotonic() - start))))

    def observe(self, status):
        values = {key: status[key] for key in (
            'pending','errors','completed','failed','total','elapsed','updated_at','bytes_read',
            'bytes_total','bytes_per_second','eta_seconds','library_total','library_ready',
            'library_failed','deferred_primary_jobs') if isinstance(status.get(key), (int, float))}
        for key in ('phase','stage'):
            value = status.get(key)
            if value in ('discovery','inventory','scanning','reconciling','hashing','warming',
                         'processing','file_complete','indexing','complete','failed','idle','ready',
                         'starting','waiting_for_project','waiting_for_drive','error','stopping',
                         'analysis','asr','vlm','asr_vlm','faces','extraction','publication',
                         'asr_and_extraction','vlm_and_extraction'):
                values[key] = value
        values['unverified_count'] = len(status.get('needs_verification') or [])
        values['error_present'] = bool(status.get('last_error'))
        with self.lock:
            self.progress.append(dict(values, at=int(time.time())))

    def export(self, server):
        now = time.monotonic()
        with self.lock:
            samples = list(self.samples)
            active = [(method, name, round(now - start, 2)) for method, name, start in self.active.values()]
            progress = list(self.progress)
        report = dict(utc=datetime.now(timezone.utc).isoformat(), uptime_seconds=int(now-self.started),
                      system=platform.system(), os_version=platform.mac_ver()[0],
                      python=platform.python_version(), progress=progress, active_requests=active,
                      recent_requests=samples, http_codes=dict(Counter(row[2] for row in samples)))
        try:
            manifest = json.loads((server.tool_root/'FIELD-LAB-RELEASE.json').read_text())
            report['release'] = manifest.get('version') or manifest.get('tag')
        except (ValueError, OSError):
            report['release'] = None
        for key, path in [('application', server.tool_root), ('project', server.project)]:
            try:
                report[key+'_free_bytes'] = shutil.disk_usage(path).free
            except OSError:
                report[key+'_free_bytes'] = None
        worker = getattr(server,'premiere_worker',None)
        report['premiere_worker'] = {'running': bool(worker and worker.thread and worker.thread.is_alive()),
                                     'error_present': bool(worker and worker.error)}
        report['metadata_index_error'] = bool(getattr(server.metadata, 'error', None))
        report['request_columns'] = ['method', 'category', 'status', 'milliseconds']
        report['active_columns'] = ['method', 'category', 'elapsed_seconds']
        if server.shoot_library:
            report['cache_errors'] = len(server.shoot_library.errors)
        return report
