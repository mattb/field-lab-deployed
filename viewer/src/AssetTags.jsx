import React,{useEffect,useId,useMemo,useRef,useState} from 'react';
import {registerTags,tagNames,mergeTagChanges,trackTagSave,waitForTagSaves,formatTags,parseTags,sameTags,savedDraft,tagKey,readTagDraft,writeTagDraft,restoreTagDraft,tagDraftKey} from './asset-tags.js';

import {apiPath} from './multivolume.js';

import {ReactTags} from 'react-tag-autocomplete';
import './tag-navigation.css';

function TagOption({children,classNames,option,...props}){
 return <div className={classNames.option+(option.active?' is-active':'')+(option.selected?' is-selected':'')} {...props}>
  {children}{option.group_name&&<small className="tag-option-group">{option.group_name}</small>}
 </div>;
}

export function AssetTags({contentId,assetId,aliases=[],projectId,onChanged,apiBase='',readOnly=false,refreshKey}){
 const [text,setText]=useState(''),[saved,setSaved]=useState([]),[vocabulary,setVocabulary]=useState([]);
 const [loaded,setLoaded]=useState(false),[loading,setLoading]=useState(true),[saving,setSaving]=useState(false);
 const [error,setError]=useState(''),[conflict,setConflict]=useState(false),[status,setStatus]=useState('');
 const root=useRef(null),tagRevision=useRef(),pendingRefresh=useRef(false);
 const query=useRef(''),[queryText,setQueryText]=useState('');
 const input=useRef(null),alive=useRef(true),textRef=useRef(''),savedRef=useRef([]),revision=useRef(0);
 const savingRef=useRef(false),resave=useRef(false),blocked=useRef(false),loadRequest=useRef(null);
 const project=useRef(projectId||null),savedId=useRef(contentId);
 const draftKey=()=>project.current?tagDraftKey(project.current,contentId):null;
 const id=useId();
 const options=values=>parseTags(formatTags(values)).map(label=>({value:tagKey(label),label}));
 const selected=useMemo(()=>options(parseTags(text)),[text]);
 const suggestions=useMemo(()=>{
  const groups=new Map(vocabulary.filter(t=>t.group_name).map(t=>[tagKey(t.name),t.group_name]));
  return options(vocabulary).filter(t=>!selected.some(item=>item.value===t.value))
   .map(t=>({...t,group_name:groups.get(t.value)}));
 },[vocabulary,selected]);
 const key=tagKey(queryText);
 const exact=suggestions.find(t=>t.value===key);
 const alreadyAdded=selected.some(t=>t.value===key);
 const dirty=loaded&&!sameTags(parseTags([text,queryText].join(', ')),saved);
 function remember(value,acknowledged=false){
  const draft=[value,query.current].filter(Boolean).join(', ');
  // Reversing an edit can equal the old value while the first write is in flight.
  const clean=(acknowledged||!savingRef.current)&&sameTags(parseTags(draft),savedRef.current);
  writeTagDraft(draftKey(),clean?null:{value:draft,revision:revision.current,base:tagNames(savedRef.current)});
 }
 function update(value){textRef.current=value;setText(value);setStatus('');remember(value);}
 async function load(replace=true,discardDraft=false){
  loadRequest.current?.abort();const controller=new AbortController();loadRequest.current=controller;
  if(replace){setLoading(true);setError('');}
  try{
   if(replace)await waitForTagSaves(project.current,[contentId,assetId,...aliases]);
   if(controller.signal.aborted)return;
   const response=await fetch(apiPath(apiBase,'/api/asset-tags?content_id='+encodeURIComponent(contentId)),{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])});
   const data=await response.json();if(!response.ok)throw Error(data.error||'Could not load tags');
   if(!alive.current||controller.signal.aborted)return;
   setVocabulary(data.vocabulary||[]);if(data.project_id)project.current=apiBase?projectId:data.project_id;
   if(replace){
    tagRevision.current=data.tag_revision;
    savedId.current=data.content_id||contentId;savedRef.current=data.tags||[];setSaved(savedRef.current);revision.current=data.revision;
    const earlyKeys=[...new Set([assetId,...aliases])].filter(id=>id&&id!==contentId)
      .map(id=>tagDraftKey(project.current,id)).filter(k=>readTagDraft(k));
    const currentDraft=readTagDraft(draftKey());
    const drafts=earlyKeys.map(k=>readTagDraft(k));
    let draft=discardDraft?null:currentDraft;
    if(!discardDraft&&drafts.length){
     let values=savedRef.current;
     for(const edit of [...drafts,draft].filter(Boolean)){
      values=mergeTagChanges(edit.base||[],parseTags(edit.value),values);
     }
     draft={value:formatTags(values),revision:revision.current,base:tagNames(savedRef.current)};
     writeTagDraft(draftKey(),draft);
    }
    const restored=restoreTagDraft(draft,savedRef.current,revision.current);
    if(discardDraft||!restored.keep)for(const k of earlyKeys)writeTagDraft(k,null);
    query.current='';setQueryText('');if(input.current)input.current.input.value='';
    textRef.current=restored.value;setText(restored.value);setLoaded(true);blocked.current=restored.conflict;setConflict(restored.conflict);setStatus('');
    if(!restored.keep)writeTagDraft(draftKey(),null);
    if(restored.conflict)setError('Tags changed elsewhere. Your entry is kept; load the saved tags to review them.');
   }
  }catch(reason){if(alive.current&&!controller.signal.aborted&&replace)setError(reason instanceof TypeError||reason.name==='TimeoutError'?'Check Field Lab AI Progress and retry. Your draft stays in this browser.':reason.message);}
  finally{if(alive.current&&!controller.signal.aborted&&replace)setLoading(false);}
 }
 useEffect(()=>{alive.current=true;load();return()=>{alive.current=false;loadRequest.current?.abort();};},[contentId,apiBase]);
 useEffect(()=>{
  const refresh=()=>{if(!savingRef.current)void load();};
  window.addEventListener('field-lab-tags-changed',refresh);
  return()=>window.removeEventListener('field-lab-tags-changed',refresh);
 },[contentId,apiBase]);
 // Management edits change the tag dictionary independently of clip selection.
 useEffect(()=>{
  if(refreshKey==null||refreshKey===tagRevision.current)return;
  if(savingRef.current){pendingRefresh.current=true;return;}
  if(loaded)void load();
 },[refreshKey]);
 const flight=useRef(null);
 useEffect(()=>registerTags(tagDraftKey(projectId,contentId),save));
 function save(){
  if(flight.current){resave.current=true;return flight.current;}
  flight.current=commit().finally(()=>{
   flight.current=null;
   if(resave.current&&!blocked.current){resave.current=false;return save();}
   if(alive.current&&pendingRefresh.current){pendingRefresh.current=false;void load();}
  });
  trackTagSave(draftKey(),flight.current);
  return flight.current;
 }
 async function commit(){
  if(readOnly||!loaded||blocked.current)return;
  if(savingRef.current){resave.current=true;return;}
  if(query.current.trim()){const next=formatTags(parseTags([textRef.current,query.current].join(', ')));query.current='';setQueryText('');if(input.current)input.current.input.value='';update(next);}
  const submitted=textRef.current,tags=parseTags(submitted);
  if(sameTags(tags,savedRef.current))return;
  savingRef.current=true;setSaving(true);setError('');setStatus('');
  try{
   const response=await fetch(apiPath(apiBase,'/api/asset-tags'),{method:'POST',signal:AbortSignal.timeout(45000),headers:{'Content-Type':'application/json'},body:JSON.stringify({content_id:contentId,tags,base_revision:revision.current,base_tag_revision:tagRevision.current,base_content_id:savedId.current,base_tags:tagNames(savedRef.current)})});
   const data=await response.json();
   if(!response.ok){
    if(response.status===409){blocked.current=true;if(alive.current)setConflict(true);}
    throw Error(response.status===409?'Tags changed elsewhere. Your entry is kept; load the saved tags to review them.':data.error||'Could not save tags');
   }
   tagRevision.current=data.tag_revision;
   savedId.current=data.content_id||contentId;savedRef.current=data.tags||[];revision.current=data.revision;
   for(const other of [assetId,...aliases]){
    if(!other||other===contentId)continue;
    const key=tagDraftKey(project.current,other),old=readTagDraft(key);
    if(old&&parseTags(old.value).every(name=>tags.some(t=>tagKey(t)===tagKey(name))))writeTagDraft(key,null);
   }
   const next=savedDraft(textRef.current,submitted,savedRef.current);
   textRef.current=next;
   remember(next,true);
   if(!alive.current)return;
   setSaved(savedRef.current);setVocabulary(data.vocabulary||[]);setText(next);
   setStatus(sameTags(parseTags([next,query.current].join(', ')),savedRef.current)?'Saved':'');onChanged?.();
  }catch(reason){if(alive.current){setError(reason instanceof TypeError||reason.name==='TimeoutError'?'Check Field Lab AI Progress and retry. Your draft stays in this browser.':reason.message);setStatus('');}}
  finally{
   savingRef.current=false;if(alive.current)setSaving(false);
  }
 }
 function changeTags(names,clearQuery=true){if(!clearQuery&&query.current.trim())names=[...names,...parseTags(query.current)];query.current='';setQueryText('');if(input.current)input.current.input.value='';update(formatTags(parseTags(names.join(', '))));void save();}
 return <form ref={root} className="asset-tags" onSubmit={event=>{event.preventDefault();void save();}}>
  <ReactTags renderOption={TagOption} id={id} ref={input} labelText="Tags" selected={selected} suggestions={suggestions}
   allowNew={!exact&&!alreadyAdded} suggestionsTransform={exact||alreadyAdded?()=>exact?[exact]:[]:undefined}
   activateFirstOption newOptionPosition="first" delimiterKeys={['Enter',',']} allowResize={false} isDisabled={readOnly||loading||!loaded}
   placeholderText={loading?'Loading…':'Add tags'} newOptionText='Add "%value%"' noOptionsText={alreadyAdded?'Already tagged':'No matching tags'}
   onValidate={value=>!!tagKey(value)&&!parseTags(textRef.current).some(name=>tagKey(name)===tagKey(value))}
   onAdd={tag=>changeTags([...parseTags(textRef.current),tag.label])}
   onDelete={index=>changeTags(parseTags(textRef.current).filter((_,at)=>at!==index),false)}
   onInput={value=>{query.current=value;setQueryText(value);setStatus('');remember(textRef.current);}}
   onFocus={()=>{if(loaded)void load(false);}} onBlur={()=>requestAnimationFrame(()=>{if(!root.current?.contains(document.activeElement))void save();})}
   ariaErrorMessage={error?id+'-error':undefined} isInvalid={!!error}/>
  {!readOnly&&dirty&&!saving&&!conflict&&<button type="submit">Save tags</button>}
  {(saving||status)&&<span className="asset-tags-status" role="status">{saving?'Saving…':status}</span>}
  {error&&<div className="asset-tags-error" id={id+'-error'} role="alert">{error} {(!loaded||conflict)&&<button type="button" onClick={()=>void load(true,conflict)}>{conflict?'Load saved tags':'Retry'}</button>}</div>}
 </form>;
}
