import {voicePreview} from './CleanVideo.jsx';
import React,{useEffect,useId,useRef,useState} from 'react';
import {safeLocalUrl,stamp} from './data.js';
import {apiPath,scopedNotesUrl} from './multivolume.js';
import {matchingPeople,combineWith} from './person-names.js';
import './person-names.css';
import {compareEntries} from './browse.js';
export const personLabel=p=>p?.name||(p?.name_conflict?'Name needs review':'Person '+String(p?.id||'').replace(/^human_/,'').slice(0,8));
function AudioSample({sample,asset}){const preview=voicePreview(asset,sample);
 const ref=useRef(null),[playing,setPlaying]=useState(false),[error,setError]=useState('');
 return <div className="person-audio"><button disabled={!asset||asset.available===false} onClick={async()=>{const a=ref.current;if(playing){a.pause();setPlaying(false);return;}try{a.currentTime=preview.start;await a.play();setPlaying(true);setError('');}catch{setError('Audio unavailable');}}}>{playing?'Stop':'Play audio'} · {stamp(sample.start)}</button><small>{asset?.name}</small><audio ref={ref} preload="none" src={preview.src} onTimeUpdate={()=>{if(ref.current.currentTime>=preview.end){ref.current.pause();setPlaying(false);}}} onEnded={()=>setPlaying(false)} onError={()=>setError('Audio unavailable')}/>{error&&<span role="alert">{error}</span>}</div>;
}
function PersonNamePicker({label, value, setValue, selected, all, assets, picture, busy, onPick}) {
 const [open,setOpen]=useState(false), [active,setActive]=useState('');
 const id=useId();
 const matches=open&&!busy ? matchingPeople(all,value,selected) : [];
 const position=matches.findIndex(p=>p.id===active);
 const close=()=>{setOpen(false);setActive('');};
 function pick(p){
  close();
  onPick(combineWith(p,selected));
 }
 function keyDown(e){
  if(e.nativeEvent.isComposing)return;
  if(e.key==='Escape'&&open){e.preventDefault();close();return;}
  if(!matches.length)return;
  if(e.key==='Enter'&&position>=0){e.preventDefault();pick(matches[position]);return;}
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
   e.preventDefault();
   const next=e.key==='ArrowDown'?(position+1)%matches.length:
    (position<=0?matches.length-1:position-1);
   setActive(matches[next].id);
   document.getElementById(id+'-'+next)?.scrollIntoView({block:'nearest'});
  }
 }
 return <div className="person-name-picker">
  <input role="combobox" aria-label={label} aria-autocomplete="list" autoComplete="off"
   aria-expanded={!!matches.length} aria-controls={matches.length?id:undefined}
   aria-activedescendant={position>=0?id+'-'+position:undefined}
   placeholder="Name" maxLength={200} value={value} disabled={busy}
   onFocus={()=>setOpen(true)} onClick={()=>setOpen(true)} onBlur={close}
   onChange={e=>{setValue(e.target.value);setActive('');setOpen(true);}} onKeyDown={keyDown}/>
  {matches.length>0&&<div className="person-name-options" role="listbox" aria-label="Combine with an existing person" id={id}>
   {matches.map((p,i)=>{
    const first=assets.get(p.appearances[0]?.content_id)?.name;
    return <button type="button" className="person-candidate" tabIndex={-1}
     role="option" id={id+'-'+i} key={p.id} aria-selected={p.id===active}
     onMouseDown={e=>e.preventDefault()} onClick={()=>pick(p)}>
     {picture(p)}<span>Combine with <strong>{p.name}</strong>
      <small>{p.appearances.length} {p.appearances.length===1?'file':'files'}{first?' · '+first:''}</small>
     </span>
    </button>;
   })}
  </div>}
 </div>;
}
function PersonForm({person,save,busy,all,assets,picture,onPick}){
 const [name,setName]=useState(person.name||''),[notes,setNotes]=useState(person.notes||'');
 const [baseline,setBaseline]=useState({name:person.name,notes:person.notes});
 useEffect(()=>{setName(person.name||'');setNotes(person.notes||'');setBaseline({name:person.name,notes:person.notes});},[person.id]);
 // A confirmation may arrive on a later read after the connection recovers.
 // Only advance fields whose current drafts already match that read.
 useEffect(()=>{
  setBaseline(old=>({
   name:(name.trim()||null)===person.name?person.name:old.name,
   notes:notes.trim()===person.notes?person.notes:old.notes,
  }));
 },[person.name,person.notes]);
 const [pending,setPending]=useState(false);
 const changedElsewhere=baseline.name!==person.name||baseline.notes!==person.notes;
 return <><form className="metadata-row" onSubmit={e=>{e.preventDefault();save('/api/people/name',{person_id:person.id,name:name.trim()||null}).then(ok=>{if(ok)setBaseline(old=>({...old,name:name.trim()||null}));});}}><PersonNamePicker label="Person name" value={name} setValue={setName} selected={[person.id]}
   all={all} picture={picture} assets={assets} busy={busy||changedElsewhere}
   onPick={payload=>{if(notes!==baseline.notes){setPending(true);return;}onPick(payload);}}/><button disabled={changedElsewhere||busy}>Save name</button></form>{pending&&notes!==baseline.notes&&<p role="alert">Save your person notes first, then choose the name again.</p>}{person.name_conflict&&<p role="alert">Existing names disagree. Choose a name after reviewing the samples. All original labels are retained below.</p>}{person.aliases.length>0&&<details><summary>Name history</summary>{person.aliases.map((a,i)=><p key={i}>{a.name} · {a.modality==='face'?'image sample':'audio sample'}</p>)}</details>}<form onSubmit={e=>{e.preventDefault();save('/api/people/note',{person_id:person.id,text:notes}).then(ok=>{if(ok)setBaseline(old=>({...old,notes:notes.trim()}));});}}><label>Person notes<textarea value={notes} onChange={e=>setNotes(e.target.value)}/></label><button disabled={changedElsewhere||busy}>Save notes</button>{changedElsewhere&&<p role="alert">This person changed. Your draft is kept. <button type="button" onClick={()=>{setName(person.name||'');setNotes(person.notes||'');setBaseline({name:person.name,notes:person.notes});}}>Load saved values</button></p>}</form></>;
}
export function PeopleReview({catalog,onOpen,sortMode='alpha',contentId=null,revision=0,onChanged,apiBase='',reviewPath='/api/people/review',readOnly=false}){
 const [picks,setPicks]=useState([]),[groupName,setGroupName]=useState('');
 const [data,setData]=useState(null),[selected,setSelected]=useState(''),[compare,setCompare]=useState(''),[presence,setPresence]=useState('all'),[error,setError]=useState(''),[busy,setBusy]=useState(false),[saved,setSaved]=useState('');
 const generation=useRef(0),writing=useRef(false);
 const [needsRead,setNeedsRead]=useState(false);
 const recovery=useRef(null);
 const [retry,setRetry]=useState(0);
 async function load(){
  const id=++generation.current;
  try{
   const r=await fetch(apiPath(apiBase,reviewPath),{cache:'no-store',signal:AbortSignal.timeout(30000)});
   if(!r.ok)throw Error();
   const d=await r.json();
   if(id!==generation.current)return;
   setData(d);setNeedsRead(false);
   const pending=recovery.current;
   if(pending){
    recovery.current=null;
    const current=d.people.find(p=>p.id===pending.id);
    if(current&&pending.field&&current[pending.field]===pending.expected&&
       !(pending.field==='name'&&current.name_conflict)){
     setSaved(pending.message);setError('');onChanged?.();
    }else{
     setSaved('');
     setError(pending.field?'Your entry is still here. Check it before saving again.':'Check the latest People list before trying again.');
    }
   }
  }catch{
   if(id===generation.current){setNeedsRead(true);setRetry(n=>n+1);}
  }
 }
 useEffect(()=>{
  if(!writing.current)load();
  return ()=>{if(!writing.current)generation.current++;};
 },[catalog.project.id,revision,apiBase,reviewPath]);
 useEffect(()=>{
  if(!needsRead||busy)return;
  const timer=setTimeout(load,4000);
  return ()=>clearTimeout(timer);
 },[needsRead,busy,retry,catalog.project.id,apiBase,reviewPath]);
 async function save(path,value){
  if(readOnly||writing.current||needsRead)return false;
  writing.current=true;generation.current++;setBusy(true);setError('');setSaved('Saving…');
  const field=path.endsWith('/name')?'name':path.endsWith('/note')?'notes':null;
  const message=field==='name'?'Name saved.':path.includes('/combine')?'People combined.':'Saved.';
  const timer=setTimeout(()=>setSaved('Still saving… Keep this page open.'),4000);
  try{
   const r=await fetch(apiPath(apiBase,path),{method:'POST',headers:{'Content-Type':'application/json'},
    signal:AbortSignal.timeout(45000),body:JSON.stringify({...value,base_revision:data.edit_revision})});
   const d=await r.json();
   clearTimeout(timer);
   if(!r.ok){
    setSaved('');
    if(r.status===409&&d.available!==false){
     setError('People changed. Check the latest details before saving again.');
     await load();
    }else if(d.available===false)setError('Connect the ingest drive and try saving again.');
    else if(/database|disk i\/o|too many open files/i.test(d.error||''))
     setError('Couldn’t save. Check the ingest drive connection and try again. If this continues, choose Export diagnostics.');
    else if(r.status===400)setError(d.error||'Check your entry and try again.');
    else throw Error();
    return false;
   }
   setSaved(message+' Updating People…');
   // A slow or unavailable review list does not undo a committed edit.
   if(path.endsWith('/name')||path.endsWith('/note')){
    const change=path.endsWith('/name')?{name:value.name}:{notes:value.text.trim()};
    setData(old=>({...old,people:old.people.map(p=>p.id===value.person_id?{...p,...change}:p)}));
   }
   if(d.person_id)setSelected(d.person_id);
   setCompare('');
   await load();
   setSaved(message);onChanged?.();return true;
  }catch{
   clearTimeout(timer);
   // The write may have committed. Read back the exact value; never replay a
   // mutation (especially a merge or undo) after a lost acknowledgement.
   recovery.current={id:value.person_id,field,message,
    expected:field==='name'?value.name:value.text?.trim()};
   setSaved('Checking whether your change was saved…');
   await load();
   return false;
  }finally{clearTimeout(timer);writing.current=false;setBusy(false);}
 }
 const feedback=<div className="people-feedback">
  {saved&&<span role="status">{saved}</span>}
  {error&&<span role="alert">{error}</span>}
  {needsRead&&<>{!error&&' Reconnecting… '}<button disabled={busy} onClick={()=>load()}>Reload People</button></>}
 </div>;
 if(!data)return needsRead?feedback:<p role="status">Loading people…</p>;
 const assets=new Map(catalog.assets.flatMap(a=>[[a.content_id||a.id,a],...(apiBase&&a.original_content_id?[[a.original_content_id,a]]:[])]));
 const all=data.people,people=all.filter(p=>!contentId||p.appearances.some(a=>a.content_id===contentId)).filter(p=>presence==='all'||p.appearances.some(a=>(!contentId||a.content_id===contentId)&&(presence==='visible'?a.visible:presence==='heard'?a.heard:a.visible&&a.heard))).map(p=>({...p,count:p.appearances.length})).sort((a,b)=>compareEntries(sortMode)({...a,name:personLabel(a)},{...b,name:personLabel(b)}));
 const person=all.find(p=>p.id===selected),other=all.find(p=>p.id===compare);
 const picture=p=>p.face_samples[0]?<img loading="lazy" src={safeLocalUrl(scopedNotesUrl(apiBase,p.face_samples[0].crop_ref||p.face_samples[0].frame_ref))} alt={personLabel(p)}/>:<span className="person-placeholder" aria-label="Audio-only person">♪</span>;
 function samples(p){return <div className="person-samples">{p.members.map(member=><article key={member.modality+member.evidence_id}><div className="person-sample-images">{p.face_samples.filter(f=>member.modality==='face'&&f.evidence_id===member.evidence_id).map(f=><button key={f.observation_id} onClick={()=>{const a=assets.get(f.content_id);if(a)onOpen(a.id,f.seconds);}} title={'View '+stamp(f.seconds)}><img src={safeLocalUrl(scopedNotesUrl(apiBase,f.crop_ref||f.frame_ref))} alt="Image sample"/><small>{stamp(f.seconds)}</small></button>)}</div>{p.voice_samples.filter(v=>member.modality==='voice'&&v.evidence_id===member.evidence_id).map(v=><AudioSample key={v.observation_id} sample={v} asset={assets.get(v.content_id)}/>)}{p.members.length>1&&<button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/detach',{person_id:p.id,modality:member.modality,evidence_id:member.evidence_id,reason:'Operator separated incorrect identity evidence'})}>Separate these samples</button>}</article>)}</div>;}
 async function combine(value){
  if(await save('/api/people/combine-many',value)){
   setPicks([]);setGroupName('');
  }
 }
 return <section className="people-review" onInput={()=>{if(!busy&&!needsRead){setSaved('');setError('');}}}>{feedback}<div className="review-header"><h2>People ({people.length})</h2><select aria-label="Person presence" value={presence} onChange={e=>setPresence(e.target.value)}><option value="all">All appearances</option><option value="visible">Visible</option><option value="heard">Heard</option><option value="both">Visible and heard in a file</option></select></div>{readOnly&&<p className="metadata-provenance">{apiBase?'Connect this volume to edit people.':'Choose a volume to edit its people. Identities from different volumes are kept separate.'}</p>}{!readOnly && picks.length>0&&<form className="metadata-row" onSubmit={e=>{e.preventDefault();combine({person_ids:picks,name:groupName.trim()});}}>
  <span>Combine as</span><PersonNamePicker label="Combine as" value={groupName} setValue={setGroupName}
   selected={picks} all={all} picture={picture} assets={assets} busy={busy} onPick={combine}/>
  <button disabled={busy||needsRead||picks.length<2||!groupName.trim()}>Combine {picks.length} selected</button>
  <button type="button" onClick={()=>{setPicks([]);setGroupName('');}}>Clear selection</button>
  <span>{picks.map(id=>all.find(p=>p.id===id)).filter(Boolean).map(p=>personLabel(p)).join(', ')}</span>
 </form>}
 <div className="review-layout"><div className="face-grid">{people.map(p=><div key={p.id}>
  {!readOnly&&<label className="clip-option"><input type="checkbox" disabled={busy} checked={picks.includes(p.id)}
    aria-label={'Select '+personLabel(p)} onChange={e=>{
     if(e.target.checked&&!picks.length)setGroupName(p.name||'');
     setPicks(e.target.checked?[...picks,p.id]:picks.filter(id=>id!==p.id));
    }}/>Select</label>}
  <button disabled={busy} className={'face-card '+(p.id===selected?'selected':'')} onClick={()=>{if(!needsRead){setSaved('');setError('');}setSelected(p.id);setCompare('');}}>{picture(p)}<strong>{personLabel(p)}</strong>{p.primary_label&&<small>{p.primary_label}</small>}<small>({p.count}) · {p.members.some(m=>m.modality==='face')?'Visible':''}{p.members.some(m=>m.modality==='voice')?(p.members.some(m=>m.modality==='face')?' · Heard':'Heard'):''}</small></button></div>)}</div><div className="review-detail">{person?<><h3>{personLabel(person)}</h3><fieldset disabled={readOnly||busy||needsRead}><PersonForm key={person.id} person={person} all={all} assets={assets} picture={picture} onPick={combine} save={save} busy={busy||readOnly}/></fieldset>{samples(person)}<h3>Appearances</h3>{person.appearances.map(a=><button className="person-appearance" key={a.content_id} onClick={()=>{const asset=assets.get(a.content_id);if(asset)onOpen(asset.id,a.seconds);}}>{assets.get(a.content_id)?.name||'File'} · {a.visible?'Visible':''}{a.heard?(a.visible?' + heard':'Heard'):''}</button>)}<h3>Review matches</h3><p>Audio and image matches are independent. Sharing a file or time window suggests a connection; it does not establish identity.</p>{data.candidates.filter(c=>c.subject_id===person.id||c.candidate_id===person.id).slice(0,8).map((c,i)=>{const p=all.find(p=>p.id===(c.subject_id===person.id?c.candidate_id:c.subject_id));return p&&<article key={i}><button className="person-candidate" onClick={()=>setCompare(p.id)}>{picture(p)}<span>{personLabel(p)} · {c.kind==='cooccurrence'?`${c.window_count} shared windows in ${c.clip_count} files`:`Similarity ${c.cosine.toFixed(3)}`}</span></button>{c.windows?.slice(0,3).map((w,i)=><AudioSample key={i} sample={w} asset={assets.get(w.content_id)}/>)}</article>;})}<label>Compare with<select aria-label="Compare person" value={compare} onChange={e=>setCompare(e.target.value)}><option value="">Choose person</option>{all.filter(p=>p.id!==person.id).map(p=><option key={p.id} value={p.id}>{personLabel(p)}</option>)}</select></label>{other&&<div className="face-comparison"><h3>{personLabel(other)}</h3>{samples(other)}<button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/combine',{source_id:other.id,target_id:person.id,reason:'Operator reviewed the samples and confirmed the same person'})}>Same person — combine</button><button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/reject',{person_a:person.id,person_b:other.id})}>Different people — keep separate</button></div>}</>:<p>Select a person to name them, play samples and review matches.</p>}</div></div><details><summary>Recent changes</summary>{data.history.map((h,i)=><div className="metadata-row" key={h.id}><span>{h.operation.replace(/^unified_/,'').replaceAll('_',' ')} · {new Date(h.created_at*1000).toLocaleString()}</span>{i===0&&!h.undone&&<button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/undo',{event_id:h.id})}>Undo last change</button>}</div>)}</details></section>;
}
