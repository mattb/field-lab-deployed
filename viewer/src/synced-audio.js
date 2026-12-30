// Link both directions from the same overlap. Only the video stores the relationship.
export function relatedAudio(selected, assets, locations) {
  return resolveRecordings(selected,assets,locations,'synced_audio');
}

// Suggestions are video-only. Keep them out of the player, transcripts and reverse links.
export function possibleAudio(selected, assets, locations, synced) {
  if(selected?.kind!=='video'||!selected.audio_candidates?.length)return [];
  return resolveRecordings(selected,assets,locations,'audio_candidates')
    .filter(link=>link.alignment && link.target.available!==false && !synced.some(item=>item.target.id===link.target.id));
}

function resolveRecordings(selected, assets, locations, field) {
  if (!selected) return [];
  const volume = assets;
  const local = new Map(volume.map(a => [JSON.stringify([a.primary_id,a.original_asset_id || a.id]), a]));
  const ids = new Map(volume.map(a => [a.id, a]));
  const resolve = id => ids.get(locations.resolve(id));
  const links = new Map();
  for (const video of volume) {
    const camera = resolve(video.id);
    if (!camera || video.kind !== 'video' || (selected.kind === 'video' && camera !== selected)) continue;
    for (const link of video[field] || []) {
      const audio = resolve((ids.get(link.asset_id) || local.get(JSON.stringify([video.primary_id,link.asset_id])))?.id);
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
      links.set(key,{key,target,label,from,to,shift,manual:!!link.manual,reason:link.reason,alignment:link.alignment,brief:!!link.brief_overlap});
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

export function sourceRows(asset,links,source){
  if(!source && links.length && asset?.kind==='video' && Array.isArray(asset.combined_transcript))
    return asset.combined_transcript;
  const rows=source&&Array.isArray(asset.synced_transcript)?asset.synced_transcript:transcriptRows(asset,links);
  return source?rows.filter(row=>row.sourceId===source.id):rows;
}

export function hasCleanAudio(asset) {
  const info=asset?.timecode_audio;
  if(!info?.ltc_channels?.length)return true;
  if(typeof info.has_clean_audio==='boolean')return info.has_clean_audio;
  return (info.audio_streams?.length?info.audio_streams:[info]).some(s=>s.listen_channels?.length);
}

export function matchMessage(asset){
  if(asset.audio_check_pending)return '';
  switch(asset.audio_match_reason){
    case 'checking_audio': return 'Checking mic recordings…';
    case 'possible_match': return '';
    case 'no_same_day': return 'No timecoded WAV found for this recording day.';
    case 'no_overlap': return 'The WAV recordings from this day don’t overlap this video.';
    case 'clock_conflict': return 'The recorded clocks disagree. You can link the recordings by hand.';
    case 'rate_mismatch': return 'The video and mic use different timecode rates.';
    case 'excluded': return 'Automatic sync is off for an unlinked WAV.';
    case 'no_clock': return asset.timecode_audio?'Recording date or timecode unavailable.':'';
    default: return asset.timecode_audio?.explanation || (asset.timecode_audio?'Timecode found. No overlapping recording linked yet.':'');
  }
}

export function transcriptMessage(asset) {
  if (asset.status==='library_only') return 'To get a transcript, put the matching .LRF beside the .OSV and restart Field Lab.';
  if (asset.status==='pending' || asset.transcript_state==='pending') return 'Waiting for transcription';
  if (asset.status==='error' || asset.status==='failed' || asset.transcript_state==='failed') return 'Transcription incomplete. Check AI Progress.';
  if (asset.transcript_state==='no_speech') return 'No speech detected';
  if (asset.transcript_state==='no_audio') return 'No audio track';
  return 'No transcript available';
}

export function emptyTranscript(asset,source,hasMics) {
  if(source?.transcript?.length)return 'No speech in this part of the recording';
  if(hasMics&&!source)return 'No transcript for this take yet';
  return transcriptMessage(source||asset);
}

export function suggestedOffset(link){
  const correction=link?.alignment?.correction_seconds;
  // The published shift already includes any automatic waveform adjustment.
  if(link?.alignment?.applied||!Number.isFinite(correction)||correction===0)return null;
  return +(link.shift+correction).toFixed(6);
}

export function alignmentLabel(alignment){
  if(alignment?.applied)return 'Aligned automatically by sound';
  if(alignment?.status==='confirmed')return 'Sound matches';
  if(alignment?.status==='drift')return 'Timing changes during take';
  if(alignment?.status==='offset'&&Number.isFinite(alignment.correction_seconds))
    return 'Sound differs by '+Math.round(Math.abs(alignment.correction_seconds)*1000)+' ms';
  return '';
}
