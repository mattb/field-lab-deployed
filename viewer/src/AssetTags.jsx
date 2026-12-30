import React,{useEffect,useLayoutEffect,useId,useMemo,useRef,useState} from 'react';
import {isNearName,rememberNames} from './name-matches.js';
import {resolveTagInput,tagChoices,postTags,registerTags,tagNames,mergeTagChanges,trackTagSave,waitForTagSaves,formatTags,parseTags,sameTags,savedDraft,tagKey,readTagDraft,writeTagDraft,restoreTagDraft,tagDraftKey} from './asset-tags.js';

import {apiPath} from './multivolume.js';

import {ReactTags} from 'react-tag-autocomplete';
import './tag-navigation.css';

function TagOption({children,classNames,option,choose,...props}){
 return <div className={classNames.option+(option.active?' is-active':'')+(option.create?' tag-create':'')+(option.selected?' is-selected':'')} {...props} onMouseDown={event=>event.preventDefault()} onClick={()=>choose(option)}>
  {option.create?'Create “'+option.name+'”':children}
  {option.disabled&&option.name&&<small> · Already tagged</small>}
  {option.recent&&<small> · Recent</small>}
  {Number.isInteger(option.count)&&<small> · {option.count} {option.count===1?'clip':'clips'}</small>}{option.group_name&&<small className="tag-option-group">{option.group_name}</small>}
 </div>;
}

export function AssetTags({browseTags,contentId,assetId,aliases=[],projectId,onPending,onChanged,apiBase='',readOnly=false,refreshKey,children}){
 const [text,setText]=useState(''),[saved,setSaved]=useState([]),[vocabulary,setVocabulary]=useState([]);
 const [loaded,setLoaded]=useState(false),[loading,setLoading]=useState(true),[saving,setSaving]=useState(false);
 const [error,setError]=useState(''),[conflict,setConflict]=useState(false),[status,setStatus]=useState('');
 const ready=useRef(false),submittedTags=useRef(null),retry=useRef(null);
 const root=useRef(null),tagRevision=useRef(),pendingRefresh=useRef(false);
 const query=useRef(''),[queryText,setQueryText]=useState('');
 const input=useRef(null),alive=useRef(true),textRef=useRef(''),savedRef=useRef([]),revision=useRef(0);
 const savingRef=useRef(false),resave=useRef(false),blocked=useRef(false),loadRequest=useRef(null);
 const project=useRef(projectId||null),savedId=useRef(contentId);
 const draftKey=()=>project.current?tagDraftKey(project.current,contentId):null;
 const id=useId();
 const scope='tags:'+projectId+':'+apiBase;
 const dictionary=useRef([]),held=useRef([]);
 function refreshVocabulary(tags){
  dictionary.current=(tags||[]).map(t=>typeof t==='string'?{name:t}:t);
  setVocabulary(dictionary.current);
 }
 const options=values=>parseTags(formatTags(values)).map(label=>({value:tagKey(label),label}));
 const selected=useMemo(()=>options(parseTags(text)),[text]);
 const counts=useMemo(()=>new Map(browseTags?.map(t=>[t.id,t.contents.length])),[browseTags]);
 const suggestions=useMemo(()=>tagChoices(queryText,vocabulary,parseTags(text),scope)
  .map(t=>({...t,count:counts.get(t.id)})),[queryText,vocabulary,text,scope,counts]);
 const pending=parseTags(queryText)[0];
 const needsChoice=pending&&suggestions.some(t=>t.create)&&(held.current.includes(pending)||suggestions.some(t=>!t.create&&isNearName(t.name,pending)));
 const dirty=loaded&&!sameTags(parseTags([text,queryText].join(', ')),saved);
 function remember(value,acknowledged=false){
  const pending=formatTags(parseTags(query.current));
  // Reversing an edit can equal the old value while the first write is in flight.
  const clean=(acknowledged||!submittedTags.current)&&!pending&&sameTags(parseTags(value),savedRef.current);
  writeTagDraft(draftKey(),clean?null:{value,query:pending,held:held.current,revision:revision.current,base:tagNames(savedRef.current),submitted:submittedTags.current,tagRevision:tagRevision.current});
 }
 function update(value){if(savingRef.current&&!blocked.current)onPending(!!parseTags(value).length);textRef.current=value;setText(value);setStatus('');remember(value);}
 async function load(replace=true,discardDraft=false){
  loadRequest.current?.abort();const controller=new AbortController();loadRequest.current=controller;
  if(replace){setLoading(true);setError('');}
  try{
   const waited=replace&&await waitForTagSaves(project.current,[contentId,assetId,...aliases]);
   if(controller.signal.aborted)return;
   const response=await fetch(apiPath(apiBase,'/api/asset-tags?content_id='+encodeURIComponent(contentId)),{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])});
   const data=await response.json();if(!response.ok)throw Error(data.error||'Could not load tags');
   if(!alive.current||controller.signal.aborted)return;
   refreshVocabulary(data.vocabulary);if(data.project_id)project.current=apiBase?projectId:data.project_id;
   if(replace){
    tagRevision.current=data.tag_revision;
    savedId.current=data.content_id||contentId;savedRef.current=data.tags||[];setSaved(savedRef.current);revision.current=data.revision;
    const earlyKeys=[...new Set([assetId,...aliases])].filter(id=>id&&id!==contentId)
      .map(id=>tagDraftKey(project.current,id)).filter(k=>readTagDraft(k));
    const currentDraft=readOnly?null:readTagDraft(draftKey());
    const drafts=earlyKeys.map(k=>readTagDraft(k));
    let draft=discardDraft?null:currentDraft;
    if(!readOnly&&!discardDraft&&drafts.length&&(!draft||draft.revision===revision.current)){
     let values=savedRef.current;
     for(const edit of [...drafts,draft].filter(Boolean)){
      values=mergeTagChanges(edit.base||[],parseTags(edit.value),values);
     }
     draft={value:formatTags(values),held:[...drafts,draft].flatMap(d=>d?.held||[]),query:formatTags(parseTags([...drafts,draft].map(d=>d?.query).join(','))),revision:revision.current,base:tagNames(savedRef.current),
      tagRevision:Math.min(tagRevision.current,...[...drafts,draft].filter(Boolean).map(d=>d.tagRevision??tagRevision.current))};
     // Once transferred, a removed chip must not reappear from an old path.
     if(writeTagDraft(draftKey(),draft))for(const key of earlyKeys)writeTagDraft(key,null);
    }
    const restored=restoreTagDraft(draft,savedRef.current,revision.current);
    if(!readOnly&&(discardDraft||!restored.keep))for(const k of earlyKeys)writeTagDraft(k,null);
    held.current=draft?.held||[];
    setQuery(draft?.query||'');
    ready.current=true;retry.current=null;submittedTags.current=null;
    textRef.current=restored.value;setText(restored.value);setLoaded(true);blocked.current=restored.conflict;setConflict(restored.conflict);setStatus('');
    if(!readOnly&&!restored.keep&&draft?.query)remember(restored.value,true);
    if(!readOnly&&!restored.keep&&!draft?.query){
     writeTagDraft(draftKey(),null);
     if(waited||draft&&!discardDraft)setStatus('Saved');
    }
    if(!readOnly&&restored.keep&&!restored.conflict){
     tagRevision.current=draft.tagRevision??tagRevision.current;
     if(restored.replay)retry.current=tagRequest(restored.replay);
     void save(false);
    }
    if(restored.conflict)setError('Tags changed elsewhere. Your entry is kept. Load the saved tags to review them.');
   }
  }catch(reason){if(alive.current&&!controller.signal.aborted&&replace)setError(reason instanceof TypeError||reason.name==='TimeoutError'?'Check Field Lab AI Progress and retry. Your draft stays in this browser.':reason.message);}
  finally{if(alive.current&&!controller.signal.aborted&&replace)setLoading(false);}
 }
 // Flush before the next form can read this clip. A blur callback may run
 // a frame later, or never run at all when navigation removes the input.
 useLayoutEffect(()=>{
  alive.current=true;load();
  return()=>{
   alive.current=false;loadRequest.current?.abort();
   if(query.current.trim())void save();
  };
 },[contentId,apiBase,readOnly]);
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
 function setQuery(value){
  query.current=value;setQueryText(value);
  if(input.current)input.current.input.value=value;
 }
 function applyInput(choice){
  const next=resolveTagInput(query.current,dictionary.current,parseTags(textRef.current),choice,held.current);
  // A merge can remove the very suggestion that prompted review.
  held.current=parseTags(next.query);
  setQuery(next.query);
  update(next.value);
 }
 function save(flushQuery=true){
  if(readOnly||!ready.current||blocked.current)return;
  // Completion of an earlier save must never accept a partial word.
  if(flushQuery&&query.current.trim())applyInput();
  if(flight.current){resave.current=true;return flight.current;}
  flight.current=commit().finally(()=>{
   flight.current=null;
   if(resave.current&&!blocked.current){resave.current=false;return save(false);}
   if(alive.current&&pendingRefresh.current){pendingRefresh.current=false;void load();}
  });
  trackTagSave(draftKey(),flight.current);
  return flight.current;
 }
 function tagRequest(tags){
  return {content_id:contentId,tags,base_revision:revision.current,base_tag_revision:tagRevision.current,
   base_content_id:savedId.current,base_tags:tagNames(savedRef.current)};
 }
 async function commit(){
  const tags=parseTags(textRef.current);
  if(!retry.current&&sameTags(tags,savedRef.current)){
   setError('');return;
  }
  onPending(!!tags.length);
  const body=retry.current||tagRequest(tags);
  const submitted=formatTags(body.tags);
  submittedTags.current=body.tags;
  remember(textRef.current);
  savingRef.current=true;setSaving(true);setError('');setStatus('');
  try{
   const data=await postTags(apiPath(apiBase,'/api/asset-tags'),body);
   submittedTags.current=null;retry.current=null;
   tagRevision.current=data.tag_revision;
   const previous=new Set(tagNames(savedRef.current).map(tagKey));
   savedId.current=data.content_id||contentId;savedRef.current=data.tags||[];revision.current=data.revision;
   const added=tagNames(savedRef.current).filter(name=>!previous.has(tagKey(name)));
   if(added.length)rememberNames(scope,added.map(name=>data.vocabulary?.find(t=>t.name===name)||{name}));
   for(const other of [assetId,...aliases]){
    if(!other||other===contentId)continue;
    const key=tagDraftKey(project.current,other),old=readTagDraft(key);
    if(old&&!old.query&&parseTags(old.value).every(name=>tags.some(t=>tagKey(t)===tagKey(name))))writeTagDraft(key,null);
   }
   const next=savedDraft(textRef.current,submitted,savedRef.current);
   textRef.current=next;
   remember(next,true);
   const done=sameTags(parseTags(next),savedRef.current);
   if(!done)resave.current=true;
   if(done)onChanged(!!savedRef.current.length,savedRef.current);
   if(!alive.current)return;
   setSaved(savedRef.current);refreshVocabulary(data.vocabulary);setText(next);
   setStatus(sameTags(parseTags([next,query.current].join(', ')),savedRef.current)?'Saved':'');
  }catch(reason){
   blocked.current=!!reason.conflict;
   retry.current=reason.interrupted?body:null;
   if(!retry.current&&!blocked.current){
    submittedTags.current=null;
    remember(textRef.current,true);
   }
   if(!blocked.current&&!retry.current&&resave.current&&!sameTags(body.tags,parseTags(textRef.current))){
    if(sameTags(parseTags(textRef.current),savedRef.current)){
     remember(textRef.current,true);
     onChanged(!!savedRef.current.length,savedRef.current);
    }
    return;
   }
   resave.current=false;
   onChanged(null);
   if(alive.current){setConflict(blocked.current);setError(reason.message);setStatus('');}
  }
  finally{
   savingRef.current=false;if(alive.current)setSaving(false);
  }
 }
 function choose(option,delimited=false){
  if(option?.disabled||readOnly||!loaded||loading||blocked.current)return;
  applyInput(option?.name);
  if(delimited&&query.current)setQuery(query.current+', ');
  void save(false);
  input.current?.input.focus();
  if(query.current)input.current?.listBox.expand();
  else input.current?.listBox.collapse();
 }
 function remove(index){
  if(readOnly||loading||!loaded)return;
  update(formatTags(parseTags(textRef.current).filter((_,at)=>at!==index)));
  void save(false);
 }
 function typeQuery(value){
  if(query.current===value)return;
  const tokens=parseTags(value);
  held.current=held.current.filter(name=>tokens.includes(name));
  query.current=value;setQueryText(value);setStatus('');remember(textRef.current);
 }
 function delimiter(event){
  if(event.target.role!=='combobox'||!['Enter',','].includes(event.key)||event.nativeEvent.isComposing)return;
  event.preventDefault();event.stopPropagation();
  const list=input.current.listBox;
  choose(list.isExpanded?list.activeOption:null,true);
 }
 return <form ref={root} className="asset-tags" onKeyDownCapture={delimiter} onSubmit={event=>{event.preventDefault();void save();}}>
  <ReactTags renderOption={props=><TagOption {...props} choose={choose}/>} id={id} ref={input} labelText="Tags" selected={selected} suggestions={suggestions}
   suggestionsTransform={(_,items)=>items.slice()} delimiterKeys={[]} allowResize={false} isDisabled={readOnly||loading||!loaded}
   placeholderText={loading?'Loading…':'Add tags'} noOptionsText="Already tagged"
   // The default chip handler also clears the current search after removal.
   renderTag={({classNames,tag,...props})=><button type="button" className={classNames.tag} {...props}
    onClick={()=>remove(selected.indexOf(tag))}><span className={classNames.tagName}>{tag.label}</span></button>}
   onAdd={choose} onDelete={remove} onInput={typeQuery}
   onFocus={()=>{if(loaded)void load(false);}} onBlur={()=>requestAnimationFrame(()=>{if(alive.current&&query.current.trim()&&!root.current?.contains(document.activeElement))void save();})}
   ariaErrorMessage={error?id+'-error':undefined} isInvalid={!!error}/>
  {children}
  {!readOnly&&loaded&&error&&(dirty||retry.current)&&!saving&&!conflict&&<button type="submit">Retry save</button>}
  {needsChoice&&!saving&&!error&&<span className="asset-tags-status" role="status">Choose a tag or create “{pending}”.</span>}
  {(saving||status&&!needsChoice)&&<span className="asset-tags-status" role="status">{saving?'Saving…':status}</span>}
  {error&&<div className="asset-tags-error" id={id+'-error'} role="alert">{error} {(!loaded||conflict)&&<button type="button" onClick={()=>void load(true,conflict)}>{conflict?'Load saved tags':'Retry'}</button>}</div>}
 </form>;
}
