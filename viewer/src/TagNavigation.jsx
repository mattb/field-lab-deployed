import React,{useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {apiPath} from './multivolume.js';
import {tagKey} from './asset-tags.js';
import {TagOrganizer} from './TagOrganizer.jsx';
import {TagDuplicates} from './TagDuplicates.jsx';
import {duplicatePairs} from './name-matches.js';
import './tag-navigation.css';

// Keep the chooser inside the window even for a tag at the bottom of a long list.
function TagActions({dialog,tags,groups,onClose,onSave}){
 const ref=useRef(null);
 const {tag,group,anchor}=dialog;
 const item=tag||group;
 const [action,setAction]=useState(item?'menu':'create_group');
 const [name,setName]=useState(item?.name||'');
 const [destination,setDestination]=useState(tag?.group_id||'');
 const merge=action==='merge', move=action==='move';
 const invalid=merge||move||action==='menu' ? '' :
  name.normalize('NFKC').includes(',')?'Use a name without commas.' :
  (tag?tags:groups).some(other=>other.id!==item?.id&&tagKey(other.name)===tagKey(name)) ?
   (tag?'That tag exists. Choose Merge into to combine them.':'A group already has this name.') : '';
 const choices=tags.filter(t=>t.id!==tag?.id);
 useLayoutEffect(()=>{
  const box=ref.current;
  box.showModal();
  const place=()=>{
   box.style.left=Math.max(8,Math.min(anchor.left,window.innerWidth-box.offsetWidth-8))+'px';
   box.style.top=Math.max(8,Math.min(anchor.bottom,window.innerHeight-box.offsetHeight-8))+'px';
  };
  place();
  box.querySelector('input')?.select();
  window.addEventListener('resize',place);
  return ()=>{window.removeEventListener('resize',place);box.close();};
 },[action]);
 function submit(e){
  e.preventDefault();
  if(invalid||same)return;
  if(merge)onSave({action,tag_id:tag.id,target_id:destination},'Merged into '+choices.find(t=>t.id===destination).name+'.');
  else if(move)onSave({action,tag_id:tag.id,group_id:destination||null},'Moved '+tag.name+' to '+(groups.find(g=>g.id===destination)?.name||'Ungrouped')+'.');
  else if(action==='create_group')onSave({action,name:name.trim()},'Created '+name.trim()+'.');
  else onSave(tag?{action,tag_id:tag.id,name:name.trim()}:{action,group_id:group.id,name:name.trim()},'Renamed '+item.name+' to '+name.trim()+'.');
 }
 const title={rename:'Rename tag',rename_group:'Rename group',move:'Move to group',merge:'Merge into',create_group:'New tag group'}[action];
 const same=move?destination===(tag.group_id||''):merge?!destination:!name.trim()||name.trim()===item?.name;
 return <dialog ref={ref} className="tag-actions" aria-label={title||item.name}
  onCancel={onClose} onClick={e=>{if(e.target===ref.current)onClose();}}>
  <div>
   <strong>{item?.name||title}</strong>
   {item&&<p>{tag?(item.count+' '+(item.count===1?'file':'files')):'Tag group'}</p>}
   {action==='menu'?<>
    <button onClick={()=>setAction(tag?'rename':'rename_group')}>Rename</button>
    {tag&&groups.length>0&&<button onClick={()=>setAction('move')}>Move to group…</button>}
    {tag&&choices.length>0&&<button onClick={()=>{setDestination('');setAction('merge');}}>Merge into…</button>}
    {tag?<button onClick={()=>onSave({action:'delete',tag_id:tag.id},'Deleted tag “'+tag.name+'”.')}>Delete tag</button>
     :<button onClick={()=>onSave({action:'delete_group',group_id:group.id},'Deleted group “'+group.name+'”. Tags kept.')}>Delete group <small>Keep tags</small></button>}
   </>:<form onSubmit={submit}>
    <label>{item?title:'Group name'}
     {merge||move?<select value={destination} onChange={e=>setDestination(e.target.value)}>
      <option value="" disabled={merge}>{merge?'Choose a tag':'Ungrouped'}</option>
      {(merge?choices:groups).map(t=><option key={t.id} value={t.id}>{t.name}</option>)}
     </select>:<input required maxLength={100} value={name} onChange={e=>setName(e.target.value)}/>}
    </label>
    {invalid&&<p role="status">{invalid}</p>}
    <div><button type="button" onClick={onClose}>Cancel</button>
     <button type="submit" disabled={same||!!invalid}>{move?'Move':merge?'Merge':item?'Rename':'Create'}</button></div>
   </form>}
  </div>
 </dialog>;
}

export function TagNavigation({tags,data,selection,onSelect,compare,open,toggle,row,apiBase,chooseVolume,onChanged}){
 const [panel,setPanel]=useState(null);
 const [folded,setFolded]=useState(new Set()),[dialog,setDialog]=useState(null);
 const [drop,setDrop]=useState(null),drag=useRef(null);
 const [notice,setNotice]=useState(null),[saving,setSaving]=useState(false);
 // Undo uses the acknowledged revision. Other edits need the refreshed list.
 const refreshing=notice?.revision>data.tag_revision;
 const busy=saving||refreshing;
 useEffect(()=>{
  if(!notice?.undone||refreshing)return;
  const timer=setTimeout(()=>setNotice(null),2500);
  return ()=>clearTimeout(timer);
 },[notice,refreshing]);
 const lastSelection=useRef(selection),mounted=useRef(true);
 useLayoutEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
 lastSelection.current=selection;
 const groups=[...(data.tag_groups||[])].sort(compare);
 const editable=!!onChanged&&Number.isInteger(data.tag_revision);
 const pairs=useMemo(()=>editable?duplicatePairs(tags):[],[tags,editable]);
 function openDialog(e,fields={}){
  setDialog({...fields,revision:data.tag_revision,anchor:e.currentTarget.getBoundingClientRect()});
 }
 async function save(change,message){
  if(saving||!editable||(refreshing&&change.action!=='undo'))return;
  setDialog(null);
  setSaving(true);
  setNotice({text:'Saving…'});
  const base_revision=change.action==='undo'?notice.revision:dialog?.revision??data.tag_revision;
  const request={...change,base_revision,request_id:crypto.randomUUID?.()};
  const submit=async()=>{
   const response=await fetch(apiPath(apiBase,'/api/tags/manage'),{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(request),signal:AbortSignal.timeout(15000)});
   return {response,result:await response.json()};
  };
  try{
   let answer;
   try{answer=await submit();}
   catch{
    if(!request.request_id)throw Error();
    // The server returns the recorded outcome for the same request ID.
    setNotice({text:'Checking saved tags…'});
    answer=await submit();
   }
   const {response,result}=answer;
   if(!response.ok){
    setNotice({text:response.status===409?'Tags changed. Check the latest list and try again.':
     change.action==='undo'?'Couldn’t undo this change. Check the latest tags.':
     response.status===400&&change.name?'Check the name and try again. Use a different name or merge existing tags.':'Couldn’t save. Check that the project drive is connected.'});
    return;
   }
   if(!result.saved)throw Error();
   if(!mounted.current)return;
   const undo=change.action==='undo'?null:result.event_id;
   setNotice({text:message,undo,undone:change.action==='undo',revision:result.tag_revision,createdGroup:['create_group','organize'].includes(change.action)?change.name:null});
   const selected=lastSelection.current;
   if(selected?.type==='tags'&&selected.id===change.tag_id){
    if(change.action==='delete')onSelect({type:'tags',name:'Tags',id:''});
    if(change.action==='merge')onSelect({type:'tags',name:tags.find(t=>t.id===change.target_id).name,id:change.target_id});
   }
   if(change.action==='undo'&&notice.createdGroup&&selected?.type==='tag-groups'&&
      groups.some(g=>g.id===selected.id&&tagKey(g.name)===tagKey(notice.createdGroup))){
    onSelect({type:'tags',name:'Tags',id:''});
   }
   if(selected?.type==='tag-groups'&&selected.id===change.group_id){
    if(change.action==='delete_group')onSelect(groups.length===1?{type:'tags',name:'Tags',id:''}:{type:'tag-groups',name:'Ungrouped',id:''});
   }
   return true;
  }catch{
   setNotice({text:'Couldn’t confirm this change. Check the tag list when the connection returns.'});
  }finally{setSaving(false);onChanged();}
 }
 function menu(item,kind){
  return editable&&<button className="tag-options" disabled={busy}
   aria-label={'Manage '+kind+' '+item.name} aria-haspopup="dialog"
   title={'Manage '+item.name} onClick={e=>openDialog(e,{[kind]:item})}>•••</button>;
 }
 function tagRow(tag,depth){
  return <div className="nav-folder-row tag-row" key={tag.id} draggable={editable&&groups.length>0&&!busy}
   onDragStart={e=>{drag.current=tag;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',tag.name);}}
   onDragEnd={()=>{drag.current=null;setDrop(null);}}>
   {row('tags',tag.id,tag.name,tag.count,depth)}
   {menu(tag,'tag')}
  </div>;
 }
 function groupRows(group,children){
  const id=group.id, expanded=!folded.has(id);
  const canDrop=()=>drag.current&&(drag.current.group_id||'')!==id;
  return <div key={id} className={'tag-group'+(drop===id?' tag-drop':'')}
   onDragOver={e=>{if(canDrop()){e.preventDefault();e.dataTransfer.dropEffect='move';setDrop(id);}}}
   onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget))setDrop(null);}}
   onDrop={e=>{
    if(!canDrop())return;
    e.preventDefault();
    setDrop(null);
    const tag=drag.current;drag.current=null;
    save({action:'move',tag_id:tag.id,group_id:id||null},'Moved '+tag.name+' to '+group.name+'.');
   }}>
   <div className="nav-folder-row">
    <button className="nav-disclosure" aria-expanded={expanded} aria-label={(expanded?'Collapse ':'Expand ')+group.name}
     onClick={()=>setFolded(old=>{const next=new Set(old);if(expanded)next.add(id);else next.delete(id);return next;})}>
     {expanded?'▾':'▸'}
    </button>
    {row('tag-groups',id,group.name,group.count)}
    {id&&menu(group,'group')}
   </div>
   {expanded&&children.map(t=>tagRow(t,2))}
  </div>;
 }
 const buckets=new Map(groups.map(group=>[group.id,[]]));
 const loose=[];
 for(const tag of tags)(buckets.get(tag.group_id)||loose).push(tag);
 const status=notice&&<div role="status" className="tag-notice">
   <span>{notice.text}{refreshing&&' Updating tag list…'}</span>
   {notice.undo&&editable&&data.tag_revision<=notice.revision&&
    <button type="button" onClick={()=>save({action:'undo',event_id:notice.undo},'Change undone.')}>Undo</button>}
   {!busy&&<button type="button" aria-label="Dismiss tag status" onClick={()=>setNotice(null)}>×</button>}
  </div>;
 return <section className="nav-tags">
  <div className="nav-folder-row">
   <button className="nav-disclosure" aria-expanded={open} aria-label={(open?'Collapse':'Expand')+' Tags'} onClick={toggle}>{open?'▾':'▸'}</button>
   <button className="nav-root" onClick={()=>onSelect({type:'tags',id:'',name:'Tags'})}>Tags <small>({tags.length})</small></button>
   {editable&&tags.length>0&&<button className="tag-organize" disabled={busy} aria-haspopup="dialog"
    onClick={()=>{if(!open)toggle();setPanel('organize');}}>Organize</button>}
   {editable&&<button disabled={busy} className="tag-add" aria-label="New tag group" title="New tag group" onClick={e=>{if(!open)toggle();openDialog(e);}}>+</button>}
  </div>
  {open&&<>
   {chooseVolume&&<p className="tag-volume-hint">Choose a volume to manage tags.</p>}
   {pairs.length>0&&<button className="nav-entry tag-review" disabled={busy} aria-haspopup="dialog"
    onClick={()=>setPanel('duplicates')}>Possible duplicates <small>({pairs.length})</small></button>}
   {data.missingCount!=null&&row('missing','','Missing tags',data.missingCount,1)}
   {row('untagged','','Untagged',data.untaggedCount??0,1)}
   {groups.map(g=>groupRows(g,buckets.get(g.id)))}
   {groups.length&&data.ungrouped?groupRows(data.ungrouped,loose):loose.map(t=>tagRow(t,1))}
  </>}
  {dialog&&editable&&<TagActions dialog={dialog} groups={groups} tags={tags} onClose={()=>setDialog(null)} onSave={save}/>}
  {panel==='duplicates'&&editable?<TagDuplicates pairs={pairs} busy={busy} save={save}
   status={status} onClose={()=>setPanel(null)}/>:
   panel==='organize'&&editable?<TagOrganizer tags={tags} groups={groups} busy={busy} save={save}
   status={status} onClose={()=>setPanel(null)}/>:status}
 </section>;
}
