"""Source-specific media extraction without changing ordinary recordings' analysis profile."""
from pathlib import Path
import re

from .engine import Engine as BaseEngine, AnalysisError, _run


def _probe_timecode(source):
    from .audio_timecode import probe_audio
    return probe_audio(source)


class Engine(BaseEngine):
    def _audio(self, source, probe, work):
        # Keep the ordinary extraction recipe for unmarked streams. ASR and
        # speaker analysis share the same temporary WAV for each stream.
        if Path(source).suffix.lower() not in ('.mov', '.mp4'):
            return super()._audio(source, probe, work)
        routing = _probe_timecode(source)
        if not routing or not routing.get('ltc_channels'):
            return super()._audio(source, probe, work)

        index = routing['stream']
        audio = [s for s in probe['streams'] if s['codec_type'] == 'audio']
        stream = next((s for s in audio if s['index'] == index), None)
        ltc = routing['ltc_channels']
        listen = routing['listen_channels']
        channels = ltc + listen
        if (stream is None or any(type(c) is not int or not 0 <= c < stream['channels'] for c in channels)
                or len(set(channels)) != len(channels)):
            raise AnalysisError('extraction', 'Audio channels changed. Check the original recording.')

        tracks = super()._audio(source, dict(probe, streams=[s for s in audio if s != stream]), work)
        if listen:
            wav = work / f'audio-{index}.wav'
            # '<' normalizes multiple selected inputs, matching unity gain for
            # one channel. Never downmix the timecode signal into the voice.
            pan = 'pan=mono|c0<' + '+'.join(f'c{c}' for c in listen)
            _run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(source),
                  '-map',f'0:{index}','-vn','-af',pan,'-ar','16000','-c:a','pcm_s16le',str(wav)],
                 self._remaining())
            origin = float(probe['format'].get('start_time', 0) or 0)
            start = stream.get('start_time')
            tracks.append(dict(stream_index=index, wav=str(wav),
                               start_seconds=float(start) - origin if start is not None else 0.,
                               channels=stream['channels'], channel_layout=stream.get('channel_layout'),
                               sample_rate=stream.get('sample_rate'), codec=stream.get('codec_name'),
                               tags=stream.get('tags', {}), ltc_channels=ltc, listen_channels=listen,
                               analysis_channel_policy='Timecode excluded from speech analysis'))
        return sorted(tracks, key=lambda t: t['stream_index'])


    def _frame(self, source, time_s, index, width, directory, origin, video_index=0):
        if Path(source).suffix.lower() != '.osv':
            return super()._frame(source, time_s, index, width, directory, origin, video_index)
        # Use the two original streams for repeatable AI results, even without LRF.
        image = directory / f'{index:04}.jpg'
        side = width // 2
        filters = (f'[0:v:0]scale={side}:{side}[a];[0:v:1]scale={side}:{side}[b];'
                   f'[a][b]hstack,v360=dfisheye:equirect:ih_fov=190:iv_fov=190:w={width}:h={side},showinfo[v]')
        result = _run(['ffmpeg','-hide_banner','-y','-threads','1','-skip_frame','nokey',
                       '-copyts','-ss',str(time_s),'-noaccurate_seek','-i',str(source),
                       '-filter_complex_threads','1','-filter_complex',filters,'-map','[v]',
                       '-frames:v','1','-q:v','3',str(image)],self._remaining())
        times = re.findall(r'pts_time:([-\d.]+)',result.stderr)
        if not times or not image.is_file():
            raise AnalysisError('extraction','Could not read both Osmo lenses')
        return dict(seconds=float(times[0])-origin, source_pts=float(times[0]),
                    requested_seconds=time_s, image=str(image))
