"""Read back a saved Premiere project after a quiet interval, off the journal thread.

Only the operator can request a cache repair. The monitor never launches, writes
or saves a Premiere project. The project-local bridge tells us when the active
volume is available; the small recovery ticket stays on the laptop.
"""
import json
from pathlib import Path
import threading
import time
import uuid

from .atomic import atomic_json
from . import premiere_search_diagnostics as audit
from . import premiere_search_repair as repair


def _stamp(path):
    try:
        file = path.stat()
    except OSError:
        return None
    return [file.st_ino, file.st_size, file.st_mtime_ns]


def _verdict(report):
    # Whole-project counts include aliases and unmanaged queries. Only offer a
    # rebuild for a confirmed mismatch on the editor's managed assignments.
    groups = list((report.get('managed_bins') or {}).values())
    if report.get('state') != 'read' or not groups:
        return 'idle'
    if any(g['missing'] or g['unexpected'] for g in groups):
        return 'stale'
    if any(g['unavailable'] or g['matched'] != g['expected'] for g in groups):
        return 'idle'
    return 'current' if any(g['bins'] for g in groups) else 'idle'


class SearchMonitor:
    # A large project under load can take most of the interactive export budget.
    AUDIT_SECONDS = 30
    SETTLE_SECONDS = 6
    CACHE_QUIET_SECONDS = 15

    def __init__(self, project, runtime):
        self.project = project
        key = uuid.uuid5(uuid.NAMESPACE_URL, str(project)).hex
        self.ticket = runtime/'premiere-search'/(key+'.json')
        self.lock = threading.RLock()
        self.state = 'idle'
        self.path = self.signature = self.checked = None
        self.job = self.thread = self.cache = self.cache_path = None
        self.until = self.due = self.retries = 0
        self.stopping = False
        self.issue = None

    def status(self):
        with self.lock:
            state = self.state
            if state == 'repaired' and time.monotonic() >= self.until:
                state = 'current'
            result = {'state': state}
            if self.job and self.job.get('backup'):
                result['backup'] = self.job['backup']
            return result

    def diagnostics(self):
        # Never include the ticket, project name or backup filename in exports.
        with self.lock:
            return dict(state=self.status()['state'], issue=self.issue)

    def request(self, cancel=False):
        with self.lock:
            if cancel and self.state == 'waiting_for_quit':
                self._clear()
                self.state = 'stale'
                self.checked = None
            elif not cancel and self.state in ('stale', 'failed'):
                self._clear()
                self.issue = None
                self.state = 'waiting_for_quit'
            return self.status()

    def close(self):
        with self.lock:
            self.stopping = True
            thread = self.thread
        if thread:
            thread.join(timeout=2)

    def _restore(self, path):
        self.path = path
        self.issue = None
        self.signature = self.checked = self.cache = self.cache_path = self.job = None
        self.state = 'idle'
        if self.ticket.is_file():
            try:
                job = json.loads(self.ticket.read_text())
            except (OSError, ValueError):
                return
            if isinstance(job, dict) and job.get('path') == str(path) and job.get('id') and job.get('stamp'):
                self.job = job
                self.state = 'reopen' if job.get('backup') else 'waiting_for_quit'

    def observe(self, path, revision):
        """Called by the paired worker after checking the active drive."""
        stamp = _stamp(path)
        now = time.monotonic()
        with self.lock:
            if self.stopping or self.thread and self.thread.is_alive():
                return
            if path != self.path:
                self._restore(path)
            if stamp is None:
                self.signature = self.checked = None
                if self.state not in ('waiting_for_quit', 'reopen', 'failed'):
                    self.state = 'idle'
                return
            signature = (stamp, revision)
            if self.signature != signature:
                self.signature = signature
                self.checked = None
                self.retries = 0
                self.due = now + self.SETTLE_SECONDS
                if self.state != 'waiting_for_quit':
                    self.state = 'verifying' if self.job and self.job.get('backup') else 'checking'
            if self.state == 'waiting_for_quit':
                task = self._wait_for_quit
            elif self.job and self.job.get('backup') and self.job['stamp'] == stamp:
                if self.state in ('save', 'failed', 'incomplete'):
                    return
                task = self._indexing
            elif self.checked != signature and now >= self.due:
                task = self._inspect
            else:
                return
            self.thread = threading.Thread(target=self._run, args=(task,), daemon=True,
                                           name='premiere-saved-search')
            self.thread.start()

    def _run(self, task):
        try:
            task()
        except Exception as exc:
            # Keep the journal and Library responsive even if Adobe or a drive
            # disappears. Retain the ticket for an interrupted cache move.
            with self.lock:
                self.issue = task.__name__.lstrip('_') + '_' + type(exc).__name__
                self.state = 'failed' if self.job or self.state in ('waiting_for_quit', 'preparing') else 'idle'
                self.checked = self.signature

    def _inspect(self):
        report = audit.collect(self.project, timeout=self.AUDIT_SECONDS)
        if _stamp(self.path) != self.signature[0]:
            return
        with self.lock:
            self.issue = None if report['state'] == 'read' else report['state']
            if report['state'] in ('busy', 'changed_during_read', 'timeout', 'journal_unavailable', 'unreadable') and self.retries < 2:
                self.retries += 1
                self.due = time.monotonic() + self.SETTLE_SECONDS
                return
            self.checked = self.signature
            verdict = _verdict(report)
            if self.job and self.job.get('backup'):
                if verdict == 'current':
                    self._done()
                elif not self.job.get('asked_to_save'):
                    # Premiere can save automatically during the rebuild.
                    self.job['stamp'] = self.signature[0]
                    atomic_json(self.ticket, self.job)
                    self.state = 'rebuilding'
                else:
                    self.issue = self.issue or 'saved_' + verdict
                    self.state = 'incomplete'
                    self._clear()
            else:
                self.state = verdict

    def _clear(self):
        if self.job:
            self.ticket.unlink(missing_ok=True)
        self.job = self.cache = self.cache_path = None

    def _done(self):
        self._clear()
        self.issue = None
        self.state = 'repaired'
        self.until = time.monotonic() + 30

    def _wait_for_quit(self):
        if repair.is_premiere_running():
            return
        with self.lock:
            if self.stopping or self.state != 'waiting_for_quit':
                return
            self.state = 'preparing'
        if self.job is None:
            # The Save before quitting may itself resolve the stale membership.
            before = _stamp(self.path)
            report = audit.collect(self.project, timeout=self.AUDIT_SECONDS)
            if report.get('state') == 'busy':
                self.state = 'waiting_for_quit'
                return
            verdict = _verdict(report)
            if before is None or before != _stamp(self.path) or verdict == 'idle':
                self.state = 'failed'
                self.issue = 'saved_check_unavailable'
                return
            if verdict == 'current':
                with self.lock:
                    self.checked = self.signature
                    self._done()
                return
            if self.stopping:
                return
            job = dict(path=str(self.path), stamp=before, id=uuid.uuid4().hex)
            atomic_json(self.ticket, job)
            self.job = job
        outcome = repair.prepare(self.project, expected_path=self.path, repair_id=self.job['id'])
        self.job['backup'] = outcome['backup']
        atomic_json(self.ticket, self.job)
        self.state = 'reopen'

    def _indexing(self):
        if self.cache_path is None:
            self.cache_path = repair.cache_path(self.path)
        base = self.cache_path
        files = tuple(_stamp(Path(str(base)+suffix)) for suffix in ('', '-wal', '-shm'))
        now = time.monotonic()
        if not files[0]:
            self.cache = None
            self.state = 'reopen'
        elif files != self.cache:
            self.cache = files
            self.until = now + self.CACHE_QUIET_SECONDS
            self.state = 'rebuilding'
        elif now >= self.until:
            self.job['asked_to_save'] = True
            atomic_json(self.ticket, self.job)
            self.state = 'save'
        else:
            self.state = 'rebuilding'
