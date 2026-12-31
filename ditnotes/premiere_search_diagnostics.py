"""On-demand, read-only Premiere search evidence. No Adobe or media access required."""
import collections
import contextlib
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

_BUSY = threading.Lock()
_FIELDS = {'tag': 'FieldLabTagIds', 'person': 'FieldLabPersonIds'}


def collect(project, *, timeout=6):
    # Never wait on a stalled external drive past the Library's download deadline.
    if not _BUSY.acquire(False):
        return {'state': 'busy'}
    try:
        process = subprocess.run([sys.executable, '-I', __file__, str(project)],
                                 timeout=timeout, capture_output=True, check=True)
        return json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        return {'state': 'timeout'}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {'state': 'unavailable'}
    finally:
        _BUSY.release()


def _sample(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {'state': 'absent'}
    except OSError:
        return {'state': 'inaccessible'}
    return dict(state='file' if stat.S_ISREG(info.st_mode) else 'other',
                bytes=info.st_size, modified=info.st_mtime)


def _cache(path, guid):
    # Observed Premiere 27 naming convention. A miss here does not prove a bad cache.
    folder = Path.home()/'Library/Application Support/Adobe/Common/Metadata Cache'
    name = path.stem + guid + '.prmdc2'
    return {'database': _sample(folder/name), 'wal': _sample(folder/(name+'-wal'))}


def _items(source):
    # Keep only one top-level object in memory. Do not retain transcript or edit data.
    parser = ET.iterparse(source, events=('start', 'end'))
    _, root = next(parser)
    if root.tag != 'PremiereData':
        raise ValueError()
    depth = 0
    for event, obj in parser:
        if event == 'start':
            depth += 1
        else:
            if depth == 1:
                if source.tell() > 384 * 1024**2:
                    raise OverflowError()
                yield obj
                root.clear()
            depth -= 1


def _compare(kind, fields, assets, bins, examples):
    rows = [(token, members) for token, members in bins if token.startswith('FL'+kind.upper()+'_')]
    totals = dict(bins=len(rows), exact=0, expected=0, matched=0, missing=0, unexpected=0)
    by_token = collections.defaultdict(list)
    for token, members in rows:
        expected = fields.get(token, set())
        by_token[token].append(members)
        totals['exact'] += expected == members
        totals['expected'] += len(expected)
        totals['matched'] += len(expected & members)
        totals['missing'] += len(expected - members)
        totals['unexpected'] += len(members - expected)
    totals['tokens_without_bin'] = len(fields.keys() - by_token.keys())
    # Use full IDs internally. Never conflate duplicate masters or same-name bins.
    outcomes = collections.Counter()
    for row in examples[:24]:
        if row.get('reason') != 'missing':
            continue
        token = 'FL'+kind.upper()+'_'+row['id'].encode('utf-16-be').hex()+'_END'
        clips = assets.get(row.get('asset_id'), set())
        if len(clips) != 1 or len(by_token[token]) != 1:
            outcomes['unresolved'] += 1
        elif not clips <= fields.get(token, set()):
            outcomes['field_missing'] += 1
        elif clips <= by_token[token][0]:
            outcomes['in_saved_bin'] += 1
        else:
            outcomes['field_present_bin_missing'] += 1
    totals['panel_missing_sample'] = dict(outcomes)
    return totals


def _managed(kind, readback, owned, fields, bins):
    """Compare only the same clip and bin IDs as the panel's last saved snapshot.

    A correct field with a stale query result warrants search repair. A changed
    field, deleted bin or ambiguous master calls for no cache action.
    """
    key, collection = ('tags', 'bins') if kind == 'tag' else ('people', 'person_bins')
    expected = collections.defaultdict(set)
    known = {}
    for asset in readback.get('assets', []):
        if key not in asset:
            continue
        identity = asset['asset_id']
        clips = owned.get(identity, set())
        if len(clips) == 1:
            known[next(iter(clips))] = identity
        for entry in asset[key]:
            expected[entry['id']].add(identity)

    totals = dict(bins=0, exact=0, expected=0, matched=0, missing=0, unexpected=0, unavailable=0)
    # The panel keeps empty Search Bins in the layout after their last
    # assignment moves. Check these for stale hits too, unless the editor
    # removed or changed the query. An active entry supersedes its layout.
    id_key = kind+'_id'
    layout = 'tag_layout' if kind == 'tag' else 'people_layout'
    active = {row[id_key]: row for row in readback.get(collection, [])}
    retained = {row[id_key]: row for row in (readback.get(layout) or {}).get(key, [])
                if row.get(id_key) and row[id_key] not in expected}
    for identity, row in (retained | active).items():
        token = 'FL'+kind.upper()+'_'+identity.encode('utf-16-be').hex()+'_END'
        saved = bins.get(row.get('native_id'))
        if identity not in active and (not saved or saved[0] != token):
            continue
        wanted = expected[identity]
        totals['bins'] += 1
        totals['expected'] += len(wanted)
        if not saved or saved[0] != token:
            totals['unavailable'] += max(len(wanted), 1)
            continue
        tagged = {known[u] for u in fields.get(token, ()) if u in known}
        found = {known[u] for u in saved[1] if u in known}
        totals['exact'] += wanted == tagged == found
        totals['matched'] += len(wanted & tagged & found)
        totals['missing'] += len((wanted & tagged) - found)
        totals['unexpected'] += len(found - tagged - wanted)
        totals['unavailable'] += len(wanted ^ tagged)
    return totals


def inspect_saved(path, summary, receipt=None):
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or path.suffix.lower() != '.prproj':
        return {'state': 'unsupported'}
    result = dict(state='read', modified=before.st_mtime, bytes=before.st_size,
                  cache={'state': 'unknown_layout'})
    fields = {k: collections.defaultdict(set) for k in _FIELDS}
    assets = collections.defaultdict(set)
    owner = (receipt or {}).get('project_id')
    owned = collections.defaultdict(set)
    queries, bins = {}, []
    edited_queries = set()
    guid = None
    with gzip.open(path, 'rb') as source:
        for obj in _items(source):
            if obj.tag == 'Project' and obj.get('ObjectID'):
                value = obj.findtext('.//MZ.Project.GUID', '')
                if re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', value):
                    guid = value
                    start = time.monotonic()
                    first = _cache(path, guid)
            elif obj.tag == 'ClipProjectItem' and (uid := obj.get('ObjectUID')):
                if asset := obj.findtext('.//FieldLabAssetId'):
                    assets[asset].add(uid)
                    if owner and obj.findtext('.//FieldLabProjectId') == owner:
                        owned[asset].add(uid)
                for kind, key in _FIELDS.items():
                    for token in obj.findtext('.//'+key, '').strip('\u200b').split():
                        if token.startswith('FL'+kind.upper()+'_'):
                            fields[kind][token].add(uid)
            elif obj.tag == 'QueryDefinition' and obj.get('ObjectID'):
                queries[obj.get('ObjectID')] = obj.findtext('Operand') or ''
                if obj.findtext('Operator', '0') != '0' or obj.findtext('IsEnabled', 'true') != 'true':
                    edited_queries.add(obj.get('ObjectID'))
            elif obj.tag == 'SmartBinProjectItem':
                query = obj.find('QueryDefinition')
                bins.append((obj.get('ObjectUID'), query.get('ObjectRef') if query is not None else None,
                             {i.get('ObjectURef') for i in obj.iter('Item')}))
    if guid:
        last = _cache(path, guid)
        result['cache'] = dict(state='sampled', first=first, last=last,
                               changed=last != first, seconds=round(time.monotonic()-start, 3))
    after = path.stat()
    if not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns or before.st_size != after.st_size:
        return {'state': 'changed_during_read'}
    resolved = [(queries.get(ref, ''), members) for _, ref, members in bins]
    result['unresolved_queries'] = sum(not token for token, _ in resolved)
    result['saved_bins'] = {kind: _compare(kind, fields[kind], assets, resolved,
                              summary.get('bin_membership', {}).get(kind, {}).get('examples', []))
                            for kind in _FIELDS}
    if owner and receipt.get('readback'):
        by_id = {uid: (queries.get(ref), members) for uid, ref, members in bins
                 if uid and ref not in edited_queries}
        try:
            result['managed_bins'] = {kind: _managed(kind, receipt['readback'], owned, fields[kind], by_id)
                                      for kind in _FIELDS}
        except (KeyError, TypeError, AttributeError):
            # Older receipts can lack stable IDs. Still export the file evidence.
            result['managed_unavailable'] = True
    if not assets and not any(group['bins'] for group in result['saved_bins'].values()):
        result['state'] = 'no_field_lab_data'
    return result


def diagnose(project):
    db = project/'_DIT_NOTES/project.sqlite3'
    if not db.is_file() or db.is_symlink():
        return {'state': 'no_journal'}
    try:
        with contextlib.closing(sqlite3.connect(db.absolute().as_uri()+'?mode=ro', uri=True, timeout=.25)) as conn:
            conn.execute('BEGIN')
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_config'").fetchone():
                return {'state': 'unpaired'}
            pair = conn.execute('SELECT value FROM premiere_bridge_config WHERE id=1').fetchone()
            if not pair:
                return {'state': 'unpaired'}
            pairing = json.loads(pair[0])
            path = Path(pairing['native_project_path'])
            row = conn.execute("SELECT value FROM premiere_bridge_meta WHERE key='summary'").fetchone()
            summary = json.loads(row[0]) if row else {}
            receipt = None
            if pairing.get('project_id') and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='premiere_bridge_operations'").fetchone():
                saved = conn.execute("SELECT receipt FROM premiere_bridge_operations WHERE "
                                     "status='saved' AND operation_kind='snapshot' "
                                     "ORDER BY revision DESC LIMIT 1").fetchone()
                if saved and saved[0]:
                    packet = json.loads(saved[0])
                    if packet.get('project_id') == pairing['project_id']:
                        receipt = packet
    except sqlite3.Error:
        return {'state': 'journal_unavailable'}
    summary = summary if isinstance(summary, dict) else {}
    # Keep the last snapshot available even after a restart or a drive disconnect.
    panel = {k: summary[k] for k in ('revision', 'saved_at')
             if type(summary.get(k)) in (float, int)}
    for kind in _FIELDS:
        counts = summary.get('bin_membership', {}).get(kind, {})
        if counts:
            panel[kind] = {k: counts[k] for k in ('expected', 'matched', 'unexpected', 'missing', 'unavailable')
                           if type(counts.get(k)) is int}
    try:
        result = inspect_saved(path, summary, receipt)
    except FileNotFoundError:
        result = {'state': 'project_unavailable'}
    except OverflowError:
        result = {'state': 'size_limit'}
    except (OSError, EOFError, ET.ParseError, ValueError):
        result = {'state': 'unreadable'}
    result['panel_snapshot'] = panel
    return result


if __name__ == '__main__':
    print(json.dumps(diagnose(Path(sys.argv[1]))))
