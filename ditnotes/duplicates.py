"""Verify and remove exact recopies on one connected primary."""
from collections import defaultdict
from contextlib import closing
import ctypes
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.parse import urlsplit
import uuid

from .atomic import atomic_json, fsync_dir
from .library import MEDIA_EXTENSIONS, NOTES, _analysis_lock, _catalog, _lock, _sha, _stat
from .premiere_bridge import RELINK_TIMEOUT

DIGEST = re.compile('[0-9a-f]{64}')
OPERATION = re.compile('[0-9a-f]{32}')


def _notes(project):
    notes = project / NOTES
    if not notes.is_dir() or notes.is_symlink():
        raise ValueError('Connect the original project and reopen Duplicates.')
    for name in ('.quarantine', 'state.json', 'project.json', 'project.sqlite3', '.process.lock', '.analysis.lock'):
        if (notes / name).is_symlink():
            raise ValueError('This project contains an unexpected link. Check it in Finder.')
    return notes


def _source(project, relative):
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts or NOTES in path.parts or path.suffix.lower() not in MEDIA_EXTENSIONS:
        raise ValueError('Invalid media path')
    original = project / path
    if original.resolve() != original or original.is_symlink() or not original.parent.is_dir():
        raise ValueError('Check the original folder in Finder before continuing.')
    return original


def _read(path):
    if path.is_symlink():
        raise ValueError('Unexpected link in project data')
    return json.loads(path.read_text())


def _journal(notes):
    for path in sorted((notes / '.quarantine').glob('*.json')):
        # The indexer also parks unusable AI artifacts in this directory.
        if not OPERATION.fullmatch(path.stem):
            continue
        entry = _read(path)
        if path.stem != entry['id']:
            raise ValueError('Check the quarantine history before continuing.')
        yield entry


def _database(notes, identity, *, writing=False):
    mode = 'rw' if writing else 'ro'
    db = sqlite3.connect((notes / 'project.sqlite3').as_uri() + '?mode=' + mode, uri=True, timeout=2)
    try:
        if writing:
            db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT value FROM meta WHERE key='project_id'").fetchone()
        if not row or row[0] != identity:
            raise ValueError('Reopen the original project before reviewing duplicates.')
        return db
    except BaseException:
        db.close()
        raise


def _references(db):
    """Protect queued, attempted and saved clips, even if a receipt was lost."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_sources'").fetchone():
        return {v for pair in db.execute('SELECT asset,path FROM premiere_sources') for v in pair}
    references = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='premiere_bridge_operations'").fetchone():
        for payload, in db.execute('SELECT payload FROM premiere_bridge_operations'):
            for item in json.loads(payload)['assets']:
                references.update((item['asset_id'], item['path']))
    return references


def _order(relative, times):
    # Camera modification times are commonly identical across card copies.
    path = Path(relative)
    stamp = next((str(times[str(folder)]) for folder in (path, *path.parents)
                  if str(folder) in times), '')
    if not re.fullmatch(r'[0-9]{14}', stamp):
        stamp = next((part + '000000' for part in path.parts if re.fullmatch(r'[0-9]{8}', part)), '')
    return stamp, tuple(int(x) if x.isdigit() else x for x in re.split(r'([0-9]+)', relative.casefold())), relative


def rank_copies(assets, times):
    # Publish the same chronological ordering for browsing and cleanup.
    groups = defaultdict(list)
    for asset in assets:
        asset.pop('copy_rank', None)
        asset.pop('recording_ids', None)
        if not asset.get('provisional') and DIGEST.fullmatch(asset.get('content_id') or ''):
            groups[asset['content_id']].append(asset)
    for copies in groups.values():
        if len(copies) > 1:
            for rank, asset in enumerate(sorted(copies, key=lambda a: _order(a['relative_path'], times))):
                asset['copy_rank'] = rank
                if rank == 0:
                    asset['recording_ids'] = sorted({key for a in copies for key in
                                                     (a['id'],*a.get('retired_ids', []))})


def review(project):
    notes = _notes(project)
    info = _read(notes / 'project.json')
    identity = info['id']
    times = info.get('transfer_times', {})
    records = _read(notes / 'state.json')['paths']
    by_hash = defaultdict(list)
    checking = 0
    for relative, record in records.items():
        digest = record.get('sha256') or ''
        if DIGEST.fullmatch(digest):
            by_hash[digest].append((relative, record))
        else:
            checking += 1
    groups = []
    with closing(_database(notes, identity)) as db:
        references = _references(db) if any(len(m)>1 for m in by_hash.values()) else set()
        paired = (db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_config'").fetchone()
                  and db.execute('SELECT 1 FROM premiere_bridge_config WHERE id=1').fetchone())
        # An outstanding snapshot may already have reached Premiere. Wait for
        # its acknowledgement before spending time comparing large files.
        waiting = db.execute("SELECT status FROM premiere_bridge_operations "
                             "WHERE status NOT IN ('saved','cancelled') ORDER BY revision LIMIT 1").fetchone() if paired else None
        for digest, members in by_hash.items():
            if len(members) < 2:
                continue
            copies = []
            for relative, record in sorted(members, key=lambda item: _order(item[0], times)):
                try:
                    source = _source(project, relative)
                    unchanged = source.is_file() and record.get('stat') == _stat(source)
                    linked = source.stat().st_nlink != 1 or source.stat().st_dev != notes.stat().st_dev
                except (OSError, ValueError):
                    unchanged, linked = False, False
                protected = record['asset_id'] in references or str(project / relative) in references
                copies.append(dict(path=relative, asset=record['asset_id'], premiere=protected,
                                   size=record['stat']['size'] if unchanged else None,
                                   available=unchanged and not linked))
            # A stale digest must never advertise unequal sizes as a match.
            # No additional media reads are needed for the list.
            for copy in copies[1:]:
                if copy['available'] and copy['size'] != copies[0]['size']:
                    copy['available'] = False
            if not copies[0]['available'] or not any(c['available'] for c in copies[1:]):
                checking += len(members)
                continue
            keeper = copies[0]
            for copy in copies:
                copy['delete'] = copy is not keeper and copy['available'] and (bool(paired) or not copy['premiere'])
            count = db.execute('SELECT count(*) FROM annotations WHERE content_id=?', (digest,)).fetchone()[0]
            groups.append(dict(digest=digest, size=keeper['size'],
                               copies=copies, keep=keeper['asset'], notes=count))
    history = [{'id':e['id'], 'path':e['path'], 'status':e['status']} for e in _journal(notes)
               if e['status'] not in ('restored', 'cancelled')]
    unresolved = sum(e['status'] in ('moving', 'restoring') for e in history)
    candidates = [(g['digest'], g['keep'], c['asset'], c['path'], g['size'])
                  for g in groups for c in g['copies'] if c['delete']]
    plan = hashlib.sha256(json.dumps(sorted(candidates)).encode()).hexdigest()
    return dict(project=identity, paired=bool(paired), waiting_for_sync=waiting[0] if waiting else None, plan=plan, groups=groups, checking=checking, history=history, unresolved=unresolved)


def _move(source, destination):
    # Atomic, same-volume rename with kernel-enforced no replacement, including
    # a newly copied file appearing at the old path during a restore.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        result = libc.renamex_np(os.fsencode(source), os.fsencode(destination), 4)  # RENAME_EXCL
    elif sys.platform.startswith('linux'):
        result = libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    else:
        raise ValueError('Safe quarantine is unavailable on this platform.')
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    fsync_dir(destination.parent)
    fsync_dir(source.parent)


def _check_file(path, record, *, moved=False):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('A copy is missing or linked. Refresh Duplicates.')
    before = _stat(path)
    fields = ('size', 'mtime_ns', 'inode') if moved else tuple(before)
    if any(before[key] != record['stat'][key] for key in fields):
        raise ValueError('A file changed. Let Field Lab check it again.')
    if _sha(path) != record['sha256'] or before != _stat(path):
        raise ValueError('The copies could not be verified. Check the files in Finder.')
    return before


def _finish(project, entry, db):
    notes = _notes(project)
    state = _read(notes / 'state.json')
    identity = _read(notes / 'project.json')
    if identity['id'] != entry['project']:
        raise ValueError('Project changed. Reconnect the original volume.')
    relative = entry['path']
    existing = state['paths'].get(relative)
    record = entry['record']
    if existing and existing['asset_id'] != record['asset_id']:
        raise ValueError('A different clip now occupies the original path. Review in Finder.')
    if entry['status'] == 'moving':
        state['paths'].pop(relative, None)
        entry['status'] = 'quarantined'
    else:
        record['stat'] = _stat(_source(project, relative))
        state['paths'][relative] = record
        entry['status'] = 'restored'
    atomic_json(notes / 'state.json', state)
    _catalog(notes, identity, state['paths'], changed={relative})
    db.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='edit_revision'")
    db.commit()
    atomic_json(notes / '.quarantine' / (entry['id'] + '.json'), entry)


def recover_locked(project):
    """Reconcile the observed rename. Never initiate a move during recovery."""
    notes = _notes(project)
    _settle_cleanup(project)
    conflicts = 0
    for entry in _journal(notes):
        if entry['status'] not in ('moving', 'restoring'):
            continue
        source = _source(project, entry['path'])
        held = notes / '.quarantine' / (entry['id'] + '.bin')
        if held.is_symlink() or source.exists() == held.exists():
            # Leave both files untouched. The operator can review, then retry.
            conflicts += 1
            continue
        moved = held.exists() == (entry['status'] == 'moving')
        if not moved:
            entry['status'] = 'cancelled' if source.exists() else 'quarantined'
            atomic_json(held.with_suffix('.json'), entry)
            continue
        _check_file(held if held.exists() else source, entry['record'], moved=True)
        with closing(_database(notes, entry['project'], writing=True)) as db:
            _finish(project, entry, db)
    return conflicts


def change(project, request, check=lambda: None):
    notes = _notes(project)
    if request['action'] == 'delete':
        raise ValueError('Reload the Library to choose which copies to delete.')
    if request['action'] == 'delete_selected':
        return _delete(project, request, check)
    with _analysis_lock(notes), _lock(notes):
        check()
        if recover_locked(project):
            raise ValueError('An interrupted move needs review. Check both paths shown in Quarantine in Finder and preserve both copies.')
        identity = _read(notes / 'project.json')['id']
        if request.get('project') != identity:
            raise ValueError('Project changed. Refresh Duplicates.')
        folder = notes / '.quarantine'
        if request['action'] == 'recover':
            return
        if request['action'] == 'restore':
            key = request['id']
            if not OPERATION.fullmatch(key):
                raise ValueError('Invalid quarantine record')
            entry = _read(folder / (key + '.json'))
            if entry['project'] != identity or entry['id'] != key or entry['status'] != 'quarantined':
                raise ValueError('Refresh the quarantine list.')
            source = folder / (key + '.bin')
            target = _source(project, entry['path'])
            if os.path.lexists(target) or entry['path'] in _read(notes / 'state.json')['paths']:
                raise ValueError('The original path is occupied. Review both files in Finder.')
            before = _check_file(source, entry['record'], moved=True)
            entry['status'] = 'restoring'
        elif request['action'] == 'quarantine':
            if request.get('confirmed') is not True:
                raise ValueError('Confirm the backup and check editing projects first.')
            records = _read(notes / 'state.json')['paths']
            indexed = {record['asset_id']:(path,record) for path,record in records.items()}
            relative, record = indexed[request['asset']]
            keep, keeper = indexed[request['keep']]
            digest = request['digest']
            if (not DIGEST.fullmatch(digest) or relative == keep or
                    record.get('sha256') != digest or keeper.get('sha256') != digest):
                raise ValueError('Choose two verified copies of the same clip.')
            source = _source(project, relative)
            retained = _source(project, keep)
            if source.samefile(retained):
                raise ValueError('These paths refer to the same file.')
            keep_stat = _check_file(retained, keeper)
            before = _check_file(source, record)
            key = uuid.uuid4().hex
            folder.mkdir(mode=0o700, exist_ok=True)
            fsync_dir(notes)
            target = folder / (key + '.bin')
            entry = dict(id=key, project=identity, path=relative, record=record, keep=keep,
                         status='moving', confirmed_at=time.time())
        else:
            raise ValueError('Unknown duplicate action')
        check()
        with closing(_database(notes, identity, writing=True)) as db:
            if entry['status'] == 'moving':
                references = _references(db)
                if (db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_config'").fetchone()
                        and db.execute("SELECT 1 FROM premiere_bridge_config").fetchone()):
                    raise ValueError('Use Duplicates so Premiere can check the links first.')
                if str(source) in references or record['asset_id'] in references:
                    raise ValueError('Premiere uses this copy. Keep it in place.')
            atomic_json(folder / (key + '.json'), entry)
            if source.is_symlink() or _stat(source) != before or (entry['status'] == 'moving' and
                    (retained.is_symlink() or _stat(retained) != keep_stat)):
                raise ValueError('Files changed. Refresh Duplicates.')
            _move(source, target)
            _finish(project, entry, db)


def handle(handler, head, post=False):
    if urlsplit(handler.path).path != '/api/duplicates':
        return False
    server = handler.server
    token = getattr(server, 'parent', server).backup_csrf
    host = handler.headers.get('Host', '')
    if host not in (f'localhost:{server.server_port}', f'127.0.0.1:{server.server_port}'):
        handler._json({'error':'Open the local Library.'}, head, 403)
        return True
    try:
        removed = None
        if post:
            if (handler.headers.get('Origin') != 'http://' + host or
                    not hmac.compare_digest(handler.headers.get('X-Field-Lab-CSRF',''), token)):
                handler._json({'error':'Refresh the Library and retry.'}, head, 403)
                return True
            size = int(handler.headers.get('Content-Length','0'))
            # A large shoot can have thousands of explicitly selected copy IDs.
            if not 0 < size <= 1024 * 1024:
                raise ValueError('Select fewer copies and try again.')
            request = json.loads(handler.rfile.read(size))
            def check():
                if hasattr(server, 'library'):
                    server.library.require_profile(server.primary)
                elif getattr(server, 'check_project', None) is not None:
                    server.check_project()
            removed = change(server.project, request, check)
            server.metadata.changed.set()
        handler._json({**review(server.project), 'token':token, 'removed':removed}, head)
    except (sqlite3.Error, OSError, KeyError, TypeError):
        handler._json({'error':'Cleanup paused. Check the drive connection and reopen Duplicates.'}, head, 409)
    except (RuntimeError, ValueError) as error:
        message = str(error)
        if message == 'Another process is updating this project':
            message = 'Field Lab is indexing footage. Retry when the current ingest finishes.'
        handler._json({'error':message}, head, 409)
    return True


def _unchanged(path, expected, *, moved=False):
    actual = _stat(path)
    return (path.resolve() == path and path.is_file() and path.stat().st_nlink == 1
            and all(expected[k] == v for k, v in actual.items() if not moved or k != 'ctime_ns'))


def _identical(original, copy, digest):
    checksum = hashlib.sha256()
    with original.open('rb') as a, copy.open('rb') as b:
        if os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno())):
            return False
        while True:
            block = a.read(4 * 1024 * 1024)
            if block != b.read(4 * 1024 * 1024):
                return False
            if not block:
                return checksum.hexdigest() == digest
            checksum.update(block)


def _settle_cleanup(project, db=None):
    """After a crash, return any uncommitted file. Never resume a deletion."""
    notes = _notes(project)
    journal = notes / '.quarantine' / 'cleanup.json'
    if not os.path.lexists(journal):
        return
    if db is None:
        with closing(_database(notes, _read(notes / 'project.json')['id'], writing=True)) as connection:
            return _settle_cleanup(project, connection)
    batch = _read(journal)
    identity = _read(notes / 'project.json')
    if identity['id'] != batch['project']:
        raise ValueError('Reconnect the original project to finish cleanup.')
    state = _read(notes / 'state.json')
    changed = set()
    removed = []
    for item in batch['items']:
        if not OPERATION.fullmatch(item['id']):
            raise ValueError('Check the interrupted cleanup in Finder.')
        relative = item['path']
        source = _source(project, relative)
        held = journal.parent / (item['id'] + '.bin')
        if os.path.lexists(held):
            if os.path.lexists(source) or not _unchanged(held, item['stat'], moved=True):
                raise ValueError('Both copies were preserved. Check the interrupted cleanup in Finder.')
            _move(held, source)
        record = state['paths'].get(relative)
        # Returning a held file changes ctime. Recovery can restart after the
        # rename, so handle both an immediate rollback and a restored journal.
        if (record and record['asset_id'] == item['asset'] and record.get('sha256') == item['digest']
                and os.path.lexists(source) and _unchanged(source, item['stat'], moved=True)):
            restored = _stat(source)
            if restored != record['stat'] and _sha(source) == item['digest'] and _stat(source) == restored:
                record['stat'] = restored
                changed.add(relative)
        if not os.path.lexists(source):
            changed.add(relative)
            # A retry after state publication must also rebuild the survivor.
            changed.add(item['keep'])
            if record and record['asset_id'] == item['asset'] and record.get('sha256') == item['digest']:
                keeper = state['paths'].get(item['keep'])
                if keeper and keeper.get('sha256') == item['digest']:
                    keeper['retired_ids'] = sorted({*keeper.get('retired_ids', []), record['asset_id'],
                                                    *record.get('retired_ids', [])})
                    if record.get('audio_overrides'):
                        removed.append((record, keeper))
                del state['paths'][relative]
    if changed:
        from .audio_timecode import canonical_choices
        aliases = {key: row['asset_id'] for row in state['paths'].values()
                   for key in row.get('retired_ids', [])}
        history = {}
        for relative, row in state['paths'].items():
            current = row.get('audio_overrides')
            if current:
                merged = canonical_choices(current, aliases)
                if current != merged:
                    history[row['asset_id']] = current
                    row['audio_overrides'] = merged
                    changed.add(relative)
        for record, keeper in removed:
            history[record['asset_id']] = record['audio_overrides']
            choices = keeper.setdefault('audio_overrides', {})
            for key, offset in canonical_choices(record['audio_overrides'], aliases).items():
                choices.setdefault(key, offset)
        # Journal displaced choices before replacing state. Recovery may run
        # after a committed SQL write, so the audit is idempotent per batch.
        if history:
            batch['audio_history'] = history
            atomic_json(journal, batch)
        if batch.get('audio_history'):
            payload = json.dumps(dict(cleanup=batch['items'][0]['id'], choices=batch['audio_history']),
                                 sort_keys=True)
            db.execute("""INSERT INTO audit(operation,payload,created_at)
                       SELECT 'audio_sync_cleanup',?,? WHERE NOT EXISTS (
                       SELECT 1 FROM audit WHERE operation='audio_sync_cleanup' AND payload=?)""",
                       (payload,time.time(),payload))
        atomic_json(notes / 'state.json', state)
        _catalog(notes, identity, state['paths'], changed=changed)
        db.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='edit_revision'")
    db.commit()
    journal.unlink()
    fsync_dir(journal.parent)


def _relink(project, items, records, check):
    from .premiere_bridge import PremiereBridge
    bridge = PremiereBridge(project)
    durations = {a['id']:a.get('duration') for a in bridge.catalog()['assets']}
    assets = []
    for item in items:
        keeper = records[item['keep']]
        assets.append(dict(asset_id=item['asset'], old_path=str(project / item['path']),
                           path=str(project / item['keep']), keeper_id=keeper['asset_id'],
                           sha256=item['digest'], duration=durations.get(keeper['asset_id'])
                           or durations.get(item['asset'])))
    key = bridge.queue_relink(assets)
    deadline = time.monotonic() + RELINK_TIMEOUT
    last_seen = None
    try:
        while time.monotonic() < deadline:
            check()
            path = bridge.exchange / 'receipt.json'
            signature = _stat(path) if path.is_file() else None
            if signature and signature != last_seen:
                last_seen = signature
                receipt = _read(path)
                if receipt.get('operation_id') == key:
                    bridge.acknowledge(receipt)
            state = bridge.operation_status(key)
            if state['status'] == 'saved':
                return {a['asset_id'] for a in assets}
            if state['status'] != 'queued':
                break
            time.sleep(.35)
        raise ValueError('Both copies are still on disk. Open the paired Premiere project, check the Field Lab panel and retry with automatic sync on.')
    finally:
        if bridge.operation_status(key)['status'] in ('queued','error','conflict'):
            bridge.cancel(key, 'Cleanup stopped. No deletion authorized.')


def _delete(project, request, check):
    selection = request.get('selected')
    if not isinstance(selection, list) or not selection or not all(isinstance(x, str) and x for x in selection):
        raise ValueError('Choose at least one duplicate to delete.')
    selected = set(selection)
    if len(selected) != len(selection):
        raise ValueError('The file list changed. Refresh Duplicates.')
    notes = _notes(project)
    check()
    # Fail quickly if AI owns the project, before reading gigabytes.
    with _analysis_lock(notes), _lock(notes):
        if recover_locked(project):
            raise ValueError('Check the interrupted move in Finder.')
        snapshot = review(project)
    if snapshot.get('waiting_for_sync'):
        raise ValueError('Let Premiere finish syncing, then try again.')
    identity = snapshot['project']
    if identity != request.get('project') or snapshot['plan'] != request.get('plan'):
        raise ValueError('The file list changed. Refresh Duplicates.')
    # Resolve the entire selection before any media comparisons or Premiere work.
    matches = [c for g in snapshot['groups'] for c in g['copies'] if c['asset'] in selected]
    if (len(matches) != len(selected) or {c['asset'] for c in matches} != selected
            or any(not c['delete'] for c in matches)):
        raise ValueError('The file list changed. Refresh Duplicates.')
    records = _read(notes / 'state.json')['paths']
    items = []
    # Long reads never hold the inventory or operator-edit locks.
    for group in snapshot['groups']:
        chosen = [c for c in group['copies'] if c['asset'] in selected]
        if not chosen:
            continue
        keep = group['copies'][0]['path']
        original = _source(project, keep)
        for copy in chosen:
            relative = copy['path']
            source = _source(project, relative)
            digest = group['digest']
            if (any(records[p].get('sha256') != digest for p in (relative, keep))
                    or not _unchanged(original, records[keep]['stat'])
                    or not _unchanged(source, records[relative]['stat'])
                    or not _identical(original, source, digest)):
                raise ValueError('The files no longer match. Refresh Duplicates.')
            items.append(dict(id=uuid.uuid4().hex, path=relative, keep=keep, digest=digest,
                              asset=copy['asset'], stat=records[relative]['stat']))
    if not items:
        return 0
    check()
    if any(not _unchanged(_source(project,item[field]), records[item[field]]['stat'])
           for item in items for field in ('path','keep')):
        raise ValueError('A file changed before relinking. Refresh Duplicates.')
    approved = _relink(project, items, records, check) if snapshot['paired'] else set()
    with _analysis_lock(notes), _lock(notes):
        check()
        if recover_locked(project) or review(project)['plan'] != snapshot['plan']:
            raise ValueError('The file list changed. Refresh Duplicates.')
        folder = notes / '.quarantine'
        folder.mkdir(mode=0o700, exist_ok=True)
        fsync_dir(notes)
        removed = 0
        with closing(_database(notes, identity, writing=True)) as db:
            references = _references(db)
            if (db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_config'").fetchone()
                    and db.execute("SELECT 1 FROM premiere_bridge_config").fetchone() and not approved):
                raise ValueError('The project was paired during cleanup. Refresh Duplicates.')
            atomic_json(folder / 'cleanup.json', dict(project=identity, items=items))
            for item in items:
                source = _source(project, item['path'])
                original = _source(project, item['keep'])
                expected = records[item['keep']]['stat']
                held = folder / (item['id'] + '.bin')
                if (((item['asset'] in references or str(source) in references) and item['asset'] not in approved)
                        or not _unchanged(source, item['stat']) or not _unchanged(original, expected)):
                    continue
                # Isolate the exact inode before unlinking. A path replacement
                # cannot trick us into deleting the incoming file.
                with original.open('rb') as retained:
                    _move(source, held)
                    try:
                        check()
                        if (not _unchanged(held, item['stat'], moved=True)
                                or not os.path.samestat(os.fstat(retained.fileno()), original.stat())
                                or not _unchanged(original, expected)):
                            raise ValueError('A file changed. Refresh Duplicates.')
                        held.unlink()
                    except Exception:
                        if os.path.lexists(held):
                            _move(held, source)
                        raise
                    fsync_dir(folder)
                    removed += 1
            _settle_cleanup(project, db)
        return removed
