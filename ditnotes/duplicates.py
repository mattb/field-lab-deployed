"""Verify and remove exact recopies on one connected primary."""
from collections import defaultdict
from contextlib import ExitStack, closing, contextmanager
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

from .project_retry import retry_project, is_project_busy
from .atomic import atomic_json, fsync_dir
from .library import MEDIA_EXTENSIONS, NOTES, _analysis_lock, _catalog, _lock, _sha, _stat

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


def _source(project, relative, *, disk=False):
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts or NOTES in path.parts or (path.suffix.lower() not in MEDIA_EXTENSIONS and not (disk and path.suffix.lower() in {'.lrf','.lrv'})):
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
    db = sqlite3.connect((notes / 'project.sqlite3').as_uri() + '?mode=' + mode, uri=True, timeout=10 if writing else 2)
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


def _redirects(project, records, db):
    """Show manual relink destinations only while the verified originals are available."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_redirects'").fetchone():
        return []
    paths = {(row['asset_id'], row.get('sha256')): path for path, row in records.items()}
    available, result = {}, []
    for relative, keeper, digest in db.execute(
            'SELECT relative_path,keeper,content FROM premiere_redirects ORDER BY relative_path'):
        keep = paths.get((keeper, digest))
        if not keep or relative in records or os.path.lexists(project / relative):
            continue
        if keep not in available:
            try:
                source = _source(project, keep)
                available[keep] = source.is_file() and _stat(source) == records[keep]['stat']
            except (ValueError, OSError):
                available[keep] = False
        if available[keep]:
            result.append(dict(path=relative, keep=keep))
    return result


@contextmanager
def _cleanup_lock(notes):
    # Wait for a brief inventory write, never retry an unlink or wait on inference.
    with ExitStack() as stack:
        retry_project(lambda: stack.enter_context(_lock(notes)))
        yield


def review(project, *, include_redirects=True, disk=False, cancel=None, progress=None):
    notes = _notes(project)
    # A previous attempt may have run out of space after removing a copy.
    # Recover before offering a new plan, even if there's no new ingest.
    if os.path.lexists(notes / '.quarantine' / 'cleanup.json'):
        with _cleanup_lock(notes):
            _settle_cleanup(project)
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
        redirects = _redirects(project, records, db) if include_redirects or disk else []
        paired = (db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_config'").fetchone()
                  and db.execute('SELECT 1 FROM premiere_bridge_config WHERE id=1').fetchone())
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
                copies.append(dict(path=relative, asset=record['asset_id'],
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
                copy['delete'] = copy is not keeper and copy['available']
            count = db.execute('SELECT count(*) FROM annotations WHERE content_id=?', (digest,)).fetchone()[0]
            groups.append(dict(digest=digest, size=keeper['size'],
                               copies=copies, keep=keeper['asset'], notes=count))
    if disk:
        import threading
        from .disk_copies import extras
        groups.extend(extras(project, records, times, groups, redirects,
                            cancel or threading.Event(), progress or (lambda *_:None)))
    history = [{'id':e['id'], 'path':e['path'], 'status':e['status']} for e in _journal(notes)
               if e['status'] not in ('restored', 'cancelled')]
    unresolved = sum(e['status'] in ('moving', 'restoring') for e in history)
    candidates = [(g['digest'], g['keep'], c['asset'], c['path'], g['size'])
                  for g in groups for c in g['copies'] if c['delete']]
    plan = hashlib.sha256(json.dumps(sorted(candidates)).encode()).hexdigest()
    return dict(project=identity, paired=bool(paired), waiting_for_sync=None, redirects=redirects,
                plan=plan, groups=groups, checking=checking, history=history, unresolved=unresolved)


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


def change(project, request, check=lambda: None, *, outcome=None):
    notes = _notes(project)
    if request['action'] == 'delete':
        raise ValueError('Reload the Library to choose which copies to delete.')
    if request['action'] == 'delete_selected':
        return _delete(project, request, check, outcome)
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
    if not post and not head and urlsplit(handler.path).query=='disk=1':
        from .duplicate_diagnostics import stream
        def scan(cancel,progress):
            return {**review(server.project,disk=True,cancel=cancel,progress=progress), 'token':token}
        stream(handler,scan)
        return True
    outcome = {}
    removed = None
    try:
        if post:
            if (handler.headers.get('Origin') != 'http://' + host or
                    not hmac.compare_digest(handler.headers.get('X-Field-Lab-CSRF',''), token)):
                handler._json({'error':'The Library restarted. Check the selected copies and try again.', 'cleanup_issue':'session'}, head, 403)
                return True
            size = int(handler.headers.get('Content-Length','0'))
            # A large shoot can have thousands of explicitly selected copy IDs.
            if not 0 < size <= 8 * 1024 * 1024:
                raise ValueError('Select fewer copies and try again.')
            request = json.loads(handler.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError('Choose the copies to delete and try again.')
            if request.get('action') == 'delete_selected':
                selected = request.get('selected')
                outcome.update(removed=0, freed_bytes=0,
                               selected_count=len(selected) if isinstance(selected, list) else 0)
            def check():
                if hasattr(server, 'library'):
                    server.library.require_profile(server.primary)
                elif getattr(server, 'check_project', None) is not None:
                    server.check_project()
            try:
                removed = change(server.project, request, check, outcome=outcome)
            finally:
                if removed is not None or outcome.get('removed'):
                    server.metadata.changed.set()
        result = review(server.project)
    except (sqlite3.Error, OSError, KeyError, TypeError, RuntimeError, ValueError) as error:
        reason, message = _cleanup_error(error)
        if outcome.get('removed') and outcome['removed'] == outcome['selected_count']:
            message = 'Reopen Duplicates to see the updated list.'
        handler._json(dict(error=message, cleanup_issue=reason, **outcome), head, 409)
    else:
        handler._json({**result, 'token':token, 'removed':removed, **outcome}, head)
    return True


def _cleanup_error(error):
    if is_project_busy(error) or isinstance(error, sqlite3.OperationalError) and 'locked' in str(error):
        return 'busy', 'The Library is still updating. Try deleting the remaining copies in a moment.'
    if isinstance(error, sqlite3.Error):
        return 'database', 'Reopen the Library to finish updating the list.'
    if isinstance(error, OSError):
        return 'storage', 'Check that the ingest drive is connected and writable, then try again.'
    if isinstance(error, ValueError):
        message = str(error)
        if 'file list changed' in message:
            return 'selection', 'A selected pair changed. Check the remaining selections before deleting.'
        if 'no longer match' in message or 'file changed' in message:
            return 'mismatch', 'A file changed. Field Lab kept that pair. Check it in Finder.'
        if message and not isinstance(error, json.JSONDecodeError):
            return 'review', message
    return 'project', 'Open the original project in the Library and try again.'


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
    redirects = []
    for item in batch['items']:
        if not OPERATION.fullmatch(item['id']):
            raise ValueError('Check the interrupted cleanup in Finder.')
        relative = item['path']
        source = _source(project, relative, disk=item.get('disk',False))
        held = journal.parent / (item['id'] + '.bin')
        if os.path.lexists(held):
            if os.path.lexists(source) or not _unchanged(held, item['stat'], moved=True):
                raise ValueError('Both copies were preserved. Check the interrupted cleanup in Finder.')
            _move(held, source)
        if item.get('disk'):
            continue  # Unindexed files never own catalog entries or Premiere clips.
        record = state['paths'].get(relative)
        # Returning a held file changes ctime. Recovery can restart after the
        # rename, so handle both an immediate rollback and a restored journal.
        if (record and record['asset_id'] == item['asset'] and record.get('sha256') == item['digest']
                and os.path.lexists(source) and _unchanged(source, item['stat'], moved=True)):
            restored = _stat(source)
            if restored != record['stat'] and _sha(source) == item['digest'] and _stat(source) == restored:
                record['stat'] = restored
                changed.add(relative)
        keeper = state['paths'].get(item['keep'])
        if not keeper or keeper.get('sha256') != item['digest']:
            continue
        # If state.json was published before a crash, the retired ID survives
        # even when SQL rolled back and another file now occupies the old path.
        if item['asset'] not in keeper.get('retired_ids', []):
            if (os.path.lexists(source) or not record or record['asset_id'] != item['asset']
                    or record.get('sha256') != item['digest']):
                continue
            keeper['retired_ids'] = sorted({*keeper.get('retired_ids', []), record['asset_id'],
                                            *record.get('retired_ids', [])})
            if record.get('audio_overrides'):
                removed.append((record, keeper))
            del state['paths'][relative]
        redirects.append((item['asset'], item['digest'], relative, keeper['asset_id']))
        changed.update((relative, item['keep']))
    if redirects:
        db.execute('''CREATE TABLE IF NOT EXISTS premiere_redirects(
            asset TEXT PRIMARY KEY, content TEXT NOT NULL,
            relative_path TEXT NOT NULL, keeper TEXT NOT NULL)''')
        # A later import can establish an earlier original. Redirect every
        # existing reference directly to the new survivor in the same commit.
        db.executemany('UPDATE premiere_redirects SET keeper=? WHERE keeper=? AND content=?',
                       ((keeper, asset, digest) for asset, digest, _, keeper in redirects))
        db.executemany('''INSERT OR REPLACE INTO premiere_redirects(asset,content,relative_path,keeper)
                          VALUES(?,?,?,?)''', redirects)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_meta'").fetchone():
            db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('redirect_refresh','1')")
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


def _selected_pairs(snapshot, selected):
    pairs = {}
    for group in snapshot['groups']:
        for copy in group['copies']:
            asset = copy['asset']
            if asset not in selected:
                continue
            if not copy['delete'] or asset in pairs:
                raise ValueError('The file list changed. Refresh Duplicates.')
            pairs[asset] = dict(asset=asset, keep=group['keep'], digest=group['digest'],
                                keep_path=group['copies'][0]['path'], path=copy['path'], size=group['size'])
    if pairs.keys() != selected:
        raise ValueError('The file list changed. Refresh Duplicates.')
    return pairs


def _delete(project, request, check, outcome):
    selection = request.get('selected')
    if not isinstance(selection, list) or not selection or not all(isinstance(x, str) and x for x in selection):
        raise ValueError('Choose at least one duplicate to delete.')
    selected = set(selection)
    if len(selected) != len(selection):
        raise ValueError('The file list changed. Refresh Duplicates.')
    notes = _notes(project)
    check()
    with _cleanup_lock(notes):
        check()
        if recover_locked(project):
            raise ValueError('Check the interrupted move in Finder.')
    # Never walk the primary or fingerprint new files under the inventory lock.
    disk = request.get('disk') is True and any(key.startswith('disk-') for key in selected)
    snapshot = review(project, include_redirects=False, disk=disk)
    identity = snapshot['project']
    if identity != request.get('project'):
        raise ValueError('Project changed. Refresh Duplicates.')
    pairs = _selected_pairs(snapshot, selected)
    if 'pairs' in request:
        offered = request['pairs']
        if (not isinstance(offered, list) or len(offered) != len(selected)
                or any(not isinstance(row, dict) or not isinstance(row.get('asset'), str)
                       or type(row.get('size')) is not int for row in offered)
                or {row['asset']: row for row in offered} != pairs):
            raise ValueError('The file list changed. Refresh Duplicates.')
    elif snapshot['plan'] != request.get('plan'):
        # A tab opened before the update only knows the whole-list fingerprint.
        raise ValueError('The file list changed. Refresh Duplicates.')
    records = _read(notes / 'state.json')['paths']
    items = []
    extra_groups = []
    expected_files = {}
    anchors = {}
    # Long reads never hold the inventory or operator-edit locks.
    for group in snapshot['groups']:
        chosen = [c for c in group['copies'] if c['asset'] in selected]
        if not chosen:
            continue
        keep = group['copies'][0]['path']
        extra = 'category' in group
        original = _source(project, keep, disk=extra)
        digest = group['digest']
        if extra:
            extra_groups.append(group)
            anchor = group['anchor']
            anchors[anchor] = records[anchor]
            expected_files[anchor] = records[anchor]['stat']
            expected_files[keep] = _stat(original)
        else:
            expected_files[keep] = records[keep]['stat']
        for copy in chosen:
            relative = copy['path']
            source = _source(project, relative, disk=extra)
            if extra:
                from .disk_copies import disk_id
                expected_files[relative] = _stat(source)
                for row in (copy,group['copies'][0]):
                    if row['asset'] != disk_id(row['path'],expected_files[row['path']],anchor,expected_files[anchor]):
                        raise ValueError('A file changed. Refresh Duplicates.')
            else:
                if any(records[p].get('sha256') != digest for p in (relative, keep)):
                    raise ValueError('The files no longer match. Refresh Duplicates.')
                expected_files[relative] = records[relative]['stat']
            if group.get('category')=='empty':
                if expected_files[relative]['size'] or not expected_files[keep]['size']:
                    raise ValueError('A file changed. Refresh Duplicates.')
            elif not _identical(original, source, digest):
                raise ValueError('The files no longer match. Refresh Duplicates.')
            items.append(dict(id=uuid.uuid4().hex, path=relative, keep=keep, digest=digest,
                              asset=copy['asset'], stat=expected_files[relative], disk=extra))
    if not items:
        return 0
    check()
    if any(not _unchanged(_source(project,path,disk=True), expected)
           for path, expected in expected_files.items()):
        raise ValueError('A file changed. Refresh Duplicates.')
    with _cleanup_lock(notes):
        check()
        if recover_locked(project):
            raise ValueError('Check the interrupted move in Finder.')
        current = review(project, include_redirects=False)
        if extra_groups:
            live = _read(notes / 'state.json')['paths']
            if (any(live.get(path, {}).get(field) != row.get(field)
                    for path, row in anchors.items() for field in ('asset_id', 'sha256', 'stat')) or
                    any(item['disk'] and item['path'] in live for item in items)):
                raise ValueError('The file list changed. Refresh Duplicates.')
            current['groups'].extend(extra_groups)
        if current['project'] != identity or _selected_pairs(current, selected) != pairs:
            raise ValueError('The file list changed. Refresh Duplicates.')
        folder = notes / '.quarantine'
        folder.mkdir(mode=0o700, exist_ok=True)
        fsync_dir(notes)
        removed = 0
        with closing(_database(notes, identity, writing=True)) as db:
            atomic_json(folder / 'cleanup.json', dict(project=identity, items=items))
            try:
                for item in items:
                    source = _source(project, item['path'],disk=item['disk'])
                    original = _source(project, item['keep'],disk=item['disk'])
                    expected = expected_files[item['keep']]
                    held = folder / (item['id'] + '.bin')
                    if not _unchanged(source, item['stat']) or not _unchanged(original, expected):
                        raise ValueError('A file changed. Refresh Duplicates.')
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
                        removed += 1
                        if outcome is not None:
                            outcome['removed'] = removed
                            outcome['freed_bytes'] = outcome.get('freed_bytes',0) + item['stat']['size']
                        fsync_dir(folder)
            except Exception:
                # A cancelled or interrupted request can have already removed
                # earlier copies. Publish those and restore any unfinished move.
                _settle_cleanup(project, db)
                raise
            _settle_cleanup(project, db)
        return removed
