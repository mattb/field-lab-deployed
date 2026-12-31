"""Prepare a user-requested Premiere search rebuild while Premiere is closed.

Keep the editor's project in place. Only Premiere opens and saves that file.
An interrupted request resumes by ID, never by globbing for cache files.
"""
from contextlib import closing
from datetime import datetime
import fcntl
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

from .atomic import atomic_json, fsync_dir
from .premiere_bridge import _premiere_path
from .premiere_search_diagnostics import _items


def is_premiere_running():
    """Treat a failed process query as busy. No application activation or UI scripting."""
    if sys.platform != 'darwin':
        return True
    try:
        result = subprocess.run(['/bin/ps', '-axww', '-o', 'comm='], check=True,
                                capture_output=True, text=True, errors='replace', timeout=3)
    except (OSError, subprocess.SubprocessError):
        return True
    return not result.stdout.strip() or any(
        Path(line.strip()).name.startswith(('Adobe Premiere', 'Premiere Pro', 'PProHeadless'))
        for line in result.stdout.splitlines())


def _closed():
    if is_premiere_running():
        raise RuntimeError('Save your work and quit Premiere to continue.')


def _paired(project):
    db = project/'_DIT_NOTES/project.sqlite3'
    if db.is_symlink():
        raise ValueError()
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=1)) as conn:
        pair = conn.execute('SELECT value FROM premiere_bridge_config WHERE id=1').fetchone()
    if not pair:
        raise RuntimeError('Open your paired Field Lab project and try again.')
    path = Path(json.loads(pair[0])['native_project_path'])
    if (not path.is_absolute() or path.suffix.lower() != '.prproj' or path.is_symlink()
            or not path.is_file() or not _premiere_path(path.resolve()).is_relative_to(_premiere_path(project))):
        raise RuntimeError('Connect your project drive and try again.')
    return path


def _cache_name(path):
    with gzip.open(path, 'rb') as source:
        for obj in _items(source):
            if obj.tag == 'Project' and obj.get('ObjectID'):
                guid = obj.findtext('.//MZ.Project.GUID', '')
                if re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', guid):
                    return path.stem + guid + '.prmdc2'
                break
    raise RuntimeError('Field Lab couldn’t locate search data for this project. Choose Export diagnostics.')


def cache_path(path):
    folder = Path.home()/'Library/Application Support/Adobe/Common/Metadata Cache'
    return folder/_cache_name(Path(path))


def _stamp(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError('Field Lab couldn’t identify the saved files. Choose Export diagnostics.')
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def _backup(path, original):
    stamp = datetime.now().strftime('%Y-%m-%d %H.%M.%S.%f')
    backup = path.with_name(f'{path.stem} - Field Lab backup before search repair - {stamp}.prproj')
    temp = backup.with_suffix('.part')
    with temp.open('xb') as output:
        try:
            with path.open('rb') as source:
                shutil.copyfileobj(source, output, 1024**2)
                output.flush()
                os.fsync(output.fileno())
                source.seek(0)
                with temp.open('rb') as copy:
                    while block := source.read(1024**2):
                        if block != copy.read(len(block)):
                            raise OSError()
                    if copy.read(1) or _stamp(path) != original or _stamp(backup) is not None:
                        raise OSError()
            temp.rename(backup)
            fsync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)
    return backup.name


def _prepare(project, expected_path, repair_id, folder):
    path = _paired(project)
    if expected_path is not None and not path.samefile(expected_path):
        raise RuntimeError('The paired project changed. Start search repair again for the current project.')
    record = folder/'repair.json'
    original = _stamp(path)
    database = cache_path(path)
    cache, base = database.parent, database.name
    if record.exists():
        plan = json.loads(record.read_text())
        if plan['project'] != str(path):
            raise ValueError()
        if plan['state'] == 'prepared':
            return plan['result']
    else:
        _closed()
        files = {}
        for suffix in ('', '-wal', '-shm'):
            if value := _stamp(cache/(base+suffix)):
                files[suffix] = value
        if '' not in files:
            raise RuntimeError('Open the project in Premiere once, then save and quit before retrying.')
        backup = _backup(path, original)
        plan = dict(state='preparing', project=str(path), original=original, files=files,
                    cache=base, result=dict(backup=backup, state='prepared',
                                           moved=len(files), repair_id=repair_id))
        atomic_json(record, plan)

    # Reconstruct source and destination from the paired file, never a journal path.
    if base != plan['cache'] or _stamp(path) != plan['original'] or _paired(project) != path:
        raise RuntimeError('The project has a newer save. Start search repair again to include your edits.')
    pending, moved = [], []
    for suffix in ('', '-wal', '-shm'):
        src, dst = cache/(base+suffix), folder/(base+suffix)
        parked, expected = _stamp(dst), plan['files'].get(suffix)
        if parked and parked == expected:
            if _stamp(src) is not None:
                raise RuntimeError('Premiere has started a new search index. Save the project and check search again.')
            moved.append((src, dst))
            continue
        if parked or _stamp(src) != expected:
            raise RuntimeError('Premiere updated its search files. Save and quit Premiere, then try again.')
        if expected:
            pending.append((src, dst))
    if pending:
        _closed()
        # Move the main file first. On a failed move put sidecars back before
        # the database, but never replace files created by a reopened host.
        try:
            for src, dst in pending:
                src.rename(dst)
                moved.append((src, dst))
            fsync_dir(cache)
            fsync_dir(folder)
        except BaseException:
            if not is_premiere_running() and all(_stamp(src) is None for src, _ in moved):
                for src, dst in reversed(moved):
                    dst.rename(src)
                fsync_dir(cache)
                fsync_dir(folder)
            raise
    plan['state'] = 'prepared'
    atomic_json(record, plan)
    return plan['result']


def prepare(project, expected_path=None, repair_id=None):
    """Call from the Library worker after explicit consent. Reuse the ID after restart."""
    repair_id = repair_id or uuid.uuid4().hex
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', repair_id):
        raise ValueError('Invalid search repair ID')
    root = Path.home()/'Library/Application Support/Field Lab/Search Repairs'
    folder = root/repair_id
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink():
            raise ValueError()
        with (root/'repair.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return _prepare(Path(project).resolve(strict=True), expected_path, repair_id, folder)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, EOFError,
            ET.ParseError, sqlite3.Error) as exc:
        raise RuntimeError('Couldn’t prepare search repair. Check the project drive and free space, then try again.') from exc
