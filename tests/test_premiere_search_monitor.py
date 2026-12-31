"""Saved search verification, including shutdown, stale saves and resumed rebuilds."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes import premiere_search_monitor as monitor


def report(**changes):
    group = dict(bins=3, expected=4, matched=4, missing=0, unexpected=0, unavailable=0)
    group.update(changes)
    return dict(state='read', managed_bins={'person': group})


class SearchMonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.path = self.project/'Edit.prproj'
        self.path.write_text('original')
        self.cache = self.project/'index.prmdc2'
        self.running = self.mock(monitor.repair, 'is_premiere_running', True)
        self.audit = self.mock(monitor.audit, 'collect', report(missing=1, matched=3))
        self.prepare = self.mock(monitor.repair, 'prepare', {'backup':'backup.prproj'})
        self.lookup = self.mock(monitor.repair, 'cache_path', self.cache)
        self.start()

    def mock(self, obj, method, result):
        patcher = patch.object(obj, method, return_value=result)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def start(self):
        self.worker = monitor.SearchMonitor(self.project, self.project/'runtime')
        self.addCleanup(self.worker.close)
        self.worker.SETTLE_SECONDS = self.worker.CACHE_QUIET_SECONDS = 0

    def tick(self, revision=1):
        self.worker.observe(self.path, revision)
        thread = self.worker.thread
        if thread:
            thread.join(2)
            self.assertFalse(thread.is_alive())
        return self.worker.status()['state']

    def request(self):
        self.assertEqual(self.tick(), 'stale')
        self.assertEqual(self.worker.request()['state'], 'waiting_for_quit')
        self.running.return_value = False

    def test_unowned_and_editor_changes_do_not_prompt_cache_reset(self):
        for i, evidence in enumerate(({'state':'read', 'saved_bins':{'tag':{'missing':400}}},
                                      report(unavailable=2, matched=2), report(bins=0))):
            self.audit.return_value = evidence
            self.assertEqual(self.tick(i), 'idle')
            self.assertEqual(self.worker.request()['state'], 'idle')
        self.prepare.assert_not_called()

    def test_settle_then_once_per_save_or_receipt(self):
        self.worker.SETTLE_SECONDS = 60
        self.assertEqual(self.tick(), 'checking')
        self.audit.assert_not_called()
        self.worker.SETTLE_SECONDS = self.worker.due = 0
        for _ in range(100):
            self.assertEqual(self.tick(), 'stale')
        self.audit.assert_called_once_with(self.project, timeout=30)
        self.audit.return_value = report(unexpected=1)
        self.assertEqual(self.tick(2), 'stale')
        self.audit.return_value = report()
        self.path.write_text('editor changed clip')
        self.assertEqual(self.tick(2), 'current')
        self.assertEqual(self.audit.call_count, 3)
        self.path.unlink()
        self.assertEqual(self.tick(2), 'idle')
        self.prepare.assert_not_called()

    def test_no_lock_or_stale_result_during_slow_parse(self):
        started, finish = threading.Event(), threading.Event()
        def slow(project, *, timeout):
            started.set()
            finish.wait(2)
            return report(missing=1)
        self.audit.side_effect = slow
        self.worker.observe(self.path, 1)
        self.assertTrue(started.wait(1))
        self.assertEqual(self.worker.status()['state'], 'checking')
        self.path.write_text('new save')
        finish.set()
        self.worker.thread.join(2)
        self.assertNotEqual(self.worker.status()['state'], 'stale')
        self.audit.side_effect = None
        self.audit.return_value = report()
        self.assertEqual(self.tick(), 'current')

    def test_bounded_retry_after_busy_parser(self):
        self.audit.return_value = {'state':'busy'}
        for _ in range(10):
            self.tick()
        self.assertEqual(self.audit.call_count, 3)
        self.assertEqual(self.worker.status()['state'], 'idle')

    def test_cancel_while_premiere_open(self):
        self.request()
        self.running.return_value = True
        self.assertEqual(self.tick(), 'waiting_for_quit')
        self.assertEqual(self.worker.request(cancel=True)['state'], 'stale')
        self.running.return_value = False
        self.assertEqual(self.tick(), 'stale')
        self.prepare.assert_not_called()

    def test_save_before_quit_already_fixed_bins(self):
        self.request()
        self.path.write_text('saved before quit')
        self.audit.return_value = report()
        self.assertEqual(self.tick(), 'repaired')
        self.prepare.assert_not_called()

    def test_resume_after_interruption_and_verify_final_save(self):
        self.request()
        self.prepare.side_effect = RuntimeError('interrupted')
        self.assertEqual(self.tick(), 'failed')
        old_id = self.prepare.call_args.kwargs['repair_id']
        self.worker.close()
        self.start()
        self.prepare.side_effect = None
        self.assertEqual(self.tick(), 'reopen')
        self.prepare.assert_called_with(self.project, expected_path=self.path, repair_id=old_id)
        self.assertEqual(self.worker.status()['backup'], 'backup.prproj')
        self.worker.close()
        self.start()
        self.assertEqual(self.tick(), 'reopen')
        self.cache.write_text('initial')
        self.assertEqual(self.tick(), 'rebuilding')
        self.cache.write_text('more entries')
        self.assertEqual(self.tick(), 'rebuilding')
        self.path.write_text('autosave before indexing finished')
        self.assertEqual(self.tick(), 'rebuilding')
        for _ in range(10):
            self.assertEqual(self.tick(), 'save')
        self.lookup.assert_called_once()
        self.assertEqual(self.prepare.call_count, 2)
        self.assertTrue(self.worker.ticket.exists())
        self.path.write_text('after indexing')
        self.audit.return_value = report()
        self.assertEqual(self.tick(), 'repaired')
        self.assertFalse(self.worker.ticket.exists())
        self.worker.until = 0
        self.assertEqual(self.tick(), 'current')
        self.audit.return_value = report(missing=1)
        self.path.write_text('changed')
        self.assertEqual(self.tick(), 'stale')

    def test_no_repeat_after_unsuccessful_save(self):
        self.request()
        self.assertEqual(self.tick(), 'reopen')
        self.cache.write_text('new')
        self.assertEqual(self.tick(), 'rebuilding')
        self.assertEqual(self.tick(), 'save')
        self.path.write_text('saved but still stale')
        for _ in range(3):
            self.assertEqual(self.tick(), 'incomplete')
        self.prepare.assert_called_once()
        self.assertFalse(self.worker.ticket.exists())

    def test_reconnect_rechecks_same_save_and_repair_survives_disconnect(self):
        detached = self.path.with_suffix('.detached')
        self.assertEqual(self.tick(), 'stale')
        self.path.rename(detached)
        self.assertEqual(self.tick(), 'idle')
        detached.rename(self.path)
        self.request()
        self.assertEqual(self.tick(), 'reopen')
        self.path.rename(detached)
        self.assertEqual(self.tick(), 'reopen')
        detached.rename(self.path)
        self.cache.write_text('new')
        self.assertEqual(self.tick(), 'rebuilding')
        self.assertEqual(self.tick(), 'save')
        self.path.write_text('healthy')
        self.audit.return_value = report()
        self.worker.SETTLE_SECONDS = 60
        self.assertEqual(self.tick(), 'verifying')
        self.worker.due = 0
        self.assertEqual(self.tick(), 'repaired')
        self.prepare.assert_called_once()

    def test_diagnostic_export_during_quit_does_not_cancel_repair(self):
        self.request()
        self.audit.side_effect = [{'state':'busy'}, report(missing=1, matched=3)]
        self.assertEqual(self.tick(), 'waiting_for_quit')
        self.assertEqual(self.tick(), 'reopen')
        self.prepare.assert_called_once()

    def test_new_request_after_newer_save_takes_fresh_backup(self):
        self.request()
        self.prepare.side_effect = RuntimeError('interrupted')
        self.assertEqual(self.tick(), 'failed')
        old_id = self.prepare.call_args.kwargs['repair_id']
        self.path.write_text('new editorial changes')
        self.prepare.side_effect = None
        self.request()
        self.assertEqual(self.tick(), 'reopen')
        self.assertNotEqual(old_id, self.prepare.call_args.kwargs['repair_id'])

    def test_failed_before_backup_has_diagnostics_and_no_paths(self):
        self.request()
        self.audit.side_effect = OSError(str(self.path))
        self.assertEqual(self.tick(), 'failed')
        self.assertEqual(self.worker.diagnostics(), dict(state='failed', issue='wait_for_quit_OSError'))
        self.prepare.assert_not_called()

    def test_local_only_endpoint(self):
        from tests.test_metadata_api import API
        api = API()
        api.setUp()
        self.addCleanup(api.tearDown)
        worker = api.server.premiere_worker
        worker.stop.set()
        worker.thread.join(3)
        path = api.project/'Edit.prproj'
        path.write_text('test')
        worker.bridge.prepare(str(path))
        search = worker.search
        search.SETTLE_SECONDS = 0
        search.observe(path, 1)
        search.thread.join(2)
        route = '/api/premiere/repair-search'
        self.assertEqual(api.request(route, {}, origin='https://elsewhere.invalid')[0], 403)
        self.assertEqual(api.request(route, {'path':'elsewhere'})[0], 400)
        self.assertEqual(json.loads(api.request('/api/premiere/status')[1])['search']['state'], 'stale')
        self.assertEqual(json.loads(api.request(route, {})[1])['state'], 'waiting_for_quit')
        evidence = json.loads(api.request('/api/diagnostics')[1])['premiere_search']['monitor']
        self.assertEqual(evidence, dict(state='waiting_for_quit', issue=None))
        self.assertEqual(json.loads(api.request(route, {'cancel':True})[1])['state'], 'stale')
        self.prepare.assert_not_called()
