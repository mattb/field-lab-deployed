import React,{useMemo,useState} from 'react';
import {compareEntries,folderTree} from './browse.js';
import {safeLocalUrl} from './data.js';
import {TagNavigation} from './TagNavigation.jsx';
import {personLabel} from './PeopleReview.jsx';
export function GlobalNav({assets,data,selection,onSelect,onFaces,onDuplicates,onChat,sort,setSort,collapsed,setCollapsed,profiles=[],apiBase='',volumeId='',onTagsChanged}){
 const [width,setWidth]=useState(()=>{try{return Math.max(160,Math.min(480,Number(localStorage.getItem('fieldlab-nav-width'))||230));}catch{return 230;}});
 const resize=value=>{value=Math.max(160,Math.min(480,value));setWidth(value);try{localStorage.setItem('fieldlab-nav-width',String(value));}catch{}};
 const [expanded,setExpanded]=useState(new Set(['Files','Tags','People']));
 const tree=useMemo(()=>folderTree(assets,data.asset_times),[assets,data.asset_times]);
 const compare=compareEntries(sort),toggle=id=>setExpanded(old=>{const next=new Set(old);next.has(id)?next.delete(id):next.add(id);return next;});
 const counts=useMemo(()=>{
  const totals=new Map();
  for(const a of assets){const id=a.content_id||a.id;totals.set(id,(totals.get(id)||0)+1);}
  return totals;
 },[assets]);
 const fileCount=entry=>Array.from(new Set(entry.contents)).reduce((n,id)=>n+(counts.get(id)||0),0);
 const faces=(data.people||[]).map(f=>({...f,name:personLabel(f)+(profiles.length&&f.primary_label?' · '+f.primary_label:''),count:fileCount(f)})).sort(compare);
 const tags=useMemo(()=>(data.tags||[]).map(t=>({...t,count:fileCount(t)})).sort(compare),[data.tags,counts,sort]);
 const active=(type,id)=>selection?.type===type&&selection.id===id;
 function row(type,id,name,count,depth=0,image=null){return <button className={'nav-entry '+(active(type,id)?'active':'')} style={{paddingLeft:12+depth*14}} onClick={()=>onSelect({type,id,name})} title={name} key={type+id}>{image&&<img src={safeLocalUrl(image)} alt=""/>}<span>{name}</span><small>({count}{type==='tag-groups'?(count===1?' clip':' clips'):''})</small></button>;}
 function directory(node,depth=0){const profile=depth===0?profiles.find(p=>p.id===node.id):null;const label=profile?profile.label+(profile.available===false?' · Offline':''):node.name;return <div key={node.id}><div className="nav-folder-row"><button className="nav-disclosure" aria-label={`${expanded.has('dir:'+node.id)?'Collapse':'Expand'} ${label}`} aria-expanded={expanded.has('dir:'+node.id)} onClick={()=>toggle('dir:'+node.id)}>{expanded.has('dir:'+node.id)?'▾':'▸'}</button>{row('files',node.id,label,node.count,depth)}</div>{expanded.has('dir:'+node.id)&&<>{node.children.sort(compare).map(child=>directory(child,depth+1))}{assets.filter(a=>a.relative_path.slice(0,a.relative_path.lastIndexOf('/'))===node.id).sort((a,b)=>compare({id:a.id,name:a.name,created_at:data.asset_times?.[a.id]},{id:b.id,name:b.name,created_at:data.asset_times?.[b.id]})).map(a=><button className="nav-entry nav-file" style={{paddingLeft:40+depth*14}} key={a.id} onClick={()=>onSelect({type:'asset',id:a.id,name:a.name})}>{a.name}</button>)}</>}</div>;}
 function section(name,count,action,children){return <section><div className="nav-folder-row"><button className="nav-disclosure" aria-expanded={expanded.has(name)} aria-label={`${expanded.has(name)?'Collapse':'Expand'} ${name}`} onClick={()=>toggle(name)}>{expanded.has(name)?'▾':'▸'}</button><button className="nav-root" onClick={action}>{name} <small>({count})</small></button></div>{expanded.has(name)&&children}</section>;}
 return <><nav style={collapsed?undefined:{width,flexBasis:width}} className={'global-nav '+(collapsed?'collapsed':'')} aria-label="Project navigation"><div className="nav-toolbar"><button aria-label={collapsed?'Expand navigation':'Collapse navigation'} title={collapsed?'Expand navigation':'Collapse navigation'} onClick={()=>setCollapsed(!collapsed)}>☰</button>{!collapsed&&<label title="Sort navigation"><span aria-hidden="true">↕</span><select aria-label="Sort navigation" value={sort} onChange={e=>setSort(e.target.value)}><option value="alpha">Alphabetical</option><option value="newest">Newest</option><option value="count">Most files</option></select></label>}</div>{!collapsed&&<>
 {section('Files',assets.length,()=>onSelect({type:'files',id:'',name:'Files'}),<>{tree.children.sort(compare).map(node=>directory(node))}{assets.filter(a=>!a.relative_path.includes('/')).sort((a,b)=>compare({id:a.id,name:a.name,created_at:data.asset_times?.[a.id]},{id:b.id,name:b.name,created_at:data.asset_times?.[b.id]})).map(a=><button className="nav-entry" key={a.id} onClick={()=>onSelect({type:'asset',id:a.id,name:a.name})}>{a.name}</button>)}</>)}
 <TagNavigation key={apiBase} tags={tags} data={data} selection={selection} onSelect={onSelect} row={row}
   compare={compare} open={expanded.has('Tags')} toggle={()=>toggle('Tags')} apiBase={apiBase}
   chooseVolume={profiles.length>0&&!volumeId} onChanged={onTagsChanged}/>
 {section('People',faces.length,onFaces,faces.map(f=>row('people',f.id,f.name,f.count,0,f.sample?.crop_ref||f.sample?.frame_ref)))}
 {onDuplicates&&<button className={'nav-root nav-chat '+(active('duplicates','')?'active':'')} aria-current={active('duplicates','')?'page':undefined} onClick={onDuplicates}>Duplicates</button>}
 <button className="nav-root nav-chat" onClick={onChat}>Chat</button>
 </>}</nav>{!collapsed&&<div className="nav-resizer" role="separator" tabIndex={0} aria-label="Resize navigation" aria-orientation="vertical" aria-valuenow={width} aria-valuemin={160} aria-valuemax={480} onKeyDown={e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();resize(e.key==='Home'?160:e.key==='End'?480:width+(e.key==='ArrowRight'?16:-16));}}} onPointerDown={e=>{e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);e.currentTarget.dataset.start=String(e.clientX);e.currentTarget.dataset.width=String(width);}} onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))resize(Number(e.currentTarget.dataset.width)+e.clientX-Number(e.currentTarget.dataset.start));}} onPointerUp={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);}}/>}</>;
}
