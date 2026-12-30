import {useEffect,useRef,useState} from 'react';
import {apiPath,assetForApi,assetScope} from './multivolume.js';
import {flushTags,postTags,tagDraftKey,tagNames,trackTagSave} from './asset-tags.js';

export async function saveReviewTag(asset,choice,{projectId,remove=false,request=fetch}={}){
 const scope=assetScope(asset),project=scope.projectId||projectId;
 if(scope.readOnly)throw Error('Connect '+(asset.primary_label||'the drive')+' to edit tags.');
 if(!await flushTags(project,assetForApi(asset)))throw Error('Finish the tag edit on '+asset.name+' first.');
 const url=apiPath(scope.apiBase,'/api/asset-tags');
 async function write(){
  const response=await request(url+'?content_id='+encodeURIComponent(scope.contentId),
   {cache:'no-store',signal:AbortSignal.timeout(15000)});
  if(!response.ok)throw Error('Couldn’t load tags for '+asset.name+'. Try again.');
  const current=await response.json();
  // groupOptions supplies a drive-local tag. Never recreate a deleted spelling.
  const present=current.tags.find(tag=>tag.id===choice.id);
  if((remove&&!present)||(!remove&&present))return {...current,changed:false};
  const tag=remove?present:current.vocabulary.find(t=>t.id===choice.id&&t.group_id===choice.group_id);
  if(!tag)throw Error('This group has changed. Choose a tag from the updated list.');
  const tags=remove?current.tags.filter(t=>t.id!==tag.id):[...current.tags,tag];
  const saved=await postTags(url,{content_id:scope.contentId,base_content_id:current.content_id,
   base_revision:current.revision,base_tag_revision:current.tag_revision,
   base_tags:tagNames(current.tags),tags:tagNames(tags)},request);
  return {...saved,changed:true,tag};
 }
 // Reopening the clip should wait for this write, even after leaving review.
 const flight=write();
 trackTagSave(tagDraftKey(project,scope.contentId),flight.catch(()=>{}));
 return flight;
}

export function useReviewSave({onSaved,projectId,scopeKey}){
 const active=useRef(false);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[last,setLast]=useState(null);
 const [failed,setFailed]=useState(false);
 const current=useRef(scopeKey);
 useEffect(()=>{
  current.current=scopeKey;
  if(!active.current){setMessage('');setFailed(false);setLast(null);}
 },[scopeKey]);
 function forget(asset){
  if(last?.asset.id===asset.id){setLast(null);setMessage('');}
 }
 async function change(asset,choice,remove){
  if(active.current)return;
  active.current=true;setBusy(true);setFailed(false);setMessage(remove?'Undoing…':'Saving…');
  try{
   const saved=await saveReviewTag(asset,choice,{projectId,remove});
   onSaved(asset,saved.tags);
   window.dispatchEvent(new Event('field-lab-tags-changed'));
   if(scopeKey!==current.current){setLast(null);setMessage('');return true;}
   setLast(!remove&&saved.changed?{asset,tag:saved.tag,projectId}:null);
   const action=remove?(saved.changed?' removed from ':' is no longer on '):(saved.changed?' added to ':' already on ');
   setMessage((saved.tag||choice).name+action+asset.name);
   return true;
  }catch(error){
   setFailed(true);
   if(!remove)setLast(null);
   if(error.conflict)setMessage('Tags changed on '+asset.name+'. Check the latest tags and try again.');
   else if(error.interrupted)setMessage('Check the tags on '+asset.name+' before trying again.');
   else setMessage(error.name==='Error'?error.message:'Couldn’t load tags for '+asset.name+'. Try again.');
   return false;
  }finally{active.current=false;setBusy(false);}
 }
 const canUndo=!!last&&projectId===last.projectId&&!busy;
 return {save:(asset,tag)=>change(asset,tag,false),undo:()=>canUndo&&change(last.asset,last.tag,true),busy,message,canUndo,failed,forget};
}
