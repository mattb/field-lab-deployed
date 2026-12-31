"""Offline, project-bound Premiere synchronization journal.

No Adobe process or source media is modified here. The UXP adapter consumes
immutable typed snapshots, reports native readback, then explicitly acknowledges
that Premiere saved. SQLite is authoritative; JSON files are replayable exchange
projections, never a second queue. Runtime needs no model, agent or network.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
from pathlib import Path
import secrets
import threading
import time
import uuid
from urllib.parse import unquote

from .atomic import atomic_json
from .diagnostics import search_repair_counts, transcript_counts
from .ingest_events import DATA_VOLUME
from .project_store import ProjectStore
from .premiere_transcript import project_transcript, transcript_summary

PROTOCOL = 1
# Bump when deterministic metadata/native mappings change, even if the source
# catalog and human edits do not. This is independent of AI inference profiles:
# a bridge upgrade reprojects metadata rather than re-running expensive models.
# Version 4 is reserved for legacy relink operations. Version 5 retries
# missing People and Tag membership even on an otherwise unchanged catalog.
PREMIERE_PROJECTION_VERSION = 5
RELINK_TIMEOUT = 90
MAX_ASSETS = 10000
MAX_RECEIPT_BYTES = 128 * 1024 * 1024
LEGACY_GUID_ERROR = 'The paired project was replaced by a different Premiere project'


def _legacy_guid_failure(packet):
    # Old UXP builds send either the exception text or its multiline stack.
    message = packet.get('message')
    return (packet.get('status') == 'error' and 'identity' not in packet
            and not packet.get('readback') and isinstance(message, str)
            and message.partition('\n')[0].strip().removeprefix('Error: ') == LEGACY_GUID_ERROR)



def _outdated_panel(packet):
    return (packet.get('status') == 'error' and not packet.get('readback')
            and str(packet.get('message')).partition('\n')[0].strip().removeprefix('Error: ')
            == 'Unsupported native projection version')


def _retryable_snapshot(packet):
    """Known queue blockers from earlier panels, replayed once by this bridge."""
    if _legacy_guid_failure(packet) or _outdated_panel(packet):
        return True
    message = packet.get('message')
    if packet.get('status') == 'error' and isinstance(message, str):
        reason = message.partition('\n')[0].strip().removeprefix('Error: ')
        if reason.startswith(('Import interrupted. Retry sync to pick up the remaining clips.',
                              'Import could not be read back:', 'Metadata readback failed for ',
                              'Native transcript readback failed for ', 'Marker readback failed:')):
            return True
    identity = packet.get('identity')
    if packet.get('status') == 'error' and isinstance(identity, dict):
        return (identity.get('decision') == 'changed' or
                (identity.get('decision') == 'mismatch' and identity.get('path_matches') is True
                 and 'issues' not in identity and not packet.get('readback')))
    return (packet.get('status') == 'conflict' and isinstance(message, str)
            and (message in ('Your Premiere edits are unchanged.', 'Premiere edits need review')
                 or message.startswith('Native Search Bin membership needs validation:')))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _seconds(value, duration):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('Invalid source time')
    if value < 0 or value > duration + .001:
        raise ValueError('Source time exceeds clip duration')
    return float(value)


def _range(start, end, duration):
    start = _seconds(start, duration)
    end = start if end is None else _seconds(end, duration)
    if end < start:
        raise ValueError('Source range is reversed')
    return start, end


def _premiere_path(path):
    """Premiere and Finder address the Mac's Data/Users firmlink as /Users."""
    users = DATA_VOLUME / 'Users'
    if path.is_relative_to(users) and users.is_dir() and users.samefile('/Users'):
        return Path('/Users') / path.relative_to(users)
    return path


def _local_path(project, relative):
    if not isinstance(relative, str) or not relative or '\x00' in relative:
        raise ValueError('Invalid media path')
    path = project / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts:
        raise ValueError('Media must be inside this project')
    # A mounted/linked outside source must not gain authority through a manifest.
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(project) or not resolved.is_file():
        raise ValueError('Media must be a regular file inside this project')
    return str(resolved)


def _baseline(row):
    if not row:
        return None
    readback = json.loads(row['receipt']).get('readback')
    if readback and not readback.get('transcript_repair') and any(
            isinstance(issue, dict) and issue.get('step') == 'transcript_read'
            for issue in readback.get('metadata_issues') or []):
        readback['needs_transcript_repair'] = True
    # The native manifest owns conflict detection. For large libraries only
    # retain source and bin identities so later edits target the same items.
    if readback and len(row['receipt']) > 256 * 1024:
        # A skipped master is not evidence of identity, but neither is it
        # a new import. Preserve this distinction after compacting a large save.
        keys = ('native_project_guid', 'skipped_assets', 'skipped_aliases', 'imported_assets',
                'absent_assets', 'skipped_bins', 'bins', 'tag_layout', 'people_layout', 'bin_membership',
                'search_refresh', 'needs_transcript_repair', 'transcript_repair', 'transcript_counts')
        return {key: readback[key] for key in keys if key in readback} | {
            'assets': [{k:a[k] for k in ('asset_id', 'path', 'membership_only', 'reason', 'transcript_deferred') if k in a}
                       for a in readback['assets']]}
    return readback


def _prior_paths(db, baseline, history=None):
    # An older panel could save a new master before its metadata write failed.
    # Only a confirmed import or a verified readback establishes its path.
    # Include aliases by their original IDs. Never infer an import from a skip.
    wanted = {a['asset_id'] for key in ('skipped_assets', 'skipped_aliases')
              for a in (baseline or {}).get(key, []) if a['reason'] == 'metadata'}
    if not wanted:
        return history
    # Scan older saves just once for a persistent issue. Key the in-memory
    # result to the immutable receipt and check newer saves first.
    cached_id, cached = history or (None, {})
    latest, requested = None, wanted.copy()
    paths = {}
    for op, revision, receipt in db.execute("""SELECT operation_id,revision,receipt FROM premiere_bridge_operations
            WHERE status IN ('saved','unchanged') AND operation_kind='snapshot'
            ORDER BY revision DESC"""):
        latest = latest or op
        if op == cached_id:
            paths.update({key:cached[key] for key in wanted if cached.get(key)})
            wanted.difference_update(cached)
            if not wanted:
                break
        report = json.loads(receipt)['readback']
        paths.update({a['asset_id']:a['path'] for a in report['assets'] if a['asset_id'] in wanted})
        imported = wanted.intersection(report.get('imported_assets', []))
        if imported:
            payload = db.execute('SELECT payload FROM premiere_bridge_operations WHERE revision=?',
                                 (revision,)).fetchone()[0]
            paths.update({a['asset_id']:a['path'] for a in json.loads(payload)['assets']
                          if a['asset_id'] in imported})
        wanted.difference_update(paths)
        if not wanted:
            break
    if paths:
        baseline['prior_paths'] = paths
    return latest, {key:paths.get(key) for key in requested}


def _latest_baseline(db, saved):
    # A pass with no verified masters can still have imported new footage.
    # Keep the last verified identities and overlay the latest exceptions.
    baseline = _baseline(saved)
    held = db.execute("""SELECT receipt FROM premiere_bridge_operations
        WHERE status='unchanged' AND revision>? ORDER BY revision DESC LIMIT 1""",
        (saved['revision'] if saved else 0,)).fetchone()
    if held:
        current = _baseline(held)
        if baseline is None:
            if current.get('imported_assets'):
                return current
            # A second metadata-only retry may leave the first import intact.
            baseline = _baseline(db.execute("""SELECT receipt FROM premiere_bridge_operations
                WHERE status='unchanged' AND json_array_length(receipt,'$.readback.imported_assets')>0
                ORDER BY revision DESC LIMIT 1""").fetchone())
            if not baseline:
                return current if current.get('needs_transcript_repair') else None
        # The latest pass may have held every clip. Use its transcript
        # outcome so we neither overlook that pass nor replay an older one.
        if current.get('needs_transcript_repair'):
            baseline['needs_transcript_repair'] = True
        else:
            baseline.pop('needs_transcript_repair', None)
        for key in ('skipped_assets', 'skipped_aliases', 'skipped_bins', 'absent_assets'):
            baseline[key] = current.get(key, [])
        if current.get('imported_assets'):
            baseline['imported_assets'] = current['imported_assets']
    return baseline


def _snapshot_exceptions(readback, projected_assets, *, is_snapshot, unchanged=False):
    """Account for deliberate exceptions separately from verified native clips."""
    skipped = set()
    for key in ('skipped_assets', 'skipped_aliases'):
        rows = readback.get(key, [])
        if not isinstance(rows, list):
            raise ValueError('Invalid Premiere exception list')
        if not rows:
            continue
        if (not is_snapshot or not isinstance(readback.get('native_project_guid'), str)
                or not readback['native_project_guid'].strip()):
            raise ValueError('Only a Premiere snapshot can leave clips unchanged')
        allowed = projected_assets if key == 'skipped_assets' else {
            alias['asset_id'] for a in projected_assets.values() for alias in a.get('native_aliases', [])}
        seen = set()
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get('asset_id'), str)
                    or row['asset_id'] not in allowed or row['asset_id'] in seen
                    or row.get('reason') not in ('missing', 'path', 'duplicate', 'owner', 'edited',
                                                 'ambiguous', 'offline', 'metadata', 'alias', 'import')):
                raise ValueError('Unexpected Premiere clip exception')
            seen.add(row['asset_id'])
        if key == 'skipped_assets':
            skipped = seen
    imports = readback.get('imported_assets', [])
    if (not isinstance(imports, list) or any(not isinstance(i, str) or i not in projected_assets for i in imports)
            or len(set(imports)) != len(imports) or (imports and not is_snapshot)):
        raise ValueError('Unexpected Premiere import list')
    bins = readback.get('skipped_bins', [])
    if not isinstance(bins, list) or any(not isinstance(b, dict) or not isinstance(b.get('name'), str) for b in bins):
        raise ValueError('Unexpected Premiere bin list')
    if unchanged and (not skipped or len(skipped) != len(projected_assets)):
        raise ValueError('An unchanged snapshot must account for every skipped clip')
    if skipped and len(skipped) == len(projected_assets) and not unchanged:
        raise ValueError('No Premiere clips were confirmed')
    return skipped


def _incomplete_search(base):
    return any(counts.get('missing') or counts.get('unavailable') or counts.get('unexpected')
               for counts in (base or {}).get('bin_membership', {}).values())


def _needs_search_refresh(base):
    # Older panels read the bins without refreshing stale matches. One
    # attempt by a capable panel is enough, even if some are still missing.
    return (base and not base.get('search_refresh') and
            any(c.get('missing') or c.get('unexpected') for c in base.get('bin_membership', {}).values()))


def _can_retry_clips(base):
    return (any(base.get(key) for key in ('skipped_assets', 'skipped_aliases', 'skipped_bins'))
            or any(a.get('membership_only') or a.get('transcript_deferred') for a in base['assets'])
            or any(transcript_counts(base.get('transcript_counts')).get(k) for k in ('unreadable', 'import', 'verify', 'missing'))
            or _incomplete_search(base))


def _summary(assets, revision, saved_at, readback, offline=()):
    skipped = {a['asset_id'] for a in readback.get('skipped_assets', [])}
    skipped_bins = {b['name'] for b in readback.get('skipped_bins', []) if b.get('kind') != 'person'}
    result = {'clips': len(assets) - len(skipped),
              'tag_bins': len({t['id'] for a in assets if a['asset_id'] not in skipped for t in a['tags'] if t['name'] not in skipped_bins}),
              'saved_at': saved_at, 'revision': revision}
    # The editor may have removed or moved a bin since the last save.
    if 'tag_layout' in readback and isinstance(readback.get('bins'), list):
        result['tag_bins'] = len(readback['bins'])
    if isinstance(readback.get('person_bins'), list):
        result['person_bins'] = len(readback['person_bins'])
    for key in ('skipped_assets', 'skipped_aliases'):
        if readback.get(key):
            sources = assets if key == 'skipped_assets' else [
                alias for a in assets for alias in a.get('native_aliases', [])]
            paths = {a['asset_id']: a['relative_path'] for a in sources}
            result[key] = [dict(asset_id=r['asset_id'], reason=r['reason'], name=paths[r['asset_id']])
                           for r in readback[key]]
    if counts := transcript_counts(readback.get('transcript_counts')):
        result['transcript_counts'] = counts
    if repair := search_repair_counts(readback.get('search_repair')):
        result['search_repair'] = repair
    partial = [a for a in readback.get('assets', []) if a.get('membership_only')]
    if partial or readback.get('metadata_issues') or readback.get('bin_membership'):
        paths = {a['asset_id']: a['relative_path'] for a in assets}
        paths.update({alias['asset_id']: alias['relative_path'] for a in assets for alias in a.get('native_aliases', [])})
        if partial:
            result['membership_only'] = [dict(asset_id=a['asset_id'], reason=a['reason'], name=paths[a['asset_id']])
                                         for a in partial]
        if readback.get('metadata_issues'):
            result['metadata_issues'] = [dict(issue, name=paths[issue['asset_id']])
                                         for issue in readback['metadata_issues']
                                         if isinstance(issue, dict) and issue.get('asset_id') in paths]
        if readback.get('bin_membership'):
            result['bin_membership'] = {}
            for kind, field in (('tag', 'tags'), ('person', 'people')):
                counts = readback['bin_membership'].get(kind)
                if counts:
                    names = {b['id']: b['name'] for a in assets for b in a.get(field, [])}
                    result['bin_membership'][kind] = dict(counts, examples=[
                        dict(issue, name=paths.get(issue.get('asset_id')), bin_name=names.get(issue.get('id')))
                        for issue in counts.get('examples', [])])
    if offline:
        result.setdefault('skipped_assets', []).extend(offline)
    for key in ('skipped_bins', 'imported_assets'):
        if readback.get(key):
            result[key] = readback[key]
    return result


CHECK_CLIP = ('Open the clip in Premiere and check its link. In the Library, choose '
              'Update Premiere, then try opening the result again.')


def _unavailable(readback):
    # Changed notes or markers still identify a navigable source.
    return {item['asset_id'] for item in (readback or {}).get('skipped_assets', [])
            if item['reason'] != 'edited'}


def _cancel_unavailable_commands(db, readback, revision, now):
    unavailable = _unavailable(readback)
    if not unavailable:
        return
    # A command behind another snapshot will see that snapshot’s results.
    for op, kind, ranges in db.execute("""SELECT operation_id,operation_kind,json_extract(payload,'$.command.ranges')
            FROM premiere_bridge_operations WHERE revision>? AND status='queued' ORDER BY revision""",
            (revision,)).fetchall():
        if kind == 'snapshot':
            break
        if kind != 'command' or not any(r['asset_id'] in unavailable for r in json.loads(ranges)):
            continue
        db.execute("UPDATE premiere_bridge_operations SET status='cancelled',updated_at=? WHERE operation_id=?", (now,op))
        db.execute("""INSERT INTO premiere_bridge_events(operation_id,event_type,payload,created_at)
            VALUES(?,'cancelled',?,?)""", (op, canonical(dict(operation_id=op,reason=CHECK_CLIP,code='source_unavailable',cancelled_at=now)), now))


def _record_sources(db, assets):
    db.executemany("INSERT OR IGNORE INTO premiere_sources VALUES(?,?)",
                   ((item['asset_id'],item['path']) for item in assets))


def _projection_indexes(db):
    db.execute("CREATE TABLE IF NOT EXISTS premiere_sources(asset TEXT,path TEXT,PRIMARY KEY(asset,path))")
    db.execute("CREATE TABLE IF NOT EXISTS premiere_aliases(asset TEXT PRIMARY KEY,content TEXT,relative_path TEXT)")
    db.execute("CREATE INDEX IF NOT EXISTS premiere_queue ON premiere_bridge_operations(status,revision)")
    if not db.execute("SELECT 1 FROM premiere_bridge_meta WHERE key='sources_seeded'").fetchone():
        for row in db.execute("SELECT payload FROM premiere_bridge_operations WHERE operation_kind='snapshot'"):
            _record_sources(db,json.loads(row[0])['assets'])
        db.execute("INSERT INTO premiere_bridge_meta VALUES ('sources_seeded','1')")
    for action in ('INSERT','UPDATE'):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS premiere_dirty_{action} AFTER {action}
            ON premiere_bridge_operations BEGIN
            UPDATE premiere_bridge_meta SET value=CAST(value AS INTEGER)+1 WHERE key='generation'; END""")
    db.execute("INSERT OR IGNORE INTO premiere_bridge_meta VALUES('generation','1')")


def _redirects(db, catalog):
    # Only the live shoot inventory can supply trusted external microphone roots.
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_redirects'").fetchone():
        yield from db.execute('SELECT asset,content,relative_path,keeper FROM premiere_redirects ORDER BY asset')
    yield from getattr(catalog, 'premiere_redirects', ())


def _retire_stale_requests(db, catalog, project):
    """Replace stale projections on the next tick, retaining immutable attempt evidence.

    Cleanup commits a wake-up marker with the redirects. A remote microphone
    can also disappear while its camera project's journal is already running.
    Run inside the existing store transaction, once per cleanup or mic change.
    """
    external = getattr(catalog, 'premiere_redirects', ())
    signature = digest(external) if external else None
    markers = dict(db.execute("SELECT key,value FROM premiere_bridge_meta WHERE key IN ('redirect_refresh','remote_redirects')"))
    if 'redirect_refresh' not in markers and (not signature or signature == markers.get('remote_redirects')):
        return
    db.execute("DELETE FROM premiere_bridge_meta WHERE key='redirect_refresh'")
    if signature:
        db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('remote_redirects',?)", (signature,))
    retired = {asset for asset, _, _, _ in _redirects(db, catalog)}
    # The catalog may have been read just before cleanup committed. Keep a
    # restored ID live only if its file actually exists on the right volume.
    for item in catalog.get('assets', []):
        if item['id'] in retired:
            mic = getattr(catalog, 'microphones', {}).get(item['id'])
            if (Path(mic[0] if mic else project) / item['relative_path']).is_file():
                retired.remove(item['id'])
    pending = db.execute("""SELECT operation_id,operation_kind,payload FROM premiere_bridge_operations
        WHERE status NOT IN ('saved','cancelled','unchanged') ORDER BY revision""").fetchall()
    imported = None
    unavailable = set(retired)
    for op, kind, payload in pending:
        request = json.loads(payload)
        # Commands carry the entire library for context. Only their actual
        # ranges are dependencies. Never replay potentially edited sequences
        # under a new operation ID or discard unrelated commands.
        sources = request['command']['ranges'] if kind == 'command' else request['assets']
        if not any(a['asset_id'] in (unavailable if kind=='command' else retired) for a in sources):
            continue
        if kind == 'snapshot':
            # A queued command can also rely on a brand new master that
            # only this superseded snapshot was going to create.
            if imported is None:
                saved = db.execute("""SELECT payload FROM premiere_bridge_operations
                    WHERE status='saved' AND operation_kind='snapshot' ORDER BY revision DESC LIMIT 1""").fetchone()
                imported = {a['asset_id'] for a in json.loads(saved[0])['assets']} if saved else set()
            unavailable.update(a['asset_id'] for a in sources if a['asset_id'] not in imported)
        reason = ('A duplicate was removed. Open the result again after Premiere syncs.'
                  if kind == 'command' else 'Refreshing Premiere links after duplicate cleanup.')
        now = time.time()
        db.execute("UPDATE premiere_bridge_operations SET status='cancelled',updated_at=? WHERE operation_id=?", (now,op))
        db.execute("""INSERT INTO premiere_bridge_events(operation_id,event_type,payload,created_at)
            VALUES(?,'cancelled',?,?)""", (op, canonical(dict(operation_id=op,reason=reason,cancelled_at=now)), now))
    db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('redirect_snapshot','1')")


def _synced_takes(source_assets, assets):
    """Resolve Library overlaps to the same masters retained after duplicate cleanup."""
    originals = {a['id']: a for a in source_assets}
    exported = {a['asset_id']: a for a in assets}
    keepers = {a['content_id']: a['id'] for a in source_assets
               if a.get('copy_rank') == 0 and a['id'] in exported and not a.get('provisional')}
    ids = {}
    for item in source_assets:
        key = keepers.get(item.get('content_id'), item['id']) if item.get('copy_rank') else item['id']
        if key in exported:
            for original in [item['id'], *item.get('retired_ids', [])]:
                ids[original] = key

    grouped = {}
    for item in source_assets:
        camera = exported.get(ids.get(item['id']))
        if not camera or camera['kind'] != 'video' or Path(camera['path']).suffix.lower() not in ('.mov','.mp4'):
            continue
        for link in item.get('synced_audio', []):
            mic = exported.get(ids.get(link.get('asset_id')))
            if not mic or mic['kind'] != 'audio' or Path(mic['path']).suffix.lower() not in ('.wav','.wave'):
                continue
            values = [link.get(k) for k in ('start', 'end', 'offset_seconds')]
            if not all(type(x) in (int, float) and math.isfinite(x) for x in values):
                continue
            start, end, offset = map(float, values)
            if not (0 <= start < end <= camera['duration'] and start >= offset
                    and end-offset <= mic['duration'] + .001):
                continue
            grouped.setdefault(camera['asset_id'], {})[mic['asset_id']] = dict(
                asset_id=mic['asset_id'], start=start, end=end, offset_seconds=offset)

    takes = []
    for camera_id, links in sorted(grouped.items()):
        order = sorted(links, key=lambda key: (exported[key]['name'].casefold(), key))
        take = dict(camera_id=camera_id, mics=[links[key] for key in order])
        # A new microphone creates a new take. Metadata-only edits reuse the existing timeline.
        item = originals[camera_id]
        routing = item.get('timecode_audio') or {}
        tone = routing.get('ltc_channels', [])
        listen = routing.get('listen_channels', [])
        tracks = item.get('tracks') or []
        channels = routing.get('channels', tracks[0].get('channels') if len(tracks)==1 and tone else None)
        if len(routing.get('audio_streams', [])) > 1:
            channels = None  # Stream-local indexes cannot identify Premiere tracks.
        take.update(channels=channels, tone=tone, listen=listen)
        takes.append(dict(take, id=digest(dict(camera_id=camera_id, mics=links, channels=channels, tone=tone, listen=listen))[:20]))
    return takes


def _verify_takes(expected, actual):
    def index(rows, key):
        if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get(key), str)
                                            for row in rows):
            raise ValueError('Reopen the updated Field Lab panel to verify synced takes.')
        found = {row[key]: row for row in rows}
        if len(found) != len(rows):
            raise ValueError('Premiere reported a duplicate synced take or microphone.')
        return found

    takes = index(actual, 'id')
    if set(takes) != {take['id'] for take in expected}:
        raise ValueError('Premiere has not confirmed all synced takes.')
    for take in expected:
        saved = takes[take['id']]
        combined = saved.get('camera_mode') == 'combined'
        count = saved.get('camera_tracks')
        disabled = saved.get('disabled_tracks')
        if (type(count) is not int or count < 1 or saved.get('camera_mode') not in ('combined', 'isolated')
                or (combined and disabled != [])
                or (not combined and (not take.get('tone') or count != take.get('channels')
                                      or disabled != [i + 1 for i in take['tone']]))):
            raise ValueError('Check the camera channel layout on the synced take.')
        if saved.get('camera_muted') is not (not combined) or not isinstance(saved.get('name'), str) or not saved['name'].strip():
            raise ValueError('Premiere has not confirmed the camera audio settings on the synced take.')
        if saved.get('extended'):
            from .take_extension import verify_extension
            verify_extension(take, saved)
            continue
        mics = index(saved.get('mics'), 'asset_id')
        if set(mics) != {mic['asset_id'] for mic in take['mics']}:
            raise ValueError('Premiere has not confirmed all synced microphones.')
        tracks = {}
        for mic in take['mics']:
            row = mics[mic['asset_id']]
            track = row.get('track')
            if type(track) is not int or track <= count:
                raise ValueError('Keep microphone tracks separate from camera tracks.')
            for key in ('start','end','source_start','source_end'):
                measured = row.get(key)
                if type(measured) not in (int,float) or not math.isfinite(measured) or measured < 0:
                    raise ValueError('Premiere has not confirmed microphone timing on the synced take.')
            for key in ('start','end'):
                if (abs(row[key]-mic[key]) > .022 or
                        abs(row[key]-row['source_'+key]-mic['offset_seconds']) > .001):
                    raise ValueError('Check microphone timing on the synced take.')
            ranges = tracks.setdefault(track, [])
            if row['end'] <= row['start'] or any(row['start'] < hi and row['end'] > lo for lo,hi in ranges):
                raise ValueError('Check overlapping microphone clips on the synced take.')
            ranges.append((row['start'],row['end']))


def _finite_time(value):
    return type(value) in (int, float) and math.isfinite(value)


def _project_span(start, end, duration, kind, report):
    """Intersect with actual media only in the Premiere copy. Never move a
    wholly outside marker onto the first or last frame."""
    stop = start if end is None else end
    if (not _finite_time(start) or not _finite_time(stop) or stop < start
            or start > duration or stop < 0 or (start < stop and (start == duration or stop == 0))):
        report(kind, start, end, 'omitted')
        return None
    if start < 0 or stop > duration:
        report(kind, start, end, 'trimmed')
    return max(0., float(start)), min(duration, float(stop))


def build_snapshot(project, catalog, store, timing=None):
    """Project the same authoritative human entities used by the web/search UI."""
    project = _premiere_path(Path(project).resolve(strict=True))
    if catalog.get('project', {}).get('id') != store.project_id:
        raise ValueError('Catalog and metadata project identities differ')
    source_assets = catalog.get('assets', [])
    if not isinstance(source_assets, list) or len(source_assets) > MAX_ASSETS:
        raise ValueError('Invalid asset count')
    tags = {}
    for tag in store.asset_tag_assignments():
        tags.setdefault(tag['content_id'], []).append({
            key: tag[key] for key in ('id', 'name', 'group_id', 'group_name') if key in tag
        })
    # A manual association belongs in People without implying a face or speech.
    manual = {}
    for row in store.manual_person_assignments():
        manual.setdefault(row['content_id'], set()).add(row['person_id'])
    names = dict(store.db.execute('SELECT id,name FROM unified_people WHERE name_conflict=0 AND name IS NOT NULL'))
    all_people = store.people()
    people = {p['id']: p for p in all_people if not p['merged_into']}
    faces = {p['id']: p for p in store.faces() if not p['merged_into']}
    assets = []
    offline = []
    seen = set()
    keepers = {a.get('content_id') for a in source_assets
               if a.get('copy_rank') == 0 and a.get('duration') and not a.get('provisional')}
    redirects = list(_redirects(store.db, catalog))
    targets = {keeper for _, _, _, keeper in redirects}
    # A clip imported before hashing still needs its updates while cleanup
    # is pending. Only suppress never-imported or already redirected paths.
    imported, linked = set(), set()
    if keepers and store.db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_sources'").fetchone():
        imported = {r[0] for r in store.db.execute('SELECT asset FROM premiere_sources')}
        linked = {r[0] for r in store.db.execute('SELECT asset FROM premiere_aliases')}
    for item in source_assets:
        if item.get('projection') == 'dji-dual-fisheye':
            continue
        if (item.get('copy_rank', 0) and item.get('content_id') in keepers
                and item['id'] not in targets and (item['id'] not in imported or item['id'] in linked)):
            continue
        asset_id = str(item['id'])
        if asset_id in seen:
            raise ValueError('Duplicate asset identity')
        seen.add(asset_id)
        content_id = store.resolve_content(str(item.get('content_id') or asset_id))
        duration = item.get('duration')
        def report(kind, start, end, action):
            if timing is None:
                return
            timing[action] = timing.get(action, 0) + 1
            samples = timing.setdefault('examples', [])
            if len(samples) < 24:
                sample = dict(file=Path(item['relative_path']).name[:255], kind=kind, action=action)
                for key, value in (('start', start), ('end', end), ('duration', duration)):
                    if _finite_time(value):
                        sample[key] = value
                samples.append(sample)

        if duration in (None, 0):
            continue
        if not _finite_time(duration) or duration < 0:
            report('duration', None, None, 'omitted')
            continue
        duration = float(duration)
        linked_mic = getattr(catalog, 'microphones', {}).get(asset_id)
        source_root = _premiere_path(Path(linked_mic[0])) if linked_mic else project
        try:
            path = _local_path(source_root, item['relative_path'])
        except (FileNotFoundError, PermissionError, NotADirectoryError):
            offline.append(dict(asset_id=asset_id, name=item['relative_path'], reason='offline'))
            continue
        notes = []
        markers = []
        for note in store.annotations(content_id):
            notes.append({k: note[k] for k in ('id', 'text', 'start', 'end', 'source', 'metadata')})
            if note['start'] is not None:
                span = _project_span(note['start'], note['end'], duration, 'note', report)
                if span is None:
                    notes[-1].update(start=None, end=None)
                    continue
                start, end = span
                notes[-1].update(start=start, end=end if note['end'] is not None else None)
                markers.append({'id': 'note:' + note['id'], 'name': note['text'][:100],
                                'start': start, 'end': end, 'comments': note['text'], 'source': note['source']})
        # Explicit ranges are real outlines. Sparse highlights remain point notes;
        # a sampled still is never promoted into a claim about continuous footage.
        outline = item.get('outline') or []
        for index, chunk in enumerate(outline):
            if not isinstance(chunk, dict):
                report('outline', None, None, 'omitted')
                continue
            span = _project_span(chunk.get('start'), chunk.get('end'), duration, 'outline', report)
            if span is None:
                continue
            start, end = span
            text = str(chunk.get('text', chunk.get('note', '')))
            markers.append({'id': 'outline:' + str(chunk.get('id', index)), 'name': text[:100],
                            'start': start, 'end': end, 'comments': text, 'source': 'ai_visual'})
        if not outline:
            for index, highlight in enumerate(item.get('highlights') or []):
                if not isinstance(highlight, dict):
                    report('highlight', None, None, 'omitted')
                    continue
                seconds = highlight.get('seconds', highlight.get('start', highlight.get('time')))
                span = _project_span(seconds, None, duration, 'highlight', report)
                if span is None:
                    continue
                start, end = span
                text = str(highlight.get('note') or highlight.get('text') or '')
                if text:
                    markers.append({'id': 'highlight:' + str(index), 'name': text[:100], 'start': start,
                                    'end': end, 'comments': text, 'source': 'ai_visual_sample'})
        sentences = item.get('transcript', [])
        if isinstance(sentences, dict):
            sentences = sentences.get('sentences', [])
        transcript = []
        for row in sentences or ():
            if not isinstance(row, dict) or not isinstance(row.get('text'), str):
                report('sentence', None, None, 'omitted')
                continue
            span = _project_span(row.get('start'), row.get('end'), duration, 'sentence', report)
            if span is not None:
                transcript.append(dict(row, start=span[0], end=span[1]))
        from .transcript_health import current_voices
        observations = current_voices(item, store.observations(content_id))
        visible = sorted({row['face_id'] for row in store.face_observations(content_id)})
        speakers = sorted({row['person_id'] for row in observations})
        members = {pid: names[pid] for pid in manual.get(content_id, ()) if pid in names}
        for table, ids in ((faces, visible), (people, speakers)):
            for key in ids:
                identity = table.get(key)
                if identity and identity.get('name') and not identity.get('name_conflict'):
                    members[identity.get('unified_person_id') or key] = identity['name']
        source = item
        if linked_mic:
            source = dict(item, content_id=item['original_content_id'],
                          result_url=(item.get('result_url') or '').removeprefix(item['metadata_base']))
        try:
            native_transcript, transcript_status = project_transcript(
                source_root, source, people=all_people, observations=observations, timing_issue=report)
        except (FileNotFoundError, PermissionError, NotADirectoryError):
            # The optional timed-word file can disappear during reanalysis.
            # Its file signature changes when it returns, triggering a fresh sync.
            report('word_file', None, None, 'omitted')
            native_transcript = None
            transcript_status = {'state': 'unavailable', 'reason': 'word_file_unavailable'}
        assets.append({'asset_id': asset_id, 'content_id': content_id, 'path': path,
                       **({'microphone_root':str(source_root)} if linked_mic else {}),
                       'name': str(item.get('name') or Path(path).name), 'relative_path': item['relative_path'], 'duration': duration,
                       'kind': item.get('kind', 'video'), 'tags': tags.get(content_id, []),
                       'notes': notes, 'markers': markers, 'transcript': transcript,
                       # Native words must be provided with actual source timing. No
                       # fake per-word timestamps are synthesized from sentence text.
                       'transcript_json': native_transcript, 'transcript_status': transcript_status,
                       'people': [{'id': key, 'name': members[key]} for key in sorted(members)],
                       'visible_people': [{'id': f, 'name': faces[f].get('name')} for f in visible if f in faces],
                       'speakers': [{'id': p, 'name': people[p].get('name')} for p in speakers if p in people]})
    exported = {a['asset_id']:a for a in assets}
    canonical = {a['content_id']:exported[a['id']] for a in source_assets
                 if a.get('copy_rank') == 0 and a['id'] in exported}
    for a in assets:
        canonical.setdefault(a['content_id'],a)
    # Old installations saved aliases after an explicit native relink.
    # A new redirect may also describe a clip that never reached Premiere.
    # Never require an import of that additional master.
    retired = {alias for alias,_,_,_ in redirects}
    for alias,content,relative,keeper in redirects:
        target = exported.get(keeper)
        if not target or alias in exported:
            continue
        mic = getattr(catalog, 'microphones', {}).get(keeper)
        actual = mic[1]['original_content_id'] if mic else target['content_id']
        if actual != content:
            continue
        target.setdefault('native_aliases', []).append(dict(asset_id=alias,relative_path=relative,redirect=True))
    if store.db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_aliases'").fetchone():
        for alias,content,relative in store.db.execute('SELECT * FROM premiere_aliases ORDER BY asset'):
            if content in canonical and alias not in exported and alias not in retired:
                target = canonical[content]
                linked = dict(asset_id=alias,relative_path=relative)
                if target['asset_id'] in targets:
                    linked['redirect'] = True
                target.setdefault('native_aliases', []).append(linked)
    snapshot = {'project_id': store.project_id, 'project_root': str(project),
                'projection_version': PREMIERE_PROJECTION_VERSION, 'assets': sorted(assets, key=lambda a: a['asset_id'])}
    # An offline clip can hide its tags temporarily. Only explicit removals
    # from the catalog retire a tag in Premiere.
    removed_tags = store.removed_tag_ids()
    if removed_tags:
        snapshot['removed_tag_ids'] = removed_tags
    # An earlier queued save can create a bin before we have its receipt.
    # Use the directory, not today's online clips, to recognize retired names.
    retired_people = [row[0] for row in store.db.execute("""
        SELECT id FROM unified_people
        WHERE name_conflict=1 OR
          (name IS NULL AND id IN (
             SELECT person_id FROM unified_evidence JOIN unified_names USING(modality,evidence_id)
             UNION SELECT person_id FROM manual_people))
          OR (name IS NOT NULL AND id NOT IN (
             SELECT person_id FROM unified_evidence UNION SELECT person_id FROM manual_person_assignments))
        ORDER BY id""")]
    if retired_people:
        snapshot['retired_person_ids'] = retired_people
    if offline:
        snapshot['offline_assets'] = offline
    takes = _synced_takes(source_assets, assets)
    if takes:
        from .combined_transcript import project_combined_transcripts
        project_combined_transcripts(source_assets, assets, takes)
        snapshot['synced_takes'] = takes
    return snapshot


def _take_history(db):
    rows = db.execute("SELECT key,value FROM premiere_bridge_meta WHERE key IN ('delivered_takes','deferred_takes','take_labels')")
    history = {key:json.loads(value) for key,value in rows}
    return set(history.get('delivered_takes', [])), history.get('deferred_takes', {}), history.get('take_labels', {})


def _take_results(requested, readback):
    """Every take needs either full native evidence or an explicit retry record."""
    deferred = {}
    ids = {take['id'] for take in requested}
    rows = readback.get('deferred_takes', [])
    if not isinstance(rows, list):
        raise ValueError('Check the synced take results in Premiere.')
    for row in rows:
        if (not isinstance(row,dict) or not isinstance(row.get('id'),str) or row['id'] not in ids
                or row['id'] in deferred or row.get('reason') not in ('review','assembly')):
            raise ValueError('Premiere reported an unexpected synced take.')
        deferred[row['id']] = row['reason']
    _verify_takes([t for t in requested if t['id'] not in deferred], readback.get('synced_takes'))
    return deferred


class PremiereBridge:
    def __init__(self, project, catalog_provider=None, *, allow_unmounted=False):
        self.project = Path(project).absolute() if allow_unmounted else Path(project).resolve(strict=True)
        self.notes = self.project / '_DIT_NOTES'
        self.exchange = self.notes / 'editorial' / 'bridge'
        self.catalog_provider = catalog_provider
        self._catalog_signature = None
        self._catalog_value = None
        self._path_history = None

    def catalog(self):
        if self.catalog_provider:
            return self.catalog_provider()
        path = self.notes / 'catalog.json'
        stat = path.stat()
        signature = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
        if signature != self._catalog_signature:
            self._catalog_value = json.loads(path.read_text())
            self._catalog_signature = signature
        return self._catalog_value

    def _store(self):
        catalog = self.catalog()
        identity = catalog.get('project', {}).get('id')
        if not isinstance(identity, str) or not identity or identity == 'waiting-for-ingest':
            raise ValueError('An indexed project identity is required')
        store = ProjectStore(self.notes / 'project.sqlite3', project_id=identity)
        try:
            with store._transaction():
                store.db.execute('CREATE TABLE IF NOT EXISTS premiere_bridge_receipts (receipt_hash TEXT PRIMARY KEY, operation_id TEXT NOT NULL, received_at REAL NOT NULL)')
                receipt_columns = {row['name'] for row in store.db.execute('PRAGMA table_info(premiere_bridge_receipts)')}
                if 'receipt' not in receipt_columns:
                    store.db.execute('ALTER TABLE premiere_bridge_receipts ADD COLUMN receipt TEXT')
                store.db.execute('CREATE TABLE IF NOT EXISTS premiere_bridge_events (id INTEGER PRIMARY KEY AUTOINCREMENT, operation_id TEXT NOT NULL, event_type TEXT NOT NULL, payload TEXT NOT NULL, created_at REAL NOT NULL)')
                store.db.execute('CREATE TABLE IF NOT EXISTS premiere_bridge_config (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)')
                store.db.execute('''CREATE TABLE IF NOT EXISTS premiere_bridge_operations (
                    revision INTEGER PRIMARY KEY AUTOINCREMENT, operation_id TEXT NOT NULL UNIQUE,
                    desired_hash TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL,
                    receipt TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL)''')
                columns = {row['name'] for row in store.db.execute('PRAGMA table_info(premiere_bridge_operations)')}
                if 'operation_kind' not in columns:
                    store.db.execute("ALTER TABLE premiere_bridge_operations ADD COLUMN operation_kind TEXT NOT NULL DEFAULT 'snapshot'")
                if 'request_key' not in columns:
                    store.db.execute('ALTER TABLE premiere_bridge_operations ADD COLUMN request_key TEXT')
                store.db.execute('CREATE UNIQUE INDEX IF NOT EXISTS premiere_bridge_request_key ON premiere_bridge_operations(request_key) WHERE request_key IS NOT NULL')
                store.db.execute('CREATE TABLE IF NOT EXISTS premiere_bridge_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
                if not store.db.execute("SELECT 1 FROM premiere_bridge_meta WHERE key='receipt_history_seeded'").fetchone():
                    # Upgrade an already paired prototype without forgetting its
                    # latest receipts when explicit retry resets an old error.
                    for row in store.db.execute('SELECT operation_id,receipt FROM premiere_bridge_operations WHERE receipt IS NOT NULL'):
                        store.db.execute('INSERT OR IGNORE INTO premiere_bridge_receipts(receipt_hash,operation_id,received_at,receipt) VALUES(?,?,?,?)',
                                         (digest(json.loads(row['receipt'])), row['operation_id'], time.time(), row['receipt']))
                    store.db.execute("INSERT INTO premiere_bridge_meta VALUES('receipt_history_seeded','1')")
                if not store.db.execute("SELECT 1 FROM premiere_bridge_meta WHERE key='receipt_packets_seeded'").fetchone():
                    for row in store.db.execute('SELECT operation_id,receipt FROM premiere_bridge_operations WHERE receipt IS NOT NULL'):
                        packet = row['receipt']
                        # Backfill only an exact, still-known packet whose hash
                        # matches the historical ledger key. Other old hash-only
                        # rows stay NULL: their lost JSON cannot be fabricated.
                        store.db.execute('UPDATE premiere_bridge_receipts SET receipt=? WHERE receipt_hash=? AND receipt IS NULL',
                                         (packet, digest(json.loads(packet))))
                    store.db.execute("INSERT INTO premiere_bridge_meta VALUES('receipt_packets_seeded','1')")
                _projection_indexes(store.db)
                _retire_stale_requests(store.db, catalog, self.project)
        except BaseException:
            store.close()
            raise
        return store

    @staticmethod
    def _config(store):
        row = store.db.execute('SELECT value FROM premiere_bridge_config WHERE id=1').fetchone()
        return json.loads(row[0]) if row else None

    def prepare(self, native_project_path):
        """Explicit pairing; does not launch/configure Premiere or touch media."""
        path = _premiere_path(Path(native_project_path).resolve())
        if path.suffix.lower() != '.prproj' or not path.parent.is_dir():
            raise ValueError('Choose a .prproj path in an existing directory')
        if not path.is_relative_to(_premiere_path(self.project)):
            raise ValueError('Premiere project must be inside this Field Lab project without symlinks')
        with self._store() as store:
            token = secrets.token_urlsafe(32)
            with store._transaction():
                config = self._config(store)
                if config and config['native_project_path'] != str(path):
                    raise ValueError('Bridge is already paired to another Premiere project')
                config = {'protocol': PROTOCOL, 'project_id': store.project_id,
                          'native_project_path': str(path), 'token_hash': hashlib.sha256(token.encode()).hexdigest()}
                store.db.execute('INSERT OR REPLACE INTO premiere_bridge_config VALUES(1,?)', (canonical(config),))
            return {k: v for k, v in config.items() if k != 'token_hash'} | {'token': token, 'exchange_directory': str(self.exchange)}

    def authorize(self, token):
        with self._store() as store:
            config = self._config(store)
            if not config or not isinstance(token, str) or not hmac.compare_digest(config['token_hash'], hashlib.sha256(token.encode()).hexdigest()):
                raise PermissionError('Premiere bridge pairing is required')
            return {k: v for k, v in config.items() if k != 'token_hash'}

    def queue_relink(self, assets):
        """Request a fresh native save for this deletion attempt only."""
        with self._store() as store, store._transaction():
            db = store.db
            config = self._config(store)
            if not config or db.execute("SELECT 1 FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged')").fetchone():
                raise ValueError('Open the paired project with Field Lab sync on. Let sync finish, then try again.')
            last = db.execute("SELECT receipt FROM premiere_bridge_operations WHERE status='saved' AND operation_kind='snapshot' ORDER BY revision DESC LIMIT 1").fetchone()
            guid = json.loads(last[0])['readback'].get('native_project_guid') if last else None
            for asset in assets:
                for key in ('old_path', 'path'):
                    asset[key] = str(_premiere_path(Path(asset[key])))
                asset['imported'] = bool(db.execute("SELECT 1 FROM premiere_sources WHERE asset=? AND path=?",
                                                   (asset['asset_id'],asset['old_path'])).fetchone())
            desired = dict(project_id=store.project_id, project_root=str(_premiere_path(self.project)),
                           native_project_path=config['native_project_path'], projection_version=4,
                           relink=True, assets=assets, base_readback=dict(native_project_guid=guid))
            key = 'op_' + uuid.uuid4().hex
            now = time.time()
            db.execute("""INSERT INTO premiere_bridge_operations
                (operation_id,desired_hash,payload,status,created_at,updated_at,operation_kind)
                VALUES(?,?,?,'queued',?,?,'relink')""",
                (key, digest(desired), canonical(desired), now, now))
        try:
            self.publish()
        except Exception:
            self.cancel(key, 'Cleanup request could not be published.')
            raise
        return key

    def queue_snapshot(self, *, retry_take=None, base_revision=None, retry_skipped=False):
        """Commit desired state first. Repeat unchanged state is a no-op."""
        catalog = self.catalog()
        with self._store() as store:
            # Resolve paths and project transcripts under a WAL read snapshot.
            # Notes and tags must be writable even during a large projection.
            store.db.execute('BEGIN')
            try:
                generation = store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='generation'").fetchone()[0]
                revision_before = store.edit_revision
                config = self._config(store)
                if not config:
                    raise ValueError('Pair a Premiere project first')
                if store.db.execute("SELECT 1 FROM premiere_bridge_operations WHERE operation_kind='relink' AND status NOT IN ('saved','cancelled','unchanged')").fetchone():
                    raise ValueError('Premiere is checking links. Try again when cleanup finishes.')
                timing = {}
                desired = build_snapshot(self.project, catalog, store, timing)
                self.timing_repairs = timing
                if not desired['assets'] and catalog.get('assets'):
                    if all(a.get('projection')=='dji-dual-fisheye' for a in catalog['assets']):
                        raise ValueError('View Osmo 360 clips in the Library. Other footage syncs to Premiere.')
                    if desired.get('offline_assets'):
                        raise ValueError('Reconnect the footage drive. Field Lab will try again automatically.')
                    raise ValueError('Waiting for the first clip duration. Sync will retry automatically.')
                desired['native_project_path'] = config['native_project_path']
                # Reproject the existing Library once with independent bin writes.
                # Keep queued snapshots immutable and leave inference untouched.
                desired['search_first'] = True
                desired_hash = digest(desired)
                if retry_skipped:
                    desired['retry_imports'] = True
                # A saved sequence belongs to the editor. Never send it back for
                # reconstruction or require a later mix to match our first delivery.
                takes = desired.get('synced_takes', [])
                if takes or retry_take is not None:
                    known, failed, _ = _take_history(store.db)
                    paths = {a['asset_id']:a['relative_path'] for a in desired['assets']}
                    desired['take_labels'] = {t['id']:paths[t['camera_id']] for t in takes}
                    if retry_take is not None:
                        latest = store.db.execute("SELECT max(revision) FROM premiere_bridge_operations").fetchone()[0]
                        if (type(base_revision) is not int or latest != base_revision
                                or store.db.execute("SELECT 1 FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged')").fetchone()):
                            raise ValueError('Premiere is updating. Check the take after the next save.')
                        if (not isinstance(retry_take,str) or retry_take not in desired['take_labels']
                                or retry_take not in known and retry_take not in failed):
                            raise ValueError('This take has changed. Check the latest camera clips in the Library.')
                    # With a manual refresh or a legacy provider a second snapshot can
                    # enter the queue before the first is saved. Never schedule it twice.
                    scheduled = {r[0] for r in store.db.execute('''
                        SELECT json_extract(t.value,'$.id')
                        FROM premiere_bridge_operations o, json_each(o.payload,'$.synced_takes') t
                        WHERE o.operation_kind='snapshot' AND o.status NOT IN ('saved','cancelled','unchanged')''')}
                    desired['synced_takes'] = [t for t in takes if t['id'] == retry_take
                                               or (t['id'] not in known and failed.get(t['id']) in (None, 'source')
                                                   and t['id'] not in scheduled)]
                baseline = store.db.execute("SELECT revision, receipt FROM premiere_bridge_operations WHERE status='saved' AND operation_kind='snapshot' ORDER BY revision DESC LIMIT 1").fetchone()
                desired['base_readback'] = _latest_baseline(store.db, baseline)
                self._path_history = _prior_paths(store.db, desired['base_readback'], self._path_history)
                encoded = canonical(desired)
                previous_revision = store.db.execute('SELECT max(revision) FROM premiere_bridge_operations').fetchone()[0]
            finally:
                store.db.rollback()
            # Probes can complete faster than a large projection. New media and
            # newly completed AI results can follow in the next operation, but
            # an original that has disappeared or changed path must never ship.
            latest = self.catalog()
            if catalog.get('inventory_revision') != latest.get('inventory_revision'):
                known = {(a['id'], a['relative_path']) for a in latest['assets']}
                if (latest['project']['id'] != store.project_id
                        or any((a.get('original_asset_id',a['asset_id']), a['relative_path']) not in known for a in desired['assets'])):
                    raise ValueError('Clips changed during sync. Field Lab will retry automatically.')
            with store._transaction():
                if (generation != store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='generation'").fetchone()[0]
                        or revision_before != store.edit_revision or config != self._config(store)
                        or previous_revision != store.db.execute('SELECT max(revision) FROM premiere_bridge_operations').fetchone()[0]
                        or (baseline['revision'] if baseline else None) != store.db.execute(
                            "SELECT max(revision) FROM premiere_bridge_operations WHERE status='saved' AND operation_kind='snapshot'").fetchone()[0]):
                    raise ValueError('Clips changed during sync. Field Lab will retry automatically.')
                row = store.db.execute("SELECT * FROM premiere_bridge_operations WHERE operation_kind='snapshot' ORDER BY revision DESC LIMIT 1").fetchone()
                # A command or cleanup cannot establish ownership of a reopened
                # project. Send one full snapshot even if the catalog is unchanged.
                store.db.execute("DELETE FROM premiere_bridge_meta WHERE key='redirect_snapshot'")
                refresh = store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='identity_refresh'").fetchone()
                if refresh:
                    store.db.execute("DELETE FROM premiere_bridge_meta WHERE key='identity_refresh'")
                # An explicit Update Premiere can retry clips after manual changes
                # in Premiere. Automatic polling must not resubmit unchanged data.
                retry_clips = (retry_skipped and row and (row['status'] == 'unchanged' or
                               (row['status'] == 'saved' and _can_retry_clips(desired['base_readback']))))
                base = desired['base_readback'] or {}
                repair_snapshot = row and (
                    row['status'] == 'saved' and _needs_search_refresh(base)
                    or row['status'] in ('saved','unchanged') and base.get('needs_transcript_repair'))
                wake = store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='offline_retry_at'").fetchone()
                retry_loading = wake and float(wake[0]) <= time.time() and row and row['status'] in ('saved','unchanged')
                if retry_loading:
                    store.db.execute("DELETE FROM premiere_bridge_meta WHERE key='offline_retry_at'")
                    if row['desired_hash'] == desired_hash:
                        encoded = canonical(dict(desired, retry_loading=True))
                if (retry_loading or repair_snapshot or retry_clips or retry_take is not None or not row or row['status']=='cancelled' or row['desired_hash'] != desired_hash
                        or (refresh and row['revision'] < int(refresh[0]))):
                    operation_id = 'op_' + uuid.uuid4().hex
                    now = time.time()
                    _record_sources(store.db,desired['assets'])
                    cursor = store.db.execute('''INSERT INTO premiere_bridge_operations
                        (operation_id,desired_hash,payload,status,created_at,updated_at) VALUES(?,?,?,'queued',?,?)''',
                        (operation_id, desired_hash, encoded, now, now))
                    row = store.db.execute('SELECT * FROM premiere_bridge_operations WHERE revision=?', (cursor.lastrowid,)).fetchone()
            result = self._operation(row)
        self.publish()
        return result

    def queue_command(self, kind, ranges, name=None, request_id=None):
        """Queue bounded native navigation/selects in the SAME durable outbox.

        The assets are resolution/readback evidence only. A command adapter must
        never apply the accompanying metadata snapshot as part of navigation.
        An optional client request ID makes a lost HTTP acknowledgement retryable
        without manufacturing another selects sequence.
        """
        if kind not in ('reveal', 'selects'):
            raise ValueError('Unknown Premiere command')
        if not isinstance(ranges, list) or not ranges or len(ranges) > 200 or (kind == 'reveal' and len(ranges) != 1):
            raise ValueError('Reveal requires one range; selects accepts 1–200 ranges')
        if name is None:
            name = 'Field Lab result' if kind == 'reveal' else 'Field Lab selects'
        if not isinstance(name, str) or not name.strip() or len(name) > 200 or any(ord(c) < 32 for c in name):
            raise ValueError('Invalid native output name')
        if request_id is not None and (not isinstance(request_id, str) or not request_id or len(request_id) > 200):
            raise ValueError('Invalid command request ID')
        with self._store() as store:
            refresh = store.db.execute("SELECT 1 FROM premiere_bridge_meta WHERE key='redirect_snapshot'").fetchone()
            # A user may click a newly arrived clip before the worker sees
            # its card. Deliver the import before the navigation command.
            new_source = any(isinstance(r, dict) and isinstance(r.get('asset_id'), str)
                             and not store.db.execute('SELECT 1 FROM premiere_sources WHERE asset=?',
                                                      (r['asset_id'],)).fetchone() for r in ranges)
        if refresh or new_source:
            self.queue_snapshot()
        catalog = self.catalog()
        with self._store() as store:
            with store._transaction():
                config = self._config(store)
                if not config:
                    raise ValueError('Pair a Premiere project first')
                if store.db.execute("SELECT 1 FROM premiere_bridge_meta WHERE key IN ('redirect_snapshot','redirect_refresh')").fetchone():
                    raise ValueError('Premiere links are updating. Try opening the result again in a moment.')
                prior = store.db.execute("SELECT 1 FROM premiere_bridge_operations WHERE operation_kind='snapshot' AND status='saved' LIMIT 1").fetchone()
                if not prior:
                    raise ValueError('Save the initial Premiere library synchronization before opening results')
                if store.db.execute("SELECT 1 FROM premiere_bridge_operations WHERE operation_kind='relink' AND status NOT IN ('saved','cancelled','unchanged')").fetchone():
                    raise ValueError('Premiere is checking links. Try again when cleanup finishes.')
                desired = build_snapshot(self.project, catalog, store)
                desired.pop('synced_takes', None)
                known = {asset['asset_id']: asset for asset in desired['assets']}
                by_content = {a['content_id']:a['id'] for a in catalog['assets']
                              if a.get('copy_rank') == 0 and a['id'] in known}
                redirects = {a['id']:by_content[a['content_id']] for a in catalog['assets']
                             if a.get('copy_rank') and a.get('content_id') in by_content}
                redirects.update({alias['asset_id']:a['asset_id'] for a in desired['assets']
                                  for alias in a.get('native_aliases', [])})
                validated = []
                for selected in ranges:
                    if not isinstance(selected, dict) or set(selected) != {'asset_id', 'start', 'end'}:
                        raise ValueError('A command range requires asset_id, start and end only')
                    asset_id = redirects.get(selected['asset_id'],selected['asset_id'])
                    if not isinstance(asset_id, str) or asset_id not in known:
                        raise ValueError('Command asset is not in the project')
                    start, end = _range(selected['start'], selected['end'], known[asset_id]['duration'])
                    if end <= start:
                        raise ValueError('A native result range must have positive duration')
                    validated.append({'asset_id': asset_id, 'start': start, 'end': end})
                command = {'kind': kind, 'ranges': validated, 'name': name.strip()}
                request_key = store.project_id + ':' + request_id if request_id is not None else None
                previous = store.db.execute('SELECT * FROM premiere_bridge_operations WHERE request_key=?', (request_key,)).fetchone() if request_key else None
                if previous:
                    if json.loads(previous['payload']).get('command') != command:
                        raise ValueError('The command request ID was already used for a different request')
                    result = self._operation(previous)
                else:
                    desired['native_project_path'] = config['native_project_path']
                    desired['command'] = command
                    desired_hash = digest(desired)
                    baseline = store.db.execute("SELECT revision,receipt FROM premiere_bridge_operations WHERE status='saved' AND operation_kind='snapshot' ORDER BY revision DESC LIMIT 1").fetchone()
                    desired['base_readback'] = _latest_baseline(store.db, baseline)
                    unavailable = _unavailable(desired['base_readback'])
                    if any(r['asset_id'] in unavailable for r in validated):
                        raise ValueError(CHECK_CLIP)
                    operation_id = 'op_' + uuid.uuid4().hex
                    now = time.time()
                    cursor = store.db.execute("""INSERT INTO premiere_bridge_operations
                        (operation_id,desired_hash,payload,status,created_at,updated_at,operation_kind,request_key)
                        VALUES(?,?,?,'queued',?,?,'command',?)""",
                        (operation_id, desired_hash, canonical(desired), now, now, request_key))
                    result = self._operation(store.db.execute('SELECT * FROM premiere_bridge_operations WHERE revision=?', (cursor.lastrowid,)).fetchone())
        self.publish()
        return result

    @staticmethod
    def _operation(row):
        result = json.loads(row['payload']) | {'protocol': PROTOCOL, 'operation_id': row['operation_id'],
                 'revision': row['revision'], 'desired_hash': row['desired_hash']}
        if row['status'] == 'queued' and row['receipt']:
            previous = json.loads(row['receipt'])
            if previous['status'] in ('conflict', 'error') and isinstance(previous.get('readback'), dict):
                # retry() deliberately retains the failed receipt. The native
                # adapter may repair only its own partial output whose CURRENT
                # state still exactly matches this observed failed state. This
                # evidence is not permission to overwrite subsequent edits.
                # It is delivery context, outside immutable desired/hash state.
                result['previous_attempt_readback'] = previous['readback']
        return result

    @staticmethod
    def _recover_identity(store):
        """Retry known failures once, preserving the original receipt."""
        db = store.db
        row = db.execute("""SELECT operation_id,receipt,status,operation_kind,revision
            FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged')
            ORDER BY revision LIMIT 1""").fetchone()
        if not row or row['status'] not in ('error', 'conflict') or not row['receipt']:
            return
        receipt = json.loads(row['receipt'])
        config = PremiereBridge._config(store)
        legacy = _legacy_guid_failure(receipt)
        identity = receipt.get('identity')
        rejected = (isinstance(identity, dict) and identity.get('decision') == 'mismatch'
                    and identity.get('path_matches') is True and not receipt.get('readback'))
        if (not config or receipt.get('project_id') != store.project_id
                or receipt.get('native_project_path') != config['native_project_path']
                or receipt.get('operation_id') != row['operation_id']):
            return
        missing_source = (row['operation_kind'] == 'command' and str(receipt.get('message'))
                          .split('\n', 1)[0].removeprefix('Error: ') == 'The native source item is missing or changed')
        changed = isinstance(identity, dict) and identity.get('decision') == 'changed'
        refresh = legacy or rejected or missing_source or changed
        preview = row['operation_kind'] == 'command' and db.execute(
            "SELECT json_extract(payload,'$.command.kind') FROM premiere_bridge_operations WHERE revision=?",
            (row['revision'],)).fetchone()[0] == 'reveal'
        if preview or (row['operation_kind'] in ('command', 'relink') and refresh):
            # Never replay a time-sensitive command or deletion approval.
            with store._transaction():
                op, now = row['operation_id'], time.time()
                if db.execute("""UPDATE premiere_bridge_operations SET status='cancelled', updated_at=?
                        WHERE operation_id=? AND status='error' AND receipt=? AND desired_hash=?""",
                        (now, op, row['receipt'], receipt.get('desired_hash'))).rowcount:
                    event = dict(operation_id=op, cancelled_at=now,
                                 reason='Field Lab will check the project. Try again after sync finishes.')
                    if preview:
                        event.update(code='preview_failed',
                                     reason='Premiere couldn’t show this preview. Try Open preview in Premiere again.')
                    db.execute("""INSERT INTO premiere_bridge_events(operation_id,event_type,payload,created_at)
                        VALUES(?,'cancelled',?,?)""", (op, canonical(event), now))
                    if refresh:
                        db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('identity_refresh',?)",
                                   (row['revision'],))
            return
        if row['operation_kind'] != 'snapshot' or not _retryable_snapshot(receipt):
            return
        # Read evidence outside the write lock. An error during initial pairing
        # has no saved project to recover. Never treat it as a previous owner.
        previous = db.execute("""SELECT receipt FROM premiere_bridge_operations
            WHERE revision<? AND status='saved' AND operation_kind='snapshot'
            ORDER BY revision DESC LIMIT 1""", (row['revision'],)).fetchone()
        if legacy and (not previous or not (_baseline(previous) or {}).get('native_project_guid')):
            return
        with store._transaction():
            op = row['operation_id']
            event = 'identity_retry' if legacy else 'snapshot_retry'
            if _outdated_panel(receipt):
                event = 'panel_retry'
            if db.execute("""SELECT 1 FROM premiere_bridge_events
                WHERE operation_id=? AND event_type=?""", (op, event)).fetchone():
                return
            now = time.time()
            if db.execute("""UPDATE premiere_bridge_operations SET status='queued', updated_at=?
                WHERE operation_id=? AND status=? AND receipt=? AND desired_hash=?""",
                          (now, op, row['status'], row['receipt'], receipt.get('desired_hash'))).rowcount:
                db.execute("""INSERT INTO premiere_bridge_events(operation_id,event_type,payload,created_at)
                    VALUES(?,?,?,?)""", (op, event, canonical({'revision': row['revision']}), now))

    @staticmethod
    def _delivery(store, row):
        if not row or row['status'] not in ('queued', 'applied'):
            return None
        request = PremiereBridge._operation(row)
        if row['operation_kind'] == 'relink':
            return request
        attempt = json.loads(row['receipt']) if row['operation_kind'] == 'snapshot' and row['receipt'] else {}
        retry = _retryable_snapshot(attempt)
        # A queued command or later snapshot can predate an earlier save. Use
        # the newly confirmed project identity at delivery, keeping the desired
        # content immutable. Legacy retries can also have a sparse command base.
        # Older versions compacted away the bins of large projects. Recover
        # them from the full receipt before replaying a pre-upgrade snapshot.
        base = request.get('base_readback') or {}
        legacy_base = 'native_project_guid' in base and 'bins' not in base and 'tag_layout' not in base
        previous = store.db.execute("""SELECT revision, CASE WHEN ? OR updated_at>=? THEN receipt END AS receipt
            FROM premiere_bridge_operations WHERE revision<? AND status='saved'
            AND operation_kind='snapshot' ORDER BY revision DESC LIMIT 1""",
            (bool(retry) or legacy_base, row['created_at'], row['revision'])).fetchone()
        if (previous and previous['receipt']) or store.db.execute(
                "SELECT 1 FROM premiere_bridge_operations WHERE status='unchanged' AND updated_at>=?",
                (row['created_at'],)).fetchone():
            if previous and not previous['receipt']:
                previous = store.db.execute("SELECT revision,receipt FROM premiere_bridge_operations WHERE revision=?",
                                            (previous['revision'],)).fetchone()
            baseline = _latest_baseline(store.db, previous)
            if baseline and baseline.get('native_project_guid'):
                if row['operation_kind'] == 'snapshot':
                    _prior_paths(store.db, baseline)
                request['base_readback'] = baseline
        if row['operation_kind'] == 'snapshot' and not request.get('retry_imports'):
            # A card can be queued before Premiere reports the preceding import.
            # Use the latest completed pass, including a pass where all clips failed.
            summary = store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='summary'").fetchone()
            skipped = json.loads(summary[0]).get('skipped_assets', []) if summary else []
            failed = {a['asset_id']: a['name'] for a in skipped if a['reason'] == 'import'}
            held = [a['asset_id'] for a in request['assets'] if failed.get(a['asset_id']) == a['relative_path']]
            if held:
                request['deferred_imports'] = held
        redirects = any(alias.get('redirect') for a in request['assets'] for alias in a.get('native_aliases', []))
        # An older panel can save a project with incomplete Search Bins.
        # Keep this repair queued until the panel knows how to apply it.
        repair = request.get('search_first') and _incomplete_search(request.get('base_readback'))
        transcripts = row['operation_kind'] == 'snapshot' and (request.get('base_readback') or {}).get('needs_transcript_repair')
        if redirects or retry or repair or transcripts:
            # Older panels treat aliases as mandatory and cannot repair an
            # offline master. They check the outer path before calling apply().
            field = 'redirect_request' if redirects else 'identity_request'
            if _outdated_panel(attempt):
                # Older panels must leave the retry queued until the new panel opens.
                field = 'membership_request'
            if repair:
                field = ('search_refresh_request' if _needs_search_refresh(request['base_readback'])
                         else 'search_first_request')
            if transcripts:
                field = 'transcript_request'
            return {field:request, 'native_project_path':'the updated Field Lab panel',
                    'operation_id':row['operation_id'], 'revision':row['revision']}
        return request

    def next_operation(self, token, native_project_path):
        config = self.authorize(token)
        if native_project_path != config['native_project_path']:
            raise ValueError('Open the paired Premiere project before syncing')
        with self._store() as store:
            self._recover_identity(store)
            row = store.db.execute("SELECT * FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged') ORDER BY revision LIMIT 1").fetchone()
            return self._delivery(store, row)

    def acknowledge(self, receipt, token=None):
        """An acknowledgement is evidence from the adapter, not inferred save."""
        if token is not None:
            self.authorize(token)
        encoded_receipt = canonical(receipt)
        if not isinstance(receipt, dict) or len(encoded_receipt.encode()) > MAX_RECEIPT_BYTES:
            raise ValueError('Invalid Premiere receipt')
        required = {'protocol', 'project_id', 'operation_id', 'desired_hash', 'native_project_path', 'status'}
        if not required <= receipt.keys() or receipt['protocol'] != PROTOCOL or receipt['status'] not in ('saved', 'applied', 'conflict', 'error', 'unchanged'):
            raise ValueError('Invalid Premiere receipt')
        with self._store() as store:
            with store._transaction():
                config = self._config(store)
                if not config or receipt['project_id'] != store.project_id or receipt['native_project_path'] != config['native_project_path']:
                    raise ValueError('Receipt belongs to another project')
                row = store.db.execute('SELECT * FROM premiere_bridge_operations WHERE operation_id=?', (receipt['operation_id'],)).fetchone()
                if not row or row['desired_hash'] != receipt['desired_hash']:
                    raise ValueError('Receipt does not match an operation')
                receipt_hash = hashlib.sha256(encoded_receipt.encode()).hexdigest()
                seen = store.db.execute('SELECT 1 FROM premiere_bridge_receipts WHERE receipt_hash=?', (receipt_hash,)).fetchone()
                stale_legacy = ((_legacy_guid_failure(receipt) or _outdated_panel(receipt)) and store.db.execute(
                    "SELECT 1 FROM premiere_bridge_events WHERE operation_id=? AND event_type=?",
                    (row['operation_id'], 'panel_retry' if _outdated_panel(receipt) else 'identity_retry')).fetchone())
                if row['status'] in ('cancelled', 'saved', 'unchanged') or stale_legacy:
                    # Preserve even a late attempt as evidence without changing
                    # a terminal decision or pretending cancellation is a save.
                    if not seen:
                        store.db.execute('INSERT INTO premiere_bridge_receipts(receipt_hash,operation_id,received_at,receipt) VALUES(?,?,?,?)',
                                         (receipt_hash, receipt['operation_id'], time.time(), encoded_receipt))
                    return self._status(store)
                earlier = store.db.execute("SELECT 1 FROM premiere_bridge_operations WHERE revision<? AND status NOT IN ('saved','cancelled','unchanged') LIMIT 1", (row['revision'],)).fetchone()
                if earlier:
                    raise ValueError('An earlier operation is not saved')
                if seen or row['receipt'] == encoded_receipt:
                    # A retry changes queue status, not acknowledgement history.
                    # Delayed file/network delivery of any previously consumed
                    # receipt must not put that retry back into an old error.
                    return self._status(store)
                if receipt['status'] in ('applied', 'saved', 'unchanged'):
                    readback = receipt.get('readback')
                    if not isinstance(readback, dict) or not isinstance(readback.get('assets'), list):
                        raise ValueError('Native asset readback is required before acknowledging changes')
                    projected = json.loads(row['payload'])
                    if row['operation_kind'] == 'relink':
                        guid = readback.get('project_guid')
                        expected_guid = projected['base_readback'].get('native_project_guid')
                        if (receipt['status'] != 'saved' or not isinstance(guid, str) or not guid
                                or (expected_guid and guid != expected_guid)
                                or readback.get('remaining_paths') != [] or readback.get('relinked') is not True):
                            raise ValueError('Premiere has not confirmed the new links. Both files are still on disk.')
                        aliases = readback.get('aliases')
                        if not isinstance(aliases,list) or not all(isinstance(a,dict) for a in aliases):
                            raise ValueError('Premiere must verify every linked clip.')
                        found = {a.get('asset_id'):a.get('path') for a in aliases}
                        required = {a['asset_id'] for a in projected['assets'] if a['imported']}
                        allowed = {a['asset_id']:a['path'] for a in projected['assets']}
                        if (len(found)!=len(aliases) or not required.issubset(found)
                                or any(k not in allowed or allowed[k]!=v for k,v in found.items())):
                            raise ValueError('Premiere has not verified every linked clip.')
                        for a in projected['assets']:
                            if a['asset_id'] in found:
                                relative = str(Path(a['old_path']).relative_to(_premiere_path(self.project)))
                                store.db.execute("INSERT OR REPLACE INTO premiere_aliases VALUES(?,?,?)",
                                                 (a['asset_id'],a['sha256'],relative))
                    projected_assets = {asset['asset_id']: asset for asset in projected['assets']}
                    expected = {key: asset['path'] for key, asset in projected_assets.items()}
                    actual = readback['assets']
                    if any(not isinstance(asset, dict) for asset in actual):
                        raise ValueError('Invalid native asset readback')
                    ids = [asset.get('asset_id') for asset in actual]
                    skipped = _snapshot_exceptions(
                        readback, projected_assets,
                        is_snapshot=row['operation_kind'] == 'snapshot', unchanged=receipt['status']=='unchanged')
                    if (not all(isinstance(key, str) for key in ids) or len(ids) + len(skipped) != len(expected)
                            or set(ids) != expected.keys() - skipped):
                        raise ValueError('Native readback must account for every projected asset exactly once')
                    if any(asset.get('path') != expected[asset['asset_id']] for asset in actual):
                        raise ValueError('Native readback source path differs from the projected asset')
                    for asset in actual:
                        if 'transcript_deferred' in asset:
                            details = asset.get('transcript_summary')
                            if (row['operation_kind'] != 'snapshot' or readback.get('transcript_repair') is not True
                                    or asset.get('transcript_verified') is not False
                                    or asset['transcript_deferred'] not in ('edited','unreadable','import','verify','missing')
                                    or details is not None and (not isinstance(details, dict) or details.get('verified') is not False)):
                                raise ValueError('Invalid deferred transcript result')
                        if 'membership_only' not in asset:
                            continue
                        source = projected_assets[asset['asset_id']]
                        if (projected.get('projection_version', 0) < 5 or row['operation_kind'] != 'snapshot'
                                or asset['membership_only'] is not True or asset.get('reason') not in ('metadata', 'edited')
                                or any(asset.get(key) != source.get(key, []) for key in ('tags', 'people'))):
                            raise ValueError('Premiere has not confirmed the clip’s tags and people')
                    if receipt['status'] != 'unchanged' and row['operation_kind'] == 'snapshot' and projected.get('synced_takes'):
                        # An alpha.15 receipt can arrive after the upgrade. It proves
                        # the save but lacks channel routing and source out points.
                        if 'take_labels' not in projected and any(
                                isinstance(t, dict) and 'camera_tracks' not in t
                                for t in readback.get('synced_takes', []) or []):
                            deferred = {t['id']:'review' for t in projected['synced_takes']}
                            paths = {a['asset_id']:a['relative_path'] for a in projected['assets']}
                            projected['take_labels'] = {t['id']:paths[t['camera_id']] for t in projected['synced_takes']}
                        else:
                            deferred = _take_results(projected['synced_takes'], readback)
                            for take in projected['synced_takes']:
                                if take['camera_id'] in skipped or any(mic['asset_id'] in skipped for mic in take['mics']):
                                    if take['id'] not in deferred:
                                        raise ValueError('Premiere has not confirmed every source for this take')
                                    # The panel never attempted this sequence. Retry
                                    # it when its sources can be checked again.
                                    deferred[take['id']] = 'source'
                    if projected.get('projection_version', 0) >= 3 and not projected.get('command'):
                        for asset in actual:
                            if asset.get('membership_only') or asset.get('transcript_deferred'):
                                continue
                            transcript = projected_assets[asset['asset_id']].get('transcript_json')
                            if transcript is None:
                                continue
                            summary = asset.get('transcript_summary')
                            export_hash = asset.get('transcript_export_hash')
                            if asset.get('transcript_verified') is not True or not isinstance(summary, dict) or summary.get('verified') is not True:
                                raise ValueError('Verified native transcript readback is required')
                            if not isinstance(export_hash, str) or len(export_hash) != 64 or any(c not in '0123456789abcdef' for c in export_hash):
                                raise ValueError('Native transcript fingerprint is required')
                            if type(summary.get('word_count')) is not int:
                                raise ValueError('Native transcript word count must be an integer')
                            expected_summary = transcript_summary(transcript)
                            # The panel compares trimmed words and allows 50ms
                            # each on start and duration. End combines both.
                            if (summary['word_count'] != expected_summary['word_count'] or
                                    any(not isinstance(summary.get(key), str) or
                                        summary[key].strip() != expected_summary[key].strip()
                                        for key in ('first_text', 'last_text'))):
                                raise ValueError('Native transcript word readback differs from projected text')
                            for key, tolerance in (('first_start', .05), ('last_end', .10)):
                                value = summary.get(key)
                                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value - expected_summary[key]) > tolerance:
                                    raise ValueError('Native transcript timing readback differs from source timing')

                store.db.execute('INSERT INTO premiere_bridge_receipts(receipt_hash,operation_id,received_at,receipt) VALUES(?,?,?,?)',
                                 (receipt_hash, receipt['operation_id'], time.time(), encoded_receipt))
                saved_at = time.time()
                # Premiere can report media offline during a cold open even for
                # files the Library just located. Retry once after it settles.
                if row['operation_kind']=='snapshot' and receipt['status'] in ('saved','unchanged'):
                    store.db.execute("DELETE FROM premiere_bridge_meta WHERE key='offline_retry_at'")
                    if not projected.get('retry_loading') and any(
                            item['reason']=='offline' for key in ('skipped_assets','skipped_aliases')
                            for item in readback.get(key, [])):
                        store.db.execute("INSERT INTO premiere_bridge_meta VALUES('offline_retry_at',?)",
                                         (str(saved_at+180),))
                if row['operation_kind']=='snapshot' and receipt['status']=='saved':
                    # Commit the save and each outcome in the same transaction. Keep the
                    # delivery ledger across temporary disconnections and catalog changes.
                    if projected.get('synced_takes'):
                        known, failed, _ = _take_history(store.db)
                        for take in projected['synced_takes']:
                            key = take['id']
                            if key in deferred:
                                failed[key] = deferred[key]
                            else:
                                known.add(key)
                                failed.pop(key, None)
                        store.db.executemany("INSERT OR REPLACE INTO premiere_bridge_meta VALUES(?,?)",
                                             [('delivered_takes',canonical(sorted(known))),
                                              ('deferred_takes',canonical(failed))])
                    store.db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('take_labels',?)",
                                     (canonical(projected.get('take_labels', {})),))
                    _cancel_unavailable_commands(store.db, readback, row['revision'], saved_at)
                    summary = _summary(projected['assets'], row['revision'], saved_at, readback, projected.get('offline_assets'))
                    store.db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('summary',?)",
                                     (canonical(summary),))
                elif receipt['status'] == 'unchanged':
                    # A completed pass with no verified masters is not a save.
                    # Leave the last save intact and let the next card through.
                    previous = self._status(store)['snapshot_summary']
                    summary = _summary(projected['assets'], 0, None, readback, projected.get('offline_assets'))
                    summary['unchanged'] = True
                    if readback.get('imported_assets'):
                        summary['imports_saved_at'] = saved_at
                    if previous:
                        summary.update({key:previous[key] for key in ('revision','saved_at','clips','tag_bins','person_bins') if key in previous})
                    _cancel_unavailable_commands(store.db, readback, row['revision'], saved_at)
                    store.db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('summary',?)",
                                     (canonical(summary),))
                store.db.execute('UPDATE premiere_bridge_operations SET status=?,receipt=?,updated_at=? WHERE operation_id=?',
                                 (receipt['status'], encoded_receipt, saved_at, receipt['operation_id']))
                result = self._status(store)
        self.publish()
        if row['operation_kind'] == 'command' and receipt['status'] == 'error':
            return self.status()  # publication may have cleared a failed preview
        return result

    def retry(self, operation_id):
        """Explicitly retry after the operator resolves a conflict or host error."""
        with self._store() as store:
            with store._transaction():
                row = store.db.execute('SELECT * FROM premiere_bridge_operations WHERE operation_id=?', (operation_id,)).fetchone()
                if not row:
                    raise ValueError('Unknown operation')
                if row['status'] == 'cancelled':
                    raise ValueError('A cancelled request cannot be retried; create a new request')
                if row['status'] not in ('saved','unchanged'):
                    store.db.execute("UPDATE premiere_bridge_operations SET status='queued',updated_at=? WHERE operation_id=?", (time.time(), operation_id))
        self.publish()
        return self.status()

    def operation_status(self, operation_id):
        """Authoritative state for one request; absence from pending is not save."""
        with self._store() as store:
            row = store.db.execute('SELECT operation_id,revision,operation_kind,status,receipt FROM premiere_bridge_operations WHERE operation_id=?', (operation_id,)).fetchone()
            if not row:
                raise ValueError('Unknown Premiere operation')
            packet = json.loads(row['receipt']) if row['receipt'] else {}
            message = packet.get('message', '')
            if row['status'] == 'cancelled':
                event = store.db.execute("SELECT payload FROM premiere_bridge_events WHERE operation_id=? AND event_type='cancelled' ORDER BY id DESC LIMIT 1", (operation_id,)).fetchone()
                message = json.loads(event['payload'])['reason'] if event else 'Request cancelled; Premiere changes kept'
            return {'operation_id': row['operation_id'], 'revision': row['revision'],
                    'operation_kind': row['operation_kind'], 'status': row['status'], 'message': message}

    def receipt_history(self, operation_id):
        """Read immutable attempt packets; unavailable legacy packets are honest."""
        with self._store() as store:
            if not store.db.execute('SELECT 1 FROM premiere_bridge_operations WHERE operation_id=?', (operation_id,)).fetchone():
                raise ValueError('Unknown operation')
            return [{'receipt_hash': row['receipt_hash'], 'operation_id': row['operation_id'],
                     'received_at': row['received_at'], 'available': row['receipt'] is not None,
                     'receipt': json.loads(row['receipt']) if row['receipt'] is not None else None}
                    for row in store.db.execute('SELECT * FROM premiere_bridge_receipts WHERE operation_id=? ORDER BY received_at,receipt_hash', (operation_id,))]

    def cancel(self, operation_id, reason):
        """Stop a command without deleting or reverting any Premiere changes."""
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise ValueError('A cancellation reason is required')
        with self._store() as store:
            with store._transaction():
                row = store.db.execute('SELECT * FROM premiere_bridge_operations WHERE operation_id=?', (operation_id,)).fetchone()
                if not row or row['operation_kind'] not in ('command', 'relink'):
                    raise ValueError('Only a navigation/selects command can be cancelled')
                if row['status'] == 'cancelled':
                    return self._status(store)
                if row['status'] not in ('queued', 'error', 'conflict'):
                    raise ValueError('Only a queued or failed command can be cancelled')
                now = time.time()
                event = {'operation_id': operation_id, 'reason': reason.strip(), 'cancelled_at': now,
                         'native_changes': 'Retained; review any partial Premiere output'}
                store.db.execute("INSERT INTO premiere_bridge_events(operation_id,event_type,payload,created_at) VALUES(?,'cancelled',?,?)",
                                 (operation_id, canonical(event), now))
                store.db.execute("UPDATE premiere_bridge_operations SET status='cancelled',updated_at=? WHERE operation_id=?", (now, operation_id))
        self.publish()
        return self.status()

    @staticmethod
    def _status(store):
        config = PremiereBridge._config(store)
        rows = store.db.execute("""SELECT revision,operation_id,status,
            CASE WHEN status='saved' AND length(receipt)>262144
            THEN json_remove(receipt,'$.readback.assets','$.readback.bins','$.readback.tag_layout','$.readback.people_layout','$.readback.person_bins','$.readback.synced_takes') ELSE receipt END AS receipt,
            operation_kind,updated_at
            FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged') OR revision IN
            (SELECT max(revision) FROM premiere_bridge_operations GROUP BY status) OR revision =
            (SELECT max(revision) FROM premiere_bridge_operations WHERE receipt IS NOT NULL)
            ORDER BY revision""").fetchall()
        completed = next((r for r in reversed(rows) if r['status'] == 'saved'), None)
        saved = completed['revision'] if completed else 0
        last_saved_at = completed['updated_at'] if completed else None
        if completed and completed['operation_kind'] == 'command':
            # Opening the Source Monitor completes a command without saving
            # the editor's project. Sequence creation still includes a save.
            actual = store.db.execute("""SELECT updated_at FROM premiere_bridge_operations
                WHERE status='saved' AND (operation_kind!='command'
                    OR json_extract(receipt,'$.readback.navigation.mode') IS NOT 'source')
                ORDER BY revision DESC LIMIT 1""").fetchone()
            last_saved_at = actual[0] if actual else None
        applied = max((r['revision'] for r in rows if r['status'] in ('saved', 'applied')), default=0)
        pending = [{'revision': r['revision'], 'operation_id': r['operation_id'], 'status': r['status'], 'operation_kind': r['operation_kind'],
                    'message': (json.loads(r['receipt']) if r['receipt'] else {}).get('message', '')} for r in rows if r['status'] not in ('saved', 'cancelled', 'unchanged')]
        cached = store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='summary'").fetchone()
        summary = json.loads(cached[0]) if cached else None
        if not cached:
            snapshot = store.db.execute("SELECT revision,payload,updated_at,receipt FROM premiere_bridge_operations WHERE operation_kind='snapshot' AND status='saved' ORDER BY revision DESC LIMIT 1").fetchone()
            if snapshot:
                summary = _summary(json.loads(snapshot['payload'])['assets'], snapshot['revision'],
                                   snapshot['updated_at'], json.loads(snapshot['receipt'])['readback'])
        latest_receipt = next((json.loads(r['receipt']) for r in reversed(rows) if r['receipt']), None)
        diagnostic = {key: latest_receipt[key] for key in ('operation_id', 'status', 'message', 'readback', 'plugin_build', 'preview') if key in latest_receipt} if latest_receipt else None
        if latest_receipt and isinstance(latest_receipt.get('identity'), dict):
            diagnostic['identity'] = latest_receipt['identity']
        cancellation = store.db.execute("SELECT payload FROM premiere_bridge_events WHERE event_type='cancelled' ORDER BY id DESC LIMIT 1").fetchone()
        cancel_event = json.loads(cancellation['payload']) if cancellation else None
        known, failed, labels = _take_history(store.db)
        deferred = [dict(id=k,name=v,reason=failed[k]) for k,v in labels.items() if k in failed]
        delivered = [dict(id=k,name=v) for k,v in labels.items() if k in known and k not in failed]
        return {'deferred_takes': deferred, 'delivered_takes': delivered,
                'protocol': PROTOCOL, 'project_id': store.project_id, 'paired': bool(config), 'last_receipt': diagnostic, 'snapshot_summary': summary, 'cancel_event': cancel_event,
                'native_project_path': config['native_project_path'] if config else None,
                'exchange_directory': str(store.path.parent / 'editorial' / 'bridge') if config else None,
                'desired_revision': max((r['revision'] for r in rows), default=0),
                'applied_revision': applied, 'saved_revision': saved, 'pending': pending,
                'last_saved_at': last_saved_at,
                'state': pending[0]['status'] if pending else (rows[-1]['status'] if rows and rows[-1]['status'] in ('cancelled','unchanged') else 'saved' if saved else 'unpaired' if not config else 'ready')}

    def status(self):
        with self._store() as store:
            store.db.execute('BEGIN')
            try:
                return self._status(store)
            finally:
                store.db.rollback()

    def publish(self):
        """Reconcile replayable journal files at every startup/poll after failure."""
        from .library import _lock
        from .project_retry import retry_project

        def project_exchange():
            # Serialize publishers across processes without blocking note saves
            # while a large Premiere request is encoded and fsynced. Every
            # publisher reads the newest committed queue *after* taking the lock.
            if not self.notes.is_dir() or self.notes.is_symlink() or (self.notes/'.premiere-publish.lock').is_symlink():
                raise ValueError('Reconnect the project before syncing Premiere.')
            with _lock(self.notes, '.premiere-publish.lock'), self._store() as store:
                self._recover_identity(store)
                store.db.execute('BEGIN')
                try:
                    if not self._config(store):
                        return
                    for parent in (self.notes, self.notes / 'editorial', self.exchange):
                        if parent.is_symlink():
                            raise ValueError('Bridge exchange directory cannot be a symlink')
                    row = store.db.execute("SELECT * FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged') ORDER BY revision LIMIT 1").fetchone()
                    payload = self._delivery(store, row)
                    status = self._status(store)
                    generation = store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='generation'").fetchone()[0]
                finally:
                    store.db.rollback()
                atomic_json(self.exchange / 'request.json', payload)
                atomic_json(self.exchange / 'status.json', status)
                from .diagnostics import premiere_summary
                self.support_snapshot = premiere_summary(status)
                with store._transaction():
                    store.db.execute("INSERT OR REPLACE INTO premiere_bridge_meta VALUES('published',?)",(generation,))

        retry_project(project_exchange, timeout=5)

    def reconcile(self):
        """Import an atomic plugin receipt, then recreate missing exchange output."""
        receipt = self.exchange / 'receipt.json'
        if receipt.is_file():
            if receipt.is_symlink() or receipt.stat().st_size > MAX_RECEIPT_BYTES:
                raise ValueError('Invalid receipt file')
            self.acknowledge(json.loads(receipt.read_text()))
        self.publish()
        return self.status()


class PremiereJournalWorker:
    """A deterministic journal reconciler; only explicitly paired projects run.

    Close is bounded. An in-flight SQLite transaction can finish after close,
    but no next polling cycle starts. Its normal transaction is interruption-safe.
    The worker never configures Premiere, pairs a project, or invokes a model.
    """
    def __init__(self, project, catalog_provider=None, interval=2.0, *, allow_unmounted=False):
        self.bridge = PremiereBridge(project, catalog_provider, allow_unmounted=allow_unmounted)
        self.interval = max(.05, float(interval))
        self.stop = threading.Event()
        self.thread = None
        self.error = None
        self.last_checked_at = None
        self.next_check_at = None
        self._source_signature = None
        self._receipt_signature = object()
        self.search = None

    @staticmethod
    def _file_signature(path):
        try:
            value = path.stat()
            return (value.st_ino, value.st_size, value.st_mtime_ns)
        except FileNotFoundError:
            return None

    def _input_signature(self):
        catalog = self.bridge.catalog()
        with self.bridge._store() as store:
            revision = store.edit_revision
        files = []
        for asset in catalog.get('assets', []):
            if asset.get('projection') == 'dji-dual-fisheye':
                continue
            content = str(asset.get('content_id') or asset.get('id'))
            url = asset.get('result_url')
            if isinstance(url, str) and url.startswith('/notes/.objects/') and '..' not in Path(url).parts:
                files.append(self._file_signature(self.bridge.notes / unquote(url.removeprefix('/notes/'))))
            files.append(self._file_signature(self.bridge.notes / (content + '-identity-alignment.json')))
        # Published catalogs have a generation; arbitrary providers must either
        # publish it or accept hashing their much smaller sentence-only catalog.
        provider = (catalog.get('catalog_revision') or catalog.get('inventory_revision')) if self.bridge.catalog_provider else self.bridge._catalog_signature
        if self.bridge.catalog_provider and provider is None:
            provider = digest(catalog)
        return (PREMIERE_PROJECTION_VERSION, revision, provider, tuple(files))

    def tick(self, *, cleanup_only=False):
        if self.stop.is_set():
            return
        # Do not manufacture metadata storage for an unindexed project.
        if not (self.bridge.notes / 'project.sqlite3').is_file():
            return
        with self.bridge._store() as store:
            config = self.bridge._config(store)
            if not config or self.stop.is_set():
                return
            if self.search:
                revision = store.db.execute("""SELECT max(revision) FROM premiere_bridge_operations
                    WHERE status='saved' AND operation_kind='snapshot'""").fetchone()[0]
            versions = dict(store.db.execute("SELECT key,value FROM premiere_bridge_meta"))
            abandoned = store.db.execute('''SELECT operation_id FROM premiere_bridge_operations
                WHERE operation_kind='relink' AND status IN ('queued','error','conflict')
                AND created_at<? LIMIT 1''',(time.time()-RELINK_TIMEOUT-30,)).fetchone()
        if self.search:
            self.search.observe(Path(config['native_project_path']), revision)
        if abandoned:
            self.bridge.cancel(abandoned[0], 'Cleanup interrupted. Check Duplicates to retry.')
        if versions.get('published') != versions['generation']:
            self.bridge.publish()
        receipt_signature = self._file_signature(self.bridge.exchange / 'receipt.json')
        missing_projection = not all((self.bridge.exchange / name).is_file() for name in ('request.json', 'status.json'))
        if receipt_signature != self._receipt_signature or missing_projection:
            self.bridge.reconcile()
            self._receipt_signature = receipt_signature
        # A previous primary only needs the cleanup snapshot and its receipt.
        # Its other changes can wait until it is the active project again.
        if self.stop.is_set() or (cleanup_only and 'redirect_snapshot' not in versions):
            return
        assets = self.bridge.catalog().get('assets', [])
        if assets and all(a.get('projection')=='dji-dual-fisheye' for a in assets):
            self.error = None
            return
        # While Premiere is closed, keep one immutable pending snapshot.
        # The first tick after acknowledgement collects all later arrivals.
        if self.bridge.catalog().get('inventory_revision'):
            with self.bridge._store() as store:
                if store.db.execute("SELECT 1 FROM premiere_bridge_operations WHERE status NOT IN ('saved','cancelled','unchanged') LIMIT 1").fetchone():
                    return
        signature = self._input_signature()
        loading_due = 'offline_retry_at' in versions and float(versions['offline_retry_at']) <= time.time()
        if loading_due or signature != self._source_signature or 'identity_refresh' in versions or 'redirect_snapshot' in versions:
            self.bridge.queue_snapshot()
            self._source_signature = signature
        self.error = None

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.tick()
                self.error = None
            except Exception as error:
                if getattr(self,'diagnostics',None) and str(error) != self.error:
                    self.diagnostics.failure('premiere',error)
                # The durable outbox/metadata remain intact; retry next cycle.
                # Surface diagnostics through worker.status rather than logging
                # private metadata or marking an unsuccessful save as complete.
                self.error = str(error)
            self.last_checked_at = time.time()
            self.next_check_at = self.last_checked_at + self.interval
            self.stop.wait(self.interval)

    def start(self, *, search_runtime=None):
        if self.thread is not None:
            return self
        if search_runtime is not None:
            from .premiere_search_monitor import SearchMonitor
            self.search = SearchMonitor(self.bridge.project, search_runtime)
        self.thread = threading.Thread(target=self._loop, name='premiere-journal', daemon=True)
        self.thread.start()
        return self

    def close(self, timeout=3.0):
        self.stop.set()
        if self.search:
            self.search.close()
        if self.thread:
            self.thread.join(timeout=max(0, float(timeout)))

    def status(self):
        return {'running': bool(self.thread and self.thread.is_alive() and not self.stop.is_set()),
                'error': self.error, 'last_checked_at': self.last_checked_at,
                'next_check_at': self.next_check_at if not self.stop.is_set() else None, 'interval_seconds': self.interval}
