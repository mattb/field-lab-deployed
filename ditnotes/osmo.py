"""Osmo analysis and direct camera preview playback."""
from contextlib import closing
import os
import re
from pathlib import Path
import sqlite3


def _companion(path, original):
    for ext in ('.LRF', '.lrf'):
        companion = path.with_suffix(ext)
        try:
            if (not companion.is_symlink() and companion.is_file() and companion.stat().st_size
                    and not companion.samefile(original)):
                return companion
        except OSError:
            continue


def _retired_paths(project, digest, retired):
    # Cleanup records already map each removed OSV to its exact content.
    # Resolve companions even for cleanups performed before this feature.
    db = project / '_DIT_NOTES' / 'project.sqlite3'
    if not retired or db.is_symlink() or db.parent.is_symlink():
        return
    try:
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=.1)) as conn:
            for asset in retired:
                row = conn.execute('SELECT relative_path FROM premiere_redirects WHERE asset=? AND content=?',
                                   (asset, digest)).fetchone()
                if row:
                    yield row[0]
    except sqlite3.Error:
        return


def _candidate(project, relative):
    name = Path(relative)
    if name.is_absolute() or '..' in name.parts or '_DIT_NOTES' in name.parts or name.suffix.lower() != '.osv':
        return None
    path = project / name
    # Do not follow a link on another card when selecting an input for AI.
    if os.path.realpath(path) == str(path):
        return path


def analysis_source(path):
    """Preserve the original identity. Only its LRF can feed media tools."""
    path = Path(path)
    return _companion(path, path) if path.suffix.lower() == '.osv' else path


def inventory_source(project, relative, records):
    """Borrow an LRF only from a verified copy on this primary."""
    from .library import _stat
    path = project / relative
    local = analysis_source(path)
    if local:
        return local
    if callable(records):
        records = records()  # Only read the inventory when the local LRF is missing.
    record = records.get(relative, {})
    digest = record.get('sha256')
    if not re.fullmatch('[0-9a-f]{64}', digest or '') or _stat(path) != record.get('stat'):
        return None
    retired = []
    for name, copy in records.items():
        if copy.get('sha256') != digest:
            continue
        retired.extend(copy.get('retired_ids', ()))
        if name == relative:
            continue
        other = _candidate(project, name)
        try:
            # Finder may have replaced the pair since this card was indexed.
            if other and _stat(other) == copy.get('stat'):
                match = _companion(other, path)
                if match and not match.samefile(other):
                    return match
        except OSError:
            continue
    for name in _retired_paths(project, digest, retired):
        other = _candidate(project, name)
        if other and not os.path.lexists(other):  # A reused path belongs to a new recording.
            match = _companion(other, path)
            if match:
                return match
    return None


def source_profile(base, audio, path):
    """Keep existing six-view results usable without rescanning a shoot."""
    from .audio_timecode import audio_profile
    if Path(path).suffix.lower() != '.osv':
        return audio_profile(base, audio)
    import hashlib
    return hashlib.sha256(f'{base}:osmo-cube-194-v1'.encode()).hexdigest()[:20]


def cube_filter(width):
    # Equatorial views followed by the reverse and both poles. No stretched
    # polar regions or subjects split across the edges of a single panorama.
    tile = max(2, width // 6 * 2)
    return ('v360=dfisheye:c3x2:ih_fov=194:iv_fov=194:out_forder=lfrbud:'
            f'w={tile*3}:h={tile*2}')


def serve_preview(handler, root, relative, query, head, state):
    if query == 'osmo=proxy':
        media = inventory_source(root, relative, lambda: state.read().get('paths', {}))
        if media:
            return handler._file(root, media.relative_to(root).as_posix(), head)
    handler.send_error(404)
