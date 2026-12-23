import {safeLocalUrl} from './data.js';
import {hasCleanAudio} from './synced-audio.js';

// Match the physical location within the selected volume. A digest lookup
// would select the keeper for both sides of the comparison.
export function duplicatePreview(catalog, copy, apiBase) {
  const asset = catalog?.assets?.find(item =>
    (item.metadata_base || '') === apiBase &&
    (item.original_asset_id || item.id) === copy.asset &&
    (item.original_relative_path || item.relative_path) === copy.path);
  const src = safeLocalUrl(asset?.media_url);
  if (!src || asset.available === false) return null;
  if (asset.projection === 'dji-dual-fisheye' || /\.osv$/i.test(copy.path)) return {src, kind:'osmo'};
  if (asset.kind === 'audio' && !hasCleanAudio(asset)) return {kind:'tone'};
  return {src, kind:asset.kind === 'audio' ? 'audio' : 'video',
    timecode:asset.timecode_audio,clean:!!asset.timecode_audio?.ltc_channels?.length, muted:!!asset.audio_check_pending};
}
