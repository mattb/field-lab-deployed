import {apiPath} from './multivolume.js';

// Project and read-only shoot endpoints use the same query contract.
export function reviewUrl(base, path, {clip, person, matches}={}) {
  const url=apiPath(base,path);
  const params=person ? {person_id:person,...(matches?{matches:'1'}:{})}
    : clip ? {content_id:clip} : {summary:'1'};
  return url+'?'+new URLSearchParams(params);
}

// The caller owns cancellation. A timeout is retryable; a navigation is not.
export async function readPeople(url, signal, timeout=10000) {
  const request=AbortSignal.any([signal,AbortSignal.timeout(timeout)]);
  const response=await fetch(url,{signal:request,cache:'no-store'});
  if (!response.ok) throw Error('People read failed');
  const data=await response.json();
  request.throwIfAborted();
  if(!Array.isArray(data?.people))throw Error('People list unavailable');
  return data;
}

// Only keep recent, lightweight clip summaries in memory. Each revisit still
// reads through to the service so edits in another window are reflected.
const summaries=new Map();
export function recentSummary(key) {
  return summaries.get(key);
}
export function rememberSummary(key, data) {
  if(!key || !data.summary)return;
  summaries.delete(key);
  summaries.set(key,data);
  if(summaries.size>24)summaries.delete(summaries.keys().next().value);
}
export function clearSummaries(){summaries.clear();}

export function retryDelay(failures){
  return Math.min(8000, 1000 * 2**(failures-1));
}

// The Library already keeps the People sidebar up to date. Reuse that list
// for clip suggestions, including unnamed candidates for Review matches.
// A shoot's sidebar uses namespaced IDs, while writes go to the source volume.
export function clipDirectory(rows,primary=''){
  if(!Array.isArray(rows))return null;
  const prefix=primary?primary+'::':'';
  const local=id=>id.startsWith(prefix)?id.slice(prefix.length):id;
  return rows.filter(p=>(p.primary_id||'')===primary).map(p=>{
    const heard=new Set(p.heard_contents),visible=new Set(p.visible_contents);
    return {...p,id:local(p.id),face_samples:p.sample?[p.sample]:[],
      appearances:(p.contents||[]).map(id=>({content_id:local(id),heard:heard.has(id),visible:visible.has(id)}))};
  });
}

// Only publish names after the server has confirmed their permanent ID.
// Keep the navigation count correct while the next browse poll is in flight.
export function showAssignment(browse,{person_id,content_id,name},primary=''){
  if(!browse?.people||!person_id||!content_id)return browse;
  const prefix=primary?primary+'::':'';
  const id=prefix+person_id,clip=prefix+content_id;
  const found=browse.people.find(p=>p.id===id);
  if(!found&&!name)return browse;
  const entry=found||{id,name,primary_id:primary,contents:[]};
  const include=(ids=[])=>ids.includes(clip)?ids:[...ids,clip];
  const next={...entry,contents:include(entry.contents),manual_contents:include(entry.manual_contents)};
  return {...browse,people:found?browse.people.map(p=>p===found?next:p):[...browse.people,next]};
}

export function showClipAssignment(data,{person_id,content_id,name,revision},candidate){
  const previous=data.people.find(p=>p.id===person_id);
  const person=previous||candidate||{id:person_id,name,face_samples:[],appearances:[]};
  const appearance=person.appearances.find(a=>a.content_id===content_id);
  const next={...person,notes:person.notes??'',manual_contents:[content_id],
    appearances:[{seconds:0,...appearance,content_id,manual:true}]};
  return {...data,edit_revision:revision??data.edit_revision,
    people:previous?data.people.map(p=>p===previous?next:p):[...data.people,next]};
}
