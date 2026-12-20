import React from 'react';
import {stamp} from './data.js';
import {correspondingTime,transcriptMessage} from './synced-audio.js';
import './synced-audio.css';

export function SyncedFiles({links,asset,mediaRef,onOpen}) {
  if(!links.length)return null;
  const camera=asset.kind==='video';
  return <section className="synced-files">
    <strong>{camera?'Synced audio':'Synced videos'} ({links.length})</strong>
    <div>{links.map(link=><button key={link.key} title={link.target.relative_path}
      onClick={()=>onOpen(link.target,correspondingTime(link,mediaRef.current?.currentTime||0))}>
      <span>{link.label} ↗</span>
      {camera&&link.label!==link.target.name&&<small>{link.target.name}</small>}
      <small>{stamp(link.from)}–{stamp(link.to)}</small>
    </button>)}</div>
  </section>;
}

export function TranscriptSources({asset,links,source,onChange}) {
  const sources=new Map([[asset.id,{target:asset,label:'Camera'}]]);
  for (const link of links) sources.set(link.target.id,link);
  return <div className="synced-sources" role="group" aria-label="Transcript source">
    <button aria-pressed={!source} onClick={()=>onChange('')}>All sources</button>
    {[...sources.values()].map(({target,label})=><button key={target.id} title={target.name}
      aria-pressed={source===target.id} onClick={()=>onChange(target.id)}>
      {label}{!target.transcript.length&&<small>{transcriptMessage(target)}</small>}
    </button>)}
  </div>;
}
