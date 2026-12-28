import React,{useLayoutEffect,useRef,useState} from 'react';

const pageSize=30;

function TagInfo({tag}){
 return <>
  <strong>{tag.name}</strong>
  <small>{tag.group_name||'Ungrouped'} · {tag.count} {tag.count===1?'file':'files'}</small>
 </>;
}

function TagPair({pair,busy,save}){
 const [reverse,setReverse]=useState(false);
 const [target,source]=reverse?[pair[1],pair[0]]:pair;
 function merge(){
  save({action:'merge',tag_id:source.id,target_id:target.id},'Merged “'+source.name+'” into “'+target.name+'”.');
 }
 return <li>
  <div><TagInfo tag={source}/></div>
  <button disabled={busy} onClick={()=>setReverse(!reverse)} aria-label={'Swap '+source.name+' and '+target.name}>Swap</button>
  <button className="tag-merge" disabled={busy} onClick={merge} aria-label={'Merge '+source.name+' into '+target.name}>
   Merge into <TagInfo tag={target}/>
  </button>
 </li>;
}

export function TagDuplicates({pairs,busy,save,status,onClose}){
 const modal=useRef(null);
 const [limit,setLimit]=useState(pageSize);
 useLayoutEffect(()=>{
  const box=modal.current;
  box.showModal();
  return ()=>box.close();
 },[]);
 return <dialog ref={modal} className="tag-organizer tag-duplicates" aria-labelledby="tag-duplicates-title" onCancel={onClose}>
  <div className="organizer-head">
   <div><h2 id="tag-duplicates-title">Possible duplicates</h2>
    <p>Merge keeps the name and group on the right. Swap to keep the other tag.</p></div>
   <button onClick={onClose}>Done</button>
  </div>
  <ul>
   {pairs.slice(0,limit).map(pair=><TagPair key={JSON.stringify(pair.map(tag=>tag.id))} pair={pair} busy={busy} save={save}/>)}
   {pairs.length>limit&&<li className="tag-pairs-info">
    <button onClick={()=>setLimit(n=>n+pageSize)}>Show more pairs ({limit} of {pairs.length} shown)</button>
   </li>}
   {!pairs.length&&<li className="tag-pairs-info">No more suggested pairs.</li>}
  </ul>
  {status&&<div className="organizer-bottom">{status}</div>}
 </dialog>;
}
