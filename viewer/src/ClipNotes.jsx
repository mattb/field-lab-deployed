import React, {useEffect, useMemo, useState, useSyncExternalStore} from 'react';
import {assetForApi} from './multivolume.js';
import {playheadTime, folderClips} from './note-times.js';
import './clip-notes.css';

import {editorFor} from './note-autosave.js';

export function NoteForm({draftKey, contentId, note, current=note, duration, playhead, onSave, onReload, onSeek, composer}) {
  const key = draftKey + ':' + (note?.id || 'new');
  const editor = useMemo(()=>composer||editorFor(key,note),[key,composer]);
  const draft = useSyncExternalStore(editor.subscribe,editor.snapshot);
  editor.send=onSave;
  editor.reload=onReload;
  editor.contentId=contentId;
  const update=editor.edit;
  useEffect(()=>{
    if (editor.snapshot().dirty) editor.flush();
    window.addEventListener('pagehide',editor.flush);
    window.addEventListener('online',editor.flush);
    return ()=>{
      window.removeEventListener('pagehide',editor.flush);
      window.removeEventListener('online',editor.flush);
      editor.flush();
    };
  },[editor]);
  const retriedDuration=React.useRef(0);
  useEffect(()=>{
    if (duration > 0 && draft.waitingForDuration && retriedDuration.current!==duration) {
      retriedDuration.current=duration;
      editor.flush();
    }
  },[duration,draft.waitingForDuration,editor]);
  useEffect(()=>{
    if (current) editor.refresh(current,true);
  },[editor,current]);
  return <form className="metadata-note" onSubmit={e=>{e.preventDefault();editor.flush();}}
    onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))editor.flush();}}>
    <fieldset>
      <label>Note<textarea placeholder="Write a note…" value={draft.text} onChange={e=>update({text:e.target.value})}/></label>
      <label>Note tags<input value={draft.tags} onChange={e=>update({tags:e.target.value})} placeholder="Comma separated"/></label>
      <div className="clip-times">
        {['start','end'].map((field,i)=><div key={field}>
          <label>{i?'To':'From'}<input placeholder="Optional" value={draft[field]}
            onChange={e=>update({[field]:e.target.value})}/></label>
          <button type="button" onClick={()=>update({[field]:playheadTime(playhead)})}>{i?'Set out':'Set in'}</button>
        </div>)}
        <small>Seconds, mm:ss or hh:mm:ss.sss · Leave both blank for the whole clip.</small>
      </div>
      <div className="metadata-row">
        {!note && !draft.conflict && (draft.id || draft.text.trim()) && <button type="button" onClick={async e=>{
          const textarea=e.currentTarget.form.querySelector('textarea');
          if (await editor.flush() && textarea.isConnected) { editor.accept(); textarea.focus(); }
        }}>New note</button>}
        {current?.start!=null&&<button type="button" onClick={()=>onSeek(current.start)}>{playheadTime(current.start)} – {playheadTime(current.end)}</button>}
        <span className="metadata-provenance" role="status">{draft.status}</span>
      </div>
      {draft.storageError && draft.dirty && <p role="alert">Keep this tab open until the note saves. Browser storage is full.</p>}
      {draft.conflict && !current ? <div role="alert">Your draft is kept. Check the saved note before continuing.
        <button type="button" onClick={onReload}>Reload saved note</button>
      </div> : draft.conflict ? <div role="alert">Saved note changed. Current text: {current.text}
        <button type="button" onClick={()=>editor.overwrite(current)}>Use my draft</button>
        <button type="button" onClick={()=>editor.accept(current)}>Load saved note</button>
      </div> : draft.error && <p role="alert">{draft.error}
        {draft.request && <button type="button" onClick={editor.flush}>Retry</button>}</p>}
    </fieldset>
  </form>;
}

export function CopyMetadata({catalog,asset,onSave,saving,lastCopy}) {
  const [open,setOpen] = useState(false);
  const clips = useMemo(()=>folderClips(catalog.assets,asset).map(assetForApi),
    [catalog.assets,asset.id,asset.relative_path]);
  const index = clips.findIndex(c=>c.id===asset.id);
  const previous = clips[index-1];
  const [checked,setChecked] = useState([]);
  const [timed,setTimed] = useState(false);
  const [message,setMessage] = useState('');
  const [anchor,setAnchor] = useState(null);
  const next = clips.slice(index+1);
  const current = asset.content_id || asset.id;
  function toggle(e,i) {
    const from = e.nativeEvent.shiftKey && anchor!==null ? anchor : i;
    const range = next.slice(Math.min(i,from),Math.max(i,from)+1).map(c=>c.id);
    setChecked(e.target.checked ? [...new Set([...checked,...range])] : checked.filter(id=>!range.includes(id)));
    setAnchor(i);
  }
  async function copy(source,targets) {
    if (!source || !targets.length) return;
    const result=await onSave('/api/metadata/copy',{request_id:crypto.randomUUID(),source,
      targets,include_timed:timed});
    if (!result) return;
    setChecked([]);setAnchor(null);
    setMessage(result.changed ? 'Updated '+result.changed+' clip'+(result.changed===1?'':'s') : 'Already applied');
  }
  async function undoCopy() {
    const result=await onSave('/api/metadata/undo-copy',{event_id:lastCopy.id,request_id:crypto.randomUUID()});
    if (result) setMessage('Copy undone');
  }
  if (index<0) return null;
  const target=lastCopy?.target;
  const destination=target===current?'this clip':target?
    clips.find(c=>(c.content_id||c.id)===target)?.name:
    lastCopy?.count && lastCopy.count+' clips';
  return <fieldset className="clip-copy" disabled={saving}>
    {previous&&<button title={previous.name} onClick={()=>copy(previous.content_id||previous.id,[current])}>Copy tags and notes from {previous.name}</button>}
    {next.length>0&&<details onToggle={e=>setOpen(e.currentTarget.open)}><summary>Apply tags and notes to following clips</summary>
      <p>Appends saved tags and operator notes. Clips are in filename order in this folder.</p>
      <div className="clip-picker">{open&&next.map((c,i)=><label key={c.id} className="clip-option">
        <input type="checkbox" checked={checked.includes(c.id)} onChange={e=>toggle(e,i)}/>{c.name}</label>)}</div>
      <button disabled={!checked.length || checked.length>500} onClick={()=>copy(current,next.filter(c=>checked.includes(c.id)).map(c=>c.content_id||c.id))}>Apply to {checked.length} selected clips</button>
      <button onClick={()=>{setChecked([]);setAnchor(null);}}>Clear selection</button>
    </details>}
    {(previous || next.length>0)&&<label className="clip-option"><input type="checkbox" checked={timed} onChange={e=>setTimed(e.target.checked)}/>Include timed notes</label>}
    {message && <span role="status">{message}</span>}
    {destination&&<button onClick={undoCopy}>Undo copy to {destination}</button>}
  </fieldset>;
}
