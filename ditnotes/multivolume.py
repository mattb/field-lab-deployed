"""One shoot catalogue over independently owned primary-volume projects.

Only derived metadata, SQLite backup snapshots and referenced raster previews are
cached on the laptop. Original media and project databases remain on their own
volumes. Every live volume access revalidates its stable UUID; reconnecting never
changes the active-primary pointer.
"""
from __future__ import annotations
from contextlib import closing
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import time
import types
from urllib.parse import unquote, urlsplit
import uuid

from .atomic import atomic_json, fsync_dir
from .catalog_index import Snapshots, _fallback_documents

ID=re.compile(r'^[A-Za-z0-9_-]{1,128}$')
RASTER={'.jpg','.jpeg','.png','.webp','.avif'}


def _hash(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def _safe(root,relative,*,exists=True):
    root=Path(root)
    rel=Path(relative)
    if rel.is_absolute() or not rel.parts or any(p in ('.','..') for p in rel.parts):raise ValueError('Unsafe relative path')
    path=root
    if root.is_symlink():raise ValueError('Symlink root refused')
    for part in rel.parts:
        path/=part
        if path.is_symlink():raise ValueError('Symlink file refused')
    if exists and not path.is_file():raise FileNotFoundError(str(path))
    return path


def _stamp(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def _library_revision(root, signature):
    """Ignore writes to unrelated tables such as chat and Premiere's journal."""
    current, inventory, database, wal = signature
    revision = (database, wal)
    if database:
        db = root/'_DIT_NOTES/project.sqlite3'
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=1)) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
                edits = dict(conn.execute("""SELECT key,value FROM meta WHERE key IN
                    ('project_id','edit_revision','indexed_edit_revision','unified_people_version')"""))
                if {'project_id','edit_revision','indexed_edit_revision'} <= edits.keys():
                    revision = (database[:2], edits)
    # Keep publication identity separate. A note can change without new
    # thumbnails, catalog text or vectors. Both keys belong to the sealed cache.
    return [
        hashlib.sha256(json.dumps(part,sort_keys=True).encode()).hexdigest()
        for part in ((current, inventory), revision)]


def _reuse(previous, stage, name):
    """Link immutable files between local generations, never to the primary."""
    try:
        prior = _safe(previous['root'], name)
        # Adding and retiring local links changes ctime, not file content.
        if _stamp(prior)[:4] == previous['stats'].get(name):
            os.link(prior, stage/name, follow_symlinks=False)
            return previous['checksums'][name]
    except FileExistsError:
        raise
    except (OSError, ValueError, NotImplementedError):
        # Recover an evicted file or use a filesystem without hard links.
        pass
    return None


def _cache_image(source, stage, relative, previous):
    stamp = _stamp(source)
    if previous and previous['image_sources'].get(relative) == stamp:
        digest = _reuse(previous, stage, 'images/'+relative)
        if digest:
            return digest, stamp
    target = stage/'images'/relative
    # Case-insensitive aliases must never overwrite a linked generation.
    if target.exists():raise ValueError("Duplicate preview path")
    shutil.copyfile(source, target)
    if _stamp(source) != stamp:
        raise ValueError('Preview changed during cache refresh')
    with target.open('rb') as stream:
        os.fsync(stream.fileno())
    return _hash(target), stamp


def _dump(path,value):atomic_json(path,value)


def _ns(primary,value):return primary+'::'+str(value)


def _rewrite(value,primary):
    """Namespace identities without merging unrelated names/evidence."""
    ids={'sourceId','id','asset_id','content_id','contentId','assetId','document_id','person_id','face_id','evidence_id','observation_id','subject_id','subjectId','candidate_id','source_id','target_id','person_a','person_b','face_a','face_b','event_id','annotation_id','link_id'}
    lists={'contents','visible_contents','heard_contents','manual_contents','asset_ids','visiblePersonIds','heardPersonIds','personIds','faceIds','voiceIds','speakerIds','annotationIds','tagIds'}
    if isinstance(value,list):return [_rewrite(v,primary) for v in value]
    if not isinstance(value,dict):return value
    result={}
    for key,item in value.items():
        if isinstance(item,str) and item.startswith(('/media/','/notes/')):result[key]='/primaries/'+primary+item
        elif key.startswith('original_'):result[key]=copy.deepcopy(item)
        elif key in ids and isinstance(item,str):result[key]=_ns(primary,item)
        elif key=='rejected_pairs':result[key]=[[_ns(primary,v) for v in pair] for pair in item]
        elif key in lists and isinstance(item,list):result[key]=[_ns(primary,v) for v in item]
        else:result[key]=_rewrite(item,primary)
    return result


def _shoot_documents(cached):
    """An unplugged primary can have newer tag and people edits than its search publication."""
    from .search_projection import _tag_text, manual_person_document
    catalog, state = cached['catalog'], cached['state']
    projection = catalog.get('search_projection', {})
    documents = projection.get('documents', [])
    if not state.get('edit_revision') or state['edit_revision'] == projection.get('edit_revision'):
        yield from documents
        return

    # Tag and manual person rows have no vectors. Keep all timed evidence
    # intact and omit obsolete notes belonging only to removed assignments.
    manual = {}
    for person in cached.get('people', {}).get('people', []):
        for content in person.get('manual_contents', []):
            manual.setdefault(content, {})[person['id']] = person
    assignments = {}
    for tag in state.get('asset_tags', []):
        assignments.setdefault(tag['content_id'], []).append(tag)
    fields = {cid:dict(tagIds=[t['id'] for t in tags], tagNames=[t['name'] for t in tags])
              for cid, tags in assignments.items()}
    empty = dict(tagIds=[], tagNames=[])
    represented = set()
    for doc in documents:
        content = doc.get('contentId')
        if doc.get('source') == 'operator_person_assignment':
            continue
        if doc.get('identityBasis') == 'operator_assignment':
            person = manual.get(content, {}).get(doc['subjectId'])
            if not person or person.get('notes') != doc['text']:
                continue
            doc = dict(doc, personNames=[person['name']] if person.get('name') else [])
        if doc['kind'] == 'tag':
            if content in assignments:
                represented.add(doc['assetId'])
                yield {**doc, **fields[content], 'text':_tag_text(assignments[content])}
        else:
            yield {**doc, **fields.get(content, empty)}
    for asset in catalog.get('assets', []):
        aid = asset['id']
        content = asset.get('content_id') or aid
        for person in manual.get(content, {}).values():
            yield manual_person_document(asset, person, assignments.get(content, []))
        if content in assignments and aid not in represented:
            yield dict(id=aid+':tags', kind='tag', assetId=aid, contentId=content,
                       title=asset['name'], path=asset.get('relative_path', asset['name']),
                       assetKind=asset.get('kind','video'), image=asset.get('poster_url',''),
                       text=_tag_text(assignments[content]), seconds=0, embed=False,
                       source='asset_tag', **fields[content])


def _shoot_speech(cameras, documents):
    """Project aligned lines onto the camera timeline, preserving every WAV result."""
    from .search_projection import _transcript_passages
    previous = {}
    kept = []
    for doc in documents:
        if doc['kind'] == 'speech':
            previous[doc['assetId'], doc['text']] = doc['id']
            if doc['assetId'] in cameras:
                continue
        kept.append(doc)
    for key, camera in cameras.items():
        # Keep sources separate so a complete mic passage can reuse its own
        # embedding. Partial passages remain searchable by their actual text.
        rows = [dict(row, stream=row.get('sourceId', key)) for row in
                camera.get('combined_transcript', camera.get('transcript', []))]
        for i, passage in enumerate(_transcript_passages(rows)):
            text = passage['text']
            local_id = f"{camera['original_asset_id']}:shoot:speech:{i}"
            doc = dict(id=_ns(camera['primary_id'],local_id), original_document_id=local_id,
                       assetId=key, contentId=camera['content_id'], title=camera['name'],
                       path=camera['primary_id']+'/'+camera['relative_path'],
                       original_path=camera['relative_path'], assetKind='video',
                       primary_id=camera['primary_id'], primary_label=camera['primary_label'],
                       available=camera['available'], kind='speech', source='ai_transcript',
                       seconds=passage['start'], end=passage['end'], text=text, embed=True,
                       sentence_indices=passage['sentence_indices'], image=camera.get('poster_url'))
            source = previous.get((key,text)) or previous.get((passage['stream'],text))
            if source:
                doc['vector_source'] = source
            kept.append(doc)
    return kept


def _chat_speech(pair, primary, shoot, projected):
    """Keep chat scoped to the primary, adding only speech on its own cameras."""
    local = pair['catalog']
    known = {a['id']: a.get('content_id',a['id']) for a in local['assets']}
    cameras = {a['original_asset_id']:a for a in shoot['assets'] if a['primary_id']==primary
               and a.get('shoot_speech') and known.get(a['original_asset_id']) == a['original_content_id']}
    if not cameras:
        return pair
    assets = [dict(a, combined_transcript=cameras[a['id']].get('combined_transcript',a.get('transcript',[])))
              if a['id'] in cameras else a for a in local['assets']]
    docs = local['search_projection']['documents']
    replaced = {d['id'] for d in docs if d['kind']=='speech' and d['assetId'] in cameras}
    docs = [d for d in docs if d['id'] not in replaced]
    vectors = [v for v in pair['vectors']['vectors'] if v['document_id'] not in replaced]
    selected = {}
    for doc in shoot['search_projection']['documents']:
        if doc['primary_id'] != primary or doc['kind'] != 'speech':
            continue
        key = doc['assetId'].removeprefix(primary+'::')
        if key in cameras:
            selected[doc['id']] = doc['original_document_id']
            docs.append(dict(doc,id=doc['original_document_id'],assetId=key,contentId=known[key],
                             path=doc['original_path']))
    if projected['revision']==pair['vectors'].get('revision'):
        vectors.extend(dict(v,document_id=selected[v['document_id']]) for v in projected['vectors']
                       if v['document_id'] in selected)
    return dict(catalog=dict(local,assets=assets,search_projection=dict(documents=docs)),
                vectors=dict(pair['vectors'],vectors=vectors))


def _image_refs(value):
    if isinstance(value,dict):
        for item in value.values():yield from _image_refs(item)
    elif isinstance(value,list):
        for item in value:yield from _image_refs(item)
    elif isinstance(value,str) and value.startswith('/notes/'):
        parsed=urlsplit(value)
        if parsed.query or parsed.fragment:return
        relative=unquote(parsed.path[len('/notes/'):])
        if Path(relative).suffix.lower() in RASTER:yield relative


class PremiereCleanup:
    """Use the server journal's clock for cleanup on previously paired drives."""
    def __init__(self, library, current):
        self.library, self.current = library, current
        self.checked = {}
        self.workers = {}

    def tick(self):
        registry = self.library.registry()
        others = set(registry['profiles']) - {self.current}
        if not others:
            return
        # Changes on another drive can redirect a linked external microphone.
        generations = tuple((pid, self.library.available(pid),
                             (self.library._snapshot(pid) or {}).get('root'))
                            for pid in registry['profiles'])
        for pid in others:
            try:
                root = self.library.require_profile(pid)
                self._check(pid, root, (registry.get('revision'), generations, self.library.cross_audio_revision))
            except Exception as error:
                self.checked.pop(pid, None)
                self.workers.pop(pid, None)
                if self.library.available(pid):
                    self.library.errors[pid] = str(error)

    def _check(self, pid, root, generations):
        from .premiere_audio import inventory_provider
        from .premiere_bridge import PremiereJournalWorker, digest
        notes = root/'_DIT_NOTES'
        files = self.library._signature(root)
        exchange = notes/'editorial/bridge'
        signature = (root, files, generations,
                     PremiereJournalWorker._file_signature(exchange/'receipt.json'),
                     (exchange/'request.json').is_file(), (exchange/'status.json').is_file())
        if self.checked.get(pid) == signature:
            return
        self.checked[pid] = signature
        if not files[2]:
            self.workers.pop(pid, None)
            return
        with closing(sqlite3.connect((notes/'project.sqlite3').as_uri()+'?mode=ro', uri=True, timeout=.1)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_config'").fetchone() or not db.execute(
                    'SELECT 1 FROM premiere_bridge_config WHERE id=1').fetchone():
                self.workers.pop(pid, None)
                return
            markers = dict(db.execute("SELECT key,value FROM premiere_bridge_meta WHERE key IN ('redirect_refresh','redirect_snapshot','remote_redirects')"))
            pending = db.execute("""SELECT 1 FROM premiere_bridge_operations
                WHERE operation_kind='snapshot' AND status NOT IN ('saved','cancelled','unchanged')
                AND instr(payload, '"redirect":true') LIMIT 1""").fetchone()
        local = pending or 'redirect_refresh' in markers or 'redirect_snapshot' in markers
        if not local and not any(
            asset.get('retired_ids') and asset.get('kind') == 'audio'
            for other, available, cached in generations[1] if other != pid and available and cached
            for asset in (self.library._snapshot(other) or {}).get('catalog', {}).get('assets', ())
        ):
            self.workers.pop(pid, None)
            return
        worker = self.workers.get(pid)
        if not worker or worker.bridge.project != root.resolve():
            provider = inventory_provider(Snapshots(root).inventory, self.library, pid)
            worker = PremiereJournalWorker(root, provider)
            self.workers[pid] = worker
        if not local:
            remote = getattr(worker.bridge.catalog(), 'premiere_redirects', ())
            if not remote or digest(remote) == markers.get('remote_redirects'):
                self.workers.pop(pid, None)
                return
        self.library.require_profile(pid)
        worker.tick(cleanup_only=True)


class MultiVolumeLibrary:
    def __init__(self,shared,*,probe=None,checkpoint=None):
        self.shared=Path(shared).resolve(strict=True);self.registry_path=self.shared/'shoot.json'
        self.probe=probe;self.checkpoint=checkpoint or (lambda phase:None)
        self.refresh_guard = threading.Lock()
        self.refresh_worker = None
        self.closing = False
        self.capture_lock=threading.Lock();self.lock=threading.RLock();self.contexts={};self.signatures={};self._cached={};self.errors={};self.last_refresh={}
        self.registry()
        self._audio_generation = self._audio_worker = None
        self._audio_retry = 0
        self._cross_audio = self._load_cross_audio()

    @classmethod
    def discover(cls,tool_root):
        config=Path(tool_root)/'config.json'
        if not config.exists():return None
        shared=config.resolve().parent
        if not (shared/'shoot.json').is_file():return None
        return cls(shared)

    def registry(self):
        if self.registry_path.is_symlink():raise ValueError('Shoot registry must not be a symlink')
        value=json.loads(self.registry_path.read_text())
        if value.get('schema')!=1 or not ID.fullmatch(value.get('shoot_id','')) or not isinstance(value.get('profiles'),dict):raise ValueError('Invalid shoot registry')
        if value.get('active_primary') not in value['profiles']:raise ValueError('Invalid active primary')
        for pid,profile in value['profiles'].items():
            if not ID.fullmatch(pid) or profile.get('id',pid)!=pid:raise ValueError('Invalid primary identifier')
        return value

    def profile(self,primary):
        profile=self.registry()['profiles'].get(primary)
        if profile is None:raise ValueError('Unknown primary')
        return profile

    def require_profile(self,primary):
        profile=self.profile(primary);mount=Path(profile['volume_mount']);root=Path(profile['project_root'])
        if not mount.is_dir() or not root.is_dir():raise OSError('Connect '+profile.get('label',primary))
        if mount.is_symlink() or root.is_symlink() or not root.absolute().is_relative_to(mount.absolute()) or root.absolute()==mount.absolute():raise ValueError('Invalid primary project path')
        for part in root.relative_to(mount).parts:
            mount=mount/part
            if mount.is_symlink():raise ValueError('Symlink primary project path')
        if (root/'_DIT_NOTES').is_symlink():raise ValueError('Primary metadata root is a symlink')
        if self.probe is None:
            from .ingest_events import check_ingest_folder, IngestDriveUnavailable
            try:check_ingest_folder({**profile,'ingest_root':str(root)})
            except IngestDriveUnavailable as error:raise OSError(str(error)) from error
            return root
        info=self.probe(Path(profile['volume_mount']))
        actual_mount=Path(info.get('mount') or info.get('MountPoint') or '')
        actual_uuid=str(info.get('uuid') or info.get('VolumeUUID') or '').upper()
        if actual_uuid!=str(profile['volume_uuid']).upper() or actual_mount.resolve()!=Path(profile['volume_mount']).resolve():raise OSError('Connected volume identity does not match '+profile.get('label',primary))
        return root

    def available(self,primary):
        try:self.require_profile(primary);return True
        except (OSError,ValueError,KeyError):return False

    def _root(self,primary):
        shoot=self.registry()['shoot_id'];root=self.shared/'runtime/shoot-library'/shoot/primary
        if any(p.is_symlink() for p in [root,*root.parents] if p!=self.shared and self.shared in p.parents):raise ValueError('Cache path is a symlink')
        root.mkdir(parents=True,exist_ok=True);return root

    def bootstrap_project(self):
        root=self.shared/'runtime/shoot-library'/self.registry()['shoot_id']/'bootstrap'
        root.mkdir(parents=True,exist_ok=True);return root

    def status(self):
        registry=self.registry();profiles=[]
        for pid,profile in registry['profiles'].items():
            cached=self._snapshot(pid)
            profiles.append({'id':pid,'label':profile.get('label',pid),'volume_uuid':profile['volume_uuid'],
                             'available':self.available(pid),'active':pid==registry['active_primary'],
                             'cached':cached is not None,'asset_count':len(cached['catalog'].get('assets',[])) if cached else 0,
                             'metadata_error':self.errors.get(pid),'current_backup_set':profile.get('backup',{}).get('current_set'),'backup':copy.deepcopy(profile.get('backup',{'current_set':None,'sets':{}}))})
        return {'shoot_id':registry['shoot_id'],'name':registry.get('name','Shoot'),'active_primary':registry['active_primary'],
                'profiles':profiles,'revision':registry.get('revision',0),'pending_cutover':bool(registry.get('pending_cutover'))}

    def _signature(self,root):
        values=[]
        if (root/'_DIT_NOTES/project.sqlite3-shm').is_symlink():raise ValueError('Metadata shared-memory symlink refused')
        for rel in ['_DIT_NOTES/current.json','_DIT_NOTES/catalog.json','_DIT_NOTES/project.sqlite3','_DIT_NOTES/project.sqlite3-wal']:
            path=root/rel
            if path.is_symlink():raise ValueError('Metadata symlink refused')
            try:values.append(_stamp(path))
            except FileNotFoundError:values.append(None)
        return tuple(values)

    def schedule_refresh(self):
        # Readers keep using the last sealed generation during a cache copy.
        with self.refresh_guard:
            if self.closing or (self.refresh_worker and self.refresh_worker.is_alive()):
                return
            self.refresh_worker = threading.Thread(target=self.refresh, name='library-cache', daemon=True)
            self.refresh_worker.start()

    def refresh(self,primary=None):
        """Refresh connected profiles; one unreadable primary cannot hide the others."""
        with self.capture_lock:
            for pid in ([primary] if primary else self.registry()['profiles']):
                if not self.available(pid):continue
                if primary is None and time.monotonic()-self.last_refresh.get(pid,0)<2:continue
                started=time.monotonic()
                try:
                    root=self.require_profile(pid);signature=self._signature(root)
                    previous = self._snapshot(pid)
                    healthy = previous and not previous.get('repair')
                    if healthy and self.signatures.get(pid)==signature:
                        self.errors.pop(pid,None)
                        continue
                    revision = _library_revision(root, signature)
                    if not healthy or previous['library_revision'] != revision:
                        self._capture(pid,root,revision)
                    self.signatures[pid]=signature;self.errors.pop(pid,None)
                except Exception as error:
                    self.errors[pid]=str(error)
                    if primary is not None:raise
                finally:
                    # Slow cache builds should leave disk time for playback.
                    self.last_refresh[pid] = time.monotonic() + min(15, time.monotonic()-started)
            status = self.status()
            self._schedule_cross_audio(status)
            return status

    @property
    def cross_audio_revision(self):
        return self._cross_audio[0]

    def _cross_cache(self):
        return self._root(self.registry()['active_primary']).parent/'cross-audio.json'

    def _load_cross_audio(self):
        try:
            path = self._cross_cache()
            if path.is_symlink() or not path.is_file():
                return '', {}
            data = json.loads(path.read_text())
            if isinstance(data['revision'], str) and isinstance(data['entries'], dict):
                return data['revision'], data['entries']
        except (OSError, ValueError, TypeError, KeyError):
            pass  # Derived measurements can be rebuilt.
        return '', {}

    def _schedule_cross_audio(self, status):
        profiles = [p for p in status['profiles'] if p['available'] and p['cached']]
        if len(profiles) < 2:
            self._audio_generation = None
            return
        generation = (status['revision'], tuple((p['id'], self._cached[p['id']]['signature'])
                                                 for p in profiles if p['id'] in self._cached))
        with self.refresh_guard:
            if self.closing or (self._audio_worker and self._audio_worker.is_alive()):
                return
            if generation == self._audio_generation and time.monotonic() < self._audio_retry:
                return
            self._audio_generation = generation
            self._audio_worker = threading.Thread(target=self._measure_cross_audio,
                                                  name='shoot-audio',daemon=True)
            self._audio_worker.start()

    def _measure_cross_audio(self):
        from .audio_alignment import compare_audio
        from .library import _stat
        self._audio_retry = float('inf')
        pending = []
        try:
            self._shoot_pair(pending=pending)
        except (OSError, ValueError, KeyError, TypeError):
            self._audio_retry = time.monotonic() + 30
            return

        def source(asset):
            root = self.require_profile(asset['primary_id'])
            path = _safe(root,asset['relative_path'])
            return path, _stat(path)

        for key, camera, mic, link in pending:
            if self.closing:
                return
            try:
                before = source(camera), source(mic)
                result = compare_audio(before[0][0],before[1][0],link,
                                       camera['timecode_audio'],mic['timecode_audio'])
                if self.closing:
                    return
                if result['status']=='unavailable' or (source(camera), source(mic)) != before:
                    self._audio_retry = time.monotonic()+120
                    continue
                # Publish the same immutable generation for the panel and browser.
                # A crash before replace leaves the prior validated generation intact.
                revision = uuid.uuid4().hex
                cache = {**self._cross_audio[1],key:result}
                atomic_json(self._cross_cache(),dict(revision=revision,entries=cache))
                self._cross_audio = revision, cache
            except (OSError, ValueError, KeyError, TypeError):
                self._audio_retry = time.monotonic()+120

    def _snapshot(self,primary):
        try:return self.cached(primary)
        except (OSError,ValueError,KeyError,TypeError) as error:
            self.errors[primary]=str(error);return None

    def _capture(self,primary,root,revision):
        cache=self._root(primary)
        with (cache/'cache.lock').open('a+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            # Only our own unfinished scratch generations are disposable.
            # A killed process releases cache.lock before a new writer gets here.
            for old in cache.glob('.pending-*'):
                if (re.fullmatch(r'\.pending-[0-9a-f]{32}', old.name) and old.is_dir()
                        and not old.is_symlink() and (old/'.cache-work').is_file()
                        and not (old/'.cache-work').is_symlink()
                        and (old/'.cache-work').read_bytes() == b'field-lab-preview'):
                    shutil.rmtree(old)
            stage=cache/('.pending-'+uuid.uuid4().hex)
            stage.mkdir()
            (stage/'.cache-work').write_bytes(b'field-lab-preview')
            try:
                self._write_generation(primary, root, cache, stage, revision)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)

    def _write_generation(self, primary, root, cache, stage, revision):
        project=stage/'project';notes=project/'_DIT_NOTES';notes.mkdir(parents=True)
        if (root/'_DIT_NOTES').is_symlink():raise ValueError('Notes root is a symlink')
        previous = self._snapshot(primary)
        same_catalog = previous and previous['library_revision'][:1] == revision[:1]
        if same_catalog:
            catalog, vectors = previous['catalog'], previous['vectors']
        else:
            catalog, vectors = Snapshots(root).publication()
            catalog = dict(catalog)
            if not isinstance(catalog.get('search_projection',{}).get('documents'),list):
                catalog['search_projection']={'documents':_fallback_documents(catalog)}
        db=root/'_DIT_NOTES/project.sqlite3'
        if db.exists():
            _safe(root,'_DIT_NOTES/project.sqlite3')
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(notes/'project.sqlite3')) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Cached metadata database failed integrity check')
        self.checkpoint('database_copied')
        state={'people':[],'manual_person_assignments':[],'observations':[],'faces':[],'face_observations':[],'annotations':[],'links':[],'asset_tags':[],'tag_vocabulary':[],'tag_groups':[],'tag_revision':0,'edit_revision':0,'indexed_edit_revision':0,'index_error':None}
        browse={'tags':[],'tag_groups':[],'tag_revision':0,'faces':[],'people':[],'asset_times':{}}
        people={'people':[],'candidates':[],'history':[],'edit_revision':0}
        if db.exists():
            from .metadata_api import MetadataAPI
            api=object.__new__(MetadataAPI);api.server=types.SimpleNamespace(project=project,catalog=types.SimpleNamespace(read=lambda:catalog));api.error=None
            api.people_migration_lock=threading.Lock();api.people_migration_ready=False;api.changed=threading.Event()
            api.ensure_people_ready();state=api.state();browse=api.browse();people=api.people_review()
        values={'catalog':catalog,'vectors':vectors,'state':state,'browse':browse,'people':people}
        images=sorted(set(_image_refs([catalog, state, browse, people])))
        checksums, sources = {}, {}
        directories = set()
        for relative in images:
            source_path = _safe(root/'_DIT_NOTES',relative)
            target = stage/'images'/relative
            parent = target.parent
            if parent not in directories:
                parent.mkdir(parents=True,exist_ok=True)
            while parent != stage and parent not in directories:
                directories.add(parent)
                parent = parent.parent
            checksums['images/'+relative], sources[relative] = _cache_image(
                source_path, stage, relative, previous)
        for name,value in values.items():
            file = stage/(name+'.json')
            digest = None
            if same_catalog and name in ('catalog','vectors'):
                digest = _reuse(previous, stage, file.name)
            if digest is None:
                _dump(file,value)
                digest = _hash(file)
            checksums[file.name] = digest
        # SQLite scratch is not needed in the published cache; only derived JSON and previews survive.
        shutil.rmtree(project)
        # atomic_json syncs each JSON file. Reused images are already durable.
        for directory in sorted(directories,key=lambda d:len(d.parts),reverse=True):
            fsync_dir(directory)
        _dump(stage/'seal.json',{'schema':1,'primary_id':primary,'checksums':checksums,
                                 'image_sources':sources, 'library_revision':revision})
        if self.require_profile(primary)!=root:raise ValueError('Primary path changed during cache capture')
        self.checkpoint('before_cache_publish')
        generation='generation-'+uuid.uuid4().hex
        os.rename(stage,cache/generation)
        (cache/generation/'.cache-work').unlink()
        fsync_dir(cache/generation)
        fsync_dir(cache)
        seal_digest = _hash(cache/generation/'seal.json')
        result = dict(values, root=cache/generation, images=set(images),
                      image_sources=sources, library_revision=revision, checksums=checksums,
                      stats={name:_stamp(cache/generation/name)[:4] for name in checksums})
        atomic_json(cache/'current.json',{'generation':generation,'seal_sha256':seal_digest})
        # The writer already owns these exact values. Avoid making the
        # first HTTP reader reparse vectors and hash every still again.
        self._cached[primary] = {'signature':(generation,seal_digest),'value':result}
        self.checkpoint('cache_published')
        # Cache generations are derived, not operator history. Bound laptop growth.
        completed=sorted((p for p in cache.iterdir() if re.fullmatch(r'generation-[0-9a-f]{32}',p.name) and p.is_dir() and not p.is_symlink()),key=lambda p:p.stat().st_mtime_ns,reverse=True)
        for obsolete in completed[3:]:
            if obsolete.name!=generation:shutil.rmtree(obsolete)

    def cached(self,primary):
        cache=self._root(primary);pointer=cache/'current.json'
        if not pointer.exists():return None
        if pointer.is_symlink():raise ValueError('Cache pointer is a symlink')
        value=json.loads(pointer.read_text());generation=value.get('generation','')
        if not re.fullmatch(r'generation-[0-9a-f]{32}',generation):raise ValueError('Invalid cache generation')
        root=cache/generation;seal_path=_safe(root,'seal.json')
        signature=(generation,value.get('seal_sha256'))
        if self._cached.get(primary,{}).get('signature')==signature:return self._cached[primary]['value']
        if _hash(seal_path)!=value['seal_sha256']:raise ValueError('Cache seal mismatch')
        seal=json.loads(seal_path.read_text())
        if seal.get('primary_id')!=primary:raise ValueError('Cache primary mismatch')
        for relative,expected in seal['checksums'].items():
            if _hash(_safe(root,relative))!=expected:raise ValueError('Cached snapshot checksum mismatch')
        result={name:json.loads(_safe(root,name+'.json').read_text()) for name in ['catalog','vectors','state','browse','people']}
        result['root']=root;result['images']={name[len('images/'):] for name in seal['checksums'] if name.startswith('images/')}
        result['checksums']=seal['checksums']
        result['library_revision']=seal.get('library_revision',[])
        result['image_sources']=seal.get('image_sources',{})
        result['stats']={name:_stamp(root/name)[:4] for name in seal['checksums']}
        self._cached[primary]={'signature':signature,'value':result};return result

    def catalog(self):
        return self._shoot_pair()[0]

    def vectors(self):
        return self._shoot_pair(with_vectors=True)[1]

    def _shoot_pair(self, with_vectors=False, pending=None):
        audio_revision, evidence = self._cross_audio
        payloads = {}
        registry=self.registry();assets=[];documents=[];revisions=[]
        for pid,profile in registry['profiles'].items():
            cached=self._snapshot(pid)
            if not cached:continue
            payloads[pid] = cached['vectors']
            available=self.available(pid);catalog=cached['catalog'];revisions.append((pid,available,catalog.get('catalog_revision') or catalog.get('inventory_revision'),cached['vectors'].get('catalog_revision'),cached['state'].get('edit_revision')))
            for original in catalog.get('assets',[]):
                if pending is not None:
                    if not available:continue
                    original = {k:original[k] for k in ('id','content_id','name','relative_path','duration',
                        'timecode_audio','recording_day','alternate_wave_day','provisional','audio_overrides','recording_ids',
                        'retired_ids','copy_rank') if k in original}
                asset=_rewrite(original,pid);asset.update(primary_id=pid,primary_label=profile.get('label',pid),available=available,offline=not available,
                    original_asset_id=str(original.get('id',original.get('content_id',''))),original_content_id=str(original.get('content_id',original.get('id',''))),
                    original_relative_path=original.get('relative_path',''),metadata_base='/primaries/'+pid)
                asset['id']=_ns(pid,asset['original_asset_id']);asset['content_id']=_ns(pid,asset['original_content_id']);assets.append(asset)
            if pending is not None:continue
            for original in _shoot_documents(cached):
                doc=_rewrite(original,pid);doc.update(primary_id=pid,primary_label=profile.get('label',pid),available=available,
                    original_document_id=original.get('id'),original_path=original.get('path',''))
                doc['path']=pid+'/'+original.get('path','');documents.append(doc)
        if len(registry['profiles']) > 1:
            from .audio_timecode import match_audio
            from .audio_alignment import clock_link, usable_measurement, VERSION
            from .combined_transcript import add_combined_transcripts
            old = {a['id']:a.get('synced_audio',[]) for a in assets}
            prior_links = {a['id']:{l['asset_id']:l for l in old[a['id']] + a.get('audio_candidates',[])}
                           for a in assets}

            def measure(camera, mic, link):
                if camera['primary_id'] == mic['primary_id']:
                    prior = prior_links[camera['id']].get(mic['id'], {})
                    if 'alignment' in prior:
                        raw = clock_link(prior)
                        if all(raw[k] == link[k] for k in ('offset_seconds','start','end')):
                            return prior['alignment']
                elif not camera.get('provisional') and not mic.get('provisional'):
                    signature = [VERSION,link, *[[a['id'],a['content_id'],a['duration'],a['timecode_audio']]
                                                for a in (camera,mic)]]
                    key = hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()
                    if usable_measurement(evidence.get(key)):
                        return evidence[key]
                    if evidence and link['match_method'] in ('ltc','embedded'):
                        original = {k:v for k,v in link.items() if k not in ('match_method','requires_waveform')}
                        legacy = [1,original,*signature[2:]]
                        saved = evidence.get(hashlib.sha256(json.dumps(legacy,sort_keys=True).encode()).hexdigest())
                        if usable_measurement(saved) and saved.get('status') in ('confirmed','offset'):
                            return saved
                    if pending is not None:
                        pending.append((key,camera,mic,link))

            match_audio(assets, measure=measure)
            changed = {}
            by_id = {a['id']:a for a in assets}
            for camera in assets:
                previous = {l['asset_id']:l for l in old[camera['id']]}
                links = camera.get('synced_audio',[])
                if pending is not None:continue
                links.sort(key=lambda l:(l['start'],l['channel_label'],l['asset_id']))
                if links != old[camera['id']]:
                    add_combined_transcripts([camera, *(by_id[l['asset_id']] for l in links)],
                                             previous_links=previous)
                    camera['shoot_speech'] = True
                    changed[camera['id']] = camera
            if changed:
                documents = _shoot_speech(changed, documents)
        revision=hashlib.sha256(json.dumps([registry.get('revision'),revisions,audio_revision],sort_keys=True).encode()).hexdigest()
        catalog = {'project':{'id':registry['shoot_id'],'name':registry.get('name','Shoot')},'shoot_id':registry['shoot_id'],'catalog_revision':revision,
                'assets':assets,'search_projection':{'documents':documents},'multivolume':True}

        if not with_vectors:
            return catalog, None
        revision=None;vectors=[];conflict=False
        retained = {doc['id'] for doc in documents}
        aliases = {}
        for doc in documents:
            if doc.get('vector_source'):
                aliases.setdefault(doc['vector_source'], []).append(doc['id'])
        for pid, payload in payloads.items():
            if not payload.get('vectors'):continue
            if revision is None:revision=payload.get('revision',{})
            if payload.get('revision',{})!=revision:conflict=True;continue
            for entry in payload['vectors']:
                key = _ns(pid, entry['document_id'])
                if key in retained:
                    vectors.append(dict(entry, document_id=key))
                if entry['kind']=='text':
                    vectors.extend(dict(entry, document_id=target) for target in aliases.get(key, ()))
        return catalog, {'catalog_revision':catalog['catalog_revision'],'revision':revision or {},
                         'vectors':vectors,'partial':conflict}

    def browse(self):
        combined={'tags':[],'tag_groups':[],'by_primary':{},'faces':[],'people':[],'asset_times':{}}
        tags, groups, revisions = {}, {}, []
        for pid,profile in self.registry()['profiles'].items():
            cached=self._snapshot(pid)
            if not cached:continue
            available=self.available(pid)
            browse = cached['browse']
            context = self.contexts.get(pid)
            if context and available and context.metadata.people_change != context.metadata.cached_people:
                change = context.metadata.people_change
                live = context.metadata.browse()
                if live.get('revision') == browse.get('revision'):
                    context.metadata.cached_people = change
                browse = live
            elif context and available and context.metadata.tag_change != context.metadata.cached_tags:
                # A full cache refresh may still be copying previews. Read only
                # the tag tables for the edited primary until it catches up.
                from .metadata_api import tag_browse
                known = {a.get('content_id') or a['id'] for a in cached['catalog']['assets']}
                change = context.metadata.tag_change
                with context.metadata.store(cached['catalog']) as store:
                    store.db.execute('BEGIN')
                    if store.edit_revision != browse.get('revision'):
                        browse = {**browse, **tag_browse(store, known)}
                    else:
                        context.metadata.cached_tags = change
            revisions.append((pid, available, browse.get('revision', 0), cached['catalog'].get('catalog_revision')))
            value=_rewrite(browse,pid)
            # A specific volume edits its own vocabulary. Only the content IDs
            # need to match the shoot's namespaced asset list in that view.
            local = {'tags':[], 'tag_groups':copy.deepcopy(browse.get('tag_groups', [])),
                     'tag_revision':browse.get('tag_revision', 0)}
            combined['by_primary'][pid] = local
            group_ids = {}
            for group in local['tag_groups']:
                key = ' '.join(group['name'].split()).casefold()
                shared = groups.setdefault(key, {**group, 'id':'shoot-group-' + hashlib.sha256(key.encode()).hexdigest()[:20]})
                group_ids[group['id']] = shared['id']
            for row, original in zip(value.get('tags', []), browse.get('tags', [])):
                local['tags'].append({**original, 'contents':row.get('contents', [])})
                key = ' '.join(row['name'].split()).casefold()
                if row.get('group_id') in group_ids:
                    row['group_id'] = group_ids[row['group_id']]
                    key = row['group_id'] + '\0' + key
                entry=tags.setdefault(key,{**row,'id':'shoot-tag-'+hashlib.sha256(key.encode()).hexdigest()[:20],'contents':[]})
                entry['contents']=sorted(set(entry['contents'])|set(row.get('contents',[])))
            for kind in ['faces','people']:
                for row in value.get(kind,[]):row.update(primary_id=pid,primary_label=profile.get('label',pid),available=available);combined[kind].append(row)
            combined['asset_times'].update({_ns(pid,key):stamp for key,stamp in cached['browse'].get('asset_times',{}).items()})
        combined['tags']=list(tags.values())
        combined['tag_groups']=list(groups.values())
        combined['revision'] = json.dumps(revisions)
        return combined

    def people(self,query=None):
        from .people_api import cached_review,review_query
        args=review_query(query or {})
        result={'people':[],'candidates':[],'history':[],'rejected_pairs':[],'edit_revision':0,'readonly':True,
                'summary':args['content_id'] is not None or (args['summary'] and args['person_id'] is None)}
        for pid,profile in self.registry()['profiles'].items():
            if any(key is not None and not key.startswith(pid+'::') for key in (args['person_id'],args['content_id'])):
                continue
            cached=self._snapshot(pid)
            if not cached:continue
            available=self.available(pid)
            local={k:v.removeprefix(pid+'::') if isinstance(v,str) else v for k,v in args.items()}
            context = self.contexts.get(pid)
            if context and available and context.metadata.people_change != context.metadata.cached_people:
                snapshot = context.metadata.people_review(**local)
            else:
                snapshot = cached_review(cached['people'],**local)
            value=_rewrite(snapshot,pid)
            for person,original in zip(value['people'],snapshot['people']):
                person.update(primary_id=pid,primary_label=profile.get('label',pid),original_person_id=original['id'],available=available)
            for key in ['people','candidates','history','rejected_pairs']:result[key].extend(value.get(key,[]))
        return result

    def cached_api(self,primary,path,query=None):
        cached=self.cached(primary)
        if not cached:raise FileNotFoundError('No cached metadata for this primary')
        key={'/api/catalog':'catalog','/api/metadata':'state','/api/annotations-state':'state','/api/browse':'browse','/api/people/review':'people','/api/search-vectors':'vectors'}.get(path)
        if key:
            value=cached[key]
            if key=='catalog':
                value = dict(value, search_projection=dict(value.get('search_projection', {}),
                                                           documents=list(_shoot_documents(cached))))
            if key=='people':
                from .people_api import cached_review,review_query
                value=cached_review(value,**review_query(query or {}))
            return {**copy.deepcopy(value),'primary_id':primary,'available':self.available(primary),'readonly':not self.available(primary)}
        if path=='/api/asset-tags':
            content=(query or {}).get('content_id',[])
            if len(content)!=1:raise ValueError('One original content_id is required')
            known={str(a.get('content_id',a.get('id'))) for a in cached['catalog'].get('assets',[])}
            if content[0] not in known:raise ValueError('Unknown source clip')
            state=cached['state']
            rows=[{k:r[k] for k in ('id','name','group_id','group_name') if k in r}
                  for r in state.get('asset_tags',[]) if r['content_id']==content[0]]
            return {'content_id':content[0],'tags':rows,'vocabulary':state.get('tag_vocabulary',[]),
                    'tag_revision':state.get('tag_revision',0),'revision':0,'readonly':not self.available(primary)}
        raise FileNotFoundError('Offline operation unavailable')

    def resolve_image(self,url):
        match=re.fullmatch(r'/primaries/([A-Za-z0-9_-]{1,128})/notes/(.+)',url)
        if not match:raise ValueError('Not a cached primary image')
        pid,relative=match.groups();relative=unquote(relative);cached=self._snapshot(pid)
        if not cached or relative not in cached['images']:raise ValueError('Image was not referenced by this catalogue')
        name = 'images/'+relative
        try:
            path = _safe(cached['root'],name)
            if _hash(path) != cached['checksums'][name]:
                raise ValueError('Cached image checksum mismatch')
            return path
        except (OSError, ValueError):
            # A damaged laptop copy must not be reused on the next refresh.
            cached['stats'].pop(name,None)
            cached['repair']=True
            raise

    def close(self):
        with self.refresh_guard:
            self.closing = True
        if self.refresh_worker:
            self.refresh_worker.join()
        if self._audio_worker:
            self._audio_worker.join()
        for context in self.contexts.values():
            if hasattr(context,'chat'):context.chat.close()
            context.metadata.close()
        self.contexts.clear()


class _PrimaryContext:
    @property
    def premiere_worker(self):
        if self.primary == getattr(self.parent, 'primary_id', None):
            return getattr(self.parent, 'premiere_worker', None)
        return None

    def chat_pair(self, pair):
        if len(self.library.registry()['profiles']) < 2:
            return pair
        return _chat_speech(pair, self.primary, *self.library._shoot_pair(with_vectors=True))

    def __init__(self,library,primary,parent):
        self.library,self.primary,self.parent=library,primary,parent
        self.project=library.require_profile(primary);self.tool_root=parent.tool_root
        self.catalog=Snapshots(self.project);self.search_vectors=self.catalog.vectors
        self.search_backend=parent.search_backend;self.server_port=parent.server_port
        self.readiness=parent.readiness;self.model_asset_root=parent.model_asset_root
        self.chat_init_lock=threading.Lock()
        from .metadata_api import MetadataAPI
        class GuardedMetadata(MetadataAPI):
            tag_change = cached_tags = 0
            people_change = cached_people = 0

            def mutate(api,path,v):
                result = super().mutate(path,v)
                if path in ('/api/tags/manage','/api/asset-tags','/api/metadata/copy','/api/metadata/undo-copy'):
                    api.tag_change = time.monotonic_ns()
                if path.startswith('/api/people/'):
                    api.people_change = time.monotonic_ns()
                return result

            def store(api,catalog=None):
                library.require_profile(primary)
                return super().store(catalog)
            def ensure_people_ready(api):
                library.require_profile(primary)
                return super().ensure_people_ready()
            def _loop(api):
                # Publish through the same backend and index architecture only while identity matches.
                while not api.stop.is_set():
                    api.changed.wait(2)
                    if api.stop.is_set():break
                    api.changed.clear()
                    try:
                        library.require_profile(primary)
                        if not (api.server.project/'_DIT_NOTES/project.sqlite3').is_file():continue
                        with api.store() as store:pending=store.edit_revision>store.indexed_edit_revision
                        if not pending:api.error=None;continue
                        if api.stop.wait(.3):break
                        library.require_profile(primary)
                        from .enrichment import publish_index
                        publish_index(api.server.project,api.server.search_backend,projection_only=True)
                        api.error=None;library.refresh(primary)
                    except Exception as error:
                        api.error=str(error)
                        if api.stop.wait(3):break
        self.metadata=GuardedMetadata(self)


def primary_context(library,primary,parent):
    library.require_profile(primary)
    with library.lock:
        context=library.contexts.get(primary)
        if context is None:
            context=_PrimaryContext(library,primary,parent);library.contexts[primary]=context
        # A correct volume re-mounted elsewhere must be deliberately refreshed in the profile registry.
        if context.project!=library.require_profile(primary):raise ValueError('Primary path changed; reopen the library')
        return context
