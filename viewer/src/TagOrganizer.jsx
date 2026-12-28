import React,{useLayoutEffect,useRef,useState} from 'react';
import {tagKey} from './asset-tags.js';

export function TagOrganizer({tags,groups,busy,onClose,save,status}){
 const modal=useRef(null),search=useRef(null);
 const [picked,setPicked]=useState(new Set());
 const [query,setQuery]=useState('');
 const [scope,setScope]=useState(tags.some(t=>!t.group_id)?'loose':'all');
 const [target,setTarget]=useState('new');
 const [name,setName]=useState('');
 useLayoutEffect(()=>{
  const box=modal.current;
  box.showModal();
  search.current.focus();
  return ()=>box.close();
 },[]);
 const loose=tags.filter(t=>!t.group_id);
 const visible=(scope==='all'?tags:loose).filter(t=>tagKey(t.name).includes(tagKey(query)));
 const selected=tags.filter(t=>picked.has(t.id));
 const allChecked=visible.length>0&&visible.every(t=>picked.has(t.id));
 const group=groups.find(g=>g.id===target);
 const creating=target==='new';
 const duplicate=creating&&name.trim()&&groups.find(g=>tagKey(g.name)===tagKey(name));
 const invalid=creating&&name.normalize('NFKC').includes(',');
 const destination=creating?name.trim():group?.name||'Ungrouped';
 const changes=selected.filter(t=>creating||(t.group_id||'')!==target);
 const ready=changes.length>0&&!invalid&&!duplicate&&(creating?name.trim():group||target==='');
 function check(items,checked){
  setPicked(previous=>{
   const next=new Set(previous);
   for(const tag of items)checked?next.add(tag.id):next.delete(tag.id);
   return next;
  });
 }
 async function move(e){
  e.preventDefault();
  if(!ready||busy)return;
  const change={action:'organize',tag_ids:changes.map(t=>t.id),...(creating?{name:destination}:{group_id:target||null})};
  if(await save(change,'Moved '+changes.length+(changes.length===1?' tag':' tags')+' to '+destination+'.')){
   setPicked(new Set());setQuery('');setName('');setTarget('new');
   modal.current?.querySelector('.organizer-list')?.scrollTo(0,0);
   requestAnimationFrame(()=>search.current?.focus());
  }
 }
 return <dialog ref={modal} className="tag-organizer" aria-labelledby="organizer-title" onCancel={onClose}>
  <div className="organizer-head">
   <div><h2 id="organizer-title">Organize tags</h2>
    <p>Choose tags to put under one group. They stay on the same clips.</p></div>
   <button onClick={onClose}>Done</button>
  </div>
  <form onSubmit={move}>
   <fieldset disabled={busy} className="organizer-grid">
    <div className="organizer-source">
     <div className="organizer-tools">
      <input ref={search} type="search" onKeyDown={e=>{if(e.key==="Enter")e.preventDefault();}} aria-label="Find tags" placeholder="Find tags" value={query} onChange={e=>setQuery(e.target.value)}/>
      <select aria-label="Show tags" value={scope} onChange={e=>{setScope(e.target.value);if(!target)setTarget("new");}}>
       <option value="loose">Ungrouped ({loose.length})</option>
       <option value="all">All tags ({tags.length})</option>
      </select>
     </div>
     <div className="organizer-count">
      <button type="button" disabled={!visible.length||busy} onClick={()=>check(visible,!allChecked)}>
       {allChecked?'Deselect':query?'Select results':'Select all'} ({visible.length})
      </button>
      {selected.length>0&&<button type="button" disabled={busy} onClick={()=>setPicked(new Set())}>Clear selection ({selected.length})</button>}
     </div>
     <div className="organizer-list">
      {visible.map(t=><label key={t.id}>
       <input type="checkbox" disabled={busy} checked={picked.has(t.id)} onChange={e=>check([t],e.target.checked)}/>
       <span>{t.name}</span>{t.group_name&&<small>{t.group_name}</small>}
      </label>)}
      {!visible.length&&(scope==='loose'&&!loose.length?
       <p>All tags are grouped. <button type="button" onClick={()=>{setScope('all');setQuery('');}}>Show all tags</button></p>:
       <p>No matching tags. <button type="button" onClick={()=>{setScope('all');setQuery('');}}>Show all tags</button></p>)}
     </div>
    </div>
    <div className="organizer-target">
     <strong>Move to</strong>
     <label><input type="radio" name="parent" checked={creating} onChange={()=>setTarget('new')}/>New group</label>
     {creating&&<input type="text" aria-label="New group name" placeholder="Group name, e.g. Location" maxLength={100} value={name} onChange={e=>setName(e.target.value)}/>}
     {invalid&&<p>Use a name without commas.</p>}
     {duplicate&&<button type="button" onClick={()=>setTarget(duplicate.id)}>Use existing group “{duplicate.name}”</button>}
     {groups.map(g=><label key={g.id}><input type="radio" name="parent" checked={target===g.id} onChange={()=>setTarget(g.id)}/>{g.name}</label>)}
     {scope==='all'&&<label><input type="radio" name="parent" checked={target===''} onChange={()=>setTarget('')}/>Ungrouped</label>}
     {selected.length>0&&<div className="organizer-picked">
      <strong>Selected ({selected.length})</strong>
      {selected.map(t=><button key={t.id} type="button" aria-label={'Deselect '+t.name}
       onClick={()=>check([t],false)}>{t.name} <span aria-hidden="true">×</span></button>)}
     </div>}
    </div>
   </fieldset>
   <div className="organizer-bottom">
    {status||<span>{selected.length?changes.length?'Tags stay on their clips.':'Already in this group.':'Select tags to get started.'}</span>}
    <button type="submit" disabled={busy||!ready}>{creating?'Create group & move':'Move'} {changes.length||''} {changes.length===1?'tag':'tags'}</button>
   </div>
  </form>
 </dialog>;
}
