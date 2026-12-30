import React,{useLayoutEffect,useMemo,useRef,useState} from 'react';
import {groupOptions,checkedGroups,reviewIndex,reviewRows} from './tag-review.js';
import {useReviewSave} from './useReviewSave.js';
import './tag-review.css';

function load(key){
 try{
  const saved=JSON.parse(localStorage.getItem(key));
  if(Array.isArray(saved)&&saved.every(g=>typeof g?.name==='string'))return saved;
 }catch{}
 return null;
}

export function useTagReview({projectId,data,assets,scope,selection,setSelection,onSaved,kind,volumeId}){
 const projectKey='fieldlab:tag-checks:'+projectId;
 const key=volumeId?projectKey+':'+volumeId:projectKey;
 const [edit,setEdit]=useState(null);
 const choices=useMemo(()=>edit?.key===key?edit.groups:load(key)??load(projectKey),[edit,key,projectKey]);
 const index=useMemo(()=>reviewIndex(data,checkedGroups(data.tag_groups,choices)),[data,choices]);
 const {groups}=index;
 const only=groups.some(g=>g.id===selection.only)?selection.only:'';
 const results=useMemo(()=>reviewRows(scope,index,only),[scope,index,only]);
 const count=useMemo(()=>assets.filter(a=>(kind==='all'||kind===a.kind)&&index.missing(a).length).length,[assets,index,kind]);
 function toggle(group){
  const chosen=groups.includes(group)?groups.filter(g=>g!==group):[...groups,group];
  const rows=chosen.map(({id,name})=>({id,name}));
  setEdit({key,groups:rows});
  try{localStorage.setItem(key,JSON.stringify(rows));}catch{}
  filter('');
 }
 function filter(id){setSelection({...selection,only:id});}
 const action=useReviewSave({onSaved,projectId,scopeKey:selection.review?key:null});
 return {...index,...results,count,only,filter,toggle,data,action};
}

export function ReviewBar({review,selection,setSelection,scope,selected,onOpen}){
 const {groups,only,counts,filter,toggle,total,rows}=review;
 const preview=selection.review==='preview';
 const current=scope.findIndex(a=>a.id===selected?.id);
 const next=useMemo(()=>{const matches=new Set(rows);return scope.slice(current+1).find(a=>matches.has(a))||rows.find(a=>a!==scope[current]);},[scope,current,rows]);
 return <div className="review-bar">
  <div><h2>Missing tags</h2><span>{rows.length} of {scope.length} files</span>
   <details className="review-settings" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))e.currentTarget.open=false;}}
    onKeyDown={e=>{if(e.key==='Escape')e.currentTarget.open=false;}}>
    <summary>Groups to check ({groups.length})</summary>
    <div>Check for a tag in each
     {review.data.tag_groups.map(g=><label key={g.id}><input type="checkbox" checked={groups.includes(g)}
      disabled={groups.length===1&&groups.includes(g)} onChange={()=>toggle(g)}/>{g.name}</label>)}
     <button onClick={e=>e.currentTarget.closest('details').open=false}>Done</button>
    </div>
   </details>
   <button onClick={()=>setSelection({type:'files',id:selection.id,name:selection.name})}>Close review</button>
  </div>
  <div><button aria-pressed={!only} onClick={()=>filter('')}>Any group ({total})</button>
   {groups.map(g=><button key={g.id} aria-pressed={only===g.id} onClick={()=>filter(g.id)}>{g.name} ({counts.get(g.id)})</button>)}
   {preview?<><button className="review-right" onClick={()=>setSelection({...selection,review:'table'})}>Back to checklist</button>
    {next&&<button onClick={()=>onOpen(next.id)}>Next clip →</button>}</>:
    !!rows.length&&<button className="review-right" onClick={()=>onOpen(rows[0].id)}>Clip by clip →</button>}
  </div>
 </div>;
}

export function ReviewStatus({action}){
 const {message,canUndo,undo,busy}=action;
 return message?<div className="review-status" role="status">{message} {canUndo&&<button disabled={busy} onClick={undo}>Undo</button>}</div>:null;
}

function AddTag({asset,group,review}){
 if(asset.available===false)return <small>Connect {asset.primary_label||'drive'} to tag</small>;
 const tags=groupOptions(review.data,asset,group);
 if(!tags.length)return <small>Add a tag to {group.name}{asset.primary_label?' on '+asset.primary_label:''} in Tags</small>;
 return <select className="review-add" aria-label={'Add '+group.name+' to '+asset.name} value="" disabled={review.action.busy}
  onChange={e=>review.action.save(asset,tags[e.target.value])}>
   <option value="" disabled>＋ {group.name}</option>
   {tags.map((t,i)=><option key={t.id} value={i}>{t.name}</option>)}
 </select>;
}

export function ReviewShortcuts({asset,review}){
 const gaps=review.missing(asset);
 return <div className="review-shortcuts">{gaps.length?gaps.map(g=><AddTag key={g.id} asset={asset} group={g} review={review}/>):'✓ All groups tagged'}</div>;
}

export function TagChecklist({review,Thumbnail,onOpen,limit,showMore,position}){
 const table=useRef(null);
 useLayoutEffect(()=>{if(table.current)table.current.scrollTop=position.current;},[position,review.only]);
 const {rows,groups,values}=review;
 if(!rows.length)return <p className="review-empty">{review.total?'All files in this view have a '+groups.find(g=>g.id===review.only)?.name+' tag.':'All files in this view have a tag in each checked group.'}</p>;
 return <div className="review-table" ref={table} onScroll={e=>position.current=e.currentTarget.scrollTop}><table aria-label="Missing tags">
  <thead><tr><th>Clip</th>{groups.map(g=><th key={g.id}>{g.name}</th>)}</tr></thead>
  <tbody>{rows.slice(0,limit).map(a=><tr key={a.id}>
   <td><button onClick={()=>onOpen(a.id)}><Thumbnail url={a.poster_url||a.highlights?.[0]?.image_url} audio={a.kind==='audio'}/>
    <span>{a.name}<small>{a.original_relative_path||a.relative_path}</small></span></button></td>
   {groups.map(g=><td key={g.id}>{values(a,g).length?values(a,g).join(', '):<AddTag asset={a} group={g} review={review}/>}</td>)}
  </tr>)}</tbody>
 </table>{limit<rows.length&&<button onClick={showMore}>Show more files</button>}</div>;
}
