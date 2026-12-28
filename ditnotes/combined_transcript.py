"""Project linked microphone speech onto a take without changing source transcripts."""
import hashlib
import json
from pathlib import Path
import re

from .premiere_transcript import project_transcript, validate_adobe


def _shift(segment, offset, lo, hi):
    # ASR word ends can include many seconds of silence. Use the word onset
    # for ownership so a word cannot appear in two adjacent takes.
    words = []
    for word in segment['words']:
        start = word['start'] + offset
        end = min(hi, word['end'] + offset if 'end' in word else start + word['duration'])
        if lo <= start < hi and start <= end:
            shifted = dict(word, start=start, duration=end - start)
            shifted.pop('end', None)
            words.append(shifted)
    if words:
        start = words[0]['start']
        end = max(w['start'] + w['duration'] for w in words)
        result = dict(segment, start=start, duration=end - start, words=words)
        result.pop('end', None)
        return result


def _rows(asset, doc, offset, lo, hi, label):
    rows = doc['segments'] if doc else asset.get('transcript', [])
    if isinstance(rows, dict):
        rows = rows.get('sentences', [])
    for index, row in enumerate(rows):
        segment = None
        if doc:
            segment = _shift(row, offset, lo, hi)
            if not segment:
                continue
            start = segment['start']
            end = min(hi, start + segment['duration'])
            text = ' '.join(w['text'] for w in segment['words'])
        else:
            # Without timed words, keep a straddling sentence only in its
            # originating take. Never copy all its words into the next take.
            start = row['start'] + offset
            if start < lo:
                continue
            end = min(hi, row['end'] + offset)
            text = row['text']
        if (start < end or segment) and text.strip():
            line = dict(start=start, end=end, text=text, source=label,
                        sourceId=asset['id'], id=f"{asset['id']}:{index}")
            if not doc and row['end'] + offset > hi:
                line['partial'] = True
            yield line, segment


def _same_line(tokens, seen, timed):
    # A whole contiguous phrase must agree on one recording. Repeating one
    # word twice, or changing the order, is distinct speech.
    text, tick = tokens[0]
    if not text:
        return False
    for n in range(-3, 4):
        for track, index, prior_timed in seen.get((text, tick+n), ()):
            stop = index + len(tokens)
            if timed and not prior_timed:
                continue
            if not prior_timed and stop < len(track) and track[stop][1] is None:
                continue  # A shorter line with a shared prefix is still distinct.
            if stop > len(track):
                continue
            if all(token == track[index+i][0] and
                   (at is None or track[index+i][1] is None or abs(at - track[index+i][1]) <= 3)
                   for i, (token, at) in enumerate(tokens)):
                return True
    return False


def _cached_rows(video, previous_links):
    # Local sync already clipped timed words to this take. The offline cache
    # has whole WAV sentences, which cannot reproduce those cuts. Reuse the
    # per-source lines, including silence, only on unchanged camera intervals.
    if not previous_links or 'synced_transcript' not in video:
        return {}
    rows = {video['id']: []}
    for link in video['synced_audio']:
        key = link['asset_id']
        old = previous_links.get(key)
        if old and all(old[k] == link[k] for k in ('offset_seconds', 'start', 'end')):
            rows[key] = []
    for line in video['synced_transcript']:
        if line['sourceId'] in rows:
            rows[line['sourceId']].append(line)
    return rows


def _collate(video, sources, docs, *, native_words=False, previous_links=None):
    cached = _cached_rows(video, previous_links)
    duration = video['duration']
    mics = sorted(video['synced_audio'], key=lambda link: (
        sources.get(link['asset_id'], {}).get('name', '').casefold(), link['asset_id']))
    links = [*mics, dict(asset_id=video['id'], start=0,
             end=duration, offset_seconds=0, channel_label='Camera')]
    raw, combined, segments, speakers = [], [], [], {}
    # A new mic must not undo bleed removal based on word timings we no
    # longer have. Index all prior tracks first for comparison with new lines.
    reuse = bool(cached and previous_links.keys() <= cached.keys() and 'combined_transcript' in video)
    if reuse:
        links.sort(key=lambda link: link['asset_id'] not in cached)
        combined = [r for r in video['combined_transcript'] if r['sourceId'] in cached]
    seen = {}
    language = None
    for link in links:
        key = link['asset_id']
        if key not in sources:
            continue
        doc = docs.get(key)
        own = []
        label = link.get('channel_label') or sources[key].get('name') or 'Microphone'
        if key in cached and not doc:
            lines = ((dict(line, source=label), None) for line in cached[key])
        else:
            lines = _rows(sources[key], doc, link['offset_seconds'],
                          max(0, link['start']), min(duration, link['end']), label)
        for row, segment in lines:
            raw.append(row)
            # Collapse bleed only when the full line matches earlier tracks.
            # Word onsets account for different sentence splits across mics.
            if segment:
                tokens = [(' '.join(re.findall(r'\w+', w['text'].casefold())), round(w['start'] * 10))
                          for w in segment['words']]
            else:
                # Cached volumes only contain sentence starts. Do not invent
                # intermediate timing when one camera line spans several WAV lines.
                words = re.findall(r'\w+', row['text'].casefold()) or ['']
                tokens = [(word, None if i else round(row['start'] * 10)) for i,word in enumerate(words)]
            own.extend(tokens)
            if (reuse and key in cached) or _same_line(tokens, seen, bool(segment)):
                continue
            combined.append(row)
            if segment and native_words:
                language = language or doc.get('language', 'en')
                segments.append(segment)
                speakers.update((s['id'], s) for s in doc['speakers'] if s['id'] == segment['speaker'])
        for index, token in enumerate(own):
            if token[1] is not None:
                seen.setdefault(token, []).append((own, index, bool(doc)))
    segments.sort(key=lambda r: r['start'])
    native = None
    if segments:
        native = validate_adobe(dict(language=language, segments=segments,
                                     speakers=list(speakers.values())), duration)
    return _sentences(raw), _sentences(combined), native


def _sentences(rows):
    # Native segments also split on speaker changes inside a sentence.
    result = []
    for row in rows:
        previous = result[-1] if result else None
        if (previous and previous['sourceId'] == row['sourceId']
                and 0 <= row['start'] - previous['end'] < .35
                and not previous['text'].endswith(('.', '?', '!'))):
            result[-1] = dict(previous, text=previous['text'] + ' ' + row['text'], end=row['end'])
        else:
            result.append(row)
    return sorted(result, key=lambda r: r['start'])


def add_combined_transcripts(assets, notes=None, changed=None, *, previous_links=None):
    sources = {a['id']: a for a in assets}
    docs = {}
    for video in assets:
        links = video.get('synced_audio')
        if not links:
            video.pop('synced_transcript', None)
            video.pop('combined_transcript', None)
            video.pop('combined_revision', None)
            continue
        keys = [video['id'], *(link['asset_id'] for link in links)]
        # A late mic or changed offset must invalidate even a cached ready video.
        inputs = [(a.get('result_url'), a.get('duration'), a.get('status'))
                  for a in (sources[k] for k in keys if k in sources)]
        revision = hashlib.sha256(json.dumps([links, inputs], sort_keys=True).encode()).hexdigest()
        if (changed is not None and video.get('combined_revision') == revision
                and all(sources[k].get('relative_path') not in changed for k in keys if k in sources)):
            continue
        for key in keys:
            if key in docs or key not in sources:
                continue
            asset = sources[key]
            docs[key] = None
            if asset.get('transcript_json') or (notes and asset.get('result_url')):
                try:
                    docs[key], _ = project_transcript(Path(notes).parent if notes else None, asset)
                except (ValueError, KeyError, TypeError, OSError):
                    # An unavailable sealed result must not block the Library.
                    pass
        raw, combined, _ = _collate(video, sources, docs, previous_links=previous_links)
        video.update(synced_transcript=raw, combined_transcript=combined, combined_revision=revision)


def project_combined_transcripts(source_assets, exported, takes):
    """Reuse already projected source words, including their reviewed speaker IDs."""
    items = {a['asset_id']: a for a in exported}
    # Use the same bounded sentence ranges for mic fallback as for solo clips.
    sources = {a['id']: dict(a, transcript=items[a['id']].get('transcript', a.get('transcript', [])))
               for a in source_assets if a['id'] in items}
    docs = {key: item['transcript_json'] for key, item in items.items()}
    for take in takes:
        key = take['camera_id']
        item = items[key]
        video = dict(sources[key], synced_audio=take['mics'], duration=item['duration'])
        if video.get('transcript_json') is not None:
            continue
        _, combined, native = _collate(video, sources, docs, native_words=True)
        item['transcript'] = combined
        if native:
            item['transcript_json'] = native
            item['transcript_status'] = dict(state='ready', source='synced_timed_words',
                                             words=sum(len(s['words']) for s in native['segments']))
