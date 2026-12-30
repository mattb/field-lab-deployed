"""Read OffShoot's destination and local logs without enrolling a transfer.

A failure explains debris on disk. Only the separate receipt adapter can admit
media to the Library. A log is not evidence that any particular file is a copy.
"""
from datetime import datetime
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import stat


_FAILURES = {'failed', 'failure', 'error', 'cancelled', 'canceled', 'aborted', 'stopped'}


def _directories(project):
    yield project / 'Transfer Logs'
    yield project.parent / 'Transfer Logs'
    if project.is_relative_to('/Volumes') and len(project.parts) > 4:
        yield Path(*project.parts[:3]) / 'Transfer Logs'
    # A custom standalone/test folder outside the user's home and mounted
    # volumes should only read its own portable logs.
    home = Path.home().resolve()
    if (
        project.is_relative_to(home)
        or project.is_relative_to('/Volumes')
        or project.is_relative_to('/System/Volumes/Data/Users')
    ):
        for app in ('OffShoot', 'Hedge'):
            yield home / 'Library/Application Support' / app / 'Transfer Logs'


def _reason(status, reason):
    if status not in _FAILURES:
        return None
    text = re.sub('[^a-z]', '', str(reason).lower())
    if 'sourceconnectionlost' in text:
        return 'Source connection lost'
    if 'destinationconnectionlost' in text:
        return 'Destination connection lost'
    if status in {'cancelled', 'canceled', 'aborted', 'stopped'}:
        return 'Transfer stopped'
    return 'Transfer failed'


@lru_cache(maxsize=4096)
def _read(path, size, modified, inode):
    """Keep only short evidence in memory across repeated Library requests."""
    if path.suffix.lower() == '.json':
        data = json.loads(path.read_bytes())
        if data.get('version') != '1.1' or not str(data.get('systemInfo')).startswith('OffShoot '):
            return None
        status = data.get('status', '').lower()
        destination = data['destination']['path']
        # Match local wall time in the OffShoot log filename for text-only
        # reports. The JSON companion has fractional seconds.
        stamp = datetime.fromisoformat(data['started']).replace(tzinfo=None)
        detail = data.get('reason')
    else:
        # OffShoot's summary comes before per-file statuses. Do not read the
        # whole manifest of a card or mistake a failed file for a failed card.
        with path.open('rb') as stream:
            header = stream.read(16384).decode('utf-8-sig', errors='replace').split('\n-- ', 1)[0]
        if not header.startswith('OffShoot '):
            return None
        fields = dict(re.findall(r'^([\w ]+):[ \t]*(.*)$', header, re.M))
        destination = fields['Destination'].strip()
        status = fields.get('Status', '').strip().lower()
        if re.match(r'^failed\b', status):
            status = 'failed'
        detail = header.partition('Status:')[2]
        match = re.search(r'(\d{4}-\d{2}-\d{2})[ _]at[ _](\d{2}\.\d{2}\.\d{2})', path.name)
        if not match:
            return None
        stamp = datetime.strptime(' '.join(match.groups()), '%Y-%m-%d %H.%M.%S')
    if not isinstance(destination, str) or not destination.startswith('/') or '\x00' in destination:
        return None
    return Path(destination), stamp, status, _reason(status, detail)


def _logs(directory):
    if directory.is_symlink() or not directory.is_dir():
        return
    for base, _, files in os.walk(directory):
        for name in files:
            path = Path(base) / name
            if path.suffix.lower() not in {'.json', '.txt'} or name.startswith('.'):
                continue
            try:
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_size > 64 * 1024 * 1024:
                    continue
                row = _read(path, info.st_size, info.st_mtime_ns, info.st_ino)
                if row:
                    yield (*row, path.suffix.lower() == '.txt')
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue


def _relative(project, destination, text_log):
    if '..' in destination.parts:
        return None
    if text_log and project.is_relative_to('/Volumes') and not destination.is_relative_to('/Volumes'):
        # OffShoot text logs omit the /Volumes prefix on external drives.
        destination = Path('/Volumes') / destination.relative_to('/')
    if project.is_relative_to('/System/Volumes/Data/Users') and destination.is_relative_to('/Users'):
        destination = Path('/System/Volumes/Data') / destination.relative_to('/')
    if project.is_relative_to('/private') and destination.parts[1:2] in [('var',), ('tmp',)]:
        destination = Path('/private') / destination.relative_to('/')
    if not destination.is_relative_to(project):
        return None
    rel = destination.relative_to(project)
    if len(rel.parts) != 2 or not re.fullmatch(r'\d{8}', rel.parts[0]) or rel.name.startswith('.'):
        return None
    return rel


def transfer_evidence(project):
    """Return ({day/card: failure reason}, {day/card with an unfinished log}).

    Bind full destination paths to this project, never a camera name or counter
    alone. A later retry replaces an earlier attempt. Conflicting outcomes at
    the same time are not evidence of failure.
    """
    project = Path(project).resolve(strict=True)
    latest = {}
    for directory in set(_directories(project)):
        for destination, started, status, reason, text_log in _logs(directory):
            rel = _relative(project, destination, text_log)
            if not rel:
                continue
            previous = latest.get(rel)
            if previous is None or started > previous[0]:
                latest[rel] = (started, status, reason)
            elif started == previous[0] and previous[1] != status:
                latest[rel] = (started, 'ambiguous', None)
    failed, active = {}, set()
    for rel, (_, status, reason) in latest.items():
        path = project / rel
        if status == 'success' or path.parent.is_symlink() or path.is_symlink() or not path.is_dir():
            continue
        if reason:
            failed[str(rel)] = reason
        else:
            active.add(str(rel))
    return failed, active


def failed_folders(project):
    return transfer_evidence(project)[0]
