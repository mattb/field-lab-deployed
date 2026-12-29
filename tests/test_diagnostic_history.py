"""Local, synthetic history and privacy checks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ditnotes.diagnostics import Diagnostics, audio_summary


class SupportHistory(unittest.TestCase):
    def test_preview_seek_diagnostics_keep_only_timing_and_outcome(self):
        from ditnotes.diagnostics import premiere_summary, prior_session
        timings = dict(requested=12.5, start=550, accepted=False, attempts=2)
        preview = dict(timings, initial='/private/mov', path='SECRET', observed=float('nan'))
        summary = premiere_summary({'last_receipt': {'preview': preview}})
        self.assertEqual(summary['preview'], timings)
        history = prior_session(dict(premiere={'preview': preview}, failures=[], cleanup=[], edits=[], progress={}, audio={}))
        self.assertEqual(history['premiere']['preview'], timings)


    def test_people_scopes_and_tag_edits_report_timings_without_identifiers(self):
        d = Diagnostics()
        for query,category in [('summary=1','summary'),('content_id=PRIVATE','clip'),
                               ('person_id=PRIVATE','details'),('person_id=PRIVATE&matches=1','matches')]:
            request = SimpleNamespace(path='/primaries/PRIVATE/api/people/review?'+query, command='GET', response_code=200)
            d.begin(request)
            d.end(request)
            self.assertEqual(d.samples[-1][1], 'people/'+category)
        request = SimpleNamespace(path='/primaries/PRIVATE/api/tags/manage', command='POST', response_code=200)
        d.begin(request)
        d.end(request)
        self.assertEqual(d.edits[-1]['category'], 'tags/manage')
        self.assertNotIn('PRIVATE',str((d.samples,d.edits)))

    def test_people_latency_separates_lookup_save_and_delivery_and_survives_restart(self):
        with TemporaryDirectory() as temp:
            runtime = Path(temp)
            server = SimpleNamespace(project=runtime, tool_root=runtime, metadata=None, shoot_library=None)
            d = Diagnostics()
            d.start_history(runtime)
            try:
                request = SimpleNamespace(command='GET', response_code=200)
                for endpoint in ['browse', 'people/review?summary=1']:
                    request.path = '/api/'+endpoint
                    with patch('ditnotes.diagnostics.time.monotonic',side_effect=[1,61,61.25]):
                        d.begin(request)
                        d.response(request, {'people':[{'name':'PRIVATE'}]}, 200)
                        d.end(request)
                request.command='POST'
                for action in ('assign','unassign'):
                    request.path='/primaries/PRIVATE/api/people/'+action
                    request.response_code=409
                    d.begin(request)
                    d.response(request, dict(error='PRIVATE',current={}),409)
                    d.end(request)
                request.path='/api/people/assign'
                request.response_code=0
                request.support_issue='timeout'
                d.begin(request)
                d.end(request)
                # Ordinary polling must not displace evidence of the slow lookup.
                for _ in range(520):
                    poll = SimpleNamespace(path='/api/status', command='GET', response_code=200)
                    d.begin(poll)
                    d.end(poll)
                report = d.export(server)
                rows = report['people_timings']
                self.assertEqual([r['category'] for r in rows],
                                 ['browse','people/summary','people/assign','people/unassign','people/assign'])
                self.assertEqual(rows[1]['result_ready_ms'],60000)
                self.assertEqual(rows[1]['milliseconds'],60250)
                self.assertEqual(rows[2]['issue'],'revision_conflict')
                self.assertEqual(rows[-1]['issue'],'timeout')
                self.assertNotIn('result_ready_ms',rows[-1])
                self.assertNotIn('PRIVATE',json.dumps(report))
            finally:
                d.close()
            again = Diagnostics()
            again.start_history(runtime)
            try:
                self.assertEqual(again.sessions[-1]['people_timings'],rows)
                self.assertEqual(again.sessions[-1]['edits'][-1]['category'],'people/assign')
            finally:
                again.close()

    def test_panel_activity_is_optional_bounded_and_private(self):
        from ditnotes.diagnostics import panel_activity
        with TemporaryDirectory() as temp:
            project = Path(temp)
            path = project/'_DIT_NOTES/editorial/bridge/activity.json'
            self.assertIsNone(panel_activity(project))
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(stage='imports',completed=12,total=43,
                                            build='PRIVATE',operation_id='PRIVATE',at_ms=-1)))
            self.assertEqual(panel_activity(project),dict(stage='imports',completed=12,total=43))
            for data in ('{', '{"stage":"PRIVATE"}', '[]', ' '*5000+'{"stage":"save"}'):
                path.write_text(data)
                self.assertIsNone(panel_activity(project))

    def test_premiere_identity_activity_receipt_and_history(self):
        from ditnotes.diagnostics import premiere_summary, prior_session
        safe = dict(expected='00000000-0000-4000-8000-000000000001',
                    observed='{00000000-0000-4000-8000-00000000000B}', path_matches=True,
                    decision='continuity', matched=23, total=29, confirmable=False,
                    host_version='26.0.1', retries=2)
        identity = dict(safe, native_project_path='PRIVATE', operation_id='PRIVATE', assets=['PRIVATE'])
        error = 'Error: The paired project was replaced by a different Premiere project\n at PRIVATE'
        status = dict(pending=[dict(status='error', message=error, operation_kind='snapshot')],
                      last_receipt=dict(identity=identity, message=error, plugin_build=dict(plugin_version='0.1.8')))
        packet = premiere_summary(status)
        self.assertEqual(packet['identity'], safe)
        self.assertEqual(packet['issue'], 'premiere_identity_mismatch')
        self.assertEqual(packet['last_receipt_issue'], 'premiere_identity_mismatch')
        self.assertEqual(packet['plugin_build']['plugin_version'], '0.1.8')
        with TemporaryDirectory() as temp:
            project = Path(temp)
            path = project/'_DIT_NOTES/editorial/bridge/activity.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(stage='identity', identity=dict(identity, observed=None, decision='waiting'))))
            worker = SimpleNamespace(thread=None, error=None, bridge=SimpleNamespace(support_snapshot=packet))
            server = SimpleNamespace(project=project, tool_root=project, metadata=None,
                                     shoot_library=None, premiere_worker=worker)
            report = Diagnostics().export(server)
            self.assertEqual(report['premiere_panel_activity']['identity'], dict(safe, observed=None, decision='waiting'))
            self.assertEqual(report['premiere']['identity'], safe)
            self.assertNotIn('PRIVATE', json.dumps(report))
        packet['identity'].update(observed='PRIVATE', path_matches='PRIVATE', retries=True,
                                  matched=-1, total=2**53, decision=['PRIVATE'], host_version='26.0 PRIVATE')
        previous = prior_session(dict(premiere=packet, progress={}, audio={}, edits=[], failures=[]))
        self.assertEqual(previous['premiere']['identity'], dict(expected=safe['expected'], confirmable=False))
        self.assertNotIn('PRIVATE', json.dumps(previous))

    def test_partial_save_exports_only_bounded_clip_reasons_and_anonymous_ids(self):
        from ditnotes.diagnostics import premiere_summary, prior_session
        rows = [dict(asset_id=f'{n:032x}', reason='missing' if n else 'path',
                     name=f'PRIVATE/{n}.MOV') for n in range(152)]
        identity = dict(matched=637, total=789, decision='continuity', issues=rows,
                        counts=dict(missing=151, path=1, PRIVATE=2, ambiguous=False, alias=-1))
        counts = premiere_summary(dict(snapshot_summary=dict(imported_assets=['PRIVATE'],
            skipped_bins=[dict(name='PRIVATE')], skipped_assets=[dict(reason='import')])))
        self.assertEqual((counts['imported_assets_count'], counts['skipped_bins_count']), (1, 1))
        self.assertEqual(counts['skipped_assets']['counts'], {'import': 1})
        self.assertNotIn('PRIVATE', str(counts))
        receipt = dict(identity=identity, readback=dict(skipped_assets=rows))
        for status in (dict(last_receipt=receipt),
                       dict(last_receipt=receipt, snapshot_summary=dict(skipped_assets=rows))):
            packet = premiere_summary(status)
            self.assertEqual(packet['skipped_assets']['counts'], dict(missing=151, path=1))
            self.assertEqual(len(packet['skipped_assets']['issues']), 24)
            self.assertEqual(packet['skipped_assets']['issues'][0], dict(asset_id='0'*12, reason='path'))
            self.assertEqual(packet['identity']['issues'], packet['skipped_assets']['issues'])
            self.assertEqual(packet['identity']['counts'], packet['skipped_assets']['counts'])
            self.assertNotIn('PRIVATE', json.dumps(packet))
            packet['skipped_assets']['issues'][0].update(name='PRIVATE', asset_id='PRIVATE')
            packet['skipped_assets']['counts'].update(PRIVATE=1, owner=True)
            previous = prior_session(dict(premiere=packet, progress={}, audio={}, edits=[], failures=[]))
            self.assertNotIn('PRIVATE', json.dumps(previous))
            self.assertEqual(previous['premiere']['skipped_assets']['counts'], dict(missing=151, path=1))
        self.assertNotIn('skipped_assets', premiere_summary(dict(snapshot_summary=dict(
            skipped_assets=[None, {}, dict(reason=[]), dict(reason='PRIVATE')]))))

    def test_osmo_wait_counts_survive_restart_without_paths(self):
        from ditnotes.diagnostics import premiere_summary,prior_session
        safe = dict(pending=7,failed=2,low_space=True,rendering=False)
        packet = premiere_summary(dict(journal=dict(osmo=dict(safe, path='PRIVATE'))))
        self.assertEqual(packet['osmo'], safe)
        with TemporaryDirectory() as temp:
            worker=SimpleNamespace(thread=None,error=None,osmo_previews=SimpleNamespace(status=dict(safe,path='PRIVATE')))
            server=SimpleNamespace(project=Path(temp),tool_root=Path(temp),metadata=None,shoot_library=None,premiere_worker=worker)
            self.assertEqual(Diagnostics().export(server)['premiere_worker']['osmo'],safe)
        packet['osmo'].update(rendering='PRIVATE', file='PRIVATE')
        previous = prior_session(dict(premiere=packet,progress={},audio={},edits=[],failures=[]))
        self.assertEqual(previous['premiere']['osmo'],dict(pending=7,failed=2,low_space=True))
        self.assertNotIn('PRIVATE',json.dumps(previous))

    def test_prior_sessions_preserve_only_safe_evidence(self):
        with TemporaryDirectory() as temp:
            runtime = Path(temp)
            for i in range(5):
                d = Diagnostics()
                d.start_history(runtime)
                try:
                    d.observe(dict(library_ready=i, last_error='unable to open database file PRIVATE'))
                    d.failure('metadata', ValueError('too many open files PRIVATE'))
                    request = SimpleNamespace(path='/primaries/PRIVATE/api/people/name', command='POST', response_code=409)
                    d.begin(request)
                    d.response(request, dict(error='PRIVATE',current={'name':'PRIVATE'}),409)
                    d.end(request)
                    request.path='/api/catalog'
                    d.response(request,dict(assets=[dict(id='a'*32, audio_match_reason='no_same_day',
                        relative_path='PRIVATE.mov', name='PRIVATE', transcript='PRIVATE',
                        timecode_audio=dict(kind='embedded',clock=1234))]),200)
                finally:
                    d.close()
            path=runtime/'diagnostics-history.json'
            self.assertNotIn('PRIVATE',path.read_text())
            data=json.loads(path.read_text())
            data[-1]['edits'][0]['category']='PRIVATE'
            data[-1]['audio']['examples'][0]['asset']='PRIVATE'
            data[-1]['extra']='PRIVATE'
            path.write_text(json.dumps(data))
            d=Diagnostics()
            d.start_history(runtime)
            d.close()
            self.assertEqual([s['progress']['library_ready'] for s in d.sessions],[2,3,4])
            self.assertNotIn('PRIVATE',json.dumps(d.sessions))
            self.assertEqual(d.sessions[0]['edits'][0]['issue'],'revision_conflict')
            self.assertEqual(d.sessions[0]['failures'][0]['issue'],'file_limit')
            self.assertEqual(d.sessions[0]['audio']['examples'][0]['reason'],'no_same_day')
            self.assertEqual(d.sessions[-1]['audio']['examples'],[])

    def test_timecode_bounded_prioritized_examples(self):
        assets = [dict(id=f'{i:032x}',relative_path='PRIVATE.mov',audio_match_reason='PRIVATE')
                  for i in range(10000)]
        assets += [dict(id='PRIVATE',original_asset_id='b'*32, audio_match_reason='clock_conflict',
                        timecode_audio=dict(kind='ltc',clock=1234,day='PRIVATE'))]
        report=audio_summary(assets)
        self.assertEqual(report['reasons'],dict(no_clock=10000,clock_conflict=1))
        self.assertEqual(report['examples'][0]['asset'],'b'*12)
        self.assertEqual(len(report['examples']),32)
        self.assertEqual(report['omitted'],9969)
        self.assertNotIn('PRIVATE',json.dumps(report))

    def test_corrupt_history_and_disk_full_do_not_block_live_requests(self):
        with TemporaryDirectory() as temp:
            runtime = Path(temp)
            path = runtime/'diagnostics-history.json'
            path.write_text('{"PRIVATE"')
            d = Diagnostics()
            event = threading.Event()
            release = threading.Event()
            def blocked(*args):
                event.set()
                release.wait(3)
                raise OSError('disk full')
            with patch('ditnotes.diagnostics.atomic_json',blocked):
                d.start_history(runtime)
                try:
                    d.observe(dict(pending=17))
                    self.assertTrue(event.wait(2))
                    self.assertTrue(d.lock.acquire(timeout=.1))
                    d.lock.release()
                    self.assertEqual(d.sessions,[])
                finally:
                    release.set()
                    d.close()
                self.assertTrue(d.write_failed)
                self.assertFalse(d.writer.is_alive())

    def test_duplicate_outcome_survives_refresh_and_restart_without_media_paths(self):
        with TemporaryDirectory() as temp:
            runtime = Path(temp)
            d = Diagnostics()
            d.start_history(runtime)
            server = SimpleNamespace(project=runtime, tool_root=runtime, metadata=None, shoot_library=None)
            request = SimpleNamespace(path='/api/duplicates', command='POST', response_code=409)
            try:
                d.begin(request)
                d.response(request, dict(error='PRIVATE', selected_count=2, removed=1,
                                        freed_bytes=72, cleanup_issue='storage', path='PRIVATE'),409)
                d.end(request)
                d.response(SimpleNamespace(path='/api/duplicates', command='GET'),
                           dict(groups=[], checking=0, unresolved=0), 200)
                rows = d.export(server)['duplicate_cleanup']
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['issue'], 'storage')
                self.assertEqual((rows[0]['selected_count'],rows[0]['removed'],rows[0]['freed_bytes']), (2,1,72))
            finally:
                d.close()
            again = Diagnostics()
            again.start_history(runtime)
            try:
                self.assertEqual(again.sessions[-1]['cleanup'], rows)
                self.assertNotIn('PRIVATE', json.dumps(again.sessions))
            finally:
                again.close()
