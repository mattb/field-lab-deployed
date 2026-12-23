function verifiedDigest(asset) {
  const digest = asset.original_content_id || asset.content_id;
  return !asset.provisional && /^[0-9a-f]{64}$/.test(digest) &&
    digest !== (asset.original_asset_id || asset.id) ? digest : null;
}

// Count a verified recording only once, even when another primary holds a copy.
// An offline or later copy may be the only one with a known duration.
export function footageTotal(assets) {
  const videos = new Map(), missingPreview = new Set();
  for (const asset of assets) {
    if (asset.kind !== 'video') continue;
    const key = verifiedDigest(asset) || asset;
    if (asset.status === 'library_only') missingPreview.add(key);
    const seconds = asset.duration;
    if (!videos.get(key)) videos.set(key, Number.isFinite(seconds) && seconds > 0 ? seconds : 0);
  }
  let seconds = 0, pending = 0;
  let unavailable = 0;
  for (const [key,duration] of videos) {
    if (duration) seconds += duration;
    else if (missingPreview.has(key)) unavailable++;
    else pending++;
  }
  const hours = Math.floor(seconds / 3600), minutes = Math.floor(seconds % 3600 / 60);
  const elapsed = hours ? hours+'h '+minutes+'m' : minutes ? minutes+'m' :
    seconds > 0 && seconds < 1 ? '<1s' : Math.floor(seconds)+'s';
  let label = !seconds && pending ? 'Counting video time…' :
    elapsed+' of video'+(pending?' · '+pending+' pending':'');
  if (unavailable) label = (seconds || pending ? label+' · ' : '')+unavailable+' missing LRF';
  return {seconds,pending,count:videos.size,label};
}

// Content identity and annotations belong to one primary. Never let a cached
// copy on a disconnected disk replace an editable clip on another project.
export function clipLocations(assets) {
  const groups = new Map(), canonical = new Map(), locations = new Map();
  for (const asset of assets) {
    const digest = verifiedDigest(asset);
    if (!digest) continue;
    const key = JSON.stringify([asset.primary_id || '', digest]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(asset);
  }
  for (const copies of groups.values()) {
    if (copies.length < 2) continue;
    copies.sort((a,b) => Number(a.available === false) - Number(b.available === false) ||
      (a.copy_rank ?? Infinity) - (b.copy_rank ?? Infinity) ||
      a.relative_path.localeCompare(b.relative_path, 'en', {numeric:true}));
    for (const a of copies) {
      canonical.set(a.id, copies[0].id);
      locations.set(a.id, copies);
    }
  }
  const resolve = id => canonical.get(id) || id;
  return {resolve, locations, clips: assets.filter(a => resolve(a.id) === a.id)};
}

// Collapse hits on re-copies without losing different moments or audio streams.
export function clipMatches(hits, index) {
  const seen = new Map(), matches = [];
  for (const hit of hits) {
    if (!index.locations.has(hit.assetId)) { matches.push(hit); continue; }
    const assetId = index.resolve(hit.assetId);
    const key = JSON.stringify([assetId, hit.kind, hit.seconds, hit.stream,
      hit.kind === 'file' ? '' : hit.text]);
    if (seen.has(key) && seen.get(key) !== hit.assetId) continue;
    seen.set(key, hit.assetId);
    matches.push({...hit, assetId});
  }
  return matches;
}
