"""Source-specific media extraction without changing ordinary recordings' analysis profile."""
from pathlib import Path
import re

from .engine import Engine as BaseEngine, AnalysisError, _run


def _probe_timecode(source):
    from .audio_timecode import probe_audio
    return probe_audio(source)


class Engine(BaseEngine):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .vision_faces import VisionFaceModels
        self.face_models = VisionFaceModels()

    def analyze(self, source, output):
        from .osmo import analysis_source
        source = analysis_source(Path(source).resolve())
        if source is None:
            raise AnalysisError('input', 'Keep the matching .LRF alongside this 360° recording.')
        return super().analyze(source, output)

    def analyze_routed(self, source, output, routing):
        # The persistent engine processes one clip at a time. Use the same
        # evidence that selected its content profile, even after cache eviction.
        self._analysis_route = routing or {}
        try:
            return self.analyze(source, output)
        finally:
            del self._analysis_route


    def _audio(self, source, probe, work):
        # Keep the ordinary extraction recipe for unmarked streams. ASR and
        # speaker analysis share the same temporary WAV for each stream.
        if Path(source).suffix.lower() not in ('.mov', '.mp4', '.wave', '.wav'):
            return super()._audio(source, probe, work)
        routing = getattr(self, '_analysis_route', None)
        if routing is None:
            routing = _probe_timecode(source) or {}
        routed = [r for r in routing.get('audio_streams') or [routing] if r.get('ltc_channels')]
        if not routed:
            return super()._audio(source, probe, work)

        audio = {s['index']:s for s in probe['streams'] if s['codec_type'] == 'audio'}
        tracks = []
        for route in routed:
            index = route['stream']
            stream = audio.pop(index, None)
            ltc, listen = route['ltc_channels'], route['listen_channels']
            channels = ltc + listen
            if (stream is None or any(type(c) is not int or not 0 <= c < stream['channels'] for c in channels)
                    or len(set(channels)) != len(channels)):
                raise AnalysisError('extraction', 'Audio channels changed. Check the original recording.')
            if not listen:
                stream['analysis_audio'] = 'timecode_only'
                continue
            wav = work / f'audio-{index}.wav'
            # Silent recorder channels may become active later. Sum without
            # attenuating the mic, with latency-compensated limiting on peaks.
            pan = 'pan=mono|c0=' + '+'.join(f'c{c}' for c in listen)
            if len(listen) > 1:
                pan = 'aformat=sample_fmts=fltp,' + pan + ',alimiter=level=0:latency=1'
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
        tracks.extend(super()._audio(source, dict(probe, streams=list(audio.values())), work))
        return sorted(tracks, key=lambda t: t['stream_index'])

    def _video(self, source, probe, work, output):
        from .frame_sampling import sample_video
        return sample_video(self, source, probe, work, output)

    def _frame(self, source, time_s, index, width, directory, origin, video_index=0):
        if Path(source).suffix.lower() == '.osv':
            raise AnalysisError('input', 'Use the matching .LRF for 360° frames.')
        if Path(source).suffix.lower() != '.lrf':
            return super()._frame(source, time_s, index, width, directory, origin, video_index)
        # Both fisheye images share a single side-by-side stream in the camera LRF.
        image = directory / f'{index:04}.jpg'
        from .osmo import cube_filter
        filters = f"[0:v:0]{cube_filter(width)},showinfo[v]"
        result = _run(['ffmpeg','-hide_banner','-y','-threads','1','-skip_frame','nokey',
                       '-copyts','-ss',str(time_s),'-noaccurate_seek','-i',str(source),
                       '-filter_complex_threads','1','-filter_complex',filters,'-map','[v]',
                       '-frames:v','1','-q:v','3',str(image)],self._remaining())
        times = re.findall(r'pts_time:([-\d.]+)',result.stderr)
        if not times or not image.is_file():
            raise AnalysisError('extraction','Could not read both Osmo lenses')
        return dict(seconds=float(times[0])-origin, source_pts=float(times[0]),
                    requested_seconds=time_s, image=str(image))
