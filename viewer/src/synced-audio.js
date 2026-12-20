// Link both directions from the same overlap. Only the video stores the relationship.
export function relatedAudio(selected, assets, locations) {
  if (!selected) return [];
  const volume = assets.filter(a => a.primary_id === selected.primary_id);
  const local = new Map(volume.map(a => [a.original_asset_id || a.id, a]));
  const ids = new Map(volume.map(a => [a.id, a]));
  const resolve = id => ids.get(locations.resolve(id));
  const links = new Map();
  for (const video of volume) {
    const camera = resolve(video.id);
    if (video.kind !== 'video' || (selected.kind === 'video' && camera !== selected)) continue;
    for (const link of video.synced_audio || []) {
      const audio = resolve((ids.get(link.asset_id) || local.get(link.asset_id))?.id);
      if (audio?.kind !== 'audio' || (selected.kind === 'audio' && audio !== selected)) continue;
      const {start,end,offset_seconds:offset} = link;
      if (![start,end,offset].every(Number.isFinite) || end <= start) continue;
      const reverse = selected.kind === 'audio';
      const target = reverse ? camera : audio;
      const label = reverse ? target.name : link.channel_label || target.name;
      const from = reverse ? start-offset : start;
      const to = reverse ? end-offset : end;
      // selected timeline time = linked timeline time + shift
      const shift = reverse ? -offset : offset;
      const key = JSON.stringify([target.id,start,end,offset]);
      links.set(key,{key,target,label,from,to,shift});
    }
  }
  // A transmitter can roll several files during a long take.
  const counts = new Map();
  for (const {label} of links.values()) counts.set(label,(counts.get(label)||0)+1);
  for (const link of links.values()) {
    if (counts.get(link.label)>1) link.label=link.target.name;
  }
  return [...links.values()].sort((a,b)=>a.from-b.from || a.label.localeCompare(b.label));
}

export function correspondingTime(link,time) {
  const aligned = (time >= link.from && time < link.to ? time : link.from) - link.shift;
  return Math.max(0, aligned);
}

export function transcriptRows(asset, links) {
  if (!asset) return [];
  if (!links.length || asset.kind !== 'video') return asset.transcript;
  const rows = asset.transcript.map(s => ({...s,source:'Camera',sourceId:asset.id}));
  for (const {key,target,label,from,to,shift} of links) {
    for (const s of target.transcript) {
      const at = s.start + shift;
      const until = s.end + shift;
      // Retain a sentence crossing a cut and keep seeks inside this take.
      if (at >= to || (until > at ? until <= from : at < from)) continue;
      rows.push({...s,id:key+':'+s.id,source:label,sourceId:target.id,
        start:Math.max(from,at),end:Math.min(to,Math.max(at,until))});
    }
  }
  return rows.sort((a,b)=>a.start-b.start);
}

export function transcriptMessage(asset) {
  if (asset.status==='pending' || asset.transcript_state==='pending') return 'Waiting for transcription';
  if (asset.status==='error' || asset.status==='failed' || asset.transcript_state==='failed') return 'Transcription incomplete. Check AI Progress.';
  if (asset.transcript_state==='no_speech') return 'No speech detected';
  if (asset.transcript_state==='no_audio') return 'No audio track';
  return 'No transcript available';
}
