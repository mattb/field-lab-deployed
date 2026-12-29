import React from 'react';
import {recordingTime, ingestLocation} from './recording-time.js';
import {stamp} from './data.js';

export function RecordingTime({asset, compact=false}) {
  const time = recordingTime(asset);
  const ingest = ingestLocation(asset);
  if (compact && !time) return null;
  return <div style={{fontSize:13, lineHeight:1.5, marginTop:4, overflowWrap:'anywhere', fontVariantNumeric:'tabular-nums'}}>
    {time && <span title={time.source}>{time.label} {time.value}</span>}
    {!compact && <>
      {!time && asset.status==='ready' && <span>Recording date unavailable</span>}
      {asset.duration>0 && <span>{time || asset.status==='ready' ? ' · ' : ''}{stamp(asset.duration)}</span>}
      {ingest && <div title="Ingest folder">Ingested {ingest}</div>}
    </>}
  </div>;
}
