"""Extra cleanup rows from dated ingest folders. Never import unverified media."""
from collections import defaultdict, OrderedDict
import hashlib
import os
from pathlib import Path
import re
import threading

from .failed_transfers import transfer_evidence
from .library import MEDIA_EXTENSIONS, NOTES, _stat

PREVIEWS = {'.lrf', '.lrv'}
MOVIES = {'.mp4', '.mov', '.osv', '.m4v'}
EMPTY = hashlib.sha256(b'').hexdigest()
# Only unindexed candidates and their companion pairs need extra reads. Cache
# comparisons for this Library session. Deletion always compares bytes afresh.
_cache = OrderedDict()
_lock = threading.Lock()


def _fingerprint(path, info, cancel, progress):
    key = (path, tuple(info.items()))
    with _lock:
        if key in _cache:
            return _cache[key]
    digest = hashlib.sha256()
    done = 0
    with path.open('rb') as source:
        while block := source.read(2**20):
            if cancel.is_set():
                raise InterruptedError
            digest.update(block)
            done += len(block)
            progress('Checking possible copies (MB)', done // 1000000, info['size'] // 1000000)
    if info != _stat(path):
        raise ValueError('A recording changed during the check. Try again after the transfer finishes.')
    value = digest.hexdigest()
    with _lock:
        _cache[key] = value
        if len(_cache) > 8192:
            _cache.popitem(last=False)
    return value


def disk_id(path, info, anchor, retained):
    return (
        'disk-'
        + hashlib.sha256(
            repr((path, sorted(info.items()), anchor, sorted(retained.items()))).encode()
        ).hexdigest()
    )


def card(rel):
    return '/'.join(Path(rel).parts[:2])


def _earlier(keep, copy, times):
    from .duplicates import _order

    # Failed cards may lack transfer timestamps. Compare their numbered
    # folders instead of treating a missing time as midnight.
    order_times = times if card(keep) in times and card(copy) in times else {}
    return _order(keep, order_times) < _order(copy, order_times)


def _walk(project, active, cancel, progress):
    device = project.stat().st_dev

    def failed(error):
        raise error

    count = 0
    for root, dirs, files in os.walk(project, onerror=failed):
        if cancel.is_set():
            raise InterruptedError
        path = Path(root)
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith('.')
            and d.casefold() != NOTES.casefold()
            and (path != project or re.fullmatch(r'[0-9]{8}', d))
            and str((path / d).relative_to(project)) not in active
            and not (path / d).is_symlink()
            and (path / d).stat().st_dev == device
        ]
        if path == project:
            continue
        for name in files:
            p = path / name
            if name.startswith('.') or p.suffix.lower() not in MEDIA_EXTENSIONS | PREVIEWS:
                continue
            if p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1 or p.stat().st_dev != device:
                continue
            count += 1
            yield str(p.relative_to(project)), _stat(p)
        progress('Checking card folders', count, 0)


def extras(project, records, times, groups, redirects, cancel, progress):
    from .duplicates import DIGEST, _order

    failed, active = transfer_evidence(project)
    files = dict(_walk(project, active, cancel, progress))
    originals = {}
    by_size = defaultdict(list)
    by_name = defaultdict(list)
    previews = defaultdict(list)
    movies = defaultdict(list)
    for rel, info in files.items():
        path = Path(rel)
        stem = str(path.with_suffix('')).casefold()
        if path.suffix.lower() in PREVIEWS:
            previews[stem].append(rel)
            continue
        if path.suffix.lower() in MOVIES:
            movies[stem].append(rel)
        record = records.get(rel)
        if (
            info['size']
            and record
            and record.get('stat') == info
            and DIGEST.fullmatch(record.get('sha256') or '')
        ):
            originals[rel] = record['sha256']
    # Only point at the retained indexed copy, never another removal target.
    for rel in sorted(originals, key=lambda r: _order(r, times)):
        by_size[files[rel]['size']].append(rel)
        by_name[Path(rel).name.casefold()].append(rel)
    linked = {
        c['path']: (g['copies'][0]['path'], c['asset'])
        for g in groups
        for c in g['copies']
        if c['delete']
    }
    retired = {str(Path(r['path']).with_suffix('')).casefold(): r['keep'] for r in redirects}
    eligible = set(originals) - linked.keys()
    result = []

    def digest(rel):
        return _fingerprint(project / rel, files[rel], cancel, progress)

    def add(rel, keep, kind, value, anchor, reason, parent=None):
        def row(path, delete):
            # A replaced file at the same path is a new selection.
            return dict(
                asset=disk_id(path, files[path], anchor, files[anchor]),
                path=path,
                size=files[path]['size'],
                available=True,
                delete=delete,
            )

        original, copy = row(keep, False), row(rel, True)
        copy.update(reason=reason, parent=parent)
        result.append(
            dict(
                category=kind,
                anchor=anchor,
                keep=original['asset'],
                digest=value,
                copies=[original, copy],
                size=copy['size'],
                notes=0,
            )
        )
        return copy['asset']

    def reason_for(rel, default):
        return ('Failed transfer · ' + failed[card(rel)]) if card(rel) in failed else default

    for rel, info in files.items():
        if rel in records or Path(rel).suffix.lower() in PREVIEWS:
            continue
        if info['size']:
            possible = [
                r
                for r in by_size[info['size']]
                if r in eligible and (card(rel) in failed or _earlier(r, rel, times))
            ]
            if not possible:
                continue
            value = digest(rel)
            keep = next((r for r in possible if originals[r] == value), None)
            kind = 'recording'
        elif card(rel) in failed:
            keep = next((r for r in by_name[Path(rel).name.casefold()] if r in eligible), None)
            value, kind = EMPTY, 'empty'
        else:
            continue
        if keep:
            asset = add(rel, keep, kind, value, keep, reason_for(rel, 'Outside the Library'))
            linked[rel] = (keep, asset)

    for stem, paths in previews.items():
        if len(paths) != 1 or len(movies[stem]) > 1:
            continue
        rel = paths[0]
        movie = next(iter(movies[stem]), None)
        parent = None
        if movie:
            if movie not in linked:
                continue
            anchor, parent = linked[movie]
            reason = 'Matching camera preview'
        elif stem in retired:
            anchor = retired[stem]
            reason = 'Earlier cleanup'
        elif card(rel) in failed:
            candidates = [r for ext in MOVIES for r in by_name[Path(stem).name + ext] if r in eligible]
            if len(candidates) != 1:
                continue
            anchor = candidates[0]
            reason = 'Matching camera preview'
        else:
            continue
        if anchor not in eligible:
            continue
        keep_stem = str(Path(anchor).with_suffix('')).casefold()
        matches = previews[keep_stem]
        if len(matches) != 1 or len(movies[keep_stem]) != 1:
            continue
        keep = matches[0]
        if (
            keep == rel
            or not files[keep]['size']
            or Path(keep).suffix.lower() != Path(rel).suffix.lower()
        ):
            continue
        if files[rel]['size'] == 0 and card(rel) in failed:
            value, kind = EMPTY, 'empty'
        elif files[rel]['size'] == files[keep]['size'] and digest(rel) == digest(keep):
            value, kind = digest(rel), 'preview'
        else:
            continue
        add(rel, keep, kind, value, anchor, reason_for(rel, reason), parent)
    return result
