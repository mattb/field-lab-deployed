"""Bounded, allowlisted local support report. Never collect request bodies or paths."""
from collections import Counter, defaultdict, deque
from itertools import zip_longest
from datetime import datetime, timezone
import json
import stat
from .atomic import atomic_json
import os
import re
import resource
import platform
import shutil
import threading
import time
from urllib.parse import parse_qs, urlsplit


CLIP_REASONS = ('missing', 'path', 'duplicate', 'owner', 'edited', 'ambiguous', 'offline', 'metadata', 'alias', 'import')


METADATA_OPTIONS = {
    'step': ('schema', 'metadata_read', 'ownership', 'manifest', 'marker_read', 'transcript_read',
             'conflict', 'markers', 'transcript', 'write', 'transcript_verify', 'metadata_verify',
             'marker_verify', 'membership_read', 'membership_write', 'membership_verify'),
    'field': ('FieldLabProjectId', 'FieldLabAssetId', 'FieldLabTags', 'FieldLabTagIds',
              'FieldLabPersonIds', 'FieldLabNotes', 'FieldLabVisiblePeople', 'FieldLabSpeakers',
              'FieldLabManifest', 'marker', 'transcript'),
    'reason': ('unavailable', 'missing', 'invalid', 'edited', 'mismatch', 'failed'),
}
BIN_REASONS = ('missing', 'unexpected', 'unavailable')


def _counts(values, keys):
    if not isinstance(values, dict):
        return {}
    return {key: values[key] for key in keys if type(values.get(key)) is int and 0 <= values[key] < 2**53}


def _clip_sample(row):
    asset = row.get('asset_id')
    if isinstance(asset, str) and re.fullmatch(r'(?:[a-f0-9]{32}::)?(?:[a-f0-9]{32}|[a-f0-9]{12})', asset):
        return {'asset_id': asset.split('::')[-1][:12]}
    return {}


def metadata_issues(values, *, history=False):
    """Keep exact failure tallies. Never send host errors, metadata values or clip names."""
    if history and isinstance(values, dict):
        result = {key+'s': _counts(values.get(key+'s'), allowed) for key, allowed in METADATA_OPTIONS.items()}
        rows = values.get('examples')
    else:
        result = {key+'s': Counter() for key in METADATA_OPTIONS}
        rows = values
    if not isinstance(rows, list):
        return {}
    examples = []
    for row in rows:
        if not isinstance(row, dict) or row.get('step') not in METADATA_OPTIONS['step']:
            continue
        issue = {k: row[k] for k, allowed in METADATA_OPTIONS.items() if row.get(k) in allowed}
        if not history:
            for k, value in issue.items():
                result[k+'s'][value] += 1
        if len(examples) < (4 if history else 24):
            examples.append(dict(issue, **_clip_sample(row)))
    result = {key: dict(counts) for key, counts in result.items() if counts}
    if examples:
        result['examples'] = examples
    return result


def transcript_counts(values):
    return _counts(values, ('absent', 'imported', 'verified', 'edited', 'unreadable', 'import', 'verify', 'missing'))


def search_repair_counts(values):
    return _counts(values, ('attempted', 'refreshed', 'failed', 'tag_before', 'person_before'))


def bin_membership(values, *, history=False):
    """Count assignments independently for Tags and People. Bin names can identify subjects."""
    result = {}
    if not isinstance(values, dict):
        return result
    for kind in ('tag', 'person'):
        group = values.get(kind)
        counts = _counts(group, ('expected', 'matched', *BIN_REASONS))
        if not counts:
            continue
        rows = group.get('examples')
        if isinstance(rows, list):
            for row in rows[:4 if history else 24]:
                if not isinstance(row, dict) or row.get('reason') not in BIN_REASONS:
                    continue
                issue = dict(reason=row['reason'], **_clip_sample(row))
                key = row.get('id')
                if isinstance(key, str) and re.fullmatch(r'(?:(?:tag_|human_)[a-f0-9]{32}|[a-f0-9]{12})', key):
                    issue['id'] = key.split('_')[-1][:12]
                counts.setdefault('examples', []).append(issue)
        result[kind] = counts
    return result


def clip_issues(values):
    """Export aggregate reasons and a short sample of opaque IDs. No paths or clip names."""
    if not isinstance(values, dict):
        return {}
    raw = values.get('counts')
    counts = {key: raw[key] for key in CLIP_REASONS
              if isinstance(raw, dict) and type(raw.get(key)) is int and 0 < raw[key] < 2**53}
    issues = []
    rows = values.get('issues')
    if isinstance(rows, list):
        for row in rows[:24]:
            if not isinstance(row, dict) or row.get('reason') not in CLIP_REASONS:
                continue
            issues.append(dict(reason=row['reason'], **_clip_sample(row)))
    return {k: v for k, v in (('counts', counts), ('issues', issues)) if v}


def identity_summary(values):
    """Keep the two Premiere GUIDs, never project paths, operation IDs or media names."""
    if not isinstance(values, dict):
        return {}
    result = clip_issues(values)
    for key in ('expected', 'observed'):
        value = values.get(key)
        if key in values and value is None:
            result[key] = None
        elif isinstance(value, str):
            guid = value[1:-1] if value.startswith('{') and value.endswith('}') else value
            if re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}', guid):
                result[key] = value
    for key in ('path_matches', 'confirmable'):
        if type(values.get(key)) is bool:
            result[key] = values[key]
    for key in ('matched', 'total', 'retries'):
        if type(values.get(key)) is int and 0 <= values[key] < 2**53:
            result[key] = values[key]
    if values.get('decision') in ('first', 'match', 'format', 'continuity', 'waiting',
                                  'mismatch', 'ambiguous', 'confirmed', 'changed'):
        result['decision'] = values['decision']
    version = values.get('host_version')
    if isinstance(version, str) and re.fullmatch(r'[0-9]{1,5}(?:[.][0-9]{1,5}){1,3}', version):
        result['host_version'] = version
    return result


def panel_activity(project):
    """The last Premiere phase survives a host crash."""
    from .server import _open_file
    try:
        with _open_file(project, '_DIT_NOTES/editorial/bridge/activity.json') as stream:
            row = json.loads(stream.read(4096))
    except (OSError, ValueError, RecursionError):
        return None
    stages = ('project', 'identity', 'inventory', 'imports', 'metadata', 'tags', 'takes',
              'save', 'relink', 'reveal', 'selects', 'receipt', 'finished')
    if not isinstance(row, dict) or row.get('stage') not in stages:
        return None
    result = {'stage': row['stage']}
    for key in ('completed', 'total', 'revision', 'at_ms'):
        if type(row.get(key)) is int and 0 <= row[key] < 2**53:
            result[key] = row[key]
    if isinstance(row.get('build'), str) and re.fullmatch(r'main-[a-f0-9]{12}', row['build']):
        result['build'] = row['build']
    if identity := identity_summary(row.get('identity')):
        result['identity'] = identity
    return result


def problem(message):
    if not message:
        return None
    text = str(message).lower()
    for fragment, code in PROBLEMS:
        if fragment in text:
            return code
    return 'other'


PROBLEMS = (
        ('the paired project was replaced by a different premiere project', 'premiere_identity_mismatch'),
        ('requires locked access', 'premiere_requires_locked_access'),
        ('unable to open database file', 'database_open_failed'),
        ('database is locked', 'database_busy'), ('database table is locked', 'database_busy'),
        ('too many open files', 'file_limit'), ('readonly database', 'database_read_only'),
        ('disk i/o error', 'disk_io'), ('database disk image is malformed', 'database_integrity'),
        ('no space left', 'disk_full'), ('database or disk is full', 'disk_full'),
        ('permission denied', 'permission_denied'), ('operation not permitted', 'permission_denied'),
        ('asset duration is not ready', 'duration_pending'), ('timed out', 'timeout'))


def resources():
    try:
        count = len(os.listdir('/dev/fd'))
    except OSError:
        count = None
    return dict(open_files_estimate=count, file_limit=resource.getrlimit(resource.RLIMIT_NOFILE)[0],
                threads=threading.active_count())


def osmo_summary(values):
    if not isinstance(values,dict):
        return {}
    return {k:values[k] for k,t in (('pending',int),('failed',int),('low_space',bool),('rendering',bool))
            if type(values.get(k)) is t}


def preview_summary(value):
    """Keep timing evidence without exposing clip names, source paths or exceptions."""
    if not isinstance(value, dict):
        return {}
    result = {key: value[key] for key in ('initial', 'observed', 'start', 'requested', 'attempts')
              if type(value.get(key)) in (int, float) and -1e9 < value[key] < 1e9}
    if isinstance(value.get('accepted'), bool):
        result['accepted'] = value['accepted']
    return result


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
        ('state', status.get('state'), ('ready','unpaired','queued','saved','cancelled','unchanged','applied','error','conflict')),
        ('operation', first.get('operation_kind'), ('command','snapshot','relink')),
        ('failure_step', 'create_bin' if 'at ensureBin' in str(failure) else None, ('create_bin',))):
        if value in allowed:
            result[key] = value
    journal = status.get('journal')
    if isinstance(journal,dict) and 'osmo' in journal:
        result['osmo'] = osmo_summary(journal.get('osmo'))
    if identity := identity_summary(receipt.get('identity')):
        result['identity'] = identity
    snapshot = status.get('snapshot_summary')
    if not snapshot or receipt.get('status') == 'conflict':
        snapshot = receipt.get('readback')
    if isinstance(snapshot, dict):
        if issues := metadata_issues(snapshot.get('metadata_issues')):
            result['metadata_issues'] = issues
        if bins := bin_membership(snapshot.get('bin_membership')):
            result['bin_membership'] = bins
        if counts := transcript_counts(snapshot.get('transcript_counts')):
            result['transcript_counts'] = counts
        if repair := search_repair_counts(snapshot.get('search_repair')):
            result['search_repair'] = repair
        for key in ('imported_assets', 'skipped_bins', 'membership_only'):
            if isinstance(snapshot.get(key), list):
                result[key + '_count'] = len(snapshot[key])
        for key in ('skipped_assets', 'skipped_aliases'):
            rows = snapshot.get(key)
            if isinstance(rows, list) and rows:
                counts = Counter(row['reason'] for row in rows
                                 if isinstance(row, dict) and row.get('reason') in CLIP_REASONS)
                if counts:
                    result[key] = clip_issues(dict(counts=counts, issues=rows))
    if preview := preview_summary(receipt.get('preview')):
        result['preview'] = preview
    build = receipt.get('plugin_build')
    if isinstance(build,dict):
        result['plugin_build'] = {k:v for k,v in build.items() if k in ('native','main','commands','plugin_version')
                                  and isinstance(v,str) and re.fullmatch(r'(?:(?:native|main|commands)-[a-f0-9]{6,32}|[0-9]+[.][0-9]+[.][0-9]+)',v)}
    return result


MATCH_REASONS = ('pending', 'no_clock', 'clock_conflict', 'manual', 'linked', 'excluded',
                 'no_same_day', 'rate_mismatch', 'no_overlap', 'duration_pending', 'unmatched',
                 'checking_audio', 'possible_match')
CLOCKS = ('ltc','embedded','wave','none')
MATCH_METHODS = ('ltc','embedded','ltc_recovery','embedded_recovery','rate_recovery','day_recovery','manual','unknown')
ALIGNMENTS = ('manual','verified','unverified','unchecked','inconclusive','unavailable','drift')
ISSUES = tuple(code for _,code in PROBLEMS) + ('drive_offline','revision_conflict','connection_dropped','other')


def _measurements(row, *keys):
    return {k:row[k] for k in keys if type(row.get(k)) in (int,float) and -1e6 <= row[k] <= 1e6}


def _pair_result(link):
    alignment = link.get('alignment')
    alignment = alignment if isinstance(alignment,dict) else {}
    method = link.get('match_method')
    status = alignment.get('status')
    if link.get('manual') or method == 'manual':
        return 'manual','manual'
    if status in ('offset','confirmed'):
        status = 'verified' if alignment.get('verified') is True else 'unverified'
    elif status not in ('inconclusive','unavailable','drift'):
        status = 'unchecked'
    return method if method in MATCH_METHODS else 'unknown', status


def _audio_example(identity, reason, kind, tc, links, candidates):
    # Export differences between clocks, never the recording date or time of day.
    row = dict(asset=identity, reason=reason, clock=kind, links=len(links), candidates=len(candidates))
    row.update(_measurements(tc,'rate'))
    row.update(_counts(tc,('ltc_windows','ltc_agree')))
    embedded = tc.get('embedded')
    if isinstance(embedded,dict):
        if _measurements(embedded,'rate'):
            row['embedded_rate'] = embedded['rate']
        if _measurements(tc,'clock') and _measurements(embedded,'clock'):
            row['embedded_delta_seconds'] = round(embedded['clock']-tc['clock'],6)
    observations = tc.get('ltc_observations')
    if isinstance(observations,list):
        clocks = [obs['clock'] for obs in observations[:15] if isinstance(obs,dict) and _measurements(obs,'clock')]
        if clocks:
            row['ltc_spread_seconds'] = round(max(clocks)-min(clocks),6)
    pairs = []
    for candidate, group in ((True,candidates),(False,links)):
        # Reserve evidence for published links on partially matched takes.
        limit = 2 if candidate and links else 4-len(pairs)
        for link in group[:limit]:
            if not isinstance(link,dict):
                continue
            method, verdict = _pair_result(link)
            pair = dict(_clip_sample(link), method=method, alignment=verdict, candidate=candidate)
            pair.update(_measurements(link,'offset_seconds','clock_offset_seconds'))
            evidence = link.get('alignment')
            if isinstance(evidence,dict):
                if evidence.get('applied') is True:
                    pair['applied'] = True
                if evidence.get('alternate'):
                    pair['alternate_clock'] = True
                if evidence.get('method') == 'wide':
                    pair['waveform'] = 'wide'
                if evidence.get('status') in ('offset','confirmed','inconclusive','drift','unavailable'):
                    pair['status'] = evidence['status']
                pair.update(_counts(evidence,('matches','checks')))
                pair.update(_measurements(evidence,'correction_seconds','drift_seconds','envelope_score'))
            pairs.append(pair)
    if pairs:
        row['pairs'] = pairs
    return row


def audio_summary(assets):
    """Bound sample size regardless of project size. Prefer conflicts and unmatched clocks."""
    reasons = Counter()
    samples = defaultdict(list)
    video_results = defaultdict(Counter)
    methods, outcomes, possible = Counter(), Counter(), Counter()
    from .audio_timecode import DECODER
    summary = dict(decoder=DECODER, videos_with_ltc=0, embedded=0, wav_clocks=0, linked_videos=0, links=0,
                   transcripts=0, no_speech=0, pending=0)
    for asset in assets:
        if not isinstance(asset,dict):
            continue
        tc = asset.get('timecode_audio')
        tc = tc if isinstance(tc,dict) else {}
        kind = tc.get('kind')
        links = asset.get('synced_audio')
        links = links if isinstance(links,list) else []
        count = len(links)
        candidates = asset.get('audio_candidates')
        candidates = candidates if isinstance(candidates,list) else []
        for link in links:
            if isinstance(link,dict):
                method, verdict = _pair_result(link)
                methods[method] += 1
                outcomes[verdict] += 1
        for link in candidates:
            if isinstance(link,dict):
                possible[_pair_result(link)[1]] += 1
        pending = bool(asset.get('audio_check_pending'))
        summary['videos_with_ltc'] += kind == 'ltc'
        summary['embedded'] += kind == 'embedded'
        summary['wav_clocks'] += kind == 'wave'
        summary['linked_videos'] += count > 0
        summary['links'] += count
        summary['transcripts'] += bool(asset.get('transcript'))
        summary['no_speech'] += asset.get('transcript_state') == 'no_speech'
        summary['pending'] += pending
        reason = asset.get('audio_match_reason')
        if pending:
            reason = 'pending'
        elif reason not in MATCH_REASONS:
            if tc.get('clock_conflict'):
                reason = 'clock_conflict'
            elif count:
                reason = 'linked'
            elif not tc:
                if not str(asset.get('relative_path','')).lower().endswith(('.mp4','.mov','.wave','.wav')):
                    continue
                reason = 'no_clock'
            elif kind == 'wave':
                continue  # A recorder can serve several videos. No outgoing links are expected.
            else:
                reason = 'unmatched' if asset.get('duration') else 'duration_pending'
        reasons[reason] += 1
        clock = kind if kind in CLOCKS else 'none'
        if (clock != 'wave' and asset.get('kind') != 'audio'
                and not str(asset.get('relative_path','')).lower().endswith(('.wave','.wav'))):
            video_results[clock][reason] += 1
        priority = 2 if reason in ('linked','manual') else 1 if reason in ('pending','no_clock') else 0
        bucket = samples[priority,clock,reason]
        identity = asset.get('original_asset_id') or asset.get('id')
        if len(bucket) < 32 and isinstance(identity,str) and re.fullmatch('[a-f0-9]{32}',identity):
            bucket.append((identity[:12],reason,clock,tc,links,candidates))
    # Round robin across outcomes so a large early card cannot hide a different failure.
    groups = [samples[key] for key in sorted(samples)]
    examples = [item for batch in zip_longest(*groups) for item in batch if item][:32]
    rows = [_audio_example(*item) for item in examples]
    return dict(summary, reasons=dict(reasons), examples=rows, omitted=sum(reasons.values())-len(rows),
                video_results=dict(video_results), link_methods=dict(methods),
                alignment=dict(outcomes), candidate_alignment=dict(possible))


CLEANUP_ISSUES = ('busy', 'database', 'storage', 'selection', 'mismatch', 'review', 'project', 'session')


# The navigation response supplies the name directory as well as folders.
PEOPLE_ACTIONS = ('assign','unassign','name','combine','combine-many','detach','note','undo',
                  'review','reject','merge','split')
PEOPLE_CATEGORIES = ('people','browse','people/clip','people/details','people/matches','people/summary') + tuple(
    'people/' + action for action in PEOPLE_ACTIONS)


def prior_session(data):
    # Rebuild from allowed fields even on reload. Never forward arbitrary disk content.
    def clean(row, numbers, options):
        result = {k:row[k] for k in numbers if type(row.get(k)) in (int,bool)}
        for key, values in options.items():
            if row.get(key) in values:
                result[key] = row[key]
        return result
    result = clean(data, ('started','at'), {})
    result['cleanup'] = [clean(row, ('at','status','milliseconds','selected_count','removed','freed_bytes'),
                               {'issue':CLEANUP_ISSUES}) for row in data.get('cleanup', [])[-8:]]
    result['failures'] = [clean(f, ('at','sqlite_code','line','open_files_estimate','file_limit','threads'),
        {'issue':ISSUES,'component':('metadata','indexer','premiere','http')}) for f in data['failures'][-8:]]
    result['edits'] = [clean(e, ('at','status','milliseconds'), {'issue':ISSUES,
        'category':PEOPLE_CATEGORIES + ('metadata','asset-tags','tags/manage','annotation')}) for e in data['edits'][-8:]]
    result['people_timings'] = [clean(row, ('at','status','milliseconds','result_ready_ms'),
        {'category':PEOPLE_CATEGORIES, 'issue':ISSUES}) for row in data.get('people_timings', [])[-8:]]
    result['premiere'] = clean(data['premiere'], ('at','desired_revision','applied_revision','saved_revision','paired',
                               'imported_assets_count','skipped_bins_count'),
                               {'issue':ISSUES,'last_receipt_issue':ISSUES,'failure_step':('create_bin',)})
    result['premiere'].update(_counts(data['premiere'], ('membership_only_count',)))
    if preview := preview_summary(data['premiere'].get('preview')):
        result['premiere']['preview'] = preview
    if issues := metadata_issues(data['premiere'].get('metadata_issues'), history=True):
        result['premiere']['metadata_issues'] = issues
    if bins := bin_membership(data['premiere'].get('bin_membership'), history=True):
        result['premiere']['bin_membership'] = bins
    if counts := transcript_counts(data['premiere'].get('transcript_counts')):
        result['premiere']['transcript_counts'] = counts
    if repair := search_repair_counts(data['premiere'].get('search_repair')):
        result['premiere']['search_repair'] = repair
    if identity := identity_summary(data['premiere'].get('identity')):
        result['premiere']['identity'] = identity
    for key in ('skipped_assets', 'skipped_aliases'):
        if summary := clip_issues(data['premiere'].get(key)):
            result['premiere'][key] = summary
    if 'osmo' in data['premiere']:
        result['premiere']['osmo'] = osmo_summary(data['premiere']['osmo'])
    result['progress'] = clean(data['progress'], ('at','pending','errors','library_total','library_ready',
                               'library_failed','queue_unavailable'), {'issue':ISSUES})
    result['audio'] = clean(data['audio'], ('at','videos_with_ltc','embedded','wav_clocks','linked_videos','pending'), {'decoder':('libltc','builtin')})
    result['audio']['reasons'] = clean(data['audio'].get('reasons',{}), MATCH_REASONS, {})
    for key, labels in (('link_methods',MATCH_METHODS),('alignment',ALIGNMENTS),('candidate_alignment',ALIGNMENTS)):
        result['audio'][key] = _counts(data['audio'].get(key), labels)
    videos = data['audio'].get('video_results')
    if isinstance(videos,dict):
        result['audio']['video_results'] = {kind:_counts(videos[kind], MATCH_REASONS) for kind in CLOCKS if kind in videos}
    examples = []
    for row in data['audio'].get('examples',[])[:8]:
        identifier = row.get('asset')
        if isinstance(identifier,str) and re.fullmatch('[a-f0-9]{12}', identifier):
            examples.append(dict(asset=identifier, **clean(row, ('links',),
                {'reason':MATCH_REASONS,'clock':CLOCKS})))
    result['audio']['examples'] = examples
    return result


class Diagnostics:
    def __init__(self):
        self.lock = threading.Lock()
        self.samples = deque(maxlen=512)
        self.active = {}
        self.progress = deque(maxlen=30)
        self.events = deque(maxlen=80)
        self.edits = deque(maxlen=20)
        self.people_timings = deque(maxlen=48)
        self.premiere = None
        self.duplicates = None
        self.cleanup = deque(maxlen=8)
        self.audio = None
        self.failures = deque(maxlen=20)
        self.last_change = None
        self.previous = None
        self.started = time.monotonic()

        self.started_at = int(time.time())
        self.sessions = []
        self.writer = None
        self.dirty = threading.Event()
        self.stop = threading.Event()
        self.write_failed = False

    def start_history(self, runtime):
        # Only deployed services have a runtime folder. Never create one on the media volume.
        try:
            if not runtime.is_dir():
                return
        except OSError:
            self.write_failed = True
            return
        self.path = runtime/'diagnostics-history.json'
        try:
            info = self.path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_size <= 65536:
                self.sessions = [prior_session(row) for row in json.loads(self.path.read_bytes())[-3:]]
        except (OSError,ValueError,IndexError,KeyError,AttributeError,TypeError,RecursionError):
            pass
        self.writer = threading.Thread(target=self._write_history, name='support-history', daemon=True)
        try:
            self.writer.start()
        except RuntimeError:
            self.write_failed = True
            self.writer = None

    def _write_history(self):
        while self.dirty.wait():
            final = self.stop.is_set()
            self.dirty.clear()
            with self.lock:
                summary = dict(started=self.started_at, at=int(time.time()), failures=list(self.failures),
                               edits=list(self.edits), people_timings=list(self.people_timings),
                               cleanup=list(self.cleanup), premiere=self.premiere or {}, audio=self.audio or {},
                               progress=self.progress[-1] if self.progress else {})
            try:
                atomic_json(self.path, self.sessions + [prior_session(summary)])
                self.write_failed = False
            except (OSError, ValueError):
                self.write_failed = True
            if final:
                return
            self.stop.wait(5)

    def close(self):
        if self.writer:
            self.stop.set()
            self.dirty.set()
            self.writer.join(timeout=2)

    def begin(self, request):
        url = urlsplit(request.path)
        parts = url.path.split('/')
        if parts[1:2] == ['primaries']:
            parts = parts[2:]
        category = parts[1] if len(parts) > 1 else ''
        if category == 'api' and len(parts) > 2:
            category = parts[2]
        if category not in ('media','notes','annotations-state','annotation','asset-tags',
                            'catalog','browse','shoot','people','premiere','status','search-vectors','duplicates','metadata'):
            category = 'other'
        if parts[1:] == ['api','tags','manage']:
            category = 'tags/manage'
        if category == 'media':
            if url.query == 'osmo=proxy':
                category = 'media/lrf'
            elif url.query.startswith('listen='):
                category = 'media/clean'
        with self.lock:
            if category == 'people' and parts[3:4] and parts[3] in PEOPLE_ACTIONS:
                category += '/' + parts[3]
                if category == 'people/review':
                    query = parse_qs(url.query)
                    if 'content_id' in query:
                        category = 'people/clip'
                    elif 'person_id' in query:
                        category = 'people/matches' if query.get('matches') == ['1'] else 'people/details'
                    elif query.get('summary') == ['1']:
                        category = 'people/summary'
            request.people_result_ready = None
            self.active[id(request)] = (request.command, category, time.monotonic())

    def response(self, request, value, code):
        if not isinstance(value,dict):
            return
        path = urlsplit(request.path).path
        if '/api/people/' in path or path.endswith('/api/browse'):
            # Called before JSON encoding and socket writes. Compare with the
            # complete request duration to distinguish server work from delivery.
            request.people_result_ready = time.monotonic()
        if path in ('/api/inventory','/api/catalog','/api/shoot/catalog') and code == 200 and 'assets' in value:
            summary = audio_summary(value['assets'] or [])
            with self.lock:
                if not self.audio or any(self.audio.get(k) != v for k,v in summary.items()):
                    self.dirty.set()
                self.audio = dict(summary, at=int(time.time()))
        if path == '/api/premiere/status' and code == 200:
            with self.lock:
                summary = premiere_summary(value)
                if not self.premiere or any(self.premiere.get(k) != v for k,v in summary.items() if k != 'at'):
                    self.dirty.set()
                self.premiere = summary
        if path == '/api/duplicates' and getattr(request, 'command', None) == 'POST':
            entry = dict(at=int(time.time()), status=code)
            for key in ('selected_count','removed','freed_bytes'):
                if type(value.get(key)) is int:
                    entry[key] = value[key]
            if value.get('cleanup_issue') in CLEANUP_ISSUES:
                entry['issue'] = value['cleanup_issue']
            with self.lock:
                if id(request) in self.active:
                    entry['milliseconds'] = round(1000*(time.monotonic()-self.active[id(request)][2]))
                self.cleanup.append(entry)
                self.dirty.set()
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
            self.dirty.set()

    def end(self, request):
        with self.lock:
            method, category, start = self.active.pop(id(request))
            self.samples.append((method, category, getattr(request, 'response_code', 0),
                                 round(1000 * (time.monotonic() - start))))
            _, _, code, ms = self.samples[-1]
            if category in PEOPLE_CATEGORIES:
                row = dict(at=int(time.time()), category=category, status=code, milliseconds=ms)
                if request.people_result_ready is not None:
                    row['result_ready_ms'] = round(1000 * (request.people_result_ready - start))
                issue = getattr(request,'support_issue',None)
                if issue in ISSUES:
                    row['issue'] = issue
                self.people_timings.append(row)
                if issue or code >= 400 or ms >= 5000:
                    self.dirty.set()
            if category == 'shoot' and code == 404:
                return
            if method == 'POST' or code >= 400 or not code or ms >= 5000:
                self.events.append(dict(at=int(time.time()), category=category, method=method,
                                        status=code, milliseconds=ms, issue=getattr(request,'support_issue',None)))
                if method == 'POST' and category.split('/')[0] in ('people','asset-tags','tags','annotation','metadata'):
                    self.edits.append(self.events[-1])
                    self.dirty.set()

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
                if self.previous is None or self.previous[:3] != signature[:3] or self.previous[-1] != signature[-1]:
                    self.dirty.set()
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
            people_timings = list(self.people_timings)
            audio = self.audio
            duplicates = self.duplicates
            cleanup = list(self.cleanup)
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
        report.update(schema=2, previous_sessions=self.sessions, history_write_failed=self.write_failed, resources=resources(), recent_edits=edits, people_timings=people_timings, failures=failures,
                      duplicates=duplicates, duplicate_cleanup=cleanup, audio=audio, events=events, last_observed_change_at=changed,
                      workers={key:thread.is_alive() for key,thread in getattr(server,'support_threads',{}).items()})
        published = getattr(getattr(worker,'bridge',None),'support_snapshot',None)
        report['premiere'] = max((p for p in (published,premiere) if p),key=lambda p:p['at'], default=None)
        report['premiere_worker'] = {'running': bool(worker and worker.thread and worker.thread.is_alive()),
                                     'error_present': bool(worker and worker.error),
                                     'issue': problem(worker.error if worker else None),
                                     'last_checked_at': getattr(worker,'last_checked_at',None)}
        repairs = getattr(getattr(worker, 'bridge', None), 'timing_repairs', None)
        if repairs:
            report['premiere_worker']['timing_repairs'] = repairs
        report['premiere_panel_activity'] = panel_activity(server.project)
        from .premiere_search_diagnostics import collect
        report["premiere_search"] = collect(server.project)
        if getattr(worker, 'search', None):
            report["premiere_search"]["monitor"] = worker.search.diagnostics()
        previews = getattr(worker,'osmo_previews',None)
        if previews:
            report['premiere_worker']['osmo'] = osmo_summary(getattr(previews,'status',None))
        if getattr(server.metadata,'thread',None):
            report['workers']['metadata'] = server.metadata.thread.is_alive()
        report['metadata_issue'] = problem(getattr(server.metadata,'error',None))
        report['metadata_index_error'] = bool(getattr(server.metadata, 'error', None))
        report['request_columns'] = ['method', 'category', 'status', 'milliseconds']
        report['active_columns'] = ['method', 'category', 'elapsed_seconds']
        if server.shoot_library:
            report['cache_errors'] = len(server.shoot_library.errors)
        return report
