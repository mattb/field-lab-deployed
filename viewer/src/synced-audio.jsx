import React from 'react';
import {stamp} from './data.js';
import {correspondingTime,transcriptMessage,matchMessage,alignmentLabel} from './synced-audio.js';
import './synced-audio.css';

export function SyncedFiles({links,asset,mediaRef,onOpen}) {
  if(!links.length)return matchMessage(asset)?<p className="sync-info">{matchMessage(asset)}</p>:null;
  const camera=asset.kind==='video';
  return <section className="synced-files">
    <strong>{camera?'Synced audio':'Synced videos'} ({links.length})</strong>
    <div>{links.map(link=><button key={link.key} title={link.target.relative_path}
      onClick={()=>onOpen(link.target,correspondingTime(link,mediaRef.current?.currentTime||0))}>
      <span>{link.label} ↗</span>
      {camera&&link.label!==link.target.name&&<small>{link.target.name}</small>}
      <small>{link.manual?'Manual offset':link.alignment?.method==='wide'?'Matched by sound':'Timecode'} · {link.brief?'Under 1 s of overlap':stamp(link.from)+'–'+stamp(link.to)}</small>
      {camera&&<small>{link.shift===0?'Starts with video':'Starts '+Math.abs(link.shift).toFixed(3)+' s '+(link.shift<0?'before':'after')+' video'}</small>}
      {alignmentLabel(link.alignment)&&<small>{alignmentLabel(link.alignment)}</small>}
    </button>)}</div>
  </section>;
}

export function TranscriptSources({asset,links,source,onChange}) {
  const sources=new Map([[asset.id,{target:asset,label:'Camera'}]]);
  for (const link of links) sources.set(link.target.id,link);
  return <div className="synced-sources" role="group" aria-label="Playback and transcript"><span style={{alignSelf:"center"}}>Audio &amp; transcript</span>
    <button aria-pressed={!source} onClick={()=>onChange('')}>Combined transcript</button>
    {[...sources.values()].map(({target,label})=><button key={target.id} title={target.name}
      aria-pressed={source===target.id} onClick={()=>onChange(target.id)}>
      {label}{!target.transcript.length&&<small>{transcriptMessage(target)}</small>}
    </button>)}
  </div>;
}
