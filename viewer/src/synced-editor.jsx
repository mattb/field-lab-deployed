import React,{useState} from 'react';
import {correspondingTime,suggestedOffset} from './synced-audio.js';

export function SyncEditor({asset,links,assets,onChanged,suggestions=[],onOpen,mediaRef}){
 const [open,setOpen]=useState(false),[choice,setChoice]=useState(''),[offset,setOffset]=useState('0');
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
 if(asset.available===false||asset.kind!=='video'||!/[.](mov|mp4)$/i.test(asset.name))return null;
 const linked=links.find(l=>l.target.id===choice);
 const candidates=open?assets.filter(a=>a.kind==='audio'&&/[.]wave?$/i.test(a.name)&&
  !links.some(l=>l.target.id===a.id)&&a.available!==false).sort((a,b)=>a.relative_path.localeCompare(b.relative_path)):[];
 const cameraDuration=asset.duration;
 const chosen=linked?.target||candidates.find(a=>a.id===choice);
 const value=Number(offset);
 const adjusted=suggestedOffset(linked);
 const ready=[cameraDuration,chosen?.duration].every(d=>Number.isFinite(d)&&d>0);
 const overlaps=seconds=>ready&&Number.isFinite(seconds)&&seconds<cameraDuration&&seconds+chosen.duration>0;
 const valid=offset.trim()&&overlaps(value);
 function pick(id){
  setChoice(id);setMessage('');
  const link=links.find(l=>l.target.id===id)||suggestions.find(l=>l.target.id===id);
  setOffset(link?String(+link.shift.toFixed(6)):'0');
 }
 async function change(action,seconds=value){
  const rescan=action==='rescan';
  if((!chosen&&!rescan)||busy)return;
  setBusy(true);setMessage(rescan?'Checking timecode…':'Saving…');
  try{
   const result=await fetch('/api/synced-audio',{method:'POST',signal:AbortSignal.timeout(rescan?120000:30000),
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify(rescan?{video_id:asset.id,action}:{video_id:asset.id,audio_id:chosen.id,action,offset_seconds:seconds})});
   if(!result.ok){setMessage(rescan||result.status===409?'Check both drives are connected, then try again.':'Check the recording and offset, then try again.');return;}
   const update=await result.json();
   onChanged(update);setChoice('');setOffset('0');setMessage(rescan?'Timecode checked.':action==='unlink'?'Unlinked. Both originals are unchanged.':'Sync saved.');
  }catch{setMessage(rescan?'Timecode check interrupted. Try again.':'Save unconfirmed. Check the linked files before trying again.');}
  finally{setBusy(false);}
 }
 const option=a=><option key={a.id} value={a.id}>{a.primary_label? a.primary_label+' / ':''}{a.relative_path}</option>;
 return <>
 {suggestions.length>0&&<section className="synced-files">
  <strong>Possible matches</strong>
  <div>{suggestions.map(link=><div key={link.key}>
   <button title={link.target.relative_path} onClick={()=>onOpen(link.target,correspondingTime(link,mediaRef.current?.currentTime||0))}>
    Listen to {link.target.name} ↗
   </button>
   <button disabled={busy} onClick={()=>{pick(link.target.id);setOpen(true);}}>Set up link</button>
  </div>)}</div>
 </section>}
 <details className="sync-editor" open={open} onToggle={e=>setOpen(e.currentTarget.open)}>
  <summary>{links.length?'Adjust audio sync':'Link a WAV recording'}</summary>
  {open&&<fieldset disabled={busy}>
   {!suggestions.length&&!asset.timecode_audio&&asset.audio_match_reason==='no_clock'&&<span>No matching timecode. Set an offset to sync by hand.</span>}
   <label>Recording <select value={choice} onChange={e=>pick(e.target.value)}>
    <option value="">Choose a WAV file</option>
    {links.length>0&&<optgroup label="Linked">{links.map(l=>option(l.target))}</optgroup>}
    {suggestions.length>0&&<optgroup label="Possible matches">{suggestions.map(l=>option(l.target))}</optgroup>}
    <optgroup label="Available">{candidates.filter(a=>!suggestions.some(l=>l.target.id===a.id)).map(option)}</optgroup>
   </select></label>
   {chosen&&<>
    <label>Offset (seconds) <input type="number" step="any" value={offset} onChange={e=>setOffset(e.target.value)}/></label>
    <span>Use a negative number if the mic started first. For example, −3 starts the video three seconds into the WAV.</span>
    {overlaps(adjusted)&&<div>
     {linked.alignment.status==='drift'?'Timing changes through this take. This adjusts the middle only. ':'Based on matching sound in both recordings. '}
     <button onClick={()=>change('link',adjusted)}>Apply measured offset ({adjusted} s)</button>
    </div>}
    {!ready?<span>Waiting for both recording lengths. You can set the offset once they appear.</span>:!valid&&<span>Choose an offset where the recordings overlap.</span>}
    <div>
     <button disabled={!valid} onClick={()=>change('link')}>{linked?'Save offset':'Link audio'}</button>
     {linked&&<button onClick={()=>change('unlink')}>Unlink</button>}
     <button onClick={()=>change('reset')}>Use automatic sync</button>
    </div>
   </>}
   <div><button onClick={()=>change('rescan')}>Check timecode again</button></div>
   <span role="status">{message}</span>
  </fieldset>}
 </details></>;
}
