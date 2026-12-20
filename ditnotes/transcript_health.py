"""Checks for missing speech artifacts and provenance of diarized local IDs."""
import hashlib
import json
import math


def valid_transcripts(result):
    """A silent completed decode is valid. A missing stream or failed decode isn't."""
    tracks = result.get('tracks', [])
    if not isinstance(tracks, list) or result.get('asr_error'):
        return False
    audio = [s for s in result.get('probe', {}).get('streams', []) if s.get('codec_type') == 'audio']
    expected = {s['index'] for s in audio if s.get('analysis_audio') != 'timecode_only'}
    streams = set()
    for track in tracks:
        if track.get('error') or track.get('status') in ('error', 'failed'):
            return False
        index = track['stream_index']
        if index in streams:
            return False
        streams.add(index)
        sentences = track.get('sentences')
        if not isinstance(sentences, list) or not all(track.get(key) for key in ('json', 'text_file', 'srt')):
            return False
        if track.get('text', '').strip() and not any(s['text'].strip() for s in sentences):
            return False
        for sentence in sentences:
            if not isinstance(sentence['text'], str):
                return False
            start, end = sentence['start'], sentence['end']
            if not math.isfinite(start) or not math.isfinite(end) or end < start:
                return False
    return not audio or streams == expected


def routing_key(track):
    # A local speaker ordinal has meaning only within a particular decode.
    if not track.get('ltc_channels'):
        return ''
    diar = track.get('diarization', {})
    turns = diar.get('raw_turns', diar.get('turns', []))
    payload = [track['ltc_channels'], track['listen_channels'],
               [(t['local_speaker'], t['start'], t['end']) for t in turns]]
    return 'routed-' + hashlib.sha256(json.dumps(payload).encode()).hexdigest()[:16] + ':'


def voice_routes(asset):
    """Keep historical assignments stored, without projecting a mixed-down voice over a clean take."""
    tracks = asset.get('tracks', [])
    keys = {str(t['stream']):t['voice_route'] for t in tracks if t.get('voice_route')}
    clock = asset.get('timecode_audio') or {}
    for stream in clock.get('audio_streams') or [clock]:
        if stream.get('ltc_channels') and not stream.get('listen_channels'):
            keys[str(stream['stream'])] = None
    return keys


def active_speaker(keys, local):
    if not keys or not local.startswith('stream-'):
        return True
    index, _, rest = local[7:].partition(':')
    return index not in keys or bool(keys[index] and rest.startswith(keys[index]))


def current_voices(asset, observations):
    keys = voice_routes(asset)
    if not keys:
        return observations
    return [row for row in observations if active_speaker(keys,row.get('local_speaker',''))]
