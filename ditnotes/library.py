"""Content-addressed local footage library. Originals remain untouched."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import quote
import uuid
import time
import math
import subprocess

from .scratch import scratch_directory
from .transcript_health import routing_key, valid_transcripts
from .osmo import source_profile, analysis_source, inventory_source
from . import audio_timecode
from .audio_timecode import link_audio, probe_evidence, clock_current, set_clock, EXTENSIONS as CLOCK_MEDIA

NOTES='_DIT_NOTES'
MEDIA_EXTENSIONS={'.osv','.mp4','.mov','.m4v','.mxf','.mts','.m2ts','.mkv','.avi','.webm','.3gp','.wav','.wave','.flac','.aif','.aiff','.mp3','.m4a','.ogg','.opus','.aac','.caf','.wma','.mka'}
ROOT=Path(__file__).resolve().parents[1]


from .atomic import atomic_json as _save, fsync_dir, fsync_tree


def _read(path,default):
    return json.loads(Path(path).read_text()) if Path(path).is_file() else default


def _sha(path):
    with Path(path).open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


def _stat(path):
    info=Path(path).stat()
    return {'size':info.st_size,'mtime_ns':info.st_mtime_ns,'ctime_ns':info.st_ctime_ns,'inode':info.st_ino,'device':info.st_dev}


def infer_project(input_path):
    source=Path(input_path).absolute()
    initial=source if source.is_dir() else source.parent
    for folder in (initial,*initial.parents):
        if (folder/NOTES/'project.json').is_file():return folder.resolve()
    return initial.resolve()


def _safe_source(path,project):
    path=Path(path)
    try:relative=path.relative_to(project)
    except ValueError:return False
    if NOTES in relative.parts:return False
    current=project
    for part in relative.parts:
        current=current/part
        if current.is_symlink():return False
    return path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS


def discover(input_path,project):
    source=Path(input_path).absolute()
    if source.is_symlink():return []
    if source.is_file():return [source] if _safe_source(source,project) else []
    if not source.is_dir():raise ValueError('Input does not exist')
    files=[]
    for folder,dirs,names in os.walk(source,followlinks=False):
        dirs[:]=sorted(d for d in dirs if d!=NOTES and not (Path(folder)/d).is_symlink())
        for name in sorted(names):
            path=Path(folder)/name
            if _safe_source(path,project):files.append(path)
    return sorted(files)


def profile_id(models_root=None,options=None):
    models_root=Path(models_root or ROOT/'models')
    files=[ROOT/'ditnotes/audio_context.py',ROOT/'ditnotes/diarization.py',ROOT/'ditnotes/models.py',ROOT/'ditnotes/faces.py',ROOT/'ditnotes/face_models.py',ROOT/'ditnotes/engine.py',ROOT/'ditnotes/prompts/field-caption.txt',ROOT/'ditnotes/native/feature_select',ROOT/'ditnotes/native/feature_select.swift']
    evidence={str(p.relative_to(ROOT)):_sha(p) if p.is_file() else 'missing' for p in files}
    lock_path=ROOT/'deploy/assets.lock.json'
    if lock_path.is_file():
        # Managed generations are fully SHA-verified by bootstrap/doctor before
        # use. Pin the inference assets, not download timestamps, release paths,
        # browser runtime or search-only models. A UI update can reuse AI output.
        lock=_read(lock_path,{})
        # Python libraries and decoding can alter the same inference recipe even
        # when model weights and prompts are unchanged. Keep this conservative;
        # Node/browser/search asset versions remain outside the analysis key.
        requirements=ROOT/'requirements.lock.txt'
        evidence['runtime/requirements.lock.txt']=_sha(requirements) if requirements.is_file() else 'missing'
        for runtime in ('python','ffmpeg'):
            evidence['runtime/'+runtime]=lock.get(runtime,{}).get('sha256','missing')
        analysis_models={'parakeet','Qwen3.5-4B-4bit','diarization','speaker','faces'}
        for row in lock['model_files']:
            relative=Path(row['path'])
            if relative.parts[0] in analysis_models and 'README' not in relative.name.upper() and 'LICENSE' not in relative.name.upper():
                evidence['model/'+relative.as_posix()]={'sha256':row['sha256'],'bytes':row.get('bytes')}
        for name,value in lock.get('model_json',{}).items():
            if name=='model-lock.json' or Path(name).parts[0] in analysis_models:
                evidence['model-manifest/'+name]=value
    else:
        # Legacy standalone prototypes have no release asset lock. Preserve their
        # previous conservative invalidation rule; field installs use the branch
        # above and never depend on model mtimes.
        for name in ['parakeet','Qwen3.5-4B-4bit']:
            for p in sorted((models_root/name).glob('*')):
                if p.name in ['config.json','provenance.json','tokenizer_config.json','processor_config.json','preprocessor_config.json']:
                    evidence[name+'/'+p.name]=_sha(p)
                elif p.suffix=='.safetensors':
                    evidence[name+'/'+p.name]={'size':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns}
    # Numerically identical options and omitted defaults must share the same cache key.
    normalized={'interval':2,'max_frames':12,'timeout':300}
    normalized.update(options or {})
    if normalized.get('vision_width')==960:normalized.pop('vision_width')
    normalized={key:int(value) if isinstance(value,float) and value.is_integer() else value for key,value in normalized.items()}
    return hashlib.sha256(json.dumps({'schema':2 if lock_path.is_file() else 1,'files':evidence,'options':normalized},sort_keys=True).encode()).hexdigest()[:20]


@contextmanager
def _lock(notes, name='.process.lock'):
    notes.mkdir(exist_ok=True)
    with (notes/name).open('a+') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another process is updating this project')
        try:yield
        finally:fcntl.flock(handle,fcntl.LOCK_UN)


def _analysis_lock(notes):
    """Serialize AI and original-file mutations without blocking short inventory updates."""
    return _lock(notes, '.analysis.lock')


def _old_silence(complete, result):
    # A successful empty decode before libltc may have heard tone over speech.
    # Remember this in the result seal so even a lost inventory can reuse silence.
    return (not audio_timecode.recipe_current(complete.get('transcript_scan'))
            and Path(complete.get('source_relative', '')).suffix.lower() in CLOCK_MEDIA
            and bool(result.get('tracks'))
            and not any(s['text'].strip() for t in result['tracks'] for s in t['sentences']))


def _needs_deep_scan(notes, record):
    if not record.get('sha256') or not record.get('profile_id'):
        return False
    folder = notes/'.objects'/record['sha256']/record['profile_id']
    try:
        seal = _read(folder/'complete.json', {})
        return bool(seal and not audio_timecode.recipe_current(seal.get('transcript_scan'))
                    and _old_silence(seal, _read(folder/'result.json', {})))
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        return False  # Broken objects already fail ordinary validation.


def _valid_object(folder,sha,profile):
    folder=Path(folder)
    try:
        if folder.is_symlink():return False
        complete=_read(folder/'complete.json',{})
        if complete.get('content_id')!=sha or complete.get('profile_id')!=profile:return False
        manifest=complete.get('files')
        if not isinstance(manifest,dict) or 'result.json' not in manifest:return False
        for relative,spec in manifest.items():
            path=Path(relative)
            if path.is_absolute() or '..' in path.parts:return False
            # Finder may create/change this directory-view cache while a user
            # browses work/results. It is not an AI artifact or operator data.
            if path.name=='.DS_Store':continue
            target=folder/path
            if any((folder/Path(*path.parts[:i])).is_symlink() for i in range(1,len(path.parts)+1)):return False
            if not target.is_file() or target.stat().st_size!=spec['size'] or _sha(target)!=spec['sha256']:return False
        result=_read(folder/'result.json',{})
        if result.get('status')!='complete' or not valid_transcripts(result) or _old_silence(complete, result):return False
        referenced=[h['frame'] for h in result.get('highlights',[])]+[t[key] for t in result.get('tracks',[]) for key in ['json','text_file','srt'] if key in t]
        return all(p in manifest for p in referenced)
    except (ValueError,KeyError,OSError,TypeError,AttributeError,OverflowError):return False


def _seal(folder,sha,profile,relative,record):
    files={}
    for path in sorted(folder.rglob('*')):
        if path.is_symlink():raise ValueError('Generated output contains a symlink')
        if path.is_file() and path.name not in ('complete.json','.DS_Store'):
            files[path.relative_to(folder).as_posix()]={'size':path.stat().st_size,'sha256':_sha(path)}
    fsync_tree(folder)
    _save(folder/'complete.json',{'schema_version':2,'content_id':sha,'profile_id':profile,
          'transcript_scan':audio_timecode.DETECTOR_RECIPE,'files':files,'source_relative':relative,'source_record':record})
    fsync_dir(folder)


def _recover_read(path,default):
    try:
        value=_read(path,default)
        if not isinstance(value,dict):raise ValueError('Expected JSON object')
        if Path(path).name=='state.json' and not isinstance(value.get('paths'),dict):raise ValueError('Invalid paths')
        return value
    except (ValueError,TypeError):
        path=Path(path)
        if path.exists():
            quarantine=path.parent/'.quarantine';quarantine.mkdir(exist_ok=True)
            os.replace(path,quarantine/(path.name+'.'+uuid.uuid4().hex+'.corrupt'))
            fsync_dir(quarantine);fsync_dir(path.parent)
        return default


def _catalog(notes, identity, records, *, changed=None):
    # A checkpoint only changes a few rows. Avoid reopening every sealed result
    # on the external drive for every duration, hash and analysis publication.
    cached = {}
    if changed is not None:
        try:
            previous = _read(notes/'catalog.json', {})
            if previous.get('project', {}).get('id') == identity['id']:
                cached = {a['relative_path']: a for a in previous['assets'] if a.get('status') == 'ready'}
        except (ValueError, KeyError, TypeError):
            pass

    def asset(relative, record):
        old = cached.get(relative)
        if (old and relative not in changed and record['status'] == 'ready'
                and old['id'] == record['asset_id'] and old['content_id'] == record.get('sha256')
                and old['metadata'].get('profile_id') == record['profile_id']):
            return old
        try:
            return _asset(relative, record, notes)
        except (ValueError, KeyError, TypeError, AttributeError):
            if record['status'] != 'ready':
                raise
            # An interrupted or corrupt result must not hide unrelated media.
            return _asset(relative, dict(record, status='pending'), notes)

    catalog={'schema_version':1,'inventory_revision':uuid.uuid4().hex,'project':dict(identity,updated_at=datetime.now(timezone.utc).isoformat()),
             'assets':[asset(rel, r) for rel, r in sorted(records.items())]}
    from .duplicates import rank_copies
    rank_copies(catalog['assets'], identity.get('transfer_times', {}))
    link_audio(catalog['assets'], records)
    from .combined_transcript import add_combined_transcripts
    add_combined_transcripts(catalog['assets'], notes, changed=changed)
    _save(notes/'catalog.json',catalog)
    return catalog


def _failure_text(value,project):
    text=str(value).replace(str(project),'<project>').replace(str(ROOT),'<tool>')
    text=re.sub(r"(['\"])(/[^'\"]*)\1",'<external-path>',text)
    return re.sub(r"(?<![\w>])/(?:[^\s'\"<>]+)",'<external-path>',text)


def _remember_failure(state,record,relative,error,stage,project):
    failure={'id':uuid.uuid4().hex,'path':relative,'source_sha256':record.get('sha256'),
             'profile_id':record['profile_id'],'stage':_failure_text(getattr(error,'stage',stage),project),
             'error':_failure_text(error,project),'error_type':type(error).__name__,
             'time':datetime.now(timezone.utc).isoformat()}
    state.setdefault('failures',[]).append(failure);record['last_failure']=failure
    return failure


def _inventory_record(path, project, history, profile, moved, project_id):
    relative = path.relative_to(project).as_posix()
    stat = _stat(path)
    old = history.get(relative)
    birthtime = getattr(path.stat(), 'st_birthtime_ns', None)
    # macOS can assign the same mounted filesystem another device number.
    if old and all((old.get('stat') or {}).get(key) == stat[key]
                   for key in ('inode', 'size', 'mtime_ns', 'ctime_ns')):
        profile = source_profile(profile,old.get('timecode_audio'),path)
        record = dict(old, stat=stat)
        if path.suffix.lower() in CLOCK_MEDIA and not clock_current(old) and _needs_deep_scan(project/NOTES, old):
            record['deep_audio_retry'] = True
        if (old.get('status') == 'library_only' and old.get('sha256')
                and analysis_source(path) is None):
            return dict(record, profile_id=profile)
        if old.get('profile_id') != profile or old.get('status') != 'ready':
            record.update(profile_id=profile, status='pending', error=None)
        return record

    # Only a possible rename warrants reading media during discovery. A new
    # recording at a reused path must never inherit the previous clip's edits.
    candidates = moved.get((stat['device'], stat['inode']), [])
    if len(candidates) == 1:
        previous, candidate = candidates[0]
        if candidate.get('sha256'):
            same = candidate['sha256'] == _sha(path) and _stat(path) == stat
        else:
            previous_stat = candidate['stat']
            same = (candidate.get('birthtime_ns') == birthtime
                    and all(previous_stat[key] == stat[key] for key in ('size', 'mtime_ns')))
        if same:
            aliases = sorted(set(candidate.get('aliases', []) + [previous]))
            return dict(candidate, stat=stat, aliases=aliases, profile_id=source_profile(profile,candidate.get('timecode_audio'),path),
                        status='pending', error=None)
    # Before the first content hash there is no recovery manifest. Reconstruct
    # the same ID after loss of state.json, even on a different device number.
    key = json.dumps([project_id, relative, birthtime, stat['inode'], stat['ctime_ns'],
                      stat['mtime_ns'], stat['size']], separators=(',', ':'))
    return {'asset_id': uuid.uuid5(uuid.NAMESPACE_URL, key).hex, 'aliases': [], 'profile_id': profile,
            'status': 'pending', 'stat': stat, 'birthtime_ns': birthtime}


def _counts(records):
    return {'library_total': len(records),
            'library_ready': sum(r['status'] == 'ready' for r in records.values()),
            'library_failed': sum(r['status'] == 'error' for r in records.values())}


def _reconcile_locked(project, notes, identity, state, profile, scopes, *,
                      incremental=False, progress_event=None, receipt_files=None):
    records = state['paths']
    history = dict(records)
    for relative, old in records.items():
        if old.get('error') and not old.get('last_failure'):
            failure = _remember_failure(state, old, relative, RuntimeError(old['error']), 'previous_run', project)
            failure['migrated_legacy_error'] = True
    if not history:
        # Recover the original IDs if the last state publication was lost.
        for manifest in (notes/'.objects').glob('*/*/complete.json'):
            try:
                data = _read(manifest, {})
                if data.get('source_relative') and data.get('source_record'):
                    history.setdefault(data['source_relative'], data['source_record'])
            except (ValueError, OSError):
                continue
    scope_paths = {project/scope for scope in scopes}
    files = set()
    receipt_files = receipt_files or {}
    unexpected = {}
    incomplete = set()
    for index, scope in enumerate(sorted(scope_paths)):
        if progress_event:
            progress_event(dict(stage='discovery', current=str(scope.relative_to(project)),
                                completed=index, total=len(scope_paths), failed=0))
        if scope.exists():
            found = set(discover(scope, project))
            if scope in receipt_files:
                for path in found - receipt_files[scope][0]:
                    unexpected[path] = scope
            files.update(found)
    updated = {}
    moved = {}
    for relative, old in history.items():
        path = project/relative
        if incremental and not any(path.is_relative_to(scope) for scope in scope_paths):
            if relative in records:
                updated[relative] = old
        elif path not in files and not path.exists():
            stat = old.get('stat') or {}
            moved.setdefault((stat.get('device'), stat.get('inode')), []).append((relative, old))
    for path in sorted(files):
        relative = path.relative_to(project).as_posix()
        record = _inventory_record(path, project, history, profile, moved, identity['id'])
        if path in unexpected and not record.get('aliases') and not record.get('sha256'):
            # A verified card is not permission to index unrelated additions.
            # Follow recognized Finder moves, including within the same card.
            incomplete.add(unexpected[path])
            continue
        updated[relative] = record
    if receipt_files:
        accounted = set(files)
        for record in updated.values():
            accounted.update(project/name for name in record.get('aliases',[]))
        # Intentional cleanup of previously indexed material does not undo
        # transfer verification. Check only missing, not-yet-indexed clips.
        missing = {path:scope for scope, (expected, initial) in receipt_files.items() if initial
                   for path in expected - accounted
                   if history.get(path.relative_to(project).as_posix(),{}).get('status') not in ('ready','library_only')}
        if missing and (notes/'project.sqlite3').is_file():
            # Cleanup can retire a recopy before its card finishes indexing.
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect((notes/'project.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_redirects'").fetchone():
                    for (path,) in db.execute('SELECT relative_path FROM premiere_redirects'):
                        missing.pop(project/path, None)
        incomplete.update(missing.values())
    state['paths'] = updated
    if records != updated or not (notes/'catalog.json').is_file() or not incremental or not (notes/'state.json').exists():
        _save(notes/'state.json', state)
        _catalog(notes, identity, updated, changed=set() if incremental else None)
    if progress_event:
        progress_event(dict(stage='inventory', current=None, completed=0,
                            total=None, failed=0, **_counts(updated)))
    if not incremental:
        # An interrupted inference may already have published a complete object.
        # Verify the seal before treating it as complete, without rereading media.
        changed = False
        checked = {}
        next_report = 0
        for relative, record in updated.items():
            sha = record.get('sha256')
            if not sha:
                continue
            recipe = source_profile(profile,record.get('timecode_audio'),relative)
            key = (sha, recipe)
            target = notes/'.objects'/sha/recipe
            if key not in checked:
                if progress_event and time.monotonic() >= next_report:
                    progress_event(dict(stage='reconciling', current=relative))
                    next_report = time.monotonic() + 0.5
                checked[key] = _valid_object(target, sha, recipe)
                if checked[key]:
                    from .enrichment import register_result
                    register_result(project, identity, sha, _read(target/'result.json', {}), recipe)
            status = 'ready' if checked[key] else 'pending'
            if status == 'pending' and inventory_source(project, relative, updated) is None:
                status = 'library_only'
            if status != record['status']:
                record.update(status=status, error=None)
                changed = True
        if changed:
            _save(notes/'state.json', state)
            _catalog(notes, identity, updated)
    pending = [rel for rel, r in updated.items() if r['status'] not in ('ready', 'library_only')]
    return {'pending': pending, 'catalog': str(notes/'catalog.json'),
            'incomplete_scopes': sorted(str(scope) for scope in incomplete),
            'counts': {'files': len(updated), 'ready': _counts(updated)['library_ready'], 'pending': len(pending)}}


def reconcile(project, *, input_paths=None, models_root=None, options=None,
              progress_event=None, incremental=False, transfer_times=None, receipt_files=None):
    """Publish a browsable inventory before reading original media or starting inference."""
    from .duplicates import recover_locked
    project_alias = Path(project).absolute()
    project = project_alias.resolve()
    notes = project/NOTES
    if notes.is_symlink():
        raise ValueError('Notes directory must not be a symlink')
    with _lock(notes):
        recover_locked(project)
        # The UI may now save annotations before process() starts. Complete
        # legacy adoption before it can create an empty canonical database.
        if (project/'_LAB_NOTES/project.sqlite3').is_file() and not (notes/'project.sqlite3').exists():
            from .enrichment import migrate_store
            migrate_store(project)
        identity = _recover_read(notes/'project.json', {'id':uuid.uuid4().hex,'name':project.name,'schema_version':1})
        scopes = input_paths if input_paths is not None else identity.get('ingest_paths')
        if not scopes:
            raise ValueError('Explicit ingest paths required; refusing unrestricted project scan')
        normalized = []
        for scope in scopes:
            path = Path(scope)
            # Normalize only the caller's project prefix (e.g. macOS /var
            # versus /private/var). Never follow a link within a card.
            if path.is_relative_to(project_alias):
                path = project/path.relative_to(project_alias)
            elif not path.is_absolute():
                path = project/path
            if not path.is_relative_to(project) or '..' in path.parts:
                raise ValueError('Ingest path escapes project')
            normalized.append(path.relative_to(project).as_posix())
        for scope in normalized:
            timestamp = ((transfer_times or {}).get(str(project/scope))
                         or (transfer_times or {}).get(str(project_alias/scope)))
            if timestamp:
                times = identity.setdefault('transfer_times', {})
                times[scope] = min(timestamp, times.get(scope, timestamp))
        previous = identity.get('ingest_paths', []) if incremental else []
        identity['ingest_paths'] = sorted(set(previous + normalized))
        _save(notes/'project.json', identity)
        state = _recover_read(notes/'state.json', {'schema_version':1,'paths':{}})
        return _reconcile_locked(project, notes, identity, state, profile_id(models_root,options),
                                 normalized, incremental=incremental, progress_event=progress_event, receipt_files=receipt_files)


def probe_duration(path):
    """Bound preview work independently of the slower analysis worker."""
    try:
        path = analysis_source(path)
        if path is None:
            return None
        result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=duration',
                                 '-of', 'json', str(path)], capture_output=True, timeout=12, check=True)
        data = json.loads(result.stdout)
        for stream in [data.get('format', {}), *data.get('streams', [])]:
            try:
                duration = float(stream.get('duration'))
            except (TypeError, ValueError):
                continue
            if math.isfinite(duration) and duration > 0:
                return duration
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _legacy_ltc(record):
    code = record.get('timecode_audio') or {}
    return (code.get('kind') == 'ltc' and 'ltc_observations' not in code
            and record.get('clock_recipe') == audio_timecode.DETECTOR_RECIPE)


def preview_requests(project):
    """Check new arrivals first, then revisit old LTC where a better reading can help."""
    notes = project / NOTES
    paths = _read(notes/'state.json', {}).get('paths', {})
    published = {a['id']: a for a in _read(notes/'catalog.json', {}).get('assets', [])}
    todo, refresh = [], []
    republish = False
    for relative, record in paths.items():
        if record.get('status') == 'library_only':
            continue  # Reconciliation schedules a restored camera LRF.
        asset = published.get(record['asset_id'], {})
        missing = not asset.get('duration') and not record.get('duration')
        check = Path(relative).suffix.lower() in CLOCK_MEDIA and not clock_current(record)
        deep = record.get('deep_audio_retry')
        code = record.get('timecode_audio') or {}
        queue = todo
        if code.get('clock') is not None and code.get('kind') != 'wave':
            # Upgrade old matching rules even when every clock was already read.
            # Also recover a state write interrupted before catalog publication.
            if asset.get('audio_match_version') != audio_timecode.MATCH_VERSION or (
                    'ltc_observations' in code and 'ltc_observations' not in (asset.get('timecode_audio') or {})):
                republish = True
        if _legacy_ltc(record):
            links = asset.get('synced_audio', [])
            verified = links and all(link.get('manual') or link.get('alignment', {}).get('verified')
                                     or link.get('alignment', {}).get('applied')
                                     for link in links)
            if code.get('clock_conflict') or not verified:
                deep = deep or code.get('clock_conflict')
                if not missing and not check:
                    queue = refresh
                check = True
        if missing or check:
            queue.append((relative, record.get('stat'), missing, check, deep))
    if republish:
        with _lock(notes):
            identity = _read(notes/'project.json', None)
            fresh = _read(notes/'state.json', None)
            if identity and fresh:
                _catalog(notes, identity, fresh['paths'], changed=set())
    return iter(sorted(todo, key=lambda item: not item[2]) + refresh)


def publish_durations(project, measured):
    notes = project/NOTES
    with _lock(notes):
        identity = _read(notes/'project.json', None)
        state = _read(notes/'state.json', None)
        if not identity or not state:
            return
        changed = False
        repair = False
        for relative, (stat, duration, *routing) in measured.items():
            record = state['paths'].get(relative)
            if record and record.get('stat') == stat and (routing or (duration and math.isfinite(duration) and duration > 0)):
                if _safe_source(project/relative, project) and _stat(project/relative) == stat:
                    if duration and math.isfinite(duration) and duration > 0:
                        record['duration'] = duration
                    if routing and (not clock_current(record) or _legacy_ltc(record)):
                        old = record.get('timecode_audio') or {}
                        new = routing[0]
                        if _legacy_ltc(record) and (new.get('kind') != 'ltc' or
                                                   (new.get('clock_conflict') and not old.get('clock_conflict'))):
                            # A completed but weaker reread mustn't unmute the tone
                            # or drop an existing link. Don't retry it on every card.
                            new = dict(old, ltc_observations=new.get('ltc_observations', []))
                        set_clock(record, new)
                        # A late probe can also change routing during active analysis.
                        repair |= source_profile('', old, relative) != source_profile('', new, relative)
                    changed = True
        if changed:
            _save(notes/'state.json', state)
            _catalog(notes, identity, state['paths'], changed=measured)
        return repair


def _hash_media(path, emit):
    digest = hashlib.sha256()
    size = path.stat().st_size
    started = last = time.monotonic()
    count = 0
    with path.open('rb') as handle:
        while block := handle.read(4 * 1024 * 1024):
            digest.update(block)
            count += len(block)
            now = time.monotonic()
            if now-last >= 1 or count == size:
                rate = count/max(now-started, 0.001)
                emit('hashing', bytes_read=count, bytes_total=size, bytes_per_second=int(rate),
                     eta_seconds=round(max(0, size-count)/rate))
                last = now
    return digest.hexdigest()


def _asset(relative,record,notes):
    original='/media/'+quote(relative,safe='/')
    asset={'id':record['asset_id'],'content_id':record.get('sha256') or record['asset_id'],'provisional':not bool(record.get('sha256')),'name':Path(relative).name,'relative_path':relative,
           'retired_ids':record.get('retired_ids',[]),'aliases':record.get('aliases',[]),'media_url':original,'original_url':original,
           'kind':'audio' if Path(relative).suffix.lower() in {'.wav','.wave','.flac','.aif','.aiff','.mp3','.m4a','.ogg','.opus','.aac','.caf','.wma','.mka'} else 'video',
           'duration':record.get('duration',0),'highlights':[],'transcript':[],'tracks':[],'metadata':{},'status':record['status'],'error':record.get('error'),'last_failure':record.get('last_failure')}
    if Path(relative).suffix.lower() == '.osv':
        asset['projection'] = 'dji-dual-fisheye'
    if record['status']!='ready':return asset
    folder=notes/'.objects'/record['sha256']/record['profile_id'];result=_read(folder/'result.json',{})
    prefix='/notes/'+quote(str(folder.relative_to(notes)),safe='/')+'/'
    asset['highlights']=[{'seconds':h['seconds'],'note':h['label'],'raw':h.get('raw'),'needs_review':h.get('needs_review',False),
                          'image_url':prefix+quote(h['frame'],safe='/'),'audio_context':h.get('audio_context',[])} for h in result.get('highlights',[])]
    asset['transcript']=[{'start':s['start'],'end':s['end'],'text':s['text'].strip(),'stream':t['stream_index']}
                          for t in result.get('tracks',[]) for s in t.get('sentences',[])]
    asset['transcript_state']='ready' if any(s['text'] for s in asset['transcript']) else 'no_speech' if result.get('tracks') else 'no_audio'
    asset['transcript'].sort(key=lambda item:(item['start'],item['stream']))
    asset['tracks']=[{'stream':t['stream_index'],'voice_route':routing_key(t),'channels':t.get('channels'),'channel_layout':t.get('channel_layout'),
                      'json_url':prefix+quote(t['json'],safe='/'),'text_url':prefix+quote(t['text_file'],safe='/'),
                      'srt_url':prefix+quote(t['srt'],safe='/')} for t in result.get('tracks',[])]
    asset['duration']=result.get('duration') or record.get('duration',0)
    videos=[s for s in result.get('probe',{}).get('streams',[]) if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')]
    asset['kind']='video' if videos else 'audio'
    if videos:asset.update(width=videos[0].get('width'),height=videos[0].get('height'))
    if asset['highlights']:asset['poster_url']=asset['highlights'][0]['image_url']
    asset['metadata']={'analysis_wall_seconds':result.get('timing',{}).get('total_seconds'),'profile_id':record['profile_id'],
                       'visual_method':'Sparse sampled highlights; not exhaustive shot coverage','probe':result.get('probe',{}),'models':result.get('models',{})}
    asset['result_url']=prefix+'result.json'
    return asset


def process(input_path,project=None,*,models_root=None,engine=None,options=None,progress=None,progress_event=None,transfer_time=None,receipt_files=None):
    """Process file/folder, return {project,catalog,counts,failures}; failure history remains in state.json.

    Inject an Engine-compatible object for tests. A caller-supplied engine remains open.
    Existing SHA/profile results survive file moves and are shared by duplicate copies.
    """
    source=Path(input_path).absolute()
    if source.is_symlink():raise ValueError('Symlink inputs are excluded')
    project=Path(project).resolve() if project else infer_project(source)
    source=source.resolve()
    if not source.is_relative_to(project):raise ValueError('Input must be inside the project')
    if source.is_symlink():raise ValueError('Symlink inputs are excluded')
    if NOTES in source.relative_to(project).parts:raise ValueError('Generated notes are not input footage')
    notes=project/NOTES
    if notes.is_symlink():raise ValueError('Notes directory must not be a symlink')
    options=options or {};base_profile=profile_id(models_root,options)
    counts={'processed':0,'reused':0,'failed':0,'files':0}
    owned=engine is None
    from .enrichment import migrate_store
    from .project_store import ProjectStore
    from .project_retry import retry_project
    failures = []
    with _analysis_lock(notes):
        inventory = reconcile(project, input_paths=[source], models_root=models_root, options=options, incremental=True,
                              transfer_times={str(source):transfer_time}, receipt_files=receipt_files)
        identity = _read(notes/'project.json', None)
        files = discover(source, project)
        counts['files'] = len(files)
        current_stage = 'scanning'

        def emit(stage, **values):
            nonlocal current_stage
            current_stage = stage
            if progress_event:
                progress_event(dict(stage=stage, **values))

        def checkpoint(relative, record, failure=None):
            # Discovery and preview probes can add clips during a long inference.
            # Merge only the file we own into the latest committed inventory.
            with _lock(notes):
                if (notes/'.quarantine'/'cleanup.json').exists():
                    from .duplicates import recover_locked
                    recover_locked(project)
                state = _read(notes/'state.json', None)
                latest = state['paths'].get(relative)
                # Duplicate cleanup may retire this source while a model is running.
                # Discard its stale result without recreating the file or recording a failure.
                if not latest or latest['asset_id'] != record['asset_id']:
                    if any(record['asset_id'] in row.get('retired_ids', ())
                           for row in state['paths'].values()):
                        return None
                    raise RuntimeError('Clip changed during processing. Refresh the Library.')
                # Restoring a copy after interrupted cleanup changes its ctime.
                # Keep the newer inventory so it retains the same clip ID.
                if latest['stat'] != record['stat']:
                    return None
                if latest.get('duration') and not record.get('duration'):
                    record['duration'] = latest['duration']
                for key in ('audio_overrides','audio_alignment','retired_ids'):
                    if key in latest:
                        record[key] = latest[key]
                    else:
                        record.pop(key, None)
                # An explicit deeper scan may have replaced a completed negative
                # probe while this job was hashing or analyzing. The newer on-disk
                # route wins. Never bless an object made with the old channels.
                if clock_current(latest) and (not deep_retry or latest.get('timecode_audio') != previous_audio):
                    record.update({key: latest.get(key) for key in ('clock_version','clock_recipe','timecode_audio')})
                    current = source_profile(base_profile, record.get('timecode_audio'), relative)
                    if current != record.get('profile_id') and record['status'] == 'ready':
                        record['status'] = 'pending'
                if failure:
                    state.setdefault('failures', []).append(failure)
                state['paths'][relative] = record
                changed = {relative}
                if record['status'] == 'ready' and Path(relative).suffix.lower() == '.osv':
                    # A later card may have supplied the first usable preview.
                    # Both locations now share the same sealed analysis object.
                    for name, other in state['paths'].items():
                        if (other['status'] == 'library_only' and other.get('sha256') == record['sha256']
                                and other['profile_id'] == record['profile_id']):
                            other.update(status='ready', error=None)
                            changed.add(name)
                _save(notes/'state.json', state)
                _catalog(notes, _read(notes/'project.json', None), state['paths'], changed=changed)
                return _counts(state['paths'])

        emit('scanning', total=len(files), completed=0, failed=0)
        if engine is None:
            from .camera_engine import Engine
            engine=Engine(models_root=models_root,**options)
        completed_files=0
        try:
            for path in files:
                relative=path.relative_to(project).as_posix()
                records = _read(notes/'state.json', None)['paths']
                record = records.get(relative)
                if record is None:  # Removed since discovery.
                    continue
                before = record['stat']
                previous_audio = record.get('timecode_audio')
                deep_retry = False
                failure = None
                try:
                    if not _safe_source(path, project) or _stat(path) != before:
                        raise RuntimeError('Clip changed after discovery. Recheck the transfer.')
                    # A newer clock may have landed independently of the ASR
                    # result. The preview worker already uses deep windows on a
                    # marked retry; otherwise inspect the old seal directly.
                    if record.get('deep_audio_retry'):
                        deep_retry = not clock_current(record)
                    elif path.suffix.lower() in CLOCK_MEDIA:
                        deep_retry = _needs_deep_scan(notes, record)
                    if deep_retry:
                        routing = probe_evidence(path, deep=True)
                        if routing is None:
                            raise RuntimeError('Could not read audio. Keep the ingest drive connected and retry.')
                        set_clock(record, routing)
                    elif path.suffix.lower() in CLOCK_MEDIA and not clock_current(record):
                        routing = probe_evidence(path)
                        if routing is not None:
                            set_clock(record, routing)
                    record.pop('deep_audio_retry', None)
                    profile = source_profile(base_profile,record.get('timecode_audio'),path)
                    record['profile_id']=profile
                    sha = record.get('sha256')
                    if not sha:
                        emit('hashing', current=relative, bytes_read=0, bytes_total=before['size'],
                             bytes_per_second=None, eta_seconds=None)
                        sha = _hash_media(path, emit)
                        if _stat(path) != before:
                            raise RuntimeError('Source changed while hashing. Recheck the transfer.')
                        with ProjectStore(migrate_store(project), project_id=identity['id']) as store:
                            store.bind_content(record['asset_id'], sha)
                        record['sha256'] = sha
                        if retry_project(lambda: checkpoint(relative, record)) is None:
                            continue
                        profile = source_profile(base_profile,record.get('timecode_audio'),path)
                        record['profile_id'] = profile
                    target=notes/'.objects'/sha/profile
                    media = inventory_source(project, relative, records)
                    if _valid_object(target,sha,profile):counts['reused']+=1
                    elif media is None:
                        # A recording without a camera preview is browsable and
                        # deduplicable. Reconciliation picks up a later LRF.
                        record.update(status='library_only', error=None)
                        totals = retry_project(lambda: checkpoint(relative, record))
                        if totals is None:
                            continue
                        if progress:
                            progress(relative, 'Library only · matching LRF unavailable')
                        emit('file_complete', current=relative, completed=completed_files,
                             failed=counts['failed'], **totals)
                        continue
                    else:
                        work_root=notes/'.work';work_root.mkdir(exist_ok=True)
                        with scratch_directory(prefix='analyze-',dir=work_root) as scratch:
                            temporary=Path(scratch)
                            emit('analysis',current=relative)
                            if hasattr(engine,'progress_callback'):engine.progress_callback=lambda stage:emit(stage,current=relative)
                            preview_stat = _stat(media) if media != path else None
                            if hasattr(engine, 'analyze_routed'):
                                engine.analyze_routed(media,temporary,record.get('timecode_audio'))
                            else:
                                engine.analyze(media,temporary)
                            if preview_stat and (inventory_source(project, relative, records) != media or _stat(media) != preview_stat):
                                raise RuntimeError('LRF changed during analysis. Check the transfer and retry.')
                            if _stat(path)!=before:raise RuntimeError('Source changed during analysis; result was not published')
                            emit('publication',current=relative)
                            _seal(temporary,sha,profile,relative,record)
                            if not _valid_object(temporary,sha,profile):raise RuntimeError('Analysis output failed publication validation')
                            if _stat(path)!=before:raise RuntimeError('Source changed before publication')
                            target.parent.mkdir(parents=True,exist_ok=True)
                            fsync_dir(target.parent.parent)
                            if target.exists():
                                quarantine=notes/'.quarantine';quarantine.mkdir(exist_ok=True)
                                target.replace(quarantine/(sha+'-'+profile+'-'+uuid.uuid4().hex))
                                fsync_dir(quarantine);fsync_dir(target.parent)
                            temporary.replace(target);fsync_dir(target.parent);counts['processed']+=1
                    if _stat(path)!=before:raise RuntimeError('Source changed before catalog update; retry')
                    current_stage='registration'
                    from .enrichment import register_result
                    register_result(project,identity,sha,_read(target/'result.json',{}),profile)
                    record.update(status='ready',error=None)
                except Exception as error:
                    failure = _remember_failure({}, record, relative, error, current_stage, project)
                    record.update(status='error', error=failure['error'])
                totals = retry_project(lambda: checkpoint(relative, record, failure))
                if totals is None:
                    continue
                if failure:
                    failures.append(failure)
                    counts['failed'] += 1
                if record['status'] == 'ready':
                    completed_files += 1
                if progress:
                    progress(relative, 'ready' if not failure else 'error: '+failure['error'])
                emit('file_complete', current=relative, completed=completed_files,
                     failed=counts['failed'], **totals)
        finally:
            if owned:
                engine.close()
    return {'project':str(project),'catalog':str(notes/'catalog.json'),'counts':counts,'failures':failures,
            'incomplete_scopes':inventory['incomplete_scopes']}
