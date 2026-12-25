import React,{useEffect,useState} from 'react';
import {stamp,safeLocalUrl} from './data.js';
import {apiPath,assetForApi} from './multivolume.js';
import {identityLabel} from './identity-label.js';
async function request(path,value){
 const options=value
  ? {keepalive:path.includes('/api/annotation') && JSON.stringify(value).length<14000,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)}
  : {cache:'no-store'};
 let response,result;
 try {
  response=await fetch(path,{signal:AbortSignal.timeout(45000),...options});
  result=await response.json();
 } catch {
  throw Error('Open Field Lab AI Progress to check the connection, then retry here.');
 }
 if(!response.ok) {
   const error = Error(result.error||'Check that the drive is connected, then retry.');
   error.retryable = response.status >= 500 || /locked|busy|timed out/i.test(error.message);
   throw error;
 }
 return result;
}
function NameForm({identity,entities=[],path,idKey,onSave}){const [name,setName]=useState(identity.name||'');useEffect(()=>setName(identity.name||''),[identity.id,identity.name]);return <form className="metadata-row" onSubmit={e=>{e.preventDefault();onSave(path,{[idKey]:identity.id,name});}}><input title={identity.id} aria-label={`Name ${identityLabel(identity,entities)}`} placeholder={identityLabel(identity,entities)} value={name} onChange={e=>setName(e.target.value)}/><button>Save</button></form>;}
function SameIdentityForm({identity,candidates,entities,kind,onSave}){const [target,setTarget]=useState(''),[name,setName]=useState('');const choices=entities.filter(e=>e.id!==identity.id&&candidates.some(c=>(c.person_id||c.face_id)===e.id));if(!choices.length)return null;const selected=choices.find(e=>e.id===target),conflict=identity.name&&selected?.name&&identity.name!==selected.name;return <form className="metadata-row" onSubmit={e=>{e.preventDefault();onSave(kind==='voice'?'/api/people/merge':'/api/face/merge',{source_id:identity.id,target_id:target,reason:'Operator confirmed same '+kind,...(conflict?{chosen_name:name}:{})});}}><select aria-label={`Same ${kind} as ${identityLabel(identity,entities)}`} value={target} onChange={e=>{setTarget(e.target.value);setName('');}} required><option value="">Same as…</option>{choices.map(e=><option key={e.id} value={e.id}>{identityLabel(e,entities)} · cosine {Number(candidates.find(c=>(c.person_id||c.face_id)===e.id)?.cosine).toFixed(3)}</option>)}</select>{conflict&&<input required placeholder="Name to keep" aria-label="Name to keep" value={name} onChange={e=>setName(e.target.value)}/>}<button>Merge {kind} groups</button></form>;}
import {NoteForm,CopyMetadata} from './ClipNotes.jsx';
import {flushTags} from './asset-tags.js';
import {editorFor,isComposing,flushClipNotes,recordingKeys,hasDraft} from './note-autosave.js';

export function MetadataPanel({asset,mode,onChanged,onSeek,apiBase='',readOnly=false,playhead=0,projectId,catalog}){
 const [data,setData]=useState(null),[error,setError]=useState(''),[saving,setSaving]=useState(false);
 const contentId=asset.content_id||asset.id;
 const [draftKey,...legacy]=recordingKeys(projectId,apiBase,asset);
 const recovered=legacy.filter(k=>hasDraft(k+':new'));
 const composer=React.useMemo(()=>editorFor(draftKey+':new'),[draftKey]);
 const composing=React.useSyncExternalStore(composer.subscribe,composer.snapshot);
 const url=apiPath(apiBase,'/api/annotations-state'+(mode==='people'?'':'?content_id='+encodeURIComponent(contentId)));
 const generation=React.useRef(0);
 async function load(){
   const call=++generation.current;
   try{
     const response=await request(url);
     if(call===generation.current){setData(response);setError('');}
   } catch(e){if(call===generation.current)setError(e.message);}
 }
 useEffect(()=>{
   load();
   const reload=()=>load();
   const changed=e=>{if(e.detail===draftKey)load();};
   window.addEventListener('field-lab-note-changed',changed);
   window.addEventListener('focus',reload);
   window.addEventListener('field-lab-tags-changed',reload);
   return()=>{generation.current++;window.removeEventListener('field-lab-note-changed',changed);window.removeEventListener('focus',reload);window.removeEventListener('field-lab-tags-changed',reload);};
 },[url]);
 async function save(path,value){
   if(readOnly||saving)return;
   setError('');setSaving(true);
   try{
     if(path==='/api/metadata/copy') {
       const source = value.source===contentId ? asset : catalog.assets.map(assetForApi).find(c=>(c.content_id||c.id)===value.source);
       if(!source || !(await Promise.all(recordingKeys(projectId,apiBase,source).map(flushClipNotes))).every(Boolean))throw Error('Finish the note on the source clip before copying.');
       if(!await flushTags(projectId,source))throw Error('Save the tags on the source clip before copying.');
     }
     const result=await request(apiPath(apiBase,path),value);
     if(path.startsWith('/api/metadata/')){
       // Retire the previous button immediately, even if the readback is delayed.
       setData(old=>old&&{...old,last_copy:null});
       window.dispatchEvent(new Event('field-lab-tags-changed'));
     }else void load();
     onChanged?.();
     return result;
   }catch(e){setError(e.message);}
   finally{setSaving(false);}
 }
 if(!data)return <p>{error||'Loading…'}{error&&<button onClick={load}>Retry</button>}</p>;
 const voices=new Set((data.observations||[]).filter(o=>o.content_id===contentId).map(o=>o.person_id));
 const faceObs=(data.face_observations||[]).filter(f=>f.content_id===contentId),faceIds=new Set(faceObs.map(f=>f.face_id));
 const people=(data.people||[]).filter(p=>!p.merged_into),faces=(data.faces||[]).filter(f=>!f.merged_into&&faceIds.has(f.id));
 const key=data.content_id||contentId;
 const notes=data.annotations.filter(a=>a.content_id===key),links=data.links.filter(l=>l.to_content===key);
 const formProps={draftKey,contentId,onSeek,playhead,duration:asset.duration,
   onSave:(path,value)=>request(apiPath(apiBase,path),value),
   onReload:()=>{window.dispatchEvent(new CustomEvent('field-lab-note-changed',{detail:draftKey}));onChanged?.();}};
 const active=notes.find(n=>n.id===composing.id);
 return <div className="metadata-panel" aria-busy={saving}>{error&&<p role="alert">{error}</p>}{data.edit_revision>data.indexed_edit_revision&&<p role="status" className="metadata-provenance">Updating search</p>}{data.index_error&&<p role="status">Search will retry. You can keep adding notes.</p>}{mode==='people'?<><h3>Voices</h3>{people.filter(p=>voices.has(p.id)).map(p=><article key={p.id}><small className="identity-id" title={p.id}>{identityLabel(p,people)}</small><NameForm identity={p} entities={people} path="/api/name" idKey="person_id" onSave={save}/><SameIdentityForm identity={p} candidates={data.observations.filter(o=>o.person_id===p.id).flatMap(o=>o.candidates||[])} entities={people} kind="voice" onSave={save}/></article>)}{!voices.size&&<p>No identified voices</p>}<h3>Faces</h3>{faces.map(face=><article key={face.id}><small className="identity-id" title={face.id}>{identityLabel(face,data.faces)}</small><div className="face-samples">{faceObs.filter(f=>f.face_id===face.id).map(f=><button key={f.observation_id} onClick={()=>onSeek(f.seconds)}><img src={safeLocalUrl(f.crop_ref||f.frame_ref)} alt="Face sample"/><time>{stamp(f.seconds)}</time></button>)}</div><NameForm identity={face} entities={data.faces} path="/api/face/name" idKey="face_id" onSave={save}/><SameIdentityForm identity={face} candidates={faceObs.filter(o=>o.face_id===face.id).flatMap(o=>o.candidates||[])} entities={data.faces.filter(f=>!f.merged_into)} kind="face" onSave={save}/><form className="metadata-row" onSubmit={e=>{e.preventDefault();const person_id=new FormData(e.currentTarget).get('person_id');save('/api/face/link',{face_id:face.id,person_id,reason:'Operator verified face and voice'});}}><select name="person_id" aria-label={`Voice linked to ${identityLabel(face,data.faces)}`} defaultValue={face.voice_link?.person_id||''} required><option value="">Select voice</option>{people.map(p=><option value={p.id} key={p.id}>{identityLabel(p,people)}</option>)}</select><button>Link face to voice</button>{face.voice_link&&<button type="button" onClick={()=>save('/api/face/unlink',{face_id:face.id,reason:'Operator removed face and voice link'})}>Unlink</button>}</form>{face.voice_link&&<p className="metadata-provenance">Linked by operator to {identityLabel(people.find(p=>p.id===face.voice_link.person_id)||face.voice_link.person_id,people)}</p>}</article>)}{!faces.length&&<p>No identified faces</p>}</>:<>{!readOnly&&<><NoteForm key={draftKey} {...formProps} composer={composer} current={active}/>
 {recovered.map(k=><div key={k}><small>Draft from another location</small>
   <NoteForm {...formProps} draftKey={k} current={notes.find(n=>n.id===editorFor(k+':new').snapshot().id)}/>
 </div>)}{catalog&&<CopyMetadata catalog={catalog} asset={asset} onSave={save} saving={saving} lastCopy={data.last_copy}/>}</>}{notes.filter(n=>readOnly||!isComposing(composing,n)).map(note=><article key={note.id}>{note.source==='operator'&&!readOnly?<NoteForm note={note} {...formProps} draftKey={legacy.find(k=>hasDraft(k+':'+note.id))||draftKey}/>:note.source==='operator'?<><p>{note.text}</p>{note.start!=null&&<button onClick={()=>onSeek(note.start)}>{stamp(note.start)}</button>}</>:note.source==='editorial_suggestion'?<><p>{note.text}</p><p className="metadata-provenance">AI editorial suggestion</p>{note.start!=null&&<button onClick={()=>onSeek(note.start)}>{stamp(note.start)}</button>}</>:<><p>{note.text}</p><p className="metadata-provenance">{note.source==='automatic_inheritance'?'Automatically inherited':'Inherited'} from similar clip · CLIP cosine {Number(note.metadata?.clip_cosine).toFixed(3)}</p>{note.metadata?.suggested_metadata?.tags?.length>0&&<p>Note tags: {note.metadata.suggested_metadata.tags.join(', ')}</p>}<button disabled={readOnly} onClick={()=>save('/api/annotation/remove-inherited',{annotation_id:note.id})}>Remove inherited note</button></>}</article>)}{links.length>0&&<h3>Suggested notes</h3>}{links.map(link=><article key={link.id}><p>{link.annotation_snapshot?.text}</p><p className="metadata-provenance">From {link.from_content} · CLIP cosine {Number(link.cosine).toFixed(3)}</p><div className="metadata-row"><button disabled={readOnly} onClick={()=>save('/api/link/accept',{link_id:link.id})}>Accept</button><button disabled={readOnly} onClick={()=>save('/api/link/reject',{link_id:link.id})}>Reject</button></div></article>)}</>}</div>;
}
