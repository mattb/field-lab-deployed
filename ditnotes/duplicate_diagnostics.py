"""On-demand, read-only investigation of one ingest folder, including non-Library files."""
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import threading

from .duplicates import DIGEST, _order
from .library import MEDIA_EXTENSIONS, NOTES, _stat
from .stream_compare import stream_digest

VIDEO = {'.mp4', '.mov', '.m4v'}
SIDECARS = {'.lrf', '.thm', '.srt', '.xmp', '.xml', '.lrv'}


def folders(project):
    device = project.stat().st_dev
    return sorted(
        (
            p.name
            for p in project.iterdir()
            if not p.name.startswith('.')
            and p.name.casefold() != NOTES.casefold()
            and not p.is_symlink()
            and p.is_dir()
            and p.stat().st_dev == device
        ),
        reverse=True,
    )


def _removed(notes, folder):
    db = notes / 'project.sqlite3'
    if not db.is_file() or db.is_symlink():
        return None
    try:
        # Don't create WAL sidecars for an idle database. A live WAL may
        # contain the latest cleanup, so always read it when present.
        options = '?mode=ro' if db.with_suffix('.sqlite3-wal').exists() else '?mode=ro&immutable=1'
        with closing(sqlite3.connect(db.as_uri() + options, uri=True, timeout=0.3)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='premiere_redirects'"
            ).fetchone():
                return set()
            return {
                str(Path(path).with_suffix('')).casefold()
                for path, in conn.execute('SELECT relative_path FROM premiere_redirects')
                if path.startswith(folder + '/')
            }
    except sqlite3.Error:
        return None


def _digest(path, cancel, advance):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        while block := source.read(2**20):
            if cancel.is_set():
                raise InterruptedError
            digest.update(block)
            advance(len(block))
    return digest.hexdigest()


def investigate(project, folder, cancel, progress):
    project = Path(project).resolve(strict=True)
    if folder not in folders(project):
        raise ValueError('Choose an ingest folder.')
    root, notes = project / folder, project / NOTES
    device = project.stat().st_dev
    findings = {}

    def note(reason, example='', size=0):
        row = findings.setdefault(reason, dict(reason=reason, count=0, bytes=0, examples=[]))
        row['count'] += 1
        row['bytes'] += size
        if example and len(row['examples']) < 5:
            row['examples'].append(str(example))

    unavailable = set()

    def load(name, key, default):
        path = notes / name
        try:
            if notes.is_symlink() or path.is_symlink():
                raise ValueError
            value = json.loads(path.read_bytes())
            return value.get(key, default) if key == 'transfer_times' else value[key]
        except (OSError, KeyError, ValueError, TypeError):
            unavailable.add(key)
            note(
                'Could not read the '
                + {
                    'paths': 'Library inventory',
                    'assets': 'Library catalog',
                    'transfer_times': 'ingest times',
                }[key]
            )
            return default

    records = load('state.json', 'paths', {})
    times = load('project.json', 'transfer_times', {}) if (notes / 'project.json').exists() else {}
    catalog = {a['relative_path']: a for a in load('catalog.json', 'assets', [])}
    removed = None if notes.is_symlink() else _removed(notes, folder)
    if removed is None:
        note('Previous cleanup history unavailable')
    recorded = defaultdict(list)
    for rel, row in records.items():
        if DIGEST.fullmatch(row.get('sha256') or ''):
            recorded[row['sha256']].append(rel)

    files, sizes, names = {}, defaultdict(list), defaultdict(list)
    skipped = 0

    def skip(path):
        nonlocal skipped
        skipped += 1
        note('Skipped a link, unavailable item or changing file', path.relative_to(project))

    def safe(path):
        return path.resolve(strict=True) == path and path.stat().st_dev == device

    def fail(error):
        if not error.filename or Path(error.filename) == root:
            raise error
        skip(Path(error.filename))

    seen = set()
    for base, dirs, leaves in os.walk(root, onerror=fail):
        if cancel.is_set():
            raise InterruptedError
        for name in dirs[:]:
            path = Path(base) / name
            if name.startswith('.') or name.casefold() in {NOTES.casefold(), 'ascmhl'}:
                dirs.remove(name)
                continue
            try:
                if safe(path):
                    continue
            except (OSError, RuntimeError):
                pass
            dirs.remove(name)
            skip(path)
        for name in sorted(leaves):
            if name.startswith('.'):
                continue
            path = Path(base) / name
            rel = str(path.relative_to(project))
            try:
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_dev != device or not safe(path):
                    skip(path)
                    continue
                if info.st_ino in seen:
                    note('Another name for the same file on disk', rel)
                    continue
                seen.add(info.st_ino)
                files[rel] = _stat(path)
            except (OSError, RuntimeError):
                skip(path)
                continue
            if info.st_size:
                sizes[info.st_size].append(rel)
                names[name.casefold()].append(rel)
            else:
                note('Empty files', rel)
        progress('Finding files', len(files), 0)

    stems = {
        str(Path(r).with_suffix('')).casefold()
        for r in files
        if Path(r).suffix.lower() in MEDIA_EXTENSIONS
    }
    from .failed_transfers import failed_folders
    failed = failed_folders(project)
    companions = 0
    types = Counter()
    for rel, snapshot in files.items():
        path = Path(rel)
        ext = path.suffix.lower()
        failure = failed.get('/'.join(path.parts[:2]))
        if failure and ext in MEDIA_EXTENSIONS | SIDECARS:
            note('Files from failed transfers · ' + failure, rel, snapshot['size'])
        types[ext if ext in MEDIA_EXTENSIONS | SIDECARS else 'other'] += 1
        if ext in SIDECARS and str(path.with_suffix('')).casefold() not in stems:
            if removed and str(path.with_suffix('')).casefold() in removed:
                companions += 1
                note('Camera files left after duplicate cleanup', rel, snapshot['size'])
            else:
                note('Camera files with no matching recording nearby', rel, snapshot['size'])
        if ext in MEDIA_EXTENSIONS:
            row = records.get(rel)
            if 'paths' in unavailable:
                continue
            if not row:
                note('Recordings the Library hasn’t picked up', rel)
            elif row.get('stat') != snapshot:
                note('File changed since the Library last checked it', rel)
            elif not DIGEST.fullmatch(row.get('sha256') or ''):
                note('Recordings awaiting a Library check', rel)
            if 'assets' in unavailable:
                continue
            if row and rel not in catalog:
                note('Indexed recordings missing from the Library view', rel)
            elif row and row.get('sha256') and catalog[rel].get('content_id') != row['sha256']:
                note('Catalog and inventory disagree', rel)

    candidates = [r for group in sizes.values() if len(group) > 1 for r in group]
    total = sum(files[r]['size'] for r in candidates)
    done = 0

    def advance(n):
        nonlocal done
        done += n
        progress('Comparing files (MiB)', done // 1048576, total // 1048576)

    hashes = {}

    def unchanged(rel):
        path = project / rel
        return safe(path) and _stat(path) == files[rel]

    for rel in candidates:
        if cancel.is_set():
            raise InterruptedError
        try:
            if not unchanged(rel):
                raise OSError
            digest = _digest(project / rel, cancel, advance)
            if not unchanged(rel):
                raise OSError
            hashes[rel] = digest
            if records.get(rel, {}).get('sha256') not in (None, '', digest):
                note('Saved comparison differs from disk', rel)
        except InterruptedError:
            raise
        except (OSError, RuntimeError):
            skip(project / rel)

    streams = {}
    comparisons = []
    for group in names.values():
        if len(group) < 2:
            continue
        distinct = {}
        for r in group:
            if len(sizes[files[r]['size']]) == 1 or r in hashes:
                distinct.setdefault(hashes.get(r, r), r)
        if len(distinct) > 1:
            comparisons.append(list(distinct.values()))
    videos = [r for group in comparisons for r in group if Path(r).suffix.lower() in VIDEO]
    for i, rel in enumerate(videos):
        if cancel.is_set():
            raise InterruptedError
        progress('Comparing video and audio', i + 1, len(videos))
        try:
            if unchanged(rel):
                streams[rel] = stream_digest(project / rel, cancel)
            if not unchanged(rel):
                streams[rel] = None
        except (OSError, RuntimeError):
            streams[rel] = None
        if not streams[rel]:
            note('Could not compare the video and audio tracks', rel)

    matches = 0
    for group in comparisons:
        by_stream = {}
        for rel in group:
            key = streams.get(rel)
            if key and key in by_stream:
                matches += 1
                note('Same encoded video and audio, different files', by_stream[key] + ' ↔ ' + rel)
            elif key:
                if by_stream:
                    note(
                        'Same name, different video or audio',
                        next(iter(by_stream.values())) + ' ↔ ' + rel,
                    )
                by_stream[key] = rel
            elif rel != group[0]:
                note('Same name, different file contents', group[0] + ' ↔ ' + rel)

    def eligibility(rel, digest):
        if Path(rel).suffix.lower() not in MEDIA_EXTENSIONS:
            ext = Path(rel).suffix.lower()
            if ext in {'.lrf', '.lrv'}:
                return 'camera previews'
            if ext in SIDECARS:
                return 'camera sidecars stay on disk'
            if ext in {
                '.jpg',
                '.jpeg',
                '.dng',
                '.heic',
                '.cr3',
                '.png',
                '.tif',
                '.tiff',
                '.arw',
                '.nef',
            }:
                return 'photos stay on disk'
            return 'file type outside Library cleanup'
        if 'paths' in unavailable:
            return 'Library status unknown'
        row = records.get(rel)
        if not row:
            return 'one or more files missing from the Library'
        if not DIGEST.fullmatch(row.get('sha256') or ''):
            return 'still awaiting a Library check'
        if row['sha256'] != digest:
            return 'Library comparison needs updating'
        try:
            source = project / rel
            if (
                Path(rel).is_absolute()
                or '..' in Path(rel).parts
                or NOTES in Path(rel).parts
                or not safe(source)
            ):
                return 'Unavailable path'
            if source.stat().st_nlink != 1:
                return 'Linked file'
            if _stat(source) != row.get('stat'):
                return 'file changed since last check'
        except (OSError, RuntimeError):
            return 'Unavailable path'
        return None

    exact = extra = 0
    groups = defaultdict(list)
    for rel, digest in hashes.items():
        groups[digest].append(rel)
    for digest, group in groups.items():
        if len(group) < 2:
            continue
        # An older unindexed file must not hide a pair that the Library can see.
        issues = {r: eligibility(r, digest) for r in group}
        first, *others = sorted(group, key=lambda r: (issues[r] is not None, _order(r, times)))
        keeper = min(recorded[digest], key=lambda r: _order(r, times), default=None)
        for rel in others:
            reason = issues[rel] or issues[first]
            if not reason and keeper and eligibility(keeper, digest):
                reason = 'Earliest Library copy changed or unavailable'
            size = files[rel]['size']
            exact += 1
            extra += size
            note('Identical copies · ' + (reason or 'meets Library checks'), first + ' ↔ ' + rel, size)
    if cancel.is_set():
        raise InterruptedError
    if not safe(root):
        raise OSError
    return dict(
        files=len(files),
        skipped=skipped,
        exact_copies=exact,
        extra_bytes=extra,
        stream_matches=matches,
        companions=companions,
        types=dict(types),
        findings=list(findings.values()),
    )


def handle(handler):
    """Stream progress to the local browser. Closing the dialog cancels disk reads."""
    server = handler.server
    owner = getattr(server, 'parent', server)
    host = handler.headers.get('Host', '')
    if (
        host not in (f'localhost:{server.server_port}', f'127.0.0.1:{server.server_port}')
        or handler.headers.get('Origin') != 'http://' + host
        or handler.headers.get_content_type() != 'application/json'
    ):
        handler._json({'error': 'Open the local Library to check this drive.'}, False, 403)
        return
    try:
        length = int(handler.headers.get('Content-Length', '0'))
        if not 0 < length <= 4096:
            raise ValueError
        body = json.loads(handler.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError
        choices = folders(server.project)
        if body.get('action') == 'folders':
            handler._json({'folders': choices}, False)
            return
        if body.get('action') != 'check' or body.get('folder') not in choices:
            raise ValueError
    except (OSError, ValueError):
        handler._json({'error': 'Choose a folder on a connected drive.'}, False, 400)
        return
    stream(handler,lambda cancel,progress:investigate(server.project,body['folder'],cancel,progress))


def stream(handler,scan):
    owner = getattr(handler.server,'parent',handler.server)
    if not owner.duplicate_scan_lock.acquire(False):
        handler._json(
            {'error': 'Another folder check is running. Try again when it finishes.'}, False, 409
        )
        return

    cancel = threading.Event()
    finished = threading.Event()
    latest = {'stage': 'Finding files', 'done': 0, 'total': 0}

    def progress(stage, done, total):
        nonlocal latest
        latest = dict(stage=stage, done=done, total=total)

    def work():
        nonlocal latest
        try:
            latest = {'result': scan(cancel,progress)}
        except Exception:
            latest = {
                'error': 'Couldn’t finish checking this folder. Check the drive connection and try again.'
            }
        finally:
            owner.duplicate_scan_lock.release()
            finished.set()

    try:
        threading.Thread(target=work, daemon=True, name='duplicate-diagnostics').start()
    except RuntimeError:
        owner.duplicate_scan_lock.release()
        raise
    try:
        handler.send_response(200)
        handler.send_header('Content-Type', 'application/x-ndjson')
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('Connection', 'close')
        handler.close_connection = True
        handler.end_headers()
        while True:
            if owner.duplicate_scan_shutdown.is_set():
                return
            row = latest
            handler.wfile.write((json.dumps(row) + '\n').encode())
            handler.wfile.flush()
            if 'stage' not in row:
                return
            finished.wait(0.5)
    finally:
        cancel.set()
