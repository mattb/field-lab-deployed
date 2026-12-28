import {rankNames,isNearName,recentNames} from './name-matches.js';
// Comma-field editing helpers. Server normalization remains authoritative.
export function tagKey(value){return String(value).normalize('NFKC').trim().replace(/\s+/gu,' ').toLowerCase();}
export function parseTags(value){
 const seen=new Set(),result=[];
 for(const part of String(value).split(',')){
  const name=part.normalize('NFKC').trim().replace(/\s+/gu,' '),key=tagKey(name);
  if(name&&!seen.has(key)){seen.add(key);result.push(name);}
 }
 return result;
}
export function tagNames(tags){return (tags||[]).map(tag=>typeof tag==='string'?tag:tag.name);}
export function formatTags(tags){return tagNames(tags).join(', ');}
export function sameTags(left,right){
 const a=new Set(tagNames(left).map(tagKey)),b=new Set(tagNames(right).map(tagKey));
 return a.size===b.size&&[...a].every(key=>b.has(key));
}
// Keep the proposed spelling separate from confirmed chips. This also
// lets a comma paste save the clear entries and leave typos for review.
export function resolveTagInput(value,vocabulary,selected,choice,held=[]){
 const names=parseTags(value),pending=[],accepted=[];
 if(choice){names.shift();accepted.push(choice);}
 const known=new Map([...tagNames(vocabulary),...selected,...accepted].map(name=>[tagKey(name),name]));
 for(const name of names){
  const exact=known.get(tagKey(name));
  if(!exact&&(held.includes(name)||[...known.values()].some(other=>isNearName(other,name))))pending.push(name);
  else {accepted.push(exact||name);known.set(tagKey(name),exact||name);}
 }
 return {value:formatTags(parseTags([...selected,...accepted].join(','))),query:formatTags(pending)};
}
export function tagChoices(value,vocabulary,selected,scope){
 const [name='']=parseTags(value),key=tagKey(name);
 const used=new Set(selected.map(tagKey)),available=vocabulary.filter(t=>!used.has(tagKey(t.name)));
 if(used.has(key))return [];
 const exact=available.find(t=>tagKey(t.name)===key);
 // Bind the active option to this query so typing after ArrowDown resets it.
 const option=t=>({...t,label:t.name,value:JSON.stringify([value,t.name])});
 if(exact)return [option(exact)];
 if(!key){
  const recent=recentNames(scope,available);
  return (recent.length?recent:available).slice(0,8).map(t=>({...option(t),recent:!!recent.length}));
 }
 const choices=rankNames(available,name).slice(0,4).map(option);
 const duplicate=selected.find(other=>isNearName(other,name));
 if(duplicate)choices.unshift({...option({name:duplicate}),disabled:true});
 return [...choices,{...option({name}),create:true}];
}
export function activeTag(value,cursor=value.length){
 cursor=Math.max(0,Math.min(String(value).length,Number(cursor)||0));
 const start=value.slice(0,cursor).lastIndexOf(',')+1,next=value.indexOf(',',cursor),end=next<0?value.length:next;
 return {start,end,text:value.slice(start,end).trim()};
}
export function hasActiveTagText(value,cursor){return !!activeTag(value,cursor).text;}
export function tagSuggestions(value,cursor,vocabulary,limit=12){
 const token=activeTag(value,cursor),needle=tagKey(token.text);
 const other=value.slice(0,token.start)+value.slice(token.end),used=new Set(parseTags(other).map(tagKey)),seen=new Set();
 return tagNames(vocabulary).filter(name=>{
  const key=tagKey(name);
  if(!key||seen.has(key)||used.has(key)||key===needle||!key.includes(needle))return false;
  seen.add(key);return true;
 }).sort((a,b)=>a.localeCompare(b)).slice(0,limit);
}
export function completeTag(value,cursor,name){
 const token=activeTag(value,cursor),prefix=value.slice(0,token.start),suffix=value.slice(token.end);
 const replacement=(token.start?' ':'')+name;
 if(!suffix){const next=prefix+replacement+', ';return {value:next,cursor:next.length};}
 const next=prefix+replacement+suffix;let position=prefix.length+replacement.length+1;
 while(next[position]===' ')position++;
 return {value:next,cursor:position};
}
// A verified clip may already have tags from an earlier ingest. Replay the
// actual additions and removals without overwriting those other tags.
export function mergeTagChanges(before,desired,latest){
 const original=new Set(tagNames(before).map(tagKey)),wanted=new Set(tagNames(desired).map(tagKey));
 const kept=tagNames(latest).filter(name=>!original.has(tagKey(name))||wanted.has(tagKey(name)));
 return parseTags([...kept,...tagNames(desired).filter(name=>!original.has(tagKey(name)))].join(', '));
}
export function savedDraft(current,submitted,tags){
 return current===submitted?formatTags(tags):formatTags(mergeTagChanges(parseTags(submitted),parseTags(current),tags));
}

const drafts=new Map();
export function tagDraftKey(projectId,contentId){return 'fieldlab:asset-tags-draft:v1:'+JSON.stringify([projectId||'',contentId]);}
function defaultStorage(){try{return typeof window==='undefined'?null:window.localStorage;}catch{return null;}}
export function readTagDraft(key,storage=defaultStorage()){
 if(!key)return null;
 let value=drafts.get(key);
 if(!value){try{value=JSON.parse(storage?.getItem(key)||'null');}catch{}}
 return value&&typeof value.value==='string'&&Number.isInteger(value.revision)?{...value}:null;
}
export function writeTagDraft(key,draft,storage=defaultStorage()){
 if(!key)return;
 if(draft){
  drafts.set(key,{...draft});
  try{storage?.setItem(key,JSON.stringify(draft));return !!storage;}catch{return false;}
 }
 else{drafts.delete(key);try{storage?.removeItem(key);}catch{}}
}
export function restoreTagDraft(draft,serverTags,revision){
 // An unconfirmed search has no edit to replay against a changed clip.
 if(draft?.query&&!draft.submitted&&Array.isArray(draft.base)&&sameTags(parseTags(draft.value),draft.base)){
  return {value:formatTags(serverTags),conflict:false,keep:false};
 }
 // Reload can reach the server before a previous POST. Reconcile that
 // conditional write before treating a reversal as already saved.
 if(draft?.revision===revision&&Array.isArray(draft.submitted)&&!sameTags(draft.submitted,serverTags)){
  return {value:draft.value,conflict:false,keep:true,replay:draft.submitted};
 }
 if(!draft||sameTags(parseTags(draft.value),serverTags))return {value:formatTags(serverTags),conflict:false,keep:false};
 // A second edit may reverse the first before the first reply arrives.
 const acknowledged=revision===draft.revision+1&&Array.isArray(draft.submitted)&&sameTags(draft.submitted,serverTags);
 return {value:draft.value,conflict:!acknowledged&&draft.revision!==revision,keep:true};
}

// Navigation unmounts the form, not its saves. Wait only for this recording
// before reopening its tags or using them as the source of a batch copy.
const pendingWrites=new Map();
export function trackTagSave(key,promise){
 pendingWrites.set(key,promise);
 const clear=()=>{if(pendingWrites.get(key)===promise)pendingWrites.delete(key);};
 promise.then(clear,clear);
}
export async function waitForTagSaves(project,ids){
 const pending=[...new Set(ids)].map(id=>pendingWrites.get(tagDraftKey(project,id))).filter(Boolean);
 await Promise.all(pending);
 return pending.length>0;
}
const writers=new Map();
export function registerTags(key,save){
 writers.set(key,save);
 return ()=>{if(writers.get(key)===save)writers.delete(key);};
}
export async function flushTags(project,source){
 const ids=new Set([source.content_id||source.id,source.id,...(source.recording_ids||source.retired_ids||[])]);
 for(const id of ids){
  const key=tagDraftKey(project,id);
  if(writers.has(key))await writers.get(key)();
  await pendingWrites.get(key);
  if(readTagDraft(key))return false;
 }
 return true;
}

// Retry the same conditional write. A lost response may have committed, in
// which case the next attempt returns the saved snapshot with a 409.
export async function postTags(url,body,request=fetch,pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))){
 const payload=JSON.stringify(body);
 for(const delay of [0,350,1200]){
  if(delay)await pause(delay);
  let response,data;
  try{
   response=await request(url,{method:'POST',signal:AbortSignal.timeout(15000),headers:{'Content-Type':'application/json'},body:payload});
   data=await response.json();
  }catch{
   if(!response||response.ok||response.status>=500)continue;
  }
  if(response.ok&&Array.isArray(data?.tags)&&Number.isInteger(data.revision))return data;
  if(response.status===409){
   if(Number.isInteger(data?.current?.revision)&&Array.isArray(data.current.tags)&&sameTags(body.tags,data.current.tags))return data.current;
   throw Object.assign(Error('Tags changed elsewhere. Your entry is kept. Load the saved tags to review them.'),{conflict:true});
  }
  if(!response.ok&&response.status<500&&![408,429].includes(response.status))throw Error(data?.error||'Could not save tags.');
 }
 throw Object.assign(Error('Could not confirm the save. Your draft is still in this browser.'),{interrupted:true});
}
