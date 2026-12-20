"""Source-specific frame selection without changing ordinary recordings' analysis profile."""
from pathlib import Path
import re

from .engine import Engine as BaseEngine, AnalysisError, _run


class Engine(BaseEngine):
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
