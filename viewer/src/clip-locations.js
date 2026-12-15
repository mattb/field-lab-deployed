// Content identity and annotations belong to one primary. Never let a cached
// copy on a disconnected disk replace an editable clip on another project.
export function clipLocations(assets) {
  const groups = new Map(), canonical = new Map(), locations = new Map();
  for (const asset of assets) {
    const digest = asset.original_content_id || asset.content_id;
    if (asset.provisional || !/^[0-9a-f]{64}$/.test(digest) ||
        digest === (asset.original_asset_id || asset.id)) continue;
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
