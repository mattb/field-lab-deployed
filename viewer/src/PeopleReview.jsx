import {voicePreview} from './CleanVideo.jsx';
import React,{useEffect,useId,useMemo,useRef,useState} from 'react';
import {safeLocalUrl,stamp} from './data.js';
import {apiPath,scopedNotesUrl} from './multivolume.js';
import {matchingPeople,combineWith} from './person-names.js';
import './person-names.css';
import {reviewUrl,readPeople,rememberSummary,recentSummary,clearSummaries,retryDelay} from './people-reads.js';
import {compareEntries} from './browse.js';
export const personLabel=p=>p?.name||(p?.name_conflict?'Name needs review':'Person '+String(p?.id||'').replace(/^human_/,'').slice(0,8));
function AudioSample({sample,asset}){const preview=voicePreview(asset,sample);
 const ref=useRef(null),[playing,setPlaying]=useState(false),[error,setError]=useState('');
 return <div className="person-audio"><button disabled={!asset||asset.available===false} onClick={async()=>{const a=ref.current;if(playing){a.pause();setPlaying(false);return;}try{a.currentTime=preview.start;await a.play();setPlaying(true);setError('');}catch{setError('Audio unavailable');}}}>{playing?'Stop':'Play audio'} · {stamp(sample.start)}</button><small>{asset?.name}</small><audio ref={ref} preload="none" src={preview.src} onTimeUpdate={()=>{if(ref.current.currentTime>=preview.end){ref.current.pause();setPlaying(false);}}} onEnded={()=>setPlaying(false)} onError={()=>setError('Audio unavailable')}/>{error&&<span role="alert">{error}</span>}</div>;
}
function PersonNamePicker({onLookup,label, value, setValue, selected, all, assets, picture, busy, onPick}) {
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
   onFocus={()=>{setOpen(true);onLookup();}} onClick={()=>setOpen(true)} onBlur={close}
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
function PersonForm({onLookup,person,save,busy,all,assets,picture,onPick}){
 // Freeze only the field being edited. Background enrolment, tags and edits
 // to the other field can move the People revision while a draft is open.
 const [nameDraft,setNameDraft]=useState(null),[noteDraft,setNoteDraft]=useState(null);
 const [pending,setPending]=useState(false);
 const savedName={name:person.name,name_conflict:!!person.name_conflict};
 const savedNote={notes:person.notes};
 const name=nameDraft?.value??person.name??'';
 const notes=noteDraft?.value??person.notes??'';
 const nameChanged=nameDraft&&(nameDraft.baseline.name!==person.name||
    nameDraft.baseline.name_conflict!==savedName.name_conflict);
 const noteChanged=noteDraft&&noteDraft.baseline.notes!==person.notes;
 // This also handles a late read confirming a save after a lost response.
 useEffect(()=>{
  if(!person.name_conflict)setNameDraft(old=>old&&(old.value.trim()||null)===person.name?null:old);
 },[person.name,person.name_conflict]);
 useEffect(()=>{
  setNoteDraft(old=>old&&old.value.trim()===person.notes?null:old);
 },[person.notes]);
 function submitName(e){
  e.preventDefault();
  if(!nameChanged)save('/api/people/name',{person_id:person.id,name:name.trim()||null,
    baseline:nameDraft?.baseline??savedName}).then(ok=>{if(ok)setNameDraft(null);});
 }
 function submitNote(e){
  e.preventDefault();
  if(!noteChanged)save('/api/people/note',{person_id:person.id,text:notes,
    baseline:noteDraft?.baseline??savedNote}).then(ok=>{if(ok)setNoteDraft(null);});
 }
 return <>
  <form className="metadata-row" onSubmit={submitName}>
   <PersonNamePicker onLookup={onLookup} label="Person name" value={name}
    setValue={value=>setNameDraft({value,baseline:nameDraft?.baseline??savedName})}
    selected={[person.id]} all={all} picture={picture} assets={assets} busy={busy||!!nameChanged}
    onPick={payload=>{if(notes!==(person.notes??'')){setPending(true);return;}onPick(payload);}}/>
   <button disabled={!!nameChanged||busy}>Save name</button>
  </form>
  {nameChanged&&<p role="alert">The saved name changed. Your draft is still here.{' '}
   <button type="button" onClick={()=>setNameDraft(null)}>Load saved name</button>{' '}
   <button type="button" onClick={()=>setNameDraft({value:name,baseline:savedName})}>Keep my draft</button>
  </p>}
  {pending&&notes!==(person.notes??'')&&<p role="alert">Save your person notes first, then choose the name again.</p>}
  {person.name_conflict&&<p role="alert">Existing names disagree. Choose a name after reviewing the samples. All original labels are retained below.</p>}
  {person.aliases?.length>0&&<details><summary>Name history</summary>{person.aliases.map((a,i)=><p key={i}>{a.name} · {a.modality==='face'?'image sample':'audio sample'}</p>)}</details>}
  <form onSubmit={submitNote}>
   <label>Person notes<textarea value={notes} onChange={e=>setNoteDraft({value:e.target.value,baseline:noteDraft?.baseline??savedNote})}/></label>
   <button disabled={!!noteChanged||busy}>Save notes</button>
   {noteChanged&&<p role="alert">The saved notes changed. Your draft is still here.{' '}
    <button type="button" onClick={()=>setNoteDraft(null)}>Load saved notes</button>{' '}
    <button type="button" onClick={()=>setNoteDraft({value:notes,baseline:savedNote})}>Keep my draft</button>
   </p>}
  </form>
 </>;
}
// Optional data never blocks the first clip view, editing or other requests.
// Keep a successful response while the same person's details refresh.
function useDetails(url,revision) {
 const [result,setResult]=useState(null);
 useEffect(()=>{
  if(!url)return;
  const controller=new AbortController();
  let timer,failures=0;
  async function fetchDetails(){
   try{
    const data=await readPeople(url,controller.signal,30000);
    if(!controller.signal.aborted)setResult({url,data});
   }catch{
    if(controller.signal.aborted)return;
    setResult(old=>({url,failed:true,data:old?.url===url?old.data:null}));
    timer=setTimeout(fetchDetails,retryDelay(++failures));
   }
  }
  fetchDetails();
  return ()=>{controller.abort();clearTimeout(timer);};
 },[url,revision]);
 return result?.url===url?result:null;
}

export function PeopleReview({catalog,onOpen,sortMode='alpha',contentId=null,revision=0,onChanged,apiBase='',reviewPath='/api/people/review',readOnly=false}){
 const [picks,setPicks]=useState([]),[groupName,setGroupName]=useState('');
 const listUrl=reviewUrl(apiBase,reviewPath,{clip:contentId});
 const cacheKey=contentId?JSON.stringify([catalog.project.id,listUrl,revision,readOnly]):null;
 const [data,setData]=useState(()=>recentSummary(cacheKey)),[selected,setSelected]=useState(''),[compare,setCompare]=useState(''),[presence,setPresence]=useState('all'),[error,setError]=useState(''),[busy,setBusy]=useState(false),[saved,setSaved]=useState('');
 const request=useRef(null),mounted=useRef(false),writing=useRef(false);
 const [lookup,setLookup]=useState(false),[matches,setMatches]=useState(false);
 const [limit,setLimit]=useState(100);
 const onLookup=()=>setLookup(true);
 const scoped=data?.summary===true;
 const version=JSON.stringify([revision,data?.edit_revision,readOnly]);
 const directory=useDetails(scoped&&contentId&&(lookup||matches)?reviewUrl(apiBase,reviewPath):null,version);
 const details=useDetails(scoped&&selected?reviewUrl(apiBase,reviewPath,{person:selected}):null,version);
 const comparison=useDetails(scoped&&compare?reviewUrl(apiBase,reviewPath,{person:compare}):null,version);
 const suggestions=useDetails(scoped&&selected&&matches?reviewUrl(apiBase,reviewPath,{person:selected,matches:true}):null,version);
 const assets=useMemo(()=>new Map(catalog.assets.flatMap(a=>[[a.content_id||a.id,a],...(apiBase&&a.original_content_id?[[a.original_content_id,a]]:[])])),[catalog.assets,apiBase]);
 const people=useMemo(()=>{
  const sort=compareEntries(sortMode);
  return (data?.people||[]).flatMap(p=>{
    // A legacy full response still needs clipping. The scoped service already
    // resolved aliases such as an old ID after a duplicate was removed.
    const appearances=contentId&&!scoped?p.appearances.filter(a=>a.content_id===contentId):p.appearances;
    if(contentId&&!appearances.length)return [];
    if(presence!=='all'&&!appearances.some(a=>presence==='both'?a.visible&&a.heard:a[presence]))return [];
    const visible=appearances.some(a=>a.visible),heard=appearances.some(a=>a.heard);
    return [{...p,count:appearances.length,displayName:personLabel(p),presence:[visible&&'Visible',heard&&'Heard'].filter(Boolean).join(' · ')}];
   })
   .sort((a,b)=>sort({id:a.id,name:a.displayName,count:a.count,created_at:a.created_at},{id:b.id,name:b.displayName,count:b.count,created_at:b.created_at}));
 },[data,sortMode,contentId,presence,scoped]);
 function cancelRead(){request.current?.abort();}
 useEffect(()=>{
  mounted.current=true;
  return ()=>{mounted.current=false;cancelRead();};
 },[]);
 const [needsRead,setNeedsRead]=useState(false);
 const recovery=useRef(null);
 const [retry,setRetry]=useState(0);
 async function load(){
  if(!mounted.current)return;
  cancelRead();
  const controller=request.current=new AbortController();
  try{
   const d=await readPeople(listUrl,controller.signal);
   if(controller.signal.aborted)return;
   rememberSummary(cacheKey,d);
   setData(d);setNeedsRead(false);setRetry(0);
   setPicks(ids=>ids.filter(id=>d.people.some(p=>p.id===id)));
   setSelected(id=>id&&d.people.some(p=>p.id===id)?id:'');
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
   if(!controller.signal.aborted){setNeedsRead(true);setRetry(n=>n+1);}
  }
 }
 useEffect(()=>{
  if(!writing.current)load();
  return ()=>{if(!writing.current)cancelRead();};
 },[catalog.project.id,revision,listUrl,readOnly]);
 useEffect(()=>{
  if(!needsRead||busy)return;
  const timer=setTimeout(load,retryDelay(retry));
  return ()=>clearTimeout(timer);
 },[needsRead,busy,retry,catalog.project.id,listUrl,readOnly]);
 async function save(path,value){
  if(readOnly||writing.current||needsRead)return false;
  writing.current=true;cancelRead();clearSummaries();setBusy(true);setError('');setSaved('Saving…');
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
    const change=path.endsWith('/name')?{name:value.name,name_conflict:false}:{notes:value.text.trim()};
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
  }finally{clearTimeout(timer);clearSummaries();writing.current=false;setBusy(false);}
 }
 const feedback=<div className="people-feedback">
  {saved&&<span role="status">{saved}</span>}
  {error&&<span role="alert">{error}</span>}
  {needsRead&&<>{!error&&<span role="status">{data?'Showing saved people. Trying again…':'Loading people is taking longer. Trying again…'}</span>}<button disabled={busy} onClick={()=>load()}>Reload People</button></>}
 </div>;
 if(!data)return needsRead?feedback:<p role="status">Loading people…</p>;
 const all=directory?.data?.people||data.people;
 const person=data.people.find(p=>p.id===selected);
 const detail=scoped?details?.data?.people.find(p=>p.id===selected):person;
 const other=(scoped?comparison?.data?.people:all)?.find(p=>p.id===compare);
 const candidates=(scoped?suggestions?.data:data)?.candidates;
 const loadingNames=scoped&&contentId&&(lookup||matches)&&!directory;
 const failedDetails=details?.failed||comparison?.failed||suggestions?.failed;
 const picture=p=>p.face_samples[0]?<img loading="lazy" src={safeLocalUrl(scopedNotesUrl(apiBase,p.face_samples[0].crop_ref||p.face_samples[0].frame_ref))} alt={personLabel(p)}/>:<span className="person-placeholder" aria-label="Audio-only person">♪</span>;
 function samples(p){return <div className="person-samples">{p.members.map(member=><article key={member.modality+member.evidence_id}><div className="person-sample-images">{p.face_samples.filter(f=>member.modality==='face'&&f.evidence_id===member.evidence_id).map(f=><button key={f.observation_id} onClick={()=>{const a=assets.get(f.content_id);if(a)onOpen(a.id,f.seconds);}} title={'View '+stamp(f.seconds)}><img loading="lazy" src={safeLocalUrl(scopedNotesUrl(apiBase,f.crop_ref||f.frame_ref))} alt="Image sample"/><small>{stamp(f.seconds)}</small></button>)}</div>{p.voice_samples.filter(v=>member.modality==='voice'&&v.evidence_id===member.evidence_id).map(v=><AudioSample key={v.observation_id} sample={v} asset={assets.get(v.content_id)}/>)}{p.members.length>1&&<button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/detach',{person_id:p.id,modality:member.modality,evidence_id:member.evidence_id,reason:'Operator separated incorrect identity evidence'})}>Separate these samples</button>}</article>)}</div>;}
 async function combine(value){
  if(await save('/api/people/combine-many',value)){
   setPicks([]);setGroupName('');
  }
 }
 return <section className="people-review" onInput={()=>{if(!busy&&!needsRead){setSaved('');setError('');}}}>{feedback}
 {directory?.failed&&!needsRead?<p role="status">Some names may be missing. Checking again…</p>
  :failedDetails&&!needsRead&&<p role="status">Some details are taking longer. Trying again…</p>}
 <div className="review-header"><h2>People ({people.length})</h2><select aria-label="Person presence" value={presence} onChange={e=>{setPresence(e.target.value);setLimit(100);}}><option value="all">All appearances</option><option value="visible">Visible</option><option value="heard">Heard</option><option value="both">Visible and heard in a file</option></select>{loadingNames&&<span role="status">Looking up existing names…</span>}</div>{readOnly&&<p className="metadata-provenance">{apiBase?'Connect this volume to edit people.':'Choose a volume to edit its people. Identities from different volumes are kept separate.'}</p>}{!readOnly && picks.length>0&&<form className="metadata-row" onSubmit={e=>{e.preventDefault();combine({person_ids:picks,name:groupName.trim()});}}>
  <span>Combine as</span><PersonNamePicker onLookup={onLookup} label="Combine as" value={groupName} setValue={setGroupName}
   selected={picks} all={all} picture={picture} assets={assets} busy={busy} onPick={combine}/>
  <button disabled={busy||needsRead||picks.length<2||!groupName.trim()}>Combine {picks.length} selected</button>
  <button type="button" onClick={()=>{setPicks([]);setGroupName('');}}>Clear selection</button>
  <span>{picks.map(id=>all.find(p=>p.id===id)).filter(Boolean).map(p=>personLabel(p)).join(', ')}</span>
 </form>}
 <div className="review-layout"><div className="face-grid">{people.slice(0,limit).map(p=><div key={p.id}>
  {!readOnly&&<label className="clip-option"><input type="checkbox" disabled={busy} checked={picks.includes(p.id)}
    aria-label={'Select '+personLabel(p)} onChange={e=>{
     if(e.target.checked&&!picks.length)setGroupName(p.name||'');
     setPicks(e.target.checked?[...picks,p.id]:picks.filter(id=>id!==p.id));
    }}/>Select</label>}
  <button disabled={busy} className={'face-card '+(p.id===selected?'selected':'')} onClick={()=>{if(!needsRead){setSaved('');setError('');}setSelected(p.id);setCompare('');setMatches(false);}}>{picture(p)}<strong>{personLabel(p)}</strong>
   {p.primary_label&&<small>{p.primary_label}</small>}
   <small>{!contentId&&'('+p.count+') · '}{p.presence}</small>
  </button></div>)}
  {people.length>limit&&<button onClick={()=>setLimit(n=>n+100)}>Show more people</button>}
 </div>
 <div className="review-detail">{person?<><h3>{personLabel(person)}</h3>
  <fieldset disabled={readOnly||busy||needsRead}>
   <PersonForm key={person.id} person={person} all={all} assets={assets} picture={picture} onLookup={onLookup} onPick={combine} save={save} busy={busy||readOnly}/>
  </fieldset>
  {detail?<>{samples(detail)}
   <h3>Appearances</h3>
   {detail.appearances.map(a=><button className="person-appearance" key={a.content_id} onClick={()=>{const asset=assets.get(a.content_id);if(asset)onOpen(asset.id,a.seconds);}}>
    {assets.get(a.content_id)?.name||'File'} · {a.visible?'Visible':''}{a.heard?(a.visible?' + heard':'Heard'):''}
   </button>)}
  </>:!details?.failed&&<p role="status">{details?.data?'Samples are no longer available.':'Loading samples…'}</p>}
  <details key={person.id} open={matches} onToggle={e=>{setMatches(e.currentTarget.open);if(!e.currentTarget.open)setCompare('');}}>
   <summary>Review matches</summary>
   {matches&&<>
    <p>Sharing a file or time window suggests a connection. Use the samples to decide who belongs together.</p>
    {!candidates&&!suggestions?.failed&&<p role="status">Finding matches…</p>}
    {candidates?.filter(c=>c.subject_id===person.id||c.candidate_id===person.id).slice(0,8).map((c,i)=>{
     const p=all.find(p=>p.id===(c.subject_id===person.id?c.candidate_id:c.subject_id));
     return p&&<article key={i}>
      <button className="person-candidate" onClick={()=>setCompare(p.id)}>
       {picture(p)}<span>{personLabel(p)} · {c.kind==='cooccurrence'?c.window_count+' shared windows in '+c.clip_count+' files':'Similarity '+c.cosine.toFixed(3)}</span>
      </button>
      {c.windows?.slice(0,3).map((w,i)=><AudioSample key={i} sample={w} asset={assets.get(w.content_id)}/>)}
     </article>;
    })}
    <label>Compare with<select aria-label="Compare person" value={compare} onChange={e=>setCompare(e.target.value)}>
     <option value="">Choose person</option>
     {all.filter(p=>p.id!==person.id).map(p=><option key={p.id} value={p.id}>{personLabel(p)}</option>)}
    </select></label>
    {compare&&!other&&!comparison?.failed&&<p role="status">{comparison?.data?'Choose another person to compare.':'Loading comparison…'}</p>}
    {other&&<div className="face-comparison">
     <h3>{personLabel(other)}</h3>{samples(other)}
     <button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/combine',{source_id:other.id,target_id:person.id,reason:'Operator reviewed the samples and confirmed the same person'})}>Same person — combine</button>
     <button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/reject',{person_a:person.id,person_b:other.id})}>Different people — keep separate</button>
    </div>}
   </>}
  </details>
 </>:<p>{people.length?'Select a person to name them, play samples and review matches.':'No people found here.'}</p>}</div></div>
 <details><summary>Recent changes</summary>
  {data.history.map((h,i)=><div className="metadata-row" key={h.id}>
   <span>{h.operation.replace(/^unified_/,'').replaceAll('_',' ')} · {new Date(h.created_at*1000).toLocaleString()}</span>
   {i===0&&!h.undone&&<button disabled={busy||needsRead||readOnly} onClick={()=>save('/api/people/undo',{event_id:h.id})}>Undo last change</button>}
  </div>)}
 </details></section>;
}
